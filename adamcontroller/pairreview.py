"""Private identity-bound recovery records. This module has no speaker write path."""

import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from . import backplate
from .explorer import firmware
from .firmware import (
    APPLICATION_METHOD,
    APPLICATION_OBJECT,
    APPLICATION_SELECTOR,
    component_versions,
    decode_application,
)
from .models import active_model
from .presets import LABELS, OPTIONS, display
from .sample import Sample

FIELDS = {
    **LABELS,
    "sleep": "Power",
    "application": "Application ID",
    "bootloader": "Bootloader",
    "knob": "LEVEL (manual)",
}
_LIMIT = 16384


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _encode(obj):
    return json.dumps({"data": obj, "sha256": _digest(obj)}, indent=2)


def _unique(items):
    if len(dict(items)) != len(items):
        raise ValueError("Duplicate recovery field.")
    return dict(items)


def _decode(raw):
    try:
        if not raw or len(raw) > _LIMIT:
            raise ValueError
        doc = json.loads(raw, object_pairs_hook=_unique)
        if doc.keys() != {"data", "sha256"} or doc["sha256"] != _digest(doc["data"]):
            raise ValueError
        return doc["data"]
    except (ValueError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("Damaged or oversized private recovery record.") from exc


def _binding(channel):
    return _digest([channel.model, channel.serial])


def _validate_side(row):
    if type(row) is not dict or row.keys() != FIELDS.keys():
        raise ValueError("Incomplete monitor snapshot.")
    for key, options in OPTIONS.items():
        if not any(type(row[key]) is type(opt) and row[key] == opt for opt in options):
            raise ValueError("Invalid monitor setting.")
    if (
        type(row["sleep"]) is not bool
        or (
            row["application"] is not None
            and (
                row["model"] != "A7V"
                or not isinstance(row["application"], str)
                or not re.fullmatch(r"0x[0-9A-F]{8}", row["application"])
            )
        )
        or (
            row["bootloader"] is not None
            and (
                not isinstance(row["bootloader"], str)
                or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,10}){2}", row["bootloader"])
            )
        )
        or not isinstance(row["knob"], str)
        or len(row["knob"]) > 32
        or not row["knob"].isprintable()
    ):
        raise ValueError("Invalid power, firmware or manual observation.")


@dataclass(frozen=True)
class Binding:
    scope: str
    slots: tuple
    models: tuple
    identities: tuple

    @classmethod
    def from_channels(cls, scope, slots, channels):
        return cls(
            scope,
            tuple(slots),
            tuple(active_model(c.model) for c in channels),
            tuple(_binding(c) for c in channels),
        )

    def fields(self):
        return dict(
            scope=self.scope,
            slots=list(self.slots),
            models=list(self.models),
            identities=list(self.identities),
        )

    def snapshot(self, readings, created, knobs):
        if len(readings) != len(self.slots) or len(knobs) != len(self.slots) or None in readings:
            raise ValueError("Read every monitor before saving.")
        return self.validate(
            dict(
                format="adamaudio-controller/private-baseline",
                schema=1,
                **self.fields(),
                created=created,
                readings=[dict(r, knob=k.strip()) for r, k in zip(readings, knobs)],
            )
        )

    def validate(self, doc):
        fields = self.fields()
        if (
            type(doc) is not dict
            or doc.keys() != fields.keys() | {"format", "schema", "created", "readings"}
            or doc["format"] != "adamaudio-controller/private-baseline"
            or type(doc["schema"]) is not int
            or doc["schema"] != 1
            or not isinstance(doc["created"], str)
            or datetime.fromisoformat(doc["created"]).tzinfo != timezone.utc
            or type(doc["readings"]) is not list
            or len(doc["readings"]) != len(self.slots)
        ):
            raise ValueError("Invalid private baseline.")
        if any(doc[key] != value for key, value in fields.items()):
            raise ValueError("Monitor, order or connection type differs. Comparison refused.")
        for model, reading in zip(self.models, doc["readings"]):
            _validate_side(reading)
            if model != reading["model"]:
                raise ValueError("Different monitor model.")
        return doc

    def load(self, path):
        with Path(path).open("rb") as src:
            return self.validate(_decode(src.read(_LIMIT + 1)))

    def export(self, path, snapshot):
        payload = _encode(self.validate(snapshot))
        with open(path, "x", encoding="utf8", opener=lambda p, f: os.open(p, f, 0o600)) as out:
            out.write(payload)


class Store:
    """One local baseline and recent operations per ordered target. Never replay."""

    def __init__(self, history_path, binding):
        self.path = Path(history_path).with_suffix(".review.sqlite3")
        self.binding = binding
        self.key = _digest(binding.fields())

    @contextmanager
    def database(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
                db.execute("PRAGMA synchronous = FULL")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS baselines (target TEXT PRIMARY KEY, data TEXT)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS operations (id INTEGER PRIMARY KEY, target TEXT, "
                    "finished INTEGER, data TEXT)"
                )
                yield db
        except sqlite3.Error as exc:
            raise OSError("Private recovery records unavailable. Check local storage.") from exc

    def set_baseline(self, doc):
        payload = _encode(self.binding.validate(doc))
        with self.database() as db:
            db.execute("INSERT OR REPLACE INTO baselines VALUES (?,?)", (self.key, payload))

    def baseline(self):
        if self.path.exists():
            with self.database() as db:
                row = db.execute(
                    "SELECT substr(data,1,?) FROM baselines WHERE target=?", (_LIMIT + 1, self.key)
                ).fetchone()
                if row:
                    return self.binding.validate(_decode(row[0]))
        return None

    def actions(self):
        if not self.path.exists():
            return []
        with self.database() as db:
            rows = db.execute(
                "SELECT id, finished, substr(data,1,?) FROM operations "
                "WHERE target=? ORDER BY finished=0 DESC,id DESC LIMIT 96",
                (_LIMIT + 1, self.key),
            ).fetchall()
        result = []
        for number, finished, data in rows:
            doc = _decode(data)
            if (
                type(doc) is not dict
                or doc.get("target") != self.key
                or finished not in (0, 1, 2)
                or doc.get("finished") != (finished == 1)
                or doc.get("id") != number
                or doc.get("reviewed") != (finished == 2)
                or not isinstance(doc.get("created"), str)
                or not isinstance(doc.get("action"), str)
                or type(doc.get("sides")) is not list
                or len(doc["sides"]) != len(self.binding.slots)
                or not all(isinstance(s, str) and len(s) <= 220 for s in doc["sides"])
            ):
                raise ValueError("Invalid operation record.")
            result.append(doc)
        return result

    def mark_reviewed(self, original):
        if original["finished"] or original["reviewed"] or original["target"] != self.key:
            raise ValueError("Choose an outstanding operation for the current assignment.")
        with self.database() as db:
            changed = db.execute(
                "UPDATE operations SET finished=2, data=? "
                "WHERE id=? AND target=? AND finished=0 AND data=?",
                (
                    _encode(dict(original, reviewed=True)),
                    original["id"],
                    self.key,
                    _encode(original),
                ),
            )
            if changed.rowcount != 1:
                raise ValueError("Journal changed. Refresh before continuing.")

    def notice(self):
        try:
            if any(not a["finished"] and not a["reviewed"] for a in self.actions()):
                return "Unconfirmed operation. Open Snapshot & recovery and check each side."
        except (ValueError, OSError):
            return "Could not read the recovery journal. Check both monitors."
        return ""


class Operation:
    """Persist the last observed stage on each side independently of command success."""

    def __init__(self, store, action):
        self.store = store
        self.warning = ""
        self.levels = ()
        self.doc = dict(
            id=None,
            created=_now(),
            action=action,
            target=store.key,
            sides=["No request"] * len(store.binding.slots),
            finished=False,
            reviewed=False,
        )

    def before_levels(self, levels):
        """Keep both original trims, even if interrupted before the second request."""
        self.levels = levels
        self.doc["sides"] = [f"No request · {display('level', level)}" for level in levels]

    def mark(self, index, name, value, stage):
        value = display(name, value) if name in LABELS else str(value)
        if name == "level" and self.levels:
            value = f"{display('level', self.levels[index])} → {value}"
        self.doc["sides"][index] = f"{stage} · {FIELDS.get(name, name)} {value}"
        self._save()

    def finish(self):
        if self.doc["id"] is not None:
            self.doc["finished"] = True
            self._save()

    def _save(self):
        # Do not suppress an emergency mute, interrupt a rollback or retry a write
        # because local logging failed. Missing stages remain unconfirmed.
        if self.warning:
            return
        try:
            with self.store.database() as db:
                key = self.store.key
                if self.doc["id"] is None:
                    db.execute("BEGIN IMMEDIATE")
                    pending = db.execute(
                        "SELECT count(*) FROM operations WHERE target=? AND finished=0", (key,)
                    ).fetchone()[0]
                    if pending >= 32:
                        self.warning = (
                            "Journal full. Review outstanding operations before continuing."
                        )
                        return
                    row = db.execute("INSERT INTO operations(target) VALUES (?)", (key,))
                    self.doc["id"] = row.lastrowid
                    # Reserve space for one new record under this assignment.
                    for done in (1, 2):
                        db.execute(
                            "DELETE FROM operations WHERE id IN (SELECT id FROM operations "
                            "WHERE target=? AND finished=? ORDER BY id DESC LIMIT -1 OFFSET 31)",
                            (key, done),
                        )
                if (
                    db.execute(
                        "UPDATE operations SET finished=?, data=? WHERE id=? AND target=?",
                        (self.doc["finished"], _encode(self.doc), self.doc["id"], key),
                    ).rowcount
                    != 1
                ):
                    raise OSError
        except OSError:
            self.warning = "Journal unavailable. Verify each monitor before further changes."


def _versions(device, model):
    app = boot = None
    if model == "A7V":
        try:
            _, app = decode_application(
                *device._call(APPLICATION_OBJECT, *APPLICATION_METHOD, APPLICATION_SELECTOR)
            )
        except (OSError, ValueError):
            pass
    try:
        count, data = device._call(3, 3, 1)
        if count == 1:
            boot = component_versions({"Firmware components": firmware(data)}).get(0)
    except (OSError, ValueError):
        pass
    return app, boot


@dataclass(frozen=True)
class Review:
    store: Store
    readings: tuple
    created: str
    errors: tuple


def capture(session):
    """A fresh identity and full panel per target. A missing peer cannot mask its partner."""
    store = session.review_store
    if not session.known_pair or store is None or len(session.clients) != len(store.binding.slots):
        raise ValueError("Connect and verify the monitors first.")
    readings, errors, channels = [], [], []
    for i, device in enumerate(session.clients):
        try:
            channel = session.stereo.read_one(i)
            if _binding(channel) != store.binding.identities[i]:
                raise ValueError("Identity changed.")
            app, boot = _versions(
                device if session.live else Sample(device), store.binding.models[i]
            )
            if session.live:
                panel = backplate.read(device)
                if panel != backplate.read(device, validate=False):
                    raise ValueError("Panel changed.")
            else:
                panel = dict(device.panel)
            if session.stereo.read_one(i) != channel:
                raise ValueError("State changed.")
            row = dict(
                model=store.binding.models[i],
                input=channel.input,
                voicing=channel.voicing,
                level=channel.level,
                mute=channel.mute,
                sleep=channel.sleep,
                **panel,
                application=app,
                bootloader=boot,
                knob="",
            )
            _validate_side(row)
        except (OSError, ValueError, RuntimeError):
            readings.append(None)
            errors.append(store.binding.slots[i])
        else:
            channels.append(channel)
            readings.append(row)
    return Review(store, tuple(readings), _now(), tuple(errors)), None if errors else tuple(
        channels
    )


def difference(key, current, reference):
    if key == "knob" and (not current or not reference):
        return "Manual"
    if current is None or reference is None:
        return "Unknown"
    return "Matched" if current == reference else "Changed"
