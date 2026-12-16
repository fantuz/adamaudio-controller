"""Read standard AES70 settings only for exact classes in a device's own block list.

See https://docs.deuso.de/AES70-OCC/Control%20Classes.html . No role-based unit
guesses, vendor subclasses, variable-length data, setters or identification calls.
"""

from math import isfinite
from struct import unpack

_ENUMS = {
    "1.1.1.1.1": {0: "False", 1: "True"},
    "1.1.1.2": {1: "Muted", 2: "Unmuted"},
    "1.1.1.3": {1: "Non-inverted", 2: "Inverted"},
}
# Definition level, big-endian value type, unit.
_SETTINGS = {
    **{f"1.1.1.1.{i}": (5, fmt, " raw") for i, fmt in enumerate("BbhiqBHIQfd", 1)},
    "1.1.1.2": (4, "B", ""),
    "1.1.1.3": (4, "B", ""),
    "1.1.1.4": (4, "H", " raw"),
    "1.1.1.5": (4, "f", " dB"),
    "1.1.1.7": (4, "f", " s"),
}


def setting_method(class_id):
    spec = _SETTINGS.get(class_id)
    return (spec[0], 1) if spec else None


def decode_setting(class_id, count, data):
    if class_id not in _SETTINGS or count not in (1, 3):
        raise ValueError("Unsupported setting class or parameter count")
    _, fmt, unit = _SETTINGS[class_id]
    values = unpack(f"!{count}{fmt}", data)
    value = values[0]
    if class_id in _ENUMS:
        if count != 1 or value not in _ENUMS[class_id]:
            raise ValueError("Invalid setting state")
        return _ENUMS[class_id][value]
    if not all(isfinite(n) for n in values):
        raise ValueError("Non-finite setting or limit")

    def number(n):
        return str(n) if isinstance(n, int) else f"{n:.7g}"

    text = number(value) + unit
    if count == 3:
        low, high = values[1:]
        if not low <= value <= high:
            raise ValueError("Setting outside reported limits")
        text += f" (range {number(low)} to {number(high)})"
    return text
