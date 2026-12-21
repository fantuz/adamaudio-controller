"""Check retake selection and recovery without touching phone, audio or speaker APIs."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller.surveyinsightsui import TakeHistory
from adamcontroller.surveyui import SurveyDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_surveyinsights import example


class HistoryUI(unittest.TestCase):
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
        self.d = SurveyDialog(owner)
        self.addCleanup(dispose_window, self.d)
        self.addCleanup(setattr, self.d, "dirty", False)
        self.d.resize(575, 510)
        self.d.show()
        self.app.processEvents()

    def test_left_retake_reminder_never_follows_right_area_or_changed_target(self):
        d = self.d
        rows = example(("Left", "Right"))
        rows[1]["peak"] = 0
        d._replace(rows, False)
        d.tabs.setCurrentIndex(4)
        d.retakes.go.click()
        self.assertIn("Left", d.status.text())
        d.tabs.setCurrentIndex(5)
        d.area.group.setCurrentIndex(1)
        self.assertIn("Right", d.area.group.currentText())
        self.assertNotIn("Left", d.status.text())
        d.tabs.setCurrentIndex(4)
        d.retakes.go.click()
        d.side.setCurrentText("Right")
        self.assertNotIn("Left", d.status.text())
        d.notice("Review your recording.")
        d.tabs.setCurrentIndex(5)
        self.assertEqual(d.status.text(), "Review your recording.")

    def history(self):
        view = TakeHistory(self.d)
        self.addCleanup(dispose_window, view)
        view.resize(575, 460)
        view.show()
        self.app.processEvents()
        return view

    def test_choose_save_reopen_restore_and_resume(self):
        d = self.d
        d.tabs.setCurrentIndex(4)
        d.retakes.example.click()
        self.assertEqual(len(d.rows), 3)
        history = self.history()
        self.assertFalse(history.apply.isEnabled())
        history.grid.setCurrentCell(1, 0)
        self.assertEqual(history.choice.currentData(), 3)
        self.assertIn("Clipping", history.detail.text())
        history.apply.click()
        self.assertTrue(d.dirty)
        self.assertEqual(d.rows[1]["replaced_by"], 3)
        self.assertEqual(len(d.rows), 3)
        d.remove.click()
        self.assertIn("Undo the replacement", d.status.text())
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            d.save.click()
        d.reset.click()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            d.load.click()
        self.assertEqual(d.rows[1]["replaced_by"], 3)
        self.assertFalse(d.dirty)
        d.tabs.setCurrentIndex(4)
        history = self.history()
        history.grid.setCurrentCell(1, 0)
        self.assertEqual(history.apply.text(), "Undo replacement")
        history.apply.click()
        self.assertNotIn("replaced_by", d.rows[1])
        self.assertTrue(d.dirty)
        history = self.history()
        history.grid.setCurrentCell(1, 0)
        history.resume.click()
        self.assertEqual(d.tabs.currentIndex(), 0)
        self.assertEqual(d.mode.currentText(), "Guided")
        self.assertFalse(d.player.active)
        self.assertIsNone(d.job)

    def test_history_cannot_replace_new_session_or_changed_setup(self):
        d = self.d
        d.tabs.setCurrentIndex(4)
        d.retakes.example.click()
        history = self.history()
        history.grid.setCurrentCell(1, 0)
        d._insights(True)
        history.apply.click()
        self.assertNotIn("replaced_by", d.rows[1])
        d._replace(example(), False)
        history.apply.click()
        self.assertNotIn("replaced_by", d.rows[1])
        self.assertFalse(d.dirty)
