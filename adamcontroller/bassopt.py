"""Five-seat predictions for the offline bass planner. No measured inputs or device I/O."""

from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product
from math import dist

import numpy as np

from .alignment import BAND
from .bass import Layout, branches, db, filters, paths, summed

PRIORITIES = ("Reference seat", "Balanced listening area", "Maximum consistency")
SEATS = ("Seat", "20 cm left", "20 cm right", "20 cm forward", "20 cm back")
_OFFSETS = ((0, 0), (-0.2, 0), (0.2, 0), (0, -0.2), (0, 0.2))


def points(layout):
    """Keep the full comparison area fixed. A missing seat could flatter a candidate."""
    room = layout.room
    seats = tuple((room.seat_x + x, room.seat_y + y, room.ear) for x, y in _OFFSETS)
    for label, seat in zip(SEATS, seats):
        if not (0 < seat[0] < room.width and 0 < seat[1] < room.length):
            raise ValueError(f"{label} is outside the room. Keep a 20 cm margin around the seat.")
        if any(dist(seat, p) < 0.1 for p in layout.sources):
            raise ValueError(f"{label} is too close to a source. Allow at least 10 cm.")
    return seats


@dataclass(frozen=True)
class Score:
    layout: Layout
    value: float
    mean: float
    worst: float
    spread: float
    loss: float
    rms: tuple[float, ...]
    offset: float


def _metrics(total, ceiling, priority):
    """Broadcast over candidate rows. The last axes are always seat and frequency."""
    level = db(total)
    offset = -np.mean(level, axis=(-2, -1))
    # One level adjustment for the whole room. Preserve differences between seats.
    rms = np.sqrt(np.mean((level + offset[..., None, None]) ** 2, axis=-1))
    mean, worst = rms.mean(axis=-1), rms.max(axis=-1)
    spread = np.sqrt(np.mean(np.ptp(level, axis=-2) ** 2, axis=-1))
    loss = np.maximum(0, db(ceiling) - level)
    if priority == PRIORITIES[0]:
        loss = loss[..., :1, :]
        error = rms[..., 0]
    elif priority == PRIORITIES[1]:
        error = np.hypot((mean + worst) / 2, 0.25 * spread)
    elif priority == PRIORITIES[2]:
        error = np.hypot(0.5 * worst, spread)
    else:
        raise ValueError("Choose a bass optimisation priority.")
    penalty = np.sqrt(np.mean(loss**2, axis=(-2, -1)))
    return np.hypot(error, 0.5 * penalty), mean, worst, spread, penalty, rms, offset


def _paths(layout):
    # Reuse all geometric paths across circuit choices and delay trials.
    left, right, *subs = paths(layout, BAND, points(layout)).transpose(1, 0, 2)
    return (left + right, *subs)


def _drive(gain, delay, invert):
    return 10 ** (gain / 20) * (1 - 2 * invert) * np.exp(-2j * np.pi * BAND * delay / 1000)


@lru_cache(maxsize=128)
def score(layout, priority=PRIORITIES[1]):
    main, subs = branches(layout, BAND, _paths(layout))
    value, mean, worst, spread, loss, rms, offset = _metrics(
        main + sum(subs), abs(main) + sum(map(abs, subs)), priority
    )
    return Score(
        layout,
        float(value),
        float(mean),
        float(worst),
        float(spread),
        float(loss),
        tuple(map(float, rms)),
        float(offset),
    )


def _shift(layout, dx=0, dy=0, side=0, front=0):
    p = layout.room
    return replace(
        layout,
        room=replace(
            p,
            left=round(p.left + side, 8),
            right=round(p.right + side, 8),
            front=round(p.front + front, 8),
            seat_x=round(p.seat_x + dx, 8),
            seat_y=round(p.seat_y + dy, 8),
        ),
    )


def _change(layout, index, **settings):
    return replace(
        layout,
        subs=tuple(
            replace(s, **settings) if layout.shared or i == index else s
            for i, s in enumerate(layout.subs)
        ),
    )


def sensitivity(layout, priority=PRIORITIES[1]):
    """Return absolute scores for feasible small setup errors, one change at a time."""
    score(layout, priority)
    values = {}
    for dx, dy, name in (
        (-0.1, 0, "left"),
        (0.1, 0, "right"),
        (0, -0.1, "forward"),
        (0, 0.1, "back"),
    ):
        try:
            values[f"Seat 10 cm {name}"] = score(_shift(layout, dx, dy), priority).value
        except ValueError:
            # The new footprint need not fit, even if the original one did.
            continue
    for i, sub in enumerate(layout.subs[:1] if layout.shared else layout.subs):
        label = "Both subs" if layout.shared else ("Sub A", "Sub B")[i]
        for delta in (-0.25, 0.25):
            if 0 <= sub.delay + delta <= 25:
                moved = _change(layout, i, delay=sub.delay + delta)
                values[f"{label} {delta:+.2f} ms"] = score(moved, priority).value
    return values


def _placements(layout, move):
    yield layout
    if not move:
        return
    if not layout.subs:
        for (dx, dy), side, front in product(_OFFSETS, (-0.2, 0, 0.2), (-0.2, 0, 0.2)):
            try:
                candidate = _shift(layout, dx, dy, side, front)
                points(candidate)
            except ValueError:
                continue
            yield candidate
        return

    a, b, c, d = (0.25, 0.1), (0.75, 0.1), (0.25, 0.9), (0.75, 0.9)
    patterns = ((a, b), (a, d), (b, c), ((0.5, 0.1), (0.5, 0.9)))
    if len(layout.subs) == 1:
        patterns = ((a,), (b,), ((0.5, 0.1),), ((0.5, 0.9),))
    for positions in patterns:
        subs = tuple(
            replace(s, x=round(layout.room.width * x, 2), y=round(layout.room.length * y, 2))
            for s, (x, y) in zip(layout.subs, positions)
        )
        try:
            candidate = replace(layout, subs=subs)
            points(candidate)
        except ValueError:
            continue
        yield candidate


def _trials(sub, refine):
    # Include the unchanged controls first, even for an unusual gain or delay.
    if refine:
        gains = {sub.gain + i for i in (-2, -1, 0, 1, 2)}
        delays = {sub.delay + i / 4 for i in range(-4, 5)}
    else:
        gains = {-12, -9, -6, -3, 0, 3, 6, sub.gain}
        delays = {*range(13), sub.delay}
    first = (sub.gain, sub.delay, sub.invert)
    yield first
    for params in product(sorted(gains), sorted(delays), (False, True)):
        if params != first and -15 <= params[0] <= 6 and 0 <= params[1] <= 25:
            yield params


def _tune(layout, raw, priority, index, refine):
    """Search one signal at a time, keeping the magnitude ceiling for each radiator."""
    hp, lp = filters(layout, BAND)
    fixed = raw[0] * hp
    ceiling = abs(fixed)
    varying = []
    for i, (sub, path) in enumerate(zip(layout.subs, raw[1:])):
        if layout.shared or i == index:
            varying.append(path * lp)
        else:
            part = path * lp * _drive(sub.gain, sub.delay, sub.invert)
            fixed += part
            ceiling += abs(part)
    options = list(_trials(layout.subs[index], refine))
    gains, delays, flags = np.asarray(options, dtype=float).T[:, :, None, None]
    drive = _drive(gains, delays, flags)
    total = fixed + drive * sum(varying)
    limit = ceiling + abs(drive) * sum(map(abs, varying))
    values = _metrics(total, limit, priority)[0]
    gain, delay, invert = options[int(np.argmin(values))]
    return _change(layout, index, gain=gain, delay=delay, invert=invert)


def _sub_key(s):
    return s.x, s.y, s.z, s.gain, s.delay, s.invert, s.model


def optimise(
    layout, priority=PRIORITIES[1], move=False, cancel=lambda: False, progress=lambda pct: None
):
    """Bounded coordinate search. Discard all intermediate results on cancellation."""
    if type(move) is not bool:
        raise ValueError("Choose whether to move sources.")
    if cancel():
        return ()
    progress(0)
    results = {layout: score(layout, priority)}
    # Canonicalise before placement and coordinate search, then restore A/B identity.
    swap = len(layout.subs) == 2 and _sub_key(layout.subs[1]) < _sub_key(layout.subs[0])
    if swap:
        layout = replace(layout, subs=layout.subs[::-1])
    locations = list(dict.fromkeys(_placements(layout, move)))
    cuts = [(layout.hp_hz, layout.lp_hz)]
    if layout.subs:
        for hz in (60, 70, 80, 90, 100, 120):
            pair = (
                hz if layout.hp != "Off" else layout.hp_hz,
                hz if layout.lp != "Off" else layout.lp_hz,
            )
            if pair not in cuts:
                cuts.append(pair)
    count = 0
    for location in locations:
        raw = _paths(location) if layout.subs else None
        for hp_hz, lp_hz in cuts:
            if cancel():
                return ()
            trial = replace(location, hp_hz=hp_hz, lp_hz=lp_hz)
            # Two passes bring the first sub back into play after adjusting the second.
            for refine in (False, True):
                for index in range(1 if layout.shared else len(layout.subs)):
                    if cancel():
                        return ()
                    trial = _tune(trial, raw, priority, index, refine)
            if swap:
                trial = replace(trial, subs=trial.subs[::-1])
            results[trial] = score(trial, priority)
            count += 1
            progress(count * 100 // (len(locations) * len(cuts)))
    if cancel():
        return ()
    return tuple(sorted(results.values(), key=lambda r: r.value)[:10])


def heatmap(layout, hz, nx=48, ny=48):
    """Cell centres at ear height, front first. NaN marks the 10 cm source exclusions."""
    if type(hz) not in (int, float) or not 20 <= hz <= 300:
        raise ValueError("Use a map frequency of 20 to 300 Hz.")
    if any(type(n) is not int or not 1 <= n <= 256 for n in (nx, ny)):
        raise ValueError("Use 1 to 256 cells on each axis.")
    room = layout.room
    x = (np.arange(nx) + 0.5) * room.width / nx
    y = (np.arange(ny) + 0.5) * room.length / ny
    xx, yy = np.meshgrid(x, y)
    xyz = np.column_stack((xx.ravel(), yy.ravel(), np.full(nx * ny, room.ear)))
    ok = np.ones(len(xyz), dtype=bool)
    for p in layout.sources:
        ok &= np.linalg.norm(xyz - p, axis=1) >= 0.1
    cells = np.full(len(xyz), np.nan)
    if ok.any():
        cells[ok] = db(summed(layout, np.array([hz]), xyz[ok])[:, 0])
    return cells.reshape(ny, nx)
