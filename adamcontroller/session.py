"""A serial worker owns the UDP sockets. Simulation never opens a socket."""

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal, Slot

from . import backplate
from .discovery import discover
from .explorer import Snapshot, inspect_monitor
from .protocol import Speaker, endpoint
from .sample import Sample
from .stereo import Stereo


class VirtualSpeaker:
    def __init__(self, serial, level):
        self.serial = serial
        self._level = level
        self._mute = self._sleep = False
        self._input = "XLR"
        self._voicing = "Ext"
        self.panel = backplate.demo_defaults()

    def identity(self):
        return "A7V", self.serial

    def level(self):
        return self._level

    def set_level(self, value):
        self._level = value

    def mute(self):
        return self._mute

    def set_mute(self, value):
        self._mute = value

    def sleep(self):
        return self._sleep

    def set_sleep(self, value):
        self._sleep = value

    def input(self):
        return self._input

    def set_input(self, value):
        self._input = value

    def voicing(self):
        return self._voicing

    def set_voicing(self, value):
        self._voicing = value

    def identify(self):
        pass

    def brightness(self):
        return self.panel["brightness"]

    def set_brightness(self, value):
        self.panel["brightness"] = value

    def close(self):
        pass


@dataclass
class Result:
    action: str
    channels: tuple | None = None
    error: str = ""
    dimmed: bool = False
    live: bool = False
    enabled: bool = False
    found: list | None = None
    recovery: bool = False
    snapshot: Snapshot | None = None
    confirmed: tuple = ()
    feedback_warning: str = ""
    brightness: tuple = ()
    panel: dict | None = None


@dataclass(frozen=True)
class ControlOptions:
    blink: bool = True
    dim_steps: int = 24


class Session(QObject):
    finished = Signal(object)
    writes = frozenset(
        (
            "set_level",
            "step",
            "set_dim",
            "set_mute",
            "set_sleep",
            "set_input",
            "set_voicing",
            "identify",
            "channel_mute",
            "solo",
            "trim_channel",
            "set_brightness",
            "panel_apply",
        )
    )

    def __init__(self):
        super().__init__()
        self.clients = []
        self.stereo = None
        self.live = self.enabled = False
        self.known_pair = None
        self._panel_state = {}

    @Slot()
    def close(self):
        for client in self.clients:
            client.close()
        self.clients.clear()
        self._panel_state.clear()
        self.stereo = self.known_pair = None
        self.live = self.enabled = False

    def inspect(self, target, cancel):
        """Run on the socket owner thread, independently of stereo read success."""
        if self.live:
            self.enabled = False
        side = None
        owned = False
        simulated = type(target) is int and target in (0, 1)
        if simulated:
            if not self.live and len(self.clients) == 2:
                side = target
                device = Sample(self.clients[side])
            else:
                device = Sample(VirtualSpeaker(("DEMO-L", "DEMO-R")[target], -18 + target))
        else:
            ip, port = endpoint(target)
            if self.live:
                side = next(
                    (i for i, c in enumerate(self.clients) if (c.ip, c.port) == (ip, port)), None
                )
            owned = side is None
            device = Speaker(ip, port) if owned else self.clients[side]
        try:
            snapshot = inspect_monitor(device, cancel, simulated=simulated)
        finally:
            if owned:
                device.close()
        if (
            side is not None
            and self.known_pair
            and self.known_pair[side] == snapshot.fields.get("Serial")
        ):
            last = self.stereo.last_trim[side]
            snapshot.last_trim = last.copy() if last else None
        return Result("inspect", snapshot=snapshot)

    def _panel(self, action, value, *, retry=True):
        if not self.known_pair:
            raise RuntimeError("Connect a verified monitor first.")
        writing = action == "panel_apply"
        if writing and not self.enabled:
            raise RuntimeError("Control is locked. No command sent.")
        index, before, changes = value if writing else (value, None, None)
        if type(index) is not int or index not in range(len(self.clients)):
            raise ValueError("Select a connected monitor.")
        device = self.clients[index]
        channels = self.stereo.read()
        channel = channels[index]
        if tuple(ch.serial for ch in channels) != self.known_pair:
            raise RuntimeError("Monitor identity changed. Reconnect.")
        previous = self._panel_state.get(index)
        if writing:
            backplate.validate_values(before)
            backplate.validate_values(changes, partial=True)
            if previous != (channel.serial, channel.voicing, before) or channel.sleep:
                raise ValueError("Monitor or voicing changed. Refresh the panel before applying.")
            delta = {k: v for k, v in changes.items() if before[k] != v}
            backplate.validate_mode(channel.voicing, delta)
            if self.live:
                values = backplate.apply(device, channel.serial, before, delta)
            else:
                if device.panel != before:
                    raise ValueError("Settings changed. Refresh the panel before applying.")
                device.panel.update(delta)
                values = device.panel.copy()
        elif self.live:
            values = backplate.read(device, validate=previous is None)
        else:
            values = device.panel.copy()
        if self.live:
            if device.identity() != (channel.model, channel.serial):
                raise RuntimeError("Monitor identity changed during refresh.")
            if device.voicing() != channel.voicing:
                if not writing and retry:
                    # A physical button press can split a sample across two modes.
                    return self._panel(action, value, retry=False)
                raise RuntimeError("Voicing changed during refresh. Read again.")
        self._panel_state[index] = (channel.serial, channel.voicing, values.copy())
        return Result(
            action,
            channels,
            dimmed=self.stereo.dimmed,
            live=self.live,
            enabled=self.enabled,
            panel=values,
        )

    def execute(self, action, value=None, ceiling=0, options=ControlOptions()):
        targets = None
        if action == "inspect":
            return self.inspect(*value)
        if action == "discover":
            return Result(action, found=discover())
        if action in ("demo", "connect", "connect_single"):
            self.close()
            if action == "demo":
                self.clients = [VirtualSpeaker("DEMO-L", -18), VirtualSpeaker("DEMO-R", -17)]
                self.enabled = True
            else:
                addresses = [endpoint(s) for s in value]
                count = 1 if action == "connect_single" else 2
                if len(addresses) != count or len({a[0] for a in addresses}) != count:
                    raise ValueError("Choose a distinct address for each monitor.")
                self.live = True
                for ip, port in addresses:
                    self.clients.append(Speaker(ip, port))
            self.stereo = Stereo(*self.clients, ceiling=ceiling)
        if self.stereo is None:
            raise RuntimeError("Select a monitor or pair first.")
        self.stereo.ceiling = ceiling
        if action in ("panel_read", "panel_apply"):
            return self._panel(action, value)
        if action in ("wake_verified", "mute_verified"):
            if not self.live or not self.known_pair:
                raise RuntimeError("Verify the connected monitors first.")
            if action == "wake_verified":
                self.stereo.set_sleep(False)
            else:
                self.stereo.set_mute(True)
            self.enabled = False
        elif action == "lock":
            self.enabled = False
        elif action == "enable":
            if not self.known_pair:
                raise RuntimeError("Read all connected monitors before enabling control.")
            self.enabled = True
        elif action in self.writes:
            if not self.enabled:
                raise RuntimeError("Control is locked. No command sent.")
            if action == "set_dim":
                self.stereo.set_dim(value, options.dim_steps)
            else:
                targets = getattr(self.stereo, action)(value)
        elif action not in ("poll", "connect", "connect_single", "demo", "read_brightness"):
            raise ValueError("Unknown operation.")
        channels = self.stereo.read()
        serials = tuple(c.serial for c in channels)
        if self.known_pair and serials != self.known_pair:
            raise RuntimeError("The monitor pair changed. Reconnect to check the new pair.")
        self.known_pair = serials
        result = Result(
            action, channels, dimmed=self.stereo.dimmed, live=self.live, enabled=self.enabled
        )
        if action == "identify":
            result.confirmed = (value,)
        if action == "read_brightness":
            result.brightness = self.stereo.brightness()
        if targets is not None:
            # Each setter already checked the direct reply. Confirm again on the
            # complete serial-bound status read before emitting any feedback.
            if self.stereo.levels(channels) != targets:
                raise RuntimeError("Level changed during confirmation. Check the monitors.")
            result.confirmed = (
                (value[0],) if action == "trim_channel" else tuple(range(len(channels)))
            )
            if options.blink:
                failed = []
                for i in result.confirmed:
                    try:
                        self.clients[i].identify()
                    except OSError:
                        failed.append(self.stereo.sides[i])
                if failed:
                    # Never resend a verified level to compensate for a missed light.
                    result.feedback_warning = (
                        "Gain verified. LED unconfirmed on " + ", ".join(failed) + "."
                    )
        return result

    @Slot(str, object, int, object)
    def run(self, action, value, ceiling, options=ControlOptions()):
        try:
            result = self.execute(action, value, ceiling, options)
        except Exception as exc:
            self._panel_state.clear()
            if action not in ("discover", "inspect"):
                self.enabled = False
            recovery = False
            if action not in ("discover", "inspect") and self.live and self.stereo:
                try:
                    serials = tuple(s for _, s in self.stereo.identities())
                    if self.known_pair in (None, serials):
                        self.known_pair = serials
                        recovery = True
                except (RuntimeError, OSError):
                    pass
            result = Result(
                action, error=str(exc) or type(exc).__name__, live=self.live, recovery=recovery
            )
        self.finished.emit(result)
