"""A keyboard-accessible virtual controller and replay timeline."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDial,
    QDialog,
    QHeaderView,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from .autorehearsal import (
    ACTIONS_BY_SOURCE,
    DEFAULT_RULES,
    EXAMPLES,
    HA,
    MAX_EVENTS,
    MIDI,
    OSC,
    Event,
    rehearse,
    title,
)
from .dialogs import button, label, row
from .reviewui import fit_dialog
from .studiorooms import STYLE, Grid


def _choice(name, choices):
    field = QComboBox()
    field.setStyleSheet("""
        QComboBox { combobox-popup:0; }
        QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
        QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
    """)
    field.setAccessibleName(name)
    field.addItems(list(choices))
    field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    field.setMinimumContentsLength(9)
    field.currentTextChanged.connect(field.setToolTip)
    field.setToolTip(field.currentText())
    return field


def _number(name, hi, value, unit=""):
    field = QSpinBox()
    field.setButtonSymbols(QSpinBox.PlusMinus)
    field.setAccessibleName(name)
    field.setRange(0, hi)
    field.setValue(value)
    field.setSuffix(unit)
    return field


class RehearsalDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Automation rehearsal  ·  ADAM Controller")
        self.setStyleSheet(
            STYLE
            + """
            QSpinBox { background:#262d37; color:#edf2f9; border:1px solid #39424f;
                border-radius:6px; padding:6px; min-height:19px; }
            QSpinBox QLineEdit { color:#edf2f9; background:transparent; border:0; padding:0; }
            QSpinBox:focus { border-color:#a5d9ff; }
        """
        )
        fit_dialog(self, 804, 658)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.events = []
        self.timeline = ()
        layout.addLayout(
            row(label("Automation rehearsal", "heading"), None, label("A7V · DEMO", "pill"))
        )
        layout.addWidget(
            label(
                "Private simulated pair. No MIDI device, socket, speaker or audio access. "
                "Replay starts at −9.0 / −8.5 dB. Set After to zero for simultaneous inputs.",
                wrap=True,
            )
        )
        self.scenarios = _choice("Example sequence", EXAMPLES)
        self.sample = button("Load example", self.load)
        self.rules = QCheckBox("Safety rules")
        self.rules.setToolTip(
            "When Right reaches −8 dB, Mute wins over Dim and Cut. Three-second cooldown."
        )
        self.rules.toggled.connect(self.replay)
        examples = row(self.scenarios, self.sample, self.rules)
        examples.setStretch(0, 1)
        layout.addLayout(examples)
        self.source = _choice("Input source", ACTIONS_BY_SOURCE)
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.control = _choice("Input command", ())
        self.source.currentTextChanged.connect(self.choose_source)
        self.control.currentIndexChanged.connect(self.choose_action)
        self.after = _number("Time since previous event", 60000, 250, " ms")
        self.age = _number("Age of queued command", 60000, 0, " ms")
        inputs = row(self.source, self.control, label("After"), self.after)
        inputs.setStretch(1, 1)
        layout.addLayout(inputs)
        self.value = _number("MIDI value", 127, 127)
        self.dial = QDial()
        self.dial.setAccessibleName("Relative MIDI value")
        self.dial.setFixedSize(48, 48)
        self.fader = QSlider(Qt.Horizontal)
        self.fader.setAccessibleName("Virtual MIDI fader")
        self.fader.setMinimumWidth(90)
        for control in (self.fader, self.dial):
            control.setRange(0, 127)
            control.setValue(127)
            control.valueChanged.connect(self.value.setValue)
            self.value.valueChanged.connect(control.setValue)
        self.press = button("Press", lambda: self.add_note(127))
        self.release = button("Release", lambda: self.add_note(0))
        self.age_name = label("Queue age")
        self.value_name = label("Value")
        self.append = button("Add event", self.add, "primary")
        layout.addLayout(
            row(
                self.value_name,
                self.value,
                self.dial,
                self.fader,
                self.press,
                self.release,
                self.age_name,
                self.age,
                None,
                self.append,
            )
        )
        self.hint = label("", wrap=True)
        layout.addWidget(self.hint)
        self.state = label("", wrap=True)
        layout.addWidget(self.state)
        self.table = Grid("When", "Source", "Command", "Outcome", "L / R dB")
        self.table.setAccessibleName("Virtual event timeline")
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.currentCellChanged.connect(self.describe)
        layout.addWidget(self.table, 1)
        self.details = label("", wrap=True)
        layout.addWidget(self.details)
        self.undo = button("Undo last", self.remove)
        self.reset = button("Clear", self.clear)
        self.play = button("Replay", self.replay)
        layout.addLayout(row(self.undo, self.reset, self.play, None, button("Close", self.accept)))
        self.choose_source()
        self.replay()

    def choose_source(self):
        source = self.source.currentText()
        self.control.blockSignals(True)
        self.control.clear()
        for key in ACTIONS_BY_SOURCE[source]:
            self.control.addItem(title(source, key), key)
        self.control.blockSignals(False)
        self.control.setToolTip(self.control.currentText())
        self.choose_action()

    def choose_action(self):
        source = self.source.currentText()
        midi = source == MIDI
        key = self.control.currentData()
        for item in (self.value, self.value_name):
            item.setVisible(midi)
        for item in (self.press, self.release):
            item.setVisible(midi and key not in ("dial", "fader"))
        self.dial.setVisible(midi and key == "dial")
        self.fader.setVisible(midi and key == "fader")
        self.age_name.setVisible(source in (OSC, HA))
        self.age.setVisible(source in (OSC, HA))
        if midi:
            hint = {
                "dial": "1 raises and 127 lowers by half a dB. Other codes are ignored.",
                "fader": "Each event moves at most one half-step toward the virtual target.",
            }.get(key, "Press and Release add separate events. Held notes act only once.")
        elif source in (OSC, HA):
            hint = "Commands expire at 500 ms. Select a row to inspect the simulated message."
        else:
            hint = "Presets keep mute unchanged. Disconnect and Disarm block later events."
        self.hint.setText(hint)

    def load(self):
        name = self.scenarios.currentText()
        self.events = list(EXAMPLES[name])
        self.rules.setChecked(name == "Rule priority")
        self.replay()

    def add_note(self, value):
        self.value.setValue(value)
        self.add()

    def add(self):
        if len(self.events) >= MAX_EVENTS:
            return
        source = self.source.currentText()
        ms = (self.events[-1].ms if self.events else 0) + self.after.value()
        try:
            event = Event(
                ms,
                source,
                self.control.currentData(),
                self.value.value() if source == MIDI else 0,
                self.age.value() if source in (OSC, HA) else 0,
            )
        except ValueError:
            self.details.setText("Limit reached. Keep elapsed time within one hour.")
            return
        self.events.append(event)
        self.replay()

    def remove(self):
        if self.events:
            self.events.pop()
            self.replay()

    def clear(self):
        self.events.clear()
        self.replay()

    def replay(self):
        self.timeline = rehearse(self.events, rules=DEFAULT_RULES if self.rules.isChecked() else ())
        rows = [
            (
                i,
                f"{r.event.ms} ms",
                r.event.source,
                title(r.event.source, r.event.key),
                r.outcome,
                f"{r.left / 2:.1f} / {r.right / 2:.1f}",
            )
            for i, r in enumerate(self.timeline)
        ]
        self.table.update_rows(rows, len(rows) - 1)
        self.table.scrollToBottom()
        for widget in (self.undo, self.reset, self.play):
            widget.setEnabled(bool(rows))
        for widget in (self.append, self.press, self.release):
            widget.setEnabled(len(rows) < MAX_EVENTS)
        count = len({r.event.ms for r in self.timeline if r.conflict})
        self.state.setText(
            f"{len(rows)} / {MAX_EVENTS} events · {count} conflicts · "
            + (self.summary(self.timeline[-1]) if rows else "Ready")
        )
        self.describe()

    @staticmethod
    def summary(result):
        mute = "Muted" if result.muted else "Unmuted"
        dim = "Dim on" if result.dimmed else "Dim off"
        return f"{result.left / 2:+.1f} / {result.right / 2:+.1f} dB · {mute} · {dim}"

    def describe(self):
        index = self.table.currentRow()
        if 0 <= index < len(self.timeline):
            item = self.timeline[index]
            self.details.setText(
                f"{item.event.inspect()} · age {item.event.age} ms\n{item.outcome} · {self.summary(item)}"
            )
        else:
            self.details.setText("Add an event or load an example. Select a row to see details.")
