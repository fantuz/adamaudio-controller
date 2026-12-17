"""Exercise the asynchronous scenario dialog with no controller or physical devices."""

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
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller.labui import LabDialog
from adamcontroller.scenarios import CASES, Plan, load_plan
from adamcontroller.scenarioui import Scenarios


class ScenarioUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "plan.json"
        self.d = Scenarios()
        self.d.show()
        self.app.processEvents()
        self.addCleanup(self.finish)

    def finish(self):
        self.d.close()
        self.wait(self.d)
        self.d.deleteLater()

    def wait(self, d):
        end = time.monotonic() + 10
        while d.job and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.004)
        self.app.processEvents()
        self.assertIsNone(d.job)

    def test_lab_opens_one_independent_window_and_closes_with_it(self):
        owner = QWidget()
        owner.open_recorder = lambda: None
        owner.closing = False
        self.addCleanup(owner.deleteLater)
        lab = LabDialog(owner)
        self.addCleanup(lab.close)
        lab.show()
        lab.scenarios_button.click()
        window = lab.scenarios
        self.assertTrue(window.isVisible())
        lab.scenarios_button.click()
        self.assertIs(lab.scenarios, window)
        self.assertTrue(all(slot.server is None for slot in lab.slots))
        window.run_button.click()
        lab.close()
        self.wait(window)
        self.assertFalse(window.isVisible())
        self.assertEqual(window.report["status"], "cancelled")

    def test_keyboard_selection_and_empty_state(self):
        d = self.d
        self.assertEqual(d.plan(), Plan())
        for i in range(len(CASES)):
            d.table.setCurrentCell(i, 0)
            QTest.keyClick(d.table, Qt.Key_Space)
        self.assertFalse(d.run_button.isEnabled())
        self.assertFalse(d.save_button.isEnabled())
        self.assertFalse(d.latency.isEnabled())
        d.all_button.click()
        self.assertEqual(d.plan(), Plan())
        self.assertTrue(d.run_button.isEnabled())

    def test_plan_round_trip_uses_selection_order_and_never_auto_runs(self):
        d = self.d
        intended = Plan("A8H", ("latency", "identity"), 100)
        d.set_plan(intended)
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")),
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")),
        ):
            d.save_button.click()
            self.assertEqual(load_plan(self.path), intended)
            d.all_button.click()
            d.model.setCurrentText("A4V")
            d.latency.setValue(25)
            d.open_button.click()
        self.assertEqual(d.plan(), intended)
        self.assertIsNone(d.report)
        self.assertIsNone(d.job)

    def test_check_results_and_export_are_scoped_to_current_plan(self):
        d = self.d
        d.set_plan(Plan("A44H", ("identity", "unsupported")))
        d.run_button.click()
        self.assertFalse(d.run_button.isEnabled())
        self.assertFalse(d.model.isEnabled())
        self.assertFalse(d.open_button.isEnabled())
        self.assertTrue(d.cancel_button.isEnabled())
        self.wait(d)
        self.assertEqual(d.report["status"], "passed")
        self.assertIn("2 passed", d.note.text())
        self.assertEqual(d.table.item(0, 1).text(), "Pass")
        d.table.setCurrentCell(0, 0)
        self.assertIn("New serial", d.detail.text())
        self.assertIn("Reject", d.expected.text())
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            d.export_button.click()
            self.assertEqual(json.loads(self.path.read_text()), d.report)
            d.save_button.click()
            self.assertIn("already exists", d.note.text())
        d.model.setCurrentText("A4V")
        self.assertIsNone(d.report)
        self.assertFalse(d.export_button.isEnabled())
        self.assertEqual(d.table.item(0, 1).text(), "—")

    def test_invalid_plan_preserves_displayed_results(self):
        d = self.d
        d.set_plan(Plan(cases=("stale",)))
        d.run_button.click()
        self.wait(d)
        old = d.report
        self.path.write_text('{"target":"127.0.0.1"}')
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            d.open_button.click()
        self.assertIn("Could not open", d.note.text())
        self.assertIs(d.report, old)
        self.assertEqual(d.selected(), ("stale",))

    def test_cancel_stops_before_next_case(self):
        d = self.d
        d.run_button.click()
        d.cancel_button.click()
        self.wait(d)
        self.assertEqual(d.report["status"], "cancelled")
        self.assertLessEqual(len(d.report["results"]), 1)
        self.assertTrue(d.run_button.isEnabled())
        self.assertFalse(d.cancel_button.isEnabled())
        self.assertFalse(any(d.table.item(i, 1).text() == "Running" for i in range(len(CASES))))

    def test_unexpected_failure_highlights_first_failed_check(self):
        d = self.d
        d.set_plan(Plan(cases=("identity", "stale")))
        with patch("adamcontroller.scenarios.LabServer", side_effect=OSError("sensitive")):
            d.run_button.click()
            self.wait(d)
        self.assertIn("2 failed", d.note.text())
        self.assertEqual(d.table.currentRow(), 0)
        self.assertEqual(d.table.item(0, 1).text(), "Fail")
        self.assertNotIn("sensitive", d.detail.text())
