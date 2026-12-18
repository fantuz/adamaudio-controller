"""Exercise bank changes and sequences using only drafts, fake ports and temporary settings."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from adamcontroller.midi import ACTIONS, BANKS, DIALS, MappingBanks, MidiController, MidiDialog
from adamcontroller.midiprofiles import (
    MappingEditor,
    SequenceDialog,
    encode_banks,
    encode_profile,
    example,
    read_banks,
    read_profile,
    simulate_sequence,
)
from adamcontroller.theme import STYLE


class BankTests(unittest.TestCase):
    def test_legacy_settings_default_to_a_and_inactive_conflicts_reject_all(self):
        legacy = example().save()
        banks = MappingBanks.load(legacy)
        self.assertEqual(banks.active, "A")
        self.assertEqual(banks.save(), legacy)
        banks.slots["C"].assign("dim", 0x90, 36)
        encoded = banks.save()
        self.assertEqual(MappingBanks.load(encoded).save(), encoded)
        data = json.loads(encoded)
        data["banks"]["C"]["commands"]["mute"] = [0x90, 36]
        for invalid in (
            json.dumps(data),
            encoded.replace('"active": "A"', '"active": "Z"'),
            encoded.replace('"A":', '"B":'),
            legacy.replace('"dial": 0', '"dial": 0, "dial": 1'),
        ):
            with self.assertRaises(ValueError):
                MappingBanks.load(invalid)

    def test_all_banks_export_is_bounded_and_has_no_activation_or_held_state(self):
        banks = MappingBanks()
        for i, key in enumerate(BANKS):
            b = example()
            b.dial = i % len(DIALS)
            b.receive((0x90, 36, 127))
            banks.slots[key] = b
        banks.active = "D"
        text = encode_banks(banks)
        self.assertLess(len(text.encode("utf-8")), 16 * 1024)
        self.assertEqual(set(json.loads(text)), {"format", "version", "banks"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.json"
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                read_profile(path)
            for key, b in read_banks(path).items():
                # Portable files sort action keys. Compare all assignments and dial values.
                self.assertEqual(b.data(), banks.slots[key].data())
                self.assertFalse(b.held or b.wait_for_release)
            for invalid in (
                text.replace('"C":', '"D":'),
                text.replace('"D":', '"E":'),
                text.replace('"version": 2', '"version": 2, "active": "B"'),
                text.replace('"commands":', '"commands": null, "commands":'),
                text.replace('"dial": [', '"dial": false, "unexpected": ['),
                text.replace('"number": 36', '"number": 38'),
                " " * 16384 + text,
                encode_profile(example()),
            ):
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_banks(path)

    def test_sequence_uses_line_level_edge_rules_without_touching_draft(self):
        draft = example()
        draft.assign("dim", 0xBF, 119)
        draft.receive((0x90, 38, 127))
        for action, values in (("mute", "1,127,off,10,0"), ("dim", "64 127 63 64 0")):
            rows = simulate_sequence(draft, draft.commands[action], values)
            self.assertEqual(
                [r[2] for r in rows],
                [
                    ACTIONS[action],
                    "Held · no repeat",
                    "Button release",
                    ACTIONS[action],
                    "Button release",
                ],
            )
        self.assertEqual(draft.held, {(0x90, 38)})
        for i, (up, down) in enumerate(DIALS):
            draft.dial = i
            rows = simulate_sequence(draft, draft.commands["dial"], f"{up} {up} {down} 64")
            self.assertEqual(
                [r[2] for r in rows],
                [ACTIONS["up"], ACTIONS["up"], ACTIONS["down"], "Ignored dial value"],
            )
        self.assertEqual(simulate_sequence(draft, (0x90, 127), "1")[0][2], "Unassigned key")

    def test_invalid_sequence_is_rejected_without_partial_results(self):
        for values in ("", "128", "-1", "127 off", "1 2b", "127 " * 33, "1.0", "0x22", "1٢"):
            with self.assertRaises(ValueError):
                simulate_sequence(example(), (0xB0, 16), values)


class BankDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(tmp) / "draft.json"
        self.settings = QSettings(str(self.path.with_suffix(".ini")), QSettings.IniFormat)
        self.open = self.enterContext(patch("adamcontroller.midi._open_input"))
        self.open.return_value.get_ports.return_value = ["Pads", "Keys"]
        self.open.return_value.get_message.return_value = None
        self.c = MidiController(self.settings)
        self.addCleanup(self.c.close)
        self.actions = []
        self.c.shortcut.connect(self.actions.append)
        self.addCleanup(self.assertEqual, self.actions, [])

    def editor(self):
        d = MappingEditor(self.c)
        self.addCleanup(d.close)
        return d

    def test_delayed_first_poll_after_switch_drains_press_until_release(self):
        with patch("adamcontroller.midi.monotonic", return_value=10.0) as clock:
            self.c.attach("Pads")
            banks = MappingBanks()
            banks.active = "B"
            banks.current.assign("mute", 0x90, 38)
            self.c.install(banks)
            self.assertEqual(self.c._last_poll, 10.0)
            self.assertEqual(self.c._quiet_until, 10.35)
            press = ([0x90, 38, 127], 0)
            release = ([0x80, 38, 0], 0)
            self.open.return_value.get_message.side_effect = [
                press,
                None,
                press,
                None,
                release,
                press,
                None,
            ]
            clock.return_value = 10.4
            self.c._poll()
            self.assertEqual(self.c.bindings.held, {(0x90, 38)})
            self.assertEqual(self.actions, [])
            clock.return_value = 10.425
            self.c._poll()
            self.assertEqual(self.actions, [])
            clock.return_value = 10.45
            self.c._poll()
            self.assertEqual(self.actions.pop(), "mute")

    def test_full_queue_drain_stays_silent_until_empty_and_never_learns(self):
        with patch("adamcontroller.midi.monotonic", return_value=10.0) as clock:
            self.c.attach("Pads")
            self.c.learning = "sleep"
            self.open.return_value.get_message.side_effect = [
                *[([0x90, key, 127], 0) for key in range(33)],
                None,
                ([0x80, 32, 0], 0),
                ([0x90, 32, 127], 0),
                None,
            ]
            clock.return_value = 10.4
            self.c._poll()
            clock.return_value = 10.425
            self.c._poll()
            self.assertEqual(self.c.bindings.commands, {})
            self.assertEqual(self.c.learning, "sleep")
            clock.return_value = 10.45
            self.c._poll()
            self.assertEqual(self.c.bindings.commands, {"sleep": (0x90, 32)})

    def test_independent_offline_banks_switch_only_on_explicit_selection(self):
        d = self.editor()
        d.setStyleSheet(STYLE)
        d.show()
        d.sample.click()
        d.bank.setCurrentIndex(1)
        self.assertEqual(d.draft.commands, {})
        d.grid.selectRow(2)
        d.number.setValue(36)
        d.assign.click()
        d.dial.setCurrentIndex(2)
        self.assertEqual(d.banks.active, "A")
        d.activate.click()
        d.bank.setCurrentIndex(0)
        self.assertEqual(d.draft.commands, example().commands)
        self.assertEqual(d.dial.currentIndex(), 0)
        d.apply.click()
        again = self.editor()
        self.assertEqual(again.bank.currentData(), "B")
        self.assertEqual(again.dial.currentIndex(), 2)
        self.assertEqual(again.draft.commands, {"mute": (0x90, 36)})
        again.bank.setCurrentIndex(2)
        again.sample.click()
        again.activate.click()
        again.reset.click()
        self.assertEqual(again.banks.active, "B")
        self.assertFalse(again.banks.slots["C"].commands)
        self.open.assert_not_called()
        self.assertEqual(self.settings.allKeys(), [])

    def test_import_all_retains_selection_and_malformed_last_bank_preserves_edits(self):
        d = self.editor()
        d.sample.click()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            d.export_all.click()
        d.reset.click()
        d.bank.setCurrentIndex(1)
        d.activate.click()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")):
            d.import_all.click()
            self.assertEqual(d.banks.active, "B")
            self.assertEqual(d.banks.slots["A"].commands, example().commands)
            d.sample.click()
            data = json.loads(self.path.read_text(encoding="utf-8"))
            data["banks"]["D"]["commands"]["external"] = {}
            self.path.write_text(json.dumps(data), encoding="utf-8")
            previous = d.banks.save()
            d.import_all.click()
            self.assertIn("Import failed", d.notice.text())
            self.assertEqual(d.banks.save(), previous)
            self.path.write_text(encode_profile(example()), encoding="utf-8")
            d.bank.setCurrentIndex(2)
            d.load.click()
            self.assertEqual(d.draft.commands, example().commands)
            self.assertEqual(d.banks.active, "B")
        self.open.assert_not_called()

    def test_sequence_window_uses_selected_key_and_invalidates_stale_results(self):
        d = self.editor()
        d.sample.click()
        d.grid.selectRow(5)
        seen = []

        def check(dialog):
            seen.append(dialog.results.item(2, 2).text())
            dialog.values.setText("1 2 128")
            seen.append(dialog.results.rowCount())
            dialog.run.click()
            seen.append(dialog.notice.text())
            dialog.values.setText("127")
            dialog.run.click()
            seen.append(dialog.results.item(0, 2).text())

        with patch.object(SequenceDialog, "exec", check):
            d.sequence.click()
        self.assertEqual(
            seen,
            [ACTIONS["down"], 0, "Check value 3. Use 0–127 or off for Note Off.", ACTIONS["down"]],
        )
        self.open.assert_not_called()

    def test_apply_switch_guards_held_input_and_restores_per_port(self):
        self.c.attach("Pads")
        self.c.bindings.assign("mute", 0x90, 36)
        self.c.save()
        d = self.editor()
        d.bank.setCurrentIndex(1)
        d.sample.click()
        d.activate.click()
        self.assertEqual(self.c.banks.active, "A")
        self.c.bindings.receive((0x90, 36, 127))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        self.assertEqual(self.c.banks.active, "B")
        self.assertFalse(self.c.bindings.held)
        self.assertIsNone(self.c.bindings.receive((0x90, 36, 127)))
        self.assertIsNone(self.c.bindings.receive((0x80, 36, 100)))
        self.assertEqual(self.c.bindings.receive((0x90, 36, 127)), "down")
        outer = MidiDialog(self.c)
        self.addCleanup(outer.close)
        self.assertIn("BANK   B", outer.bank_label.text())
        outer.dial.setCurrentIndex(1)
        outer.lines["sleep"][2].click()
        self.c.attach("Keys")
        self.assertEqual(self.c.banks.active, "A")
        self.assertFalse(self.c.bindings.commands)
        self.c.attach("Pads")
        self.assertEqual(self.c.banks.active, "B")
        self.assertEqual(self.c.bindings.dial, 1)
        self.assertNotIn("sleep", self.c.bindings.commands)
        self.assertFalse(self.c.bindings.held)
        self.assertEqual(self.c.banks.slots["A"].commands, {"mute": (0x90, 36)})

    def test_cc_held_across_switch_cannot_act_as_dial_until_released(self):
        self.c.attach("Pads")
        self.c.bindings.assign("dim", 0xB0, 16)
        self.c.bindings.receive((0xB0, 16, 127))
        d = self.editor()
        d.bank.setCurrentIndex(2)
        d.sample.click()
        d.activate.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertIsNone(self.c.bindings.receive((0xB0, 16, 127)))
        self.assertIsNone(self.c.bindings.receive((0xB0, 16, 1)))
        self.assertEqual(self.c.bindings.receive((0xB0, 16, 127)), "down")

    def test_inactive_bank_change_or_settings_change_invalidates_review(self):
        self.c.attach("Pads")
        self.c.save()
        for external in (False, True):
            d = self.editor()
            d.bank.setCurrentIndex(1)
            d.activate.click()
            if external:
                self.settings.setValue(self.c.key, example().save())
            else:
                self.c.banks.slots["D"].assign("mute", 0x90, 38)
            previous = self.settings.value(self.c.key)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                d.apply.click()
            self.assertIn("changed", d.notice.text())
            self.assertEqual(self.c.banks.active, "A")
            self.assertEqual(self.settings.value(self.c.key), previous)

    def test_another_instance_changed_inactive_bank_before_review(self):
        self.c.attach("Pads")
        self.c.bindings.assign("mute", 0x90, 38)
        self.c.save()
        original = self.c.banks.save()
        updated = MappingBanks.load(original)
        updated.slots["D"].assign("sleep", 0x90, 40)
        other = QSettings(self.settings.fileName(), QSettings.IniFormat)
        other.setValue(self.c.key, updated.save())
        other.sync()
        d = self.editor()
        d.sample.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertIn("changed", d.notice.text())
        self.assertEqual(self.c.banks.save(), original)
        self.assertEqual(self.settings.value(self.c.key), updated.save())
        self.c.attach("Pads")
        self.assertEqual(self.c.banks.save(), updated.save())
        d = self.editor()
        d.sample.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        self.assertEqual(self.c.banks.slots["D"].commands, {"sleep": (0x90, 40)})
        self.assertEqual(self.c.saved_setting, self.settings.value(self.c.key))

    def test_stale_clear_disconnects_without_overwriting_other_instance(self):
        self.c.attach("Pads")
        self.c.bindings.assign("sleep", 0x90, 40)
        self.c.save()
        key = self.c.key
        outer = MidiDialog(self.c)
        self.addCleanup(outer.close)
        self.settings.setValue(key, example().save())
        outer.lines["sleep"][2].click()
        self.assertIn("changed", outer.status.text())
        self.assertIsNone(self.c.port)
        self.assertEqual(self.settings.value(key), example().save())

    def test_invalid_saved_selection_stops_before_port_open(self):
        self.c.attach("Pads")
        self.settings.setValue(self.c.key, '{"version": 2, "active": "Z", "banks": {}}')
        self.c.close()
        self.open.reset_mock()
        with self.assertRaises(ValueError):
            self.c.attach("Pads")
        self.assertIsNone(self.c.port)
        self.assertFalse(self.c.timer.isActive())
        self.open.assert_not_called()
