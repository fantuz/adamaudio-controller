"""Multi-room routing editor for offline Studio rehearsals."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHeaderView, QSpinBox, QVBoxLayout

from .autorehearsal import HA, MIDI, OSC, Event, title
from .desktopcontrols import ChoiceBox
from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, save_text, table
from .roomroutes import COMMANDS, HEADERS, MAX_ROUTES, STATE_HEADERS, Route, destinations, preview


class RoutingDialog(QDialog):
    def __init__(self, studio, target, parent=None):
        super().__init__(parent)
        self.studio = studio
        self.baseline = studio.document()
        self.setWindowTitle("Rehearse room routes  ·  ADAM Controller")
        fit_dialog(self, 930, 650)
        layout = QVBoxLayout(self)
        layout.addLayout(row(label("Room routes", "heading"), None, label("SIMULATION", "kicker")))
        layout.addWidget(
            label(
                "Try MIDI taps, OSC and Home Assistant on a copy. "
                "Zero delay puts events at the same time. A conflict skips the entire lower-priority route.",
                wrap=True,
            )
        )
        self.target = ChoiceBox("Room, group or pair")
        self.target.setMinimumContentsLength(16)
        self.target.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        for key, text in destinations(studio):
            self.target.addItem(text, key)
        self.target.setPlaceholderText("Choose a target")
        self.target.setCurrentIndex(self.target.findData(target) if target else -1)
        self.target.currentIndexChanged.connect(self.describe)
        self.description = label("", wrap=True)
        self.description.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addLayout(row(label("Target"), self.target, None, button("Example", self.example)))
        layout.addWidget(self.description)
        self.source = ChoiceBox("Integration input")
        self.source.addItems(COMMANDS.keys())
        self.source.currentTextChanged.connect(self.commands)
        self.action = ChoiceBox("Simulated integration command")
        self.delay, self.age = QSpinBox(), QSpinBox()
        for field, name in (
            (self.delay, "Delay since last event in ms"),
            (self.age, "Queue age in ms"),
        ):
            field.setRange(0, 5000)
            field.setButtonSymbols(QSpinBox.PlusMinus)
            field.setStyleSheet("""
                QSpinBox { background:#262d37; color:#edf2f9; border:1px solid #475468;
                    border-radius:6px; padding:5px; min-height:19px; }
                QSpinBox:focus { border-color:#a5d9ff; }
                QSpinBox:disabled { color:#a8b5c6; }
                QSpinBox QLineEdit { background:transparent; border:0; padding:0; }
            """)
            field.setSuffix(" ms")
            field.setAccessibleName(name)
        self.delay.setValue(250)
        self.add = button("Add", self.append, "primary")
        layout.addLayout(
            row(
                self.source,
                self.action,
                None,
                label("After"),
                self.delay,
                label("Age"),
                self.age,
                self.add,
            )
        )
        self.events = self.grid(HEADERS, "Integration timeline")
        self.states = self.grid(STATE_HEADERS, "Starting and ending levels per simulated pair")
        layout.addWidget(self.events, 1)
        layout.addWidget(self.states, 1)
        self.notice = label("", wrap=True)
        self.undo = button("Undo last", lambda: self.run(self.routes[:-1]))
        self.export = button("Export CSV…", self.save)
        layout.addWidget(self.notice)
        layout.addLayout(
            row(
                self.undo,
                button("Clear", lambda: self.run(())),
                button("Replay", lambda: self.run(self.routes)),
                None,
                self.export,
                button("Close", self.reject),
            )
        )
        self.commands()
        self.routes = ()
        self.run(())

    def grid(self, headers, name):
        view = table(headers)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        view.horizontalHeader().setStretchLastSection(True)
        view.setAccessibleName(name)
        return view

    def commands(self):
        source = self.source.currentText()
        self.action.clear()
        for key in COMMANDS[source]:
            self.action.addItem(title(source, key), key)
        self.age.setEnabled(source != MIDI)

    def describe(self):
        self.description.setText(
            self.target.currentText() or "Select a room, pair or group to add a command."
        )
        self.add.setEnabled(
            self.report is not None
            and self.target.currentIndex() >= 0
            and len(self.routes) < MAX_ROUTES
        )

    def example(self):
        rooms = self.baseline["rooms"]
        main, other = rooms[0]["id"], rooms[-1]["id"]
        self.run(
            (
                Route(main, Event(0, MIDI, "down", value=127)),
                Route(main, Event(0, HA, "mute")),
                Route(other, Event(250, OSC, "step_down")),
                Route(main, Event(500, HA, "unmute", age=500)),
            )
        )

    def append(self):
        if self.target.currentIndex() < 0:
            return
        when = self.routes[-1].event.ms if self.routes else 0
        source = self.source.currentText()
        event = Event(
            when + self.delay.value(),
            source,
            self.action.currentData(),
            value=127 if source == MIDI else 0,
            age=0 if source == MIDI else self.age.value(),
        )
        self.run((*self.routes, Route(self.target.currentData(), event)))

    def run(self, routes):
        try:
            self.report = preview(self.baseline, self.studio, routes)
        except ValueError as exc:
            self.report = None
            self.export.setEnabled(False)
            self.add.setEnabled(False)
            populate(self.events, ())
            populate(self.states, ())
            self.notice.setText(str(exc))
            return
        self.routes = routes
        populate(self.events, self.report.events)
        self.events.scrollToBottom()
        populate(self.states, self.report.pairs)
        self.undo.setEnabled(bool(routes))
        self.describe()
        self.export.setEnabled(bool(routes))
        self.notice.setText(
            f"{len(routes)} / {MAX_ROUTES} events · Pair numbers are room.pair · "
            "Studio unchanged · No external commands"
        )

    def save(self):
        self.run(self.routes)
        if self.report and self.routes:
            save_text(self, "studio-routes.csv", self.report.csv(), self.notice)
