"""Drive the stereo preset dialog through its real Qt worker with networking disabled."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.presets import LABELS, OPTIONS, load_preset, save_preset
from adamcontroller.presetui import PresetDialog
from adamcontroller.window import Controller


class PresetDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No network")))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "studio.json"
        self.w = Controller(
            smoke=True, settings=QSettings(str(root / "ui.ini"), QSettings.IniFormat)
        )
        self.addCleanup(self.w.close)
        self.wait()
        self.w.timer.stop()
        self.d = self.w.presets = PresetDialog(self.w)
        self.addCleanup(self.d.hide)
        self.d.show()
        self.d.start()
        self.wait()
        self.assertTrue(self.d.reading)

    def wait(self):
        end = time.monotonic() + 6
        while self.w.busy and time.monotonic() < end:
            QTest.qWait(5)
        self.assertFalse(self.w.busy)

    def edit(self, i, key, value):
        self.d.editors[i, key].setCurrentIndex(OPTIONS[key].index(value))

    def test_duplicate_save_open_compare_and_no_implicit_writes(self):
        self.assertFalse(self.w.dispatch("set_level", -8))
        d = self.d
        initial = d.reading.current.copy()
        d.duplicate.click()
        self.assertIn("copy", d.name.text())
        d.name.setText("Night")
        self.edit(0, "brightness", 64)
        self.edit(1, "level", -27)
        self.assertTrue(d.apply.isEnabled())
        d.only_changes.click()
        visible = {k for i, k in enumerate(LABELS) if not d.table.isRowHidden(i)}
        self.assertEqual(visible, {"brightness", "level"})
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            d.save.click()
        self.assertEqual(load_preset(self.path).name, "Night")
        d.capture.click()
        self.assertEqual(d.draft, initial)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            d.load.click()
            self.assertEqual(d.name.text(), "Night")
            d.compare.click()
            self.assertIn("0 changes", d.source.text())
            self.assertFalse(d.apply.isEnabled())
            d.compare.click()
            self.assertTrue(d.apply.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            d.apply.click()
        d.refresh.click()
        self.wait()
        self.assertEqual(d.reading.current, initial)
        self.assertEqual(d.name.text(), "Night")
        self.assertEqual(d.draft, load_preset(self.path))

    def test_interrupted_recall_and_confirmed_recovery(self):
        d = self.d
        original = d.reading.current.copy()
        self.edit(0, "level", -22)
        self.edit(1, "delay", 48)
        self.assertTrue(d.interrupt.isEnabled())
        d.interrupt.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as question:
            d.apply.click()
            self.wait()
            self.assertIn("Recovery preview", d.notice.text())
            self.assertEqual(self.w.pair[0].level, -22)
            self.assertEqual(d.reading.current.sides[1]["delay"], 0)
            self.assertTrue(d.apply.isEnabled())
            self.assertFalse(d.interrupt.isEnabled())
            self.edit(0, "mute", True)
            self.assertFalse(d.apply.isEnabled())
            d.undo.click()
            d.apply.click()
            self.wait()
            self.assertEqual(question.call_count, 2)
        self.assertEqual(d.reading.current, original)
        self.assertEqual(self.w.pair, d.reading.channels)
        self.assertIn("verified", d.notice.text())
        self.assertFalse(d.apply.isEnabled())
        self.assertTrue(d.undo.isEnabled())

    def test_mismatched_model_and_bad_file_preserve_review(self):
        target = self.d.reading.current.copy("Other pair")
        target.sides[0]["model"] = "A44H"
        save_preset(self.path, target)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            self.d.load.click()
            self.assertFalse(self.d.apply.isEnabled())
            self.assertIn("model differs", self.d.notice.text())
            self.path.write_text("[]")
            self.d.load.click()
            self.assertIn("Could not open", self.d.notice.text())
            self.assertEqual(self.d.draft, target)
