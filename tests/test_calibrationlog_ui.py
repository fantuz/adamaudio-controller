"""Calibration history access in stopped Demo projects."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.balance import analyze, example, example_after
from adamcontroller.projects import Project
from adamcontroller.projectui import ProjectDialog
from adamcontroller.studiorooms import StudioDialog
from tests.qt_helpers import dispose_window


class CalibrationTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch("adamcontroller.session.Speaker", side_effect=AssertionError))
        self.enterContext(patch("adamcontroller.audioio.audio_api", side_effect=AssertionError))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        owner = self.owner = StudioDialog(path=folder / "studio.json")
        self.addCleanup(dispose_window, owner)
        self.addCleanup(owner.shutdown)
        owner.show()
        self.base = owner.studio.document()
        d = self.d = ProjectDialog(owner)
        self.addCleanup(dispose_window, d)
        self.addCleanup(setattr, d, "dirty", False)
        d.show()
        self.pair = d.studio.rooms[0].pairs[0].id
        self.app.processEvents()

    def test_history_navigation_is_read_only_and_resets_with_project(self):
        d = self.d
        d.project.record_calibration(self.pair, analyze(example()))
        d.project.record_calibration(self.pair, analyze(example(), example_after()))
        saved = d.project.document()
        d.tabs.setCurrentIndex(3)
        self.assertEqual(d.log.rowCount(), 2)
        self.assertEqual(d.log.item(0, 2).text(), "Follow-up")
        self.assertEqual(d.readings.rowCount(), 9)
        self.assertEqual(d.readings.item(0, 5).text(), "+0.40")
        self.assertIn("Simulated", d.calibration_detail.text())
        d.log.selectRow(1)
        self.assertEqual(d.readings.item(0, 5).text(), "—")
        self.assertEqual(d.readings.item(0, 4).text(), "+0.50")
        self.assertEqual(d.project.document(), saved)
        d.reset(Project.from_studio(self.owner.studio))
        d.tabs.setCurrentIndex(3)
        self.assertEqual(d.log.rowCount(), 0)
        self.assertEqual(d.readings.rowCount(), 0)
        self.assertEqual(self.owner.studio.document(), self.base)

    def test_running_timeline_guards_calibration_and_open_marks_dirty_only_on_change(self):
        from adamcontroller.balanceui import BalanceDialog

        d = self.d
        d.example.click()
        d.tabs.setCurrentIndex(1)
        d.start.click()
        self.assertFalse(d.tabs.isTabEnabled(3))
        with self.assertRaises(ValueError):
            d.open_calibration()
        d.stop.click()
        d.tabs.setCurrentIndex(3)
        self.assertTrue(d.tabs.isTabEnabled(3))
        d.dirty = False
        with patch.object(BalanceDialog, "exec", return_value=0):
            d.calibrate.click()
        self.assertFalse(d.dirty)
        with patch.object(
            BalanceDialog,
            "exec",
            side_effect=lambda: d.project.record_calibration(self.pair, analyze(example())),
        ):
            d.calibrate.click()
        self.assertTrue(d.dirty)
        self.assertEqual(d.log.rowCount(), 1)
        self.assertEqual(d.target.currentData(), self.pair)
        self.assertEqual(len(d.project.cues), 3)
        self.assertFalse(d.timer.isActive())
        self.assertEqual(self.owner.studio.document(), self.base)
