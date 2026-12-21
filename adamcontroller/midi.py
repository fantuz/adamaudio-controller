"""Session-only MIDI input for the same actions as the monitor shortcuts.

Only open an input when requested. Poll RtMidi's bounded queue on the GUI
thread so a device callback never handles Qt widgets or speaker I/O.
"""

import json
from contextlib import suppress
from hashlib import sha256
from time import monotonic

from PySide6.QtCore import QObject, QSettings, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QDialog, QGridLayout, QVBoxLayout

from .desktopcontrols import ChoiceBox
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
BANKS = ("A", "B", "C", "D")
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


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated field or action in MIDI profile.")
    return result


def _input_key(name):
    return "midi/" + sha256(name.encode("utf-8")).hexdigest()


class Bindings:
    """The only persisted values are action mappings and the dial format."""

    def __init__(self, saved=""):
        self.commands = {}
        self.held = set()
        self.wait_for_release = set()
        self.dial = 0
        if not saved:
            return
        try:
            restored = self.from_data(json.loads(saved, object_pairs_hook=_unique))
        except (ValueError, TypeError, RecursionError):
            return
        self.commands, self.dial = restored.commands, restored.dial

    @classmethod
    def from_data(cls, data):
        if (
            not isinstance(data, dict)
            or set(data) != {"dial", "commands"}
            or not isinstance(data["commands"], dict)
            or type(data["dial"]) is not int
            or data["dial"] not in range(len(DIALS))
        ):
            raise ValueError("Invalid saved MIDI mappings.")
        result = cls()
        for action, pair in data["commands"].items():
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("Invalid saved MIDI assignment.")
            result.assign(action, *pair)
        result.dial = data["dial"]
        return result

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

    def data(self):
        return {"commands": self.commands, "dial": self.dial}

    def save(self):
        return json.dumps(self.data())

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
        # A press spanning a switch cannot become another action or dial tick.
        # Release the old button first, consuming that message too.
        if key in self.wait_for_release:
            if value < (64 if status >= 0xB0 else 1):
                self.wait_for_release.discard(key)
            return None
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


class MappingBanks:
    """Local bank selection stays separate from the portable assignments."""

    def __init__(self):
        self.slots = {key: Bindings() for key in BANKS}
        self.active = BANKS[0]

    @property
    def current(self):
        return self.slots[self.active]

    @classmethod
    def load(cls, saved):
        result = cls()
        if not saved:
            return result
        try:
            data = json.loads(saved, object_pairs_hook=_unique)
            if not isinstance(data, dict) or "banks" not in data:
                result.slots[result.active] = Bindings.from_data(data)
                return result
            if (
                set(data) != {"version", "active", "banks"}
                or type(data["version"]) is not int
                or data["version"] != 2
                or data["active"] not in BANKS
                or not isinstance(data["banks"], dict)
                or set(data["banks"]) != set(BANKS)
            ):
                raise ValueError("Invalid MIDI banks.")
            result.slots = {k: Bindings.from_data(data["banks"][k]) for k in BANKS}
            result.active = data["active"]
            return result
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValueError("Invalid saved MIDI banks. No input enabled.") from exc

    def save(self):
        # Retain the original on-disk format for a single layout in A.
        if self.active == BANKS[0] and all(
            not b.commands and not b.dial for k, b in self.slots.items() if k != self.active
        ):
            return self.current.save()
        return json.dumps(
            {
                "version": 2,
                "active": self.active,
                "banks": {key: b.data() for key, b in self.slots.items()},
            }
        )


class MidiController(QObject):
    shortcut = Signal(str)
    changed = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.port = None
        self.name = ""
        self.banks = MappingBanks()
        self.saved_setting = None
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
        return _input_key(self.name)

    @property
    def bindings(self):
        return self.banks.current

    def attach(self, name):
        self.close()
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError("Cannot read MIDI settings. No input enabled.")
        saved = self.settings.value(_input_key(name))
        banks = MappingBanks.load(saved)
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
        self.banks = banks
        self.saved_setting = saved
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
        self.banks = MappingBanks()
        self.saved_setting = None
        if connected:
            self.changed.emit("Disconnected. Mappings are saved for this input.")

    def persist(self, saved):
        # Compare against the version loaded at attach or last successful write.
        # A fresh read when opening the editor could already be stale relative
        # to the connected input, including banks that are not displayed.
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError("Cannot save mappings. Check local settings.")
        if self.port is None or self.settings.value(self.key) != self.saved_setting:
            raise ValueError("Stored MIDI mappings changed. Reconnect the input and review again.")
        self.settings.setValue(self.key, saved)
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            if self.saved_setting is None:
                self.settings.remove(self.key)
            else:
                self.settings.setValue(self.key, self.saved_setting)
            raise OSError("Cannot save mappings. Check local settings.")
        self.saved_setting = saved

    def save(self):
        if self.port is None:
            return False
        try:
            self.persist(self.banks.save())
        except (ValueError, OSError) as exc:
            # Learn and Clear edit live bindings first. Never use an unsaved edit.
            self.close()
            self.changed.emit(str(exc))
            return False
        return True

    def install(self, banks):
        """Activate an already reviewed, successfully persisted snapshot."""
        previous = self.bindings
        switching = self.banks.active != banks.active
        self.learning = None
        self.banks = banks
        self.bindings.wait_for_release.update(previous.wait_for_release)
        if switching:
            self.bindings.wait_for_release.update(previous.held)
            self._quiet_until = monotonic() + 0.35
        else:
            self.bindings.held.update(previous.held)
            dial = self.bindings.commands.get("dial")
            if dial in self.bindings.held:
                self.bindings.held.remove(dial)
                self.bindings.wait_for_release.add(dial)

    @Slot()
    def _poll(self):
        if self.port is None:
            return
        now = monotonic()
        # The first tick after a quiet period can still contain older gestures.
        # Observe an empty queue beyond the boundary before accepting actions.
        # During the drain, track presses and releases without firing or learning.
        ready = self._quiet_until <= self._last_poll <= now and now - self._last_poll < 0.5
        for _ in range(_QUEUE):
            try:
                packet = self.port.get_message()
            except Exception:
                self.close()
                self.changed.emit("MIDI input unavailable. Scan and connect again.")
                return
            if packet is None:
                self._last_poll = now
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
                if not self.save():
                    return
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
        self.devices = ChoiceBox("MIDI input")
        self.devices.setMinimumWidth(212)
        self.devices.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setPlaceholderText("Choose MIDI input")
        self.scan = button("Scan inputs", self.search)
        self.connect_button = button("Connect", self.toggle, "primary")
        layout.addLayout(row(self.devices, self.scan, self.connect_button))
        if controller.port is not None:
            self.devices.addItem(controller.name)
            self.devices.setCurrentIndex(0)

        frame, box = card()
        self.dial = ChoiceBox("Relative dial CC format")
        for up, down in DIALS:
            self.dial.addItem(f"+ {up}   /   − {down}")
        self.dial.currentIndexChanged.connect(self.set_dial)
        self.bank_label = label("", "kicker")
        box.addLayout(row(self.bank_label, None, label("Relative dial CC format", ""), self.dial))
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
        self.bank_label.setText(f"ACTIVE BANK   {c.banks.active}" if connected else "NO INPUT")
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
        if self.controller.save():
            self.refresh("Mapping cleared.")
