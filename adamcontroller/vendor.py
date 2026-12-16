"""Read the selected ADAM Control system without modifying it or using its endpoints."""

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import active_model

_MAX_BYTES = 4 * 1024 * 1024
_STATE = Path("com.adam-audio.adam-control") / "system-configuration" / "system-state-internal.json"


@dataclass(frozen=True)
class Profile:
    """A Series delay in integer tenths of a millisecond and a display-only gain in dB."""

    delay: int | None
    gain: float | None


@dataclass(frozen=True)
class Device:
    position: str
    serial: str = field(repr=False)
    firmware: str
    profiles: dict[str, Profile]
    model: str = "A7V"


@dataclass(frozen=True)
class Layout:
    name: str = field(repr=False)
    layout: str
    mode: str
    devices: dict[str, Device]

    def match(self, serial: str, model: str = "A7V") -> Device | None:
        """Require the exact hardware serial and a matching A Series model."""
        canonical = active_model(model)
        return next(
            (d for d in self.devices.values() if d.serial == serial and d.model == canonical),
            None,
        )


def _directory(key, fallback):
    value = Path(os.environ.get(key, ""))
    return value if value.is_absolute() else Path.home() / fallback


def default_path() -> Path:
    """Look for the active state only. The separately saved layout can be stale."""
    if sys.platform == "win32":
        return _directory("APPDATA", "AppData/Roaming") / _STATE
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support" / _STATE
    config = _directory("XDG_CONFIG_HOME", ".config") / _STATE
    data = _directory("XDG_DATA_HOME", ".local/share") / _STATE
    return data if not config.exists() and data.is_file() else config


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field.")
        result[key] = value
    return result


def _invalid_number(value):
    raise ValueError("Non-finite JSON number.")


def _object(value):
    return value if isinstance(value, dict) else {}


def _text(value, fallback=""):
    return (
        value
        if isinstance(value, str) and 0 < len(value) <= 256 and value.isprintable()
        else fallback
    )


def _firmware(value):
    try:
        if value and datetime.fromisoformat(value).isoformat(" ") == value:
            return value
    except ValueError:
        pass
    return ""


def _number(profile, key, low, high):
    group = _object(profile.get(key))
    value = group.get(key)
    if type(value) not in (int, Decimal) or not low <= value <= high:
        return None
    # Reject a field with incompatible declared units or ranges.
    for name, limit in ((f"min_{key}", low), (f"max_{key}", high)):
        bound = group.get(name, limit)
        if type(bound) not in (int, Decimal) or bound != limit:
            return None
    return value


def _profiles(raw):
    result = {}
    # The manual filter bank and SoundID data have no direct backplate mapping.
    for name in ("Flat", "Manual"):
        item = _object(_object(raw).get(name.lower()))
        ms = _number(item, "delay", 0, 10)
        gain = _number(item, "gain", -60, 12)
        delay = None
        if ms is not None:
            steps = int(ms * 10)
            if ms == Decimal(steps).scaleb(-1):
                delay = steps
        if delay is not None or gain is not None:
            result[name] = Profile(delay, float(gain) if gain is not None else None)
    return result


def load(path: Path | str | None = None) -> Layout:
    """Read schema 2 Left and Right A Series monitors in the selected system only."""
    source = default_path() if path is None else Path(path)
    try:
        with source.open("rb") as stream:
            raw = stream.read(_MAX_BYTES + 1)
    except OSError:
        raise OSError("Could not read the ADAM Control system file.") from None
    if len(raw) > _MAX_BYTES:
        raise ValueError("ADAM Control system file exceeds 4 MiB.")
    try:
        doc = json.loads(
            raw.decode("utf-8-sig"),
            parse_float=Decimal,
            parse_constant=_invalid_number,
            object_pairs_hook=_unique,
        )
    except (ValueError, InvalidOperation, RecursionError):
        raise ValueError("Invalid ADAM Control JSON.") from None
    version = _object(doc).get("schemaVersion")
    if type(version) is not int or version != 2:
        raise ValueError("Choose an ADAM Control system file with schema version 2.")
    data = _object(doc.get("data"))
    name = _text(data.get("selectedSystem"))
    system = _object(_object(data.get("systems")).get(name))
    if not name.strip() or not system:
        raise ValueError("No selected system found in ADAM Control.")

    positions = _object(system.get("devicesByPosition"))
    calibration = _object(system.get("calibrationProfilesByPosition"))
    seen = set()
    devices = {}
    for position, raw_device in positions.items():
        device = _object(raw_device)
        serial = _text(device.get("serialNumber"))
        if serial and serial in seen:
            raise ValueError("Multiple ADAM Control positions have the same serial number.")
        if serial:
            seen.add(serial)
        model = active_model(_text(device.get("model")))
        if position not in ("Left", "Right") or not model:
            continue
        if not serial or serial != serial.strip():
            raise ValueError(f"The {model} position is missing a valid serial number.")
        devices[position] = Device(
            position,
            serial,
            _firmware(_text(device.get("firmwareVersion"))),
            _profiles(calibration.get(position)),
            model,
        )
    if not devices:
        raise ValueError("The selected system has no Left or Right A Series monitor.")
    return Layout(
        name,
        _text(system.get("systemType"), "Unknown"),
        _text(system.get("calibrationMode"), "Unknown"),
        devices,
    )
