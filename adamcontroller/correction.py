"""Offline cut-only parametric EQ previews and log-frequency curve comparisons.

No device-specific coefficients or state. All gains are dB, all frequencies Hz.
"""

from dataclasses import dataclass

import numpy as np

TARGETS = ("Flat", "Gentle tilt", "Bass lift")
_RATE = 48000
_DENSITY = 96  # samples per octave, independent of the source's bin spacing


@dataclass(frozen=True)
class Filter:
    frequency: float
    gain: float
    q: float


@dataclass(frozen=True)
class Plan:
    hz: np.ndarray
    before: np.ndarray
    target: np.ndarray
    predicted: np.ndarray
    filters: tuple[Filter, ...]
    rms_before: float
    rms_after: float
    warnings: tuple[str, ...]
    low: float
    high: float


@dataclass(frozen=True)
class Comparison:
    hz: np.ndarray
    before: np.ndarray
    after: np.ndarray
    delta: np.ndarray
    offset: float
    rms: float
    peak: float


def _values(values):
    if np.iscomplexobj(values):
        raise ValueError("Real numbers required.")
    data = np.asarray(values, dtype=float)
    if data.ndim != 1 or not np.isfinite(data).all():
        raise ValueError("Expected a one-dimensional curve of finite numbers.")
    return data


def _curve(hz, db):
    hz, db = _values(hz), _values(db)
    if len(hz) < 2 or hz.shape != db.shape or hz[0] <= 0 or np.any(np.diff(hz) <= 0):
        raise ValueError("Use matching values at two or more increasing positive frequencies.")
    if np.max(abs(db)) > 1000:
        raise ValueError("Check the curve's dB scale.")
    return hz, db


def _band(low, high):
    if not 20 <= low < high <= 20000:
        raise ValueError("Choose an increasing frequency range within 20–20000 Hz.")


def _grid(low, high):
    if high <= low:
        raise ValueError("No shared frequency range in the selected band.")
    count = int(np.ceil(_DENSITY * np.log2(high / low))) + 1
    return np.geomspace(low, high, count)


def _interp(curve, hz):
    return np.interp(np.log(hz), np.log(curve[0]), curve[1])


def _reference(low, high, fallback):
    """Equal log weighting in the shared midrange, else the selected overlap."""
    lo, hi = max(500, low), min(2000, high)
    return _grid(lo, hi) if hi >= lo * np.sqrt(2) else fallback


def _rms(values):
    return float(np.sqrt(np.mean(values**2)))


def compare(hz, db, after_hz, after_db, *, low, high, match=True):
    """Compare on the common selected band. The offset is added to the second curve.

    Matching uses median before-minus-after on a uniform log grid covering
    the shared portion of 500–2000 Hz if it spans at least half an octave.
    Otherwise the median uses the displayed overlap. No extrapolation.
    """
    _band(low, high)
    a, b = _curve(hz, db), _curve(after_hz, after_db)
    start = max(a[0][0], b[0][0])
    end = min(a[0][-1], b[0][-1])
    grid = _grid(max(start, low), min(end, high))
    offset = 0.0
    if match:
        ref = _reference(start, end, grid)
        offset = float(np.median(_interp(a, ref) - _interp(b, ref)))
    before = _interp(a, grid)
    after = _interp(b, grid) + offset
    delta = after - before
    return Comparison(grid, before, after, delta, offset, _rms(delta), float(abs(delta).max()))


def _response(hz, band):
    # W3C Audio EQ Cookbook, peakingEQ. Divide numerator and denominator
    # by 2*z^-1 before taking magnitude squared. A² = 10^(gain/20).
    # https://www.w3.org/TR/audio-eq-cookbook/
    omega = 2 * np.pi * hz / _RATE
    center = 2 * np.pi * band.frequency / _RATE
    real2 = (np.cos(omega) - np.cos(center)) ** 2
    imag2 = (np.sin(omega) * np.sin(center) / (2 * band.q)) ** 2
    a2 = 10 ** (band.gain / 20)
    return 10 * np.log10((real2 + a2 * imag2) / (real2 + imag2 / a2))


def apply_filters(hz, filters):
    """Return the cascade's dB change, including filter skirts outside the fit band."""
    hz = _values(hz)
    if np.any((hz < 0) | (hz > _RATE / 2)):
        raise ValueError("Frequencies must be between 0 and 24000 Hz.")
    delta = np.zeros_like(hz)
    for band in filters:
        if not (0 < band.frequency < _RATE / 2 and -60 <= band.gain <= 0 and 0.01 <= band.q <= 100):
            raise ValueError("Expected finite peaking cuts with valid centre frequencies and Q.")
        delta += _response(hz, band)
    return delta


def check_target_range(hz, low, high):
    """Validate a sorted frequency axis before committing a target selection."""
    _band(low, high)
    if hz[0] > low or hz[-1] < high:
        raise ValueError("The custom target must cover the selected correction range.")


def _target(target, low, high):
    if isinstance(target, str):
        if target not in TARGETS:
            raise ValueError("Unknown target curve.")
        freq = np.array([20, 80, 250, 1000, 20000])
        if target == "Gentle tilt":
            return freq, -0.5 * np.log2(freq / 1000)
        if target == "Bass lift":
            return freq, np.array([3, 3, 0, 0, 0])
        return freq, np.zeros_like(freq)
    if not isinstance(target, tuple) or len(target) != 2:
        raise ValueError("Use a named target or a frequency and dB pair.")
    custom = _curve(*target)
    check_target_range(custom[0], low, high)
    return custom


def _peaks(grid, error, support, filters):
    # Require at least 1/6 octave of sustained excess. The median suppresses
    # isolated bins. Do not use a peak fabricated across a large data gap.
    width = _DENSITY // 6 + 1
    if len(grid) < width:
        return
    windows = np.lib.stride_tricks.sliding_window_view(error, width)
    smooth = np.median(windows, axis=1)
    broad = (smooth >= 1.5) & (np.count_nonzero(windows > 0.8, axis=1) >= width - 1)
    strength = np.mean(np.minimum(windows, smooth[:, None] + 1), axis=1)
    # Consider the strongest supported centres first and keep centres apart.
    used = [f.frequency for f in filters]
    for i in np.argsort(-strength):
        if not broad[i]:
            continue
        # Do not fit the slope of a larger peak or a monotone band edge.
        radius = _DENSITY // 4
        left_flank = strength[max(0, i - radius) : i + 1]
        right_flank = strength[i : i + radius + 1]
        if (
            strength[i] < max(left_flank.max(), right_flank.max())
            or strength[i] - max(left_flank.min(), right_flank.min()) < 0.1
        ):
            continue
        center = round(float(grid[i + width // 2]), 1)
        if any(abs(np.log2(center / f)) < 1 / 3 for f in used):
            continue
        left, right = np.searchsorted(support, [center / 2**0.4, center * 2**0.4])
        # Interpolation must not turn one outlier in a sparse file into a
        # broad peak. Require independent measured support on both slopes.
        if (
            right - left < 2
            or support[left] > center / 2 ** (1 / 24)
            or support[right - 1] < center * 2 ** (1 / 24)
        ):
            continue
        used.append(center)
        yield center, float(smooth[i])


def _limit(grid, filters, trial, max_cut):
    """Cap combined attenuation even between grid points and outside the fit band.

    Each cut is monotone on either side of its centre. Split at every centre,
    then sum the more negative endpoint of each filter per interval. That
    bounds the entire cascade, including overlaps between nearby filters.
    """
    if sum(-f.gain for f in filters) - trial.gain <= max_cut:
        return trial
    centers = [trial.frequency, *(f.frequency for f in filters)]
    points = np.unique(np.concatenate((grid, centers)))
    headroom = np.full_like(points[1:], max_cut)
    for f in filters:
        response = _response(points, f)
        headroom += np.minimum(response[:-1], response[1:])
    lo, hi = 0, round(-trial.gain * 10)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        response = _response(points, Filter(trial.frequency, -mid / 10, trial.q))
        if np.all(headroom + np.minimum(response[:-1], response[1:]) >= 0):
            lo = mid
        else:
            hi = mid - 1
    return Filter(trial.frequency, -lo / 10, trial.q)


def _fit(grid, error, support, max_filters, max_cut):
    filters = []
    residual = error
    for _ in range(max_filters):
        best = None
        best_score = np.mean(residual**2) - 0.01
        peaks = list(_peaks(grid, residual, support, filters))
        # A full-limit first cut would leave no room for the nonzero skirts
        # of filters elsewhere in the band.
        reserve = len(peaks) > 1 and len(filters) + 1 < max_filters
        limit = max_cut * 0.8 if reserve else max_cut
        for center, excess in peaks:
            # Keep effective bandwidth broad as digital filters narrow at high Hz.
            omega = 2 * np.pi * center / _RATE
            for q in (0.7, 1.0, 1.4, 2.0, 2.8, 4.0):
                if q > 4.01 * np.sin(omega) / omega:
                    break
                shape = -_response(grid, Filter(center, -1.0, q))
                optimal = float(np.dot(shape, residual) / np.dot(shape, shape))
                # Leave some of the excess intact. Round before evaluating so
                # the exported parameters reproduce the prediction exactly.
                amount = np.floor(10 * min(limit, 0.85 * excess, optimal)) / 10
                if amount < 0.5:
                    continue
                trial = _limit(grid, filters, Filter(center, -float(amount), q), max_cut)
                if trial.gain > -0.5:
                    continue
                result = residual + _response(grid, trial)
                score = np.mean(result**2)
                if score < best_score:
                    best, best_score = (trial, result), score
        if best is None:
            break
        chosen, residual = best
        filters.append(chosen)
    return tuple(sorted(filters, key=lambda f: f.frequency)), residual


def plan(hz, db, *, target="Flat", low=40.0, high=500.0, max_filters=4, max_cut=6.0):
    """Plan only broad, cut-only filters on a uniform log-frequency grid.

    RMS covers the fitted overlap. The target is shifted onto the original
    measurement scale using the same median rule as compare(). Custom curves
    must cover the selected band. Display arrays preserve source sampling
    within shared 20 Hz–20 kHz coverage, including the filter skirts.
    """
    _band(low, high)
    if type(max_filters) is not int or not 1 <= max_filters <= 6 or not 1 <= max_cut <= 6:
        raise ValueError("Choose 1–6 filters and an aggregate cut limit of 1–6 dB.")
    source = _curve(hz, db)
    goal = _target(target, low, high)
    start = max(20, source[0][0], goal[0][0])
    end = min(20000, source[0][-1], goal[0][-1])
    warnings = []
    if start > low or end < high:
        warnings.append("Fit restricted to measured coverage.")
    low, high = float(max(start, low)), float(min(end, high))
    grid = _grid(low, high)
    ref = _reference(start, end, grid)
    if ref is grid:
        warnings.append("Limited midrange coverage. Level matched in the selected band.")
    offset = float(np.median(_interp(source, ref) - _interp(goal, ref)))
    error = _interp(source, grid) - _interp(goal, grid) - offset
    inside = (source[0] >= low) & (source[0] <= high)
    measured = source[0][inside]
    support = measured[source[1][inside] - _interp(goal, measured) - offset > 0.8]
    filters, residual = _fit(grid, error, support, max_filters, max_cut)
    if np.min(error) < -8:
        warnings.append("Deep dips detected. Check placement before considering EQ.")
    if not filters:
        warnings.append("No broad peak supported a useful cut in this range.")
    keep = (source[0] >= start) & (source[0] <= end)
    x, before = source[0][keep], source[1][keep]
    if len(x) < 2:
        raise ValueError("Not enough measured frequencies in the shared range.")
    predicted = before + apply_filters(x, filters)
    return Plan(
        x,
        before,
        _interp(goal, x) + offset,
        predicted,
        filters,
        _rms(error),
        _rms(residual),
        tuple(warnings),
        low,
        high,
    )


def eq_text(plan):
    """Generic REW / Equalizer APO peaking-filter lines, with no preamp or routing."""
    return "".join(
        f"Filter {i}: ON PK Fc {f.frequency:.1f} Hz Gain {f.gain:.1f} dB Q {f.q:.2f}\n"
        for i, f in enumerate(plan.filters, start=1)
    )
