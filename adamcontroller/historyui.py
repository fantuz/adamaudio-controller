"""Local settings history for the monitor selected in the rear-panel editor."""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QGridLayout, QListWidget, QVBoxLayout

from .art import GOLD, MINT, MUTED
from .backplate import SPECS, validate_mode
from .backup import save_backup
from .dialogs import button, card, label, row
from .history import history_serial

STYLE = """
QListWidget { background:transparent; border:none; outline:none; font-size:13px; }
QListWidget::item { padding:8px 10px; margin-bottom:3px; border:1px solid transparent;
    border-radius:6px; color:#b5c1d1; }
QListWidget::item:hover { background:#252d38; }
QListWidget::item:selected { background:#23453f; color:#a4f4da; }
QListWidget::item:selected:focus { border:1px solid #6be6bc; }
QScrollBar:vertical { width:9px; background:#171b22; border-radius:4px; }
QScrollBar::handle:vertical { background:#465365; min-height:24px; border-radius:4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
"""


class HistoryDialog(QDialog):
    """Review a serial-bound entry, then send only its ID and the reviewed baseline."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.index = panel.target.currentIndex()
        self.channel = panel.channel
        self.before = panel.reported.copy()
        self.live = panel.owner.live
        self.history = getattr(getattr(panel.owner, "session", None), "history", None)
        self.entries = []
        self.setWindowTitle(f"{self.channel.model} panel history  ·  ADAM Controller")
        self.setModal(True)
        self.setStyleSheet(STYLE)
        self.resize(750, 510)
        self.setMinimumWidth(660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        target = f"{panel.targets[self.index]} {self.channel.model}    ·    {self.channel.voicing}"
        layout.addLayout(
            row(
                label("Panel history", "heading"),
                label("LIVE" if self.live else "DEMO", "pill"),
                None,
                label(panel.updated.text() + "    ·    Polling paused"),
                None,
                label(target, ""),
            )
        )
        left, listing = card()
        listing.addWidget(label("SAVED  ·  LOCAL TIME", "kicker"))
        self.timeline = QListWidget()
        self.timeline.setAccessibleName("Saved settings, newest first")
        self.timeline.setMinimumWidth(215)
        self.timeline.setMaximumWidth(250)
        self.timeline.currentRowChanged.connect(self.preview)
        self.empty = label("No entries", "")
        listing.addWidget(self.empty)
        listing.addWidget(self.timeline, 1)
        right, details = card()
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 1)
        grid.addWidget(label("CONTROL", "kicker"), 0, 0)
        grid.addWidget(label("REPORTED", "kicker"), 0, 1, Qt.AlignRight)
        grid.addWidget(label("SELECTED", "kicker"), 0, 3, Qt.AlignRight)
        self.selected = {}
        self.arrows = {}
        for i, (key, spec) in enumerate(SPECS.items(), 1):
            grid.addWidget(label(spec.label, ""), i, 0)
            grid.addWidget(label(spec.display(self.before[key]), ""), i, 1, Qt.AlignRight)
            self.arrows[key] = label("", "")
            self.arrows[key].setStyleSheet(f"color:{MINT};")
            grid.addWidget(self.arrows[key], i, 2)
            self.selected[key] = label("—", "")
            grid.addWidget(self.selected[key], i, 3, Qt.AlignRight)
        details.addLayout(grid, 1)
        columns = row(left, right)
        columns.setStretch(1, 1)
        layout.addLayout(columns, 1)
        self.notice = label("", wrap=True)
        self.notice.setMinimumHeight(35)
        layout.addWidget(self.notice)
        self.snapshot = button(
            "Save snapshot",
            self.capture,
            help_text="Save the last reported values locally without changing the monitor",
        )
        self.export = button("Export profile…", self.save)
        self.restore = button("Restore selected", self.apply, "primary")
        layout.addLayout(
            row(self.snapshot, self.export, None, button("Close", self.reject), self.restore)
        )
        self.reload()

    def reload(self):
        self.timeline.clear()
        self.entries = []
        error = ""
        try:
            if self.history is None:
                raise OSError("History storage is unavailable.")
            self.entries = self.history.list(
                history_serial(self.channel.model, self.channel.serial)
            )
        except (ValueError, OSError) as exc:
            error = f"Could not read this monitor’s history. {exc}"
        self.empty.setVisible(not self.entries)
        self.snapshot.setEnabled(not error and self.current())
        if not self.entries:
            self.notice.setText(
                error or "Save a snapshot of the last reading to start this monitor’s history."
            )
            self.export.setEnabled(False)
            self.restore.setEnabled(False)
            for key in SPECS:
                self.arrows[key].clear()
                self.selected[key].setText("—")
            return
        for entry in self.entries:
            stamp = datetime.fromisoformat(entry.created).astimezone()
            self.timeline.addItem(f"{stamp:%d %b %Y  ·  %H:%M:%S}\n{entry.reason}  ·  {entry.mode}")
        self.timeline.setCurrentRow(
            next((i for i, entry in enumerate(self.entries) if not self.blocked(entry)), 0)
        )

    def changes(self, entry):
        return {key: val for key, val in entry.values.items() if self.before[key] != val}

    def current(self):
        panel = self.panel
        owner = panel.owner
        return (
            not panel.busy
            and not panel.conflict
            and panel.channel == self.channel
            and panel.reported == panel.draft == self.before
            and panel.target.currentIndex() == self.index
            and owner.live == self.live
            and owner.session.history is self.history
            and bool(owner.pair)
            and tuple(c.serial for c in owner.pair) == panel.serials
            and tuple(c.model for c in owner.pair) == panel.models
            and owner.pair[self.index] == self.channel
        )

    def blocked(self, entry):
        if not self.current():
            return "The monitor changed. Close history and refresh the rear panel."
        changes = self.changes(entry)
        if not changes:
            return "All eight settings match the latest reading."
        if not (self.panel.enabled and self.panel.owner.enabled):
            return "Read only. Enable control in the main window to restore settings."
        if self.channel.sleep:
            return "Wake the monitor before restoring settings."
        try:
            validate_mode(self.channel.voicing, changes)
        except ValueError as exc:
            return f"{exc} Restore leaves voicing unchanged."
        return ""

    def preview(self):
        self.export.setText("Export profile…")
        if self.timeline.currentRow() < 0:
            self.restore.setEnabled(False)
            self.export.setEnabled(False)
            self.notice.setText("Select a saved setting to compare.")
            return
        self.export.setEnabled(True)
        entry = self.entries[self.timeline.currentRow()]
        changes = self.changes(entry)
        for key, spec in SPECS.items():
            color = MINT if key in changes else MUTED
            self.arrows[key].setText("→" if key in changes else "")
            self.selected[key].setText(spec.display(entry.values[key]))
            self.selected[key].setStyleSheet(f"color:{color};font-weight:600;")
        reason = self.blocked(entry)
        self.restore.setEnabled(not reason)
        count = "1 change" if len(changes) == 1 else f"{len(changes)} changes"
        if reason:
            message = reason
        elif self.live:
            message = f"Lower the source level first. Restore writes {count} immediately. Voicing stays unchanged."
        else:
            message = f"Demo only. Restore applies {count} to this simulated monitor. Voicing stays unchanged."
        if changes.get("brightness") == 0:
            message += " Zero brightness may hide status warnings."
        warning = (not reason and self.live) or changes.get("brightness") == 0
        self.notice.setStyleSheet(f"color:{GOLD};" if warning else "")
        self.notice.setText(message)

    def capture(self):
        if not self.current():
            self.snapshot.setEnabled(False)
            self.restore.setEnabled(False)
            self.notice.setText("The monitor changed. Close history and refresh the rear panel.")
            return
        try:
            self.history.record(
                history_serial(self.channel.model, self.channel.serial),
                self.channel.voicing,
                self.before,
                "Manual snapshot",
            )
        except (OSError, ValueError) as exc:
            self.notice.setText(f"Could not save a snapshot. {exc}\n{self.notice.text()}")
            return
        self.reload()
        self.notice.setText(f"Snapshot saved. {self.notice.text()}")

    def save(self):
        entry = self.entries[self.timeline.currentRow()]
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export selected settings",
            f"{self.channel.model}-history-{entry.id}.json",
            "JSON (*.json)",
        )
        if path:
            try:
                save_backup(path, entry.values, mode=entry.mode, model=self.channel.model)
                self.export.setText("Exported  ✓")
            except (OSError, ValueError) as exc:
                self.preview()
                self.notice.setText(f"Profile export failed. {exc}\n{self.notice.text()}")

    def apply(self):
        if not self.restore.isEnabled():
            return
        entry = self.entries[self.timeline.currentRow()]
        if self.blocked(entry):
            self.preview()
            return
        self.panel.send("panel_restore", (self.index, self.before.copy(), entry.id))
        self.accept()
