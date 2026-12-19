"""Read anonymous firmware snapshots as historical evidence, entirely offline."""

import json
from pathlib import Path

from .firmware import application_version, component_versions
from .inventory import FRESH_SECONDS
from .models import PROFILES

FORMAT = "adam-controller/firmware-inventory-1"
MAX_BYTES = 64 * 1024
_INVALID = "Choose an intact anonymous firmware inventory report."
_PROFILES = {p.model: p for p in PROFILES}
_FIELDS = {"format", "expires_after_seconds", "replay", "slots"}
_VERSIONS = {"application", "build_id", "bootloader", "comparison", "reference"}
_TEXT = {"model", "profile", "support", "source", "status"} | _VERSIONS
_SLOT = {"slot", "age_seconds"} | _TEXT


def _require(condition):
    if not condition:
        raise ValueError(_INVALID)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _check_package(row):
    verdict, reference = row["comparison"], row["reference"]
    if verdict is None and reference is None:
        return
    _require(row["build_id"] is not None and row["source"] == "LAN UDP")
    _require(verdict in ("older", "match", "newer") and reference in ("local", "dated"))
    # Format 1 records no local package ID. Never consult the importing PC's
    # package. Only the dated reference has a fixed, independently checkable ID.
    if reference == "dated":
        build = int(row["build_id"], 16)
        dated = 0x12BEC6C0  # v2.7.0, ADAM Control 1.0.2
        expected = "older" if build < dated else "newer" if build > dated else "match"
        _require(verdict == expected)


def _check_reading(row, profile):
    status, boot = row["status"], row["bootloader"]
    app, build = row["application"], row["build_id"]
    query = profile.a7v and row["source"] != "LAN TCP"
    # Invalid components can coexist with a valid application, and an invalid
    # application can still have a valid bootloader. Check them independently.
    if status == "Invalid components":
        _require(boot is None)
    elif query:
        _require(status in ("Reported", "Not reported", "Invalid application"))
    else:
        _require(status == "No application query")
    if boot is not None:
        fields = {"Firmware components": f"#0 {boot}"}
        _require(component_versions(fields) == {0: boot})
        # Explorer renders three unsigned 32-bit words as unpadded decimal.
        for part in boot.split("."):
            _require(int(part) <= 0xFFFFFFFF and part == str(int(part)))
    if app is None and build is None:
        _require(status != "Reported")
    else:
        _require(query and status in ("Reported", "Invalid components"))
        fields = {"Application firmware": app, "Firmware ID": build}
        _require(application_version(fields, profile.model) == (app, build))
    _check_package(row)


def _check_slot(row, index):
    _require(type(row) is dict and row.keys() == _SLOT)
    _require(type(row["slot"]) is int and row["slot"] == index)
    _require(all(row[k] is None or type(row[k]) is str for k in _TEXT))
    source, age, status = row["source"], row["age_seconds"], row["status"]
    _require(source in (None, "Demo", "LAN UDP", "LAN TCP"))
    _require(age is None or (type(age) is int and 0 <= age <= 2**63 - 1))
    profile = _PROFILES.get(row["model"])
    if profile is None:
        _require(row["model"] is row["profile"] is row["support"] is None)
    else:
        _require(age is not None and source is not None and row["profile"] == profile.family)
        support = "Read-only AES70 preview" if source == "LAN TCP" else profile.support
        _require(row["support"] == support)

    if age is None:
        _require(source is None and status in ("Not read", "Reading", "No reply"))
    elif age >= FRESH_SECONDS:
        _require(status == "Stale")
    elif status in ("Reading", "No reply"):
        pass  # A refresh keeps the previous identity and age, but no versions.
    elif profile is None:
        _require(status == "Unknown device")
    else:
        _check_reading(row, profile)
        return
    _require(all(row[key] is None for key in _VERSIONS))


def validate_report(value: dict) -> dict:
    """Return an independent snapshot, preserving the age at export."""
    _require(type(value) is dict and value.keys() == _FIELDS)
    _require(type(value["format"]) is str and value["format"] == FORMAT)
    ttl, replay, slots = value["expires_after_seconds"], value["replay"], value["slots"]
    _require(type(ttl) is int and ttl == FRESH_SECONDS and type(replay) is bool)
    _require(type(slots) is list and len(slots) in (1, 2))
    for index, row in enumerate(slots, 1):
        _check_slot(row, index)
    sources = {row["source"] for row in slots if row["source"]}
    _require("Demo" not in sources or sources == {"Demo"})
    if replay:
        _require(len(slots) == 2 and sources == {"Demo"})
        _require(all(row["model"] == "A7V" for row in slots))
    # All values inside each validated slot are immutable scalars.
    return {**value, "slots": [dict(row) for row in slots]}


def load_report(path) -> dict:
    """Read at most one byte beyond the limit and keep private input out of errors."""
    try:
        path = Path(path)
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except (OSError, ValueError):
        raise OSError("Could not read the firmware inventory file.") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("Firmware inventory files must fit in 64 KiB.")
    # No valid field contains a bracket or brace. Bound nesting before the
    # decoder runs to one root, the slots list and at most two slot objects.
    _require(raw.count(b"{") <= 3 and raw.count(b"[") <= 1)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    return validate_report(value)
