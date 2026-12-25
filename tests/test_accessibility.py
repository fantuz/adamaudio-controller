"""Keyboard-only Controller navigation and Qt feedback, using an isolated Demo session."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from adamcontroller.accessibility import KeyboardGuide
from adamcontroller.theme import STYLE
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window, press_focused


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch("adamcontroller.history._default_path", return_value=root / "history")
        )
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        settings = QSettings(str(root / "keys.ini"), QSettings.IniFormat)
        settings.setValue("demoModel", "A4V")
        settings.setValue("desktop/name0", "W" * 10)
        settings.setValue("desktop/name1", "R" * 10)
        settings.setValue("blink", False)
        self.w = w = Controller(smoke=True, settings=settings)
        self.addCleanup(dispose_window, w)
        w.timer.stop()
        w.show()
        self.wait()
        self.assertEqual(w.badge.text(), "DEMO")
        self.commands = []
        w.request.connect(lambda action, value, *_: self.commands.append((action, value)))

    def wait(self):
        deadline = time.monotonic() + 5
        while self.w.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(self.w.busy, self.w.note.text())
        self.app.processEvents()

    def key(self, key, modifier=Qt.NoModifier):
        press_focused(key, modifier)
        self.wait()

    def test_all_demo_profiles_announce_level_and_channel_changes(self):
        w = self.w
        for i, model in enumerate(("A4V", "A44H", "A7V", "A77H", "A8H")):
            with self.subTest(model=model):
                w.demo_picker.setFocus()
                if i:
                    self.key(Qt.Key_Space)
                    picker = w.demo_picker.dialog
                    self.assertIs(self.app.focusWidget(), picker.options)
                    self.key(Qt.Key_Down)
                    self.assertEqual(picker.options.currentRow(), i)
                    self.assertNotEqual(w.demo_model, model)
                    self.key(Qt.Key_Tab)
                    self.assertIs(self.app.focusWidget(), picker.confirm)
                    self.key(Qt.Key_Space)
                self.assertEqual(w.demo_model, model)
                self.assertFalse(w.live)
                self.key(Qt.Key_L, Qt.ControlModifier)
                self.assertIs(self.app.focusWidget(), w.fader)
                interface = QAccessible.queryAccessibleInterface(w.fader)
                self.assertEqual(interface.role(), QAccessible.Slider)
                self.assertIn("−8.5 dB", interface.text(QAccessible.Name))
                self.assertIn("0.5 dB", interface.text(QAccessible.Description))
                self.key(Qt.Key_Left)
                self.assertIn("−9.0 dB", interface.text(QAccessible.Name))
                self.assertEqual([c.level for c in w.pair], [-19, -18])
                for channel, alias, gain in zip(w.monitors, ("W", "R"), ("−9.5", "−9.0")):
                    self.assertIn(alias * 10, channel.blink.accessibleName())
                    self.assertIn(alias * 10, channel.more.accessibleName())
                    self.assertIn(model, channel.more.accessibleDescription())
                    self.assertIn(gain + " dB", channel.level.accessibleName())
                self.key(Qt.Key_Right)
                self.key(Qt.Key_Tab)
                self.assertIs(self.app.focusWidget(), w.mute)
                self.key(Qt.Key_Space)
                self.assertTrue(all(c.mute for c in w.pair))
                self.assertIn("Unmute", w.mute.accessibleName())
                self.assertIn("Muted", w.monitors[1].more.accessibleDescription())
                self.key(Qt.Key_Space)
                self.key(Qt.Key_Tab, Qt.ShiftModifier)
                self.assertIs(self.app.focusWidget(), w.fader)

    def test_tab_order_in_full_and_compact_view(self):
        w = self.w
        for compact in (False, True):
            if compact:
                w.toggle_view()
            start = w.full if compact else w.rear
            start.setFocus()
            stops = []
            for _ in range(30):
                current = self.app.focusWidget()
                self.assertIs(current.window(), w)
                self.assertTrue(current.isVisible() and current.isEnabled())
                self.assertNotIn(current, stops)
                stops.append(current)
                self.key(Qt.Key_Tab)
                if self.app.focusWidget() is start:
                    break
            self.assertIs(self.app.focusWidget(), start)
            expected = [w.tools, w.down, w.up, w.fader, w.mute, w.dim, w.sleep]
            self.assertEqual([item for item in stops if item in expected], expected)
            self.assertEqual(len(stops), 8 if compact else 22)

    def test_tools_window_navigation_reaches_all_enabled_actions(self):
        w = self.w
        w.tools.setFocus()
        self.key(Qt.Key_Space)
        dialog = self.app.activeModalWidget()
        self.assertIs(self.app.focusWidget(), dialog.search)
        self.assertEqual(set(w.tools.actions()), set(dialog.buttons))
        self.assertIn(w.guide_action, dialog.buttons)
        self.assertIn(w.readiness_action, dialog.buttons)
        reached = set()
        for _ in dialog.buttons:
            self.key(Qt.Key_Down)
            reached.add(self.app.focusWidget())
        self.assertEqual(
            reached,
            {
                widget
                for action, widget in dialog.buttons.items()
                if action.isEnabled() and action.isVisible()
            },
        )
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIs(self.app.focusWidget(), w.tools)
        self.assertEqual(self.commands, [])

    def test_guide_reflects_remapping_and_keeps_keys_local(self):
        w = self.w
        w.settings.setValue("shortcut/mute", "K")
        w.apply_desktop()
        w.rear.setFocus()
        self.key(Qt.Key_F1)
        guide = self.app.activeModalWidget()
        self.assertIsInstance(guide, KeyboardGuide)
        labels = []
        for item in guide.findChildren(QLabel):
            labels.append(item.text())
            self.assertTrue(guide.rect().contains(item.geometry()))
            self.assertGreaterEqual(item.height(), item.heightForWidth(item.width()))
        self.assertIn("K", labels)
        self.assertIn("+ or =", labels)
        self.assertIn("F6 / Shift+F6", labels)
        self.assertNotIn("M", labels)
        self.key(Qt.Key_K)
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.key(Qt.Key_F1)
        self.assertIs(self.app.activeModalWidget(), guide)
        self.assertIs(self.app.focusWidget().window(), guide)
        self.assertEqual(self.commands, [])
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIs(self.app.focusWidget(), w.rear)
        self.key(Qt.Key_K)
        self.assertEqual(self.commands, [("set_mute", True)])

    def test_arrow_steps_respect_balance_limit_and_input_scope(self):
        w = self.w
        w.ceiling = -17
        w.paint_controls()
        w.rear.setFocus()
        self.key(Qt.Key_Right)
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.key(Qt.Key_Right)
        self.key(Qt.Key_Left, Qt.ControlModifier)
        self.key(Qt.Key_End)
        w.fader.setSliderDown(True)
        w.fader.setValue(-20)
        self.key(Qt.Key_Left)
        self.assertIn("preview −10.0 dB", w.fader.accessibleName())
        self.assertEqual(self.commands, [])
        w.fader.setSliderDown(False)
        w.fader.commit.emit(-39)
        self.wait()
        self.assertEqual([c.level for c in w.pair], [-40, -39])
        self.assertNotIn("preview", w.fader.accessibleName())
        self.key(Qt.Key_Down)
        self.assertEqual(self.commands, [("set_level", -39)])
        self.key(Qt.Key_Up)
        self.assertEqual([c.level for c in w.pair], [-39, -38])

    def test_no_level_action_while_locked_busy_or_unavailable(self):
        w = self.w
        w.fader.setFocus()
        w.busy = "set_mute"
        self.key_while_busy(w.fader)
        w.busy = "poll"
        w.pending = ("lock", None)
        self.key_while_busy(w.fader)
        self.assertEqual(w.pending, ("lock", None))
        w.busy, w.pending = "", None
        w.enabled = False
        w.paint_controls()
        self.assertIn("locked", w.fader.accessibleDescription())
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.assertIsNot(self.app.focusWidget(), w.fader)
        self.key(Qt.Key_Minus)
        self.assertEqual(self.commands, [])
        w.enabled = True
        w.paint_controls()
        w.groups["voicing"]["Pure"].setFocus()
        self.key(Qt.Key_Space)
        self.assertIn("requires Ext", w.fader.accessibleDescription())
        self.assertIn("unavailable", w.fader.accessibleName())
        self.key(Qt.Key_L, Qt.ControlModifier)
        self.key(Qt.Key_Minus)
        self.assertEqual(self.commands, [("set_voicing", "Pure")])

    def key_while_busy(self, fader):
        QTest.keyClick(fader, Qt.Key_Up)
        self.assertEqual(self.commands, [])
        self.assertNotEqual((self.w.pending or (None,))[0], "step")

    def test_focus_cue_and_unchanged_frames_in_both_themes(self):
        w = self.w
        for light in (False, True):
            w.settings.setValue("desktop/light", light)
            w.settings.setValue("desktop/large", True)
            w.apply_desktop()
            w.setStyleSheet(STYLE + w.styleSheet())
            w.paint_controls()
            self.wait()
            for control in (w.fader, w.open_setup, w.groups["input"]["XLR"], w.demo_picker):
                w.rear.setFocus()
                self.wait()
                initial = control.grab().toImage()
                bounds = control.geometry()
                control.setFocus(Qt.TabFocusReason)
                self.wait()
                self.assertNotEqual(initial, control.grab().toImage(), control)
                self.assertEqual(bounds, control.geometry())
                focused = w.grab().toImage()
                for _ in range(3):
                    w.paint_controls()
                    self.wait()
                    self.assertIs(self.app.focusWidget(), control)
                    self.assertEqual(focused, w.grab().toImage())
        self.assertEqual(self.commands, [])
