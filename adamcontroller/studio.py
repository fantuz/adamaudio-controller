"""Offline rooms and groups. All levels are integer half-dB steps.

The Studio owns its pairs. A group only references them by ID. No operation
uses a model, display name, address, or position to select a destination.
"""

import json
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from uuid import uuid4

from .models import A_SERIES, PROFILES, SUB_PRO
from .presets import _checksum, _save_json, _unique
from .stereo import MAX_LEVEL, MIN_LEVEL

PAIR_MODELS = tuple(p.model for p in PROFILES if p.family == A_SERIES)
SUB_MODELS = tuple(p.model for p in PROFILES if p.family == SUB_PRO)
MAX_ROOMS = MAX_GROUPS = 16
MAX_NAME = 48
MAX_HISTORY = 24
MAX_BYTES = 512 * 1024
FORMAT = "adamaudio-controller/studio"
_ACTIONS = (
    "Configure",
    "Level −0.5 dB",
    "Level +0.5 dB",
    "Mute",
    "Unmute",
    "Dim",
    "Restore",
    "Scene",
)
_DIM = 24


@dataclass(frozen=True)
class _Levels:
    left: int
    right: int
    ceiling: int
    muted: bool
    restore: int

    def __post_init__(self):
        if (
            any(type(v) is not int for v in (self.left, self.right, self.ceiling, self.restore))
            or type(self.muted) is not bool
            or not 0 <= self.restore <= _DIM
            or min(self.left, self.right) < MIN_LEVEL
            or not max(self.left, self.right) + self.restore <= self.ceiling <= MAX_LEVEL
        ):
            raise ValueError(
                "Keep both channels between −20 dB and the pair ceiling (up to +6 dB)."
            )

    def shift(self, delta, *, dim=False):
        return replace(
            self,
            left=self.left + delta,
            right=self.right + delta,
            restore=-delta if dim else 0,
        )


@dataclass(frozen=True)
class _Checkpoint:
    action: str
    before: _Levels


@dataclass
class Pair:
    id: str
    model: str
    current: _Levels = _Levels(-18, -17, 0, False, 0)
    checkpoints: list[_Checkpoint] = field(default_factory=list)

    @property
    def left(self):
        return self.current.left

    @property
    def right(self):
        return self.current.right

    @property
    def ceiling(self):
        return self.current.ceiling

    @property
    def muted(self):
        return self.current.muted

    @property
    def dimmed(self):
        return bool(self.current.restore)

    @property
    def history(self):
        return [
            f"{c.action} · before {c.before.left / 2:+.1f} / {c.before.right / 2:+.1f} dB"
            for c in self.checkpoints
        ]

    def _commit(self, action, levels):
        if self.current != levels:
            self.checkpoints.append(_Checkpoint(action, self.current))
            del self.checkpoints[:-MAX_HISTORY]
            self.current = levels


@dataclass
class Room:
    id: str
    name: str
    pairs: list[Pair]
    subs: tuple[str, ...]


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    members: tuple[str, ...]


def _models(models, subs):
    if (
        not isinstance(models, (list, tuple))
        or not 1 <= len(models) <= 2
        or any(m not in PAIR_MODELS for m in models)
    ):
        raise ValueError("Choose one or two A Series stereo pairs.")
    if (
        not isinstance(subs, (list, tuple))
        or len(subs) > 2
        or any(m not in SUB_MODELS for m in subs)
    ):
        raise ValueError("Choose up to two read-only Sub PRO models.")


def _fields(record, keys):
    if type(record) is not dict or record.keys() != set(keys.split()):
        raise ValueError("Unexpected Studio fields.")


def _array(items, maximum):
    if type(items) is not list or len(items) > maximum:
        raise ValueError("Invalid Studio list.")
    return items


def _read_pair(record):
    _fields(record, "id model current checkpoints")
    pair = Pair(record["id"], record["model"], _Levels(**record["current"]))
    for item in _array(record["checkpoints"], MAX_HISTORY):
        _fields(item, "action before")
        if item["action"] not in _ACTIONS:
            raise ValueError("Unknown checkpoint.")
        pair.checkpoints.append(_Checkpoint(item["action"], _Levels(**item["before"])))
    return pair


class Studio:
    """One independent Demo workspace, with no link to a connected stereo session."""

    def __init__(self, *, _empty=False):
        self.rooms: list[Room] = []
        self.groups: list[Group] = []
        if _empty:
            return
        main = self.add_room("Main studio", ("A7V",), ("Sub10 PRO",))
        desk = self.add_room("Editing desk", ("A4V",))
        self.add_room("Mastering room", ("A8H",), ("Sub8 PRO", "Sub8 PRO"))
        self.add_room("Secondary studio", ("A7V",))
        self.add_room("Production room", ("A44H", "A77H"))
        self.add_group("Main and desk", (main.pairs[0].id, desk.pairs[0].id))

    def pair(self, pair_id):
        for room in self.rooms:
            for pair in room.pairs:
                if pair.id == pair_id:
                    return pair
        raise ValueError("Choose an existing stereo pair.")

    def room(self, room_id):
        for room in self.rooms:
            if room.id == room_id:
                return room
        raise ValueError("Choose an existing room.")

    def group(self, group_id):
        for group in self.groups:
            if group.id == group_id:
                return group
        raise ValueError("Choose an existing group.")

    def targets(self, target_id):
        for room in self.rooms:
            if room.id == target_id:
                return tuple(room.pairs)
        for group in self.groups:
            if group.id == target_id:
                return tuple(self.pair(member) for member in group.members)
        return (self.pair(target_id),)

    def _name(self, name, exclude=None):
        if (
            not isinstance(name, str)
            or not name.isprintable()
            or not 1 <= len(name.strip()) <= MAX_NAME
        ):
            raise ValueError(f"Use 1 to {MAX_NAME} printable characters for the name.")
        name = name.strip()
        for item in (*self.rooms, *self.groups):
            if item.id != exclude and item.name.casefold() == name.casefold():
                raise ValueError("Choose a different name. This room or group already exists.")
        return name

    def add_room(self, name, models, subs=()):
        if len(self.rooms) >= MAX_ROOMS:
            raise ValueError(f"A Studio supports up to {MAX_ROOMS} rooms.")
        _models(models, subs)
        pairs = [Pair(uuid4().hex, model) for model in models]
        room = Room(uuid4().hex, self._name(name), pairs, tuple(subs))
        self.rooms.append(room)
        return room

    def duplicate(self, room_id, name):
        source = self.room(room_id)
        room = self.add_room(name, [p.model for p in source.pairs], source.subs)
        for pair, original in zip(room.pairs, source.pairs):
            pair.current = original.current  # Immutable settings, independent undo histories.
        return room

    def rename(self, room_id, name):
        room = self.room(room_id)
        room.name = self._name(name, room_id)
        return room

    def remove(self, room_id):
        room = self.room(room_id)
        if len(self.rooms) == 1:
            raise ValueError("Keep at least one room.")
        ids = {p.id for p in room.pairs}
        if any(ids.intersection(g.members) for g in self.groups):
            raise ValueError("Remove groups containing pairs from this room first.")
        self.rooms.remove(room)

    def _members(self, members):
        if (
            not isinstance(members, (tuple, list))
            or not 1 <= len(members) <= 2 * MAX_ROOMS
            or any(type(m) is not str for m in members)
            or len(set(members)) != len(members)
        ):
            raise ValueError("Choose at least one pair and include each pair only once.")
        for member in members:
            self.pair(member)
        return tuple(members)

    def add_group(self, name, members):
        if len(self.groups) >= MAX_GROUPS:
            raise ValueError(f"A Studio supports up to {MAX_GROUPS} groups.")
        group = Group(uuid4().hex, self._name(name), self._members(members))
        self.groups.append(group)
        return group

    def remove_group(self, group_id):
        self.groups.remove(self.group(group_id))

    def configure(self, pair_id, left, right, ceiling):
        pair = self.pair(pair_id)
        pair._commit("Configure", _Levels(left, right, ceiling, pair.muted, 0))
        return pair

    def undo(self, pair_id):
        pair = self.pair(pair_id)
        if not pair.checkpoints:
            raise ValueError("No changes to undo for this pair.")
        pair.current = pair.checkpoints.pop().before
        return pair

    def apply(self, target_id, action, value):
        """Preflight every pair before committing. Subs can never be targets."""
        pairs = self.targets(target_id)
        if action == "step" and type(value) is int and value in (-1, 1):
            label = "Level +0.5 dB" if value > 0 else "Level −0.5 dB"
            changes = [(p, p.current.shift(value)) for p in pairs]
        elif action == "mute" and type(value) is bool:
            label = "Mute" if value else "Unmute"
            changes = [(p, replace(p.current, muted=value)) for p in pairs]
        elif action == "dim" and type(value) is bool:
            label = "Dim" if value else "Restore"
            changed = [p for p in pairs if p.dimmed != value]
            if value and changed:
                # One common reduction keeps both stereo balance and pair offsets.
                amount = min(_DIM, min(min(p.left, p.right) for p in changed) - MIN_LEVEL)
                if not amount:
                    raise ValueError("A selected channel is already at −20 dB. Dim cancelled.")
                changes = [(p, p.current.shift(-amount, dim=True)) for p in changed]
            else:
                changes = [(p, p.current.shift(p.current.restore)) for p in changed]
        else:
            raise ValueError("Choose one half-dB step, Mute or Dim.")
        for pair, levels in changes:
            pair._commit(label, levels)
        return pairs

    def document(self):
        doc = {
            "format": FORMAT,
            "schema": 1,
            "rooms": [dict(asdict(room), subs=list(room.subs)) for room in self.rooms],
            "groups": [dict(asdict(group), members=list(group.members)) for group in self.groups],
        }
        self._decode(doc)  # Never overwrite a previous save with inconsistent references.
        return doc

    def save(self, path):
        doc = self.document()
        try:
            _save_json(path, doc)
        except OSError as exc:
            raise ValueError(
                "Could not save the Studio file. Check the folder and permissions."
            ) from exc

    @classmethod
    def _decode(cls, doc):
        _fields(doc, "format schema rooms groups")
        if doc["format"] != FORMAT or type(doc["schema"]) is not int or doc["schema"] != 1:
            raise ValueError("Expected a Studio file, schema 1.")
        studio = cls(_empty=True)
        ids = set()

        def claim(key):
            if type(key) is not str or not re.fullmatch("[a-f0-9]{32}", key) or key in ids:
                raise ValueError("Invalid or duplicate Studio ID.")
            ids.add(key)
            return key

        for data in _array(doc["rooms"], MAX_ROOMS):
            _fields(data, "id name pairs subs")
            pairs = [_read_pair(r) for r in _array(data["pairs"], 2)]
            for pair in pairs:
                claim(pair.id)
            subs = tuple(_array(data["subs"], 2))
            _models([p.model for p in pairs], subs)
            studio.rooms.append(Room(claim(data["id"]), studio._name(data["name"]), pairs, subs))
        if not studio.rooms:
            raise ValueError("Keep at least one room.")
        for data in _array(doc["groups"], MAX_GROUPS):
            _fields(data, "id name members")
            members = studio._members(data["members"])
            studio.groups.append(Group(claim(data["id"]), studio._name(data["name"]), members))
        return studio

    @classmethod
    def load(cls, path):
        try:
            with Path(path).open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        except OSError as exc:
            raise ValueError("Could not read the Studio file.") from exc
        if len(raw) > MAX_BYTES:
            raise ValueError("Studio files must be at most 512 KiB.")
        try:
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if type(doc) is not dict or doc.pop("sha256", None) != _checksum(doc):
                raise ValueError("Checksum mismatch.")
            return cls._decode(doc)
        except (ValueError, TypeError, RecursionError, OverflowError) as exc:
            raise ValueError(
                "Invalid or damaged Studio file. Open an intact schema 1 copy."
            ) from exc
