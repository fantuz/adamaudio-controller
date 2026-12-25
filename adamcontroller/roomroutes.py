"""Rehearse simultaneous integration events on a detached copy of a Studio workspace."""

import csv
from dataclasses import dataclass
from io import StringIO
from itertools import groupby
from types import SimpleNamespace

from .autorehearsal import _PRIORITY, HA, MIDI, OSC, Event, _command, _resolve, title
from .midiprofiles import example
from .studio import Studio

MAX_ROUTES = 64
COMMANDS = {
    MIDI: ("down", "up", "mute", "dim"),
    OSC: ("step_down", "step_up", "mute", "unmute", "dim", "undim"),
    HA: ("step_down", "step_up", "mute", "unmute", "dim", "undim"),
}
HEADERS = ("ms", "Input", "Action", "Age ms", "Pairs", "Result")
STATE_HEADERS = ("Pair", "Model", "Before L / R", "After L / R", "Mute", "Dim", "Changes")


@dataclass(frozen=True)
class Route:
    target: str
    event: Event


@dataclass(frozen=True)
class Report:
    events: tuple
    pairs: tuple

    def csv(self):
        stream = StringIO()
        writer = csv.writer(stream)
        writer.writerow(["Simulated routes · levels in dB · workspace unchanged"])
        for headers, rows in ((HEADERS, self.events), (STATE_HEADERS, self.pairs)):
            writer.writerow(headers)
            writer.writerows(rows)
        return stream.getvalue()


def destinations(studio):
    """Use names locally, but give exported pairs only ordinal labels."""
    for index, room in enumerate(studio.rooms, 1):
        yield room.id, f"Room {index} · {room.name}"
        for n, pair in enumerate(room.pairs, 1):
            yield pair.id, f"{index}.{n} · {pair.model} · {room.name}"
    for group in studio.groups:
        yield group.id, f"Group · {group.name}"


def _members(studio):
    return {
        p.id: f"{i}.{j}"
        for i, room in enumerate(studio.rooms, 1)
        for j, p in enumerate(room.pairs, 1)
    }


def _levels(pair):
    return f"{pair.left / 2:.1f} / {pair.right / 2:.1f}"


def _toggle(previous, current):
    return ("On" if previous else "Off") + " → " + ("On" if current else "Off")


def preview(baseline, studio, routes):
    """Recompute every event from the same checked baseline without a live command path."""
    if not isinstance(routes, (tuple, list)) or len(routes) > MAX_ROUTES:
        raise ValueError("Use at most 64 routed events.")
    if studio.document() != baseline:
        raise ValueError("Studio changed. Reopen Routes to load a fresh snapshot.")
    work = Studio._decode(baseline)
    labels = _members(work)
    counts = dict.fromkeys(labels, 0)
    previous = 0
    for route in routes:
        if type(route) is not Route or type(route.event) is not Event:
            raise ValueError("Expected a routed event.")
        event = route.event
        if (
            event.ms < previous
            or event.key not in COMMANDS.get(event.source, ())
            or (event.source == MIDI and event.value != 127)
        ):
            raise ValueError("Use time-ordered integration commands or single MIDI taps.")
        previous = event.ms
        work.targets(route.target)

    rows = []
    for ms, batch in groupby(routes, key=lambda r: r.event.ms):
        requests, outcomes, claimed = [], [], set()
        for i, route in enumerate(batch):
            event = route.event
            members = work.targets(route.target)
            current = SimpleNamespace(
                muted=all(p.muted for p in members), dimmed=all(p.dimmed for p in members)
            )
            action, note = _resolve(event, current, example())
            ids = tuple(p.id for p in members)
            outcomes.append(
                [
                    ms,
                    event.source,
                    title(event.source, event.key),
                    event.age,
                    " + ".join(labels[p] for p in ids),
                    note,
                ]
            )
            if action:
                requests.append((_PRIORITY.index(action), i, route.target, action, ids))
        for _, i, target, key, ids in sorted(requests):
            if claimed.intersection(ids):
                outcomes[i][-1] = "Conflict · entire route skipped"
                continue
            # Reserve a rejected request too. A lower-priority action must not replace it.
            claimed.update(ids)
            before = {p: work.pair(p).current for p in ids}
            try:
                work.apply(target, *_command(key))
            except ValueError:
                outcomes[i][-1] = "Blocked · level limit"
            else:
                for p in ids:
                    counts[p] += int(before[p] != work.pair(p).current)
                outcomes[i][-1] = "Simulated · " + title(HA, key)
        rows.extend(map(tuple, outcomes))
    states = []
    for pair_id, reference in labels.items():
        old, new = studio.pair(pair_id), work.pair(pair_id)
        states.append(
            (
                reference,
                old.model,
                _levels(old),
                _levels(new),
                _toggle(old.muted, new.muted),
                _toggle(old.dimmed, new.dimmed),
                counts[pair_id],
            )
        )
    return Report(tuple(rows), tuple(states))
