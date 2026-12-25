"""Detached room comparison with no audio, networking or hardware references."""

import csv
from io import StringIO

import numpy as np
from PySide6.QtWidgets import QDialog, QFileDialog, QHeaderView, QTabWidget, QVBoxLayout, QWidget

from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, save_text, summary, table
from .roomreview import decay_fits, decay_rows, rank_mains, session_rows
from .roomsession import read_session

POSITION = (
    "Layout",
    "Front m",
    "L / R gaps m",
    "Angle °",
    "Skew ms",
    "Seat dB",
    "Left dB",
    "Right dB",
    "Worst dB",
)
DECAY = ("Take", "Fit", "Estimate ms", "R²", "Screen")


class RoomReview(QDialog):
    def __init__(self, parent, plan, demo):
        super().__init__(parent)
        self.setWindowTitle("Room review  ·  ADAM Controller")
        self.choice = None
        fit_dialog(self, 910, 580)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Room review")
        layout.addWidget(self.tabs)
        main, tail = QWidget(), QWidget()
        self.tabs.addTab(main, "Main speaker placement")
        self.tabs.addTab(tail, "Decay estimates")
        first, second = QVBoxLayout(main), QVBoxLayout(tail)
        first.addWidget(
            label(
                "Simulation · Compare the current sketch with small symmetric changes to spacing "
                "and front gap. Lower spread means a smoother prediction at 40–200 Hz.",
                wrap=True,
            )
        )
        self.positions = self._grid(POSITION, "Predicted variation at three seats")
        first.addWidget(self.positions)
        self.assessment = summary()
        first.addWidget(self.assessment)
        self.use = button("Preview in planner", self.choose, "primary")
        self.use.setEnabled(False)
        first.addLayout(
            row(
                label(
                    "Seat and ±20 cm across · Preview pins the original sketch. Check physical clearance separately.",
                    wrap=True,
                ),
                None,
                self.use,
            )
        )
        self.positions.currentCellChanged.connect(self.selection)
        self.candidates = ()
        self.layouts = []
        try:
            if plan is None:
                raise ValueError("Enter a valid sketch first or open Decay estimates.")
            self.candidates = rank_mains(plan)
        except ValueError as exc:
            self.assessment.setText(str(exc))
        for i, c in enumerate(self.candidates):
            self.layouts.append(
                (
                    "Current" if not i else f"Option {i}",
                    f"{c.plan.front:.2f}",
                    f"{c.plan.left:.2f} / {c.plan.right:.2f}",
                    f"{c.angle:.1f}",
                    f"{c.skew_ms:.2f}",
                    *(f"{v:.2f}" for v in (*c.spread, c.worst)),
                )
            )
        populate(self.positions, self.layouts)
        if self.candidates:
            self.positions.setCurrentCell(min(1, len(self.candidates) - 1), 0)
        self.origin = label("Open a saved room session to inspect every take.", wrap=True)
        self.example = button("Example", self.show_example)
        self.example.setVisible(demo)
        second.addLayout(
            row(button("Open session…", self.open_session), self.example, None, self.origin)
        )
        self.decay = self._grid(DECAY, "Decay fits and screening per take")
        second.addWidget(self.decay)
        self.readings = ()
        second.addWidget(
            label(
                "Broadband estimates from 500 ms of stored decay. EDT uses 0 to −10 dB, T20 uses "
                "−5 to −25 and T30 uses −5 to −35. Each extrapolates to 60 dB. A dash means the "
                "curve did not pass screening. Inspect warnings and repeat independently.",
                wrap=True,
            )
        )
        self.notice = label("", wrap=True)
        self.export = button("Export CSV…", self.save)
        layout.addLayout(row(self.notice, None, self.export, button("Close", self.reject)))
        self.tabs.currentChanged.connect(self.refresh)
        self.refresh()

    def _grid(self, headers, name):
        grid = table(headers)
        grid.setAccessibleName(name)
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        grid.horizontalHeader().setStretchLastSection(True)
        return grid

    def selection(self):
        i = self.positions.currentRow()
        self.use.setEnabled(i > 0)
        if i > 0:
            current, chosen = self.candidates[0], self.candidates[i]
            delta = chosen.worst - current.worst
            self.assessment.setText(
                f"Worst spread change {delta:+.2f} dB · "
                + ("Lower predicted variation" if delta < -0.01 else "No clear improvement")
            )
        elif self.candidates:
            self.assessment.setText(
                "Current layout · Choose an alternative to compare."
                if len(self.candidates) > 1
                else "No nearby alternatives meet the geometry limits."
            )

    def choose(self):
        i = self.positions.currentRow()
        if 0 < i < len(self.candidates):
            self.choice = self.candidates[i].plan
            self.accept()

    def open_session(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open session", "", "Room (*.adamroom *.json)")
        if not path:
            return
        try:
            session = read_session(path)
            readings = tuple(session_rows(session))
        except (OSError, ValueError):
            self.notice.setText("Could not open the session. Previous results kept.")
            return
        self.origin.setText("Simulated session" if session.simulated else "Saved measurements")
        self.readings = readings
        populate(self.decay, readings)
        self.refresh()

    def show_example(self):
        if self.example.isHidden():
            return
        self.origin.setText("Simulated · 420 ms")
        t = np.arange(501)
        self.readings = tuple(decay_rows("Linear decay", decay_fits(t, -60 * t / 420)))
        populate(self.decay, self.readings)
        self.refresh()

    def refresh(self):
        self.notice.clear()
        self.export.setEnabled(bool(self.readings if self.tabs.currentIndex() else self.layouts))

    def save(self):
        stream = StringIO()
        writer = csv.writer(stream)
        if self.tabs.currentIndex():
            writer.writerow([self.origin.text()])
            writer.writerow(DECAY)
            writer.writerows(self.readings)
        else:
            writer.writerow(["Simulated layout · 40–200 Hz · seats 20 cm apart"])
            writer.writerow(POSITION)
            writer.writerows(self.layouts)
        save_text(self, "room-review.csv", stream.getvalue(), self.notice)
