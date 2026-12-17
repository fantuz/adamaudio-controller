"""Exercise MIDI profile files and the actual draft controls without opening ports."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from adamcontroller.midi import ACTIONS, DIALS, Bindings, MidiController, MidiDialog
from adamcontroller.midiprofiles import MappingEditor, encode_profile, example, read_profile
from adamcontroller.theme import STYLE


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "midi.json"
        self.data = json.loads(encode_profile(example()))

    def invalid(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            read_profile(self.path)

    def test_export_only_portable_assignments(self):
        source = example()
        source.receive((0x90, 36, 127))
        data = json.loads(encode_profile(source))
        self.assertEqual(set(data), {"format", "version", "commands", "dial"})
        self.assertEqual(data["commands"]["down"], {"channel": 1, "type": "note", "number": 36})
        self.assertEqual(data["commands"]["dial"], {"channel": 1, "type": "cc", "number": 16})
        self.assertEqual(data["dial"], [1, 127])

    def test_every_channel_dial_pair_and_number_boundary(self):
        for channel in range(16):
            for i, (up, down) in enumerate(DIALS):
                with self.subTest(channel=channel, dial=i):
                    b = Bindings()
                    b.dial = i
                    b.assign("down", 0x90 + channel, 0)
                    b.assign("up", 0x90 + channel, 127)
                    b.assign("mute", 0xB0 + channel, 0)
                    b.assign("dial", 0xB0 + channel, 119)
                    self.path.write_text(encode_profile(b), encoding="utf-8")
                    result = read_profile(self.path)
                    self.assertEqual(result.commands, b.commands)
                    self.assertEqual(result.receive((0xB0 + channel, 119, up)), "up")
                    self.assertEqual(result.receive((0xB0 + channel, 119, down)), "down")

    def test_wrong_envelope_and_extra_fields(self):
        for change in (
            {"format": "other"},
            {"version": True},
            {"version": 1.0},
            {"version": 2},
            {"commands": []},
            {"gain": 40},
            {"device": "other"},
        ):
            self.invalid(self.data | change)
        for key in self.data:
            self.invalid({k: v for k, v in self.data.items() if k != key})

    def test_malformed_large_or_duplicate_json(self):
        for content in (
            b"",
            b"\x80",
            b"[",
            b"[" * 4000 + b"]" * 4000,
            b" " * 16384 + encode_profile(example()).encode(),
            b'{"version": 1,' + encode_profile(example()).encode()[1:],
            encode_profile(example())
            .replace('"channel": 1', '"channel": 2, "channel": 1')
            .encode(),
        ):
            self.path.write_bytes(content)
            with self.assertRaises(ValueError):
                read_profile(self.path)

    def test_bad_dial_modes(self):
        for dial in ([0, 1], [True, 127], [1.0, 65], "1/127", [65, 63, 0], None, 1):
            self.invalid(self.data | {"dial": dial})

    def test_invalid_keys_and_arbitrary_actions(self):
        cc = {"channel": 1, "type": "cc", "number": 1}
        for action in ("run", "gain", "volume", "identify", "power", "Up"):
            self.invalid(self.data | {"commands": {action: cc}})
        for change in (
            {"channel": 0},
            {"channel": 17},
            {"channel": True},
            {"channel": 1.0},
            {"type": "sysex"},
            {"type": []},
            {"number": -1},
            {"number": 120},
            {"number": 128, "type": "note"},
            {"number": False},
            {"number": 42.0},
            {"gain": 10},
        ):
            self.invalid(self.data | {"commands": {"mute": cc | change}})
        self.invalid(self.data | {"commands": {"dial": cc | {"type": "note"}}})
        self.invalid(self.data | {"commands": {"dial": cc, "up": cc}})

    def test_per_device_legacy_format_and_atomic_rejection(self):
        old = '{"commands":{"mute":[144,1],"dial":[179,0]},"dial":1}'
        self.assertEqual(Bindings(old).commands, {"mute": (144, 1), "dial": (179, 0)})
        self.assertEqual(Bindings(old).dial, 1)
        partial = Bindings(old.replace("[179,0]", "[144,1]"))
        self.assertEqual((partial.commands, partial.dial), ({}, 0))

    def test_manual_assignment_failure_retains_old_key(self):
        b = example()
        saved = b.save()
        for key in (("mute", 0x90, 36), ("mute", 0xB0, 120), ("dial", 0x90, 17), ("run", 0x90, 17)):
            with self.assertRaises(ValueError):
                b.assign(*key)
            self.assertEqual(b.save(), saved)


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "midi.json"
        self.settings = QSettings(str(self.path.with_suffix(".ini")), QSettings.IniFormat)
        self.open = self.enterContext(patch("adamcontroller.midi._open_input"))
        self.port = Mock()
        self.port.get_ports.return_value = ["Pads", "Keys"]
        self.port.get_message.return_value = None
        self.open.return_value = self.port
        self.c = MidiController(self.settings)
        self.addCleanup(self.c.close)
        self.actions = []
        self.c.shortcut.connect(self.actions.append)
        self.addCleanup(self.assertEqual, self.actions, [])

    def editor(self, connected=False):
        if connected:
            self.c.attach("Pads")
            self.c.bindings.assign("mute", 0x91, 12)
            self.c.save()
        d = MappingEditor(self.c)
        self.addCleanup(d.close)
        return d

    def test_main_dialog_entry_cancels_learning_and_summarises(self):
        dlg = MidiDialog(self.c)
        self.addCleanup(dlg.close)
        self.c.learning = "mute"

        def keep(d):
            self.assertIsNone(self.c.learning)
            d.sample.click()
            d.apply.click()
            return d.result()

        with patch.object(MappingEditor, "exec", keep):
            dlg.editor.click()
        self.assertIn("Offline draft kept", dlg.status.text())
        self.open.assert_not_called()
        self.assertEqual(Bindings(self.c.offline_draft).commands, example().commands)

    def test_example_offline_previews_every_action(self):
        d = self.editor()
        d.sample.click()
        for i, action in enumerate(ACTIONS):
            d.grid.selectRow(i)
            d.test.click()
            self.assertIn(ACTIONS["up" if action == "dial" else action], d.notice.text())
            self.assertIn("Nothing sent", d.notice.text())
        self.open.assert_not_called()
        self.assertFalse(self.c.timer.isActive())
        self.assertEqual(self.settings.allKeys(), [])
        self.assertEqual(self.c.bindings.commands, {})

    def test_manual_assignment_and_duplicate_keeps_both_rows(self):
        d = self.editor()
        d.channel.setValue(16)
        d.number.setValue(127)
        d.assign.click()
        self.assertEqual(d.draft.commands, {"down": (0x9F, 127)})
        d.grid.selectRow(1)
        d.assign.click()
        d.channel.setValue(16)
        d.number.setValue(127)
        d.assign.click()
        self.assertIn("Already assigned", d.notice.text())
        self.assertEqual(d.draft.commands, {"down": (0x9F, 127), "up": (0x90, 37)})
        d.clear.click()
        self.assertEqual(d.draft.commands, {"down": (0x9F, 127)})

    def test_test_message_uses_actual_draft_mapping_and_release_threshold(self):
        d = self.editor()
        d.kind.setCurrentText("CC")
        self.assertEqual(d.number.maximum(), 119)
        d.assign.click()
        d.grid.selectRow(1)
        d.kind.setCurrentText("CC")
        d.number.setValue(36)
        for value, expected in ((64, "−0.5 dB"), (127, "−0.5 dB"), (63, "release"), (0, "release")):
            d.value.setValue(value)
            d.test.click()
            self.assertIn(expected, d.notice.text())
        d.channel.setValue(2)
        d.test.click()
        self.assertIn("Unassigned", d.notice.text())

    def test_dial_ignores_other_values(self):
        d = self.editor()
        d.grid.selectRow(5)
        self.assertFalse(d.kind.isEnabled())
        self.assertEqual(d.kind.currentText(), "CC")
        d.assign.click()
        for i, (up, down) in enumerate(DIALS):
            d.dial.setCurrentIndex(i)
            for value, expected in (
                (up, "+0.5"),
                (down, "−0.5"),
                (64, "Ignored"),
                (126, "Ignored"),
            ):
                d.value.setValue(value)
                d.test.click()
                self.assertIn(expected, d.notice.text())
        self.assertEqual(self.c.bindings.dial, 0)

    def test_session_draft_survives_reopen_and_never_auto_applies(self):
        d = self.editor()
        d.sample.click()
        d.dial.setCurrentIndex(2)
        d.apply.click()
        again = self.editor()
        self.assertEqual(again.draft.commands, example().commands)
        self.assertEqual(again.draft.dial, 2)
        self.assertEqual(self.settings.allKeys(), [])
        self.c.attach("Keys")
        self.assertEqual(self.c.bindings.commands, {})
        self.assertEqual(self.editor().draft.commands, {})

    def test_export_import_preview_only_until_confirmed(self):
        d = self.editor()
        d.sample.click()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            d.export.click()
        self.assertEqual(read_profile(self.path).commands, example().commands)
        live = self.editor(True)
        original = self.settings.value(self.c.key)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            live.load.click()
        self.assertEqual(live.draft.commands, example().commands)
        self.assertIn("Note 12", live.grid.item(2, 1).text())
        self.assertIn("Note 38", live.grid.item(2, 2).text())
        live.reject()
        self.assertEqual(self.c.bindings.save(), original)
        self.assertEqual(self.settings.value(self.c.key), original)

    def test_offline_to_input_requires_opt_in_and_confirmation(self):
        work = self.editor()
        self.assertTrue(work.offline.isHidden())
        work.sample.click()
        work.apply.click()
        live = self.editor(True)
        self.assertFalse(live.offline.isHidden())
        self.assertEqual(live.draft.commands, {"mute": (0x91, 12)})
        live.offline.click()
        self.assertEqual(live.draft.commands, example().commands)
        self.assertEqual(self.c.bindings.commands, {"mute": (0x91, 12)})
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            live.apply.click()
        self.assertEqual(self.c.bindings.commands, example().commands)

    def test_failed_import_preserves_draft_and_input(self):
        d = self.editor(True)
        original = self.settings.value(self.c.key)
        d.sample.click()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            d.load.click()
            self.assertIn("Import failed", d.notice.text())
            self.path.write_text(encode_profile(example()).replace('"up"', '"unknown"'))
            d.load.click()
            self.assertIn("Import failed", d.notice.text())
        self.assertEqual(d.draft.commands, example().commands)
        self.assertEqual(self.settings.value(self.c.key), original)

    def test_cancel_is_default_and_preserves_current_settings(self):
        d = self.editor(True)
        original = self.settings.value(self.c.key)
        d.sample.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as ask:
            d.apply.click()
        self.assertEqual(ask.call_args.args[-1], QMessageBox.Cancel)
        self.assertEqual(self.c.bindings.save(), original)
        self.assertEqual(self.settings.value(self.c.key), original)

    def test_confirm_only_selected_device_preserves_held_buttons(self):
        d = self.editor(True)
        d.sample.click()
        d.dial.setCurrentIndex(2)
        self.c.bindings.receive((0x90, 36, 100))
        d.test.click()
        self.assertEqual(self.c.bindings.held, {(0x90, 36)})
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        self.assertEqual(self.c.bindings.commands, example().commands)
        self.assertIsNone(self.c.bindings.receive((0x90, 36, 100)))
        self.c.attach("Keys")
        self.assertEqual(self.c.bindings.commands, {})
        self.c.attach("Pads")
        self.assertEqual(self.c.bindings.commands, example().commands)
        self.assertEqual(self.c.bindings.dial, 2)

    def test_unplug_in_confirmation_does_not_save(self):
        d = self.editor(True)
        key = self.c.key
        original = self.settings.value(key)
        d.sample.click()

        def unplug(*args):
            self.c.close()
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", side_effect=unplug):
            d.apply.click()
        self.assertIn("changed", d.notice.text())
        self.assertEqual(self.settings.value(key), original)

    def test_reopened_input_same_name_or_other_edits_invalidate_draft(self):
        for reconnect in (True, False):
            d = self.editor(True)
            d.sample.click()
            if reconnect:
                self.c.attach("Pads")
            else:
                self.c.bindings.assign("up", 0x90, 10)
                self.c.save()
            old = self.settings.value(self.c.key)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                d.apply.click()
            self.assertIn("changed", d.notice.text())
            self.assertEqual(self.settings.value(self.c.key), old)

    def test_save_error_restores_prior_mapping(self):
        d = self.editor(True)
        original = self.settings.value(self.c.key)
        d.sample.click()
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
            patch.object(QSettings, "status", return_value=QSettings.AccessError),
        ):
            d.apply.click()
        self.assertIn("Cannot save", d.notice.text())
        self.assertEqual(self.c.bindings.save(), original)
        self.assertEqual(self.settings.value(self.c.key), original)

    def test_idle_render_and_size_remain_stable(self):
        d = self.editor()
        d.setStyleSheet(STYLE)
        d.show()
        d.sample.click()
        d.test.setFocus()
        d.test.click()
        QTest.qWait(60)
        size = d.size()
        first = d.grab().toImage()
        QTest.qWait(90)
        self.assertEqual(d.size(), size)
        self.assertEqual(d.grab().toImage(), first)
