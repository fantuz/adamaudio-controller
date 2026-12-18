"""Bounded, passive calibration records. No curves, filenames or executable actions."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .presets import _checksum
from .studio import _array, _fields

MAX_CALIBRATIONS = 64


def _number(v, low, high):
    return type(v) in (float, int) and low <= v <= high


@dataclass(frozen=True)
class Reading:
    seat: str
    repeats: int
    gaps: tuple[float, ...]
    observed: tuple[float, ...] | None


@dataclass(frozen=True)
class Calibration:
    when: str
    pair_id: str
    model: str
    event: str
    simulated: bool
    corrected: bool
    confidence: str
    left_db: float | None
    right_db: float | None
    readings: tuple[Reading, ...]
    warnings: tuple[str, ...]
    blocked: str
    balance_key: str

    @property
    def worst_db(self):
        return max(abs(gap) for row in self.readings for gap in row.gaps)

    @property
    def predicted_worst_db(self):
        if not self.blocked:
            return round(
                max(
                    abs(gap + self.left_db - self.right_db)
                    for row in self.readings
                    for gap in row.gaps
                ),
                4,
            )

    @property
    def after_worst_db(self):
        if self.readings[0].observed is not None:
            return max(abs(gap) for row in self.readings for gap in row.observed)


def _check(studio, entry):
    from .balance import BLOCKERS, CORRECTED, DEMO, RAW, SEATS, WARNINGS

    if (
        type(entry) is not Calibration
        or type(entry.when) is not str
        or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", entry.when)
        or type(entry.pair_id) is not str
        or studio.pair(entry.pair_id).model != entry.model
        or entry.event not in ("applied", "review", "follow-up", "blocked")
        or entry.confidence not in ("High", "Moderate", "Low")
        or any(type(flag) is not bool for flag in (entry.simulated, entry.corrected))
        or type(entry.balance_key) is not str
        or not re.fullmatch("[a-f0-9]{64}", entry.balance_key)
        or entry.blocked not in ("", *BLOCKERS)
        or bool(entry.blocked) != (entry.event == "blocked")
        or bool(entry.blocked) != (entry.confidence == "Low")
        or type(entry.warnings) is not tuple
        or len(entry.warnings) > len(WARNINGS)
        or any(w not in WARNINGS for w in entry.warnings)
        or len(set(entry.warnings)) != len(entry.warnings)
        or entry.simulated != (DEMO in entry.warnings)
        or entry.corrected != (CORRECTED in entry.warnings)
        or entry.corrected == (RAW in entry.warnings)
        or type(entry.readings) is not tuple
        or not 1 <= len(entry.readings) <= 12
    ):
        raise ValueError("Invalid calibration log entry.")
    datetime.strptime(entry.when, "%Y-%m-%dT%H:%M:%SZ")
    cuts = (entry.left_db, entry.right_db)
    if entry.blocked:
        if cuts != (None, None):
            raise ValueError("Blocked measurements cannot recommend a cut.")
    elif (
        not all(_number(c, -6, 0) and float(2 * c).is_integer() for c in cuts)
        or all(cuts)
        or (not any(cuts) and entry.event == "applied")
    ):
        raise ValueError("Invalid calibration cut.")
    seen = set()
    for row in entry.readings:
        if (
            type(row) is not Reading
            or row.seat not in SEATS
            or row.seat in seen
            or type(row.repeats) is not int
            or row.repeats < 1
            or (row.observed is None) != (entry.readings[0].observed is None)
            or (row.observed is None and entry.event == "follow-up")
            or any(
                type(values) is not tuple
                or len(values) != 3
                or not all(_number(n, -1000, 1000) for n in values)
                for values in ((row.gaps,) if row.observed is None else (row.gaps, row.observed))
            )
        ):
            raise ValueError("Invalid calibration reading.")
        seen.add(row.seat)
    if sum(r.repeats for r in entry.readings) > 60:
        raise ValueError("Too many calibration samples.")
    if not entry.blocked and (entry.worst_db > 6 or entry.predicted_worst_db > entry.worst_db):
        raise ValueError("Invalid calibration recommendation.")


def validate(studio, entries):
    if type(entries) is not tuple or len(entries) > MAX_CALIBRATIONS:
        raise ValueError(
            f"Keep at most {MAX_CALIBRATIONS} calibration reviews. Start a new project."
        )
    previous = ""
    for entry in entries:
        _check(studio, entry)
        if entry.when < previous:
            raise ValueError("Calibration history must be chronological.")
        previous = entry.when


def decode(items):
    entries = []
    for item in _array(items, MAX_CALIBRATIONS):
        _fields(
            item,
            "when pair_id model event simulated corrected confidence left_db right_db readings warnings blocked balance_key",
        )
        rows = []
        for row in _array(item["readings"], 12):
            _fields(row, "seat repeats gaps observed")
            observed = row["observed"]
            rows.append(
                Reading(
                    row["seat"],
                    row["repeats"],
                    tuple(_array(row["gaps"], 3)),
                    tuple(_array(observed, 3)) if observed is not None else None,
                )
            )
        entries.append(
            Calibration(
                **{**item, "readings": tuple(rows), "warnings": tuple(_array(item["warnings"], 8))}
            )
        )
    if not entries:
        raise ValueError("Empty calibration history.")
    return tuple(entries)


def summarize(pair, report, apply):
    from .balance import BANDS, FORMAT

    try:
        if (
            report["format"] != FORMAT
            or type(report["schema"]) is not int
            or report["schema"] != 1
            or type(apply) is not bool
        ):
            raise ValueError
        readings = []
        measured = report["after_worst_db"] is not None
        for row in _array(report["seats"], 12):
            bands = _array(row["bands"], 3)
            if [(b["name"], *b["hz"]) for b in bands] != list(BANDS):
                raise ValueError
            if not measured and any(b["actual_db"] is not None for b in bands):
                raise ValueError
            readings.append(
                Reading(
                    row["seat"],
                    row["repeats"],
                    tuple(b["gap_db"] for b in bands),
                    tuple(b["actual_db"] for b in bands) if measured else None,
                )
            )
        cuts = report["suggested_db"]
        event = (
            "applied"
            if apply
            else "blocked"
            if report["blocked"]
            else "follow-up"
            if measured
            else "review"
        )
        entry = Calibration(
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            pair.id,
            pair.model,
            event,
            report["simulated"],
            report["corrected"],
            report["confidence"],
            cuts["left"] if cuts is not None else None,
            cuts["right"] if cuts is not None else None,
            tuple(readings),
            tuple(_array(report["warnings"], 8)),
            report["blocked"],
            _checksum(report),
        )
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        raise ValueError("Review the calibration report again.") from None
    return entry
