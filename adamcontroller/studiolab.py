"""Multi-room copy for loopback checks. Only internally created peers can be addressed."""

from contextlib import ExitStack, closing
from dataclasses import dataclass
from threading import Event, Lock

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QVBoxLayout, QWidget

from .art import GOLD, MINT, MUTED
from .diagnostics import fill, table
from .dialogs import button, label, row
from .explorer import inspect_monitor
from .lab import HOST, MAX_STUDIO_DEVICES, LabServer
from .models import PROFILES, SUB_PRO, active_model
from .protocol import Speaker
from .stereo import MIN_LEVEL, Stereo, StereoError
from .tcpreader import TcpReader

_SUBS = {p.model for p in PROFILES if p.family == SUB_PRO}
_NO_LINK = "The lab connection changed. Start the lab again."
_IDLE = "Start to copy all rooms. Only the lab copy changes. Stop discards the copy."


@dataclass(frozen=True)
class _Device:
    room: str
    slot: str
    peer: LabServer
    serial: str

    def status(self):
        data = self.peer.snapshot()
        faults = data["faults"]
        if self.serial != data["serial"]:
            return "Replaced"
        if faults.offline:
            return "Offline"
        if faults.unsupported:
            return "No trim"
        if faults.disconnect_on_write:
            return "Drop write"
        if faults.lose_ack:
            return "Lose ACK"
        if faults.latency_ms:
            return "Delay"
        return "Online"


def _describe(report):
    """Correlate passband and frequency only on the same filter object."""
    inventory = report.subwoofer
    if not inventory:
        return f"{len(report.objects)} objects · {len(report.requests)} requests"
    objects = {}
    for r in inventory["rows"]:
        objects.setdefault(r["ono"], {})[r["property"]] = r["value"] or r["result"]
    filters = []
    for props in objects.values():
        if "Passband" in props:
            hz = props.get("Frequency", "Unknown").partition(" (")[0]
            worker = props.get("Filter worker", "Unknown")
            filters.append(f"{props['Passband']} {hz} ({worker})")
    return " · ".join([f"Read only · {inventory['decoded']} properties", *filters])


class NetworkLab:
    """Isolated peers for the current layout. Capture identity before the first request."""

    def __init__(self, rooms):
        count = sum(2 * len(room.pairs) + len(room.subs) for room in rooms)
        if not 1 <= count <= MAX_STUDIO_DEVICES:
            raise ValueError(f"Use a layout with 1 to {MAX_STUDIO_DEVICES} devices in the lab.")
        self.stop_requested = Event()
        self.devices = []
        self.pairs = {}
        self.subs = {}
        self.ceilings = {}

        def add(model, slot):
            peer = LabServer(model)
            device = _Device(room.name, slot, peer, peer.snapshot()["serial"])
            self.devices.append(device)
            return device

        try:
            for room in rooms:
                if room.id in self.subs or any(sub not in _SUBS for sub in room.subs):
                    raise ValueError("Invalid room or subwoofer profile.")
                for index, pair in enumerate(room.pairs):
                    if pair.id in self.pairs or not active_model(pair.model):
                        raise ValueError("Each pair needs a unique ID and a known A Series model.")
                    prefix = f"{'AB'[index]} " if len(room.pairs) > 1 else ""
                    sides = add(pair.model, prefix + "L"), add(pair.model, prefix + "R")
                    self.pairs[pair.id] = sides
                    self.ceilings[pair.id] = pair.ceiling
                    for device, level in zip(sides, (pair.left, pair.right)):
                        device.peer.external("level", level)
                        device.peer.external("mute", 5 if pair.muted else 1)
                self.subs[room.id] = tuple(
                    add(sub, f"Sub {i}") for i, sub in enumerate(room.subs, 1)
                )
        except Exception:
            self.close()
            raise

    def request_stop(self):
        self.stop_requested.set()
        for device in self.devices:
            device.peer.request_stop()

    def close(self):
        self.request_stop()
        for device in self.devices:
            device.peer.close()

    def _check(self):
        if self.stop_requested.is_set():
            raise ValueError(_NO_LINK)

    def status(self):
        return {
            key: tuple(d.status() for d in members)
            for key, members in (self.pairs | self.subs).items()
        }

    def inspect(self, index):
        self._check()
        device = self.devices[index]
        peer = device.peer
        reader = TcpReader if peer.tcp else Speaker
        with closing(reader(HOST, peer.port, timeout=0.35)) as client:
            report = inspect_monitor(client, self.stop_requested)
        self._check()
        if report.fields.get("Serial") != device.serial or report.fields.get("Model") != peer.model:
            raise ValueError("Cannot confirm the original model and serial. Check the row status.")
        return f"{device.room} · {peer.model} {device.slot} · {_describe(report)}"

    def _commands(self, stack, ids, action):
        """Validate every member and its requested change before writing to any speaker."""
        commands = []
        control = "level" if action in ("up", "down") else "mute"
        serials = set()
        for key in ids:
            self._check()
            devices = self.pairs[key]
            clients = [
                stack.enter_context(closing(Speaker(HOST, d.peer.port, timeout=0.35)))
                for d in devices
            ]
            stereo = Stereo(*clients, ceiling=self.ceilings[key])
            channels = stereo.read()
            for client, state, device in zip(clients, channels, devices):
                if (state.model, state.serial) != (device.peer.model, device.serial):
                    raise ValueError("Identity changed. Restart the lab.")
                if state.serial in serials:
                    raise ValueError("Duplicate speaker in selection.")
                serials.add(state.serial)
                client.check_control(control)
            if control == "level":
                delta = 1 if action == "up" else -1
                expected = tuple(v + delta for v in stereo.levels(channels))
                if min(expected) < MIN_LEVEL or max(expected) > stereo.ceiling:
                    raise ValueError("The step would exceed a selected pair’s limit.")
            else:
                expected = (action == "mute",) * 2
            commands.append((stereo, expected))
        return commands

    def apply(self, ids, action):
        self._check()
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= self.pairs.keys():
            raise ValueError("Select distinct pairs in the running lab.")
        if action not in ("down", "up", "mute", "unmute"):
            raise ValueError("Choose a lab command.")
        selected = {d.peer for key in ids for d in self.pairs[key]}
        before = {d.peer: d.peer.snapshot()["writes"] for d in self.devices}
        error = None
        try:
            with ExitStack() as stack:
                commands = self._commands(stack, ids, action)
                for stereo, expected in commands:
                    self._check()
                    if action in ("down", "up"):
                        stereo.step(1 if action == "up" else -1)
                        readback = stereo.levels(stereo.read())
                    else:
                        stereo.set_mute(action == "mute")
                        readback = tuple(c.mute for c in stereo.read())
                    if readback != expected:
                        raise ValueError("Lab readback differs from the preflight target.")
        except (OSError, ValueError, StereoError) as exc:
            error = exc
        delta = {peer: peer.snapshot()["writes"] - n for peer, n in before.items()}
        other = sum(n for peer, n in delta.items() if peer not in selected)
        if other:
            raise ValueError(f"Isolation failed. Detected {other} writes outside the selection.")
        summary = f"{sum(delta.values())} writes · 0 outside selection"
        if error is not None:
            state = "Incomplete" if sum(delta.values()) else "Blocked"
            raise ValueError(f"{state} · {summary} · {error}") from error
        return f"Verified {len(selected)} monitors · {summary}"


class _Signals(QObject):
    done = Signal(object, str, bool)


class _Request(QRunnable):
    """Keep ports reserved until an interrupted operation releases its clients."""

    def __init__(self, lab, ids, command, index):
        super().__init__()
        self.lab = lab
        self.ids, self.command, self.index = ids, command, index
        self.signals = _Signals()
        self.lock = Lock()
        self.finished = False

    def cancel(self):
        with self.lock:
            if self.finished:
                self.lab.close()
            else:
                self.lab.request_stop()

    def run(self):
        try:
            if self.command == "inspect":
                message = self.lab.inspect(self.index)
            else:
                message = self.lab.apply(self.ids, self.command)
            passed = True
        except (OSError, ValueError, StereoError) as exc:
            message, passed = str(exc), False
        except Exception:
            message, passed = "Lab check failed. Restart the lab.", False
        with self.lock:
            self.finished = True
            if self.lab.stop_requested.is_set():
                self.lab.close()
                return
        self.signals.done.emit(self, message, passed)


class StudioLab(QWidget):
    status_changed = Signal()

    def __init__(self, studio, parent=None):
        super().__init__(parent)
        self.studio = studio
        self.lab = self.job = self.target_id = None
        self.ids = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.start_button = button("Start lab", self.start, "primary")
        self.stop_button = button("Stop", self.stop)
        self.count = label("All rooms · Loopback only", "kicker")
        self.buttons = {
            key: button(title, lambda k=key: self.execute(k), "chip")
            for key, title in (
                ("down", "−0.5 dB"),
                ("up", "+0.5 dB"),
                ("mute", "Mute"),
                ("unmute", "Unmute"),
            )
        }
        layout.addLayout(
            row(self.start_button, self.stop_button, self.count, None, *self.buttons.values())
        )
        self.table = table(
            (
                "Room",
                "Slot",
                "Model",
                "Target",
                "State",
                "Trim dB",
                "Mute",
                "Requests",
                "Writes",
                "Lost",
            ),
            (0, 60, 92, 80, 90, 68, 58, 86, 65, 53),
        )
        self.table.setAccessibleName("Lab peers, target membership and protocol counters")
        self.table.currentCellChanged.connect(self._controls)
        layout.addWidget(self.table, 1)
        self.fault = QComboBox()
        self.fault.setAccessibleName("Simulated fault for selected row")
        self.fault.addItems(
            (
                "Disconnect",
                "Lose next write reply",
                "Disconnect on write",
                "Replace identity",
                "Hide trim",
                "Delay replies 10 ms",
            )
        )
        self.inject = button("Apply fault", self._fault)
        self.reset = button("Reconnect", lambda: self._fault(True))
        self.inspect_button = button("Inspect row", lambda: self.execute("inspect"))
        layout.addLayout(
            row(
                label("Selected row"),
                self.fault,
                self.inject,
                self.reset,
                None,
                self.inspect_button,
            )
        )
        self.note = label(_IDLE, wrap=True)
        self.note.setMinimumHeight(39)
        layout.addWidget(self.note)
        self._controls()

    def status(self):
        return self.lab.status() if self.lab else {}

    def set_target(self, target_id, label):
        ids = tuple(p.id for p in self.studio.targets(target_id)) if target_id else ()
        if (target_id, ids) == (self.target_id, self.ids):
            return
        if self.job:
            self.stop()
        self.target_id = target_id
        self.ids = ids
        if self.lab:
            self.note.setText(
                "Target marked Yes. Row selection only affects faults and inspection."
            )
            self._update()
        else:
            self._controls()

    def start(self):
        if self.lab:
            return
        try:
            self.lab = NetworkLab(self.studio.rooms)
        except (ValueError, OSError, RuntimeError) as exc:
            self.note.setText(str(exc))
            return
        with QSignalBlocker(self.table):
            fill(
                self.table,
                [(d.room, d.slot, d.peer.model, *([None] * 7)) for d in self.lab.devices],
            )
            self.table.setCurrentCell(0, 0)
        self.note.setText(
            "The marked targets receive group commands. Select a row for faults or inspection."
        )
        self._update()
        self.status_changed.emit()

    def stop(self):
        if not self.lab:
            return
        if self.job:
            self.job.cancel()
            self.job = None
        else:
            self.lab.close()
        self.lab = None
        self.table.setRowCount(0)
        self.count.setText("All rooms · Loopback only")
        self.note.setText(_IDLE)
        self._controls()
        self.status_changed.emit()

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)

    def _controls(self):
        active = self.lab is not None
        ready = active and not self.job
        self.start_button.setEnabled(not active)
        self.stop_button.setEnabled(active)
        for b in self.buttons.values():
            b.setEnabled(ready and bool(self.ids))
        index = self.table.currentRow()
        valid = ready and index >= 0
        for w in (self.fault, self.inject, self.reset, self.inspect_button):
            w.setEnabled(valid)
        if valid:
            tcp = self.lab.devices[index].peer.tcp
            if tcp:
                self.fault.setCurrentIndex(0)
            for i in range(1, self.fault.count()):
                self.fault.model().item(i).setEnabled(not tcp)

    def _update(self):
        selected = {d.peer for k in self.ids for d in self.lab.pairs.get(k, ())}
        self.count.setText(f"{len(self.lab.devices)} devices · {len(selected)} targets")
        for index, d in enumerate(self.lab.devices):
            s = d.peer.snapshot()
            v = s["values"]
            status = d.status()
            target = d.peer in selected
            fields = (
                "Yes" if target else "Read only" if d.peer.tcp else "—",
                status,
                f"{v['level'] / 2:.1f}" if v and status != "No trim" else "—",
                ("On" if v["mute"] == 5 else "Off") if v else "—",
                str(s["requests"]),
                str(s["writes"]),
                str(s["dropped"]),
            )
            for col, value in enumerate(fields, 3):
                cell = self.table.item(index, col)
                if cell.text() != value:
                    cell.setText(value)
                    cell.setToolTip(value)
                colour = (
                    GOLD
                    if col == 4 and status != "Online"
                    else MINT
                    if col == 3 and target
                    else MUTED
                )
                cell.setForeground(QColor(colour))
        self._controls()

    def _fault(self, reset=False):
        index = self.table.currentRow()
        if not self.lab or self.job or index < 0:
            return
        peer = self.lab.devices[index].peer
        peer.reboot()
        peer.configure(latency_ms=0, unsupported="")
        if not reset:
            choice = self.fault.currentIndex()
            if choice == 3:
                peer.replace_identity()
            else:
                peer.configure(
                    offline=choice == 0,
                    lose_ack=choice == 1,
                    disconnect_on_write=choice == 2,
                    unsupported="level" if choice == 4 else "",
                    latency_ms=10 if choice == 5 else 0,
                )
        self._update()
        self.status_changed.emit()
        if reset:
            self.execute("inspect")
        else:
            self.note.setText("Fault applied to one row. A changed identity needs a fresh lab.")

    def execute(self, command):
        if not self.lab or self.job:
            return
        index = self.table.currentRow()
        if command == "inspect" and index < 0:
            return
        self.job = _Request(self.lab, self.ids, command, index)
        self.job.signals.done.connect(self._complete)
        self.note.setText(
            "Reading lab peer…" if command == "inspect" else "Checking selected pairs…"
        )
        self._controls()
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, str, bool)
    def _complete(self, job, message, passed):
        if self.job is not job:
            return
        self.job = None
        self.note.setText(message if passed else f"Check lab · {message}")
        self._update()
        self.status_changed.emit()
