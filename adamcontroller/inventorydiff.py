"""Compare anonymous inventory evidence by position, without device access."""

import json
from itertools import zip_longest
from pathlib import Path

from .inventoryfile import validate_report

NOTICE = (
    "Compared by slot number only. Check the monitor order. Anonymous reports cannot "
    "confirm device identity or the latest firmware."
)


def _basis(before, after, different_replay):
    if before is None or after is None:
        return "unknown", "Slot missing from one report"
    if different_replay:
        return "incompatible", "Replay and ordinary readings"
    if not before["model"] or not after["model"]:
        return "unknown", "Missing model evidence"
    if before["model"] != after["model"]:
        return "incompatible", "Different models"
    if before["source"] != after["source"]:
        return "incompatible", "Different sources"
    return None, "Same model and source"


def _verdict(before, after, key, blocked):
    if blocked:
        return blocked
    if before[key] is None or after[key] is None:
        return "unknown"
    return "match" if before[key] == after[key] else "changed"


def compare_reports(before, after):
    """Keep position even if a slot is missing. Never infer a device or update."""
    before, after = validate_report(before), validate_report(after)
    slots = []
    for index, (left, right) in enumerate(zip_longest(before["slots"], after["slots"]), 1):
        blocked, reason = _basis(left, right, before["replay"] != after["replay"])
        slots.append(
            {
                "slot": index,
                "before": left,
                "after": right,
                "reason": reason,
                "application": _verdict(left, right, "build_id", blocked),
                "bootloader": _verdict(left, right, "bootloader", blocked),
            }
        )
    return {
        "format": "adam-controller/firmware-comparison-1",
        "alignment": "slot",
        "before_replay": before["replay"],
        "after_replay": after["replay"],
        "slots": slots,
    }


def save_comparison(path, report):
    """Only write a fresh file. Source reports and earlier comparisons are protected."""
    data = json.dumps(report, indent=2) + "\n"
    with Path(path).open("x", encoding="utf-8") as output:
        output.write(data)


def describe_reading(item, replay):
    if item is None:
        return "Slot absent"
    source = "Demo replay" if replay else item["source"] or "No source"
    model = item["model"] or "Unknown model"
    age = item["age_seconds"]
    timing = "" if age is None else f" · age {age} s"
    return f"{model} · {source} · {item['status']}{timing}"


def version_text(item, key):
    if not item or not item[key]:
        return "Unknown"
    if key == "application":
        return f"{item[key]} ({item['build_id']})"
    return item[key]


def format_comparison(report):
    lines = [NOTICE, "Saved ages refer to the time of export."]
    for slot in report["slots"]:
        lines.append(f"Slot {slot['slot']} · {slot['reason']}")
        for side in ("before", "after"):
            description = describe_reading(slot[side], report[side + "_replay"])
            lines.append(f"  {side.title()}  {description}")
        for key in ("application", "bootloader"):
            before = version_text(slot["before"], key)
            after = version_text(slot["after"], key)
            lines.append(f"  {key.title()}  {slot[key]}  {before} -> {after}")
    return "\n".join(lines)
