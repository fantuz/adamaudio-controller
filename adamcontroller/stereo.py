"""Controls for one A Series monitor or a stereo pair. Levels are signed half-dB units.

Use one worker thread per pair. Creating a pair and reading it never change
the speakers. The UI should only invoke a setter after the user opts in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .models import active_model
from .protocol import ProtocolError, Speaker

MIN_LEVEL, MAX_LEVEL = -40, 12
_SIDES = ("Left", "Right")
_INPUTS = ("RCA", "XLR")
_VOICINGS = ("Pure", "UNR", "Ext")


class StereoError(RuntimeError):
    """A speaker could not be verified or a paired operation failed."""


class _ChangedLevel(StereoError):
    """The approved level is stale, so do not continue a linked attenuation."""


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
    def __init__(self, left: Speaker, right: Speaker | None = None, ceiling: int = 0):
        self._speakers = (left,) if right is None else (left, right)
        self.sides = ("Monitor",) if right is None else _SIDES
        self._serials: tuple[str, ...] | None = None
        self._models: tuple[str, ...] = ()
        self._dim: tuple[tuple[Channel, ...], tuple[int, ...]] | None = None
        self.ceiling = ceiling
        # Only retain the latest actual trim command for each serial-bound channel.
        self.last_trim = [None] * len(self._speakers)
        self.journal = None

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

    def restore_levels(self) -> tuple[int, ...]:
        """Original linked trims, only while the saved Dim point is valid."""
        return self.levels(self._dim[0]) if self._dim else ()

    def owns_pair(self, speakers) -> bool:
        return len(self._speakers) == len(speakers) == 2 and all(
            a is b for a, b in zip(self._speakers, speakers)
        )

    def _identity(self, i: int) -> tuple[str, str]:
        try:
            model, serial = self._speakers[i].identity()
            model, serial = model.strip(), serial.strip()
        except Exception as exc:
            raise StereoError(f"{self.sides[i]} identification failed: {exc}") from exc
        if not active_model(model) or not serial:
            raise StereoError(
                f"{self.sides[i]} must be an A Series monitor with a serial number. "
                "Use Explorer for Sub PRO and unrecognized devices."
            )
        return model, serial

    def _verify_pair(self, probe=None) -> tuple[tuple[str, str], ...]:
        # Check on each operation. DHCP can reassign an address between polls.
        identities = tuple(
            probe.measure(i, "Identity", self._identity, i) if probe else self._identity(i)
            for i in range(len(self._speakers))
        )
        serials = tuple(serial.casefold() for _, serial in identities)
        if len(set(serials)) != len(serials):
            raise StereoError("Select two different speakers. The serial numbers match.")
        models = tuple(model for model, _ in identities)
        if self._serials is not None and (self._serials != serials or self._models != models):
            raise StereoError("Speaker identity changed. Reconnect and check left and right.")
        self._serials = serials
        self._models = models
        return identities

    def identities(self) -> tuple[tuple[str, str], ...]:
        """Validate the connected pair without querying levels or other settings."""
        return self._verify_pair()

    def matches(self, i, model, serial):
        """Compare a single snapshot to the pinned target without contacting its partner."""
        return (
            self._serials is not None
            and self._models[i] == model
            and isinstance(serial, str)
            and serial.casefold() == self._serials[i]
        )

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
            raise StereoError(f"{self.sides[i]} status unavailable: {exc}") from exc
        if (
            type(state.mute) is not bool
            or type(state.sleep) is not bool
            or state.input not in _INPUTS
            or state.voicing not in _VOICINGS
        ):
            raise StereoError(f"{self.sides[i]} reported an unexpected setting.")
        return state

    def read(self, *, probe=None) -> tuple[Channel, ...]:
        try:
            pair = tuple(
                probe.measure(i, "Status", self._channel, i, item)
                if probe
                else self._channel(i, item)
                for i, item in enumerate(self._verify_pair(probe))
            )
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

    def _target(self, i: int) -> Speaker:
        # A peer may have changed while reading status or waiting for its
        # partner's acknowledgement. Recheck the actual destination, including
        # during recovery when the other member of the pair may be offline.
        model, serial = self._identity(i)
        if not self.matches(i, model, serial):
            raise StereoError("Speaker identity changed. Reconnect and check left and right.")
        return self._speakers[i]

    def read_one(self, i: int) -> Channel:
        """Verify a pinned target independently, even if its peer is unavailable."""
        model, serial = self._identity(i)
        if not self.matches(i, model, serial):
            raise StereoError("Speaker identity changed. Reconnect to check the assignment.")
        return self._channel(i, (model, serial))

    def _check_control(self, i, control):
        if active_model(self._models[i]) != "A7V":
            self._speakers[i].check_control(control)

    def _write(
        self,
        i: int,
        control: str,
        value: int | str | bool,
        *,
        attempted: list[int] | None = None,
        expected_level: int | None = None,
    ) -> None:
        self._check_control(i, control)
        if self.journal:
            self.journal.mark(i, control, value, "Requested")
        # Keep target verification next to the write, after any journal I/O.
        speaker = self._target(i)
        if control == "level":
            # A quieter intervening adjustment can turn a cut (even a rollback)
            # into a boost. Verify the exact starting point after journaling.
            # Demo preset rehearsal calls this helper without a live journal.
            if (self.journal or expected_level is not None) and (
                type(expected_level) is not int
                or speaker.sleep() is not False
                or speaker.voicing() != "Ext"
                or self._level(speaker) != expected_level
            ):
                raise _ChangedLevel("Trim, power or voicing changed. Refresh before adjusting.")
            speaker = self._target(i)
            self.last_trim[i] = {
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "requested_db": value / 2,
                "readback_db": None,
                "status": "Unconfirmed",
            }
        if attempted is not None:
            attempted.append(i)
        getattr(speaker, "set_" + control)(value)
        if self.journal:
            self.journal.mark(i, control, value, "Acknowledged")
        actual = getattr(speaker, control)()
        if control == "level" and type(actual) is int:
            self.last_trim[i].update(
                readback_db=actual / 2, status="Matched" if actual == value else "Mismatch"
            )
        if type(actual) is not type(value) or actual != value:
            raise StereoError(f"expected {value}, read back {actual}")
        if self.journal:
            self.journal.mark(i, control, value, "Verified")

    def _apply(
        self, control: str, values: tuple, rollback: tuple | None = None, *, levels=None
    ) -> None:
        """UDP writes are not atomic. Never roll back attenuation by raising gain."""
        failures = []
        attempted = []
        # A linked operation must not change the first channel if the other
        # channel already reports an incompatible control.
        if len(values) > 1:
            for i in range(len(values)):
                try:
                    self._check_control(i, control)
                except (OSError, ValueError) as exc:
                    raise StereoError(f"{self.sides[i]} {control}: {exc}") from exc
        for i, value in enumerate(values):
            try:
                self._write(
                    i,
                    control,
                    value,
                    attempted=attempted,
                    expected_level=levels[i] if levels is not None else None,
                )
            except Exception as exc:
                failures.append(f"{self.sides[i]} {control}: {exc}")
                if rollback is None:
                    if isinstance(exc, _ChangedLevel):
                        break
                    # Even if one monitor is offline, try to mute/lower the other.
                    continue
                # An ACK can be lost after the setting changed. Recheck both
                # attempted writes and only undo values we can still confirm.
                for j in attempted:
                    try:
                        if getattr(self._speakers[j], control)() == values[j]:
                            self._write(
                                j,
                                control,
                                rollback[j],
                                expected_level=values[j] if control == "level" else None,
                            )
                    except Exception as undo_error:
                        failures.append(f"{self.sides[j]} recovery: {undo_error}")
                break
        if failures:
            self._dim = None
            raise StereoError(". ".join(failures) + ". Check monitor settings.")

    @staticmethod
    def levels(pair: tuple[Channel, ...]) -> tuple[int, ...]:
        if any(s.voicing != "Ext" or s.sleep for s in pair):
            raise StereoError("All connected monitors must be awake in Ext mode to change level.")
        if any(s.level is None for s in pair):
            raise StereoError("Each monitor must report a supported level to use volume or DIM.")
        return tuple(s.level for s in pair)

    def _move(self, levels: tuple[int, ...], value: int) -> tuple[int, ...]:
        if type(value) is not int:
            raise StereoError("Use integer half-dB steps.")
        master = max(levels)
        # Shift by a common delta, including at either limit. Never clip a
        # single speaker independently or the acoustic balance would drift.
        floor = MIN_LEVEL + master - min(levels)
        if floor > self.ceiling:
            raise StereoError("The ceiling is too low to preserve the left/right offset.")
        delta = max(floor, min(value, self.ceiling)) - master
        if not delta:
            return levels
        targets = tuple(level + delta for level in levels)
        if self.journal:
            self.journal.before_levels(levels)
        self._apply("level", targets, rollback=levels if delta > 0 else None, levels=levels)
        return targets

    def set_level(self, value: int) -> tuple[int, ...] | None:
        levels = self.levels(self.read())
        self._dim = None
        targets = self._move(levels, value)
        return targets if targets != levels else None

    def step(self, delta: int) -> tuple[int, ...] | None:
        if type(delta) is not int:
            raise StereoError("Use integer half-dB steps.")
        levels = self.levels(self.read())
        self._dim = None
        if not delta:
            return None
        targets = self._move(levels, max(levels) + delta)
        return targets if targets != levels else None

    def set_dim(self, enabled: bool, amount: int = 24) -> None:
        if type(enabled) is not bool or type(amount) is not int or not 1 <= amount <= 40:
            raise StereoError("DIM requires a boolean and 0.5 to 20 dB of attenuation.")
        pair = self.read()  # Discard a stale restore point before any increase.
        levels = self.levels(pair)
        if enabled and self._dim is None:
            targets = self._move(levels, max(levels) - amount)
            if targets == levels:
                raise StereoError("No further attenuation available at this balance.")
            self._dim = pair, targets
        elif not enabled and self._dim is not None:
            original, _ = self._dim
            self._dim = None
            self._move(levels, max(self.levels(original)))

    def _side(self, index):
        if len(self._speakers) != 2 or type(index) is not int or index not in (0, 1):
            raise StereoError("Choose a side of a connected stereo pair.")

    def trim_channel(self, request):
        """Adjust a single channel by exactly one step for balance calibration."""
        index, delta = request
        self._side(index)
        if type(delta) is not int or delta not in (-1, 1):
            raise StereoError("Balance adjustments are one half-dB step.")
        levels = self.levels(self.read())
        if self.dimmed:
            raise StereoError("Restore Dim before adjusting the balance.")
        target = levels[index] + delta
        if target < MIN_LEVEL or target > self.ceiling:
            raise StereoError("This adjustment is outside the configured level range.")
        if self.journal:
            self.journal.before_levels(levels)
        self._write(index, "level", target, expected_level=levels[index])
        return tuple(target if i == index else x for i, x in enumerate(levels))

    def channel_mute(self, request):
        index, enabled = request
        self._side(index)
        if type(enabled) is not bool:
            raise StereoError("Mute requires a boolean.")
        self._verify_pair()
        self._write(index, "mute", enabled)

    def solo(self, index):
        """Mute only the opposite channel. Never unmute a monitor implicitly."""
        self._side(index)
        pair = self.read()
        if pair[index].mute or pair[index].sleep:
            raise StereoError("The selected monitor must already be awake and unmuted.")
        self._write(1 - index, "mute", True)

    def brightness(self):
        self._verify_pair()
        return tuple(s.brightness() for s in self._speakers)

    def set_brightness(self, value):
        if type(value) is not int or not 1 <= value <= 255:
            raise StereoError("Choose brightness from 1 to 255.")
        # Require the expected front LED control on every monitor before writing.
        current = self.brightness()
        self._apply("brightness", (value,) * len(current))

    def _switch(self, control: str, value: bool) -> None:
        if type(value) is not bool:
            raise StereoError(f"{control} requires a boolean.")
        # Wake and mute should not depend on level or EQ queries when asleep.
        self._verify_pair()
        size = len(self._speakers)
        self._apply(control, (value,) * size, rollback=None if value else (True,) * size)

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
        self._apply("input", (value,) * len(self._speakers))

    def set_voicing(self, value: str) -> None:
        if value not in _VOICINGS:
            raise StereoError("Choose Pure, UNR or Ext.")
        self._verify_pair()
        self._dim = None
        self._apply("voicing", (value,) * len(self._speakers))

    def identify(self, index: int) -> None:
        if type(index) is not int or index not in range(len(self._speakers)):
            raise StereoError("Select a connected monitor.")
        self._verify_pair()
        try:
            self.flash_verified(index)
        except Exception as exc:
            raise StereoError(f"{self.sides[index]} identification light failed: {exc}") from exc

    def flash_verified(self, index: int) -> None:
        """Flash a known target. Distinguish a lost LED ACK from a changed serial."""
        self._check_control(index, "identify")
        self._target(index).identify()
