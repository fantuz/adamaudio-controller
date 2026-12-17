"""Silent rectangular room sketch. Individual assumptions and units in docs/PLACEMENT.md."""

import json
from dataclasses import asdict, dataclass
from itertools import product
from math import cos, dist, isfinite, pi, sqrt
from pathlib import Path

import numpy as np

SPEED = 343.0
FREQUENCIES = np.geomspace(20, 300, 361)
LIMITS = {
    "width": (1.5, 20),
    "length": (1.5, 25),
    "height": (1.5, 8),
    "left": (0.05, 20),
    "right": (0.05, 20),
    "front": (0.05, 25),
    "tweeter": (0.05, 8),
    "seat_x": (0.05, 20),
    "seat_y": (0.05, 25),
    "ear": (0.05, 8),
    "sub_x": (0.05, 20),
    "sub_y": (0.05, 25),
    "sub_z": (0.05, 8),
    "crossover": (35, 180),
    "sub_gain": (-15, 6),
    "delay": (0, 25),
    "reflection": (0, 0.9),
}


@dataclass(frozen=True)
class Plan:
    width: float = 4
    length: float = 5
    height: float = 2.6
    left: float = 1.15
    right: float = 1.15
    front: float = 0.45
    tweeter: float = 1.2
    seat_x: float = 2
    seat_y: float = 1.92
    ear: float = 1.2
    sub_x: float = 2
    sub_y: float = 0.3
    sub_z: float = 0.3
    crossover: float = 80
    sub_gain: float = 0
    delay: float = 0
    reflection: float = 0.45
    sub: bool = False
    invert: bool = False

    @property
    def seat(self):
        return self.seat_x, self.seat_y, self.ear

    @property
    def dimensions(self):
        return self.width, self.length, self.height

    @property
    def sources(self):
        pair = (
            (self.left, self.front, self.tweeter),
            (self.width - self.right, self.front, self.tweeter),
        )
        return (*pair, (self.sub_x, self.sub_y, self.sub_z)) if self.sub else pair

    def __post_init__(self):
        for k, (low, high) in LIMITS.items():
            value = getattr(self, k)
            if type(value) not in (float, int) or not low <= value <= high:
                raise ValueError(f"Check {k.replace('_', ' ')}. Expected {low} to {high}.")
        if type(self.sub) is not bool or type(self.invert) is not bool:
            raise ValueError("Invalid subwoofer options.")
        if self.left + self.right >= self.width:
            raise ValueError("Side gaps must leave space between the two monitors.")
        for p in (*self.sources, self.seat):
            if any(not 0 < x < limit for x, limit in zip(p, self.dimensions)):
                raise ValueError("Place the listener and active sources inside the room.")
        if any(dist(self.seat, p) < 0.1 for p in self.sources):
            raise ValueError("Keep the listener at least 10 cm from every source.")


def load_plan(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("Placement file exceeds 8 KiB.")
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict) or obj.get("format") != "adam-placement-1":
            raise ValueError("Choose an ADAM placement file.")
        v = obj.get("plan")
        if not isinstance(v, dict) or set(v) != set(asdict(Plan())):
            raise ValueError("Missing or unexpected placement fields.")
        return Plan(**v)
    except (RecursionError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid placement file.") from exc


def save_plan(path, plan):
    Path(path).write_text(
        json.dumps({"format": "adam-placement-1", "plan": asdict(plan)}, indent=2, allow_nan=False),
        encoding="utf-8",
    )


def modes(plan, limit=200):
    """Return nonzero mode indices and normalized source/receiver pressure products."""
    if not isfinite(limit) or not 20 <= limit <= 300:
        raise ValueError("Use a cutoff from 20 to 300 Hz.")
    dimensions = plan.dimensions
    ranges = [range(int(2 * d * limit / SPEED) + 1) for d in dimensions]
    rows = []
    for indices in product(*ranges):
        f = SPEED / 2 * sqrt(sum((n / d) ** 2 for n, d in zip(indices, dimensions)))
        if 0 < f <= limit:

            def weight(point):
                x, y, z = (cos(pi * n * p / d) for n, p, d in zip(indices, point, dimensions))
                return x * y * z

            coupling = abs(weight(plan.seat)) * max(abs(weight(s)) for s in plan.sources[:2])
            rows.append((f, indices, coupling))
    return sorted(rows)


def images(plan, source):
    for axis, dimension in enumerate(plan.dimensions):
        for wall in (0, dimension):
            image = list(source)
            image[axis] = 2 * wall - source[axis]
            yield dist(plan.seat, image)


def first_dip(plan, source):
    """First phase opposition between direct and front-wall paths."""
    delta = tuple(images(plan, source))[2] - dist(plan.seat, source)
    return SPEED / (2 * delta)


def source_pressures(plan, frequencies=FREQUENCIES):
    """Complex paths for the direct sources and one image per wall."""
    f = np.asarray(frequencies, dtype=float)
    if f.ndim != 1 or not f.size or not (np.isfinite(f) & (f > 0)).all():
        raise ValueError("Expected positive frequencies.")
    w = -2j * pi * f / SPEED

    def path(s):
        d = dist(plan.seat, s)
        wave = np.exp(w * d) / d
        if plan.reflection:
            for length in images(plan, s):
                wave += plan.reflection * np.exp(w * length) / length
        return wave

    return tuple(map(path, plan.sources))


def response(plan, frequencies=FREQUENCIES):
    """Coherent pressure for a mono signal. Equalized at 1 m, one reflection per wall."""
    left, right, *sub = source_pressures(plan, frequencies)
    f = np.asarray(frequencies, dtype=float)
    mix = (left + right) / 2
    if plan.sub:
        # Ideal acoustic LR4 outputs share phase. Only their relative phase matters.
        ratio = (f / plan.crossover) ** 4
        low = sub[0] * 10 ** (plan.sub_gain / 20) * np.exp(-2j * pi * f * plan.delay / 1000)
        mix = (mix * ratio + (-low if plan.invert else low)) / (1 + ratio)
    reference = sum(1 / dist(plan.seat, s) for s in plan.sources[:2]) / 2
    return 20 * np.log10(np.maximum(abs(mix) / reference, 1e-5))


def csv_rows(plan, reference=None):
    active = response(plan)
    ref = response(reference) if reference else None
    yield ["frequency_hz", "simulated_db", "reference_db"]
    for i, f in enumerate(FREQUENCIES):
        yield [round(f, 4), round(active[i], 4), round(ref[i], 4) if ref is not None else ""]
