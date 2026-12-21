"""Check explicit, cancellable analysis and print preview with the Desktop in Demo."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller import multieq
from adamcontroller.multiequi import MultiEQDialog, ValidationDialog
from adamcontroller.project import Settings
from tests.qt_helpers import dispose_window


class ValidationUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for path in ("adamcontroller.audioio.audio_api", "socket.socket"):
            guard = self.enterContext(patch(path, side_effect=AssertionError(path)))
            self.addCleanup(guard.assert_not_called)
        self.dialog = MultiEQDialog(None, multieq.example()[:2], Settings())
        self.addCleanup(dispose_window, self.dialog)
        self.dialog.show()
        self.app.processEvents()

    def view(self):
        self.dialog.source.setCurrentIndex(self.dialog.source.count() - 1)
        view = ValidationDialog(self.dialog, self.dialog.sets[-1], Settings(), None)
        self.addCleanup(dispose_window, view)
        view.resize(575, 480)
        view.show()
        return view

    def test_profiles_bands_and_protected_report(self):
        self.assertFalse(self.dialog.validate.isEnabled())
        view = self.view()
        self.assertTrue(self.dialog.validate.isEnabled())
        start = time.monotonic()
        while view.timer.isActive() and time.monotonic() - start < 12:
            QTest.qWait(20)
        self.assertEqual(view.positions.rowCount(), 10)
        self.assertIn("Conflict", view.summary.text())
        self.assertIn("No correction", view.advice.text())
        self.assertIn("Demo", view.advice.text())
        self.assertIn("gets worse", view.reason.text())
        self.assertTrue(view.save.isEnabled())
        view.positions.setCurrentCell(5, 0)
        self.assertIn("Hz", view.detail.text())
        self.assertEqual(view.positions.item(5, 0).text(), "Worse")
        view.tabs.setCurrentIndex(1)
        self.assertGreater(view.bands.rowCount(), 10)
        self.assertIn("RMS", view.detail.text())
        view.tabs.setCurrentWidget(view.decision)
        self.assertEqual(view.decision.rowCount(), 2)
        self.assertIn("0.10 dB", view.detail.text())
        self.assertAlmostEqual(float(view.decision.item(1, 1).text().split()[0]), 0.437, delta=0.01)
        self.assertAlmostEqual(
            float(view.decision.item(1, 3).text().split()[0]), -1.254, delta=0.01
        )
        self.assertEqual(view.decision.item(1, 4).text(), "No")
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "comparison.html"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")) as choose:
            view.save.click()
            self.assertEqual(choose.call_args.kwargs["options"], QFileDialog.DontConfirmOverwrite)
            self.assertIn("Standard", path.read_text(encoding="utf8"))
            self.assertIn(view.advice.text(), path.read_text(encoding="utf8"))
            view.save.click()
            self.assertIn("preserved", view.note.text())

    def test_cancel_stops_pending_fits(self):
        view = self.view()
        view.reject()
        QTest.qWait(25)
        self.assertFalse(view.timer.isActive())
        self.assertIsNone(view.result)
        self.assertFalse(view.save.isEnabled())
        self.assertNotIn("Recommendation", view.advice.text())
