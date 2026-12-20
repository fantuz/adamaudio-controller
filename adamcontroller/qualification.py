"""Operator evidence for the silent bench checks. Never dispatch a monitor command."""

import csv
import hashlib
import io
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from . import __version__
from .backplate import SPECS, validate_values
from .models import active_model
from .positions import key
from .stereo import MAX_LEVEL, MIN_LEVEL

MAX_BYTES = 2 * 1024 * 1024
MAX_RECORDS = 512
MAX_NOTE = 320
RESULTS = ("PASS", "FAIL", "BLOCKED", "INCONCLUSIVE", "NOT RUN")
OBSERVATIONS = (
    "Readback checked",
    "Observed as expected",
    "Unexpected behaviour",
    "No visible change",
    "Missing evidence",
    "Prerequisite missing",
    "Deferred",
)
PHASES = ("Read-only checks", "Reversible changes", "Recovery")
DISCOVERY = ("NOT RUN", "Found", "Unresolved", "Not found", "Blocked")
READBACK = ("Not checked", "Matched", "Differed", "Incomplete")
LED_CASES = ("H09", "H10", "H12")
SNAPSHOT_CASES = ("H03", *LED_CASES, "H26")


@dataclass(frozen=True)
class Case:
    code: str
    title: str
    criterion: str
    pair: bool = False

    @property
    def phase(self):
        return PHASES[0 if self.code <= "H08" else 1 if self.code <= "H18" else 2]


CASES = (
    Case(
        "H01",
        "Verify cabinet identity",
        "Record automatic search separately. Connect read-only, directly if needed. Match model and serial to the cabinet and confirm controls start locked.",
    ),
    Case(
        "H02",
        "Reverse address order",
        "With both saved positions verified, reverse the entered addresses. Check that Left and Right are still assigned by serial.",
        True,
    ),
    Case(
        "H03",
        "Save baselines",
        "Verify separate backups, firmware, eight panel settings, rear knob positions and limits. Confirm trim, input, voicing, mute and power below.",
    ),
    Case(
        "H04",
        "Inspect firmware and AES70",
        "Compare repeat Explorer readings. Record the application and bootloader separately. Check supported objects.",
    ),
    Case(
        "H05",
        "Observe network health",
        "Watch latency and timeouts for five minutes. Record interruptions and check identity and settings remain stable.",
    ),
    Case(
        "H06",
        "Check the desktop",
        "Focus a control for 60 seconds. Check that live updates leave focus and unrelated areas stable.",
    ),
    Case(
        "H07",
        "Compare repeat exports",
        "Export the same panel twice under new names. Compare all eight settings and the reference voicing.",
    ),
    Case(
        "H08",
        "Check automation status",
        "Compare read-only automation status with the desktop. Verify that live commands stay disabled.",
    ),
    Case(
        "H09",
        "Left brightness",
        "Change only Left brightness. Check the LED and read both sides. Restore the original value.",
        True,
    ),
    Case(
        "H10",
        "Left LED options",
        "On Left, check rear LEDs and alternate colours separately. Restore each before continuing. Check Right stays unchanged.",
        True,
    ),
    Case(
        "H11",
        "Separate histories",
        "Reopen both histories. Verify that each edit and restore belongs only to its target.",
        True,
    ),
    Case(
        "H12",
        "Automatic step flashes",
        "Only with approved gain changes, both awake in Ext and room under the limit, lower one half-step and reverse it. Check only affected LEDs flash.",
        True,
    ),
    Case(
        "H13",
        "Independent and linked mute",
        "Verify individual and linked mute separately with both readbacks. Restore both original mute states.",
        True,
    ),
    Case(
        "H14",
        "Rear voicing events",
        "Note the knob position. Check physical voicing changes against notifications and polling. Restore the original voicing. Ext bypasses the knob.",
    ),
    Case(
        "H15",
        "Rear EQ events",
        "In Pure or UNR, change one rear EQ step. Compare events and readback. Restore the original index.",
    ),
    Case(
        "H16",
        "Left EQ and delay",
        "Check one reversible Left EQ cut in Pure or UNR and one delay change in Ext. Restore each and the original mode. Verify Right.",
        True,
    ),
    Case(
        "H17",
        "Restore a profile",
        "Preview a multi-setting LED change for one target. Check history, restore from its own backup and compare fresh readings.",
    ),
    Case(
        "H18",
        "Compare a preset",
        "Compare the pair with a known preset. Verify the indicated differences and unchanged monitors. Do not recall.",
        True,
    ),
    Case(
        "H19",
        "Idle cable loss",
        "After restoration with no write pending, disconnect only the idle Ethernet link. Check lock on loss. Reconnect read-only before recording a pass.",
    ),
    Case(
        "H20",
        "Reconnect safely",
        "Confirm identity, locked controls and fresh values on reconnection. No command should replay.",
    ),
    Case(
        "H21",
        "Restart the application",
        "Save a private session first. Restart, reconnect read-only and resume it. Verify identity and unchanged settings.",
    ),
    Case(
        "H22",
        "Start with one monitor",
        "Check that the missing monitor is clearly unavailable and pair actions stay blocked. Resume the original session after reconnecting.",
    ),
    Case(
        "H23",
        "Return the missing side",
        "Reconnect read-only. Verify both assignments, original limits and lack of replay.",
        True,
    ),
    Case(
        "H24",
        "Reject stale settings",
        "Open an outdated preview. Confirm the controller asks for fresh values before editing. Do not commit a stale write.",
    ),
    Case(
        "H25",
        "Controlled restart",
        "Only with separate approval, restart an idle monitor. Verify persistence and locked controls after rediscovery.",
    ),
    Case(
        "H26",
        "Final read-only comparison",
        "Reconnect locked. Compare all eight settings and voicing per side with the originals. Recheck routing, knobs and source state before resuming use.",
    ),
)
BY_CODE = {case.code: case for case in CASES}


def _require(condition):
    if not condition:
        raise ValueError("Invalid qualification record.")


def _targets(channels):
    _require(len(channels) in (1, 2))
    models = tuple(active_model(c.model) for c in channels)
    _require(all(type(c.serial) is str and c.serial.isprintable() for c in channels))
    keys = tuple(key(c.serial.strip().casefold()) for c in channels)
    _require(all(models) and len(set(keys)) == len(channels))
    return models, keys


@dataclass(frozen=True)
class Reading:
    binding: str
    source: str
    trim_steps: int | None
    mute: bool
    sleep: bool
    input: str
    voicing: str
    panel: tuple | None = None

    def __post_init__(self):
        _require(
            self.trim_steps is None
            or (type(self.trim_steps) is int and MIN_LEVEL <= self.trim_steps <= MAX_LEVEL)
        )
        _require(type(self.mute) is bool and type(self.sleep) is bool)
        _require(self.input in ("RCA", "XLR") and self.voicing in ("Ext", "Pure", "UNR"))
        if self.panel is not None:
            _require(type(self.panel) is tuple and len(self.panel) == len(SPECS))
            validate_values(dict(zip(SPECS, self.panel)))

    def describe(self):
        trim = "Trim unavailable" if self.trim_steps is None else f"Trim {self.trim_steps / 2:g} dB"
        status = " · ".join(
            (
                trim,
                self.input,
                self.voicing,
                "Muted" if self.mute else "Unmuted",
                "Asleep" if self.sleep else "Awake",
            )
        )
        if self.panel is not None:
            status += " · " + ", ".join(
                f"{spec.label} {spec.display(value)}"
                for spec, value in zip(SPECS.values(), self.panel)
            )
        return status


@dataclass(frozen=True)
class Attempt:
    case: str
    side: str
    recorded_utc: str
    result: str
    observation: str
    reading: Reading | None
    note: str
    discovery: str = DISCOVERY[0]
    readback: str = READBACK[0]


class Qualification:
    """One operator log for a fixed connection type and ordered set of targets."""

    def __init__(self, channels, source):
        _require(source in ("Demo", "Lab", "LAN"))
        self.source = source
        self.models, self._keys = _targets(channels)
        self.sides = ("Left", "Right") if len(channels) == 2 else ("Monitor",)
        self._attempts = []
        self._latest = {}

    def readings(self, channels, source, panels=None):
        if source != self.source or _targets(channels) != (self.models, self._keys):
            raise ValueError("Reconnect the original targets in the same order and mode.")
        if panels is not None:
            _require(len(panels) == len(channels))
        readings = []
        for i, (binding, c) in enumerate(zip(self._keys, channels)):
            panel = None
            if panels is not None:
                _require(isinstance(panels[i], dict) and SPECS.keys() <= panels[i].keys())
                panel = tuple(panels[i][k] for k in SPECS)
            readings.append(
                Reading(binding, source, c.level, c.mute, c.sleep, c.input, c.voicing, panel)
            )
        return tuple(readings)

    def history(self, code, side):
        return tuple(a for a in self._attempts if (a.case, a.side) == (code, side))

    def status(self, code, side):
        last = self._latest.get((code, side))
        return last.result if last else "NOT RUN"

    def outstanding(self, *, attempted_only=False):
        return [
            (case, side, self.status(case.code, side))
            for case in CASES
            for side in self.sides
            if self.status(case.code, side) != "PASS"
            and (not attempted_only or (case.code, side) in self._latest)
        ]

    def compare_baseline(self, side, reading):
        baseline = self._latest.get(("H03", side))
        if not baseline or baseline.result != "PASS":
            return "Missing H03 baseline for this monitor."
        original = baseline.reading
        if not reading or (reading.binding, reading.source) != (original.binding, original.source):
            return "Wait for a fresh reading from the original monitor."
        if reading.panel is None:
            return "Refresh in Tools → Studio → Snapshot & recovery. Return here within 60 seconds."
        different = [
            title
            for field, title in (
                ("trim_steps", "Trim"),
                ("mute", "Mute"),
                ("sleep", "Sleep"),
                ("input", "Input"),
                ("voicing", "Voicing"),
            )
            if getattr(original, field) != getattr(reading, field)
        ]
        different.extend(
            spec.label
            for spec, old, new in zip(SPECS.values(), original.panel, reading.panel)
            if old != new
        )
        if reading != original:
            return "Values differ from H03 · " + ", ".join(different)
        return ""

    @property
    def count(self):
        return len(self._attempts)

    @property
    def passed(self):
        return sum(a.result == "PASS" for a in self._latest.values())

    def prerequisite(self, code, side, reading):
        if BY_CODE[code].pair and len(self.sides) != 2:
            return "Requires a pair. Record BLOCKED for a single monitor."
        if not reading:
            return "Wait for a matching channel reading before recording a pass."
        if code != "H01" and self.status("H01", side) != "PASS":
            return f"Verify H01 for {side} first."
        if code == "H03":
            if reading.panel is None:
                return "Refresh in Tools → Studio → Snapshot & recovery. Return here within 60 seconds."
            if reading.trim_steps is None:
                return "Trim unavailable. Mark this baseline inconclusive."
            previous = next((a for a in self.history(code, side) if a.result == "PASS"), None)
            if previous and previous.reading != reading:
                return "Original baseline differs. Start a new session for another baseline."
        if code >= "H09" and code != "H26":
            if any(self.status(case, s) != "PASS" for s in self.sides for case in ("H01", "H03")):
                return "Verify H01 and save H03 baselines for every monitor first."
        if code in LED_CASES or code == "H26":
            return self.compare_baseline(side, reading)
        return ""

    def _append(self, attempt):
        _require(attempt.case in BY_CODE and attempt.side in self.sides)
        if attempt.reading is not None:
            _require(attempt.reading.binding == self._keys[self.sides.index(attempt.side)])
            _require(attempt.reading.source == self.source)
        _require(attempt.result in RESULTS and attempt.observation in OBSERVATIONS)
        _require(attempt.discovery in DISCOVERY and attempt.readback in READBACK)
        _require(attempt.case == "H01" or attempt.discovery == DISCOVERY[0])
        _require(attempt.case in LED_CASES or attempt.readback == READBACK[0])
        _require(type(attempt.note) is str and len(attempt.note) <= MAX_NOTE)
        _require(all(c.isprintable() for c in attempt.note))
        _require(
            datetime.strptime(attempt.recorded_utc, "%Y-%m-%dT%H:%M:%SZ").strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            == attempt.recorded_utc
        )
        if self.count >= MAX_RECORDS:
            raise ValueError("Session full. Save and start a new session.")
        if attempt.result == "PASS":
            blocker = self.prerequisite(attempt.case, attempt.side, attempt.reading)
            if blocker:
                raise ValueError(blocker)
            if attempt.observation not in OBSERVATIONS[:2]:
                raise ValueError("A pass requires a checked reading or an expected observation.")
            if attempt.case in ("H06", "H09", "H10", "H12", "H14", "H15", "H19") and (
                attempt.observation != "Observed as expected"
            ):
                raise ValueError("This check needs an operator observation as well as a reading.")
            if attempt.case in LED_CASES and attempt.readback != "Matched":
                raise ValueError(
                    "Verify the intermediate readback separately from the visible LEDs."
                )
        self._attempts.append(attempt)
        self._latest[attempt.case, attempt.side] = attempt

    def record(
        self,
        code,
        side,
        result,
        observation,
        reading,
        note="",
        *,
        discovery=DISCOVERY[0],
        readback=READBACK[0],
    ):
        _require(reading is None or isinstance(reading, Reading))
        self._append(
            Attempt(
                code,
                side,
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                result,
                observation,
                reading,
                note,
                discovery,
                readback,
            )
        )

    def _private(self):
        return {
            "format": "adam-qualification-session/1",
            "version": __version__,
            "source": self.source,
            "models": list(self.models),
            "bindings": list(self._keys),
            "attempts": [asdict(a) for a in self._attempts],
        }

    def save(self, path):
        doc = self._private()
        doc["checksum"] = _checksum(doc)
        _write(path, json.dumps(doc, ensure_ascii=False))

    @classmethod
    def resume(cls, path, channels, source):
        session = cls(channels, source)
        path = Path(path)
        if not path.is_file():
            raise ValueError("Choose a private session file.")
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        _require(len(data) <= MAX_BYTES)
        try:
            doc = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
            _require(type(doc) is dict and doc.pop("checksum") == _checksum(doc))
            attempts = doc.pop("attempts")
            _require(type(attempts) is list and len(attempts) <= MAX_RECORDS)
            if doc != {k: v for k, v in session._private().items() if k != "attempts"}:
                raise ValueError
            for item in attempts:
                if item["reading"] is not None:
                    if item["reading"]["panel"] is not None:
                        _require(type(item["reading"]["panel"]) is list)
                        item["reading"]["panel"] = tuple(item["reading"]["panel"])
                    item["reading"] = Reading(**item["reading"])
                session._append(Attempt(**item))
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            raise ValueError(
                "Check the session file, app version, source and monitor order."
            ) from None
        return session

    def _rows(self):
        for case in CASES:
            for index, side in enumerate(self.sides):
                base = {
                    "case": case.code,
                    "check": case.title,
                    "side": side,
                    "model": self.models[index],
                }
                attempts = self.history(case.code, side)
                for i, item in enumerate(attempts or (None,), 1):
                    yield {
                        **base,
                        "attempt": i if item else 0,
                        "recorded_utc": item.recorded_utc if item else "",
                        "result": item.result if item else "NOT RUN",
                        "automatic_search": item.discovery if item and case.code == "H01" else "",
                        "operator_readback": item.readback
                        if item and case.code in LED_CASES
                        else "",
                        "observation": item.observation if item else "",
                        "channel": item.reading.describe() if item and item.reading else "",
                    }

    def export(self, path, kind):
        """Rebuild reports from fixed public fields. Never expose bindings or notes."""
        rows = list(self._rows())
        scope = "Operator log" if self.source == "LAN" else "Hardware NOT RUN"
        meta = {
            "version": __version__,
            "source": self.source,
            "scope": scope,
            "acoustics": "NOT RUN",
        }
        if kind == "json":
            text = json.dumps(
                {"format": "adam-qualification-report/1", **meta, "rows": rows},
                indent=2,
                ensure_ascii=False,
            )
        elif kind == "csv":
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=[*meta, *rows[0]], lineterminator="\n")
            writer.writeheader()
            writer.writerows({**meta, **row} for row in rows)
            text = stream.getvalue()
        elif kind == "html":
            heading = f"ADAM Controller {__version__} · {self.source} · {scope}"
            labels = "".join(f"<th>{escape(k)}</th>" for k in rows[0])
            body = "".join(
                "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row.values()) + "</tr>"
                for row in rows
            )
            text = (
                "<!doctype html><html lang=en><meta charset=utf-8><title>Qualification log</title>"
                "<style>body{font:15px system-ui}table{border-collapse:collapse}"
                "th,td{padding:.5em;text-align:left;border:1px solid #aaa}"
                "tbody tr:nth-child(odd){background:#eff7f5}</style>"
                f"<h1>{escape(heading)}</h1><p>Acoustics NOT RUN · Operator results by attempt.</p>"
                f"<table><thead><tr>{labels}</tr></thead><tbody>{body}</tbody></table></html>"
            )
        else:
            raise ValueError("Choose HTML, CSV or JSON.")
        _write(path, text)


def _checksum(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _write(path, text):
    payload = (text.rstrip("\n") + "\n").encode("utf-8")
    _require(len(payload) <= MAX_BYTES)
    with Path(path).open("xb") as stream:
        stream.write(payload)
