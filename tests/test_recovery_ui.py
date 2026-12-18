"""Installed-style Demo restart and recovery workflows in isolated Qt windows."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.presets import OPTIONS
from adamcontroller.presetui import PresetDialog
from adamcontroller.recovery import journal_path, load_package
from adamcontroller.session import Session
from adamcontroller.window import Controller


class RecoveryDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No network")))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = self.root / "automatic"
        self.package = self.root / "package.json"
        self.path = journal_path(self.store, "A7V")
        self.open_demo()

    def open_demo(self):
        session = Session(recovery_dir=self.store)
        with patch("adamcontroller.window.Session", return_value=session):
            self.w = Controller(
                smoke=True,
                settings=QSettings(str(self.root / "user.ini"), QSettings.IniFormat),
            )
        self.addCleanup(self.w.close)
        self.wait()
        self.w.timer.stop()
        self.d = self.w.presets = PresetDialog(self.w)
        self.addCleanup(self.d.hide)
        self.d.show()
        self.d.start()
        self.wait()
        self.assertIsNotNone(self.d.reading)

    def wait(self):
        end = time.monotonic() + 6
        while self.w.busy and time.monotonic() < end:
            # The journal writer is a Python worker. Give it a scheduling
            # opportunity between event passes, including on busy Windows hosts.
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()
        self.assertFalse(self.w.busy)

    def apply(self, button=QMessageBox.Yes):
        with patch.object(QMessageBox, "question", return_value=button) as question:
            self.d.apply.click()
            self.wait()
            question.assert_called_once()

    def interrupt(self):
        self.d.editors[0, "brightness"].setCurrentIndex(OPTIONS["brightness"].index(40))
        self.d.editors[1, "delay"].setCurrentIndex(OPTIONS["delay"].index(27))
        self.d.interrupt.click()
        self.apply()
        self.assertTrue(self.d.reading.interrupted)
        self.assertIn("Left verified", self.d.checkpoint.text())

    def test_startup_notice_preview_cancel_and_confirm(self):
        self.interrupt()
        self.assertIn("Interrupted Demo", self.w.note.text())
        self.assertTrue(self.w.note.styleSheet())
        original = self.path.read_bytes()
        self.d.hide()
        self.w.close()
        self.open_demo()
        self.assertIn("Interrupted Demo", self.w.note.text())
        self.assertTrue(self.d.apply.isEnabled())
        self.assertEqual(self.d.apply.text(), "Recover in Demo…")
        self.assertFalse(self.d.interrupt.isEnabled())
        self.assertEqual(self.d.reading.current.sides[0]["brightness"], 128)
        self.d.preview_last.trigger()
        self.assertEqual(self.d.draft.sides[0]["brightness"], 40)
        self.assertFalse(self.d.apply.isEnabled())
        self.d.undo.click()
        self.apply(QMessageBox.Cancel)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertIn("Interrupted Demo", self.w.note.text())
        self.apply()
        self.assertFalse(self.d.reading.interrupted)
        self.assertIn("both channels verified", self.d.checkpoint.text())
        self.assertIn("verified", self.w.note.text())
        self.assertNotIn("Interrupted", self.w.note.text())
        self.assertFalse(self.w.note.styleSheet())

    def test_package_backup_and_checkpoint_only_update_draft(self):
        self.interrupt()
        current = self.d.reading.current.copy()
        original = self.path.read_bytes()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.package), "")):
            self.d.export_package.trigger()
        self.assertEqual(load_package(self.package, "A7V"), self.d.reading.journal)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.package), "")):
            self.d.import_last.trigger()
            self.assertEqual(self.d.draft.sides, current.sides)
            self.assertFalse(self.d.apply.isEnabled())
            self.d.import_backup.trigger()
            self.assertEqual(self.d.draft, self.d.reading.backup)
            self.assertTrue(self.d.apply.isEnabled())
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.d.reading.current, current)

    def test_invalid_import_preserves_draft_and_local_journal(self):
        self.interrupt()
        previous = self.d.draft.copy()
        saved = self.path.read_bytes()
        self.package.write_bytes(b"{}")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.package), "")):
            self.d.import_last.trigger()
        self.assertIn("Could not open recovery", self.d.notice.text())
        self.assertEqual(self.d.draft, previous)
        self.assertEqual(self.path.read_bytes(), saved)

    def test_saves_do_not_overwrite_automatic_journals(self):
        self.interrupt()
        saved = self.path.read_bytes()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            self.d.export_package.trigger()
            self.assertIn("outside", self.d.notice.text())
            self.d.save.click()
            self.assertIn("outside", self.d.notice.text())
        self.assertEqual(self.path.read_bytes(), saved)

    def test_damaged_journal_cancel_or_preserve_without_recall(self):
        self.store.mkdir()
        self.path.write_bytes(b"broken")
        self.d.refresh.click()
        self.wait()
        self.assertTrue(self.d.repair.isEnabled())
        self.assertIn("recovery file", self.w.note.text())
        self.assertTrue(self.w.note.styleSheet())
        self.assertFalse(self.d.export_package.isEnabled())
        self.assertFalse(self.d.apply.isEnabled())
        self.assertIn("blocked", self.d.checkpoint.text())
        before = self.d.reading.current.copy()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            self.d.repair.trigger()
        self.assertEqual(self.path.read_bytes(), b"broken")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.d.repair.trigger()
            self.wait()
        self.assertFalse(self.d.repair.isEnabled())
        self.assertIn("verified", self.w.note.text())
        self.assertFalse(self.w.note.styleSheet())
        self.assertEqual(next(self.store.glob("*.damaged")).read_bytes(), b"broken")
        self.assertEqual(self.d.reading.current, before)

    def test_live_dialog_hides_and_disables_recovery(self):
        # Construct the read-only view without ever making a real connection.
        with patch.object(self.w, "live", True):
            view = PresetDialog(self.w)
        self.addCleanup(view.deleteLater)
        view.reading = self.d.reading
        view.use_current()
        self.assertTrue(view.recovery.isHidden())
        self.assertFalse(view.import_last.isEnabled())
        self.assertFalse(view.import_backup.isEnabled())
        self.assertTrue(view.apply.isHidden())
        self.assertTrue(view.health.isEnabled())
        self.assertFalse(self.store.exists())

    def test_health_review_uses_current_reading_and_optional_reference(self):
        self.interrupt()
        reference = self.d.draft.copy("Reference")
        self.d.reference = reference
        with patch("adamcontroller.healthui.HealthDialog") as review:
            self.d.health.click()
            review.assert_called_once_with(self.d, self.d.reading.current, reference, demo=True)
            review.return_value.exec.assert_called_once()
            review.return_value.deleteLater.assert_called_once()
        self.assertTrue(self.d.reading.interrupted)

    def test_mismatched_health_reference_reports_error_in_presets(self):
        reference = self.d.draft.copy("Other")
        reference.sides[0]["model"] = "A4V"
        self.d.reference = reference
        with patch("adamcontroller.healthui.HealthDialog.exec") as execute:
            self.d.health.click()
            execute.assert_not_called()
        self.assertIn("match", self.d.notice.text().lower())
