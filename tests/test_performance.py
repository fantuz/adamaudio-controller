"""Deterministic offscreen work counts for the response plot and Demo scheduler."""

import math
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from adamcontroller.projectui import ProjectDialog
from adamcontroller.studioplot import ResponsePlot
from adamcontroller.studiorooms import StudioDialog
from adamcontroller.timeline import Cue


class Performance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def plot(self):
        plot = ResponsePlot()
        self.addCleanup(plot.close)
        plot.resize(640, 320)
        hz = np.geomspace(20, 20000, 30001)
        before = np.zeros_like(hz)
        before[len(hz) // 2] = 14.25
        self.result = SimpleNamespace(
            hz=hz, before=before, target=-before, predicted=before / 2, after=before / 4
        )
        plot.render_result(self.result, False, (40, 500))
        return plot

    def test_thousand_mouse_moves_reuse_static_plot_and_read_original_samples(self):
        plot = self.plot()
        # The dense input has a narrow peak that the display grid misses.
        self.assertEqual(len(plot.x), 3000)
        self.assertEqual(max(plot.y[0]), 0)
        self.assertIn("Before +14.25", plot._hover_text(0.5))
        self.assertIn("Before +0.00", plot._hover_text(0.25))
        with patch.object(plot, "_draw_static", wraps=plot._draw_static) as draw:
            original = plot.grab().toImage()
            frame = QPixmap(original.size())
            frame.setDevicePixelRatio(original.devicePixelRatio())
            for i in range(1000):
                pos = QPointF(45 + 570 * i / 999, 100)
                event = QMouseEvent(
                    QEvent.MouseMove, pos, pos, Qt.NoButton, Qt.NoButton, Qt.NoModifier
                )
                self.app.sendEvent(plot, event)
                plot.render(frame)
            self.assertEqual(plot.hover, pos)
            self.assertNotEqual(frame.toImage(), original)
            self.app.sendEvent(plot, QEvent(QEvent.Leave))
            self.assertEqual(plot.grab().toImage(), original)
            self.assertEqual(draw.call_count, 1)

    def test_refresh_on_new_view_data_font_style_and_dpi_with_bounded_storage(self):
        plot = self.plot()
        with patch.object(plot, "_draw_static", wraps=plot._draw_static) as draw:
            plot.grab()
            plot.resize(641, 320)
            plot.grab()
            font = plot.font()
            font.setItalic(not font.italic())
            plot.setFont(font)
            plot.grab()
            self.app.sendEvent(plot, QEvent(QEvent.StyleChange))
            plot.grab()
            self.assertEqual(draw.call_count, 4)
            plot.render_result(self.result, True, (50, 400), ("Old", "New"))
            self.assertIn("New +3.56", plot._hover_text(0.5))
            for scale in (1, 1.25, 1.5, 2):
                surface = QPixmap(math.ceil(plot.width() * scale), math.ceil(plot.height() * scale))
                surface.setDevicePixelRatio(scale)
                with patch.object(plot, "devicePixelRatioF", return_value=scale):
                    with QPainter(surface) as painter:
                        plot._paint(painter)
                        plot._paint(painter)
                layer = plot._background[1]
                self.assertEqual(layer.size(), surface.size())
                self.assertEqual(layer.devicePixelRatio(), scale)
            self.assertEqual(draw.call_count, 8)
            with patch("adamcontroller.studioplot.MAX_PLOT_PIXELS", 1):
                plot.render_result(self.result, False, (20, 500))
                plot.grab()
                self.assertIsNone(plot._background)
                self.assertEqual(draw.call_count, 9)
            plot.render_result(None, False, (20, 500))
            self.assertIsNone(plot.hz)
            self.assertIsNone(plot.y)
            self.assertFalse(plot.traces)

    def timeline(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        owner = StudioDialog(path=root / "studio.json")
        self.addCleanup(owner.shutdown)
        self.addCleanup(owner.close)
        owner.choose(owner.studio.groups[0].id)
        dialog = ProjectDialog(owner)
        self.addCleanup(dialog.close)
        self.addCleanup(setattr, dialog, "dirty", False)
        dialog.example.click()
        dialog.tabs.setCurrentIndex(1)
        dialog.show()
        self.app.processEvents()
        return dialog

    def test_full_timeline_changes_only_status_cells_and_keeps_review_selection(self):
        d = self.timeline()
        initial = d.owner.studio.document()
        d.project.set_cues(tuple(Cue(i * 10, d.project.scenes[i % 2].id) for i in range(128)))
        d.clear_run()
        d.start.click()
        d.timer.stop()  # Advance simulated time independently of the test machine's speed.
        self.assertFalse(d.save.isEnabled())
        d.cues.selectRow(67)
        d.cues.setFocus()
        self.app.processEvents()
        description = d.cue_info.text()
        changes = []
        d.cues.cellChanged.connect(lambda row, col: changes.append((row, col)))
        with patch.object(d.cues, "update_rows", wraps=d.cues.update_rows) as rebuild:
            for second in range(1, 1271):
                previous = len(changes)
                d.advance(second)
                row = second // 10
                self.assertEqual(d.run.index, row + 1)
                if second % 10:
                    self.assertEqual(len(changes), previous)
                else:
                    self.assertEqual(
                        set(changes[previous:]),
                        {(row, 4), (row + 1, 4)} if row < 127 else {(row, 4)},
                    )
                    self.assertIs(d.focusWidget(), d.cues)
                    self.assertEqual(d.cues.currentRow(), 67)
                    self.assertEqual(d.cue_info.text(), description)
            rebuild.assert_not_called()
        self.assertIn("128 of 128", d.elapsed.text())
        self.assertIn("Complete", d.elapsed.text())
        self.assertTrue(d.save.isEnabled())
        self.assertTrue(all(d.cues.item(i, 4).toolTip() == "Applied" for i in range(128)))
        self.assertEqual(d.owner.studio.document(), initial)

    def test_delayed_ticks_stop_restart_and_drift_keep_statuses_current(self):
        d = self.timeline()

        def statuses():
            return [d.cues.item(row, 4).text() for row in range(d.cues.rowCount())]

        d.start.click()
        self.assertEqual(statuses(), ["Applied", "Next", "Waiting"])
        d.advance(10)
        self.assertEqual(statuses(), ["Applied"] * 3)
        d.start.click()
        self.assertEqual(statuses(), ["Applied", "Next", "Waiting"])
        d.stop.click()
        self.assertEqual(statuses(), ["Applied", "Waiting", "Waiting"])
        d.start.click()
        d.studio.apply(d.studio.groups[0].id, "mute", True)
        d.skip.click()
        self.assertEqual(statuses(), ["Applied", "Waiting", "Waiting"])
        self.assertFalse(d.timer.isActive())
        self.assertTrue(d.start.isEnabled())
        self.assertIn("Stopped", d.elapsed.text())
