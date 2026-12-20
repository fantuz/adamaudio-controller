"""Simulated discovery is isolated and navigable without a pointer."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.discoverylabui import DiscoveryLabDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class DiscoveryLabUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_popup_keyboard_and_selection(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.setStyleSheet(STYLE)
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
            d.setStyleSheet(STYLE)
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
