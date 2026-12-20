"""Simulated discovery is isolated and navigable without a pointer."""

import os
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.discoverylabui import DiscoveryLabDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance


class DiscoveryLabUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def test_input_text_is_legible_on_both_desktop_palettes(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.show()
        for color in ("white", "#242426"):
            for spin in d.inputs.values():
                palette = spin.palette()
                palette.setColor(QPalette.Base, QColor(color))
                spin.setPalette(palette)
                spin.setValue(spin.maximum())
            self.app.processEvents()
            for spin in d.inputs.values():
                image = (
                    spin.grab(spin.lineEdit().geometry())
                    .toImage()
                    .convertToFormat(QImage.Format_RGBA8888)
                )
                pixels = np.frombuffer(image.constBits(), np.uint8).reshape(-1, 4)[:, :3]
                background = QColor(*np.median(pixels, axis=0).astype(int).tolist())
                text = QColor(*pixels[pixels.sum(axis=1).argmax()].tolist())
                self.assertGreaterEqual(
                    (luminance(text) + 0.05) / (luminance(background) + 0.05), 4.5
                )

    def test_popup_keyboard_and_selection(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.move(6, 2)
        d.show()
        QTest.qWait(30)
        for box in (d.scenario, d.adapter):
            box.setFocus()
            box.showPopup()
            QTest.qWait(30)
            view = box.view()
            try:
                self.assertTrue(view.isVisible())
                QTest.keyClick(view, Qt.Key_End)
                QTest.qWait(30)
                self.assertEqual(view.currentIndex().row(), box.count() - 1)
                self.assertTrue(
                    view.viewport().rect().contains(view.visualRect(view.currentIndex()))
                )
                QTest.keyClick(view, Qt.Key_Escape)
                self.assertEqual(box.currentIndex(), 0)
            finally:
                box.hidePopup()

    def test_keyboard_replay_and_frame_stability(self):
        with patch("socket.socket", side_effect=AssertionError) as net:
            d = DiscoveryLabDialog()
            self.addCleanup(dispose_window, d)
            d.show()
            d.activateWindow()
            QTest.qWait(60)
            self.assertTrue(d.scenario.hasFocus())
            self.assertIn("Verified read-only", d.status.text())
            QTest.keyClick(d.scenario, Qt.Key_End)
            self.assertIn("identity changed", d.advice.text())
            QTest.keyClick(d.scenario, Qt.Key_Tab)
            self.assertTrue(d.adapter.hasFocus())
            d.inputs["loss"].setValue(100)
            self.assertIn("Timeout", d.status.text())
            self.assertIn("Attempts 3", d.status.text())
            d.reset.click()
            self.assertIn("Verified read-only", d.status.text())
            for width in (575, 920, 575):
                d.resize(width, 550)
                QTest.qWait(35)
                self.assertLessEqual(d.width(), width)
                self.assertEqual(d.area.horizontalScrollBar().maximum(), 0)
                for field in (d.scenario, d.adapter, d.replay, d.reset, *d.inputs.values()):
                    self.assertTrue(field.accessibleName() or field.text())
                    self.assertTrue(field.parentWidget().rect().contains(field.geometry()))
                self.assertGreater(d.trace.viewport().height(), d.trace.rowHeight(0))
                before = d.grab().toImage()
                d.replay.click()
                QTest.qWait(35)
                self.assertEqual(before, d.grab().toImage())
            net.assert_not_called()
