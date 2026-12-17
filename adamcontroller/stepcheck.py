"""Offline repeated A–B–A checks. No playback, mic, or controller access."""

import csv
import io
import math
from dataclasses import dataclass
from pathlib import Path
from random import Random
from statistics import median

LIMIT = 100
PROFILES = ("Reference", "USB mic · noise", "Built-in · compressed", "Gain drift", "Unstable")
FIELDS = ("source", "target_db", "a_db", "b_db", "return_db", "clipped")


@dataclass(frozen=True)
class Cycle:
    a: float
    b: float
    end: float
    clipped: bool = False

    def __post_init__(self):
        if any(
            type(x) not in (int, float) or not -240 <= x <= 180 for x in (self.a, self.b, self.end)
        ):
            raise ValueError("Enter finite relative levels from −240 to +180 dB.")
        if type(self.clipped) is not bool:
            raise ValueError("Invalid clip flag.")

    @property
    def step(self):
        return self.b - (self.a + self.end) / 2

    @property
    def drift(self):
        return self.end - self.a


@dataclass(frozen=True)
class Series:
    target: float
    cycles: tuple[Cycle, ...]
    source: str

    def __post_init__(self):
        if self.target not in (-0.5, 0.5) or self.source not in ("simulation", "meter", "file"):
            raise ValueError("Use a target of ±0.5 dB and one source.")
        if not 1 <= len(self.cycles) <= LIMIT or not all(isinstance(x, Cycle) for x in self.cycles):
            raise ValueError(f"Use 1 to {LIMIT} complete A–B–A cycles.")


@dataclass(frozen=True)
class Result:
    status: str
    reasons: tuple[str, ...]
    median_db: float
    error_db: float
    spread_db: float
    drift_db: float
    confidence: str


def assess(series):
    """Conservative repeatability screen, not a statistical confidence interval."""
    changes = [c.step for c in series.cycles]
    baselines = [level for c in series.cycles for level in (c.a, c.end)]
    center = median(changes)
    spread = max(changes) - min(changes)
    drift = max(baselines) - min(baselines)
    error = center - series.target
    reasons = []
    if any(c.clipped for c in series.cycles):
        reasons.append("Clipping reported. Reduce input gain.")
    if len(changes) < 3:
        reasons.append("Record at least three cycles.")
    if drift > 0.2 + 1e-9:
        reasons.append("Baseline drift. Check gain and mic position.")
    if spread > 0.2 + 1e-9:
        reasons.append("Inconsistent steps. Check noise and automatic processing.")
    status = "Inconclusive" if reasons else "Consistent"
    if not reasons and abs(error) > 0.1 + 1e-9:
        status = "Off target"
        if center * series.target < 0:
            reasons.append("Opposite direction. Check the order of A and B.")
        elif abs(center) < abs(series.target):
            reasons.append("Reduced step. Check gain control or compression.")
        else:
            reasons.append("Larger step than expected. Check the source.")
    confidence = "Low"
    if status != "Inconclusive":
        confidence = (
            "High" if len(changes) >= 5 and max(spread, drift) <= 0.1 + 1e-9 else "Moderate"
        )
    return Result(status, tuple(reasons), center, error, spread, drift, confidence)


def simulate(profile, target=-0.5):
    if profile not in PROFILES:
        raise ValueError("Unknown simulation.")
    rng = Random(140)
    rows = []
    for i in range(10):
        a = -24 + (i * 0.09 if profile == PROFILES[3] else 0)
        delta = target
        if profile == PROFILES[1]:
            a += rng.uniform(-0.04, 0.04)
            delta += rng.uniform(-0.07, 0.07)
        elif profile == PROFILES[2]:
            delta *= 0.36
        elif profile == PROFILES[4]:
            delta += (-1) ** i * 0.25
        rows.append(Cycle(a, a + delta, a))
    return Series(target, tuple(rows), "simulation")


def csv_text(series):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(FIELDS)
    for c in series.cycles:
        w.writerow([series.source, series.target, c.a, c.b, c.end, int(c.clipped)])
    return out.getvalue()


def load_cycles(path):
    with Path(path).open("rb") as f:
        raw = f.read(32769)
    if len(raw) > 32768:
        raise ValueError("Step CSV exceeds 32 KiB.")
    try:
        rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        if tuple(next(rows, ())) != FIELDS:
            raise ValueError("Expected CSV columns " + ", ".join(FIELDS))
        cycles = []
        initial = None
        for line, fields in enumerate(rows, 2):
            if len(fields) != 6 or fields[-1] not in ("0", "1"):
                raise ValueError(f"Check line {line} and use 0 or 1 for clipped.")
            source, goal, a, b, end, flag = fields
            target = float(goal)
            if initial is None:
                initial = source, target
            if (source, target) != initial or not math.isfinite(target):
                raise ValueError("Keep the same source and target throughout.")
            cycles.append(Cycle(float(a), float(b), float(end), flag == "1"))
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("Invalid UTF-8 step CSV.") from exc
    if not initial:
        raise ValueError("No cycles in the file.")
    return Series(initial[1], tuple(cycles), initial[0])
