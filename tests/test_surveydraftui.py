"""Exercise local opt-in, retake edits, recovery and stopped services."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller import surveydraft, surveyio
from adamcontroller.surveyinsightsui import TakeHistory
from adamcontroller.surveyui import SurveyDialog
from tests.qt_helpers import dispose_window
from tests.test_surveyinsights import take


class SurveyDraftUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "audioio.audio_api",
            "session.Speaker",
            "session.discover",
            "phone.PhoneServer.start",
        ):
            guard = self.enterContext(patch("adamcontroller." + name, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "example.adamdraft"
        for action in ("getSaveFileName", "getOpenFileName"):
            self.enterContext(patch.object(QFileDialog, action, return_value=(str(self.path), "")))
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = True
        self.d = SurveyDialog(owner)
        self.addCleanup(dispose_window, self.d)
        self.addCleanup(setattr, self.d, "dirty", False)
        self.d.show()
        self.app.processEvents()

    def test_draft_count_and_undo_describe_the_saved_revision(self):
        d = self.d
        d.keep_draft.click()
        self.assertEqual(d.draft_label.text(), "Draft saved · 0 takes")
        d._replace([take()], True)
        self.assertEqual(d.draft_label.text(), "Draft saved · 1 take")
        d._replace([take(), take(1)], True)
        self.assertEqual(d.draft_label.text(), "Draft saved · 2 takes")
        for count in ("1 take", "0 takes"):
            d.remove.click()
            self.assertEqual(d.draft_label.text(), f"Draft saved · {count}")
            self.assertEqual(surveydraft.recover(self.path).rows, d.rows)
            self.assertIn("Recovery draft updated", d.status.text())

    def test_undo_distinguishes_failed_and_stopped_autosave(self):
        d = self.d
        d._replace([take(), take(1)], True)
        d.keep_draft.click()
        saved = self.path.read_bytes()
        with patch("adamcontroller.surveydraft.os.replace", side_effect=OSError):
            d.remove.click()
        self.assertEqual(d.rows, [take()])
        self.assertIsNone(d.draft)
        self.assertEqual(d.draft_label.text(), "Autosave off")
        self.assertTrue(d.draft_error.isVisible())
        self.assertIn("Recovery draft could not be updated", d.status.text())
        self.assertEqual(self.path.read_bytes(), saved)
        d.remove.click()
        self.assertIn("Saved files remain unchanged", d.status.text())
        self.assertEqual(self.path.read_bytes(), saved)

    def test_new_draft_clears_stopped_and_failed_undo_messages(self):
        d = self.d
        d._replace([take(), take(1)], True)
        d.keep_draft.click()
        d.keep_draft.click()
        self.assertIn("Autosave stopped", d.status.text())
        for name in ("second", "third"):
            path = self.path.with_name(f"{name}.adamdraft")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                d.keep_draft.click()
            self.assertEqual(surveydraft.recover(path).rows, d.rows)
            self.assertFalse(d.draft_error.isVisible())
            with self.subTest(name=name):
                self.assertNotIn("Autosave stopped", d.status.text())
                self.assertNotIn("could not be updated", d.status.text())
            if name == "second":
                with patch("adamcontroller.surveydraft.os.replace", side_effect=OSError):
                    d.remove.click()
                self.assertIn("could not be updated", d.status.text())

    def test_latest_check_rounds_signed_zero_without_changing_readings(self):
        d = self.d
        d.keep_draft.click()
        for step, drift, error_text, drift_text in (
            (-0.004, -0.4, "+0.00", "+0"),
            (-0.006, -0.6, "-0.01", "-1"),
            (0.006, 0.6, "+0.01", "+1"),
        ):
            with self.subTest(step=step, drift=drift):
                row = take(mode="Check", step_error=step, drift=drift)
                d._replace([row], True)
                self.assertIn(f"step error {error_text} dB", d.last.text())
                self.assertIn(f"Marker drift {drift_text} ppm", d.last.text())
                self.assertEqual(d.rows, [row])
                self.assertEqual(surveydraft.recover(self.path).rows, [row])

    def test_take_failure_undo_and_recover_with_devices_off(self):
        d = self.d
        self.assertIsNone(d.draft)
        d.mode.setCurrentText("Guided")
        d.side.setCurrentText("Right")
        d.keep_draft.click()
        selected = d.task()
        for result in (take(origin="Phone", side="Right"), "Bad recording"):
            d.job = Mock(function=surveyio.record)
            d._complete(result)
            self.assertEqual(surveydraft.recover(self.path).rows, d.rows)
            self.assertEqual(len(d.rows), 1)
        d.remove.click()
        self.assertFalse(surveydraft.recover(self.path).rows)
        self.assertIn("Recovery draft updated", d.status.text())
        d._replace([take(origin="Phone", side="Right")], True)
        d._insights(True)
        saved = self.path.read_bytes()
        d.dirty = False
        d.clear()
        self.assertIsNone(d.draft)
        d.side.setCurrentText("Left")
        server = d.phone.server = Mock()
        d.player.route = ("id", "previous")
        d.open_draft.click()
        server.stop.assert_called_once()
        self.assertFalse(d.phone.server or d.player.route or d.player.active or d.job or d.draft)
        self.assertEqual(d.task(), selected)
        self.assertTrue(d.conditions_changed and d.dirty)
        d.remove.click()
        self.assertEqual(self.path.read_bytes(), saved)

    def test_replacement_and_reversal_are_checkpointed(self):
        d = self.d
        d.keep_draft.click()
        d.retakes.example.click()
        for expected in (3, None):
            history = TakeHistory(d)
            self.addCleanup(dispose_window, history)
            history.grid.setCurrentCell(1, 0)
            history.apply.click()
            saved = surveydraft.recover(self.path)
            self.assertEqual(saved.rows[1].get("replaced_by"), expected)
        d.keep_draft.click()
        self.assertIsNone(d.draft)

    def test_rejected_recovery_and_save_failure_preserve_current_work(self):
        d = self.d
        d.keep_draft.click()
        d._replace([take()], True)
        saved = self.path.read_bytes()
        with patch.object(d, "discard", return_value=False):
            d.open_draft.click()
        self.assertIsNotNone(d.draft)
        with patch("adamcontroller.surveydraft.os.replace", side_effect=OSError):
            d._replace([take(), take(1)], True)
        self.assertTrue(d.dirty and d.draft_error.isVisible())
        self.assertIsNone(d.draft)
        self.assertEqual(self.path.read_bytes(), saved)
        self.path.write_bytes(b"broken")
        with patch.object(d, "discard") as discard:
            d.open_draft.click()
            discard.assert_not_called()
        self.assertEqual(d.rows, [take(), take(1)])

    def test_capture_completed_during_prompt_survives_recovery(self):
        d = self.d
        surveydraft.Draft(self.path).save([], d.task(), False)
        d._replace([take()], True)

        def arrival():
            d._replace([take(), take(1)], True)
            return True

        with patch.object(d, "discard", side_effect=arrival):
            d.open_draft.click()
        self.assertEqual(d.rows, [take(), take(1)])
        self.assertIn("Review the new take", d.status.text())
