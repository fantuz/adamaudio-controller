"""Review a Studio version and open a verified, independent copy."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHeaderView,
    QPlainTextEdit,
    QVBoxLayout,
)

from .dialogs import button, label, row
from .reviewui import fit_dialog
from .studiorecovery import RETAIN, preview, version_time, versions
from .studiorooms import Grid, StudioDialog


class RecoveryDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Studio backups  ·  ADAM Controller")
        self.panel = RecoveryPanel(self, owner.path, owner.studio)


class RecoveryPanel:
    """May also run as the only view when the primary workspace cannot be read."""

    def __init__(self, owner, path, current):
        self.owner, self.current, self.path = owner, current, path
        self.plan = None
        self.destination = None
        fit_dialog(owner, 834, 544)
        layout = QVBoxLayout(owner)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.addLayout(row(label("Studio backups", "heading"), None, label("DEMO", "pill")))
        if current is None:
            layout.addWidget(
                label(
                    "The original Studio file is missing or damaged. It will stay untouched.",
                    wrap=True,
                )
            )
        layout.addWidget(
            label(
                f"Up to {RETAIN} previous versions. Review the changes, then recover into a new file. "
                "Services and schedules start off.",
                wrap=True,
            )
        )
        self.history = QComboBox()
        self.history.setStyleSheet("""
            QComboBox { combobox-popup:0; }
            QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
            QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
        """)
        self.history.setMaxVisibleItems(6)
        self.history.setAccessibleName("Studio version in UTC")
        self.history.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.history.setMinimumContentsLength(18)
        self.history.currentIndexChanged.connect(self.select)
        self.history.blockSignals(True)
        self.history.addItem("Choose a saved version…")
        error = ""
        try:
            for item in versions(path)[:RETAIN]:
                stamp = version_time(item)
                self.history.addItem(stamp.strftime("%Y-%m-%d  %H:%M:%S.%f UTC"), str(item))
        except (ValueError, OSError):
            error = "Could not list all backups. Choose another Studio file."
        self.history.blockSignals(False)
        self.browse = button("Browse…", self.pick)
        sources = row(self.history, self.browse)
        sources.setStretch(0, 1)
        layout.addLayout(sources)
        self.info = label("", wrap=True)
        layout.addWidget(self.info)
        self.diff = Grid("Result", "Type", "Current", "Recovered copy")
        self.diff.setAccessibleName("Studio changes by room and group")
        header = self.diff.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for i in (2, 3):
            header.setSectionResizeMode(i, QHeaderView.Stretch)
        layout.addWidget(self.diff, 1)
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("Selected room or group details")
        self.details.setReadOnly(True)
        self.details.setTabChangesFocus(True)
        self.details.setStyleSheet("QPlainTextEdit { background:#1b2029; border:0; padding:4px; }")
        self.details.setFixedHeight(self.details.fontMetrics().lineSpacing() * 3 + 18)
        self.diff.currentCellChanged.connect(self.describe)
        layout.addWidget(self.details)
        self.save = button("Recover copy…", self.recover, "primary")
        self.open = button("Open copy…", self.launch)
        self.close = button("Close", owner.accept)
        layout.addLayout(row(self.save, self.open, None, self.close))
        self.reset()
        if error:
            self.info.setText(error)
        elif self.history.count() > 1:
            self.history.setCurrentIndex(1)

    def reset(self):
        self.plan = self.destination = None
        self.save.setEnabled(False)
        self.open.setEnabled(False)
        self.diff.update_rows([])
        self.details.clear()
        self.info.setText("Choose a backup or browse to an existing Studio JSON file.")

    def select(self):
        self.reset()
        if name := self.history.currentData():
            self.inspect(Path(name))

    def pick(self):
        name, _ = QFileDialog.getOpenFileName(
            self.owner, "Review a Studio file", "", "Studio (*.json)"
        )
        if name:
            self.history.setCurrentIndex(0)
            self.inspect(Path(name))

    def inspect(self, path):
        self.reset()
        try:
            self.plan = preview(path, self.current)
        except (ValueError, OSError) as exc:
            self.info.setText(str(exc))
            return
        shown = self.info.fontMetrics().elidedText(path.name, Qt.ElideMiddle, 220)
        self.info.setText(f"Verified Studio file · schema 1 · {shown}")
        self.diff.update_rows([(i, *r) for i, r in enumerate(self.plan.rows)])
        self.describe()
        self.save.setEnabled(True)

    def describe(self):
        idx = self.diff.currentRow()
        if self.plan and 0 <= idx < len(self.plan.rows):
            _, _, before, after = self.plan.rows[idx]
            self.details.setPlainText(f"Current   {before}\nCopy   {after}")

    def recover(self):
        if not self.plan:
            return
        name, _ = QFileDialog.getSaveFileName(
            self.owner,
            "Recover a new Studio copy",
            "recovered-studio.json",
            "Studio (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not name:
            return
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix(".json")
        try:
            if self.path.resolve() == path.resolve():
                raise ValueError("Choose a new location outside the current workspace.")
            self.plan.recover(path)
        except (ValueError, OSError) as exc:
            self.info.setText(str(exc))
            return
        self.destination = path
        self.open.setEnabled(True)
        self.save.setEnabled(False)
        self.info.setText(f"Saved independent copy · {path.name}. The original is unchanged.")

    def launch(self):
        if not self.destination:
            return
        try:
            dialog = StudioDialog(self.owner, self.destination, recovery_digest=self.plan.digest)
        except (ValueError, OSError) as exc:
            self.info.setText(str(exc))
            return
        try:
            dialog.exec()
        finally:
            dialog.shutdown()
            dialog.deleteLater()
        self.open.setEnabled(False)
        self.info.setText("Independent copy closed. Browse to review its saved changes.")
