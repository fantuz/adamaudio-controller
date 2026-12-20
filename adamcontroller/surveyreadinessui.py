"""Session-only survey preflight. No output or microphone commands."""

from time import monotonic

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QHeaderView, QVBoxLayout, QWidget

from . import pairreview
from . import surveyreadiness as readiness
from .dialogs import button, label, row
from .reviewui import populate, table


class CalibrationReadiness(QWidget):
    conditions = Signal(bool)

    def __init__(self, dialog, owner):
        super().__init__()
        self.dialog = dialog
        self.owner = owner
        self.stage = None
        self.started = self.latest = None
        self.expected = None
        self.binding = self.before = self.after = None
        layout = QVBoxLayout(self)
        layout.addLayout(
            row(
                label("Calibration readiness", "heading"),
                None,
                button("Clear readings", self.reset),
            )
        )
        layout.addWidget(
            label(
                "Compare private readings at each stage. Confirm physical LEVEL knobs, microphone, "
                "interface gain, orientation and routing separately. No audio or settings changes.",
                wrap=True,
            )
        )
        self.first = button("Read Before", lambda: self.read("Before"))
        self.second = button("Read After", lambda: self.read("After"))
        self.load = button("Open Before…", self.import_before)
        self.load.setToolTip("First read After, then choose a private Snapshot & recovery file.")
        layout.addLayout(row(self.first, self.second, self.load, None))
        self.origin = label("", wrap=True)
        self.origin.setAccessibleName("Snapshot sources")
        layout.addWidget(self.origin)
        self.age = label(
            "Historical readings only. The last monitor check is over a minute old. Refresh at the next stage.",
            wrap=True,
        )
        self.age.setStyleSheet("color:#ffc57a")
        self.age.hide()
        layout.addWidget(self.age)
        self.status = label("", wrap=True)
        self.status.setAccessibleName("Monitor settings comparison")
        layout.addWidget(self.status)
        self.grid = table(("Result", "Monitor", "Setting", "Before", "After"))
        self.grid.setAccessibleName("Per-monitor differences")
        self.grid.setMinimumHeight(158)
        self.grid.verticalScrollBar().setStyleSheet("""
            QScrollBar:vertical { background:#171d26; width:13px; }
            QScrollBar::handle:vertical { background:#62788d; min-height:24px; border-radius:6px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
        """)
        head = self.grid.horizontalHeader()
        head.setStyleSheet("QHeaderView {background:#26313e; color:#c1ccdb;}")
        head.setSectionResizeMode(QHeaderView.ResizeToContents)
        head.setStretchLastSection(True)
        layout.addWidget(self.grid, 1)
        layout.addWidget(label("SURVEY EVIDENCE", "kicker"))
        self.measurements = label("", wrap=True)
        self.link = label("", wrap=True)
        layout.addWidget(self.measurements)
        layout.addWidget(self.link)
        if self.dialog.demo_enabled:
            self.try_faults = button("Rehearse faults", self.rehearse)
            self.synthetic = label("Demo · In-memory checks only. No takes added.", wrap=True)
            layout.addLayout(row(self.try_faults, self.synthetic))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_link)
        self.timer.setInterval(800)
        self.dialog.finished.connect(self.detach)
        self.render()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_link()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh_link(self):
        text = readiness.phone_hint(self.dialog.phone.server)
        if self.link.text() != text:
            self.link.setText(text)
        self.age.setVisible(self.latest is not None and monotonic() >= self.latest + 60)

    def update_evidence(self):
        self.measurements.setText(
            readiness.measurement_hint(self.dialog.review.report, self.dialog.task())
        )
        self.refresh_link()

    def rehearse(self):
        self.synthetic.setText("Demo · Checking the reference and four simulated faults…")
        self.dialog._analyze(readiness.rehearse)

    def reset(self):
        if self.stage:
            return
        self.binding = self.before = self.after = None
        self.latest = None
        self.age.hide()
        self.render()

    def render(self):
        rows, note = readiness.compare(self.binding, self.before, self.after)
        connected = bool(getattr(self.owner, "pair", None))
        self.first.setEnabled(connected and self.before is None and self.after is None)
        self.second.setEnabled(connected)
        self.load.setEnabled(self.after is not None and self.before is None)
        if self.binding:
            times = [
                title + " " + doc["created"][:19].replace("T", " ") + " UTC"
                for title, doc in (("Before", self.before), ("After", self.after))
                if doc
            ]
            self.origin.setText(f"{self.binding.scope} snapshots · " + " · ".join(times))
        else:
            self.origin.setText(
                "Read Before first, or read After and open a private Before snapshot."
                if connected
                else "Offline · Connect read-only before opening the survey to compare monitors."
            )
        self.status.setText(note)
        changed = any(r[0] == "Changed" for r in rows)
        self.dialog.condition_warning.setVisible(changed)
        self.conditions.emit(changed)
        populate(
            self.grid,
            rows,
            {"Changed": "#ffb395", "Unknown": "#f8c76f", "Check": "#f8c76f", "Matched": "#79ebc8"},
        )
        self.grid.scrollToTop()
        self.grid.setVisible(bool(rows))

    def import_before(self):
        if not self.after or self.before or self.stage:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a private Before snapshot", "", "Private snapshot (*.json)"
        )
        if path:
            try:
                doc = self.binding.load(path)
                readiness.compare(self.binding, doc, self.after)
            except (OSError, ValueError):
                self.status.setText("Cannot compare. Check snapshot date, assignment and file.")
                return
            self.before = doc
            self.render()

    def read(self, stage):
        owner = self.owner
        if self.stage or self.dialog.job or self.dialog.player.active:
            return
        if stage == "Before" and (self.before or self.after):
            return
        if not getattr(owner, "pair", None) or owner.busy or owner.pair_review:
            self.status.setText("Reconnect or wait until the controller is idle.")
            return
        if owner.live and (owner.enabled or owner.pending):
            self.status.setText("Close the survey and lock editing before reading live monitors.")
            return
        scope = "Demo" if not owner.live else "Lab" if getattr(owner, "loopback", False) else "Live"
        self.expected = pairreview.Binding.from_channels(scope, owner.sides, owner.pair)
        # The modal dialog keeps the assignment fixed. Reuse the controller's
        # serialized, identity-checked snapshot operation and result callback.
        self.stage = stage
        self.started = monotonic()
        self.latest = None
        owner.pair_review = self
        self.after = None
        self.render()
        self.dialog._refresh()
        self.status.setText("Checking each monitor against the connected identities…")
        if not owner.dispatch("pair_review"):
            self.detach()
            self.dialog._refresh()
            self.status.setText("Read unavailable. Wait for the controller and try again.")

    def detach(self):
        if getattr(self.owner, "pair_review", None) is self:
            self.owner.pair_review = None
        self.stage = None
        self.expected = self.started = None

    def results(self, result):
        if not self.stage or result.action != "pair_review":
            return
        stage, expected, started = self.stage, self.expected, self.started
        self.detach()
        if monotonic() >= started + 60:
            self.status.setText("Late reading discarded. Check the connection and read again.")
            self.dialog._refresh()
            return
        review = result.review
        try:
            if (
                result.error
                or not review
                or review.errors
                or result.live != self.owner.live
                or not result.channels
                or review.store.binding != expected
                or review.store.binding.slots != tuple(self.owner.sides)
                or (self.binding and review.store.binding != self.binding)
            ):
                raise ValueError
            binding = review.store.binding
            doc = binding.snapshot(review.readings, review.created, [""] * len(binding.slots))
            readiness.compare(binding, self.before, doc)
        except ValueError:
            self.status.setText(
                "Incomplete or changed assignment. Reconnect and verify each monitor."
            )
        else:
            self.latest = started
            self.binding = binding
            if stage == "Before":
                self.before = doc
            else:
                self.after = doc
            self.render()
        self.dialog._refresh()
