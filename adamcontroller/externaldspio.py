"""Bounded local file IO for external-DSP semantic interchange."""

import json
from pathlib import Path

from .externaldsp import describe, validate

MAX_BYTES = 128 * 1024
_INVALID = "Choose an intact external-DSP interchange file exported by ADAM Controller."


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError(_INVALID)
    return value


def _local(path):
    path = Path(path)
    if str(path).replace("\\", "/").startswith("//") or ":" in path.name:
        raise ValueError("Choose a local external-DSP interchange file.")
    return path


def load(path):
    """Read one bounded UTF-8 document without exposing its local path in errors."""
    try:
        path = _local(path)
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except (OSError, ValueError):
        raise OSError("Could not read the external-DSP interchange file.") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("External-DSP interchange files must fit in 128 KiB.")
    if raw.count(b"{") > 96 or raw.count(b"[") > 48:
        raise ValueError(_INVALID)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    return validate(value)


def save(path, plan, *, text=False):
    """Create a new JSON or text preview; never overwrite any existing file."""
    checked = validate(plan)
    data = describe(checked) if text else json.dumps(checked, indent=2, ensure_ascii=False)
    with _local(path).open("x", encoding="utf-8") as output:
        output.write(data + "\n")
