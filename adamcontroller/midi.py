"""Session-only MIDI input for the same actions as the monitor shortcuts.

Only open an input when requested. Poll RtMidi's bounded queue on the GUI
thread so a device callback never handles Qt widgets or speaker I/O.
"""

import json
from contextlib import suppress
from hashlib import sha256
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QGridLayout, QVBoxLayout

from .dialogs import button, card, label, row

ACTIONS = {
    "down": "Level −0.5 dB",
    "up": "Level +0.5 dB",
    "mute": "Mute / unmute",
    "dim": "Dim / restore",
    "sleep": "Sleep / wake",
    "dial": "Level dial",
}
# One relative message gives one half-step. Avoid interpreting arbitrary
# absolute fader values or acceleration codes as large changes in gain.
DIALS = ((1, 127), (65, 63), (1, 65))
_QUEUE = 32


def _open_input():
    try:
        import rtmidi
    except ImportError as exc:
        raise RuntimeError(
            "RtMidi is unavailable in this build. The keyboard profile still works."
        ) from exc
    return rtmidi.MidiIn(name="ADAM Controller", queue_size_limit=_QUEUE)


def _valid_key(status, number):
    if type(status) is not int or type(number) is not int:
        return False
    return (0x90 <= status <= 0x9F and 0 <= number < 128) or (
        0xB0 <= status <= 0xBF and 0 <= number < 120
    )


def _describe(key):
    if not key:
        return "—"
    status, number = key
    kind = "Note" if status < 0xA0 else "CC"
    return f"Ch {(status & 15) + 1}   ·   {kind} {number}"


class Bindings:
    """The only persisted values are action mappings and the dial format."""

    def __init__(self, saved=""):
        self.commands = {}
        self.held = set()
        self.dial = 0
        if not saved:
            return
        try:
            data = json.loads(saved)
            dial = data["dial"]
            if type(dial) is not int or dial not in range(len(DIALS)):
                return
            for action, pair in data["commands"].items():
                status, number = pair
                self.assign(action, status, number)
            self.dial = dial
        except (ValueError, KeyError, AttributeError, TypeError, RecursionError):
            self.commands.clear()

    def assign(self, action, status, number):
        """Validate learned, manually assigned and imported keys identically."""
        if action not in ACTIONS or not _valid_key(status, number):
            raise ValueError("Use a supported action, Note 0–127 or CC 0–119.")
        if action == "dial" and status < 0xB0:
            raise ValueError("A level dial requires a relative CC.")
        key = status, number
        for other, mapped in self.commands.items():
            if key == mapped and action != other:
                raise ValueError(f"Already assigned to {ACTIONS[other]}. Clear that mapping first.")
        self.commands[action] = key

    def save(self):
        return json.dumps({"commands": self.commands, "dial": self.dial})

    def receive(self, message, learning=None):
        """Return one action, or bind a fresh button press or relative dial tick."""
        if len(message) != 3:
            return None
        status, number, value = message
        if type(status) is not int or type(value) is not int or not 0 <= value < 128:
            return None
        if 0x80 <= status <= 0x8F:
            status += 0x10
            value = 0
        if not _valid_key(status, number):
            return None
        key = status, number
        bound = next((a for a, k in self.commands.items() if k == key), None)
        if learning == "dial" or (not learning and bound == "dial"):
            up, down = DIALS[self.dial]
            if status < 0xB0 or value not in (up, down):
                return None
            if not learning:
                return "up" if value == up else "down"
        else:
            if value < (64 if status >= 0xB0 else 1):
                self.held.discard(key)
                return None
            if key in self.held:
                return None
            self.held.add(key)
        if not learning:
            return bound
        self.assign(learning, status, number)
        return learning


class MidiController(QObject):
    shortcut = Signal(str)
    changed = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.port = None
        self.name = ""
        self.bindings = Bindings()
        self.offline_draft = ""
        self.learning = None
        self.editing = False
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self._poll)
        self._quiet_until = 0
        self._last_poll = 0

    @property
    def key(self):
        return "midi/" + sha256(self.name.encode("utf-8")).hexdigest()

    def attach(self, name):
        self.close()
        port = _open_input()
        try:
            names = port.get_ports()
            if not name or names.count(name) != 1:
                raise ValueError("Select a unique MIDI input. Check the cable and scan again.")
            port.ignore_types(sysex=True, timing=True, active_sense=True)
            port.open_port(names.index(name))
        except Exception:
            with suppress(Exception):
                port.close_port()
            raise
        self.name, self.port = name, port
        self.bindings = Bindings(self.settings.value(self.key, ""))
        self._last_poll = monotonic()
        self._quiet_until = self._last_poll + 0.35
        self.timer.start()
        self.changed.emit("Connected. Learn a button or dial. Mappings save locally.")

    def close(self):
        self.timer.stop()
        connected = self.port is not None
        if self.port is not None:
            with suppress(Exception):
                self.port.close_port()
        self.port = None
        self.name = ""
        self.learning = None
        self.bindings = Bindings()
        if connected:
            self.changed.emit("Disconnected. Mappings are saved for this input.")

    def save(self):
        if self.port is not None:
            self.settings.setValue(self.key, self.bindings.save())

    @Slot()
    def _poll(self):
        if self.port is None:
            return
        now = monotonic()
        # A suspended computer or stalled GUI can leave old gestures in
        # RtMidi's queue. Drain those messages without applying or learning them.
        ready = now >= self._quiet_until and now - self._last_poll < 0.5
        self._last_poll = now
        for _ in range(_QUEUE):
            try:
                packet = self.port.get_message()
            except Exception:
                self.close()
                self.changed.emit("MIDI input unavailable. Scan and connect again.")
                return
            if packet is None:
                return
            try:
                action = self.bindings.receive(packet[0], self.learning if ready else None)
            except ValueError as exc:
                self.changed.emit(str(exc))
                continue
            if not ready or not action:
                continue
            if self.learning:
                self.learning = None
                self.save()
                self.changed.emit(f"Mapped {ACTIONS[action]}.")
            elif not self.editing and not QApplication.activeModalWidget():
                self.shortcut.emit(action)

    @Slot()
    def configure(self):
        self.editing = True
        dlg = MidiDialog(self)
        try:
            dlg.exec()
        finally:
            self.learning = None
            self._quiet_until = monotonic() + 0.35
            self.editing = False
            dlg.deleteLater()


class MidiDialog(QDialog):
    def __init__(self, controller):
        super().__init__(controller.parent())
        self.controller = controller
        self.setWindowTitle("MIDI & controllers")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)
        self.editor = button(
            "Mapping editor…", self.edit, "bar", "Edit, test and share mappings offline"
        )
        layout.addLayout(row(label("MIDI & controllers", "heading"), None, self.editor))
        layout.addWidget(
            label(
                "Scan, select an input and connect. Actions pause here. Changing monitor connections disconnects MIDI.",
                wrap=True,
            )
        )
        self.devices = QComboBox()
        self.devices.setMinimumWidth(212)
        self.devices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setPlaceholderText("Choose MIDI input")
        self.scan = button("Scan inputs", self.search)
        self.connect_button = button("Connect", self.toggle, "primary")
        layout.addLayout(row(self.devices, self.scan, self.connect_button))
        if controller.port is not None:
            self.devices.addItem(controller.name)
            self.devices.setCurrentIndex(0)

        frame, box = card()
        self.dial = QComboBox()
        for up, down in DIALS:
            self.dial.addItem(f"+ {up}   /   − {down}")
        self.dial.currentIndexChanged.connect(self.set_dial)
        box.addLayout(row(label("Relative dial CC format", ""), None, self.dial))
        self.lines = {}
        grid = QGridLayout()
        for i, (action, title) in enumerate(ACTIONS.items()):
            value = label("")
            learn = button("Learn", lambda a=action: self.listen(a), "chip")
            clear = button("Clear", lambda a=action: self.clear(a), "chip")
            self.lines[action] = value, learn, clear
            for j, widget in enumerate((label(title, ""), value, learn, clear)):
                grid.addWidget(widget, i, j)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        layout.addWidget(frame)
        self.status = label("", wrap=True)
        self.status.setMinimumHeight(32)
        layout.addWidget(self.status)
        layout.addWidget(label("STREAM DECK  /  USB DIAL", "kicker"))
        first = getattr(controller.parent(), "first_key", 9)
        layout.addWidget(
            label(
                f"Enable global shortcuts in Settings. Assign Ctrl + Shift with F{first} / F{first + 1} "
                f"for level, F{first + 2} for mute and F{first + 3} for Dim. Use a MIDI button for Sleep.",
                wrap=True,
            )
        )
        layout.addLayout(row(None, button("Done", self.accept, "primary")))
        controller.changed.connect(self.refresh)
        self.refresh(
            "Use Mapping editor offline or connect for MIDI Learn."
            if not controller.name
            else "Connected for this session."
        )

    def edit(self):
        from .midiprofiles import MappingEditor

        self.controller.learning = None
        self.refresh("Review and test the draft in Mapping editor.")
        editor = MappingEditor(self.controller, self)
        try:
            if editor.exec() == QDialog.Accepted:
                self.refresh(
                    "Mappings saved for this input."
                    if self.controller.port is not None
                    else "Offline draft kept until you exit the app."
                )
            else:
                self.refresh("Editor closed. No mappings changed.")
        finally:
            editor.deleteLater()

    def refresh(self, text):
        c = self.controller
        connected = c.port is not None
        self.devices.setEnabled(not connected)
        self.scan.setEnabled(not connected)
        self.connect_button.setText("Disconnect" if connected else "Connect")
        self.connect_button.setEnabled(connected or self.devices.count() > 0)
        self.dial.setEnabled(connected)
        self.dial.setCurrentIndex(c.bindings.dial)
        for a, (value, learn, clear) in self.lines.items():
            value.setText(_describe(c.bindings.commands.get(a)))
            learn.setEnabled(connected)
            learn.setText("Cancel" if c.learning == a else "Learn")
            clear.setEnabled(connected and a in c.bindings.commands)
        self.status.setText(text)

    def search(self):
        self.devices.clear()
        try:
            port = _open_input()
            self.devices.addItems(port.get_ports())
            self.devices.setCurrentIndex(0)
            self.refresh("Select an input." if self.devices.count() else "No MIDI inputs found.")
        except Exception as exc:
            self.refresh(f"MIDI unavailable. {exc}")

    def toggle(self):
        if self.controller.port is not None:
            self.controller.close()
            self.refresh("Disconnected. Mappings are saved for this input.")
            return
        try:
            self.controller.attach(self.devices.currentText())
        except Exception as exc:
            self.refresh(f"Could not connect. {exc}")

    def set_dial(self, index):
        if index in range(len(DIALS)) and self.controller.bindings.dial != index:
            self.controller.bindings.dial = index
            self.controller.save()

    def listen(self, action):
        c = self.controller
        c.learning = None if c.learning == action else action
        if c.learning is None:
            self.refresh("Learning cancelled.")
        elif action == "dial":
            self.refresh("Turn a relative MIDI dial one tick. Select the matching CC format above.")
        else:
            self.refresh(
                "Press a MIDI note or a momentary CC button (64–127 pressed, 0–63 released)."
            )

    def clear(self, action):
        self.controller.learning = None
        self.controller.bindings.commands.pop(action, None)
        self.controller.save()
        self.refresh("Mapping cleared.")
