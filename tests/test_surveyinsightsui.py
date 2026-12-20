"""The survey assistant and area view stay local, even with a changed Readiness snapshot."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller.surveyui import SurveyDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_surveyinsights import example


class SurveyInsightsUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for path in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.phone.PhoneServer.start",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
        ):
            guard = self.enterContext(patch(path, side_effect=AssertionError(path)))
            self.addCleanup(guard.assert_not_called)
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = True
        self.dialog = SurveyDialog(owner)
        self.addCleanup(dispose_window, self.dialog)
        self.dialog.resize(575, 510)
        self.dialog.show()
        self.app.processEvents()

    def test_retake_selects_only_the_matching_target(self):
        d = self.dialog
        d._replace(example(("Right",))[:-2], False)
        d.tabs.setCurrentIndex(4)
        self.app.processEvents()
        panel = d.retakes
        self.assertTrue(panel.grid.isVisible())
        self.assertEqual(panel.grid.rowCount(), 1)
        self.assertIn("matching", panel.action.text())
        self.assertEqual(d.tabs.widget(4).horizontalScrollBar().maximum(), 0)
        panel.go.click()
        self.assertEqual(d.tabs.currentIndex(), 0)
        self.assertEqual(d.task(), panel.advice[0].task)
        self.assertEqual(d.task()["side"], "Right")
        self.assertFalse(d.dirty)
        self.assertIsNone(d.job)
        self.assertFalse(d.player.active)
        self.assertEqual(len(d.rows), 20)

    def test_two_profiles_scaling_and_empty_state(self):
        d = self.dialog
        d._replace(example(("Left", "Right")), False)
        d.tabs.setCurrentIndex(5)
        area = d.area
        # Windows clamps native top-level windows at the display edge at 200%.
        wide = min(1000, d.screen().availableGeometry().width() - 32)
        for width in (575, max(575, wide), 575):
            d.resize(width, 510)
            self.app.processEvents()
            self.assertEqual(d.width(), width)
            bar = d.tabs.tabBar()
            self.assertLessEqual(bar.tabRect(5).right(), bar.width())
            self.assertEqual(d.tabs.widget(5).horizontalScrollBar().maximum(), 0)
        self.assertTrue(area.export.isEnabled())
        self.assertEqual(area.grid.rowCount(), 24)
        self.assertEqual(area.levels.rowCount(), 5)
        area.grid.setCurrentCell(5, 0)
        self.assertIn("peak", area.grid.item(5, 6).text())
        area.group.setCurrentIndex(1)
        self.assertIn("Right", area.group.currentText())
        self.assertEqual(area.grid.currentRow(), 5)
        self.assertEqual(area.levels.item(0, 1).text(), "-25.0")
        d._replace([], False)
        self.assertFalse(area.export.isEnabled())
        self.assertEqual(area.grid.rowCount(), 0)
        self.assertFalse(d.retakes.go.isEnabled())

    def test_readiness_suppresses_comparisons_and_exports_until_reset(self):
        d = self.dialog
        d._replace(example(), False)
        d.tabs.setCurrentIndex(5)
        with patch(
            "adamcontroller.surveyreadiness.compare",
            return_value=([("Changed", "Right", "Gain", "0", "1")], "Settings changed"),
        ):
            d.readiness.render()
        self.assertEqual(d.area.grid.item(0, 0).text(), "Withheld")
        self.assertIn("Monitor settings changed", d.area.detail.text())
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=(str(root / "area.html"), "CSV (*.csv)")
        ):
            d.area.export.click()
            self.assertIn("Withheld", (root / "area.csv").read_text())
            d.area.export.click()
            self.assertIn("preserved", d.status.text())
        d.tabs.setCurrentIndex(4)
        d.retakes.go.click()
        self.assertEqual(d.tabs.currentIndex(), 3)
        d.readiness.reset()
        self.assertEqual(d.area.grid.item(0, 0).text(), "Repeatable")
        self.assertFalse(d.dirty)
