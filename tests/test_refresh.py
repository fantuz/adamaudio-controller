"""A steady connection must not flash, invalidate a click or steal keyboard focus."""

import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QObject, QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.art import db
from adamcontroller.session import VirtualSpeaker
from adamcontroller.window import Controller


class WidgetEvents(QObject):
    def __init__(self, widgets):
        super().__init__()
        self.events = []
        for widget in widgets:
            widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.EnabledChange, QEvent.StyleChange, QEvent.FocusOut):
            self.events.append((obj, event.type()))
        return False


class RefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self):
        deadline = time.monotonic() + 4
        while self.w.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertFalse(self.w.busy)
        self.app.processEvents()

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.w = w = Controller(
            smoke=True, settings=QSettings(directory + "/test.ini", QSettings.IniFormat)
        )
        self.addCleanup(w.close)
        w.show()
        w.timer.stop()
        w.blink = False
        self.wait()
        self.speaker = VirtualSpeaker("TEST-LEFT", -16)
        with patch("adamcontroller.session.Speaker", return_value=self.speaker):
            w.connect_pair(["192.0.2.5"], use_positions=False)
            self.wait()
        self.assertTrue(w.live)
        self.reads = []
        w.request.connect(lambda action, *_: self.reads.append(action))

    def enable(self):
        self.w.dispatch("enable")
        self.wait()
        self.assertTrue(self.w.enabled)

    def test_open_rear_during_mute_waits_without_repainting_navigation(self):
        self.enable()
        w = self.w
        seen = WidgetEvents((w.open_setup, w.explore, w.rear, w.tools, w.enable))
        with patch("adamcontroller.panelui.PanelEditor") as dialog:
            w.mute.click()
            self.assertEqual(w.busy, "set_mute")
            w.rear.click()
            dialog.assert_not_called()
            self.wait()
            dialog.return_value.exec.assert_called_once()
        self.assertTrue(self.speaker.mute())
        self.assertEqual(seen.events, [])

    def test_lock_during_write_cancels_navigation_and_rejects_more_steps(self):
        self.enable()
        w = self.w
        self.reads.clear()
        with patch("adamcontroller.window.Setup") as setup:
            w.down.click()
            w.open_setup.click()
            self.assertEqual(w.pending[0], "dialog")
            w.enable.click()
            w.down.click()
            self.wait()
            setup.assert_not_called()
        self.assertEqual(self.reads, ["step", "lock"])
        self.assertFalse(w.enabled)
        self.assertIsNone(w.pending)

    def test_failed_write_discards_deferred_dialog(self):
        self.enable()
        w = self.w
        with (
            patch.object(self.speaker, "identity", side_effect=TimeoutError),
            patch("adamcontroller.window.Setup") as setup,
        ):
            w.down.click()
            w.open_setup.click()
            self.assertEqual(w.pending[0], "dialog")
            self.wait()
            setup.assert_not_called()
        self.assertFalse(w.enabled)
        self.assertIsNone(w.pending)

    def test_deferred_dialog_does_not_displace_queued_mute(self):
        self.enable()
        w = self.w
        self.reads.clear()
        with patch("adamcontroller.window.Setup") as setup:
            w.down.click()
            w.shortcut("mute")
            w.open_setup.click()
            self.wait()
            setup.assert_not_called()
        self.assertEqual(self.reads, ["step", "set_mute"])
        self.assertTrue(self.speaker.mute())

    def test_identical_timer_and_event_reads_preserve_controls_and_focus(self):
        w = self.w
        for enabled in (False, True):
            if enabled:
                self.enable()
            w.rear.setFocus()
            self.app.processEvents()
            controls = (w.rear, w.explore, w.open_setup, w.enable, w.tools)
            seen = WidgetEvents(controls + (w.badge, w.note, w.monitors[0].state))
            self.reads.clear()
            with patch.object(w, "paint_controls", wraps=w.paint_controls) as paint:
                for refresh in (w.poll, lambda: w.monitor_event(("TEST-LEFT",), {"level"}), w.poll):
                    refresh()
                    self.assertEqual(w.busy, "poll")
                    self.assertTrue(all(b.isEnabled() for b in controls))
                    self.wait()
                paint.assert_not_called()
            self.assertEqual(self.reads, ["poll"] * 3)
            self.assertEqual(seen.events, [])
            self.assertIs(w.focusWidget(), w.rear)

    def test_changed_live_values_render_once(self):
        self.enable()
        w = self.w
        self.speaker.set_level(-20)
        self.speaker.set_mute(True)
        with patch.object(w, "paint_controls", wraps=w.paint_controls) as paint:
            w.poll()
            self.wait()
            self.assertEqual(w.fader.value(), -20)
            self.assertEqual(w.display.text(), db(-20))
            self.assertTrue(w.mute.isChecked())
            w.poll()
            self.wait()
            self.assertEqual(paint.call_count, 1)

    def test_readonly_click_waits_for_fresh_identity_then_opens_once(self):
        w = self.w
        with patch("adamcontroller.window.Setup") as dialog:
            w.poll()
            w.open_setup.click()
            dialog.assert_not_called()
            self.wait()
            dialog.return_value.exec.assert_called_once()
        self.assertFalse(w.enabled)
        self.assertIsNone(w.pending)

    def test_lock_during_poll_discards_pending_level_and_blocks_more_gestures(self):
        self.enable()
        w = self.w
        w.poll()
        w.control("step", -1)
        w.enable.click()
        w.control("step", -1)
        self.wait()
        self.assertFalse(w.enabled)
        self.assertIsNone(w.pending)
        self.assertEqual(self.speaker.level(), -16)
        self.assertEqual(self.reads[-2:], ["poll", "lock"])

    def test_pending_mute_takes_priority_over_opening_a_dialog(self):
        self.enable()
        w = self.w
        with patch("adamcontroller.window.Setup") as dialog:
            w.poll()
            w.open_setup.click()
            w.shortcut("mute")
            self.wait()
            dialog.assert_not_called()
        self.assertTrue(self.speaker.mute())
        self.assertEqual(self.reads[-2:], ["poll", "set_mute"])

    def test_failed_read_locks_controls_and_drops_intent(self):
        self.enable()
        w = self.w
        with (
            patch("adamcontroller.window.Setup") as dialog,
            patch.object(self.speaker, "identity", side_effect=TimeoutError),
        ):
            w.poll()
            w.open_setup.click()
            self.wait()
            dialog.assert_not_called()
        self.assertFalse(w.enabled)
        self.assertFalse(w.fader.isEnabled())
        self.assertIsNone(w.pending)
        self.assertIsNone(w.pair)

    def test_fader_retains_release_value_during_write_and_intervening_poll(self):
        self.enable()
        w = self.w
        for value in (-20, -22):
            if value == -22:
                w.poll()
            w.fader.setSliderDown(True)
            w.fader.setValue(value)
            w.fader.setSliderDown(False)
            w.fader.commit.emit(value)
            self.assertEqual(w.fader.value(), value)
            self.assertEqual(w.display.text(), db(value))
            self.wait()
            self.assertEqual(w.pair[0].level, value)
            self.assertEqual(w.fader.value(), value)
        self.assertEqual(self.reads.count("set_level"), 2)

    def test_failed_fader_commit_cannot_leave_a_false_level(self):
        self.enable()
        w = self.w
        with patch.object(self.speaker, "set_level", side_effect=TimeoutError):
            w.fader.setSliderDown(True)
            w.fader.setValue(-21)
            w.fader.setSliderDown(False)
            w.fader.commit.emit(-21)
            self.wait()
        self.assertFalse(w.enabled)
        self.assertFalse(w.fader.isEnabled())
        self.assertEqual(w.display.text(), db(None))
        self.assertEqual(self.speaker.level(), -16)
