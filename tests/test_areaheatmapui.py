"""Heatmap inputs stay offline and leave survey and readiness data untouched."""

import os
import unittest
from copy import deepcopy
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller import areaheatmap, survey, surveyinsights
from adamcontroller.areaheatmapui import Heatmap
from adamcontroller.surveyui import SurveyDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_surveyinsights import example


class AreaHeatmapUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for target in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.phone.PhoneServer.start",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def viewer(self, rows, index=16):
        reports = surveyinsights.listening_area(rows)
        w = Heatmap(None, reports, reports[0]["profile"], index)
        self.addCleanup(dispose_window, w)
        w.show()
        self.app.processEvents()
        return w

    def test_keys_plot_selection_reference_and_estimates(self):
        w = self.viewer(example(("Left", "Right")))
        self.assertEqual(w.origin.text(), "SIMULATED")
        self.assertEqual((w.grid.rowCount(), w.grid.columnCount()), (24, 5))
        self.assertIn("4.00 → 0.00", w.consistency.text())
        self.assertIn("1 lower", w.overview.text())
        self.assertEqual(w.grid.currentRow(), 16)
        QTest.keyClick(w.grid, Qt.Key_Right)
        self.assertEqual(w.plot.focus, "20 cm left")
        self.assertFalse(w.plot.estimates)
        w.interpolate.click()
        self.assertAlmostEqual(w.plot.estimates["20 cm left"], 0.5)
        self.assertNotIn("Seat", w.plot.estimates)
        self.assertIn("interpolated", w.plot.accessibleDescription())
        box = w.plot._rectangles()["20 cm back"]
        QTest.mouseClick(w.plot, Qt.LeftButton, pos=box.center().toPoint())
        self.assertEqual(w.grid.currentColumn(), 4)
        self.assertIn("20 cm back", w.reading.text())
        w.reference.setCurrentIndex(2)
        self.assertEqual(w.grid.item(16, 4).text(), "+2.0")
        w.stage.setCurrentText("Change")
        self.assertEqual(w.grid.item(16, 4).text(), "-2.0")
        self.assertIn("4.00 → 0.00", w.consistency.text())
        w.view.setCurrentText(areaheatmap.STEREO)
        self.assertFalse(w.reference.isEnabled())
        self.assertIn("Largest absolute", w.consistency.text())
        self.assertEqual(w.grid.item(16, 4).text(), "0.0")
        self.assertEqual(w.grid.currentRow(), 16)

    def test_measured_missing_and_held_are_separate(self):
        rows = [dict(r, origin="File", processing="unknown") for r in example()]
        rows[1]["levels"][3] += 2
        w = self.viewer(rows)
        self.assertEqual(w.origin.text(), "MEASURED")
        w.interpolate.click()
        w.grid.setCurrentCell(3, 1)
        self.assertIn("Withheld", w.heading.text())
        self.assertEqual(w.grid.item(3, 1).text(), "Hold")
        self.assertFalse(w.plot.estimates)
        self.assertFalse(w.interpolate.isEnabled())
        w.view.setCurrentText(areaheatmap.STEREO)
        self.assertEqual(w.grid.item(3, 1).text(), "—")
        self.assertIn("Missing", w.reading.text())
        self.assertIn("No matching Right", w.note.text())
        self.assertIn("No comparable", w.overview.text())
        w.view.setCurrentText("Left")
        w.grid.setCurrentCell(4, 1)
        self.assertTrue(w.plot.estimates)
        self.assertIn("Indicative", w.heading.text())

    def test_launch_preserves_workspace_and_rejects_stale_view(self):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = False
        d = SurveyDialog(owner)
        self.addCleanup(dispose_window, d)
        self.assertFalse(d.area.heatmap.isEnabled())
        d.demo_enabled = True
        d._insights(False)
        self.assertIn("example", d.area.heatmap.text())
        with patch.object(Heatmap, "exec", return_value=0) as run:
            d.area.heatmap.click()
            run.assert_called_once()
        self.assertIsNone(d.area.viewer)
        self.assertFalse(d.rows or d.dirty)
        rows = example(("Left", "Right"))
        d._replace(deepcopy(rows), False)
        d.area.group.setCurrentIndex(1)
        d.area.grid.setCurrentCell(16, 0)
        opened = []

        def inspect(view):
            opened.append((view.view.currentText(), view.grid.currentRow()))
            view.show()
            d._insights(True)
            opened.append(view.isVisible())

        with patch.object(Heatmap, "exec", new=inspect):
            d.area.open_heatmap()
        self.assertEqual(opened, [("Right", 16), False])
        self.assertEqual(d.area.grid.item(16, 0).text(), "Withheld")
        self.assertEqual(rows, d.rows)
        self.assertFalse(d.dirty or d.player.active or d.job)

    def test_compact_layout_and_stable_cells(self):
        w = self.viewer(example())
        # The default 800 px offscreen display never reaches the two-panel
        # layout. Exercise that transition even on small virtual screens.
        wide = 960
        if self.app.platformName() != "offscreen":
            wide = min(wide, w.screen().availableGeometry().width() - 32)
        for width in (575, max(575, wide), 575):
            w.resize(width, 510)
            self.app.processEvents()
            self.app.processEvents()
            self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
            self.assertEqual(w.grid.horizontalScrollBar().maximum(), 0)
            self.assertTrue(w.grid.verticalScrollBar().isVisible())
            self.assertEqual(w.grid.rowCount(), len(survey.BANDS))
            self.assertTrue(w.grid.item(16, 4).background().color().isValid())
            self.assertNotEqual(w.grid.item(16, 0).background(), w.grid.item(16, 4).background())
            first = w.grid.viewport().grab().toImage()
            self.app.processEvents()
            self.assertEqual(first, w.grid.viewport().grab().toImage())
