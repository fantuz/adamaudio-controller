"""Exercise the offline comparison in compact and standard windows."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.diagnosticdiffui import DiagnosticComparison
from adamcontroller.networkhealth import sample_health
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class DiagnosticDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, demo=True):
        d = DiagnosticComparison(None, demo=demo)
        self.addCleanup(dispose_window, d)
        d.setStyleSheet(STYLE)
        d.show()
        self.app.processEvents()
        return d

    def test_example_filter_swap_and_clear(self):
        with patch("socket.socket", side_effect=AssertionError):
            d = self.make()
            self.assertFalse(d.export.isEnabled())
            d.demo.click()
            total = d.grid.rowCount()
            self.assertGreater(total, 30)
            self.assertIn("After · No search", d.context.toPlainText())
            d.changed.click()
            self.assertTrue(0 < d.grid.rowCount() < total)
            d.swap.click()
            self.assertIn("Before · No search", d.context.toPlainText())
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "example.csv"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                    d.export.click()
                    text = target.read_text(encoding="utf-8-sig")
                    self.assertIn("Synthetic reports only", text)
                    self.assertIn("Same", text)
                    d.export.click()
                    self.assertIn("exists", d.notice.text())
            d.clear()
            self.assertEqual(d.grid.rowCount(), 0)
            self.assertFalse(d.export.isEnabled())

    def test_cancel_failed_import_and_replacing_example(self):
        d = self.make()
        d.demo.click()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "network.json"
            sample_health().save(target)
            with patch.object(
                QFileDialog,
                "getOpenFileNames",
                side_effect=[([], ""), ([tmp], ""), ([str(target)], ""), ([str(target)], "")],
            ):
                d.load_before.click()
                self.assertTrue(d.simulated)
                d.load_after.click()
                self.assertIn("failed", d.notice.text())
                self.assertTrue(d.simulated)
                d.load_after.click()
                self.assertFalse(d.simulated or d.before or d.export.isEnabled())
                d.load_before.click()
                self.assertTrue(d.export.isEnabled())
                d.changed.click()
                self.assertEqual(d.grid.rowCount(), 0)

    def test_no_demo_and_small_layout(self):
        d = self.make(False)
        self.assertTrue(d.demo.isHidden())
        d.show_example()
        self.assertFalse(d.after)
        d.resize(540, 440)
        self.app.processEvents()
        for w in (d.load_before, d.load_after, d.export, d.changed, d.grid, d.context):
            if w in (d.grid, d.context):
                d.tabs.setCurrentWidget(w)
                self.app.processEvents()
            self.assertTrue(w.isVisible(), w)
            self.assertTrue(d.rect().contains(w.rect().translated(w.mapTo(d, w.rect().topLeft()))), w)
        self.assertFalse(d.load_before.geometry().intersects(d.load_after.geometry()))
        self.assertTrue(d.grid.accessibleName())
