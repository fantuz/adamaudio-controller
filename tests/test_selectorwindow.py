"""The visible selection only changes after a deliberate confirmation."""

import os
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import isValid

from adamcontroller.backplate import demo_defaults
from adamcontroller.dashboard import MonitorLog
from adamcontroller.panelui import PanelEditor
from adamcontroller.replayui import ReplayDialog
from adamcontroller.selectorwindow import ChoiceButton
from adamcontroller.stereo import Channel
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window, press_focused


class ChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.parent = QWidget()
        self.addCleanup(dispose_window, self.parent)
        self.parent.setStyleSheet(STYLE)
        self.parent.live = False
        self.parent.enabled = True
        self.parent.dispatch = Mock(return_value=True)
        self.parent.pair = tuple(
            Channel("A7V", slot, -18, False, False, "XLR", "Ext") for slot in ("L", "R")
        )

    def models(self):
        trigger = ChoiceButton("Demo model", "Switch simulated pair.", "Switch model")
        trigger.setParent(self.parent)
        trigger.addItems(["A4V", "A44H", "A7V", "A77H", "A8H"])
        trigger.setCurrentText("A7V")
        self.parent.show()
        self.app.processEvents()
        return trigger

    def open(self, trigger):
        trigger.setFocus()
        QTest.keyClick(trigger, Qt.Key_Space)
        self.app.processEvents()
        dialog = trigger.dialog
        self.assertIsNotNone(dialog)
        self.assertIs(self.app.activeModalWidget(), dialog)
        self.assertFalse(dialog.confirm.isEnabled())
        self.assertEqual(dialog.options.currentRow(), trigger.currentIndex())
        self.assertEqual(dialog.options.horizontalScrollBar().maximum(), 0)
        self.assertEqual(dialog.options.verticalScrollBar().maximum(), 0)
        return dialog

    def test_browsing_cancel_and_confirmation(self):
        trigger = self.models()
        activated = []
        trigger.textActivated.connect(activated.append)
        QTest.keyClick(trigger, Qt.Key_Down)
        wheel = QWheelEvent(
            QPointF(),
            QPointF(),
            QPoint(),
            QPoint(0, 120),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        self.app.sendEvent(trigger, wheel)
        self.assertEqual(trigger.currentText(), "A7V")
        d = self.open(trigger)
        QTest.keyClick(d.options, Qt.Key_Down)
        self.assertTrue(d.confirm.isEnabled())
        QTest.keyClick(d.options, Qt.Key_Escape)
        self.app.processEvents()
        self.assertIsNone(trigger.dialog)
        self.assertTrue(trigger.hasFocus())
        self.assertEqual(trigger.currentText(), "A7V")
        self.assertEqual(activated, [])
        d = self.open(trigger)
        QTest.keyClick(d.options, Qt.Key_Down)
        QTest.keyClick(d.options, Qt.Key_Return)
        self.assertIs(d.focusWidget(), d.confirm)
        self.assertEqual(activated, [])
        QTest.keyClick(d.confirm, Qt.Key_Return)
        self.assertEqual(activated, ["A77H"])
        self.assertEqual(trigger.currentText(), "A77H")

    def test_external_change_discards_pending_selection(self):
        trigger = self.models()
        d = self.open(trigger)
        d.options.setCurrentRow(3)
        trigger.setCurrentText("A8H")
        self.assertIsNone(trigger.dialog)
        self.assertEqual(trigger.currentText(), "A8H")

    def test_repeated_keyboard_close_deletes_dialog_before_next_open(self):
        trigger = self.models()
        for cycle in range(12):
            previous = trigger.currentIndex()
            dialog = self.open(trigger)
            self.assertIs(self.app.focusWidget(), dialog.options)
            next_row = len(trigger.choices) - 1 if previous == 0 else 0
            press_focused(Qt.Key_Home if next_row == 0 else Qt.Key_End)
            if cycle % 2:
                press_focused(Qt.Key_Escape)
            else:
                press_focused(Qt.Key_Return)
                self.assertIs(self.app.focusWidget(), dialog.confirm)
                self.assertEqual(trigger.currentIndex(), previous)
                press_focused(Qt.Key_Return)
            self.assertIsNone(trigger.dialog)
            self.assertIsNone(self.app.activeModalWidget())
            QCoreApplication.sendPostedEvents(dialog, QEvent.DeferredDelete)
            self.assertFalse(isValid(dialog))
            self.app.processEvents()
            self.assertIs(self.app.focusWidget(), trigger)
            self.assertEqual(trigger.currentIndex(), previous if cycle % 2 else next_row)

    def panel(self):
        d = PanelEditor(self.parent)
        self.addCleanup(d.hide)
        d.show()
        d.timer.stop()
        self.parent.dispatch.assert_called_once_with("panel_read", 0)
        reply = SimpleNamespace(
            panel=demo_defaults(), channels=self.parent.pair, enabled=True, error=""
        )
        d.results(reply)
        self.parent.dispatch.reset_mock()
        return d, reply

    def test_monitor_choice_suspends_polls_and_reads_selected_channel_once(self):
        panel, reply = self.panel()
        picker = self.open(panel.target)
        picker.options.setCurrentRow(1)
        panel.poll()
        self.parent.dispatch.assert_not_called()
        picker.cancel.click()
        self.assertEqual(panel.target.currentIndex(), 0)
        panel.poll()
        picker = self.open(panel.target)
        picker.options.setCurrentRow(1)
        picker.confirm.click()
        self.assertIsNone(panel.channel)
        self.parent.dispatch.assert_called_once_with("panel_read", 0)
        panel.results(reply)  # An old reply cannot populate the new target.
        self.assertIsNone(panel.channel)
        self.assertEqual(
            self.parent.dispatch.call_args_list, [call("panel_read", 0), call("panel_read", 1)]
        )
        panel.results(reply)
        self.assertIs(panel.channel, self.parent.pair[1])
        panel.fields["brightness"].slider.setValue(33)
        self.assertFalse(panel.target.isEnabled())

    def test_identity_change_cancels_open_monitor_picker(self):
        panel, reply = self.panel()
        panel.poll()
        picker = self.open(panel.target)
        picker.options.setCurrentRow(1)
        reply.channels = (replace(reply.channels[0], serial="different"), reply.channels[1])
        panel.results(reply)
        self.assertIsNone(panel.target.dialog)
        self.assertFalse(panel.target.isEnabled())
        self.assertEqual(panel.target.currentIndex(), 0)
        self.parent.dispatch.assert_called_once_with("panel_read", 0)

    def test_replay_speed_does_not_start_playback_or_change_while_busy(self):
        self.parent.monitor_log = MonitorLog()
        replay = ReplayDialog(self.parent)
        self.addCleanup(replay.close)
        replay.show()
        d = self.open(replay.speed)
        d.options.setCurrentRow(2)
        self.assertEqual(replay.speed.currentData(), 1)
        d.confirm.click()
        self.assertEqual(replay.speed.currentData(), 2)
        self.assertFalse(replay.timer.isActive() or replay.peers)
        d = self.open(replay.speed)
        d.options.setCurrentRow(0)
        replay.timer.start(60_000)
        replay.refresh()
        self.assertIsNone(replay.speed.dialog)
        self.assertFalse(replay.speed.isEnabled())
        self.assertEqual(replay.speed.currentData(), 2)
        replay.timer.stop()
        replay.rec.active = True
        replay.refresh()
        self.assertFalse(replay.speed.isEnabled())
