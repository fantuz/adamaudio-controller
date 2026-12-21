"""A serial worker owns the sockets. Simulation never opens a socket."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTemporaryDir, QTimer, Signal, Slot

from . import backplate
from .discovery import Scan, discover
from .explorer import Snapshot, inspect_monitor
from .firewall import discovery_hint
from .history import History, history_serial
from .models import active_model
from .networkhealth import frames
from .pairreview import Binding, Operation, Store, capture
from .positions import Positions
from .protocol import Speaker, distinct_targets, endpoint
from .reconnect import ConnectionAttempt
from .sample import Sample, SubSample
from .stereo import Stereo
from .tcpreader import TcpReader, inspection_endpoint


class VirtualSpeaker:
    def __init__(self, serial, level, model="A7V"):
        self.model = model
        self.serial = serial
        self._level = level
        self._mute = self._sleep = False
        self._input = "XLR"
        self._voicing = "Ext"
        self.panel = backplate.demo_defaults()

    def identity(self):
        return self.model, self.serial

    def check_control(self, control):
        # Demo has an in-memory implementation for every controller setting.
        if not callable(
            getattr(self, "identify" if control == "identify" else "set_" + control, None)
        ):
            raise ValueError("Unknown simulated control.")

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
    history_warning: str = ""
    order: tuple = ()
    subscriptions: tuple = ()
    firewall_hint: str = ""
    preset: object | None = None
    timeouts: int = 0
    read_retries: int = 0
    panels: tuple = ()
    inspect_token: object | None = None
    review: object | None = None
    network: tuple = ()
    panel_index: int | None = None
    scan: dict | None = None
    poll_timeout: bool = False


@dataclass(frozen=True)
class ControlOptions:
    blink: bool = True
    dim_steps: int = 24
    positions: Positions = Positions()
    demo_readback: tuple = ()
    connection: ConnectionAttempt | None = None


class Session(QObject):
    finished = Signal(object)
    inspection_drained = Signal(object)
    access_checked = Signal(object, str)
    changed = Signal(object, object)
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
            "panel_restore",
        )
    )

    def __init__(self, history=None, *, recovery_dir=None):
        super().__init__()
        self.recovery_dir = recovery_dir
        self._persistent = history if history is not None else History()
        # Test harnesses may provide their own isolated database for inspection.
        self._use_default_history = history is None
        self.history = self._persistent
        self._demo_dir = None
        self.clients = []
        self.stereo = None
        self.live = self.enabled = False
        self.known_pair = None
        self._panel_state = {}
        self._events = None
        self.review_store = None

    @Slot()
    def drain_events(self):
        """Coalesce device hints on the socket thread. Values require a fresh read."""
        if not self.live or not self.known_pair:
            return
        changed = set()
        for client in self.clients:
            reader = getattr(client, "take_events", None)
            if reader:
                try:
                    changed.update(reader())
                except (OSError, RuntimeError, ValueError):
                    # A lost hint is harmless. The normal poll still checks identity.
                    continue
        if changed:
            self.changed.emit(self.known_pair, frozenset(changed))

    def subscribe(self, channels):
        counts = []
        for client, channel in zip(self.clients, channels):
            if active_model(channel.model) != "A7V":
                # Only the A7V registration format has been observed on hardware.
                counts.append(0)
                continue
            register = getattr(client, "subscribe_events", None)
            try:
                counts.append(register() if register else 0)
            except (OSError, RuntimeError, ValueError):
                counts.append(0)
        return tuple(counts)

    @Slot()
    def close(self):
        if self._events:
            self._events.stop()
        for client in self.clients:
            client.close()
        self.clients.clear()
        self._panel_state.clear()
        self.history = self._persistent
        self._demo_dir = None  # QTemporaryDir owns and removes the isolated demo database.
        self.stereo = self.known_pair = None
        self.review_store = None
        self.live = self.enabled = False

    @Slot(object)
    def check_inspection_idle(self, token):
        """Queued behind the read on the socket thread. No transport or control action."""
        self.inspection_drained.emit(token)

    def inspect(self, target, cancel):
        """Run on the socket owner thread, independently of stereo read success."""
        if self.live:
            self.enabled = False
        side = None
        owned = False
        simulated = type(target) is int and target in (0, 1, 2, 3)
        if simulated and target >= 2:
            device = SubSample("Sub8 PRO" if target == 2 else "Sub10 PRO")
        elif simulated:
            if not self.live and len(self.clients) == 2:
                side = target
                device = Sample(self.clients[side])
            else:
                device = Sample(VirtualSpeaker(("DEMO-L", "DEMO-R")[target], -18 + target))
        else:
            transport, ip, port = inspection_endpoint(target)
            if self.live and transport == "udp":
                side = next(
                    (i for i, c in enumerate(self.clients) if (c.ip, c.port) == (ip, port)), None
                )
            owned = side is None
            client = TcpReader if transport == "tcp" else Speaker
            device = client(ip, port) if owned else self.clients[side]
        try:
            snapshot = inspect_monitor(device, cancel, simulated=simulated)
        finally:
            if owned:
                device.close()
        if (
            side is not None
            and self.known_pair
            and snapshot.profile
            and self.stereo.matches(
                side, snapshot.fields.get("Model"), snapshot.fields.get("Serial")
            )
            and self.known_pair[side] == snapshot.fields.get("Serial")
        ):
            last = self.stereo.last_trim[side]
            snapshot.last_trim = last.copy() if last else None
        return Result("inspect", snapshot=snapshot, inspect_token=cancel)

    def _device_info(self, index, cancel=None):
        if type(index) is not int or index not in range(len(self.clients)) or not self.known_pair:
            raise ValueError("Choose a connected A Series monitor.")
        if self.live:
            self.enabled = False
        device = self.clients[index]
        expected = device.identity()
        if expected[1] != self.known_pair[index] or not self.stereo.matches(index, *expected):
            raise RuntimeError("Monitor identity changed. Reconnect before reading device info.")
        report = inspect_monitor(
            device if self.live else Sample(device), cancel, simulated=not self.live
        )
        if (
            device.identity() != expected
            or not report.profile
            or (report.fields.get("Model"), report.fields.get("Serial")) != expected
        ):
            raise RuntimeError("Could not verify the monitor identity after reading device info.")
        return Result(
            "device_info",
            live=self.live,
            enabled=self.enabled,
            snapshot=report,
            inspect_token=cancel,
        )

    def _record(self, channel, values, reason, *, verified=False):
        try:
            self.history.record(
                history_serial(channel.model, channel.serial), channel.voicing, values, reason
            )
        except (OSError, ValueError) as exc:
            if verified:
                # The prior backup is durable. Never replay a completed write on a disk error.
                return f"Readback verified. Could not save the new history entry. {exc}"
            raise RuntimeError(
                f"Could not save the automatic backup. No change sent. {exc}"
            ) from exc
        return ""

    def _record_pair(self, channels, panels, reason):
        """A stereo baseline must be durable for both sides before either changes."""
        try:
            left, right = (
                (history_serial(c.model, c.serial), c.voicing, panel, reason)
                for c, panel in zip(channels, panels, strict=True)
            )
            self.history.record_pair(left, right)
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                f"Could not save the automatic backup. No change sent. {exc}"
            ) from exc

    def _brightness(self, value):
        if not self.enabled:
            raise RuntimeError("Control is locked. No command sent.")
        if type(value) is not int or not 1 <= value <= 255:
            raise RuntimeError("Choose brightness from 1 to 255.")
        # Shared brightness is also a profile edit. Back up *all* affected
        # monitors before issuing the first command, then verify each full panel.
        plan = []
        for i in range(len(self.clients)):
            snapshot = self._panel("panel_read", i)
            if snapshot.panel["brightness"] == value:
                continue
            channel = snapshot.channels[i]
            if channel.sleep:
                raise RuntimeError("Wake the monitor before adjusting brightness.")
            self._record(channel, snapshot.panel, "Before brightness")
            plan.append((i, snapshot.panel, {"brightness": value}))
        warnings = []
        for change in plan:
            result = self._panel("panel_apply", change, backed_up=True)
            if result.history_warning:
                warnings.append(result.history_warning)
        return " ".join(warnings)

    def _panel(self, action, value, *, retry=True, backed_up=False):
        if not self.known_pair:
            raise RuntimeError("Connect a verified monitor first.")
        writing = action in ("panel_apply", "panel_restore")
        warning = ""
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
            if previous != (channel.serial, channel.voicing, before, channel) or channel.sleep:
                raise ValueError("Monitor or voicing changed. Refresh the panel before applying.")
            if action == "panel_restore":
                # The UI sends only the selected row id. Never trust a caller's
                # copy of the saved target or allow cross-monitor restores.
                key = history_serial(channel.model, channel.serial)
                changes = self.history.get(key, changes).values
            if getattr(changes, "model", active_model(channel.model)) != active_model(
                channel.model
            ):
                raise ValueError("The backup belongs to a different monitor model.")
            backplate.validate_values(changes, partial=True)
            delta = {k: v for k, v in changes.items() if before[k] != v}
            backplate.validate_mode(channel.voicing, delta)
            fresh = backplate.read(device) if self.live else device.panel.copy()
            if fresh != before:
                raise ValueError("Settings changed. Refresh the panel before applying.")
            label = (
                "brightness" if backed_up else "restore" if action == "panel_restore" else "edit"
            )
            if delta and not backed_up:
                self._record(channel, fresh, "Before " + label)
            if self.live:
                if self.stereo.journal and delta:
                    self.stereo.journal.mark(index, "Panel", delta, "Requested")
                values = backplate.apply(
                    device,
                    channel.serial,
                    before,
                    delta,
                    expected_mode=channel.voicing,
                    expected_model=channel.model,
                )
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
        if writing:
            if values != before | delta:
                raise RuntimeError(
                    "Full panel verification failed. Read the monitor before retrying."
                )
            if delta:
                if self.stereo.journal:
                    self.stereo.journal.mark(index, "Panel", delta, "Verified")
                warning = self._record(channel, values, "Verified " + label, verified=True)
        self._panel_state[index] = (channel.serial, channel.voicing, values.copy(), channel)
        return Result(
            action,
            channels,
            dimmed=self.stereo.dimmed,
            live=self.live,
            enabled=self.enabled,
            panel=values,
            history_warning=warning,
        )

    @Slot(object)
    def check_discovery_access(self, token):
        self.access_checked.emit(token, discovery_hint())

    def execute(self, action, value=None, ceiling=0, options=ControlOptions()):
        if options.connection is not None:
            return options.connection.connect(self, action, value, ceiling, options)
        if (
            not self.live
            or self.review_store is None
            or action == "identify"
            or (action not in self.writes and action not in ("wake_verified", "mute_verified"))
        ):
            return self._execute(action, value, ceiling, options)
        journal = Operation(self.review_store, action)
        self.stereo.journal = journal
        try:
            result = self._execute(action, value, ceiling, options)
            journal.finish()
            if journal.warning:
                result.history_warning = (result.history_warning + " " + journal.warning).strip()
            return result
        finally:
            self.stereo.journal = None

    def _execute(self, action, value, ceiling, options):
        if options.demo_readback and (
            self.live
            or action not in ("step", "set_mute", "set_dim")
            or not self.stereo
            or len(self.clients) != 2
            or any(type(c) is not VirtualSpeaker for c in self.clients)
            or not self.stereo.owns_pair(self.clients)
            or (self.stereo.read(), self.stereo.dimmed) != options.demo_readback
        ):
            raise ValueError("Demo target changed. Refresh the browser remote.")
        restore = ()
        if options.demo_readback and action == "set_dim" and not value:
            restore = self.stereo.restore_levels()
            if restore and max(restore) > ceiling:
                raise ValueError("The saved Demo trims exceed the current limit.")
        targets = None
        if action == "disconnect":
            self.close()
            return Result(action)
        if action == "inspect":
            return self.inspect(*value)
        if action == "discover":
            # Get the baseline before Zeroconf opens its first socket. Only the
            # Windows GUI requests a watch. Do not monitor a retry or CLI scan.
            if isinstance(value, Scan):
                hint = "allow" if value.retry else discovery_hint(profiles=value.profiles)
                try:
                    found = discover(scan=value)
                except (OSError, ValueError, RuntimeError) as exc:
                    return Result(
                        action,
                        error=str(exc) or "Search failed.",
                        scan=value.report(hint, 0, failed=True),
                    )
                if value.cancel.is_set():
                    return Result(action, error="Search cancelled.", scan=value.report(hint, 0))
                return Result(
                    action, found=found, firewall_hint=hint, scan=value.report(hint, len(found))
                )
            hint = discovery_hint() if value in ("first", "explorer") else ""
            found = discover(include_tcp=value in ("explorer", "explorer_retry"))
            return Result(action, found=found, firewall_hint=hint)
        if action in ("demo", "connect", "connect_single"):
            self.close()
            if action == "demo":
                self._demo_dir = QTemporaryDir()
                if not self._demo_dir.isValid():
                    raise OSError("Unable to create the temporary Demo history.")
                self.history = History(Path(self._demo_dir.path()) / "history.sqlite3")
                model = active_model("A7V" if value is None else value)
                if not model:
                    raise ValueError("Choose an A Series model for the demo.")
                self.clients = [
                    VirtualSpeaker("DEMO-L", -18, model),
                    VirtualSpeaker("DEMO-R", -17, model),
                ]
                self.enabled = True
            else:
                addresses = [endpoint(s) for s in value]
                count = 1 if action == "connect_single" else 2
                if len(addresses) != count or not distinct_targets(addresses):
                    raise ValueError("Choose a distinct address for each monitor.")
                self.live = True
                for ip, port in addresses:
                    self.clients.append(Speaker(ip, port))
                # Loopback peers and in-memory transports must never write to the live store.
                if self._use_default_history and (
                    addresses[0][0] == "127.0.0.1"
                    or any(not hasattr(client, "ip") for client in self.clients)
                ):
                    self._demo_dir = QTemporaryDir()
                    if not self._demo_dir.isValid():
                        raise OSError("Unable to create isolated Lab history.")
                    self.history = History(Path(self._demo_dir.path()) / "history.sqlite3")
            self.stereo = Stereo(*self.clients, ceiling=ceiling)
        if self.stereo is None:
            raise RuntimeError("Select a monitor or pair first.")
        self.stereo.ceiling = ceiling
        if action == "pair_review":
            if self.live:
                self.enabled = False
            self._panel_state.clear()
            review, channels = capture(self)
            return Result(
                action,
                channels,
                review=review,
                live=self.live,
                enabled=self.enabled,
                dimmed=self.stereo.dimmed,
                error=(
                    "Could not verify "
                    + " and ".join(review.errors)
                    + ". Check connections and refresh."
                )
                if review.errors
                else "",
            )
        if action in ("preset_read", "preset_apply"):
            from .presets import execute_preset

            if action == "preset_apply" and (self.live or not self.enabled):
                raise ValueError("Stereo preset recall requires an enabled Demo pair.")
            return execute_preset(self, action, value)
        if action == "device_info":
            return (
                self._device_info(*value) if isinstance(value, tuple) else self._device_info(value)
            )
        if action in ("panel_read", "panel_apply", "panel_restore"):
            return self._panel(action, value)
        history_warning = ""
        if action == "demo" and self.recovery_dir is not None:
            from .recovery import startup_notice

            history_warning = startup_notice(self.recovery_dir, model)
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
        elif action == "set_brightness":
            history_warning = self._brightness(value)
        elif action in self.writes:
            if not self.enabled:
                raise RuntimeError("Control is locked. No command sent.")
            if action == "set_dim":
                self.stereo.set_dim(value, options.dim_steps)
            else:
                targets = getattr(self.stereo, action)(value)
        elif action not in ("poll", "connect", "connect_single", "demo", "read_brightness"):
            raise ValueError("Unknown operation.")
        probe = options.connection
        channels = self.stereo.read(probe=probe) if probe else self.stereo.read()
        if restore and self.stereo.levels(channels) != restore:
            raise RuntimeError("Demo restore did not match the saved trims.")
        serials = tuple(c.serial for c in channels)
        order = subscriptions = ()
        if action in ("connect", "connect_single"):
            order = options.positions.order(serials)
            if order == (1, 0):
                expected = tuple((c.model, c.serial) for c in reversed(channels))
                self.clients.reverse()
                self.stereo = Stereo(*self.clients, ceiling=ceiling)
                try:
                    channels = self.stereo.read(probe=probe) if probe else self.stereo.read()
                    if tuple((c.model, c.serial) for c in channels) != expected:
                        raise RuntimeError("Monitor changed while matching positions. Reconnect.")
                except Exception:
                    # A failed reorder must not expose recovery writes to a replacement.
                    self.close()
                    self.live = True
                    raise
                serials = serials[::-1]
            if len(serials) == 1:
                self.stereo.sides = (options.positions.side(serials[0]),)
            subscriptions = self.subscribe(channels)
        if self.known_pair and serials != self.known_pair:
            raise RuntimeError("The monitor pair changed. Reconnect to check the new pair.")
        self.known_pair = serials
        if action in ("demo", "connect", "connect_single"):
            scope = (
                "Demo" if action == "demo" else "Lab" if addresses[0][0] == "127.0.0.1" else "Live"
            )
            binding = Binding.from_channels(scope, self.stereo.sides, channels)
            self.review_store = Store(self.history.path, binding)
            if self.live:
                history_warning = self.review_store.notice()
        result = Result(
            action,
            channels,
            dimmed=self.stereo.dimmed,
            live=self.live,
            enabled=self.enabled,
            history_warning=history_warning,
            order=order,
            subscriptions=subscriptions,
        )
        if action == "identify":
            result.confirmed = (value,)
        if action == "read_brightness":
            result.brightness = self.stereo.brightness()
        if action == "set_brightness":
            # _brightness has already verified the complete panel on each side.
            result.panels = tuple(self._panel_state[i][2].copy() for i in range(len(channels)))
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
                        self.stereo.flash_verified(i)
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
            if any(result.subscriptions):
                if self._events is None:
                    self._events = QTimer(self)
                    self._events.timeout.connect(self.drain_events)
                self._events.start(125)
        except Exception as exc:
            self._panel_state.clear()
            if action not in ("discover", "inspect"):
                self.enabled = False
            recovery = False
            if (
                not options.demo_readback
                and action not in ("discover", "inspect")
                and self.live
                and self.stereo
            ):
                try:
                    serials = tuple(s for _, s in self.stereo.identities())
                    if self.known_pair in (None, serials):
                        self.known_pair = serials
                        recovery = True
                except (RuntimeError, OSError):
                    pass
            result = Result(
                action,
                error=str(exc) or type(exc).__name__,
                live=self.live,
                recovery=recovery,
                poll_timeout=action == "poll"
                and (isinstance(exc, TimeoutError) or isinstance(exc.__cause__, TimeoutError)),
            )
            if (
                action in ("inspect", "device_info")
                and isinstance(value, tuple)
                and len(value) == 2
            ):
                result.inspect_token = value[1]
        # Copy counters on the owning thread. No additional reads or retries.
        for client in self.clients:
            for key in ("timeouts", "read_retries"):
                count = getattr(client, key, 0)
                if type(count) is int:
                    setattr(result, key, getattr(result, key) + count)
        result.network = frames(self.clients)
        if result.panel is not None and action in ("panel_read", "panel_apply", "panel_restore"):
            result.panel_index = value if action == "panel_read" else value[0]
        self.finished.emit(result)
