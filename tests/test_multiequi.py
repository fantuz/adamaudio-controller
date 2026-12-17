"""Silent, isolated desktop checks for the shared cuts dialog."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.calibration import Calibration
from adamcontroller.multieq import STANDARD, example
from adamcontroller.multiequi import MultiEQDialog
from adamcontroller.project import Settings


class PositionDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.audioui.audio_api",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)

    def view(self, curves=(), settings=Settings()):
        w = MultiEQDialog(None, curves, settings)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.hide)
        w.show()
        self.app.processEvents()
        return w

    def test_empty_workspace_can_launch_without_changing_project(self):
        host = Calibration()
        self.addCleanup(host.deleteLater)
        studio = host.studio
        self.assertTrue(studio.multi_eq.isEnabled())
        with patch.object(MultiEQDialog, "exec", autospec=True, return_value=0) as run:
            studio.multi_eq.trigger()
        run.assert_called_once()
        self.assertFalse(studio.curves)
        self.assertFalse(studio.dirty)

    def test_examples_show_conflicting_positions_and_clear_warning(self):
        w = self.view()
        self.assertEqual(w.badge.text(), "SIMULATION")
        self.assertEqual(w.grid.rowCount(), 4)
        self.assertIn("80 Hz", w.filters.text())
        w.source.setCurrentIndex(1)
        self.assertIn("No cuts", w.filters.text())
        w.profile.setCurrentText(STANDARD)
        self.assertIn("20 cm right", w.warning.text())
        self.assertTrue(w.grid.item(3, 3).text().startswith("-"))
        w.source.setCurrentIndex(0)
        self.assertFalse(w.warning.text())

    def test_position_selection_switches_trace(self):
        w = self.view()
        baseline = w.result
        for index in (2, 1, 0):
            w.grid.setCurrentCell(index, 0)
            row = (baseline.average, *baseline.positions)[index]
            self.assertIn(row.position, w.title.text())
            self.assertIs(w.result, baseline)
            np.testing.assert_array_equal(w.chart.traces[0][1], row.before)
            np.testing.assert_array_equal(w.chart.traces[-1][1], row.predicted)

    def test_source_selects_matching_group_and_respects_settings(self):
        group = example()
        group.extend([replace(c, side="Right", simulated=False) for c in group[:2]])
        w = self.view(
            group, Settings(source=3, max_cut=1.5, low=50, high=440, target="Gentle tilt")
        )
        self.assertEqual(w.badge.text(), "OFFLINE")
        self.assertEqual(w.result.side, "Right")
        self.assertEqual(w.grid.rowCount(), 3)
        self.assertIn("50–440", w.context.text())
        self.assertIn("Gentle tilt", w.context.text())
        self.assertTrue(all(f.gain >= -1.5 for f in w.result.filters))
        w.source.setCurrentIndex(0)
        self.assertEqual(w.badge.text(), "SIMULATION")
        self.assertEqual(w.result.side, "Left")

    def test_duplicate_positions_invalidate_result_and_export(self):
        curves = example()
        w = self.view([*curves, curves[0]])
        self.assertFalse(w.save.isEnabled())
        self.assertFalse(w.chart.traces)
        self.assertIn("duplicate", w.warning.text())
        w.source.setCurrentIndex(1)
        self.assertTrue(w.result.filters)
        w.source.setCurrentIndex(0)
        self.assertIsNone(w.result)
        self.assertEqual(w.grid.rowCount(), 0)
        self.assertFalse(w.filters.text())
        self.assertFalse(w.save.isEnabled())

    def test_report_save_cancel_and_failure_retain_warning(self):
        w = self.view()
        w.source.setCurrentIndex(1)
        w.profile.setCurrentText(STANDARD)
        warning = w.warning.text()
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dest = base / "preview.json"
        with patch.object(
            QFileDialog,
            "getSaveFileName",
            side_effect=[("", ""), (str(base / "absent" / "report.json"), ""), (str(dest), "")],
        ):
            w.save.click()
            self.assertFalse(dest.exists())
            w.save.click()
            self.assertIn("Could not save", w.hint.text())
            w.save.click()
            self.assertIn("Saved preview", w.hint.text())
        self.assertEqual(w.warning.text(), warning)
        report = json.loads(dest.read_text(encoding="utf8"))
        self.assertTrue(report["simulated"])
        self.assertIn(warning, report["warnings"])

    def test_idle_compact_view_is_stable(self):
        w = self.view()
        w.resize(768, 552)
        w.grid.setFocus()
        for _ in range(3):
            self.app.processEvents()
        before = w.grab().toImage()
        for control in (w.chart, w.grid, w.source, w.profile, w.filters, w.hint, w.save):
            self.assertTrue(control.isVisible())
            self.assertTrue(w.rect().contains(control.geometry()))
        self.app.processEvents()
        self.assertEqual(before, w.grab().toImage())
