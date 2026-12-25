"""Exercise guided room imports, mic correction and follow-ups with synthetic files."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller import eqworkflow, multieq, project
from adamcontroller.calibration import Calibration
from adamcontroller.desktopcontrols import ChoiceBox
from adamcontroller.eqworkflowui import FollowUpDialog, GuideDialog
from adamcontroller.multiequi import MultiEQDialog
from adamcontroller.response import corrected_copy
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_eqworkflow import room_takes, save_room


class EQWorkflowUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)
        cls.takes = room_takes()

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for target in (
            "socket.socket",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.audioui.audio_api",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)
        self.host = Calibration()
        self.addCleanup(dispose_window, self.host)
        self.studio = self.host.studio

    def view(self, w):
        self.addCleanup(dispose_window, w)
        w.resize(768, 552)
        w.show()
        self.app.processEvents()
        return w

    def wait(self, w):
        deadline = time.monotonic() + 8
        while w.job and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(w.job)
        self.assertTrue(w.isEnabled())

    def choose(self, w, path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            w.open.click()
        self.wait(w)

    def test_keyboard_guide_to_shared_preview_and_cancel_preserves_workspace(self):
        with patch.object(GuideDialog, "exec", autospec=True, return_value=0) as run:
            self.studio.guide.trigger()
            run.assert_called_once()
        w = self.view(GuideDialog(self.studio))
        self.assertFalse(w.preview.isEnabled())
        w.example.setFocus()
        QTest.keyClick(w.example, Qt.Key_Space)
        self.assertEqual(w.grid.rowCount(), 5)
        self.assertTrue(w.preview.isEnabled())
        self.assertTrue(w.grid.accessibleName())
        for box in (w.angle, w.sign, w.source):
            self.assertIsInstance(box, ChoiceBox)
            self.assertTrue(box.accessibleName())
        w.angle.setFocus()
        QTest.keyClick(w.angle, Qt.Key_End)
        self.assertEqual(w.angle.currentText(), "90°")
        opened = []
        with patch.object(MultiEQDialog, "exec", lambda dialog: opened.append(dialog)):
            w.preview.click()
            (preview,) = opened
            self.assertEqual(len(preview.sets), 1)
            self.assertEqual(len(preview.result.positions), 5)
            self.assertTrue(preview.validate.isEnabled())
        w.reject()
        self.assertFalse(self.studio.curves)
        self.assertFalse(self.studio.dirty)

    def test_raw_group_does_not_inherit_another_groups_mic_settings(self):
        raw = multieq.example()
        corrected = [
            corrected_copy(c, ([20, 20000], [1, 1]), sign="add", orientation="90°") for c in raw
        ]
        self.studio.add_curves([*corrected, *raw])
        w = self.view(GuideDialog(self.studio))
        w.source.setCurrentIndex(0)
        self.assertEqual((w.sign.currentText(), w.angle.currentText()), ("Add", "90°"))
        self.assertFalse(w.correct.isEnabled())
        w.source.setCurrentIndex(1)
        self.assertTrue(w.correct.isEnabled())
        self.assertEqual((w.sign.currentText(), w.angle.currentText()), ("Subtract", "Unknown"))
        w.source.setCurrentIndex(0)
        self.assertEqual((w.sign.currentText(), w.angle.currentText()), ("Add", "90°"))
        session = self.folder / "raw.adamroom"
        save_room(session, self.takes)
        self.choose(w, session)
        self.assertEqual((w.sign.currentText(), w.angle.currentText()), ("Subtract", "Unknown"))
        mic = self.folder / "microphone.cal"
        mic.write_text("20 1\n20000 1")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(mic), "")):
            w.correct.click()
        self.assertTrue(w.undo.isEnabled())
        self.assertTrue(all(c.mic.sign == "subtract" and not c.mic_known for c in w.selection))

    def test_full_session_import_corrupt_retry_and_batch_copy(self):
        w = self.view(GuideDialog(self.studio))
        self.studio.demo_enabled = False
        session = self.folder / "source.adamroom"
        save_room(session, self.takes)
        self.choose(w, session)
        self.assertEqual([w.grid.item(i, 2).text() for i in range(3)], ["2"] * 3)
        original = w.selection
        session.write_bytes(b"broken")
        self.choose(w, session)
        self.assertIn("Invalid", w.note.text())
        self.assertIs(w.selection, original)
        mic = self.folder / "PRIVATE.cal"
        w.angle.setCurrentText("90°")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(mic), "")):
            mic.write_text("bad")
            w.correct.click()
            self.assertFalse(w.undo.isEnabled())
            self.assertIs(w.selection, original)
            mic.write_text("20 -1\n20000 1")
            w.correct.click()
            self.assertTrue(all(c.mic.sign == "subtract" for c in w.selection))
            self.assertFalse(w.correct.isEnabled())
            w.undo.click()
            self.assertEqual(w.selection, original)
            w.sign.setCurrentIndex(1)
            w.correct.click()
        self.assertTrue(
            all(c.mic.sign == "add" and c.mic.orientation == "90°" for c in w.selection)
        )
        self.assertTrue(all(c.clear_takes == 2 for c in w.selection))
        self.assertTrue(all(not c.corrected for c in original))
        w.copy.click()
        self.assertTrue(w.result())
        with patch.object(GuideDialog, "exec", lambda dialog: dialog.display(w.selection) or 1):
            self.studio.guide.trigger()
        self.assertEqual(tuple(self.studio.curves), w.selection)
        self.assertTrue(self.studio.dirty)
        reopened = self.view(GuideDialog(self.studio))
        self.assertFalse(reopened.copy.isEnabled())
        self.assertFalse(reopened.example.isVisible())
        self.assertIn("90°", reopened.summary.text())

    def test_single_copy_orientation_is_explicit(self):
        self.studio.add_curves(multieq.example())
        self.studio.orientation.actions()[-1].trigger()
        mic = self.folder / "PRIVATE.cal"
        mic.write_text("20 -1\n20000 1")
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(mic), "")),
            patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
        ):
            self.studio.mic_file.menu().actions()[0].trigger()
        self.assertEqual(self.studio.curves[-1].mic.orientation, "90°")
        self.assertEqual(self.studio.curves[-1].mic.sign, "subtract")
        self.assertNotIn("PRIVATE", self.studio.export_text("project"))

    def test_file_follow_up_clear_on_failure_export_and_recovery(self):
        w = self.view(FollowUpDialog(None, multieq.optimize(multieq.example())))
        self.assertFalse(w.example.isVisible())
        self.assertFalse(w.json.isEnabled())
        path = self.folder / "PRIVATE.adamproj"
        path.write_text(project.project_text(eqworkflow.example_follow_up(), project.Settings()))
        self.choose(w, path)
        self.assertIn("3/3 scored", w.summary.text())
        self.assertTrue(w.csv.isEnabled())
        for action, extension in ((w.csv, "csv"), (w.json, "json")):
            dest = self.folder / ("out." + extension)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                action.click()
                self.assertTrue(dest.exists())
                self.assertNotIn("PRIVATE", dest.read_text(encoding="utf-8"))
                action.click()
                self.assertIn("preserved", w.note.text())
        self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["scored"], 3)
        path.write_text("{}")
        self.choose(w, path)
        self.assertIsNone(w.result)
        self.assertEqual(w.grid.rowCount(), 0)
        self.assertFalse(w.csv.isEnabled() or w.json.isEnabled())
        save_room(path.with_suffix(".adamroom"), self.takes)
        self.choose(w, path.with_suffix(".adamroom"))
        self.assertEqual(len(w.result.scored), 3)

    def test_demo_follow_up_and_compact_layout(self):
        preview = self.view(MultiEQDialog(None, [], project.Settings()))
        preview.source.setCurrentIndex(2)
        opened = []
        with patch.object(FollowUpDialog, "exec", lambda dialog: opened.append(dialog)):
            preview.follow_up.click()
            self.assertTrue(opened[0].allow_example)
        guide = self.view(GuideDialog(self.studio))
        guide.example.click()
        follow = self.view(FollowUpDialog(None, preview.result, example=True))
        follow.example.click()
        self.assertIn("1 worse", follow.summary.text())
        self.assertEqual(follow.grid.rowCount(), 5)
        for dialog, controls in (
            (guide, (guide.grid, guide.source, guide.angle, guide.preview, guide.copy)),
            (follow, (follow.grid, follow.open, follow.json, follow.csv)),
        ):
            self.app.processEvents()
            self.assertLessEqual(dialog.width(), 768)
            self.assertLessEqual(dialog.height(), 552)
            for widget in controls:
                self.assertTrue(widget.isVisible())
                self.assertTrue(dialog.rect().contains(widget.geometry()))
            image = dialog.grab().toImage()
            self.app.processEvents()
            self.assertEqual(dialog.grab().toImage(), image)
