"""Offline firmware comparisons. Only ADAM Control can offer an applicable update."""

import json
import os
import re
import sys
from pathlib import Path

from .firmware import build_time
from .models import SUB_PRO

DOWNLOADS = "https://downloads.adam-audio.com/home"
CHANGE_LOG = "https://www.adam-audio.com/en/adam-control-version-change-log/"
HOW_TO = (
    "Get ADAM Control from The Collective for Windows or macOS. Mute the source and close "
    "this controller. Connect over Ethernet and check Global Settings in ADAM Control for an "
    "update offer. Keep power and Ethernet connected. Check voicing and levels before playback."
)
CAUTION = "Connecting ADAM Control can select Ext on A Series and bypass the rear Level knob."
# Dated, offline fallback from the installed 1.0.2 index and ADAM's release notes.
# These are package identifiers. They are never treated as the latest available release.
_REFERENCE = {"aseries": "0x12BEC6C0", "subpro": "1.0.3"}
_REFERENCE_NAME = "ADAM Control 1.0.2 reference (2026-12-16)"
_LOCAL_SOURCE = "Local ADAM Control package"


def _index_path():
    if sys.platform == "win32" and os.environ.get("ProgramFiles"):
        root = Path(os.environ["ProgramFiles"]) / "ADAM Control" / "resources"
    elif sys.platform == "darwin":
        root = Path("/Applications/ADAM Control.app/Contents/Resources/resources")
    else:
        return None
    return root / "firmware" / "index.json"


def _package_id(key, path):
    """Read just one short identifier. Never follow a filename from the manifest."""
    if path is None:
        return None
    try:
        if not path.is_file():
            return None
        with path.open("rb") as source:
            raw = source.read(8193)
        if len(raw) > 8192:
            return None
        index = json.loads(raw)
        value = index.get(key) if isinstance(index, dict) else None
        if not isinstance(value, str):
            return None
        if key == "aseries" and re.fullmatch(r"0[xX][0-9a-fA-F]{8}", value):
            build_time(int(value, 16))
            return f"0x{int(value, 16):08X}"
        if key == "subpro" and re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){2}", value):
            return value
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _compare(build, package):
    actual = build_time(int(build, 16))
    reference = build_time(int(package, 16))
    if actual < reference:
        return "older"
    return "match" if actual == reference else "newer"


def inventory_comparison(build_id, check):
    """Reuse a completed check. Never forward arbitrary source, message or file data."""
    package = check.get("package")
    if not isinstance(package, str) or not re.fullmatch(r"0x[0-9a-fA-F]{8}", package):
        return None, None
    if check.get("source") == _LOCAL_SOURCE:
        reference = "local"
    elif check.get("source") == _REFERENCE_NAME and package == _REFERENCE["aseries"]:
        reference = "dated"
    else:
        return None, None
    try:
        comparison = _compare(build_id, package)
    except ValueError:
        return None, None
    if comparison != check.get("comparison"):
        return None, None
    return comparison, reference


def firmware_check(profile, fields):
    """Only called for recognized live hardware. No network or update actions."""
    key = "subpro" if profile.family == SUB_PRO else "aseries"
    local = _package_id(key, _index_path())
    package = local or _REFERENCE[key]
    source = _LOCAL_SOURCE if local else _REFERENCE_NAME
    status = "unknown"
    message = "Application build unavailable. Check for an update in ADAM Control."
    if profile.a7v and fields.get("Firmware ID"):
        # Both fields come from the same validated A7V application reply.
        status = _compare(fields["Firmware ID"], package)
        if status == "older":
            message = "LAN build predates this package. Check for an update in ADAM Control."
        elif status == "match":
            message = "LAN build matches this package. A newer release may exist."
        else:
            message = "LAN build is newer than this package. Check ADAM Control for current offers."
    return {
        "comparison": status,
        "message": message,
        "package": package,
        "source": source,
        "downloads": DOWNLOADS,
        "change_log": CHANGE_LOG,
        "instructions": HOW_TO + " " + CAUTION,
    }
