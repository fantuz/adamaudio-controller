"""Exercise portable stereo files, verified recall and interrupted recovery without LAN I/O."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from adamcontroller.history import history_serial
from adamcontroller.presets import Recall, execute_preset, load_preset, save_preset
from adamcontroller.session import Session, VirtualSpeaker


class StereoPresetTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No network")))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "night.json"
        self.session = Session()
        self.addCleanup(self.session.close)
        self.start("A7V")

    def start(self, model):
        self.session.execute("demo", model)
        self.reading = self.read()
        self.target = self.reading.current.copy("Night")
        self.target.sides[0].update(
            input="RCA", voicing="Pure", level=-25, mute=True, delay=13, brightness=55, bass=1
        )
        self.target.sides[1].update(
            voicing="UNR", level=-24, desk=-1, presence=1, treble=-1, rear_leds=0, alternate=1
        )

    def read(self):
        return self.session.execute("preset_read").preset

    def apply(self, **kwargs):
        return self.session.execute(
            "preset_apply", Recall(self.reading, self.target, **kwargs)
        ).preset

    def test_portable_copy_does_not_leak_identity_or_mutate_source(self):
        save_preset(self.path, self.target)
        raw = self.path.read_text()
        for string in ("DEMO-L", "DEMO-R", "serial", "endpoint", "history"):
            self.assertNotIn(string, raw)
        self.assertEqual(load_preset(self.path), self.target)
        diff = self.reading.current.differences(self.target)
        self.assertIn((0, "level"), diff)
        self.assertIn((1, "voicing"), diff)
        self.assertNotIn((1, "input"), diff)
        self.assertEqual(self.read(), self.reading)

    def test_tamper_duplicate_fields_oversize_and_wrong_shape(self):
        save_preset(self.path, self.target)
        raw = self.path.read_text()
        data = json.loads(raw)
        for invalid in (
            raw.replace('"Night"', '"Changed"'),
            raw.replace('"input":', '"input": "XLR", "input":'),
            " " * 16385,
            "{",
            "null",
            json.dumps(data | {"unknown": 1}),
            json.dumps(data | {"schema": True}),
            json.dumps(data | {"left": []}),
        ):
            self.path.write_text(invalid)
            with self.assertRaises(ValueError):
                load_preset(self.path)

    def test_invalid_edits_and_failed_replace_leave_saved_file_intact(self):
        save_preset(self.path, self.target)
        for edit in (
            {"model": "Sub10 PRO"},
            {"model": "a7v"},
            {"input": "USB"},
            {"mute": 1},
            {"level": 1.0},
            {"level": True},
            {"level": -41},
            {"level": 13},
            {"voicing": "Unknown"},
            {"delay": 101},
            {"serial": "injected"},
        ):
            target = self.target.copy()
            target.sides[1].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                save_preset(self.path, target)
        for name in ("", "bad\nname", "x" * 65):
            with self.assertRaises(ValueError):
                self.target.copy(name)
        with patch("adamcontroller.presets.os.replace", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                save_preset(self.path, self.reading.current)
        self.assertEqual(load_preset(self.path), self.target)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_all_five_models_verify_both_sides_history_and_undo(self):
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H"):
            with self.subTest(model=model):
                self.start(model)
                applied = self.apply()
                self.assertFalse(applied.interrupted)
                self.assertEqual(applied.current.sides, self.target.sides)
                self.assertEqual(applied.backup.sides, self.reading.current.sides)
                self.assertEqual(applied, self.read())
                for channel in applied.channels:
                    key = history_serial(channel.model, channel.serial)
                    records = self.session.history.list(key)
                    self.assertEqual(records[-1].reason, "Before stereo recall")
                    self.assertEqual(records[-1].values["brightness"], 128)
                undo = self.session.execute("preset_apply", Recall(applied, applied.backup))
                self.assertEqual(undo.preset.current, self.reading.current)
                self.assertEqual(undo.preset.backup.sides, self.target.sides)

    def test_interruption_stays_visible_after_reopening_and_never_replays(self):
        stopped = self.apply(interrupt_after_left=True)
        self.assertTrue(stopped.interrupted)
        self.assertIn("left channel", stopped.warning)
        reopened = self.read()
        self.assertTrue(reopened.interrupted)
        self.assertEqual(reopened.current.sides[0], self.target.sides[0])
        self.assertEqual(reopened.current.sides[1], self.reading.current.sides[1])
        self.assertEqual(reopened.backup.sides, self.reading.current.sides)
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.session.execute("preset_apply", Recall(reopened, self.target))
        self.assertEqual(reopened, self.read())
        restored = self.session.execute("preset_apply", Recall(reopened, reopened.backup)).preset
        self.assertFalse(restored.interrupted)
        self.assertEqual(restored.current, self.reading.current)
        self.assertEqual(restored.backup.sides, reopened.current.sides)

    def test_failed_right_readback_preserves_both_baselines(self):
        with patch.object(self.session.clients[1], "set_level") as failed:
            result = self.apply()
        self.assertTrue(result.interrupted)
        self.assertIn("read back", result.warning)
        failed.assert_called_once()
        self.assertEqual(result.backup.sides, self.reading.current.sides)
        restored = self.session.execute("preset_apply", Recall(result, result.backup))
        self.assertEqual(restored.preset.current, self.reading.current)

    def test_no_writes_after_failed_backup_on_either_side_or_journal(self):
        for position in (1, 2):
            with self.subTest(blocked_insert=position):
                self.start("A7V")
                history = self.session.history
                keys = [history_serial(c.model, c.serial) for c in self.reading.channels]
                self.assertEqual(history.list(keys[0]), [])
                # Fail *after* the selected insert, including after a successful Left insert.
                with closing(sqlite3.connect(history.path)) as db:
                    db.execute(
                        "CREATE TRIGGER blocked AFTER INSERT ON history "
                        f"WHEN (SELECT count(*) FROM history) = {position} "
                        "BEGIN SELECT RAISE(ABORT, 'blocked snapshot'); END"
                    )
                with (
                    patch("adamcontroller.presets._apply_side") as apply_side,
                    patch("adamcontroller.presets.save_preset") as backup,
                    patch("adamcontroller.recovery.save_journal") as journal,
                    self.assertRaisesRegex(RuntimeError, "No change sent.*blocked snapshot"),
                ):
                    self.apply()
                apply_side.assert_not_called()
                backup.assert_not_called()
                journal.assert_not_called()
                for key in keys:
                    self.assertEqual(history.list(key), [])
                self.assertEqual(self.read(), self.reading)
        self.start("A7V")
        with (
            patch("adamcontroller.presets.save_preset", side_effect=OSError("Journal")),
            patch("adamcontroller.presets._apply_side") as apply_side,
            self.assertRaisesRegex(OSError, "Journal"),
        ):
            self.apply()
        apply_side.assert_not_called()
        self.assertEqual(self.read(), self.reading)

    def test_whole_pair_preflight_including_same_serial_replacement(self):
        for edit in ({"model": "A4V"}, {"level": 1}, {"level": None}, {"delay": -1}):
            target = self.target.copy()
            target.sides[1].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.session.execute("preset_apply", Recall(self.reading, target))
            self.assertEqual(self.read(), self.reading)
        right = self.session.clients[1]
        right.panel["brightness"] = 90
        with self.assertRaisesRegex(ValueError, "changed"):
            self.apply()
        right.model = "A4V"
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            self.apply()
        self.assertEqual(self.session.clients[0].input(), "XLR")

    def test_no_recall_when_dimmed_asleep_or_locked(self):
        self.session.execute("set_dim", True)
        self.reading = self.read()
        with self.assertRaisesRegex(ValueError, "Dim"):
            self.apply()
        self.session.execute("set_dim", False)
        self.session.execute("set_sleep", True)
        self.reading = self.read()
        with self.assertRaisesRegex(ValueError, "Wake"):
            self.apply()
        self.session.execute("lock")
        with self.assertRaises((RuntimeError, ValueError)):
            self.apply()

    def test_live_pair_can_export_and_compare_but_cannot_recall(self):
        devices = [
            VirtualSpeaker("PRIVATE-L", -22, "A44H"),
            VirtualSpeaker("PRIVATE-R", -19, "A8H"),
        ]
        with (
            patch("adamcontroller.session.Speaker", side_effect=devices),
            patch(
                "adamcontroller.session.backplate.read", side_effect=lambda d, **kw: d.panel.copy()
            ),
            patch("adamcontroller.session.backplate.apply", side_effect=AssertionError),
            patch("adamcontroller.stereo.Stereo._write", side_effect=AssertionError),
        ):
            self.session.execute("connect", ["192.0.2.4", "192.0.2.8"])
            self.session.execute("enable")
            current = self.read()
            self.assertFalse(self.session.enabled)
            self.assertEqual([s["model"] for s in current.current.sides], ["A44H", "A8H"])
            save_preset(self.path, current.current)
            self.assertNotIn("PRIVATE", self.path.read_text())
            self.session.execute("enable")
            plan = Recall(current, self.target)
            with self.assertRaises((ValueError, RuntimeError)):
                self.session.execute("preset_apply", plan)
            with self.assertRaisesRegex(RuntimeError, "Demo"):
                execute_preset(self.session, "preset_apply", plan)
            self.assertEqual(self.read(), current)
