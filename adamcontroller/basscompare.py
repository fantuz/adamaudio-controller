"""Compare the same virtual layout with saved alternatives, without touching devices."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QLineEdit, QVBoxLayout, QWidget

from . import bassio
from .art import GOLD, MINT
from .bass import response
from .bassopt import PRIORITIES
from .bassplots import FrequencyPlot
from .dialogs import button, label, row
from .reviewui import populate, table


class CompareTab(QWidget):
    def __init__(self, parent, get_workspace, changed):
        super().__init__(parent)
        self.workspace = get_workspace
        self.changed = changed
        self.records = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 3, 4, 3)
        layout.setSpacing(5)
        self.name = QLineEdit()
        self.name.setObjectName("planName")
        self.name.setMaxLength(40)
        self.name.setAccessibleName("Comparison name")
        self.name.setPlaceholderText("Name this layout")
        self.name.returnPressed.connect(self.pin)
        self.add = button("Pin layout", self.pin, "primary")
        self.use = button("Recall", lambda: self.update_plan("recall"))
        self.remove = button("Remove", lambda: self.update_plan("remove"))
        self.export_button = button("Export…", self.export)
        layout.addLayout(row(self.name, self.add, self.use, self.remove, None, self.export_button))
        self.priority = QComboBox()
        self.priority.setAccessibleName("Comparison priority")
        self.priority.addItems(PRIORITIES)
        self.priority.setCurrentIndex(1)
        self.priority.currentIndexChanged.connect(self.refresh)
        self.match = QCheckBox("Match plot levels")
        self.match.setChecked(True)
        self.match.toggled.connect(self.select)
        layout.addLayout(row(label("RANK BY", "kicker"), self.priority, None, self.match))
        self.grid = table(
            ["Layout", "System", "Score ↓", "Mean", "Worst", "Spread", "Loss", "Peak +"]
        )
        self.grid.setAccessibleName("Bass layouts ranked by score. Lower is better.")
        self.grid.setMinimumHeight(104)
        self.grid.setMaximumHeight(165)
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid)
        self.readout = label("", wrap=True)
        layout.addWidget(self.readout)
        self.plot = FrequencyPlot("Main seat response, current and selected layout")
        layout.addWidget(self.plot, 1)
        self.status = label(
            "Pin up to eight layouts. Scores use five seats. Export includes all layouts.",
            wrap=True,
        )
        layout.addWidget(self.status)

    def selected(self):
        i = self.grid.currentRow()
        return self.records[i] if 0 <= i < len(self.records) else None

    def pin(self):
        try:
            name = self.name.text().strip()
            self.workspace().pin(name)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.name.clear()
        self.changed()
        self.refresh(prefer=name)
        self.status.setText("Layout pinned. Save as… keeps your layouts and comparisons together.")

    def update_plan(self, action):
        item = self.selected()
        if item and item[0] != bassio.CURRENT:
            ws = self.workspace()
            if action == "recall":
                ws.recall(item[0])
            else:
                ws.remove(item[0])
            self.changed()
            self.refresh()
            self.status.setText("Updated the draft. Undo restores the previous workspace.")

    def refresh(self, *_, prefer=None):
        choice = self.selected()
        if not prefer and choice:
            prefer = choice[0]
        ws = self.workspace()
        self.records = bassio.comparison(ws, self.priority.currentText())
        rows = []
        index = 0
        for i, (name, plan, m, _) in enumerate(self.records):
            if name == prefer:
                index = i
            peak = response(plan).headroom
            cells = (
                [f"{v:.2f}" for v in (m.value, m.mean, m.worst, m.spread, m.loss)]
                if m
                else ["—"] * 5
            )
            rows.append([name, f"2.{len(plan.subs)}", *cells, f"{peak:.2f}"])
        with QSignalBlocker(self.grid):
            populate(self.grid, rows, {bassio.CURRENT: MINT})
            self.grid.setCurrentCell(index, 0)
        self.add.setEnabled(len(ws.plans) < bassio.LIMIT)
        self.select()

    def select(self, *_):
        item = self.selected()
        pinned = bool(item and item[0] != bassio.CURRENT)
        self.use.setEnabled(pinned)
        self.remove.setEnabled(pinned)
        if not item:
            return
        current = next(r for r in self.records if r[0] == bassio.CURRENT)
        rows = [current, item] if pinned else [current]
        matched = self.match.isChecked() and all(r[2] for r in rows)
        traces = []
        notices = []
        for (name, plan, m, reason), color in zip(rows, (MINT, GOLD)):
            result = response(plan)
            delta = m.offset if matched else 0.0
            traces.append(
                (name + (f"  {delta:+.1f} dB" if matched else ""), result.db + delta, color)
            )
            if reason:
                notices.append(f"{name} · {reason}")
        self.plot.display(result.hz, traces, bounds=(-24, 12))
        if notices:
            text = "Raw levels. " + " ".join(notices)
        elif pinned:
            diff = item[2].value - current[2].value
            worst = item[2].worst - current[2].worst
            text = f"{item[0]} vs Current   ·   Score {diff:+.2f}   ·   Worst seat {worst:+.2f} dB   ·   Lower is better."
        else:
            text = "Choose a pinned row to compare. Peak + is the seat peak above reference in dB before level matching."
        self.readout.setText(text)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export all layouts",
            "bass.html",
            "HTML report (*.html);;Response CSV (*.csv);;Workspace (*.json)",
        )
        if path:
            try:
                bassio.export(path, self.workspace(), self.priority.currentText())
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))
            else:
                self.status.setText(
                    "Exported all layouts. Only the simulated layouts are included."
                )
