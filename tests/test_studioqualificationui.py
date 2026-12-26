"""Studio Review tab navigation and stopped-state behavior."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.audit import firmware_example
from adamcontroller.studioqualification import STAGES
from adamcontroller.studiorooms import StudioDialog
from adamcontroller.verificationplanui import VerificationPlanDialog
from tests.qt_helpers import dispose_window


class StudioQualificationUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.midi._open_input",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-v4-ui-")))
        self.path = self.root / "studio.json"
        self.d = StudioDialog(path=self.path)
        self.addCleanup(dispose_window, self.d)
        self.d.show()
        self.app.processEvents()
        self.view = self.d.workflow

    def test_review_is_separate_resumable_and_invalidated_by_target(self):
        view = self.view
        self.assertEqual(self.d.tabs.tabText(self.d.tabs.indexOf(view)), "Review")
        self.assertIn("DEMO / OFFLINE", view.source.text())
        self.assertFalse(view.export_json.isEnabled())
        view.grid.selectRow(0)
        view.reviewed.click()
        self.assertEqual(view.progress["reviews"], {"target": "reviewed"})
        store = view.store.read_bytes()

        second = self.d.studio.rooms[1].id
        self.d.target.setCurrentIndex(self.d.target.findData(second))
        self.app.processEvents()
        self.assertFalse(view.progress["reviews"])
        self.assertIn("different Studio state or target", view.notice.text())
        self.assertEqual(view.store.read_bytes(), store)

        first = self.d.studio.rooms[0].id
        self.d.target.setCurrentIndex(self.d.target.findData(first))
        self.app.processEvents()
        self.assertEqual(view.progress["reviews"], {"target": "reviewed"})
        self.assertIn("Resumed", view.notice.text())

    def test_stage_navigation_and_verification_plan_handoff(self):
        view = self.view
        view.grid.selectRow(0)
        view.open.click()
        self.assertEqual(self.d.tabs.currentIndex(), 0)
        self.d.tabs.setCurrentWidget(view)
        view.grid.selectRow(1)
        view.open.click()
        self.assertEqual(self.d.tabs.currentIndex(), 1)
        self.d.tabs.setCurrentWidget(view)
        view.grid.selectRow(5)
        view.open.click()
        self.assertIs(self.d.tabs.currentWidget(), self.d.automation)

        opened = []

        def inspect():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, VerificationPlanDialog):
                opened.append(dialog)
                self.assertTrue(dialog.sample.isVisible())
                dialog.reject()

        self.d.tabs.setCurrentWidget(view)
        view.grid.selectRow(6)
        QTimer.singleShot(0, inspect)
        view.open.click()
        self.assertEqual(len(opened), 1)
        self.assertIn("same target binding", view.notice.text())
        self.assertIsNone(self.d.automation.gateway)
        self.assertIsNone(self.d.lab.lab)

    def test_redacted_attachment_recovery_and_both_exports(self):
        view = self.view
        pair = self.d.studio.rooms[0].pairs[0]
        evidence = firmware_example()[0]
        self.d.speakers.snapshots[pair.id, 0] = evidence
        view.refresh()
        self.assertIn("1 session attachment", view.source.text())
        view.capture.click()
        self.assertEqual(len(view.progress["evidence"]), 1)
        raw = view.store.read_text(encoding="utf-8")
        if evidence.serial:
            self.assertNotIn(evidence.serial, raw)

        for row in range(view.grid.rowCount()):
            view.grid.selectRow(row)
            view.reviewed.click()
        view.verify.click()
        self.assertTrue(view.progress["recovery_verified"])
        self.assertTrue(view.export_json.isEnabled() and view.export_html.isEnabled())
        output = self.root / "qualification.json"
        printable = self.root / "qualification.html"
        for control, path in ((view.export_json, output), (view.export_html, printable)):
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                control.click()
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["scope"]["hardware"], "NOT RUN")
        self.assertIn("cannot qualify a device", report["scope"]["qualification"])
        self.assertIn("NOT RUN", printable.read_text(encoding="utf-8"))
        self.assertIn("Hardware remains NOT RUN", view.notice.text())

    def test_crosswalk_subwindow_has_all_field_rows(self):
        observed = []

        def inspect():
            dialog = self.app.activeModalWidget()
            observed.append(dialog.grid.rowCount())
            dialog.accept()

        QTimer.singleShot(0, inspect)
        self.view.checks.click()
        self.assertEqual(observed, [22])

    def test_failed_progress_save_cannot_enable_export_after_refresh(self):
        view = self.view
        for row in range(len(STAGES) - 1):
            view.grid.selectRow(row)
            view.reviewed.click()
        view.verify.click()
        before = json.loads(json.dumps(view.progress))
        view.grid.selectRow(len(STAGES) - 1)
        with patch(
            "adamcontroller.studioqualificationui.save_progress",
            side_effect=ValueError("Storage stopped."),
        ):
            view.reviewed.click()
        self.assertEqual(view.progress, before)
        self.assertIn("Storage stopped", view.notice.text())
        self.assertFalse(view.export_json.isEnabled() or view.export_html.isEnabled())
        view.refresh()
        self.assertEqual(view.progress, before)
        self.assertFalse(view.export_json.isEnabled() or view.export_html.isEnabled())


if __name__ == "__main__":
    unittest.main()
