"""Cancellable, bounded five-seat search. A preview never edits a layout."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QProgressBar, QVBoxLayout, QWidget

from . import bass, bassopt
from .alignment import BAND
from .art import GOLD, MINT
from .bassplots import FrequencyPlot
from .dialogs import button, label, row
from .reviewui import populate, summary, table


class _Signals(QObject):
    progress = Signal(int)
    done = Signal(object)


class _Search(QRunnable):
    def __init__(self, layout, priority, move):
        super().__init__()
        self.signals = _Signals()
        self.stopped = Event()
        self.args = layout, priority, move

    def run(self):
        try:
            result = bassopt.optimise(
                *self.args, cancel=self.stopped.is_set, progress=self.signals.progress.emit
            )
        except ValueError as error:
            result = str(error)
        except Exception:
            result = "Search failed. Check the room and try again."
        self.signals.done.emit(result)


def _describe(layout):
    if layout.subs:
        descriptions = []
        for name, s in zip("AB", layout.subs):
            polarity = "inverted" if s.invert else "normal"
            descriptions.append(
                f"{name} at {s.x:g}, {s.y:g} m   ·   {s.gain:+g} dB, {s.delay:g} ms, {polarity}"
            )
        return "     /     ".join(descriptions)
    r = layout.room
    return f"Seat at {r.seat_x:g}, {r.seat_y:g} m   ·   Side gaps {r.left:g} and {r.right:g} m   ·   Front gap {r.front:g} m"


class SearchTab(QWidget):
    def __init__(self, apply, busy, notice):
        super().__init__()
        self.apply = apply
        self.busy = busy
        self.notice = notice
        self.pool = QThreadPool(self)
        self.job = None
        self.plan = None
        self.choices = ()
        body = QVBoxLayout(self)
        body.setContentsMargins(1, 5, 7, 4)
        self.priority = QComboBox()
        self.priority.addItems(bassopt.PRIORITIES)
        self.priority.setCurrentIndex(1)
        self.priority.setAccessibleName("Optimisation priority")
        self.move = QCheckBox("Try new positions")
        self.move.setChecked(True)
        self.priority.currentIndexChanged.connect(self._reset)
        self.move.toggled.connect(self._reset)
        self.run_button = button("Find layouts", self.start, "primary")
        self.cancel_button = button("Cancel", self.cancel)
        self.cancel_button.setEnabled(False)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setMinimumWidth(95)
        self.progress.setAccessibleName("Search progress")
        self.progress.setStyleSheet("""
            QProgressBar {background:#29313e; border:0; border-radius:4px; text-align:center;}
            QProgressBar::chunk {background:#216054; border-radius:4px;}
        """)
        body.addLayout(
            row(self.priority, self.move, self.progress, self.run_button, self.cancel_button)
        )
        self.head = summary()
        body.addWidget(self.head)
        self.grid = table(
            ["Rank", "HP / LP · Hz", "Score", "Mean", "Worst", "Spread", "Loss", "Match · dB"]
        )
        self.grid.setMinimumHeight(105)
        self.grid.setMaximumHeight(176)
        self.grid.setAccessibleName("Predicted layouts, lower score is better")
        body.addWidget(self.grid, 1)
        self.grid.currentCellChanged.connect(self._preview)
        self.details = label("", "", wrap=True)
        body.addWidget(self.details)
        self.plot = FrequencyPlot("Level-matched current and proposed responses")
        body.addWidget(self.plot, 2)
        self.seat = QComboBox()
        self.seat.addItems(bassopt.SEATS)
        self.seat.setAccessibleName("Compare listening point")
        self.seat.currentIndexChanged.connect(self._preview)
        self.info = label("", wrap=True)
        self.use = button("Use in layout", self.accept)
        footer = row(self.seat, self.info, self.use)
        footer.setStretch(1, 1)
        body.addLayout(footer)

    def configure(self, layout):
        if self.plan != layout:
            self.plan = layout
            self._reset()

    def _reset(self):
        self.choices = ()
        self.grid.setRowCount(0)
        self.progress.setValue(0)
        self.seat.setEnabled(False)
        self.use.setEnabled(False)
        self.plot.traces = []
        self.plot.update()
        self.info.setText(
            "30–160 Hz   ·   Five seats   ·   One level adjustment per layout. A lower score is better."
        )
        self.details.setText(
            "Compare the reference seat and four points 20 cm left, right, forward and back."
        )
        self.run_button.setEnabled(True)
        if not self.plan:
            return
        try:
            self.before = bassopt.score(self.plan, self.priority.currentText())
        except ValueError as error:
            self.head.setText(str(error))
            self.run_button.setEnabled(False)
            return
        action = (
            "Search gain, delay, polarity and crossover settings."
            if self.plan.subs
            else "Try new positions to compare seat and speaker placement."
        )
        self.head.setText(f"Current score {self.before.value:.2f}   ·   {action}")
        data = bass.response(self.plan, BAND)
        self.plot.display(
            BAND,
            [("Current seat · level matched", data.db + self.before.offset, GOLD)],
            bounds=(-36, 24),
        )

    def start(self):
        if self.job or not self.run_button.isEnabled():
            return
        self._reset()
        self.busy(True)
        self.run_button.setEnabled(False)
        self.priority.setEnabled(False)
        self.move.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.head.setText("Searching five listening points…")
        self.job = _Search(self.plan, self.priority.currentText(), self.move.isChecked())
        self.job.signals.progress.connect(self.progress.setValue, Qt.QueuedConnection)
        self.job.signals.done.connect(self._finish, Qt.QueuedConnection)
        self.pool.start(self.job)

    def cancel(self):
        if self.job:
            self.job.stopped.set()
            self.head.setText("Stopping…")
            self.cancel_button.setEnabled(False)

    @Slot(object)
    def _finish(self, result):
        cancelled = self.job.stopped.is_set()
        self.job = None
        self.busy(False)
        self.priority.setEnabled(True)
        self.move.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self._reset()
        if cancelled or not result:
            self.notice("Search cancelled. The layout has not changed.")
            return
        if isinstance(result, str):
            self.notice(result)
            return
        self.choices = result
        self.seat.setEnabled(True)
        self.progress.setValue(100)
        rows = []
        for rank, c in enumerate(self.choices, 1):
            layout = c.layout
            cuts = f"{layout.hp_hz:g} / {layout.lp_hz:g}" if layout.subs else "—"
            rows.append(
                (
                    str(rank) if layout != self.plan else f"{rank} · now",
                    cuts,
                    f"{c.value:.2f}",
                    f"{c.mean:.2f}",
                    f"{c.worst:.2f}",
                    f"{c.spread:.2f}",
                    f"{c.loss:.2f}",
                    f"{c.offset:+.2f}",
                )
            )
        with QSignalBlocker(self.grid):
            populate(self.grid, rows)
            self.grid.setCurrentCell(0, 0)
        self._preview()
        self.notice(
            "Lower is better. Compare each seat and inspect the trade-offs before using a layout."
        )
        self.grid.setFocus()

    def _preview(self):
        index = self.grid.currentRow()
        if self.job or not 0 <= index < len(self.choices):
            return
        selected = self.choices[index]
        seat = self.seat.currentIndex()
        self.use.setEnabled(selected.layout != self.plan)
        traces = []
        for title, item, color in (("Current", self.before, GOLD), ("Selected", selected, MINT)):
            xyz = bassopt.points(item.layout)[seat]
            result = bass.response(item.layout, BAND, seat=xyz)
            traces.append(
                (f"{title}   ·   {item.rms[seat]:.2f} dB RMS", result.db + item.offset, color)
            )
        self.plot.display(BAND, traces, bounds=(-36, 24))
        self.head.setText(
            f"Score {self.before.value:.2f} → {selected.value:.2f}   ·   "
            f"Worst seat {self.before.worst:.2f} → {selected.worst:.2f} dB RMS   ·   30–160 Hz"
        )
        self.details.setText(_describe(selected.layout))
        values = bassopt.sensitivity(selected.layout, self.priority.currentText())
        note = "No feasible perturbation."
        if values:
            key = max(values, key=values.get)
            note = f"Highest nearby score {values[key]:.2f} ({key})."
        worse = sum(a > b + 0.005 for a, b in zip(selected.rms, self.before.rms))
        self.info.setText(
            f"{worse} of 5 points worsen by over 0.005 dB RMS. {note} Level matched for display only."
        )

    def accept(self):
        index = self.grid.currentRow()
        if self.job is None and 0 <= index < len(self.choices):
            self.apply(self.choices[index].layout)
