"""Read-only EQ evidence and independent follow-ups on a frozen shared preview."""

import csv
import io
import json
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from . import correction as eq
from . import multieq
from .project import check_size
from .response import Curve


def _position(name):
    return name.strip().casefold()


@dataclass(frozen=True)
class Evidence:
    curve: Curve
    included: bool
    reason: str

    @property
    def clear(self):
        if self.curve.total_takes or self.curve.clear_takes:
            return str(self.curve.clear_takes)
        return "Unknown"


def evidence_groups(curves):
    """Keep failures visible. Never silently choose between duplicate positions."""
    grouped = {}
    for c in curves:
        if _position(c.position) in ("average", "power mean"):
            continue
        key = c.side, c.tag, c.simulated, c.corrected, c.mic
        grouped.setdefault(key, []).append(c)
    result = []
    for group in grouped.values():
        counts = Counter(_position(c.position) for c in group)
        rows = []
        for c in group:
            if c.side not in ("Left", "Right") or not _position(c.position):
                row = Evidence(c, False, "Choose a labelled position for one speaker.")
            elif counts[_position(c.position)] > 1:
                row = Evidence(c, False, "Duplicate position. Keep one in the project.")
            elif c.warnings:
                row = Evidence(c, False, c.warnings[0] or "Check quality and repeat.")
            elif not c.simulated and c.clear_takes < 2:
                row = Evidence(c, True, "Need two clear takes for a recommendation.")
            elif c.corrected and not c.mic_known:
                row = Evidence(c, True, "Need the mic file and orientation for advice.")
            elif not c.corrected and not c.simulated:
                row = Evidence(c, True, "Uncorrected. Only Conservative can qualify.")
            else:
                row = Evidence(c, True, "Simulation only." if c.simulated else "Ready for review.")
            rows.append(row)
        result.append(tuple(rows))
    return result


@dataclass(frozen=True)
class Score:
    position: str
    before: float
    predicted: float
    follow_up: float | None
    residual: float | None
    status: str

    @property
    def benefit(self):
        return None if self.follow_up is None else self.before - self.follow_up


@dataclass(frozen=True)
class Verification:
    plan: multieq.SharedPlan
    rows: tuple[Score, ...]

    @property
    def scored(self):
        return tuple(r for r in self.rows if r.follow_up is not None)

    @property
    def summary(self):
        scored = self.scored
        if not scored:
            return "No positions scored. Check the source, coverage and independent takes."
        worse = sum(r.status == "Worse" for r in scored)
        gains = [r.benefit for r in scored]
        return (
            f"{len(scored)}/{len(self.rows)} scored · {worse} worse · "
            f"Mean benefit {np.mean(gains):+.3f} dB · Worst {min(gains):+.3f} dB"
        )

    def records(self):
        """Use row numbers only. Omit free text, file identifiers and raw samples."""
        for index, r in enumerate(self.rows, 1):
            yield dict(
                position=index,
                simulated=self.plan.simulated,
                side=self.plan.side,
                profile=self.plan.profile,
                target=self.plan.target,
                low_hz=float(self.plan.average.hz[0]),
                high_hz=float(self.plan.average.hz[-1]),
                mic_corrected=self.plan.corrected,
                status=r.status,
                before_rms_db=r.before,
                predicted_rms_db=r.predicted,
                follow_up_rms_db=r.follow_up,
                benefit_db=r.benefit,
                prediction_residual_rms_db=r.residual,
            )

    def export(self, extension):
        records = list(self.records())
        if extension == "json":
            return (
                json.dumps(
                    dict(
                        format="adamaudio-controller/eq-follow-up",
                        schema=1,
                        sample_rate_hz=eq._RATE,
                        predicted_filters=[asdict(f) for f in self.plan.filters],
                        scored=len(self.scored),
                        positions=records,
                    ),
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            )
        if extension != "csv":
            raise ValueError("Choose a JSON or CSV export.")
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
        return buffer.getvalue()

    def save(self, path, extension):
        path = Path(path)
        if (
            path.suffix.lower() != "." + extension
            or str(path).replace("\\", "/").startswith("//")
            or ":" in path.name
        ):
            raise ValueError(f"Choose a new local .{extension} file.")
        text = self.export(extension)
        try:
            with path.open("x", encoding="utf-8", newline="") as out:
                out.write(text)
        except OSError:
            raise ValueError("Choose a new filename. Existing files are preserved.") from None


def _candidate(source, available):
    """Resolve a single row. No nearest seat, first match or corrected/raw fallback."""
    checks = (
        (lambda c: _position(c.position) == _position(source.position), "Missing"),
        (lambda c: c.side == source.side, "Different side"),
        (lambda c: c.tag == source.tag, "Different voicing"),
        (lambda c: c.simulated == source.simulated, "Different source"),
        (lambda c: c.corrected == source.corrected and c.mic == source.mic, "Different mic"),
    )
    for match, reason in checks:
        available = [c for c in available if match(c)]
        if not available:
            return None, reason
    if len(available) > 1:
        return None, "Duplicate"
    if available[0].warnings:
        return None, "Flagged"
    if source.corrected and not source.mic_known:
        return None, "Unknown mic"
    return available[0], ""


def verify(plan, follow_up):
    """Retain the original fit, level offset, target and frequency support at each seat."""
    follow_up = tuple(follow_up)
    check_size(follow_up)
    grid = plan.average.hz
    sources = {c.position: c for c in plan.sources}
    raw = {name: eq._interp((c.hz, c.db), grid) for name, c in sources.items()}
    candidates, excluded = {}, {}
    for name, source in sources.items():
        c, reason = _candidate(source, follow_up)
        if c is None:
            excluded[name] = reason
            continue
        covered = c.hz[(c.hz >= grid[0]) & (c.hz <= grid[-1])]
        if (
            c.hz[0] > grid[0]
            or c.hz[-1] < grid[-1]
            or covered.size < 2
            or np.max(np.diff(np.log2(np.r_[grid[0], covered, grid[-1]]))) > 1 / 6 + 1e-9
        ):
            excluded[name] = "Insufficient coverage"
            continue
        candidates[name] = eq._interp((c.hz, c.db), grid)

    # Compare the data itself, even across labels or filenames. Identical values
    # cannot establish independence. Withhold both sides of duplicate follow-ups.
    def signature(values):
        return np.rint(values * 1e9).astype(np.int64).tobytes()

    seen = Counter(signature(values) for values in (*raw.values(), *candidates.values()))
    rows = []
    for p in plan.positions:
        name = p.position
        before = p.rms_before
        if name in candidates and seen[signature(candidates[name])] > 1:
            excluded[name] = "Repeated data"
        if name in excluded:
            rows.append(Score(name, before, p.rms_after, None, None, excluded[name]))
            continue
        aligned = p.before + (candidates[name] - raw[name])
        error = eq._rms(aligned - p.target)
        residual = eq._rms(aligned - p.predicted)
        status = "Unchanged"
        if abs(error - before) > 1e-9:
            status = "Worse" if error > before else "Improved"
        rows.append(Score(name, before, p.rms_after, error, residual, status))
    return Verification(plan, tuple(rows))


def example_follow_up():
    """Separate synthetic room changes. The right-hand seat loses despite a better mean."""
    result = []
    for c in multieq.example(five=True):
        scale = 1.2 if c.position == "20 cm right" else 0.65
        result.append(replace(c, db=c.db * scale))
    return result
