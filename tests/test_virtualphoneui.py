"""Exercise the virtual phone window with keyboard, pointer and no external services."""

import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from adamcontroller.theme import STYLE
from adamcontroller.virtualphone import SCENARIOS, guidance
from adamcontroller.virtualphoneui import VirtualPhoneDialog
from tests.qt_helpers import dispose_window


class VirtualPhoneUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if cls.app is None:
            cls.app = QApplication([])
            cls.app.setStyle("Fusion")
            if sys.platform == "win32":
                cls.app.setFont(QFont("Segoe UI", 10))
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.phone.PhoneServer.start",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        d = self.d = VirtualPhoneDialog()
        self.addCleanup(dispose_window, d)
        d.move(6, 2)
        d.show()
        d.activateWindow()
        QTest.qWait(30)

    def test_keyboard_popup_reaches_last_row_and_escape_preserves_choice(self):
        d = self.d
        for box in (d.scenario, d.side):
            with self.subTest(name=box.accessibleName()):
                box.setFocus()
                box.showPopup()
                QTest.qWait(30)
                view = box.view()
                self.assertTrue(view.isVisible())
                try:
                    QTest.keyClick(view, Qt.Key_End)
                    QTest.qWait(20)
                    self.assertEqual(view.currentIndex().row(), box.count() - 1)
                    last = view.visualRect(view.currentIndex())
                    self.assertTrue(view.viewport().rect().contains(last))
                    self.assertGreaterEqual(last.height(), view.fontMetrics().height())
                    width = max(
                        view.fontMetrics().horizontalAdvance(box.itemText(i))
                        for i in range(box.count())
                    )
                    self.assertGreaterEqual(view.viewport().width(), width + 16)
                    QTest.keyClick(view, Qt.Key_Return)
                    self.assertEqual(box.currentIndex(), box.count() - 1)
                    box.showPopup()
                    QTest.qWait(20)
                    QTest.keyClick(view, Qt.Key_Home)
                    QTest.keyClick(view, Qt.Key_Escape)
                    self.assertEqual(box.currentIndex(), box.count() - 1)
                finally:
                    box.hidePopup()
        d.run_button.setFocus()
        QTest.keyClick(d.run_button, Qt.Key_Space)
        self.assertIn("Blocked", d.result.text())
        self.assertIn("Desk / Right", d.trace.item(2, 2).text())
        QTest.keyClick(d, Qt.Key_Escape)
        self.assertFalse(d.isVisible())

    def test_every_scenario_clears_old_results_and_reset_is_idle(self):
        d = self.d
        for key, option in SCENARIOS.items():
            d.scenario.setCurrentIndex(d.scenario.findData(key))
            self.assertEqual(d.trace.rowCount(), 0)
            self.assertIn(option.hint, d.hint.text())
            QTest.mouseClick(d.run_button, Qt.LeftButton)
            self.assertTrue(d.result.text().startswith(option.expected))
            self.assertGreaterEqual(d.trace.rowCount(), 2)
        d.drift.setValue(-1000)
        self.assertEqual(d.trace.rowCount(), 0)
        QTest.mouseClick(d.reset_button, Qt.LeftButton)
        self.assertEqual((d.delay.value(), d.jitter.value(), d.drift.value()), (15, 8, 0))
        self.assertEqual(d.trace.rowCount(), 0)
        self.assertEqual(d.scenario.currentData(), "clean")

    def test_narrow_window_wraps_long_text_and_keeps_actions_reachable(self):
        d = self.d
        d.resize(560, 400)
        d.delay.setValue(400)
        d.jitter.setValue(300)
        d.drift.setValue(1000)
        area = d.findChild(QScrollArea)
        for key in ("late", "resume", "clock_step", "queue_spike"):
            with self.subTest(scenario=key):
                d.scenario.setCurrentIndex(d.scenario.findData(key))
                self.assertIn("virtual link only", d.timing.text())
                d.run_button.click()
                QTest.qWait(30)
                self.assertIn("Deliveries 1", d.result.text())
                self.assertEqual(d.timing.text().splitlines()[-1], guidance(key))
                if key != "late":
                    self.assertNotIn("Refresh the selection", d.timing.text())
                for item in (d.hint, d.result, d.timing):
                    self.assertGreaterEqual(item.height(), item.heightForWidth(item.width()))
                    area.ensureWidgetVisible(item, 0, 0)
                    self.assertTrue(item.visibleRegion().boundingRect().contains(item.rect()))
                for item in (d.run_button, d.reset_button):
                    self.assertTrue(item.visibleRegion().boundingRect().contains(item.rect()))
                for row in range(d.trace.rowCount()):
                    detail = d.trace.item(row, 2)
                    self.assertEqual(detail.toolTip(), detail.text())

    def test_unexpected_response_does_not_show_a_previous_delivery(self):
        d = self.d
        d.run_button.click()
        with patch("adamcontroller.virtualphoneui.simulate", side_effect=RuntimeError("private")):
            d.run_button.click()
        self.assertEqual(d.trace.rowCount(), 0)
        self.assertEqual(d.result.text(), "Simulation failed")
        self.assertNotIn("private", d.timing.text())
        d.run_button.click()
        self.assertIn("Delivered", d.result.text())
