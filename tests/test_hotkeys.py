"""Shortcut banks with simulated OS registration and no keyboard listeners."""

import os
import sys
import unittest
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller.dialogs import Options
from adamcontroller.platforms import Integrations


class ShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Skip the native Windows filter even on Windows hosts.
        with patch("adamcontroller.platforms.sys", platform="mock"):
            self.integration = Integrations(None)
        self.integration.user = Mock()
        self.addCleanup(self.integration.stop_keys)

    def test_windows_default_switch_and_disable(self):
        keys = self.integration
        keys.hwnd = 42
        keys.hotkeys(True)
        keys.hotkeys(True, 1)
        keys.hotkeys(True, 5)
        keys.hotkeys(False)
        self.assertEqual(
            keys.user.RegisterHotKey.call_args_list,
            [
                call(42, 0x57A0 + i, 0x4006, start + i)
                for start in (0x78, 0x70, 0x74)
                for i in range(4)
            ],
        )
        self.assertEqual(
            keys.user.UnregisterHotKey.call_args_list,
            [call(42, 0x57A0 + i) for i in range(4)] * 3,
        )
        self.assertFalse(keys.registered)

    def test_collision_releases_partial_bank(self):
        keys = self.integration
        keys.hwnd = 42
        keys.user.RegisterHotKey.side_effect = [True, True, False]
        with self.assertRaisesRegex(RuntimeError, r"Ctrl\+Shift\+F7"):
            keys.hotkeys(True, 5)
        self.assertEqual(
            keys.user.UnregisterHotKey.call_args_list,
            [call(42, 0x57A0), call(42, 0x57A1)],
        )
        self.assertFalse(keys.registered)

    def test_invalid_bank_never_registers(self):
        keys = self.integration
        keys.hwnd = 42
        for invalid in (True, 1.0, "5", None, -1, 2, 13):
            with self.subTest(first=invalid), self.assertRaises(ValueError):
                keys.hotkeys(True, invalid)
        keys.user.RegisterHotKey.assert_not_called()

    def test_pynput_shortcuts_emit_in_order_and_stop(self):
        keys = self.integration
        keyboard = Mock()
        events = []
        keys.events.shortcut.connect(events.append)
        with (
            patch.dict(sys.modules, {"pynput.keyboard": keyboard}),
            patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}),
        ):
            for first in (1, 5, 9):
                keys.hotkeys(True, first)
                controls = keyboard.GlobalHotKeys.call_args.args[0]
                self.assertEqual(len(controls), 4)
                for number in range(first, first + 4):
                    controls[f"<ctrl>+<shift>+<f{number}>"]()
            keys.hotkeys(False)
        self.assertEqual(events, ["down", "up", "mute", "dim"] * 3)
        self.assertEqual(keyboard.GlobalHotKeys.return_value.start.call_count, 3)
        self.assertEqual(keyboard.GlobalHotKeys.return_value.stop.call_count, 3)

    def test_settings_preview_defaults_and_saved_bank(self):
        owner = QWidget()
        self.addCleanup(owner.close)
        owner.ceiling, owner.dim_steps = 0, 24
        owner.blink = owner.beep = owner.keys = owner.auto = owner.hide_on_close = False
        owner.tray = None
        dlg = Options(owner)
        self.assertEqual(dlg.key_bank.currentData(), 9)
        for index, first in enumerate((1, 5, 9)):
            dlg.key_bank.setCurrentIndex(index)
            self.assertEqual(dlg.key_bank.currentData(), first)
            for offset, action in enumerate(("Level down", "Level up", "Mute", "Dim")):
                self.assertIn(f"F{first + offset} {action}", dlg.key_map.text())
            self.assertFalse(dlg.keys.isChecked())
        owner.first_key = 5
        self.assertEqual(Options(owner).key_bank.currentData(), 5)
        owner.first_key = 6
        self.assertEqual(Options(owner).key_bank.currentData(), 9)
