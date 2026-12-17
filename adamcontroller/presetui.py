"""Compare and edit portable A Series stereo presets without any direct device I/O."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHeaderView,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .art import GOLD, MINT, MUTED
from .dialogs import button, label, row
from .presets import LABELS, OPTIONS, SIDES, Recall, display, load_preset, save_preset
from .recovery import load_package, quarantine, save_journal

STYLE = """
QLineEdit { background:#181d25; color:#edf2f9; padding:7px 10px;
    border:1px solid #39424f; border-radius:6px; }
QLineEdit:focus { border-color:#6be6bc; }
QTableWidget { background:#181d25; alternate-background-color:#1d232c;
    color:#edf2f9; border:0; font-size:13px; }
QTableWidget::item { padding:0 6px; }
QTableWidget QComboBox { padding:1px 7px; font-size:13px; border-radius:4px; }
QHeaderView::section { background:#282f3a; color:#bcc9d8; border:0; padding:6px; font-size:12px; }
"""


class PresetDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.live = owner.live
        self.recovery_dir = owner.session.recovery_dir
        self.reading = self.draft = self.reference = None
        self.busy = ""
        self.setModal(True)
        self.setWindowTitle("Stereo presets  ·  ADAM Controller")
        self.resize(
            QSize(865, 690).boundedTo(self.screen().availableGeometry().size() - QSize(32, 48))
        )
        self.setMinimumSize(730, 525)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        self.refresh = button("Refresh pair", self.start)
        self.capture = button("Use current", self.use_current)
        self.undo = button("Preview backup", self.preview_backup)
        mode = label("LAN  ·  READ ONLY" if self.live else "DEMO", "pill")
        layout.addLayout(
            row(
                label("Stereo presets", "heading"),
                mode,
                None,
                self.refresh,
                self.capture,
                self.undo,
            )
        )
        self.name = QLineEdit()
        self.name.setMaxLength(64)
        self.name.setAccessibleName("Stereo preset name")
        self.name.setPlaceholderText("Preset name")
        self.load = button("Open…", self.open_file)
        self.duplicate = button("Duplicate", self.make_copy)
        self.save = button("Save as…", self.save_file)
        layout.addLayout(row(self.name, self.load, self.duplicate, self.save))
        self.source = label("", wrap=True)
        self.only_changes = QCheckBox("Changes only")
        self.health = button("Stereo health…", self.show_health, "chip")
        self.compare = button("Compare file…", self.toggle_compare, "chip")
        comparison = row(self.source, self.only_changes, self.health, self.compare)
        comparison.setStretch(0, 1)
        layout.addLayout(comparison)
        self.table = QTableWidget(len(LABELS), 5)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.editors = {}
        for r, (key, title) in enumerate(LABELS.items()):
            self.table.setItem(r, 0, QTableWidgetItem(title))
            for i, side in enumerate(SIDES):
                self.table.setItem(r, 2 * i + 1, QTableWidgetItem("—"))
                if key == "model":
                    self.table.setItem(r, 2 * i + 2, QTableWidgetItem("—"))
                    continue
                edit = QComboBox()
                edit.setAccessibleName(f"{side} {title}")
                edit.setMaxVisibleItems(12)
                edit.addItems([display(key, x) for x in OPTIONS[key]])
                edit.currentIndexChanged.connect(self.render)
                self.table.setCellWidget(r, 2 * i + 2, edit)
                self.editors[i, key] = edit
        layout.addWidget(self.table, 1)
        self.checkpoint = label("", wrap=True)
        layout.addWidget(self.checkpoint)
        self.notice = label("Read both monitors to start.", wrap=True)
        self.notice.setMinimumHeight(32)
        layout.addWidget(self.notice)
        self.interrupt = QCheckBox("Simulate interruption after Left")
        self.interrupt.setVisible(not self.live)
        self.apply = button("Recall in Demo…", self.confirm, "primary")
        self.apply.setVisible(not self.live)
        self.recovery = QPushButton("Recovery")
        self.recovery.setAutoDefault(False)
        self.recovery.setVisible(not self.live)
        menu = QMenu(self.recovery)
        self.recovery.setMenu(menu)
        self.preview_last = menu.addAction("Preview last verified pair", self.preview_checkpoint)
        self.export_package = menu.addAction("Export recovery package…", self.export_recovery)
        menu.addSeparator()
        self.import_backup = menu.addAction("Open package backup…", self.import_recovery)
        self.import_last = menu.addAction(
            "Open package checkpoint…", lambda: self.import_recovery(True)
        )
        menu.addSeparator()
        self.repair = menu.addAction("Set damaged journal aside…", self.set_aside)
        self.done_button = button("Close", self.reject)
        layout.addLayout(row(self.interrupt, None, self.recovery, self.done_button, self.apply))
        self.only_changes.toggled.connect(self.render)
        self.name.textChanged.connect(self.render)
        self.render()

    def start(self):
        self.send("preset_read", None)

    def send(self, action, value):
        if self.busy:
            return
        self.busy = action
        self.render()
        if not self.owner.dispatch(action, value):
            self.busy = ""
            self.render()
            self.notice.setText("The controller is busy. Select Refresh pair to try again.")

    def results(self, result):
        if result.action != self.busy:
            return
        self.busy = ""
        if result.error or result.live != self.live or result.preset is None:
            self.reading = None
            self.render()
            self.notice.setText(result.error or "Pair changed. Close the dialog and reconnect.")
            return
        self.reading = result.preset
        self.reference = None
        self.interrupt.setChecked(False)
        if self.reading.interrupted:
            self.preview_backup()
        elif self.draft is None:
            self.use_current()
        else:
            self.render()
            if self.reading.warning:
                self.notice.setText(self.reading.warning)
            elif result.action == "preset_apply":
                self.notice.setText(
                    "Both Demo channels verified by readback. Preview backup to undo."
                )

    def set_draft(self, preset):
        self.draft = preset.copy()
        with QSignalBlocker(self.name):
            self.name.setText(preset.name)
        for (i, key), editor in self.editors.items():
            with QSignalBlocker(editor):
                editor.setCurrentIndex(OPTIONS[key].index(preset.sides[i][key]))
        self.render()

    def use_current(self):
        self.reference = None
        self.set_draft(self.reading.current)

    def preview_backup(self):
        self.reference = None
        self.set_draft(self.reading.backup)

    def show_health(self):
        from .healthui import HealthDialog

        try:
            dialog = HealthDialog(self, self.reading.current, self.reference, demo=not self.live)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def preview_checkpoint(self):
        self.reference = None
        self.set_draft(self.reading.journal.checkpoint)

    def check_destination(self, path):
        if self.recovery_dir and Path(path).resolve().is_relative_to(
            Path(self.recovery_dir).resolve()
        ):
            raise ValueError("Choose a destination outside the automatic recovery folder.")

    def export_recovery(self):
        entry = self.reading.journal
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Demo recovery", f"demo-{entry.model}-recovery.json", "JSON (*.json)"
        )
        if path:
            try:
                self.check_destination(path)
                save_journal(path, entry)
                self.notice.setText("Saved a Demo recovery package with settings and timing only.")
            except (OSError, ValueError) as exc:
                self.notice.setText(f"Could not export recovery. {exc}")

    def import_recovery(self, checkpoint=False):
        path, _ = QFileDialog.getOpenFileName(self, "Review Demo recovery", "", "JSON (*.json)")
        if path:
            try:
                entry = load_package(path, self.reading.current.sides[0]["model"])
            except (OSError, ValueError) as exc:
                self.notice.setText(f"Could not open recovery. {exc}")
                return
            self.reference = None
            self.set_draft(entry.checkpoint if checkpoint else entry.backup)

    def set_aside(self):
        if not self.repair.isEnabled() or self.live:
            return
        model = self.reading.current.sides[0]["model"]
        if (
            QMessageBox.question(
                self,
                "Keep damaged journal separately?",
                f"Move the unreadable {model} Demo journal to a .damaged file. "
                "The previous automatic backup will no longer be available for recovery. "
                "Neither simulated monitor will change.",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            quarantine(self.recovery_dir, model)
        except (OSError, ValueError) as exc:
            self.notice.setText(f"Cannot set aside the recovery file. {exc}")
            return
        self.start()

    def make_copy(self):
        self.set_draft(self.draft.copy(self.name.text().strip()[:57] + " (copy)"))
        self.name.setFocus()
        self.name.selectAll()

    def save_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save stereo preset", "stereo-preset.json", "JSON (*.json)"
        )
        if path:
            try:
                self.check_destination(path)
                save_preset(path, self.draft.copy(self.name.text().strip()))
                self.notice.setText(
                    "Saved both channels. Device serials and addresses are excluded."
                )
            except (OSError, ValueError) as exc:
                self.notice.setText(f"Could not save the preset. {exc}")

    def open_file(self, compare=False):
        path, _ = QFileDialog.getOpenFileName(
            self, "Compare stereo preset" if compare else "Open stereo preset", "", "JSON (*.json)"
        )
        if path:
            try:
                loaded = load_preset(path)
                if compare:
                    self.reference = loaded
                    self.render()
                else:
                    self.set_draft(loaded)
            except (OSError, ValueError) as exc:
                self.notice.setText(f"Could not open the preset. {exc}")

    def toggle_compare(self):
        if self.reference:
            self.reference = None
            self.render()
        else:
            self.open_file(compare=True)

    def render(self):
        idle = not self.busy
        base = self.reference or (self.reading.current if self.reading else None)
        self.refresh.setEnabled(idle)
        self.done_button.setEnabled(idle)
        self.capture.setEnabled(idle and self.reading is not None)
        self.health.setEnabled(idle and self.reading is not None)
        has_backup = self.reading and self.reading.backup
        recovering = self.reading and self.reading.interrupted
        entry = self.reading and self.reading.journal
        damaged = self.reading and self.reading.journal_error
        self.checkpoint.setVisible(bool(entry or damaged))
        self.checkpoint.setText(
            damaged or (f"Last Demo checkpoint   ·   {entry.status}" if entry else "")
        )
        self.checkpoint.setStyleSheet("color:" + (GOLD if recovering or damaged else MUTED))
        available = idle and not self.live and self.reading is not None
        self.recovery.setEnabled(available)
        self.preview_last.setEnabled(available and bool(entry))
        self.export_package.setEnabled(available and bool(entry))
        self.import_backup.setEnabled(available)
        self.import_last.setEnabled(available)
        self.repair.setEnabled(available and bool(damaged) and self.recovery_dir is not None)
        self.undo.setEnabled(idle and bool(has_backup))
        self.undo.setText("Preview recovery" if recovering else "Preview backup")
        self.load.setEnabled(idle)
        self.compare.setEnabled(idle and self.draft is not None)
        self.compare.setText("Compare pair" if self.reference else "Compare file…")
        self.table.setEnabled(idle and self.draft is not None)
        self.name.setEnabled(idle and self.draft is not None)
        self.apply.setEnabled(False)
        self.apply.setText("Recover in Demo…" if recovering else "Recall in Demo…")
        self.interrupt.setEnabled(False)
        title = "file" if self.reference else "now"
        self.table.setHorizontalHeaderLabels(
            ["Setting", f"Left · {title}", "Left · preset", f"Right · {title}", "Right · preset"]
        )
        if self.draft:
            for (i, key), editor in self.editors.items():
                self.draft.sides[i][key] = OPTIONS[key][editor.currentIndex()]
        valid = (
            self.draft is not None
            and bool(self.name.text().strip())
            and self.name.text().isprintable()
        )
        self.duplicate.setEnabled(idle and valid)
        self.save.setEnabled(idle and valid)
        changes = set(base.differences(self.draft)) if base and self.draft else set()
        for r, key in enumerate(LABELS):
            changed = any((i, key) in changes for i in range(2))
            self.table.setRowHidden(r, self.only_changes.isChecked() and not changed)
            self.table.item(r, 0).setForeground(QColor(MINT if changed else MUTED))
            for i in range(2):
                value = self.table.item(r, 2 * i + 1)
                value.setText(display(key, base.sides[i][key]) if base else "—")
                value.setForeground(QColor(GOLD if (i, key) in changes else MUTED))
                if key == "model" and self.draft:
                    self.table.item(r, 2 * i + 2).setText(self.draft.sides[i][key])
        count = "1 change" if len(changes) == 1 else f"{len(changes)} changes"
        self.source.setText(f"{base.name}  ·  {count}" if base else "No comparison loaded")
        if self.busy:
            self.notice.setText(
                "Reading both channels…" if self.busy == "preset_read" else "Verifying Demo recall…"
            )
        elif self.live:
            self.notice.setText(
                "Live pair locked. Edit and save files or compare settings. Recall is Demo only."
            )
        elif damaged:
            self.notice.setText(
                "Check the recovery file or choose Recovery → Set damaged journal aside…"
            )
        elif not valid or not self.reading:
            self.notice.setText("Check the preset name and refresh the pair.")
        elif self.reference:
            self.notice.setText("Comparing two files. Select Compare pair to review a Demo recall.")
        elif self.owner.dimmed:
            self.notice.setText("Restore Dim in the controller before recalling a preset.")
        elif not self.owner.enabled:
            self.notice.setText("Enable Demo control in the main window to recall a preset.")
        else:
            try:
                self.reading.check(self.draft, self.owner.ceiling)
            except ValueError as exc:
                self.notice.setText(str(exc))
                return
            self.apply.setEnabled(bool(changes or recovering))
            self.interrupt.setEnabled(not recovering and len({i for i, _ in changes}) == 2)
            if recovering:
                self.notice.setText(
                    f"{self.reading.warning} Recovery preview shows the settings before interruption. "
                    "No channel is restored automatically."
                )
            else:
                self.notice.setText(
                    "Recall backs up both Demo channels and verifies each result. No LAN writes."
                )

    def confirm(self):
        if not self.apply.isEnabled() or self.live:
            return
        target = self.draft.copy(self.name.text().strip())
        changes = self.reading.current.differences(target)
        details = []
        for i, side in enumerate(SIDES):
            fields = [
                f"{LABELS[k]} {display(k, self.reading.current.sides[i][k])} → "
                f"{display(k, target.sides[i][k])}"
                for index, k in changes
                if index == i
            ]
            details.append(f"{side}  ·  {', '.join(fields) or 'No changes'}")
        stop = self.interrupt.isEnabled() and self.interrupt.isChecked()
        if stop:
            details.append("Stop after Left to demonstrate recovery.")
        if self.reading.interrupted:
            details.append(
                "Recover the original pair and close the interrupted operation after verification."
            )
        details.append("Both channels will be backed up. Only simulated monitors can change.")
        if (
            QMessageBox.question(
                self,
                "Recover this Demo pair?"
                if self.reading.interrupted
                else "Recall this Demo preset?",
                "\n\n".join(details),
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self.send("preset_apply", Recall(self.reading, target, stop))

    def reject(self):
        if not self.busy:
            super().reject()
