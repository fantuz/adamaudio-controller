"""Immutable snapshots for the local Studio. All levels are integer half-dB steps."""

import re
from dataclasses import dataclass, replace
from uuid import uuid4

from .studio import MAX_NAME, MAX_ROOMS, PAIR_MODELS, Pair, Studio, _Levels


@dataclass(frozen=True)
class Member:
    pair_id: str
    model: str
    levels: _Levels


@dataclass(frozen=True)
class Scene:
    id: str
    name: str
    target_id: str
    members: tuple[Member, ...]


def _id(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("Invalid scene or Studio ID.")


def _targets(studio, target_id):
    _id(target_id)
    if type(studio) is not Studio:
        raise ValueError("Scenes need a Demo Studio.")
    ids = [r.id for r in studio.rooms] + [g.id for g in studio.groups]
    ids.extend(p.id for r in studio.rooms for p in r.pairs)
    if any(type(key) is not str for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("Studio IDs must be unique.")
    pairs = studio.targets(target_id)
    if not 1 <= len(pairs) <= MAX_ROOMS * 2:
        raise ValueError("Choose a target with at least one pair.")
    resolved = {}
    for pair in pairs:
        if type(pair) is not Pair or pair.model not in PAIR_MODELS:
            raise ValueError("Scenes support A Series Demo pairs only.")
        _id(pair.id)
        if pair.id in resolved or type(pair.current) is not _Levels:
            raise ValueError("Invalid or repeated Studio pair.")
        resolved[pair.id] = pair
    return resolved


def _name(value):
    if type(value) is not str or not value.isprintable() or not 1 <= len(value.strip()) <= MAX_NAME:
        raise ValueError(f"Use 1 to {MAX_NAME} printable characters for a scene name.")
    return value.strip()


def capture(studio, target_id, name):
    """Freeze the current target without persisting Studio history or services."""
    pairs = _targets(studio, target_id)
    members = tuple(Member(p.id, p.model, p.current) for p in pairs.values())
    return Scene(uuid4().hex, _name(name), target_id, members)


def _resolve(studio, scene):
    if type(scene) is not Scene:
        raise ValueError("Choose a Studio scene.")
    _id(scene.id)
    if _name(scene.name) != scene.name:
        raise ValueError("Remove leading and trailing spaces from the scene name.")
    pairs = _targets(studio, scene.target_id)
    if type(scene.members) is not tuple or len(scene.members) != len(pairs):
        raise ValueError("The target no longer has the captured pairs.")
    ordered = []
    for member in scene.members:
        if type(member) is not Member or type(member.levels) is not _Levels:
            raise ValueError("Invalid scene member or settings.")
        _id(member.pair_id)
        pair = pairs.pop(member.pair_id, None)
        if pair is None or type(member.model) is not str or member.model != pair.model:
            raise ValueError("Scene membership or model changed. Capture the target again.")
        ordered.append(pair)
    return tuple(ordered)


def validate(studio, scene):
    """Validate stored settings and identity. A tighter current ceiling blocks recall only."""
    _resolve(studio, scene)


def _plan(studio, scene):
    pairs = _resolve(studio, scene)
    # Reconstructing _Levels checks the undimmed restore point as well as both trims.
    changes = tuple(
        (pair, replace(member.levels, ceiling=pair.ceiling))
        for pair, member in zip(pairs, scene.members)
    )
    current = tuple(Member(p.id, p.model, p.current) for p in pairs)
    return replace(scene, members=current), changes


def preview(studio, scene):
    """Return a read-only baseline in scene order, ready for a guarded apply."""
    return _plan(studio, scene)[0]


def apply(studio, scene, expected):
    """Preflight every member before the first undo checkpoint or setting change."""
    current, plan = _plan(studio, scene)
    if type(expected) is not Scene or current != expected:
        raise ValueError("The scene preview is stale. Review the target again.")
    changed = [(pair, levels) for pair, levels in plan if pair.current != levels]
    # Studio is an in-memory simulation. Keep a complete undo chain, even at
    # the history limit, if the second or a later pair fails verification.
    previous = [(p, p.current, p.checkpoints.copy()) for p, _ in changed]
    try:
        for pair, levels in changed:
            pair._commit("Scene", levels)
        if any(pair.current != levels for pair, levels in plan):
            raise ValueError("The Demo scene did not match after applying. Changes rolled back.")
    except Exception:
        for pair, value, history in previous:
            pair.current = value
            pair.checkpoints[:] = history
        raise
    return tuple(pair for pair, _ in changed)


def compare(studio, a, b):
    """Join by ID, even if two groups list the same pairs in opposite order."""
    validate(studio, a)
    validate(studio, b)
    right = {m.pair_id: m for m in b.members}
    if {m.pair_id for m in a.members} != right.keys():
        raise ValueError("A and B must cover the same pairs.")
    return tuple((m, right[m.pair_id]) for m in a.members)


class Comparison:
    """Reversible Demo A/B session with an independent baseline and a drift guard."""

    def __init__(self, studio, a, b):
        compare(studio, a, b)
        self._studio = studio
        self._a, self._b = a, b
        self.baseline = preview(studio, a)
        preview(studio, b)
        self._expected = self.baseline
        self.active = None

    def switch(self, side):
        if type(side) is not str or side not in ("A", "B"):
            raise ValueError("Choose A or B.")
        return self._select(self._a if side == "A" else self._b, side)

    def restore(self):
        return self._select(self.baseline, None)

    def _select(self, scene, side):
        # Check both targets on every switch, including the one being left.
        compare(self._studio, self._a, self._b)
        expected = {m.pair_id: m for m in self._expected.members}
        before = replace(scene, members=tuple(expected[m.pair_id] for m in scene.members))
        changed = apply(self._studio, scene, before)
        self._expected = preview(self._studio, scene)
        self.active = side
        return changed
