"""The A7V application build reported to ADAM Control during a normal connection."""

import re
from datetime import datetime
from struct import Struct

# This is the single application query observed on both firmware generations.
# The standard AES70 component list reports a separate bootloader on these monitors.
APPLICATION_OBJECT = 0x03050023
APPLICATION_METHOD = (3, 4)
APPLICATION_SELECTOR = b"\x04"
FIRMWARE_FIELDS = ("Application firmware", "Firmware ID")
_RECORD = Struct("!IIII")


def decode_application(count: int, data: bytes) -> tuple[str, str]:
    """Accept only the observed four-word reply. Its build carries no timezone."""
    if count != 4 or len(data) != _RECORD.size:
        raise ValueError("Unexpected A7V application record size or parameter count")
    marker, version, build, selector = _RECORD.unpack(data)
    if (marker, version, selector) != (0x80000000, 1, 4):
        raise ValueError("Unrecognized A7V application record")
    return build_time(build).isoformat(sep=" "), f"0x{build:08X}"


def build_time(build: int) -> datetime:
    # Packed calendar fields matched both the vendor state and update manifest.
    # Validate the calendar before displaying either the timestamp or its ID.
    try:
        timestamp = datetime(
            2020 + (build >> 26),
            (build >> 22) & 0xF,
            (build >> 17) & 0x1F,
            (build >> 12) & 0x1F,
            (build >> 6) & 0x3F,
            build & 0x3F,
        )
    except ValueError as exc:
        raise ValueError("Invalid A7V application build timestamp") from exc
    return timestamp


def application_version(fields, model):
    """Validate both decoded fields before using an application observation."""
    build = fields.get("Application firmware")
    identifier = fields.get("Firmware ID")
    if not build and not identifier:
        return None, None
    if (
        model != "A7V"
        or not re.fullmatch(r"0x[0-9a-fA-F]{8}", identifier or "")
        or build_time(int(identifier, 16)).isoformat(" ") != build
    ):
        raise ValueError("Inconsistent application build date and ID.")
    return build, f"0x{int(identifier, 16):08X}"


def component_versions(fields):
    components = fields.get("Firmware components")
    versions = {}
    if components and components != "Empty list":
        if len(components) > 4096:
            raise ValueError("Oversized firmware component list.")
        for part in components.split(","):
            match = re.fullmatch(r"\s*#([0-9]{1,5})\s+([0-9]{1,10}(?:\.[0-9]{1,10}){2})\s*", part)
            if not match:
                raise ValueError("Invalid firmware component version.")
            number = int(match[1])
            if number in versions:
                raise ValueError("Duplicate firmware component.")
            versions[number] = match[2]
    return versions
