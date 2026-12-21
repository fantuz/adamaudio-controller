"""Compare Guided placements and matched channels using the listening-area evidence gates."""

import math
from dataclasses import dataclass

from . import survey, surveyinsights, surveyio

STEREO = "Left − Right"
SEAT = survey.GUIDED[0]


@dataclass(frozen=True)
class Band:
    hz: float
    confidence: str
    note: str
    missing: frozenset[str]
    before: tuple[float, ...] = ()
    after: tuple[float, ...] = ()

    def values(self, stage):
        if stage == "Change":
            return tuple(b - a for a, b in zip(self.before, self.after, strict=True))
        return {"Before": self.before, "After": self.after}[stage]

    def summary(self, stereo):
        """Use the original five positions only. Return Before and After in dB."""
        if not self.before:
            return None
        if stereo:
            return max(map(abs, self.before)), max(map(abs, self.after))
        return max(self.before) - min(self.before), max(self.after) - min(self.after)

    def positions(self, stage, *, interpolate=False):
        """Only illustrate the four midpoints when both endpoints are usable."""
        values = self.values(stage)
        if not values:
            return {name: None for name in survey.GUIDED if name not in self.missing}
        if interpolate:
            values = tuple((values[0] + v) / 2 for v in values)
        return dict(zip(survey.GUIDED, values, strict=True))


def _compare(bands, reference):
    hz = bands[0]["hz"]
    missing = frozenset(
        zone
        for zone in survey.GUIDED
        if any(None in band["positions"][zone].values() for band in bands)
    )
    # Do not recompute eligibility from the raw levels. They remain present even on hold.
    weakest = min(
        bands,
        key=lambda b: ("Withheld", "Indicative", "Repeatable").index(b["confidence"]),
    )
    status, note = weakest["confidence"], weakest["note"]
    if status == "Withheld":
        return Band(hz, status, note, missing)

    def offsets(stage):
        first = bands[0]["positions"]
        if len(bands) == 2:
            other = bands[1]["positions"]
            return tuple(first[z][stage] - other[z][stage] for z in survey.GUIDED)
        return tuple(first[z][stage] - first[reference][stage] for z in survey.GUIDED)

    return Band(hz, status, note, missing, offsets("before"), offsets("after"))


def matrix(reports, profile, view, reference=SEAT):
    """A side switch must never change the source, processing or sample rate."""
    mode, _, origin, processing, rate = profile
    profiles = {r["profile"]: r["bands"] for r in reports}
    sides = ("Left", "Right") if view == STEREO else (view,)
    required = [(mode, side, origin, processing, rate) for side in sides]
    for key in required:
        if key not in profiles:
            note = f"No matching {key[1]} Guided setup. Check source, rate and processing."
            return [Band(hz, "Withheld", note, frozenset(survey.GUIDED)) for hz in survey.BANDS]
    return [
        _compare(bands, reference) for bands in zip(*(profiles[k] for k in required), strict=True)
    ]


def example():
    """A silent two-sided illustration with a narrowing low band and wider high band."""
    rows = []
    for stage in survey.STAGES:
        for task in surveyio.sequence("Guided", stage):
            i = survey.GUIDED.index(task["zone"])
            side = 1 if task["side"] == "Left" else -1
            low, high = (1.0, 0.3) if stage == "Before" else (0.35, 0.9)
            levels = [
                -28
                + side * math.cos(b / 3)
                + (0, 4, -2, 2, -3)[i] * low * math.exp(-((b - 3) ** 2) / 7)
                + (0, -3, 1, 3, 2)[i] * side * high * math.sin(b / 2) * b / 23
                for b in range(len(survey.BANDS))
            ]
            rows.append(
                dict(
                    task,
                    origin="Demo",
                    processing="off",
                    rate=48000,
                    levels=levels,
                    spread=[0.0] * len(levels),
                    peak=-9,
                    snr=43 + len(rows) / 100,
                    drift=0,
                    step_error=None,
                    warnings=[],
                )
            )
    return surveyinsights.listening_area(rows)
