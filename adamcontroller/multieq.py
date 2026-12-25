"""Preview one static set of parametric cuts for several positions of one speaker."""

import json
from dataclasses import asdict, dataclass

import numpy as np

from . import correction as eq
from .project import CUSTOM, Settings, check_size
from .response import Curve

CONSERVATIVE = "Conservative"
STANDARD = "Standard"
REPEATED = "Identical responses at different positions. Repeat with independent measurements."


@dataclass(frozen=True)
class Position:
    position: str
    hz: np.ndarray
    target: np.ndarray
    before: np.ndarray
    predicted: np.ndarray
    rms_before: float
    rms_after: float

    @property
    def benefit(self):
        return self.rms_before - self.rms_after


@dataclass(frozen=True)
class SharedPlan:
    profile: str
    side: str
    tag: str
    simulated: bool
    corrected: bool
    target: str
    max_filters: int
    max_cut: float
    filters: tuple[eq.Filter, ...]
    average: Position
    positions: tuple[Position, ...]
    warnings: tuple[str, ...]
    sources: tuple[Curve, ...]

    def ranked_cuts(self):
        """Mean increase in per-position error when one cut is left out."""
        ranked = []
        for i, cut in enumerate(self.filters):
            remaining = self.filters[:i] + self.filters[i + 1 :]
            change = eq.apply_filters(self.average.hz, remaining)
            benefit = np.mean(
                [eq._rms(p.before + change - p.target) - p.rms_after for p in self.positions]
            )
            ranked.append((cut, float(benefit)))
        return sorted(ranked, key=lambda x: -x[1])

    def report(self):
        """A small JSON summary with no raw curves, source names, paths or audio."""
        rows = [
            dict(
                position=p.position,
                before_db=p.rms_before,
                predicted_db=p.rms_after,
                improvement_db=p.benefit,
            )
            for p in (self.average, *self.positions)
        ]
        doc = dict(
            format="adamaudio-controller/multi-position-eq",
            schema=1,
            simulated=self.simulated,
            side=self.side,
            tag=self.tag,
            mic_corrected=self.corrected,
            profile=self.profile,
            target=self.target,
            range_hz=[self.average.hz[0], self.average.hz[-1]],
            max_filters=self.max_filters,
            max_cut_db=self.max_cut,
            sample_rate_hz=eq._RATE,
            predicted_filters=[asdict(f) for f in self.filters],
            ranked_cuts=[dict(**asdict(f), mean_contribution_db=b) for f, b in self.ranked_cuts()],
            rms_error=rows,
            warnings=self.warnings,
        )
        return json.dumps(doc, indent=2, allow_nan=False) + "\n"


def _key(curve):
    curve.require_eq_input()
    if curve.side not in ("Left", "Right"):
        raise ValueError("Select responses labelled Left or Right.")
    if curve.position.strip().casefold() in ("", "average", "power mean"):
        raise ValueError("Use individual labelled positions. Exclude position averages.")
    return curve.side, curve.tag, curve.simulated, curve.corrected, curve.mic


def groups(curves):
    """Propose same-source sets. Keep duplicates visible for explicit resolution."""
    sets = {}
    for curve in curves:
        try:
            key = _key(curve)
        except ValueError:
            continue
        sets.setdefault(key, []).append(curve)
    return [
        tuple(group)
        for group in sets.values()
        if len({c.position.strip().casefold() for c in group}) >= 2
    ]


def _shared_peaks(grid, errors, supports, filters, required):
    # Count each position once. Reuse the single-position planner's broad peak,
    # flank support and filter spacing rules on each original measurement.
    peaks = sorted(
        (hz, height, i)
        for i, (error, support) in enumerate(zip(errors, supports))
        for hz, height in eq._peaks(grid, error, support, filters)
    )
    # Keep centres within a sixth octave of each other even with shifting peaks.
    for start, (low, _, _) in enumerate(peaks):
        if start and low == peaks[start - 1][0]:
            continue
        group = []
        for i in range(start, len(peaks)):
            if peaks[i][0] > low * 2 ** (1 / 6):
                break
            group.append(peaks[i])
        if len({i for _, _, i in group}) < required:
            continue
        center = round(float(np.median([hz for hz, _, _ in group])), 1)
        if any(abs(np.log2(center / f.frequency)) < 1 / 3 for f in filters):
            continue
        yield center, float(np.median([v for _, v, _ in group]))


def _fit(grid, errors, supports, count, ceiling, conservative):
    """Prefer lower mean per-position RMS. Conservative also protects the worst change."""
    filters = []
    required = len(errors) if conservative else len(errors) // 2 + 1
    current = errors
    for _ in range(count):
        before = np.sqrt(np.mean(current**2, axis=1))
        best, score = None, 0.0
        peaks = list(_shared_peaks(grid, current, supports, filters, required))
        mean = current.mean(axis=0)
        for center, excess in peaks:
            omega = 2 * np.pi * center / eq._RATE
            for q in (0.7, 1, 1.4, 2, 2.8, 4):
                if q > 4.01 * np.sin(omega) / omega:
                    break
                shape = -eq._response(grid, eq.Filter(center, -1, q))
                amount = min(ceiling, 0.85 * excess, np.dot(shape, mean) / np.dot(shape, shape))
                for factor in (1, 0.75, 0.5, 0.25):
                    gain = -float(np.floor(10 * amount * factor)) / 10
                    if gain > -0.5:
                        break
                    trial = eq._limit(grid, filters, eq.Filter(center, gain, q), ceiling)
                    if trial.gain > -0.5:
                        break
                    updated = current + eq._response(grid, trial)
                    improvement = before - np.sqrt(np.mean(updated**2, axis=1))
                    if np.count_nonzero(improvement > 0) < required:
                        continue
                    benefit = float(improvement.mean())
                    if conservative:
                        benefit = (benefit + float(improvement.min())) / 2
                    if benefit > score:
                        best, score = (trial, updated), benefit
        if best is None:
            break
        cut, current = best
        filters.append(cut)
    return tuple(filters)


def _prepare(curves, settings, custom):
    """Require compatible measurements and distinct positions before any interpolation."""
    curves = tuple(curves)
    check_size(curves, custom)
    if len(curves) < 2:
        raise ValueError("Choose two or more microphone positions.")
    if len({_key(c) for c in curves}) != 1:
        raise ValueError(
            "Match speaker side, voicing tag, simulation status and mic correction "
            "including file, sign and orientation."
        )
    if len({c.position.strip().casefold() for c in curves}) != len(curves):
        raise ValueError("Keep one response per position. Remove duplicate positions in Project.")
    first = curves[0]
    s = settings
    if (
        type(s.max_filters) is not int
        or not 1 <= s.max_filters <= 6
        or type(s.max_cut) not in (int, float)
        or not 1 <= s.max_cut <= 6
    ):
        raise ValueError("Check filter count and cut limit.")
    eq._band(s.low, s.high)
    target = s.target
    if target == CUSTOM:
        if custom is None:
            raise ValueError("Load a custom target first.")
        custom.require_eq_input()
        if custom.simulated != first.simulated:
            raise ValueError("Match the target and responses' simulation status.")
        target = custom.hz, custom.db
    goal = eq._target(target, s.low, s.high)
    start = max(20, goal[0][0], *(c.hz[0] for c in curves))
    end = min(20000, goal[0][-1], *(c.hz[-1] for c in curves))
    low, high = max(start, s.low), min(end, s.high)
    grid = eq._grid(low, high)
    ref = eq._reference(start, end, grid)
    warnings = []
    if low > s.low or high < s.high:
        warnings.append("Restricted to shared coverage.")
    if ref is grid:
        warnings.append("Limited midrange. Levels matched in the selected band.")
    if not first.simulated and any(c.clear_takes < 2 for c in curves):
        warnings.append("Repeat each position before relying on this preview.")
    if first.corrected and not first.mic_known:
        warnings.append("Unknown mic file or orientation. Review only, no joint recommendation.")
    target_db = eq._interp(goal, grid)
    goal_ref = eq._interp(goal, ref)
    aligned, supports = [], []
    for c in curves:
        measured = (c.hz >= low) & (c.hz <= high)
        if np.count_nonzero(measured) < 2:
            raise ValueError("Each position needs at least two measured points in the shared band.")
        offset = np.median(eq._interp((c.hz, c.db), ref) - goal_ref)
        aligned.append(eq._interp((c.hz, c.db), grid) - offset)
        x = c.hz[measured]
        supports.append(x[c.db[measured] - offset - eq._interp(goal, x) > 0.8])
    # Compare the non-flat evidence used for fitting, regardless of position labels.
    # Ignore tiny alignment differences and keep featureless test curves usable.
    seen = set()
    for values in aligned:
        if np.ptp(values) <= 1e-9:
            continue
        signature = np.rint(values * 1e9).astype(np.int64).tobytes()
        if signature in seen:
            warnings.append(REPEATED)
            break
        seen.add(signature)
    return grid, target_db, np.asarray(aligned), supports, warnings


def _limits(settings, profile):
    if profile not in (CONSERVATIVE, STANDARD):
        raise ValueError("Unknown EQ profile.")
    conservative = profile == CONSERVATIVE
    count = min(settings.max_filters, 1 if conservative else 4)
    ceiling = min(settings.max_cut, 3 if conservative else 6)
    return count, ceiling, conservative


def optimize(curves, settings=Settings(), custom=None, profile=CONSERVATIVE):
    """Fit cuts on all compatible positions."""
    curves = tuple(curves)
    grid, target_db, data, supports, warnings = _prepare(curves, settings, custom)
    first = curves[0]
    count, ceiling, conservative = _limits(settings, profile)
    errors = data - target_db
    cuts = _fit(grid, errors, supports, count, ceiling, conservative)
    change = eq.apply_filters(grid, cuts)

    def result(name, before):
        return Position(
            name,
            grid,
            target_db,
            before,
            before + change,
            eq._rms(before - target_db),
            eq._rms(before + change - target_db),
        )

    power = 10 * np.log10(np.mean(10 ** (data / 10), axis=0))
    average = result("Power mean", power)
    rows = [result(c.position, values) for c, values in zip(curves, data)]
    rows.sort(key=lambda p: (-p.benefit, p.position))
    worse = [p for p in [*rows, average] if p.benefit < 0]
    if worse:
        worst = min(worse, key=lambda p: p.benefit)
        warnings.append(
            f"Predicted error increases at {worst.position[:40]} (+{-worst.benefit:.3f} dB)."
        )
    if not cuts:
        warnings.append("No useful shared cut. Check placement or leave EQ unchanged.")
    elif np.mean([p.benefit for p in rows]) < 0.1:
        warnings.append("Mean benefit below 0.1 dB. Consider skipping EQ.")
    if np.min(errors) < -8:
        warnings.append("Deep dips detected. Check placement.")
    return SharedPlan(
        profile,
        first.side,
        first.tag,
        first.simulated,
        first.corrected,
        settings.target,
        count,
        ceiling,
        cuts,
        average,
        tuple(rows),
        tuple(warnings),
        curves,
    )


def example(conflict=False, *, five=False):
    """Synthetic positions with both a broad shared peak and a local anomaly."""
    hz = np.geomspace(20, 20000, 721)

    def peak(center):
        return np.exp(-0.5 * (np.log2(hz / center) / 0.2) ** 2)

    curves = []
    names = ("Seat", "20 cm left", "20 cm right")
    if five:
        names += ("20 cm forward", "20 cm back")
    for i, name in enumerate(names):
        db = (5.5 - i % 3) * peak(79 + i) + 3 * peak(200 + i)
        if i == 0:
            db += 6 * peak(340)
        elif i == 2 and conflict:
            db = -3 * peak(80) - 2 * peak(200)
        curves.append(Curve(name, hz, db, side="Left", position=name, tag="Pure", simulated=True))
    return curves
