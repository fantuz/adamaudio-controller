"""Edge-triggered rules for one in-memory Demo pair. No queue, I/O or timers."""

from dataclasses import dataclass

from .stereo import MAX_LEVEL, MIN_LEVEL, Channel

SOURCES = ("Either", "Left", "Right")
ACTIONS = ("Cut 0.5 dB", "Dim", "Mute")  # Ascending priority
MAX_RULES = 4


@dataclass(frozen=True)
class Reading:
    pair: tuple[Channel, ...]
    ceiling: int
    dimmed: bool
    demo: bool
    at: float

    def target(self, now):
        if not self.demo or len(self.pair) != 2:
            raise ValueError("Choose a simulated stereo pair in Demo.")
        if not 0 <= now - self.at < 0.5:
            raise ValueError("Waiting for a fresh Demo reading.")
        if not MIN_LEVEL <= self.ceiling <= MAX_LEVEL:
            raise ValueError("Check the controller level limit.")
        for ch in self.pair:
            if ch.sleep or ch.voicing != "Ext" or type(ch.level) is not int:
                raise ValueError("Both simulated monitors must be awake with known Ext levels.")
            if not MIN_LEVEL <= ch.level <= self.ceiling:
                raise ValueError("Bring both levels within the controller limits.")
        return tuple((c.model, c.serial) for c in self.pair), self.ceiling


@dataclass(frozen=True)
class Rule:
    source: str
    threshold: int  # signed half-dB units
    action: str

    def met(self, reading):
        left, right = reading.pair
        value = {"Left": left.level, "Right": right.level, "Either": max(left.level, right.level)}
        return value[self.source] >= self.threshold


def preview(rules, cooldown, reading, now):
    reading.target(now)
    if not 1 <= len(rules) <= MAX_RULES:
        raise ValueError(f"Select one to {MAX_RULES} rules.")
    if type(cooldown) is not int or not 1 <= cooldown <= 60:
        raise ValueError("Choose a cooldown of 1 to 60 seconds.")
    seen = set()
    for r in rules:
        if r.source not in SOURCES or r.action not in ACTIONS:
            raise ValueError("Choose a listed channel and action.")
        if type(r.threshold) is not int or not MIN_LEVEL < r.threshold <= reading.ceiling:
            raise ValueError(f"Choose thresholds from −19.5 to {reading.ceiling / 2:.1f} dB.")
        if (r.source, r.threshold) in seen:
            raise ValueError("Choose different channels or thresholds for each rule.")
        seen.add((r.source, r.threshold))
    return tuple(r.met(reading) for r in rules)


class Rules:
    def __init__(self):
        self.disarm()

    def disarm(self, reason=""):
        self.armed = False
        self.status = reason or "Disarmed"
        self._target = None
        self._rules = ()

    def arm(self, rules, cooldown, reading, now):
        self.disarm()
        rules = tuple(rules)
        self._above = preview(rules, cooldown, reading, now)
        self._target = reading.target(now)
        self._rules = rules
        self._cooldown = cooldown
        self._previous = reading.at
        self._next = now
        self.status = "Armed · Waiting for a rising crossing"
        self.armed = True

    def observe(self, reading, now, ready=True):
        """Return at most one permitted request, for immediate delivery by the caller."""
        if not self.armed:
            return None
        try:
            if reading.target(now) != self._target or reading.at < self._previous:
                raise ValueError("Pair, level limit or clock changed.")
        except ValueError as exc:
            self.disarm(f"Disarmed · {exc}")
            return None
        self._previous = reading.at
        above = tuple(r.met(reading) for r in self._rules)
        crossings = [r for r, old, new in zip(self._rules, self._above, above) if new and not old]
        # Consume edges even while busy or cooling down. Never replay a blocked request.
        self._above = above
        if not crossings:
            return None
        action = max((r.action for r in crossings), key=ACTIONS.index)
        if not ready:
            self.status = "Skipped · Controls unavailable"
        elif now < self._next:
            self.status = "Skipped · Cooldown active"
        elif action == "Mute" and all(c.mute for c in reading.pair):
            self.status = "Skipped · Already muted"
        elif action != "Mute" and (
            reading.dimmed or min(c.level for c in reading.pair) == MIN_LEVEL
        ):
            self.status = "Skipped · Already dimmed or at the level floor"
        else:
            self.status = f"Requested · {action}"
            self._next = now + self._cooldown
            return action
        return None
