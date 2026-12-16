"""Read-only AES70 sensor types and OCP.1 GetReading reply decoders.

Class definitions: https://docs.deuso.de/AES70-OCC/
Wire types: https://github.com/DeutscheSoft/AES70.js/tree/master/src/controller/ControlClasses
"""

from math import isfinite
from struct import Struct

from .oca import format_byte_count

# Exact IDs only. Never select a method by role, prefix or object number.
# Each entry contains the definition level, wire format and display unit.
_BOOLEAN = "1.1.2.1.1"
_POWER = "1.1.2.11"
_FLOATS = Struct("!3f")
_READINGS = {
    _BOOLEAN: (5, Struct("!B"), ""),
    "1.1.2.1.2": (5, Struct("!3b"), ""),
    "1.1.2.1.3": (5, Struct("!3h"), ""),
    "1.1.2.1.4": (5, Struct("!3i"), ""),
    "1.1.2.1.5": (5, Struct("!3q"), ""),
    "1.1.2.1.6": (5, Struct("!3B"), ""),
    "1.1.2.1.7": (5, Struct("!3H"), ""),
    "1.1.2.1.8": (5, Struct("!3I"), ""),
    "1.1.2.1.9": (5, Struct("!3Q"), ""),
    "1.1.2.1.10": (5, _FLOATS, ""),
    "1.1.2.1.11": (5, Struct("!3d"), ""),
    "1.1.2.2": (4, _FLOATS, " dB"),
    "1.1.2.2.1": (4, _FLOATS, " dB"),  # Inherits GetReading from OcaLevelSensor.
    "1.1.2.3": (4, _FLOATS, " s"),
    "1.1.2.4": (4, _FLOATS, " Hz"),
    "1.1.2.5": (4, _FLOATS, " °C"),
    "1.1.2.7": (4, _FLOATS, " V"),
    "1.1.2.8": (4, _FLOATS, " A"),
    "1.1.2.10": (4, _FLOATS, " dB"),
    _POWER: (4, Struct("!4f"), " W"),
}


def reading_method(class_id: str) -> tuple[int, int] | None:
    """Return a known GetReading method, or None for any other class."""
    spec = _READINGS.get(class_id)
    return (spec[0], 1) if spec else None


def _number(value: int | float) -> str:
    return str(value) if isinstance(value, int) else f"{value:.7g}"


def decode_reading(class_id: str, count: int, data: bytes) -> str:
    """Reject ambiguous replies. A level has no assumed acoustic reference."""
    spec = _READINGS.get(class_id)
    if spec is None:
        raise ValueError("Unsupported sensor class")
    _, codec, unit = spec
    if not isinstance(data, bytes) or len(data) != codec.size:
        raise ValueError(f"Expected {format_byte_count(codec.size)} for GetReading")
    values = codec.unpack(data)
    if type(count) is not int or count != len(values):
        raise ValueError(f"Expected {len(values)} GetReading parameters")
    if class_id == _BOOLEAN:
        if values[0] not in (0, 1):
            raise ValueError("Invalid Boolean reading")
        return "True" if values[0] else "False"

    if not all(isfinite(v) for v in values):
        raise ValueError("Non-finite sensor reading or limit")
    suffix = ""
    if class_id == _POWER:
        value, factor, low, high = values
        if not 0 <= factor <= 1:
            raise ValueError("Power factor must be between 0 and 1")
        suffix = f" · power factor {_number(factor)}"
    else:
        value, low, high = values
    if not low <= value <= high:
        raise ValueError("Sensor reading and reported limits are inconsistent")
    return f"{_number(value)}{unit} (range {_number(low)} to {_number(high)}{unit}){suffix}"
