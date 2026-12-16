"""Paired A7V controls. All levels are signed half-dB units.

Use one worker thread per pair. Creating a pair and reading it never change
the speakers. The UI should only invoke a setter after the user opts in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .protocol import ProtocolError, Speaker

MIN_LEVEL, MAX_LEVEL = -40, 12
_SIDES = ("Left", "Right")
_INPUTS = ("RCA", "XLR")
_VOICINGS = ("Pure", "UNR", "Ext")


class StereoError(RuntimeError):
    """A speaker could not be verified or a paired operation failed."""


@dataclass(frozen=True, slots=True)
class Channel:
    model: str
    serial: str
    level: int | None
    mute: bool
    sleep: bool
    input: str
    voicing: str


class Stereo:
    def __init__(self, left: Speaker, right: Speaker, ceiling: int = 0):
        self._speakers = (left, right)
        self._serials: tuple[str, str] | None = None
        self._dim: tuple[tuple[Channel, Channel], tuple[int, int]] | None = None
        self.ceiling = ceiling
        # Only retain the latest actual trim command for each serial-bound channel.
        self.last_trim = [None, None]

    @property
    def ceiling(self) -> int:
        return self._ceiling

    @ceiling.setter
    def ceiling(self, value: int) -> None:
        if type(value) is not int or not MIN_LEVEL <= value <= MAX_LEVEL:
            raise StereoError("Set the ceiling between −20 and +6 dB in half-dB units.")
        self._ceiling = value

    @property
    def dimmed(self) -> bool:
        return self._dim is not None

    def _identity(self, i: int) -> tuple[str, str]:
        try:
            model, serial = self._speakers[i].identity()
            model, serial = model.strip(), serial.strip()
        except Exception as exc:
            raise StereoError(f"{_SIDES[i]} speaker identification failed: {exc}") from exc
        if not re.search(r"(?<![A-Z0-9])A7V(?![A-Z0-9])", model, re.I) or not serial:
            raise StereoError(f"{_SIDES[i]} speaker must be an A7V with a serial number.")
        return model, serial

    def _verify_pair(self) -> tuple[tuple[str, str], tuple[str, str]]:
        # Check on each operation. DHCP can reassign an address between polls.
        left, right = self._identity(0), self._identity(1)
        serials = (left[1].casefold(), right[1].casefold())
        if serials[0] == serials[1]:
            raise StereoError("Select two different speakers. The serial numbers match.")
        if self._serials is not None and self._serials != serials:
            raise StereoError("Speaker identity changed. Reconnect and check left and right.")
        self._serials = serials
        return left, right

    def identities(self) -> tuple[tuple[str, str], tuple[str, str]]:
        """Validate the connected pair without querying levels or other settings."""
        return self._verify_pair()

    @staticmethod
    def _level(speaker: Speaker) -> int | None:
        # Some firmware may not expose a usable half-dB Ext control. Keep
        # other controls available but never interpret another scale as gain.
        try:
            level = speaker.level()
        except ProtocolError:
            return None
        if type(level) is not int or not -128 <= level <= 127:
            raise StereoError("Invalid signed 8-bit level")
        return level if MIN_LEVEL <= level <= MAX_LEVEL else None

    def _channel(self, i: int, identity: tuple[str, str]) -> Channel:
        s = self._speakers[i]
        try:
            state = Channel(*identity, self._level(s), s.mute(), s.sleep(), s.input(), s.voicing())
        except Exception as exc:
            raise StereoError(f"{_SIDES[i]} speaker status unavailable: {exc}") from exc
        if (
            type(state.mute) is not bool
            or type(state.sleep) is not bool
            or state.input not in _INPUTS
            or state.voicing not in _VOICINGS
        ):
            raise StereoError(f"{_SIDES[i]} speaker reported an unexpected setting.")
        return state

    def read(self) -> tuple[Channel, Channel]:
        try:
            left, right = self._verify_pair()
            pair = self._channel(0, left), self._channel(1, right)
        except StereoError:
            self._dim = None
            raise
        if self._dim is not None:
            original, expected = self._dim
            for channel, before, level in zip(pair, original, expected):
                if (
                    channel.level != level
                    or channel.input != before.input
                    or channel.voicing != "Ext"
                    or channel.sleep
                ):
                    self._dim = None
                    break
        return pair

    def _write(self, i: int, control: str, value: int | str | bool) -> None:
        speaker = self._speakers[i]
        if control == "level":
            self.last_trim[i] = {
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "requested_db": value / 2,
                "readback_db": None,
                "status": "Unconfirmed",
            }
        getattr(speaker, "set_" + control)(value)
        actual = getattr(speaker, control)()
        if control == "level" and type(actual) is int:
            self.last_trim[i].update(
                readback_db=actual / 2, status="Matched" if actual == value else "Mismatch"
            )
        if type(actual) is not type(value) or actual != value:
            raise StereoError(f"expected {value}, read back {actual}")

    def _apply(self, control: str, values: tuple, rollback: tuple | None = None) -> None:
        """UDP writes are not atomic. Never roll back attenuation by raising gain."""
        failures = []
        for i, value in enumerate(values):
            try:
                self._write(i, control, value)
            except Exception as exc:
                failures.append(f"{_SIDES[i]} {control}: {exc}")
                if rollback is None:
                    # Even if one monitor is offline, try to mute/lower the other.
                    continue
                # An ACK can be lost after the setting changed. Recheck both
                # attempted writes and only undo values we can still confirm.
                for j in range(i + 1):
                    try:
                        if getattr(self._speakers[j], control)() == values[j]:
                            self._write(j, control, rollback[j])
                    except Exception as undo_error:
                        failures.append(f"{_SIDES[j]} recovery: {undo_error}")
                break
        if failures:
            self._dim = None
            raise StereoError(". ".join(failures) + ". Check both speakers.")

    @staticmethod
    def _levels(pair: tuple[Channel, Channel]) -> tuple[int, int]:
        if any(s.voicing != "Ext" or s.sleep for s in pair):
            raise StereoError("Both speakers must be awake in Ext mode to change level.")
        left, right = pair[0].level, pair[1].level
        if left is None or right is None:
            raise StereoError("Both speakers must report a supported level to use volume or DIM.")
        return left, right

    def _move(self, levels: tuple[int, int], value: int) -> tuple[int, int]:
        if type(value) is not int:
            raise StereoError("Use integer half-dB steps.")
        master = max(levels)
        # Shift by a common delta, including at either limit. Never clip a
        # single speaker independently or the acoustic balance would drift.
        floor = MIN_LEVEL + abs(levels[0] - levels[1])
        if floor > self.ceiling:
            raise StereoError("The ceiling is too low to preserve the left/right offset.")
        delta = max(floor, min(value, self.ceiling)) - master
        if not delta:
            return levels
        targets = levels[0] + delta, levels[1] + delta
        self._apply("level", targets, rollback=levels if delta > 0 else None)
        return targets

    def set_level(self, value: int) -> None:
        levels = self._levels(self.read())
        self._dim = None
        self._move(levels, value)

    def step(self, delta: int) -> None:
        if type(delta) is not int:
            raise StereoError("Use integer half-dB steps.")
        levels = self._levels(self.read())
        self._dim = None
        self._move(levels, max(levels) + delta)

    def set_dim(self, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise StereoError("DIM requires a boolean.")
        pair = self.read()  # Discard a stale restore point before any increase.
        levels = self._levels(pair)
        if enabled and self._dim is None:
            targets = self._move(levels, max(levels) - 24)
            if targets == levels:
                raise StereoError("No further attenuation available at this balance.")
            self._dim = pair, targets
        elif not enabled and self._dim is not None:
            original, _ = self._dim
            self._dim = None
            self._move(levels, max(self._levels(original)))

    def _switch(self, control: str, value: bool) -> None:
        if type(value) is not bool:
            raise StereoError(f"{control} requires a boolean.")
        # Wake and mute should not depend on level or EQ queries when asleep.
        self._verify_pair()
        self._apply(control, (value, value), rollback=None if value else (True, True))

    def set_mute(self, enabled: bool) -> None:
        self._switch("mute", enabled)

    def set_sleep(self, enabled: bool) -> None:
        self._dim = None
        self._switch("sleep", enabled)

    def set_input(self, value: str) -> None:
        if value not in _INPUTS:
            raise StereoError("Choose XLR or RCA.")
        self._verify_pair()
        self._dim = None
        self._apply("input", (value, value))

    def set_voicing(self, value: str) -> None:
        if value not in _VOICINGS:
            raise StereoError("Choose Pure, UNR or Ext.")
        self._verify_pair()
        self._dim = None
        self._apply("voicing", (value, value))

    def identify(self, index: int) -> None:
        if type(index) is not int or index not in (0, 1):
            raise StereoError("Choose speaker 0 (left) or 1 (right).")
        self._verify_pair()
        try:
            self._speakers[index].identify()
        except Exception as exc:
            raise StereoError(f"{_SIDES[index]} identification light failed: {exc}") from exc
