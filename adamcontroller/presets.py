"""Portable stereo configurations and a Demo-only, two-channel recall workflow."""

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from .backplate import EQ_KEYS, SPECS, validate_values
from .models import active_model
from .stereo import MAX_LEVEL, MIN_LEVEL

if TYPE_CHECKING:
    from .recovery import Journal

SIDES = ("Left", "Right")
LABELS = {
    "model": "Model",
    "input": "Input",
    "voicing": "Voicing",
    "level": "Ext trim",
    "mute": "Mute",
    **{k: spec.label for k, spec in SPECS.items()},
}
OPTIONS = {
    "input": ("RCA", "XLR"),
    "voicing": ("Pure", "UNR", "Ext"),
    "level": (None, *range(MIN_LEVEL, MAX_LEVEL + 1)),
    "mute": (False, True),
    **{k: range(spec.minimum, spec.maximum + 1) for k, spec in SPECS.items()},
}
_FORMAT = "adamaudio-controller/stereo-preset"
_MAX_SIZE = 16384


def display(key, value):
    if key in SPECS:
        return SPECS[key].display(value)
    if key == "level":
        return "Unavailable" if value is None else f"{value / 2:+.1f} dB"
    if key == "mute":
        return "On" if value else "Off"
    return value


def _panel(side):
    return {k: side[k] for k in SPECS}


@dataclass(frozen=True)
class Preset:
    """Only settings travel between machines. Left and right are positional."""

    name: str
    sides: tuple[dict, dict]

    def __post_init__(self):
        if (
            not isinstance(self.name, str)
            or not self.name.strip()
            or len(self.name) > 64
            or not self.name.isprintable()
        ):
            raise ValueError("Enter a preset name of 1 to 64 printable characters.")
        if type(self.sides) is not tuple or len(self.sides) != 2:
            raise ValueError("A stereo preset requires a left and a right monitor.")
        for side in self.sides:
            if type(side) is not dict or side.keys() != LABELS.keys():
                raise ValueError("Incomplete or unrecognized stereo preset fields.")
            if not side["model"] or active_model(side["model"]) != side["model"]:
                raise ValueError("Expected a canonical A Series model on each side.")
            validate_values(_panel(side))
            for key in ("input", "voicing", "level", "mute"):
                value = side[key]
                if not any(type(value) is type(x) and x == value for x in OPTIONS[key]):
                    raise ValueError(f"Invalid {LABELS[key]} in preset.")

    def copy(self, name=None):
        return Preset(self.name if name is None else name, tuple(s.copy() for s in self.sides))

    def differences(self, target):
        return tuple(
            (i, key)
            for i, side in enumerate(self.sides)
            for key in LABELS
            if side[key] != target.sides[i][key]
        )


def _checksum(doc):
    payload = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def save_preset(path, preset):
    validated = preset.copy()
    doc = {
        "format": _FORMAT,
        "schema": 1,
        "name": validated.name,
        "left": validated.sides[0],
        "right": validated.sides[1],
    }
    _save_json(path, doc)


def _save_json(path, doc):
    doc = dict(doc, sha256=_checksum(doc))
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write((json.dumps(doc, sort_keys=True, indent=2) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temp, path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate preset field.")
    return obj


def load_preset(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(_MAX_SIZE + 1)
    if len(raw) > _MAX_SIZE:
        raise ValueError("Stereo preset exceeds 16 KiB.")
    try:
        doc = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid stereo preset JSON.") from exc
    if (
        type(doc) is not dict
        or doc.keys() != {"format", "schema", "name", "left", "right", "sha256"}
        or doc["format"] != _FORMAT
        or type(doc["schema"]) is not int
        or doc["schema"] != 1
    ):
        raise ValueError("Choose a stereo preset file, schema 1.")
    preset = Preset(doc["name"], (doc["left"], doc["right"]))
    if doc.pop("sha256") != _checksum(doc):
        raise ValueError("Preset checksum mismatch. Choose an intact file.")
    return preset


@dataclass(frozen=True)
class Reading:
    channels: tuple
    current: Preset
    backup: Preset | None = None
    interrupted: bool = False
    warning: str = ""
    journal: "Journal | None" = None
    journal_error: str = ""

    def check(self, target, ceiling):
        """Check the whole plan before either channel changes."""
        if self.journal_error:
            raise ValueError(self.journal_error)
        if self.interrupted and target.sides != self.backup.sides:
            raise ValueError("Recall interrupted. Preview recovery before starting a new recall.")
        for i, (side, desired) in enumerate(zip(self.current.sides, target.sides)):
            if side["model"] != desired["model"]:
                raise ValueError(f"{SIDES[i]} model differs. Recall requires matching models.")
            if self.channels[i].sleep:
                raise ValueError("Wake both monitors before recalling a preset.")
            if desired["level"] is None or side["level"] is None:
                raise ValueError("Recall requires known Ext trim values on both sides.")
            if desired["level"] != side["level"] and desired["level"] > ceiling:
                raise ValueError(f"{SIDES[i]} trim exceeds the selected ceiling.")


@dataclass(frozen=True)
class Recall:
    reviewed: Reading
    target: Preset
    interrupt_after_left: bool = False


def _capture(session):
    left, right = (session._panel("panel_read", i) for i in range(2))
    if left.channels != right.channels:
        raise RuntimeError("Monitor settings changed during capture. Refresh the pair.")
    sides = tuple(
        dict(
            model=active_model(ch.model),
            input=ch.input,
            voicing=ch.voicing,
            level=ch.level,
            mute=ch.mute,
            **result.panel,
        )
        for ch, result in zip(right.channels, (left, right))
    )
    return Reading(right.channels, Preset("Current pair", sides))


def _journal_path(session):
    from .recovery import journal_path

    root = session.recovery_dir or Path(session._demo_dir.path())
    return journal_path(root, session.clients[0].model)


def _read(session):
    from .recovery import read_journal

    reading = _capture(session)
    if session.live:
        return reading
    try:
        entry = read_journal(_journal_path(session), reading.current.sides[0]["model"])
    except (OSError, ValueError) as exc:
        return replace(reading, journal_error=f"Recall blocked. {exc}")
    if entry is None:
        return reading
    return replace(reading, backup=entry.backup, interrupted=entry.pending, journal=entry)


def _apply_side(session, i, before, target):
    """Apply compatible panel groups through the existing verified editor path."""
    device = session.clients[i]

    def set_value(key, value):
        if getattr(device, key)() != value:
            session.stereo._write(i, key, value)

    changed = {k: target[k] for k in SPECS if before[k] != target[k]}
    eq = {k: changed.pop(k) for k in EQ_KEYS if k in changed}
    if before == target:
        return
    set_value("mute", True)
    set_value("input", target["input"])
    if eq:
        set_value("voicing", "UNR")
        panel = session._panel("panel_read", i).panel
        session._panel("panel_apply", (i, panel, eq))
    if "delay" in changed or before["level"] != target["level"]:
        set_value("voicing", "Ext")
        set_value("level", target["level"])
    if changed:
        panel = session._panel("panel_read", i).panel
        session._panel("panel_apply", (i, panel, changed))
    set_value("voicing", target["voicing"])
    set_value("mute", target["mute"])


def _recall(session, plan):
    from .session import VirtualSpeaker

    if (
        session.live
        or not session.enabled
        or not session._demo_dir
        or any(type(device) is not VirtualSpeaker for device in session.clients)
        or tuple(session.clients) != session.stereo._speakers
    ):
        raise RuntimeError("Stereo recall is restricted to unlocked Demo monitors.")
    if (
        not isinstance(plan, Recall)
        or not isinstance(plan.reviewed, Reading)
        or not isinstance(plan.target, Preset)
        or type(plan.interrupt_after_left) is not bool
    ):
        raise ValueError("Review a stereo preset before recall.")
    from .recovery import writer_lock

    path = _journal_path(session)
    with writer_lock(path):
        return _execute_recall(session, plan, path)


def _execute_recall(session, plan, path):
    from .recovery import Journal, save_journal

    target = plan.target.copy()
    current = _read(session)
    if session.stereo.dimmed:
        raise ValueError("Restore Dim before recalling a preset.")
    if replace(plan.reviewed, warning="") != current:
        raise ValueError("Pair changed since preview. Refresh and review both channels.")
    current.check(target, session.stereo.ceiling)
    if current.current.sides == target.sides and not current.interrupted:
        return current

    # Save both baseline panels and a complete, portable undo point before any write.
    for channel, side in zip(current.channels, current.current.sides):
        session._record(channel, _panel(side), "Before stereo recall")
    # Confirm that the original stereo file can round-trip before changing either side.
    backup = Path(session._demo_dir.path()) / "before-stereo.json"
    save_preset(backup, current.current)
    if load_preset(backup) != current.current:
        raise RuntimeError("Could not verify the stereo backup.")
    entry = Journal.begin(current.current, target, recovering=current.interrupted)
    save_journal(path, entry)
    try:
        for i, (side, desired) in enumerate(zip(current.current.sides, target.sides)):
            _apply_side(session, i, side, desired)
            verified = _capture(session)
            entry = entry.advance(verified.current)
            save_journal(path, entry)
            if i == 0 and plan.interrupt_after_left and not current.interrupted:
                raise RuntimeError("Demo stopped after the left channel.")
        return replace(verified, backup=entry.backup, journal=entry)
    except (OSError, RuntimeError, ValueError) as exc:
        return replace(_read(session), warning=str(exc))


def execute_preset(session, action, value):
    """Worker-only entry point. Never dispatch a live write through the preset workflow."""
    from .session import Result

    if not session.known_pair or len(session.clients) != 2:
        raise ValueError("Connect a left and right pair first.")
    if action == "preset_read":
        if session.live:
            session.enabled = False
        reading = _read(session)
    elif action == "preset_apply":
        reading = _recall(session, value)
    else:
        raise ValueError("Unknown stereo preset action.")
    return Result(
        action,
        reading.channels,
        enabled=session.enabled,
        live=session.live,
        dimmed=session.stereo.dimmed,
        preset=reading,
    )
