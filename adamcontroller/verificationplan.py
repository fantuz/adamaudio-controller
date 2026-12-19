"""Prepare a per-slot review from anonymous reports without touching a device."""

import json
from pathlib import Path
from textwrap import fill

from .firmware import build_time
from .inventory import Inventory
from .inventorydiff import compare_reports, describe_reading
from .inventoryfile import validate_report
from .models import SUB_PRO

FORMAT = "adam-controller/verification-plan-1"
_INVALID = "Choose a complete offline verification plan."
_REVIEWS = ("reviewed", "attention")


def demo_reports():
    """Two repeatable observations. Only the second application changes."""
    from .explorer import Snapshot

    def pair(second_id):
        book = Inventory(2, clock=lambda: 0)
        for slot, build in enumerate((0x10443105, second_id)):
            book.finish(book.begin(slot), snapshot(build))
        return book.report()

    def snapshot(build):
        return Snapshot(
            "",
            simulated=True,
            transport="demo",
            fields={
                "Manufacturer": "Simulation",
                "Model": "A7V",
                "Application firmware": build_time(build).isoformat(" "),
                "Firmware ID": f"0x{build:08X}",
                "Firmware components": "#0 1.2.3",
            },
        )

    return pair(0x10443105), pair(0x10443106)


def _baseline(reading):
    if not reading or not reading["model"]:
        return (
            "Leave the profile unknown. A baseline needs a recognized model and source "
            "for this position before any component can be compared."
        )
    if reading["profile"] == SUB_PRO:
        return (
            "Sub PRO is read-only. Record bootloader component #0 separately. "
            "Its version cannot identify the installed application."
        )
    if reading["model"] != "A7V":
        return (
            "Keep this experimental profile read-only. Review documented object IDs, "
            "units and limits for this model. A7V evidence cannot qualify it."
        )
    if reading["source"] == "LAN TCP":
        return (
            "The read-only TCP preview can supply a bootloader. "
            "Leave the application build unknown."
        )
    return (
        "Check the A7V application date and firmware ID together. Keep bootloader #0 "
        "separate. A package match cannot establish the latest firmware."
    )


def _followup(before, change):
    if change and change["application"] == "incompatible":
        return (
            "Keep these reports separate. Check the slot order, model and source. "
            "Never combine replay, Demo or different LAN transports."
        )
    if change and (before is None or change["after"] is None):
        return (
            "A slot is missing. Look for a report covering this position. "
            "Do not substitute the other monitor."
        )
    records = (before, change["after"]) if change else (before,)
    if any(r["status"] in ("Stale", "Reading", "No reply", "Not read") for r in records):
        return (
            "Set aside expired, failed or unfinished readings. Use a separate report "
            "with evidence that was valid at export. Preserve the original."
        )
    if not change:
        return (
            "Choose a later inventory in the same slot order with the same model and "
            "source. A build date cannot establish observation order."
        )
    verdicts = (change["application"], change["bootloader"])
    if "changed" in verdicts:
        return (
            "Keep both reports and flag the changed component for review. "
            "A difference cannot prove an upgrade or identify the device."
        )
    if "unknown" in verdicts:
        return (
            "Leave missing or invalid evidence unknown. Compare only components "
            "reported independently for the same model, source and position."
        )
    return (
        "Matching component values describe these snapshots only. Check report order "
        "and keep separate evidence for settings and physical behavior."
    )


def _recovery(reading):
    if reading and reading["source"] == "Demo":
        return (
            "Keep simulated baselines separate for each slot. Review any simulated "
            "recovery against that slot alone. Hardware remains untested."
        )
    if reading and reading["model"] == "A7V" and reading["source"] == "LAN UDP":
        return (
            "Reserve a separate backup and independent readback for this monitor. "
            "Track gain, voicing, input, mute, sleep and knob position separately. "
            "A firmware report cannot restore settings."
        )
    return (
        "Preserve the original report and any gaps. Keep this review read-only. "
        "Leave recovery unverified without independent evidence for the same monitor."
    )


def _slot(index, before, replay, change, after_replay, reviews):
    status = "Before · " + describe_reading(before, replay)
    reading = before
    if change:
        after = change["after"]
        status += " / After · " + describe_reading(after, after_replay)
        status += f". Application {change['application']} · Bootloader {change['bootloader']}."
        conflict = change["application"] == "incompatible"
        if conflict or not before or not after or not before["model"] or not after["model"]:
            status += " " + change["reason"] + "."
        if conflict:
            reading = None
    else:
        status += ". No follow-up supplied."
    steps = []
    for key, title, detail in (
        (
            "identity",
            "Check the slot order",
            "Match the position to a private monitor list. Anonymous slots cannot "
            "establish identity or channel, even when the two models match.",
        ),
        ("baseline", "Check the baseline", _baseline(reading)),
        ("followup", "Review follow-up evidence", _followup(before, change)),
        ("recovery", "Plan recovery evidence", _recovery(reading)),
    ):
        step_id = f"slot-{index}-{key}"
        steps.append(
            {
                "id": step_id,
                "title": title,
                "detail": detail,
                "review": reviews.get(step_id, "pending"),
            }
        )
    return {
        "slot": index,
        "model": reading["model"] if reading else None,
        "source": reading["source"] if reading else None,
        "status": status,
        "steps": steps,
    }


def build_plan(before, after=None, *, reviews=None):
    """Review decisions describe the checklist only. Never infer a hardware pass."""
    before = validate_report(before)
    reviews = {} if reviews is None else reviews
    if type(reviews) is not dict or any(
        type(key) is not str or type(value) is not str or value not in _REVIEWS
        for key, value in reviews.items()
    ):
        raise ValueError("Use reviewed or attention for each selected step.")
    if after is None:
        slots = [
            _slot(row["slot"], row, before["replay"], None, False, reviews)
            for row in before["slots"]
        ]
    else:
        after = validate_report(after)
        slots = [
            _slot(row["slot"], row["before"], before["replay"], row, after["replay"], reviews)
            for row in compare_reports(before, after)["slots"]
        ]
    if reviews.keys() - {s["id"] for slot in slots for s in slot["steps"]}:
        raise ValueError("Choose a step from this plan.")
    return {
        "format": FORMAT,
        "hardware": "NOT RUN",
        "before": before,
        "after": after,
        "slots": slots,
    }


def _checked(plan):
    """Regenerate public text before printing or saving any mutable plan."""
    try:
        slots = plan["slots"]
        if type(slots) is not list or len(slots) not in (1, 2):
            raise ValueError
        reviews = {}
        for slot in slots:
            if type(slot["slot"]) is not int or len(slot["steps"]) != 4:
                raise ValueError
            for step in slot["steps"]:
                if step["review"] != "pending":
                    reviews[step["id"]] = step["review"]
        checked = build_plan(plan["before"], plan["after"], reviews=reviews)
        if plan != checked:
            raise ValueError
        return checked
    except (KeyError, ValueError, TypeError):
        raise ValueError(_INVALID) from None


def format_plan(plan):
    """Plain text for printing, with review marks separate from physical tests."""
    plan = _checked(plan)
    lines = [
        "ADAM Controller · Offline verification plan",
        "Hardware checks · NOT RUN",
        "Review marks cover preparation only. Ages refer to the time of export.",
    ]
    for slot in plan["slots"]:
        lines.extend(("", f"Slot {slot['slot']}", fill(slot["status"], width=78)))
        for step in slot["steps"]:
            lines.append(f"[{step['review']}] {step['title']}")
            lines.append(
                fill(step["detail"], width=78, initial_indent="  ", subsequent_indent="  ")
            )
    return "\n".join(lines)


def save_plan(path, plan, *, text=False):
    """Protect inventories and previous plans with exclusive file creation."""
    data = format_plan(plan) if text else json.dumps(_checked(plan), indent=2, ensure_ascii=False)
    with Path(path).open("x", encoding="utf-8") as output:
        output.write(data + "\n")
