"""A user-ordered, local history. Retain only allowlisted diagnostic observations."""

import csv
from io import StringIO

from .diagnosticdiff import HEALTH, LAN, _display, example, load_reports

LIMIT = 24
SLOT_FIELDS = ("Samples", "Median (ms)", "95th percentile (ms)", "Read retries", "Timeouts")
METRICS = (
    *((HEALTH, f"Slot {slot} · {field}") for slot in (1, 2) for field in SLOT_FIELDS),
    (HEALTH, "Reconnects"),
    (HEALTH, "Duration (s)"),
    (HEALTH, "Slot 1 · Session (s)"),
    (HEALTH, "Slot 2 · Session (s)"),
    (LAN, "Endpoints"),
    (LAN, "Unresolved"),
    (LAN, "Search"),
    (LAN, "Direct read"),
    (LAN, "Identity mismatches"),
)


def append(history, group):
    if len(history) >= LIMIT:
        raise ValueError("History is full. Remove a session before adding another.")
    if not group or set(group) - {HEALTH, LAN}:
        raise ValueError("Use Network health or LAN details reports, one per type.")
    modes = {item[HEALTH].scope for item in (*history, group) if HEALTH in item}
    if len(modes) > 1:
        raise ValueError("Choose the same network mode for every session.")
    return (*history, group)


def add_session(history, paths):
    return append(history, load_reports(paths))


def rehearsal():
    good, fault = example()
    return tuple({k: g[k] for k in (HEALTH, LAN)} for g in (good, good, fault, good))


def mismatch(group):
    return LAN in group and bool(group[LAN].metrics.get("Identity mismatches"))


def _reading(group, family, name):
    if family not in group:
        return None
    metrics = group[family].metrics
    if family == HEALTH and name.startswith("Slot ") and mismatch(group):
        return None
    if family == LAN and name in ("Endpoints", "Unresolved"):
        if metrics.get("Search") in ("Search cancelled", "Search failed"):
            return None
    return metrics.get(name)


def series(history, family, name):
    """Keep incomplete sessions as gaps. A slot is not a device identifier."""
    return tuple(_reading(group, family, name) for group in history)


def rows(history):
    return tuple((name, *map(_display, series(history, family, name))) for family, name in METRICS)


def export(history, *, simulated=False):
    if not history:
        raise ValueError("No reports to export.")
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(("Example" if simulated else "Saved", *range(1, len(history) + 1)))
    writer.writerow(("Mode", *(g[HEALTH].scope if HEALTH in g else "Unknown" for g in history)))
    writer.writerows(rows(history))
    return out.getvalue()
