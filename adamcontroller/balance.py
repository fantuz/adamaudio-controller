"""Offline stereo balance across seats. Relative dB, with Left minus Right positive."""

from dataclasses import dataclass

import numpy as np

from .response import from_takes
from .roominsights import repeatability
from .roomsession import POSITIONS, read_session
from .stereoreview import Pair, _coverage, _sample, local

FORMAT = "adamaudio-controller/balance"
MAX_SEATS = 12
SEATS = POSITIONS + tuple(f"Seat {i}" for i in range(1, MAX_SEATS + 1))
BANDS = (("Bass", 40, 250), ("Midrange", 250, 2000), ("Treble", 2000, 12000))
CLIP = float(20 * np.log10(0.999))
EPS = 1e-8
NOISE = "Low signal-to-noise ratio. Reduce background noise and repeat."
CLIPPING = "Possible clipping. Lower the input gain and repeat."
CLOCK = "Excessive clock drift. Check the recording setup."
UNSTABLE = "Inconsistent repeats. Keep the microphone position and gain fixed."
EXTREME = "A band exceeds 6 dB of imbalance. Check levels and routing."
SPREAD = "Large variation within a band. Review placement before adjusting volume."
CONFLICT = "Seats or frequency bands disagree. A single level cut is inappropriate."
BLOCKERS = (NOISE, CLIPPING, CLOCK, UNSTABLE, EXTREME, SPREAD, CONFLICT)
DEMO = "Simulated responses cannot establish real measurement accuracy."
ONCE = "At least one position has only one pair. Repeat both sides to check consistency."
MISSING = "Signal, peak or clock information is missing. Check the original recording."
RAW = "No microphone correction recorded. Check microphone orientation and coloration."
CORRECTED = "Correction recorded. Verify the same microphone file and orientation throughout."
WARNINGS = (DEMO, ONCE, MISSING, RAW, CORRECTED)


@dataclass(frozen=True)
class Sample:
    """One stereo capture. Quality metrics describe the worse of its two sides."""

    seat: str
    pair: Pair
    snr_db: float | None = None
    peak_dbfs: float | None = None
    clock_ppm: float | None = None
    unstable: bool = False
    rate: int | None = None
    sweep_dbfs: float | None = None

    def __post_init__(self):
        if type(self.seat) is not str or self.seat not in SEATS or type(self.pair) is not Pair:
            raise ValueError("Use a standard seat and a separate Left and Right pair.")
        if self.pair.left.position and self.pair.left.position != self.seat:
            raise ValueError("Keep the position recorded with the measurement.")
        if self.pair.left is self.pair.right:
            raise ValueError("Use independent Left and Right measurements.")
        for n, low, high in (
            (self.snr_db, -200, 200),
            (self.peak_dbfs, -180, 6),
            (self.clock_ppm, -2001, 2001),
            (self.sweep_dbfs, -90, -12),
        ):
            if n is not None and (type(n) not in (int, float) or not low <= n <= high):
                raise ValueError("Invalid measurement quality value.")
        if type(self.unstable) is not bool or (
            self.rate is not None
            and (type(self.rate) is not int or self.rate not in (44100, 48000))
        ):
            raise ValueError("Invalid stability flag or sample rate.")

    @property
    def setup(self):
        c = self.pair.left
        return c.simulated, c.corrected, c.tag, self.rate, self.sweep_dbfs


def _example(gaps):
    from .response import Curve

    hz = np.geomspace(20, 20000, 961)
    return tuple(
        Sample(
            seat,
            Pair(
                Curve(
                    "Demo L", hz, np.full_like(hz, gap), side="Left", position=seat, simulated=True
                ),
                Curve("Demo R", hz, np.zeros_like(hz), side="Right", position=seat, simulated=True),
                source="reference",
            ),
        )
        for seat, gap in zip(POSITIONS, gaps)
    )


def example():
    return _example((1.50, 1.00, 0.50))


def example_after():
    return _example((0.40, 0.10, -0.35))


def from_session(path):
    """Use all separate-channel repeats of the selected voicing, keeping capture order."""
    try:
        session = read_session(local(path))
    except OSError:
        raise ValueError("Could not read the local room session.") from None
    tag = session.history[session.selected].tag
    groups = {}
    for t in session.history:
        if t.tag == tag and t.reading.side != "Both":
            sides = groups.setdefault(t.position, {"Left": [], "Right": []})
            sides[t.reading.side].append(t)
    if not groups:
        raise ValueError("The selected voicing needs separate Left and Right takes.")
    samples = []
    for seat, sides in groups.items():
        if len(sides["Left"]) != len(sides["Right"]):
            raise ValueError("Each seat needs the same number of Left and Right takes.")
        unstable = any(repeatability(group).status == "Unstable" for group in sides.values())
        for left, right in zip(sides["Left"], sides["Right"]):
            a, b = left.reading, right.reading
            if a.polarity != b.polarity:
                raise ValueError("Opposite impulse polarities. Verify routing and repeat.")
            pair = Pair(*from_takes((left, right), session.simulated), source="room session")
            samples.append(
                Sample(
                    seat,
                    pair,
                    min(a.snr_db, b.snr_db),
                    max(a.peak_dbfs, b.peak_dbfs),
                    max(abs(a.clock_ppm), abs(b.clock_ppm)),
                    unstable,
                    a.rate,
                    left.sweep_dbfs,
                )
            )
    return tuple(samples)


def _group(samples):
    if not isinstance(samples, (list, tuple)) or not 1 <= len(samples) <= 60:
        raise ValueError("Provide 1 to 60 stereo pairs.")
    groups = {}
    for s in samples:
        if type(s) is not Sample or s.setup != samples[0].setup:
            raise ValueError("Match voicing, simulation, correction and capture settings.")
        groups.setdefault(s.seat, []).append(s)
    if len(groups) > MAX_SEATS:
        raise ValueError("Compare up to twelve positions.")
    return groups


def _summary(samples):
    """One row per seat, without letting repeated measurements weight a seat more."""
    groups = _group(samples)
    reasons = set()
    warnings = set()
    if samples[0].pair.left.simulated:
        warnings.add(DEMO)
    warnings.add(CORRECTED if samples[0].pair.left.corrected else RAW)
    snr = min((s.snr_db for s in samples if s.snr_db is not None), default=None)
    peak = max((s.peak_dbfs for s in samples if s.peak_dbfs is not None), default=None)
    clock = max((abs(s.clock_ppm) for s in samples if s.clock_ppm is not None), default=None)
    if any(None in (s.snr_db, s.peak_dbfs, s.clock_ppm) for s in samples):
        warnings.add(MISSING)
    if snr is not None and snr < 20:
        reasons.add(NOISE)
    if peak is not None and peak >= CLIP:
        reasons.add(CLIPPING)
    if clock is not None and clock > 500:
        reasons.add(CLOCK)
    if any(s.unstable for s in samples):
        reasons.add(UNSTABLE)

    rows = {}
    span = 0.0
    grids = [np.geomspace(low, high, 193) for _, low, high in BANDS]
    for seat, group in groups.items():
        if len(group) == 1:
            warnings.add(ONCE)
        levels = []
        for s in group:
            sides = s.pair.left, s.pair.right
            if not all(_coverage(c, BANDS[0][1], BANDS[-1][2]) for c in sides):
                raise ValueError(
                    "Cover 40–12000 Hz on both sides with gaps no wider than 1/6 octave."
                )
            levels.append([[_sample(c, grid) for grid in grids] for c in sides])
        # [take, side, band, frequency]. Compare raw levels too, so a change
        # in input gain on both sides cannot disappear in the L−R difference.
        levels = np.asarray(levels)
        delta = levels[:, 0] - levels[:, 1]
        if np.max(np.ptp(np.percentile(delta, [10, 90], axis=-1), axis=0)) > 6 + EPS:
            reasons.add(SPREAD)
        gaps = np.median(delta, axis=-1)
        if np.max(abs(gaps)) > 6 + EPS:
            reasons.add(EXTREME)
        span = max(
            span,
            float(np.max(np.ptp(np.median(levels, axis=-1), axis=0))),
            float(np.max(np.ptp(gaps, axis=0))),
        )
        shapes = np.sqrt(np.mean(np.ptp(levels, axis=0) ** 2, axis=-1))
        if span > 0.2 + EPS or np.max(shapes) > 1 + EPS:
            reasons.add(UNSTABLE)
        rows[seat] = [round(float(v), 4) or 0.0 for v in np.median(gaps, axis=0)]
    quality = dict(
        min_snr_db=snr, peak_dbfs=peak, max_clock_ppm=clock, repeat_span_db=round(span, 4)
    )
    return rows, quality, warnings, reasons


def _worst(rows, shift=0.0):
    return round(max(abs(gap + shift) for row in rows.values() for gap in row), 4)


def _proposal(rows):
    """Minimize the largest absolute seat-band residual, breaking ties toward no change."""
    values = [x for row in rows.values() for x in row]
    if min(values) < -0.25 and max(values) > 0.25:
        return None
    options = [
        step / 2
        for step in range(-12, 13)
        if all(abs(x + step / 2) <= abs(x) + 0.25 + EPS for x in values)
    ]
    shift = min(options, key=lambda v: (_worst(rows, v), abs(v)))
    if not shift and _worst(rows) > 0.25:
        return None
    return shift


def analyze(samples, after=()):
    """Return a portable comparison with no input paths, trace labels or samples."""
    rows, quality, warnings, reasons = _summary(samples)
    follow = {}
    if not isinstance(after, (tuple, list)):
        raise ValueError("Use separate follow-up measurements.")
    if after:
        follow, _, notes, issues = _summary(after)
        if rows.keys() != follow.keys() or samples[0].setup != after[0].setup:
            raise ValueError("The follow-up must cover the same seats and measurement setup.")
        if issues:
            raise ValueError(
                "Check follow-up measurements. " + next(r for r in BLOCKERS if r in issues)
            )
        warnings.update(notes)
    shift = _proposal(rows)
    if shift is None:
        reasons.add(CONFLICT)
    blocked = next((r for r in BLOCKERS if r in reasons), "")
    if blocked:
        shift = None
    confidence = "High" if warnings == {CORRECTED} else "Moderate"

    def prediction(v):
        return round(v + shift, 4) or 0.0 if shift is not None else None

    seats = []
    for seat, gaps in rows.items():
        gap = float(np.median(gaps))
        bands = [
            dict(
                name=name,
                hz=[low, high],
                gap_db=v,
                predicted_db=prediction(v),
                actual_db=follow[seat][i] if follow else None,
            )
            for i, ((name, low, high), v) in enumerate(zip(BANDS, gaps))
        ]
        seats.append(
            dict(
                seat=seat,
                repeats=sum(s.seat == seat for s in samples),
                gap_db=gap,
                predicted_db=prediction(gap),
                actual_db=float(np.median(follow[seat])) if follow else None,
                bands=bands,
            )
        )
    return dict(
        format=FORMAT,
        schema=1,
        simulated=samples[0].pair.left.simulated,
        corrected=samples[0].pair.left.corrected,
        confidence="Low" if blocked else confidence,
        warnings=[w for w in WARNINGS if w in warnings],
        blocked=blocked,
        suggested_db=None if blocked else dict(left=min(0.0, shift), right=min(0.0, -shift)),
        worst_db=_worst(rows),
        predicted_worst_db=None if blocked else _worst(rows, shift),
        after_worst_db=_worst(follow) if follow else None,
        seats=seats,
        quality=quality,
    )
