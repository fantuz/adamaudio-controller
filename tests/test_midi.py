"""Simulate RtMidi input on the Qt thread. Tests never open physical ports."""

import os
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from adamcontroller.midi import DIALS, Bindings, MidiController, MidiDialog, _open_input


class ButtonTests(unittest.TestCase):
    def test_buttons_are_edge_triggered_and_channel_specific(self):
        b = Bindings()
        self.assertEqual(b.receive([0x92, 64, 1], "mute"), "mute")
        self.assertIsNone(b.receive([0x92, 64, 127]))
        self.assertIsNone(b.receive([0x91, 64, 120]))
        self.assertIsNone(b.receive([0x82, 64, 75]))
        self.assertEqual(b.receive([0x92, 64, 48]), "mute")
        self.assertIsNone(b.receive([0x92, 64, 0]))
        self.assertEqual(b.receive([0x92, 64, 40]), "mute")
        self.assertIsNone(b.receive([0xB2, 64, 0], "dim"))
        self.assertEqual(b.receive([0xB2, 64, 80], "dim"), "dim")
        self.assertIsNone(b.receive([0xB2, 64, 127]))
        self.assertIsNone(b.receive([0xB2, 64, 63]))
        self.assertEqual(b.receive([0xB2, 64, 64]), "dim")

    def test_relative_encoder_one_tick_not_absolute_volume(self):
        for index, (up, down) in enumerate(DIALS):
            with self.subTest(index=index):
                b = Bindings()
                b.dial = index
                for status, value in ((0x90, 1), (0xB0, 0), (0xB0, 64)):
                    self.assertIsNone(b.receive([status, 5, value], "dial"))
                self.assertEqual(b.receive([0xB0, 5, up], "dial"), "dial")
                b = Bindings(b.save())
                for value in (up, up, down, down):
                    self.assertEqual(b.receive([0xB0, 5, value]), "up" if value == up else "down")
                self.assertIsNone(b.receive([0xB1, 5, up]))
                self.assertIsNone(b.receive([0xB0, 5, 126]))

    def test_invalid_and_system_data_ignored(self):
        b = Bindings()
        for message in (
            [],
            [0xF8],
            [0xF0, 7, 1],
            [0xE8, 0, 64],
            [0x93, 9, 0, 0],
            [0xB0, 120, 127],
            [0x80, 20, 60],
            [0x90, 128, 100],
            [0x90, 1, 128],
            [0x90, -1, 1],
            [0x90, 1, 0],
            [0x90, 1, True],
        ):
            self.assertIsNone(b.receive(message, "sleep"))
        self.assertEqual(b.commands, {})

    def test_duplicate_mapping_requires_explicit_clear(self):
        b = Bindings()
        b.receive([0xB0, 3, 127], "mute")
        b.receive([0xB0, 3, 0])
        with self.assertRaisesRegex(ValueError, "Already assigned"):
            b.receive([0xB0, 3, 127], "dial")
        self.assertEqual(b.commands, {"mute": (0xB0, 3)})

    def test_ignore_invalid_or_unknown_persisted_actions(self):
        for data in (
            "[",
            "null",
            '{"dial":0,"commands":{"launch":[144,5]}}',
            '{"dial":0,"commands":{"mute":[144,5],"dim":[144,5]}}',
            '{"dial":0,"commands":{"dial":[144,5]}}',
            '{"dial":true,"commands":{"up":[176,5]}}',
            '{"dial":1,"commands":{"up":[176,127]}}',
        ):
            self.assertEqual(Bindings(data).commands, {})


class MidiQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.factory = patch("adamcontroller.midi._open_input")
        self.fake = self.factory.start()
        self.addCleanup(self.factory.stop)
        self.port = Mock()
        self.port.get_ports.return_value = ["Knob", "Keys"]
        self.fake.return_value = self.port
        self.queue = deque()
        self.port.get_message.side_effect = lambda: self.queue.popleft() if self.queue else None
        self.settings = QSettings(str(Path(tmp.name) / "settings.ini"), QSettings.IniFormat)
        self.c = MidiController(self.settings)
        self.addCleanup(self.c.close)
        self.actions = []
        self.c.shortcut.connect(self.actions.append)

    def feed(self, *messages):
        self.queue.extend((list(msg), 0.0) for msg in messages)
        self.c._poll()

    def test_dialog_is_passive_and_learning_does_not_move_output(self):
        dlg = MidiDialog(self.c)
        self.addCleanup(dlg.close)
        self.fake.assert_not_called()
        dlg.scan.click()
        self.port.open_port.assert_not_called()
        dlg.devices.setCurrentIndex(1)
        dlg.connect_button.click()
        self.port.open_port.assert_called_once_with(1)
        self.c._quiet_until = 0
        self.c.editing = True
        dlg.lines["up"][1].click()
        self.feed([0x90, 10, 127], [0x90, 10, 0], [0x90, 10, 127], [0x90, 10, 0])
        self.assertIn("Note 10", dlg.lines["up"][0].text())
        self.assertFalse(self.actions)
        self.c.editing = False
        self.feed([0x90, 10, 10])
        self.assertEqual(self.actions, ["up"])
        dlg.lines["up"][2].click()
        self.feed([0x90, 10, 0], [0x90, 10, 10])
        self.assertEqual(self.actions, ["up"])
        dlg.connect_button.click()
        self.assertFalse(self.c.timer.isActive())
        self.port.close_port.assert_called_once()

    def test_startup_and_modal_messages_suppressed(self):
        self.c.attach("Knob")
        self.c.bindings.commands["mute"] = (0x90, 1)
        self.c._quiet_until = float("inf")
        self.feed([0x90, 1, 127])
        self.c._quiet_until = 0
        self.feed([0x90, 1, 127], [0x90, 1, 0])
        with patch.object(QApplication, "activeModalWidget", return_value=object()):
            self.feed([0x90, 1, 127], [0x90, 1, 0])
        self.assertEqual(self.actions, [])
        self.feed([0x90, 1, 127])
        self.assertEqual(self.actions, ["mute"])

    def test_reconnect_by_name_and_profile_separation(self):
        self.c.attach("Keys")
        self.c.bindings.commands["down"] = (0x9A, 50)
        self.c.save()
        self.c.close()
        self.c.attach("Knob")
        self.assertEqual(self.c.bindings.commands, {})
        self.port.get_ports.return_value = ["Keys", "Knob"]
        self.c.attach("Keys")
        self.port.open_port.assert_called_with(0)
        self.assertEqual(self.c.bindings.commands, {"down": (0x9A, 50)})

    def test_connection_errors_stay_disconnected(self):
        for listing in (["Keys", "Keys"], ["Knob"]):
            self.port.get_ports.return_value = listing
            with self.assertRaises(ValueError):
                self.c.attach("Keys")
            self.assertFalse(self.c.timer.isActive())
        self.port.open_port.assert_not_called()
        self.c.attach("Knob")
        self.port.get_message.side_effect = OSError("Gone")
        self.c._poll()
        self.assertFalse(self.c.timer.isActive())
        self.assertIsNone(self.c.port)
        self.assertFalse(self.actions)

    def test_paused_event_loop_discards_stale_commands(self):
        self.c.attach("Knob")
        self.c.bindings.commands["dial"] = (0xB0, 15)
        self.c._quiet_until = 0
        self.c._last_poll -= 10
        self.feed([0xB0, 15, 1], [0xB0, 15, 1])
        self.assertFalse(self.actions)
        self.feed([0xB0, 15, 127])
        self.assertEqual(self.actions, ["down"])

    def test_missing_optional_driver_keeps_keyboard_dialog_available(self):
        dlg = MidiDialog(self.c)
        self.addCleanup(dlg.close)
        self.fake.side_effect = _open_input
        with patch.dict("sys.modules", {"rtmidi": None}):
            dlg.scan.click()
        self.assertIn("RtMidi is unavailable", dlg.status.text())
        self.assertFalse(dlg.connect_button.isEnabled())
        self.assertIsNone(self.c.port)
