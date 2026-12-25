"""Portable, offline room sessions. No hardware names, paths or raw audio."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import __version__
from .acoustics import Measurement
from .roomreport import Take, _numeric, measurement_record

FORMAT = "adamaudio-controller/room-session"
LEGACY = "adamaudio-controller/room"
TAGS = ("Untagged", "Pure", "UNR", "Ext")
POSITIONS = ("Seat", "20 cm left", "20 cm right", "20 cm forward", "20 cm back")
MAX_TAKES = 120
MAX_BYTES = 48 * 1024 * 1024


@dataclass(frozen=True)
class Session:
    history: tuple[Take, ...]
    simulated: bool
    selected: int

    @property
    def latest(self):
        return {t.key: t for t in self.history}


def pack_take(take):
    record = measurement_record(take)
    record["captured_at"] = take.captured_at
    return json.dumps(record, default=_numeric, allow_nan=False, separators=(",", ":"))


def _checksum(records, simulated, selected):
    # Detect accidental changes to the source flag as well as the readings.
    digest = hashlib.sha256(f"{simulated}:{selected}\n".encode())
    for record in records:
        digest.update(record.encode())
    return digest.hexdigest()


def session_bytes(records, simulated, selected):
    """Reuse serialized takes so automatic recovery only encodes the new take."""
    if not 1 <= len(records) <= MAX_TAKES or not 0 <= selected < len(records):
        raise ValueError("Choose a non-empty session with at most 120 takes.")
    header = dict(
        format=FORMAT,
        schema=1,
        version=__version__,
        simulated=simulated,
        selected=selected,
        checksum=_checksum(records, simulated, selected),
    )
    text = json.dumps(header)[:-1] + ',"measurements":[' + ",".join(records) + "]}\n"
    data = text.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("Session exceeds 48 MiB.")
    return data


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("Invalid measurement value.")
    return float(value)


def _array(values, shape, limit=1000):
    if not isinstance(values, list):
        raise ValueError("Expected measurement points.")
    # Reading the original JSON types avoids accepting strings and booleans as dB.
    a = np.asarray(values, dtype=object)
    if a.shape != shape or any(type(x) not in (int, float) for x in a.flat):
        raise ValueError("Incorrect measurement dimensions or sample types.")
    a = a.astype(float)
    if not np.isfinite(a).all() or np.any(abs(a) > limit):
        raise ValueError("Unexpected range in measurement points.")
    a.flags.writeable = False
    return a


def _unpack(record):
    if not isinstance(record, dict):
        raise ValueError("Invalid session entry.")
    d = dict(record)
    position, tag = d.pop("position"), d.pop("tag")
    level = _number(d.pop("sweep_dbfs"), -90, -12)
    corrected = d.pop("corrected")
    stamp = d.pop("captured_at", "")
    if stamp != "" and (
        not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo != timezone.utc
    ):
        raise ValueError("Invalid capture time.")
    if position not in POSITIONS or tag not in TAGS or type(corrected) is not bool:
        raise ValueError("Invalid room setup.")
    side, rate = d["side"], d["rate"]
    if side not in ("Left", "Right", "Both") or type(rate) is not int or rate not in (44100, 48000):
        raise ValueError("Invalid speaker or sample rate.")
    axes = {
        "frequency_hz": np.geomspace(20, 20000, 241),
        "impulse_ms": np.arange(-round(rate * 0.002), round(rate * 0.06)) * 1000 / rate,
        "decay_ms": np.arange(501),
        "waterfall_ms": np.arange(0, 301, 20),
    }
    for name, axis in axes.items():
        d[name] = _array(d[name], axis.shape, 20000)
        if not np.allclose(axis, d[name], atol=1e-7, rtol=0):
            raise ValueError("Incompatible measurement axes.")
    for name, shape, bound in (
        ("response_db", (241,), 1000),
        ("phase_deg", (241,), 180),
        ("impulse", axes["impulse_ms"].shape, 1000),
        ("decay_db", (501,), 180),
        ("waterfall_db", (16, 241), 1000),
    ):
        d[name] = _array(d[name], shape, bound)
    if type(d["polarity"]) is not int or (
        (side == "Both" and (d["delay_ms"] is not None or d["polarity"] != 0))
        or (side != "Both" and d["polarity"] not in (-1, 1))
    ):
        raise ValueError("Invalid arrival or polarity.")
    if side != "Both":
        _number(d["delay_ms"], -30, 30)
    for key in ("level_dbfs", "noise_dbfs", "peak_dbfs"):
        _number(d[key], -180, 6)
    _number(d["snr_db"], -200, 200)
    _number(d["clock_ppm"], -2001, 2001)
    warnings = d["warnings"]
    if (
        not isinstance(warnings, list)
        or len(warnings) > 16
        or any(
            not isinstance(x, str) or not x or not x.isprintable() or len(x) > 240 for x in warnings
        )
    ):
        raise ValueError("Invalid measurement quality information.")
    d["warnings"] = tuple(warnings)
    if not isinstance(d["reflections"], list) or len(d["reflections"]) > 5:
        raise ValueError("Invalid reflection list.")
    d["reflections"] = tuple(
        (_number(t, 0, 50), _number(db, -180, 180)) for t, db in d["reflections"]
    )
    return Take(position, tag, level, corrected, Measurement(**d), stamp)


def _unique(fields):
    obj = dict(fields)
    if len(obj) != len(fields):
        raise ValueError("Duplicate keys in session.")
    return obj


def read_session(path, *, require_native=False):
    """Validate every take before allowing a session to replace the displayed data."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Session exceeds 48 MiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.get("format") not in (FORMAT, LEGACY)
            or type(data["schema"]) is not int
            or data["schema"] != 1
            or type(data["simulated"]) is not bool
        ):
            raise ValueError("Open a room session or full room JSON report.")
        if require_native and data["format"] != FORMAT:
            raise ValueError("Open the original full .adamroom session. Import reports as JSON.")
        items = data["measurements"]
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_TAKES:
            raise ValueError("Expected 1–120 room measurements.")
        selected = data["selected"] if data["format"] == FORMAT else len(items) - 1
        if type(selected) is not int or not 0 <= selected < len(items):
            raise ValueError("Invalid session selection.")
        takes = tuple(_unpack(item) for item in items)
        if len({t.setup[1:] for t in takes}) != 1:
            raise ValueError("Inconsistent measurement setup in session.")
        if data["format"] == FORMAT:
            records = (json.dumps(item, separators=(",", ":"), allow_nan=False) for item in items)
            if data.get("checksum") != _checksum(records, data["simulated"], selected):
                raise ValueError("Room session integrity check failed.")
        return Session(takes, data["simulated"], selected)
    except (KeyError, TypeError, UnicodeError, OverflowError, RecursionError, json.JSONDecodeError):
        raise ValueError("Invalid or incomplete room session.") from None
