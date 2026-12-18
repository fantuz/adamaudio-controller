"""Offline, coherent bass predictions for a stereo pair with zero, one or two subs.

Distances in metres, time offsets in ms, ideal analogue crossovers. No device
capabilities, measured sensitivities or acoustic limits are implied by a model label.
"""

from dataclasses import dataclass, replace
from math import dist

import numpy as np

from .alignment import BAND
from .placement import FREQUENCIES, LIMITS, SPEED, Plan
from .response import alignment_pressures

MODELS = ("Generic", "Sub8 PRO", "Sub10 PRO")
FILTERS = ("LR4", "LR2", "BW2", "BW4", "BW1", "Off")
_FLOOR = 1e-5


def _validate(value, name):
    lo, hi = LIMITS[name]
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"Check {name.replace('_', ' ')}. Expected {lo} to {hi}.")


@dataclass(frozen=True)
class Sub:
    x: float = 1.0
    y: float = 0.45
    z: float = 0.3
    gain: float = 0.0
    delay: float = 0.0
    invert: bool = False
    model: str = "Generic"

    def __post_init__(self):
        for name in ("x", "y", "z", "gain"):
            _validate(getattr(self, name), "sub_" + name)
        _validate(self.delay, "delay")
        if (
            type(self.invert) is not bool
            or not isinstance(self.model, str)
            or self.model not in MODELS
        ):
            raise ValueError("Check the subwoofer model and polarity.")

    @property
    def xyz(self):
        return self.x, self.y, self.z


@dataclass(frozen=True)
class Layout:
    room: Plan = Plan()
    subs: tuple[Sub, ...] = ()
    shared: bool = False
    hp: str = "LR4"
    lp: str = "LR4"
    hp_hz: float = 80.0
    lp_hz: float = 80.0

    def __post_init__(self):
        if not isinstance(self.room, Plan) or self.room.sub:
            raise ValueError("Use a stereo room plan. Add subs separately or import the old plan.")
        if not isinstance(self.subs, tuple) or len(self.subs) > 2:
            raise ValueError("Use zero, one or two subwoofers.")
        if type(self.shared) is not bool or (self.shared and len(self.subs) != 2):
            raise ValueError("A shared output needs two subwoofers.")
        for sub in self.subs:
            if not isinstance(sub, Sub):
                raise ValueError("Invalid subwoofer settings.")
            if any(x >= d for x, d in zip(sub.xyz, self.room.dimensions)):
                raise ValueError("Place the subwoofers inside the room.")
            if dist(sub.xyz, self.room.seat) < 0.1:
                raise ValueError("Keep the listener at least 10 cm from each subwoofer.")
        if self.shared:
            a, b = self.subs
            if (a.gain, a.delay, a.invert) != (b.gain, b.delay, b.invert):
                raise ValueError("A shared output needs matching gain, delay and polarity.")
        for shape in (self.hp, self.lp):
            if not isinstance(shape, str) or shape not in FILTERS:
                raise ValueError("Choose a supported filter.")
        _validate(self.hp_hz, "crossover")
        _validate(self.lp_hz, "crossover")

    @property
    def sources(self):
        return (*self.room.sources, *(s.xyz for s in self.subs))


def from_plan(plan):
    """Preserve the legacy LR4 layout, moving the active sub into the source list."""
    if not isinstance(plan, Plan):
        raise ValueError("Choose a room plan.")
    subs = ()
    if plan.sub:
        subs = (Sub(plan.sub_x, plan.sub_y, plan.sub_z, plan.sub_gain, plan.delay, plan.invert),)
    return Layout(
        room=replace(plan, sub=False),
        subs=subs,
        hp_hz=plan.crossover,
        lp_hz=plan.crossover,
    )


def _frequencies(values):
    """Frequency axis for analytical sweeps and single-frequency map slices."""
    f = np.asarray(values)
    if (
        f.ndim != 1
        or not f.size
        or f.dtype.kind not in "iuf"
        or not np.isfinite(f).all()
        or f[0] <= 0
        or f[-1] > 1_000_000
        or np.any(f[1:] <= f[:-1])
    ):
        raise ValueError("Use increasing positive frequencies in Hz.")
    return f.astype(float, copy=False)


def _transfer(f, shape, cutoff, high):
    """Normalised analog prototypes, including the shared LR all-pass phase."""
    if shape == "Off":
        return np.ones_like(f, dtype=complex)
    s = 1j * f / cutoff
    if shape == "LR2":
        denominator = (1 + s) ** 2
        order = 2
    elif shape == "LR4":
        denominator = (1 + np.sqrt(2) * s + s**2) ** 2
        order = 4
    elif shape == "BW1":
        denominator = 1 + s
        order = 1
    elif shape == "BW2":
        denominator = 1 + np.sqrt(2) * s + s**2
        order = 2
    elif shape == "BW4":
        denominator = np.ones_like(s, dtype=complex)
        for angle in (np.pi / 8, 3 * np.pi / 8):
            denominator *= 1 + 2 * np.cos(angle) * s + s**2
        order = 4
    else:
        raise ValueError("Choose a supported filter family and order.")
    return (s**order if high else 1) / denominator


def filters(layout, hz):
    """Main HP and sub LP. A stereo-only layout bypasses bass management."""
    f = _frequencies(hz)
    if not layout.subs:
        return np.ones_like(f, dtype=complex), np.zeros_like(f, dtype=complex)
    # LR2 naturally sums out of phase. The planner exposes polarity explicitly.
    return _transfer(f, layout.hp, layout.hp_hz, True), _transfer(f, layout.lp, layout.lp_hz, False)


def paths(layout, frequencies, xyz):
    """Normalised direct and first image pressures, indexed by receiver, source, Hz.

    Each receiver uses the direct, aligned pair at that point as its reference.
    Each main has half weight. Each sub has full weight at unity gain.
    """
    f = _frequencies(frequencies)
    room = layout.room
    points = np.asarray(xyz)
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or points.dtype.kind not in "iuf"
        or not ((points > 0) & (points < room.dimensions)).all()
    ):
        raise ValueError("Place listening points inside the room.")
    emitters = np.asarray(layout.sources, dtype=float)
    direct = np.linalg.norm(points[:, None, :] - emitters, axis=-1)
    if (direct < 0.1).any():
        raise ValueError("Keep the listener at least 10 cm from every source.")
    w = (-2j * np.pi / SPEED) * f

    def pressure(distance):
        metres = distance[..., None]
        return np.exp(metres * w) / metres

    wave = pressure(direct)
    if room.reflection:
        for axis, width in enumerate(room.dimensions):
            for wall in (0, width):
                image = emitters.copy()
                image[:, axis] = 2 * wall - emitters[:, axis]
                reflected = np.linalg.norm(points[:, None, :] - image, axis=-1)
                wave += room.reflection * pressure(reflected)
    wave[:, :2] *= 0.5
    return wave / (1 / direct[:, :2]).mean(axis=1)[:, None, None]


def sources(layout, hz, seat=None):
    """Unfiltered stereo sum and individual subwoofer paths at one location."""
    point = layout.room.seat if seat is None else seat
    left, right, *subs = paths(layout, hz, [point])[0]
    return (left + right, *subs)


def branches(layout, hz, raw):
    """Apply the two filter branches and sub controls to arrays indexed by Hz last."""
    hz = _frequencies(hz)
    hp, lp = filters(layout, hz)
    main = raw[0] * hp
    subs = []
    for pressure, sub in zip(raw[1:], layout.subs, strict=True):
        scale = (-1 if sub.invert else 1) * 10 ** (sub.gain / 20)
        subs.append(pressure * lp * scale * np.exp((-2j * np.pi * sub.delay / 1000) * hz))
    return main, tuple(subs)


def summed(layout, frequencies, xyz):
    """Vectorised coherent sum for a map slice, with the same model as response()."""
    f = _frequencies(frequencies)
    wave = paths(layout, f, xyz)
    main, subs = branches(layout, f, (wave[:, 0] + wave[:, 1], *wave[:, 2:].transpose(1, 0, 2)))
    return main + sum(subs)


def db(signal):
    """Level relative to unity with a −100 dB plotting floor."""
    return 20 * np.log10(np.maximum(np.abs(signal), _FLOOR))


def loss(main, *subs):
    """Cancellation loss against perfect alignment at each frequency, in dB."""
    maximum = abs(main) + sum(abs(s) for s in subs)
    return np.maximum(0.0, db(maximum) - db(main + sum(subs)))


def phase(signal):
    """Wrapped degrees. Values at the response floor cannot resolve phase."""
    valid = np.abs(signal) > _FLOOR
    return np.ma.masked_invalid(np.where(valid, np.angle(signal, deg=True), np.nan))


def group_delay(signal, hz):
    """Group delay in ms. Mask nulls and ambiguous phase differences."""
    f = _frequencies(hz)
    if f.shape != np.shape(signal):
        raise ValueError("Group delay needs a response at each frequency.")
    if f.size < 2:
        return np.ma.masked_invalid(np.full(f.shape, np.nan))
    angle = np.unwrap(np.angle(signal))
    valid = np.abs(signal) > _FLOOR
    usable = valid[1:] & valid[:-1] & (abs(np.diff(angle)) < np.deg2rad(170))
    # Each interior derivative needs both adjacent intervals.
    mask = np.r_[True, usable] & np.r_[usable, True]
    delay = -1000 / (2 * np.pi) * np.gradient(angle, f)
    return np.ma.masked_invalid(np.where(mask, delay, np.nan))


def referenced(curves, *, shared_reference=False):
    """Transfer functions on BAND relative to one common median main magnitude."""
    pressures = alignment_pressures(curves, shared_reference=shared_reference)
    reference = np.median(np.abs(pressures[0]))
    return tuple(p / reference for p in pressures)


@dataclass(frozen=True, eq=False)
class Response:
    hz: np.ndarray
    main: np.ndarray
    subs: tuple[np.ndarray, ...]
    total: np.ndarray
    db: np.ndarray
    phase: np.ma.MaskedArray
    group_ms: np.ma.MaskedArray
    loss: np.ndarray
    headroom: float


def response(layout, hz=FREQUENCIES, seat=None, traces=None):
    """Predict using either room geometry or a set of referenced single-seat traces."""
    f = _frequencies(hz)
    if traces is None:
        raw = sources(layout, f, seat)
    else:
        if seat is not None or not np.array_equal(f, BAND):
            raise ValueError("REW traces only apply at the measured seat on the 30–160 Hz grid.")
        if not isinstance(traces, tuple) or len(traces) != 1 + len(layout.subs) or not layout.subs:
            raise ValueError("Match the active subwoofers to the imported responses.")
        for p in traces:
            if (
                not isinstance(p, np.ndarray)
                or p.shape != f.shape
                or p.dtype.kind != "c"
                or not np.isfinite(p).all()
            ):
                raise ValueError("Choose time-referenced responses on the alignment grid.")
        raw = traces
    main, subs = branches(layout, f, raw)
    total = main + sum(subs)
    levels = db(total)
    return Response(
        f.copy(),
        main,
        subs,
        total,
        levels,
        phase(total),
        group_delay(total, f),
        loss(main, *subs),
        max(0.0, float(levels.max())),
    )
