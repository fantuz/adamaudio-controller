"""Deterministic input arbitration on a private Studio pair. No endpoints or timers."""

from dataclasses import dataclass
from itertools import groupby
from struct import pack

from . import homeassistant, osc
from .automation import COMMAND_TTL, valid_command
from .autorules import ACTIONS, Reading, Rule, Rules
from .midiprofiles import example
from .stereo import MIN_LEVEL, Channel
from .studio import Studio

MAX_EVENTS = 256
MAX_MS = 3_600_000
MIDI = "MIDI"
OSC = "OSC"
HA = "Home Assistant"
LOCAL = "Session"
ACTIONS_BY_SOURCE = {
    MIDI: ("down", "up", "mute", "dim", "dial", "fader"),
    OSC: ("step_down", "step_up", "mute", "unmute", "dim", "undim"),
    HA: tuple(key for key, _, _ in homeassistant._COMMANDS),
    LOCAL: ("quiet", "reference", "disconnect", "disarm"),
}
# Arbitration is a rehearsal policy. It does not change a live Gateway.
_PRIORITY = (
    "disarm",
    "disconnect",
    "mute",
    "dim",
    "step_down",
    "quiet",
    "reference",
    "step_up",
    "undim",
    "unmute",
)
_LABELS = {
    "down": "Note 36 · −0.5 dB",
    "up": "Note 37 · +0.5 dB",
    "dial": "CC 16 · Relative dial",
    "fader": "CC 7 · Virtual fader",
    "step_up": "+0.5 dB",
    "step_down": "−0.5 dB",
    "undim": "Restore Dim",
    "quiet": "Quiet preset",
    "reference": "Reference preset",
    "disconnect": "Disconnect",
    "disarm": "Disarm",
}
DEFAULT_RULES = (
    Rule("Left", -17, "Cut 0.5 dB"),
    Rule("Right", -16, "Dim"),
    Rule("Either", -16, "Mute"),
)


def title(source, key):
    if source == MIDI and key in ("mute", "dim"):
        return "Note 38 · Mute toggle" if key == "mute" else "Note 39 · Dim toggle"
    return _LABELS.get(key, key.capitalize())


@dataclass(frozen=True)
class Event:
    ms: int
    source: str
    key: str
    value: int = 0
    age: int = 0

    def __post_init__(self):
        if (
            type(self.ms) is not int
            or not 0 <= self.ms <= MAX_MS
            or type(self.age) is not int
            or not 0 <= self.age <= 60_000
            or type(self.value) is not int
            or not 0 <= self.value <= 127
            or type(self.source) is not str
            or self.source not in ACTIONS_BY_SOURCE
            or type(self.key) is not str
            or self.key not in ACTIONS_BY_SOURCE[self.source]
            or (self.source != MIDI and self.value)
            or (self.source not in (OSC, HA) and self.age)
        ):
            raise ValueError("Invalid rehearsal event, delay or timestamp.")

    def inspect(self):
        if self.source == MIDI:
            return f"{title(MIDI, self.key)} · value {self.value}"
        if self.source == LOCAL:
            return title(LOCAL, self.key)
        action, value = _command(self.key)
        if self.source == OSC:
            return f"/adam/{action} ,si · virtual token · {int(value)}"
        return f"rest_command.adam_demo_{self.key} · {action} {str(value).lower()}"


@dataclass(frozen=True)
class Result:
    event: Event
    outcome: str
    left: int
    right: int
    muted: bool
    dimmed: bool
    conflict: bool = False


def _command(key):
    return next((action, v) for name, action, v in homeassistant._COMMANDS if name == key)


def _resolve(event, pair, bindings):
    """Decode the actual example assignments and OSC vocabulary in memory."""
    if event.source == MIDI:
        if event.key == "fader":
            # This virtual absolute control can approach its target by one step only.
            goal = MIN_LEVEL + round((pair.ceiling - MIN_LEVEL) * event.value / 127)
            current = max(pair.left, pair.right)
            if goal == current:
                return None, "Fader at target"
            return ("step_up" if goal > current else "step_down"), ""
        action = bindings.receive((*bindings.commands[event.key], event.value))
        if not action:
            return None, "Ignored dial value" if event.key == "dial" else (
                "Held button" if event.value else "Button released"
            )
        if action in ("up", "down"):
            return "step_" + action, ""
        active = pair.muted if action == "mute" else pair.dimmed
        return ("un" + action if active else action), ""
    if event.source == LOCAL:
        return event.key, ""
    if event.age >= COMMAND_TTL * 1000:
        return None, "Expired · no retry"
    action, value = _command(event.key)
    if event.source == OSC:
        packet = osc._PREFIXES[action] + osc._string("0" * 48) + pack("!i", int(value))
        decoded = osc._decode(packet)
        if not decoded or decoded[1:] != (action, value):
            return None, "OSC rejected"
    if not valid_command(action, value):
        return None, "Command rejected"
    return event.key, ""


def _reading(pair, now):
    channels = tuple(
        Channel("A7V", side, level, pair.muted, False, "XLR", "Ext")
        for side, level in zip(("Left", "Right"), (pair.left, pair.right), strict=True)
    )
    return Reading(channels, pair.ceiling, pair.dimmed, True, now)


def rehearse(events, *, rules=()):
    """Process ordered timestamps once. All virtual sources compete for one slot per tick."""
    if not isinstance(events, (list, tuple)) or len(events) > MAX_EVENTS:
        raise ValueError(f"Use up to {MAX_EVENTS} rehearsal events.")
    if any(type(e) is not Event for e in events) or any(
        a.ms > b.ms for a, b in zip(events, events[1:])
    ):
        raise ValueError("Append events in time order.")
    studio = Studio()
    pair = studio.rooms[0].pairs[0]
    bindings = example()
    engine = Rules()
    if rules:
        engine.arm(rules, 3, _reading(pair, 0), 0)
    stopped = False
    timeline = []
    for ms, batch in groupby(events, key=lambda e: e.ms):
        batch = list(batch)
        pending = {}
        notes = []
        for i, event in enumerate(batch):
            if stopped:
                notes.append("Stopped · ignored")
                continue
            request, note = _resolve(event, pair, bindings)
            if request:
                pending[i] = request
            notes.append(note)
        clash = len(pending) > 1
        if pending:
            winner = min(pending, key=lambda i: _PRIORITY.index(pending[i]))
            key = pending[winner]
            for i in pending:
                notes[i] = f"Conflict · {title(LOCAL, key)} takes priority"
            if key in ("disarm", "disconnect"):
                stopped = True
                engine.disarm()
                notes[winner] = "Stopped · no pending events"
            else:
                try:
                    now = ms / 1000
                    before = _reading(pair, now) if engine.armed else None
                    if key in ("quiet", "reference"):
                        left = -30 if key == "quiet" else -18
                        studio.configure(pair.id, left, left + 1, 0)
                    else:
                        studio.apply(pair.id, *_command(key))
                    notes[winner] = f"Applied · {title(LOCAL, key)}"
                    if engine.armed:
                        after = _reading(pair, now)
                        trigger = engine.observe(after, now)
                        if trigger:
                            control = ("step_down", "dim", "mute")[ACTIONS.index(trigger)]
                            studio.apply(pair.id, *_command(control))
                            notes[winner] += " · Rule " + trigger
                            engine.observe(_reading(pair, now), now)
                        elif any(r.met(after) and not r.met(before) for r in rules):
                            notes[winner] += " · " + engine.status
                except ValueError:
                    notes[winner] = "Blocked · pair limit"
        for i, event in enumerate(batch):
            timeline.append(
                Result(
                    event,
                    notes[i],
                    pair.left,
                    pair.right,
                    pair.muted,
                    pair.dimmed,
                    clash and i in pending,
                )
            )
    engine.disarm()
    return tuple(timeline)


EXAMPLES = {
    "Conflicting commands": (
        Event(0, OSC, "step_up"),
        Event(0, HA, "mute"),
        Event(0, MIDI, "dim", 127),
        Event(250, MIDI, "dim", 0),
        Event(500, HA, "unmute"),
        Event(750, LOCAL, "quiet"),
        Event(750, OSC, "dim"),
        Event(1000, OSC, "undim"),
    ),
    "Held button and dial": (
        Event(0, MIDI, "mute", 127),
        Event(100, MIDI, "mute", 127),
        Event(200, MIDI, "mute", 0),
        Event(300, MIDI, "mute", 127),
        Event(400, MIDI, "dial", 127),
        Event(500, MIDI, "dial", 1),
        Event(600, MIDI, "fader", 0),
        Event(700, MIDI, "fader", 127),
    ),
    "Late request and stop": (
        Event(0, HA, "step_down", age=499),
        Event(200, OSC, "step_up", age=500),
        Event(400, LOCAL, "disconnect"),
        Event(400, MIDI, "up", 127),
        Event(800, HA, "unmute"),
    ),
    "Rule priority": (
        Event(0, MIDI, "dial", 1),
        Event(250, HA, "unmute"),
        Event(500, OSC, "step_down"),
        Event(750, OSC, "step_up"),
        Event(1000, LOCAL, "disarm"),
    ),
}
