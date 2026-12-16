"""Offline comparison of two explorer snapshots, including private and redacted exports."""

import json
import re
from pathlib import Path

from .explorer import CONTROLS, EXTRA_CONTROLS, MAX_OBJECTS, MAX_REQUESTS
from .firmware import FIRMWARE_FIELDS
from .oca import class_name
from .subwoofer import properties

_MAX_BYTES = 8 * 1024 * 1024
_DEVICE = (
    "Manufacturer",
    "Model",
    "Model version",
    "Device revision",
    "OCA version",
    *FIRMWARE_FIELDS,
    "Firmware components",
)
_SETTINGS = tuple(value[0] for value in CONTROLS.values()) + tuple(
    value[2] for value in EXTRA_CONTROLS.values()
)
CATEGORIES = ("Setting", "Device", "Sensor", "Diagnostic", "Raw limits", "Object")
_INVALID = "Choose a valid JSON snapshot exported by the AES70 explorer."


def load_snapshot(path):
    """Read only a bounded local JSON file. Accept PowerShell's UTF-16 and UTF-8 BOM."""
    with Path(path).open("rb") as source:
        data = source.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("The snapshot exceeds the 8 MiB limit.")
    try:
        report = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ValueError(_INVALID) from exc
    _values(report)
    return report


def identity_match(a, b):
    """Match serial numbers when present, without returning either value."""

    def serial(report):
        value = report["fields"].get("Serial", "").strip().casefold()
        if report.get("redacted") or value == "[hidden]":
            return ""
        return value

    left, right = serial(a), serial(b)
    return left == right if left and right else None


def _text(value):
    if not isinstance(value, str) or len(value) > 16384:
        raise ValueError(_INVALID)
    # No newlines or terminal control sequences from a report in console output.
    return "".join(c if c.isprintable() else " " for c in value).strip()


def _number(value):
    if type(value) is not int or not 0 < value <= 0xFFFFFFFF:
        raise ValueError(_INVALID)
    return value


def _values(report):
    """Allowlist comparison fields. Never copy names, roles, addresses or request details."""
    if not isinstance(report, dict) or not isinstance(report.get("fields"), dict):
        raise ValueError(_INVALID)
    objects, requests = report.get("objects"), report.get("requests")
    limits = report.get("raw_limits", {})
    if (
        not isinstance(objects, list)
        or len(objects) > MAX_OBJECTS
        or not isinstance(requests, list)
        or len(requests) > MAX_REQUESTS
        or not isinstance(limits, dict)
        or type(report.get("simulated")) is not bool
    ):
        raise ValueError(_INVALID)
    _text(report.get("started"))
    _text(report["fields"].get("Serial", ""))
    rows = {}
    for group, keys in (("Setting", _SETTINGS), ("Device", _DEVICE)):
        for key in keys:
            value = _text(report["fields"].get(key, ""))
            if value:
                rows[group, key] = value
    for key in _SETTINGS:
        if key in limits:
            pair = limits[key]
            if (
                not isinstance(pair, list)
                or len(pair) != 2
                or any(type(n) is not int or abs(n) > 0xFFFFFFFF for n in pair)
                or pair[0] > pair[1]
            ):
                raise ValueError(_INVALID)
            rows["Raw limits", key] = f"{pair[0]} to {pair[1]}"
    filter_fields = {}
    filter_values = {}
    for obj in objects:
        if not isinstance(obj, dict):
            raise ValueError(_INVALID)
        ono = f"0x{_number(obj.get('ono')):08X}"
        cid = _text(obj.get("class_id"))
        version = _number(obj.get("version"))
        parent = _number(obj.get("parent"))
        if ("Object", ono) in rows or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", cid):
            raise ValueError(_INVALID)
        rows["Object", ono] = f"{class_name(cid)} · {cid} v{version} · parent 0x{parent:08X}"
        if cid.startswith("1.1.1.") and (setting := _text(obj.get("setting", ""))):
            name = f"{ono} {class_name(cid)}"
            rows["Setting", name] = setting
            for prop in properties(cid, version):
                code = ".".join(map(str, prop.method))
                filter_fields[obj["ono"], prop.name, code] = (name, setting)
        if cid == "1.1.2" or cid.startswith("1.1.2."):
            for key in ("reading", "status", "law"):
                if value := _text(obj.get(key, "")):
                    rows["Sensor", f"{ono} {key}"] = value
    rows["Diagnostic", "Source"] = "Demo" if report["simulated"] else "LAN"
    rows["Diagnostic", "Object enumeration"] = _text(report.get("enumeration"))
    notices = report.get("notices", [])
    if not isinstance(notices, list) or any(not isinstance(n, str) for n in notices):
        raise ValueError(_INVALID)
    rows["Diagnostic", "Explorer notices"] = " · ".join(_text(n) for n in notices) or "None"
    trim = report.get("last_trim")
    if trim is not None:
        if not isinstance(trim, dict):
            raise ValueError(_INVALID)
        rows["Diagnostic", "Last trim verification"] = _text(trim.get("status"))
    # Keep a timeout followed by a successful retry distinct from first-try success.
    for query in requests:
        if not isinstance(query, dict):
            raise ValueError(_INVALID)
        ono = _number(query.get("ono"))
        method = _text(query.get("method"))
        if not re.fullmatch(r"[0-9]+\.[0-9]+", method):
            raise ValueError(_INVALID)
        getter = _text(query.get("getter"))
        field = f"{getter} · 0x{ono:08X} · {method}"
        key = "Request", field
        reply = _text(query.get("result"))
        status = query.get("status_code")
        if status is not None and (type(status) is not int or not 0 <= status <= 255):
            raise ValueError(_INVALID)
        if status:
            reply += f" (OCA {status})"
        # Split a filter into comparable properties only when the existing public
        # setting contains the same value. Never compare roles or private payloads.
        if reply == "OK" and (match := filter_fields.get((ono, getter, method))):
            name, setting = match
            value = _text(query.get("detail", ""))
            display = f"Order {value}" if getter == "Order" else value
            if value and display in setting.split(" · "):
                filter_values.setdefault(name, {})[display] = (getter, value)
        rows[key] = f"{rows[key]} → {reply}" if key in rows else reply
    for name, parts in filter_values.items():
        # Keep the complete original setting if a partial log cannot explain it.
        setting = rows["Setting", name].split(" · ")
        if len(parts) == len(setting) and set(parts) == set(setting):
            del rows["Setting", name]
            for getter, value in parts.values():
                rows["Setting", f"{name} · {getter}"] = value
    return rows


def compare_reports(a, b):
    """Join by setting or object number rather than list order. None means absent."""
    left, right = _values(a), _values(b)
    result = []
    for group, key in sorted(left.keys() | right.keys()):
        before, after = left.get((group, key)), right.get((group, key))
        if group == "Request":
            # Keep failed request context without one extra row for every normal getter.
            if before in (None, "OK") and after in (None, "OK"):
                continue
            group = "Diagnostic"
        if before is None:
            status = "Missing in A"
        elif after is None:
            status = "Missing in B"
        else:
            status = "Same" if before == after else "Changed"
        result.append(dict(category=group, field=key, before=before, after=after, status=status))
    return sorted(result, key=lambda r: (r["status"] == "Same", CATEGORIES.index(r["category"])))
