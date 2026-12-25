"""Visual and tabular views of anonymous diagnostic sessions."""

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QFileDialog, QHeaderView, QVBoxLayout, QWidget

from . import networkhistory as nh
from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, save_text, table


class Trend(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(84)
        self.values = ()
        self.setAccessibleName("Trend by session, values in the selected table row")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#171c24"))
        points = [x for x in self.values if isinstance(x, (float, int))]
        if not points:
            painter.setPen(QColor("#c4d4e8"))
            painter.drawText(12, 26, "Select a numeric row with available readings.")
            return
        peak = max(points) or 1
        previous = None
        for i, value in enumerate(self.values):
            x = 26 + i * (self.width() - 52) / max(1, len(self.values) - 1)
            painter.setPen(QColor("#c4d4e8"))
            painter.drawText(int(x - 5), self.height() - 6, str(i + 1))
            if value is None:
                previous = None
                continue
            y = 14 + (self.height() - 42) * (1 - value / peak)
            point = QPointF(x, y)
            painter.setPen(QPen(QColor("#68e4bd"), 2))
            if previous is not None:
                painter.drawLine(previous, point)
            painter.drawEllipse(point, 3, 3)
            previous = point


class History(QDialog):
    def __init__(self, parent, demo):
        super().__init__(parent)
        self.setWindowTitle("Network history  ·  ADAM Controller")
        fit_dialog(self, 910, 640)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Network history", "heading"))
        layout.addWidget(
            label(
                "Add sessions oldest first. Select one Network health and/or LAN details file "
                "per session. Check slot assignments and observation durations yourself.",
                wrap=True,
            )
        )
        self.undo = button("Undo last", lambda: self.set_history(self.history[:-1], self.simulated))
        self.example = button("Example", lambda: self.set_history(nh.rehearsal(), True))
        self.example.setVisible(demo)
        layout.addLayout(
            row(
                button("Add session…", self.load),
                self.undo,
                button("Clear", lambda: self.set_history(())),
                None,
                self.example,
            )
        )
        self.status = label("")
        layout.addWidget(self.status)
        self.grid = table(["Reading"])
        self.grid.setAccessibleName("Network readings by session")
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.grid.currentCellChanged.connect(self.refresh)
        layout.addWidget(self.grid, 2)
        self.title = label("", wrap=True)
        layout.addWidget(self.title)
        self.plot = Trend()
        layout.addWidget(self.plot, 1)
        layout.addWidget(
            label(
                "Gaps mean unavailable readings. Use at least 20 replies to judge the 95th percentile. "
                "Discovery and direct reads can refer to different monitors.",
                wrap=True,
            )
        )
        self.notice = label("", wrap=True)
        self.export = button("Export CSV…", self.save)
        layout.addLayout(row(self.notice, None, self.export, button("Close", self.reject)))
        self.set_history(())

    def load(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add one session", "", "JSON (*.json)")
        if paths:
            try:
                updated = nh.add_session(() if self.simulated else self.history, paths)
            except (ValueError, OSError):
                self.notice.setText("Import failed. Check report types, size, mode and limit.")
                return
            self.set_history(updated)

    def set_history(self, history, simulated=False):
        self.history, self.simulated = history, simulated and bool(history)
        mode = next((g[nh.HEALTH].scope for g in history if nh.HEALTH in g), "LAN details")
        prefix = "Example" if self.simulated else "Saved"
        self.status.setText(
            f"{prefix} · {len(history)} / {nh.LIMIT}" + (f" · {mode}" if history else "")
        )
        self.undo.setEnabled(bool(history))
        self.export.setEnabled(bool(history))
        self.notice.clear()
        current = self.grid.currentRow()
        self.grid.setColumnCount(len(history) + 1)
        self.grid.setHorizontalHeaderLabels(
            ["Reading", *(f"#{i + 1}" for i in range(len(history)))]
        )
        populate(self.grid, nh.rows(history) if history else ())
        if history:
            self.grid.setCurrentCell(current if current >= 0 else 1, len(history))
        self.refresh()

    def refresh(self):
        index = self.grid.currentRow()
        if index < 0:
            self.title.setText("Choose a row to chart its values.")
            self.plot.values = ()
        else:
            family, key = nh.METRICS[index]
            values = nh.series(self.history, family, key)
            self.plot.values = values
            numeric = [x for x in values if isinstance(x, (float, int))]
            self.title.setText(
                key + (f" · range {min(numeric):g} to {max(numeric):g}" if numeric else "")
            )
        self.plot.update()

    def save(self):
        save_text(
            self,
            "network-history.csv",
            nh.export(self.history, simulated=self.simulated),
            self.notice,
        )
