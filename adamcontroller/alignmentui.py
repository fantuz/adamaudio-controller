"""Interactive subwoofer search. Changes only the room sketch on acceptance."""

from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QVBoxLayout

from .alignment import baseline, finalists, listening_points, locations, rank_location
from .dialogs import button, label, row
from .placementui import Diagram
from .reviewui import fit_dialog, populate, summary, table


class AlignmentDialog(QDialog):
    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Subwoofer alignment  ·  Room planner")
        fit_dialog(self, 880, 650)
        self.plan = plan
        self.choice = None
        self.results = []
        layout = QVBoxLayout(self)
        self.move = QCheckBox("Compare front positions")
        self.move.setChecked(True)
        self.span = QDoubleSpinBox()
        self.span.setAccessibleName("Additional listening points to each side in metres")
        self.span.setRange(0, 1)
        self.span.setSingleStep(0.05)
        self.span.setValue(0.2)
        self.span.setSuffix(" m")
        self.seat = QComboBox()
        self.seat.setAccessibleName("Plot listening point")
        layout.addLayout(
            row(
                label("Simulated alignment", "heading"),
                None,
                self.move,
                label("Seat ±"),
                self.span,
                self.seat,
            )
        )
        self.title = summary()
        layout.addWidget(self.title)
        self.map = Diagram()
        layout.addWidget(self.map, 1)
        self.grid = table(
            [
                "Rank",
                "X / Y · m",
                "LR4 · Hz",
                "Gain · dB",
                "Delay · ms",
                "Polarity",
                "Score · dB",
                "Worst · dB",
            ]
        )
        self.grid.setMinimumHeight(112)
        layout.addWidget(self.grid, 1)
        self.note = label("", wrap=True)
        layout.addWidget(self.note)
        self.use = button("Use in planner", self.accept, "primary")
        layout.addLayout(
            row(
                label("Lower is better   ·   30–160 Hz   ·   Simulation only"),
                None,
                button("Cancel", self.reject),
                self.use,
            )
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.finished.connect(self.timer.stop)
        self.grid.currentCellChanged.connect(self.preview)
        self.seat.currentIndexChanged.connect(self.preview)
        self.move.toggled.connect(self.search)
        self.span.valueChanged.connect(self.search)
        self.search()

    def search(self):
        self.timer.stop()
        self.results = []
        self.choice = None
        self.grid.setRowCount(0)
        self.use.setEnabled(False)
        self.map.plan = self.map.reference = None
        self.map.update()
        self.seat.clear()
        self.note.clear()
        try:
            self.points = listening_points(self.plan, self.span.value())
        except ValueError as exc:
            self.title.setText(str(exc))
            self.note.setText("Reduce the offset or choose 0 m for the main seat only.")
            return
        self.seat.addItems(["Main seat", "Left", "Right"][: len(self.points)])
        self.original = baseline(self.points)
        self.todo = list(locations(self.plan, self.move.isChecked()))
        self.groups = []
        self.title.setText("Comparing crossover, polarity, gain and delay…")
        self.timer.start(5)

    def advance(self):
        self.groups.append(rank_location(self.points, self.todo.pop(0)))
        if self.todo:
            return
        self.timer.stop()
        self.results = finalists(self.groups)
        rows = []
        for i, candidate in enumerate(self.results, 1):
            p = candidate.plan
            rows.append(
                [
                    i,
                    f"{p.sub_x:g} / {p.sub_y:g}",
                    f"{p.crossover:g}",
                    f"{p.sub_gain:+g}",
                    f"{p.delay:g}",
                    "Inverted" if p.invert else "Normal",
                    f"{candidate.score:.2f}",
                    f"{max(candidate.errors):.2f}",
                ]
            )
        populate(self.grid, rows)
        self.grid.setCurrentCell(0, 0)

    def preview(self):
        index = self.grid.currentRow()
        seat = self.seat.currentIndex()
        if not 0 <= index < len(self.results) or seat < 0:
            return
        candidate = self.results[index]
        self.choice = candidate.plan
        self.map.plan = replace(self.choice, seat_x=self.points[seat].seat_x)
        self.map.reference = self.points[seat]
        self.map.update()
        self.title.setText(
            f"Score   {self.original.score:.2f} → {candidate.score:.2f} dB     ·     Selected seat RMS   {self.original.errors[seat]:.2f} → {candidate.errors[seat]:.2f} dB"
        )
        changes = [
            name
            for name, before, after in zip(
                ("Main seat", "Left", "Right"), self.original.errors, candidate.errors
            )
            if after > before + 0.005
        ]
        self.note.setText(
            (
                "Higher error at " + ", ".join(changes) + ". "
                if changes
                else "No seat worsens by more than 0.005 dB. "
            )
            + "Score averages the mean and worst seat RMS error against the direct pair. The previous plan becomes the reference."
        )
        self.use.setEnabled(True)
