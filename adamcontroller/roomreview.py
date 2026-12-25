"""Offline broadband decay screening and nearby main-monitor placement alternatives."""

from dataclasses import dataclass, replace
from itertools import product
from math import atan2, degrees, dist

import numpy as np

from .placement import SPEED, Plan, response
from .roominsights import screened


@dataclass(frozen=True)
class DecayFit:
    name: str
    milliseconds: float | None
    quality: float | None
    note: str


def decay_fits(times, energy_db, *, warnings=()):
    """Fit the stored reverse-integrated curve. Do not integrate the 60 ms thumbnail."""
    x, y = (np.asarray(a, dtype=float) for a in (times, energy_db))
    if (
        x.shape != (501,)
        or y.shape != x.shape
        or not np.isfinite(y).all()
        or not np.array_equal(x, np.arange(501))
        or abs(y[0]) > 0.05
        or np.any(np.diff(y) > 1e-5)
    ):
        raise ValueError("Expected a falling 0–500 ms energy curve starting at 0 dB.")

    def estimate(name, start, end):
        if warnings:
            return DecayFit(name, None, None, "Check signal quality")
        if y[-1] > end - 5:
            return DecayFit(name, None, None, "Too little range")
        chosen = (y <= start) & (y >= end)
        a, b = x[chosen], y[chosen]
        if len(a) < 11 or b[0] < start - 1 or b[-1] > end + 1 or np.max(-np.diff(b)) > 3:
            return DecayFit(name, None, None, "Short or abrupt drop")
        a = a - a.mean()
        b = b - b.mean()
        slope = (a @ b) / (a @ a)
        r2 = float((a @ b) ** 2 / ((a @ a) * (b @ b)))
        if r2 < 0.97:
            return DecayFit(name, None, r2, "Uneven slope")
        return DecayFit(name, float(-60 / slope), r2, "Extrapolated")

    return tuple(
        estimate(*limits) for limits in (("EDT", 0, -10), ("T20", -5, -25), ("T30", -5, -35))
    )


def session_rows(session):
    for index, take in enumerate(session.history, 1):
        checked, _ = screened(take, (take,))
        r = checked.reading
        try:
            fits = decay_fits(r.decay_ms, r.decay_db, warnings=r.warnings)
        except ValueError:
            fits = tuple(
                DecayFit(name, None, None, "Check decay data") for name in ("EDT", "T20", "T30")
            )
        yield from decay_rows(f"{index} · {take.position} · {r.side} · {take.tag}", fits)


def decay_rows(name, fits):
    for fit in fits:
        yield (
            name,
            fit.name,
            "—" if fit.milliseconds is None else f"{fit.milliseconds:.1f}",
            "—" if fit.quality is None else f"{fit.quality:.3f}",
            fit.note,
        )


@dataclass(frozen=True)
class Candidate:
    plan: Plan
    spread: tuple[float, float, float]
    angle: float
    skew_ms: float

    @property
    def worst(self):
        return max(self.spread)


def _candidate(plan):
    left, right = plan.sources[:2]
    if plan.seat_y <= plan.front or not left[0] < plan.seat_x < right[0]:
        raise ValueError("Place the seat behind and between the mains in the plan.")
    if dist(left, right) < 0.3 or (
        plan.sub and min(dist(s, plan.sources[2]) for s in (left, right)) < 0.3
    ):
        raise ValueError("Allow at least 30 cm between source centres for this comparison.")
    delta = plan.seat_y - plan.front
    angle = sum(degrees(atan2(abs(s[0] - plan.seat_x), delta)) for s in (left, right))
    skew = abs(dist(plan.seat, left) - dist(plan.seat, right)) * 1000 / SPEED
    frequencies = np.geomspace(40, 200, 161)
    values = tuple(
        float(np.std(response(replace(plan, seat_x=plan.seat_x + dx), frequencies)))
        for dx in (0, -0.2, 0.2)
    )
    return Candidate(plan, values, angle, skew)


def rank_mains(plan):
    """Return baseline then alternatives. Never silently drop a difficult seat."""
    baseline = _candidate(plan)
    choices = []
    for dx, dy in product((-0.2, -0.1, 0, 0.1, 0.2), repeat=2):
        if dx == dy == 0:
            continue
        try:
            candidate = _candidate(
                replace(
                    plan,
                    left=round(plan.left + dx, 2),
                    right=round(plan.right + dx, 2),
                    front=round(plan.front + dy, 2),
                )
            )
        except ValueError:
            continue
        if abs(candidate.angle - 60) <= max(
            10, abs(baseline.angle - 60)
        ) and candidate.skew_ms <= max(0.15, baseline.skew_ms):
            choices.append(candidate)
    return (baseline, *sorted(choices, key=lambda c: (c.worst, c.skew_ms, abs(c.angle - 60))))
