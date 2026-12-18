"""Build cut-only scenes for a single Studio pair from an offline stereo review."""

from dataclasses import asdict, dataclass, field, replace
from uuid import uuid4

import numpy as np

from . import scenes
from .presets import _checksum
from .projects import Project
from .response import Curve
from .stereoreview import BANDS, Pair, assessment
from .studio import Studio


@dataclass(frozen=True)
class MatchPlan:
    """Relative measurements and requested deltas in dB. Scene levels use half-steps."""

    before: scenes.Scene
    matched: scenes.Scene
    band: tuple[int, int]
    source: str
    simulated: bool
    corrected: bool
    gap_db: float
    left_db: float
    right_db: float
    predicted_db: float
    actual_db: float | None
    after_source: str | None
    _review: str = field(default="", repr=False)
    balance_key: str = field(default="", repr=False)


def reference() -> Pair:
    """Two generated traces with the same known offset across all supported bands."""
    hz = np.geomspace(20, 20000, 961)
    return Pair(
        Curve("Reference L", hz, np.full_like(hz, 1.5), side="Left", simulated=True),
        Curve("Reference R", hz, np.zeros_like(hz), side="Right", simulated=True),
        source="reference",
    )


def _review_key(plan):
    # Bind the exact reviewed numbers, source flags and target together without
    # retaining any samples or private labels. This is an internal consistency check.
    allowed = ((40, 12000),) if plan.balance_key else BANDS
    if type(plan.band) is not tuple or plan.band not in allowed:
        raise ValueError("Use a supported matching band.")
    try:
        record = asdict(plan)
        del record["_review"]
        return _checksum(record)
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("Invalid match data. Review the selected pair again.") from None


def _adjust(member, left_db, right_db):
    if any(
        type(value) is not float or not -6 <= value <= 0 or not (2 * value).is_integer()
        for value in (left_db, right_db)
    ) or (left_db and right_db):
        raise ValueError("Use a cut on at most one side in half-dB steps.")
    levels = member.levels
    if levels.restore:
        raise ValueError("Restore Dim on the selected pair before planning a match.")
    target = replace(
        levels,
        left=levels.left + int(2 * left_db),
        right=levels.right + int(2 * right_db),
    )
    return replace(member, levels=target)


def build_plan(
    studio: Studio, pair_id: str, measurement: Pair, band=BANDS[0], after: Pair | None = None
) -> MatchPlan:
    """Review a measurement without modifying the Studio or the original traces."""
    before = scenes.capture(studio, pair_id, "Original")
    if len(before.members) != 1 or before.members[0].pair_id != pair_id:
        raise ValueError("Choose a single Studio pair for this measurement.")
    if type(measurement) is not Pair or (after is not None and type(after) is not Pair):
        raise ValueError("Choose a stereo measurement with separate Left and Right traces.")
    if type(band) is not tuple or any(type(hz) is not int for hz in band) or band not in BANDS:
        raise ValueError("Use a supported matching band.")
    if after is None:
        row = assessment(measurement, band)["current"]
        observed = None
    else:
        review = assessment(after, band, before=measurement)
        if review["comparison"]["voicing_changed"]:
            raise ValueError("Use the same voicing before and after the change.")
        row, observed = review["before"], review["current"]
        if observed["blocked"]:
            raise ValueError(f"After measurement. {observed['blocked']}")
    if row["blocked"]:
        raise ValueError(row["blocked"])
    left, right = row["suggested_db"]["left"], row["suggested_db"]["right"]
    member = _adjust(before.members[0], left, right)
    matched = scenes.Scene(uuid4().hex, "Matched", pair_id, (member,))
    plan = MatchPlan(
        before=before,
        matched=matched,
        band=band,
        source=row["source"],
        simulated=row["simulated"],
        corrected=row["corrected"],
        gap_db=row["left_minus_right_db"],
        left_db=left,
        right_db=right,
        predicted_db=row["predicted_residual_db"],
        actual_db=observed["left_minus_right_db"] if observed else None,
        after_source=observed["source"] if observed else None,
    )
    return replace(plan, _review=_review_key(plan))


def build_balance_plan(studio: Studio, pair_id: str, samples, after=()) -> MatchPlan:
    """Bind the computed result and one exact pair to a cut-only rehearsal."""
    from statistics import median

    from .balance import analyze

    before = scenes.capture(studio, pair_id, "Original")
    if len(before.members) != 1 or before.members[0].pair_id != pair_id:
        raise ValueError("Select a single project pair.")
    report = analyze(samples, after)
    if report["blocked"]:
        raise ValueError(report["blocked"])
    left = report["suggested_db"]["left"]
    right = report["suggested_db"]["right"]
    member = _adjust(before.members[0], left, right)
    matched = scenes.Scene(uuid4().hex, "Matched", pair_id, (member,))
    scenes.validate(studio, matched)
    rows = report["seats"]
    gap = median(row["gap_db"] for row in rows)
    plan = MatchPlan(
        before=before,
        matched=matched,
        band=(40, 12000),
        source="balance",
        simulated=report["simulated"],
        corrected=report["corrected"],
        gap_db=gap,
        left_db=left,
        right_db=right,
        predicted_db=round(gap + left - right, 4),
        actual_db=median(row["actual_db"] for row in rows) if after else None,
        after_source="balance" if after else None,
        balance_key=_checksum(report),
    )
    return replace(plan, _review=_review_key(plan))


def validate_plan(studio: Studio, plan: MatchPlan) -> None:
    """Check the reviewed baseline again before rehearsal, export or application."""
    if type(plan) is not MatchPlan:
        raise ValueError("Review a stereo match first.")
    before, matched = plan.before, plan.matched
    if scenes.preview(studio, before) != before:
        raise ValueError("The match preview is stale. Review the selected pair again.")
    scenes.validate(studio, matched)
    if (
        len(before.members) != 1
        or before.target_id != before.members[0].pair_id
        or matched.target_id != before.target_id
        or matched.members != (_adjust(before.members[0], plan.left_db, plan.right_db),)
        or plan._review != _review_key(plan)
    ):
        raise ValueError("The match changed. Review the selected pair again.")


def to_project(studio: Studio, plan: MatchPlan) -> Project:
    """Make a separate, stopped project at the original settings with both scenes."""
    validate_plan(studio, plan)
    project = Project.from_studio(studio)
    project.add(plan.before)
    project.add(plan.matched)
    return project


def apply_plan(studio: Studio, plan: MatchPlan):
    """Apply once to the reviewed Demo pair, preserving its normal Studio undo."""
    validate_plan(studio, plan)
    baseline = replace(plan.matched, members=plan.before.members)
    return scenes.apply(studio, plan.matched, baseline)
