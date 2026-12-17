"""Search a finite set of virtual LR4 crossovers in the room planner model."""

from dataclasses import dataclass, replace
from itertools import product
from math import dist

import numpy as np

from .placement import Plan, response, source_pressures

BAND = np.geomspace(30, 160, 121)


@dataclass(frozen=True)
class Alignment:
    plan: Plan
    errors: tuple[float, ...]

    @property
    def score(self):
        return (sum(self.errors) / len(self.errors) + max(self.errors)) / 2


def listening_points(plan, span):
    if not plan.sub:
        raise ValueError("Include a simulated subwoofer first.")
    if type(span) not in (int, float) or not 0 <= span <= 1:
        raise ValueError("Use a seat offset of 0 to 1 metre.")
    if not span:
        return (plan,)
    return (
        plan,
        replace(plan, seat_x=plan.seat_x - span),
        replace(plan, seat_x=plan.seat_x + span),
    )


def baseline(seats):
    return Alignment(
        seats[0], tuple(float(np.sqrt(np.mean(response(p, BAND) ** 2))) for p in seats)
    )


def locations(plan, move):
    yield plan.sub_x, plan.sub_y
    if move:
        for fraction in (0.25, 0.5, 0.75):
            pos = (round(plan.width * fraction, 2), round(plan.length * 0.1, 2))
            if pos != (plan.sub_x, plan.sub_y):
                yield pos


def _options(p):
    return list(
        product(
            sorted({60, 70, 80, 90, 100, p.crossover}),
            sorted({-6, -3, 0, 3, 6, p.sub_gain}),
            sorted({i / 2 for i in range(21)} | {p.delay}),
            (False, True),
        )
    )


def rank_location(seats, position, limit=10):
    """Vectorise transfer functions for a single position. Each row is one setting."""
    try:
        placed = [replace(p, sub_x=position[0], sub_y=position[1]) for p in seats]
    except ValueError:
        # A candidate sub location may collide with a listening point.
        return []
    options = _options(placed[0])
    hz, gain, delay, invert = np.asarray(options, dtype=float).T[:, :, None]
    ratio = (BAND / hz) ** 4
    low = 10 ** (gain / 20) * np.exp(-2j * np.pi * BAND * delay / 1000) * (1 - 2 * invert)
    scores = []
    for p in placed:
        left, right, sub = source_pressures(p, BAND)
        ref = sum(1 / dist(p.seat, s) for s in p.sources[:2]) / 2
        mix = ((left + right) * 0.5 * ratio + sub * low) / (1 + ratio)
        db = 20 * np.log10(np.maximum(abs(mix) / ref, 1e-5))
        scores.append(np.sqrt(np.mean(db**2, axis=1)))
    errors = np.array(scores)
    order = np.argsort((errors.mean(axis=0) + errors.max(axis=0)) / 2, kind="stable")
    results = []
    for i in order[:limit]:
        hz, gain, delay, invert = options[i]
        plan = replace(placed[0], crossover=hz, sub_gain=gain, delay=delay, invert=invert)
        results.append(Alignment(plan, tuple(map(float, errors[:, i]))))
    return results


def finalists(groups, limit=10):
    """Retain a comparison for each location alongside the best overall choices."""
    choices = [g[0] for g in groups if g]
    rest = sorted((a for g in groups for a in g[1:]), key=lambda a: a.score)
    return sorted(choices + rest[: max(0, limit - len(choices))], key=lambda a: a.score)[:limit]
