"""Exercise the history UI with a temporary database and no speaker connection."""

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget

from adamcontroller.backplate import SPECS, demo_defaults
from adamcontroller.backup import load_backup
from adamcontroller.history import History, history_serial
from adamcontroller.historyui import HistoryDialog
from adamcontroller.panelui import PanelEditor
from adamcontroller.stereo import Channel


class HistoryDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.history = History(self.path / "test.sqlite3")
        self.owner = QWidget()
        self.addCleanup(self.owner.close)
        self.owner.session = SimpleNamespace(history=self.history)
        self.owner.dispatch = Mock(return_value=True)
        self.owner.enabled = self.owner.live = True
        self.owner.pair = (
            Channel("A7V", "LEFT", -10, False, False, "XLR", "UNR"),
            Channel("A7V", "RIGHT", -12, False, False, "XLR", "Ext"),
        )
        self.before = demo_defaults()
        self.panel = PanelEditor(self.owner)
        self.addCleanup(self.panel.hide)
        self.reply()

    def reply(self, warning="", **changes):
        self.panel.results(
            SimpleNamespace(
                channels=self.owner.pair,
                enabled=self.owner.enabled,
                panel=self.before | changes,
                error="",
                history_warning=warning,
            )
        )

    def record(self, **changes):
        return self.history.record("LEFT", "UNR", self.before | changes, "Before edit")

    def test_mixed_pair_history_and_export_stay_with_selected_model(self):
        self.record(bass=1)
        self.owner.pair = (replace(self.owner.pair[0], model="A77H"), self.owner.pair[1])
        self.panel = PanelEditor(self.owner)
        self.addCleanup(self.panel.hide)
        self.reply()
        dlg = HistoryDialog(self.panel)
        self.assertIn("A77H", dlg.windowTitle())
        self.assertFalse(dlg.entries)
        dlg.snapshot.click()
        key = history_serial("A77H", "LEFT")
        self.assertEqual(self.history.list(key), dlg.entries)
        self.assertEqual(self.history.list("LEFT")[0].values["bass"], 1)
        path = self.path / "profile.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")) as save:
            dlg.export.click()
        self.assertIn("A77H-history-", save.call_args.args[2])
        self.assertEqual(load_backup(path, model="A77H"), self.before)
        with self.assertRaises(ValueError):
            load_backup(path)
        self.owner.dispatch.assert_not_called()

    def test_restore_selects_previous_compatible_entry_and_waits_for_readback(self):
        entry = self.record(bass=1, brightness=0)
        self.record(delay=10)
        self.record()
        self.history.record("RIGHT", "Ext", self.before, "Before edit")

        def review(dlg):
            self.assertTrue(self.panel.dialog_open)
            self.assertEqual(len(dlg.entries), 3)
            self.assertEqual(dlg.timeline.currentRow(), 2)
            self.assertIn("Before edit", dlg.timeline.currentItem().text())
            self.assertEqual(dlg.selected.keys(), SPECS.keys())
            self.assertEqual(dlg.selected["bass"].text(), "+2 dB")
            self.assertIn("Zero brightness", dlg.notice.text())
            self.assertIn("immediately", dlg.notice.text())
            self.assertFalse(dlg.restore.autoDefault())
            dlg.show()
            self.app.processEvents()
            QTest.keyClick(dlg.timeline, Qt.Key_Return)
            self.owner.dispatch.assert_not_called()
            dlg.restore.click()

        with (
            patch.object(HistoryDialog, "exec", review),
            patch.object(QMessageBox, "question") as question,
        ):
            self.panel.history_button.click()
            question.assert_not_called()
        self.owner.dispatch.assert_called_once_with("panel_restore", (0, self.before, entry.id))
        self.assertFalse(self.panel.dialog_open)
        self.assertFalse(self.panel.history_button.isEnabled())
        self.assertFalse(self.panel.fields["bass"].isEnabled())
        self.assertNotIn("verified", self.panel.notice.text())
        self.reply("History unavailable", bass=1, brightness=0)
        self.assertIn("Restored settings verified", self.panel.notice.text())
        self.assertIn("History unavailable", self.panel.notice.text())
        self.assertEqual(self.panel.reported, entry.values)
        self.assertEqual(self.panel.draft, entry.values)
        self.assertTrue(self.panel.history_button.isEnabled())

    def test_manual_snapshot_and_export_are_available_in_read_only(self):
        self.owner.enabled = False
        self.reply(presence=1)
        dlg = HistoryDialog(self.panel)
        self.assertFalse(dlg.entries)
        self.assertFalse(dlg.restore.isEnabled())
        dlg.snapshot.click()
        self.assertEqual(dlg.entries[0].reason, "Manual snapshot")
        self.assertFalse(dlg.restore.isEnabled())
        self.assertEqual(self.history.list("RIGHT"), [])
        path = self.path / "profile.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            dlg.export.click()
        profile = load_backup(path)
        self.assertEqual(profile, self.before | {"presence": 1})
        self.assertEqual(profile.mode, "UNR")
        self.record(bass=-1)
        dlg.reload()
        self.assertIn("Read only", dlg.notice.text())
        self.assertFalse(dlg.restore.isEnabled())
        self.owner.dispatch.assert_not_called()

    def test_no_partial_restore_or_unintended_mode_change(self):
        self.record(bass=1, delay=27)
        self.record()
        dlg = HistoryDialog(self.panel)
        self.assertFalse(dlg.restore.isEnabled())
        self.assertIn("match", dlg.notice.text())
        dlg.timeline.setCurrentRow(1)
        self.assertFalse(dlg.restore.isEnabled())
        self.assertIn("Ext", dlg.notice.text())
        self.history.record("RIGHT", "UNR", self.before | {"delay": 83}, "Before edit")
        self.panel.target.setCurrentIndex(1)
        self.reply()
        right = HistoryDialog(self.panel)
        self.assertEqual(len(right.entries), 1)
        self.assertEqual(right.selected["delay"].text(), "8.3 ms")
        right.restore.click()
        self.owner.dispatch.assert_called_with(
            "panel_restore", (1, self.before, right.entries[0].id)
        )

    def test_stale_dirty_or_disconnected_state_blocks_actions(self):
        self.record(bass=-1)
        for change in ("conflict", "draft", "reported", "live", "pair", "history"):
            with self.subTest(change=change):
                dlg = HistoryDialog(self.panel)
                self.assertTrue(dlg.restore.isEnabled())
                owner, field, value = {
                    "conflict": (self.panel, "conflict", True),
                    "draft": (self.panel, "draft", self.before | {"bass": 1}),
                    "reported": (self.panel, "reported", self.before | {"bass": 1}),
                    "live": (self.owner, "live", False),
                    "pair": (self.owner, "pair", None),
                    "history": (self.owner.session, "history", History(self.path / "demo.sqlite3")),
                }[change]
                with patch.object(owner, field, value):
                    dlg.restore.click()
                    dlg.snapshot.click()
                    self.assertFalse(dlg.restore.isEnabled())
                    self.assertFalse(dlg.snapshot.isEnabled())
        self.assertEqual(len(self.history.list("LEFT")), 1)
        self.owner.dispatch.assert_not_called()
        self.panel.fields["bass"].choices[1].click()
        self.assertFalse(self.panel.history_button.isEnabled())

    def test_sleeping_and_storage_errors(self):
        self.record(bass=1)
        self.owner.pair = (replace(self.owner.pair[0], sleep=True), self.owner.pair[1])
        self.reply()
        dlg = HistoryDialog(self.panel)
        self.assertFalse(dlg.restore.isEnabled())
        with patch.object(self.history, "record", side_effect=OSError("Disk full")):
            dlg.snapshot.click()
        self.assertIn("Disk full", dlg.notice.text())
        with patch.object(self.history, "list", side_effect=ValueError("Damaged entry")):
            dlg.reload()
        self.assertIn("Damaged entry", dlg.notice.text())
        self.assertFalse(dlg.restore.isEnabled())
        self.assertFalse(dlg.export.isEnabled())
        self.owner.dispatch.assert_not_called()

    def test_verified_edit_displays_storage_warning(self):
        self.panel.fields["bass"].choices[1].click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.panel.apply.click()
        self.reply("Disk full", bass=1)
        self.assertIn("Applied settings verified", self.panel.notice.text())
        self.assertIn("Disk full", self.panel.notice.text())
