"""LED feedback must never precede, repeat or stand in for a verified gain change."""

import os
import tempfile
import time
import unittest
from struct import pack
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from adamcontroller.dialogs import Setup
from adamcontroller.protocol import ProtocolError, Speaker
from adamcontroller.sample import _class, _text
from adamcontroller.session import ControlOptions, Session, VirtualSpeaker
from adamcontroller.window import Controller


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.close)
        self.session.execute("demo")
        self.a, self.b = self.session.clients
        for s in (self.a, self.b):
            s.identify = Mock()
            s.set_level = Mock(wraps=s.set_level)

    def test_only_after_verification_then_once_per_step(self):
        observed = []

        def observe():
            observed.append(
                (
                    self.a.level(),
                    self.b.level(),
                    [t["status"] for t in self.session.stereo.last_trim],
                )
            )

        self.a.identify.side_effect = observe
        for delta in (-1, 1):
            self.assertEqual(self.session.execute("step", delta).confirmed, (0, 1))
        self.assertEqual(observed, [(-19, -18, ["Matched"] * 2), (-18, -17, ["Matched"] * 2)])
        self.assertEqual(self.b.identify.call_count, 2)

    def test_limits_noops_dim_poll_and_silent_mode(self):
        for action, val in (
            ("step", 0),
            ("set_level", -17),
            ("poll", None),
            ("set_dim", True),
            ("set_dim", False),
        ):
            self.assertFalse(self.session.execute(action, val).confirmed)
        self.assertEqual(
            self.session.execute("set_level", 0, options=ControlOptions(False)).confirmed, (0, 1)
        )
        self.assertFalse(self.session.execute("step", 1).confirmed)
        self.assertEqual(
            self.session.execute("set_level", -40, options=ControlOptions(False)).confirmed, (0, 1)
        )
        self.assertFalse(self.session.execute("step", -1).confirmed)
        self.a.identify.assert_not_called()
        self.b.identify.assert_not_called()

    def test_failed_and_late_mismatch_do_not_flash(self):
        for reads in ((-17, -17), (-17, -18, -17)):
            with self.subTest(reads=reads):
                self.a._level, self.b._level = -18, -17
                with patch.object(self.b, "level", side_effect=reads):
                    with self.assertRaises(RuntimeError):
                        self.session.execute("step", -1)
                self.a.identify.assert_not_called()
                self.b.identify.assert_not_called()

    def test_no_feedback_on_missed_write(self):
        self.b.set_level.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            self.session.execute("step", -1)
        self.a.identify.assert_not_called()
        self.b.identify.assert_not_called()

    def test_missed_led_ack_does_not_repeat_gain(self):
        self.a.identify.side_effect = TimeoutError()
        result = self.session.execute("step", -1)
        self.assertIn("Left", result.feedback_warning)
        self.assertTrue(result.enabled)
        self.a.set_level.assert_called_once_with(-19)
        self.b.set_level.assert_called_once_with(-18)
        self.a.identify.assert_called_once_with()
        self.b.identify.assert_called_once_with()

    def test_replaced_speaker_cannot_receive_feedback_after_first_flash(self):
        self.a.identify.side_effect = lambda: setattr(self.b, "serial", "replacement")
        results = []
        self.session.finished.connect(results.append)
        self.session.run("step", -1, 0)
        self.assertIn("identity changed", results[0].error)
        self.assertFalse(self.session.enabled)
        self.b.identify.assert_not_called()
        self.a.set_level.assert_called_once_with(-19)
        self.b.set_level.assert_called_once_with(-18)

    def test_individual_balance_only_signals_affected_channel(self):
        result = self.session.execute("trim_channel", (1, -1))
        self.assertEqual(result.confirmed, (1,))
        self.a.identify.assert_not_called()
        self.b.identify.assert_called_once_with()

    def test_illumination_is_independent_of_volume(self):
        self.assertEqual(self.session.execute("read_brightness").brightness, (128, 128))
        self.session.execute("set_brightness", 80)
        self.assertEqual(self.session.execute("read_brightness").brightness, (80, 80))
        for invalid in (0, -1, 256, True):
            with self.assertRaises(RuntimeError):
                self.session.execute("set_brightness", invalid)
        for c in (self.a, self.b):
            c.identify.assert_not_called()
            c.set_level.assert_not_called()
        self.session.execute("lock")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            self.session.execute("set_brightness", 60)

    def test_guarded_front_switch(self):
        speaker = object.__new__(Speaker)
        for role, cid, high in (
            ("Other", "1.1.1.4", 255),
            ("Front LED Brightness", "1.1.1.1.6", 255),
            ("Front LED Brightness", "1.1.1.4", 129),
            ("Front LED Brightness", "1.1.1.4", 255),
        ):
            speaker._call = Mock(
                side_effect=[
                    (1, _class(cid)),
                    (1, _text(role)),
                    (3, pack("!HHH", 128, 0, high)),
                    (0, b""),
                ]
            )
            if (role, cid, high) == ("Front LED Brightness", "1.1.1.4", 255):
                speaker.set_brightness(100)
                self.assertEqual(speaker._call.call_args.args, (0x03030079, 4, 2, b"\x00d"))
            else:
                with self.assertRaises(ProtocolError):
                    speaker.set_brightness(100)
                self.assertTrue(all(len(c.args) == 3 for c in speaker._call.call_args_list))


class FeedbackWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Controller(
            smoke=True, settings=QSettings(tmp.name + "/ui.ini", QSettings.IniFormat)
        )
        self.addCleanup(self.w.close)
        self.w.show()
        self.wait()

    def wait(self):
        deadline = time.monotonic() + 3
        while self.w.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertFalse(self.w.busy)
        self.app.processEvents()

    def test_midi_uses_verified_half_steps_and_locks(self):
        self.assertTrue(self.w.enabled)
        self.assertIsNone(self.w.midi.port)
        with patch.object(self.w.monitors[1], "flash") as flashed:
            self.w.midi.shortcut.emit("down")
            self.wait()
            flashed.assert_called_once()
            self.assertEqual(self.w.pair[1].level, -18)
            self.w.ceiling = -18
            self.w.paint_controls()
            self.w.midi.shortcut.emit("up")
            self.assertFalse(self.w.busy)
        for field, value in (("enabled", False), ("recovery", True), ("locked", True)):
            with patch.object(self.w, field, value), patch.object(self.w, "shortcut") as shortcut:
                self.w.midi.shortcut.emit("mute")
                shortcut.assert_not_called()
        with patch.object(self.w.midi, "editing", True):
            self.w.midi.shortcut.emit("sleep")
            self.assertFalse(self.w.busy)

    def test_switching_targets_detaches_midi(self):
        port = Mock()
        port.get_ports.return_value = ["Demo knob"]
        port.get_message.return_value = None
        with patch("adamcontroller.midi._open_input", return_value=port):
            self.w.midi.attach("Demo knob")
        self.assertIn("Connected", self.w.mapping.text())
        self.w.connect_pair(None)
        self.wait()
        port.close_port.assert_called_once()
        self.assertIsNone(self.w.midi.port)
        self.assertNotIn("Connected", self.w.mapping.text())

    def test_rebind_enabled_keyboard_shortcuts(self):
        mock = Mock()
        with patch.object(self.w, "integrations", mock):
            self.w.configure(True, False, False)
            mock.hotkeys.assert_called_once_with(True, 9)
            self.w.configure(True, False, False, 5)
            mock.hotkeys.assert_called_with(True, 5)
            self.assertEqual(self.w.first_key, 5)
            self.w.configure(True, False, False, 5)
            self.assertEqual(mock.hotkeys.call_count, 2)

    def test_single_real_ui_entry_locked_then_enabled_on_fake_device(self):
        monitor = VirtualSpeaker("test-right", -6)
        monitor.identify = Mock()
        monitor.set_level = Mock(wraps=monitor.set_level)
        setup = Setup(self.w)
        setup.single.setChecked(True)
        setup.fields[0].setEditText("192.0.2.17")
        with patch("adamcontroller.session.Speaker", return_value=monitor) as factory:
            setup.connect_pair()
            self.wait()
            factory.assert_called_once_with("192.0.2.17", 49494)
        self.assertTrue(self.w.live)
        self.assertFalse(self.w.enabled)
        self.assertTrue(self.w.monitors[1].frame.isHidden())
        self.assertFalse(self.w.monitors[0].blink.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.w.toggle_enabled()
            self.wait()
        self.w.monitors[0].blink.click()
        self.wait()
        monitor.set_level.assert_not_called()
        self.w.down.click()
        self.wait()
        monitor.set_level.assert_called_once_with(-7)
        self.assertEqual(monitor.identify.call_count, 2)

    def test_quick_clicks_stay_half_steps_and_reference_is_local(self):
        self.w.save_reference()
        self.assertEqual(self.w.reference, -17)
        with patch.object(self.w.monitors[1], "flash") as flashed:
            for _ in range(4):
                self.w.shortcut("down")
            self.wait()
            self.assertEqual(flashed.call_count, 4)
            self.assertEqual(self.w.pair[1].level, -21)
        self.w.restore_reference()
        self.wait()
        self.assertEqual(self.w.pair[1].level, -17)
        self.w.connect_pair(None)
        self.wait()
        self.assertIsNone(self.w.reference)

    def test_discard_gesture_on_external_voicing_change(self):
        self.w.pending = ("step", 4)
        self.w.dispatch("set_voicing", "UNR")
        self.wait()
        self.assertIsNone(self.w.pending)
        self.w.dispatch("set_voicing", "Ext")
        self.wait()
        self.assertEqual(self.w.pair[1].level, -17)

    def test_mute_takes_priority_during_balance_change(self):
        self.w.control("trim_channel", (1, -1))
        self.w.shortcut("mute")
        self.wait()
        self.assertTrue(all(c.mute for c in self.w.pair))
        self.assertIsNone(self.w.pending)

    def test_queued_mute_skips_brightness_prompt(self):
        with patch.object(self.w, "choose_brightness") as prompt:
            self.w.dispatch("read_brightness")
            self.w.shortcut("mute")
            self.wait()
            prompt.assert_not_called()
        self.assertTrue(all(c.mute for c in self.w.pair))
