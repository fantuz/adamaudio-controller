"""Demo stereo checkpoints under failure, restart, reversal and recovery file imports."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from adamcontroller import presets
from adamcontroller.presets import Recall, load_preset
from adamcontroller.recovery import (
    Journal,
    journal_path,
    load_package,
    quarantine,
    save_journal,
    startup_notice,
    writer_lock,
)
from adamcontroller.session import Session


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No LAN")))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = self.root / "demo-recovery"
        self.package = self.root / "backup.json"
        self.path = journal_path(self.store, "A7V")
        self.session = Session(recovery_dir=self.store)
        self.addCleanup(self.session.close)
        self.session.execute("demo")
        self.initial = self.read()
        self.target = self.initial.current.copy("Personal studio")
        self.target.sides[0].update(brightness=30, level=-30, voicing="UNR", mute=True)
        self.target.sides[1].update(delay=52, level=-28)
        self.entry = Journal.begin(self.initial.current, self.target, recovering=False)

    def restart(self, model="A7V"):
        self.session.close()
        self.session = Session(recovery_dir=self.store)
        self.addCleanup(self.session.close)
        return self.session.execute("demo", model)

    def read(self):
        return self.session.execute("preset_read").preset

    def recall(self, reviewed, target, stop=False):
        return self.session.execute("preset_apply", Recall(reviewed, target, stop)).preset

    def interrupted(self):
        return self.recall(self.initial, self.target, True)

    def test_read_does_not_create_storage_or_spurious_notice(self):
        self.assertEqual(startup_notice(self.store, "A7V"), "")
        self.assertFalse(self.store.exists())
        self.assertIsNone(self.initial.journal)

    def test_invalid_model_never_creates_paths(self):
        for name in ("", None, "A8H/left", "Sub8 PRO", "../A7V", "a7v", {}):
            with self.subTest(name=name), self.assertRaises(ValueError):
                journal_path(self.store, name)
        self.assertFalse(self.store.exists())

    def test_new_demo_detects_pending_without_replaying(self):
        self.session.execute("step", -1)
        before = self.read()
        stopped = self.recall(before, self.target, True)
        self.assertEqual(stopped.journal.checkpoint.sides, stopped.current.sides)
        with patch("adamcontroller.stereo.Stereo._write", side_effect=AssertionError):
            result = self.restart()
            self.assertIn("Interrupted Demo", result.history_warning)
            preview = self.read()
            self.assertEqual(preview.current, self.initial.current)
            self.assertEqual(preview.backup.sides, before.current.sides)
            self.assertTrue(preview.interrupted)
            self.assertEqual(preview.journal.phase, "left")
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.recall(preview, self.target)
        restored = self.recall(preview, preview.backup)
        self.assertEqual(restored.current, before.current)
        self.assertFalse(restored.interrupted)
        self.assertFalse(self.restart().history_warning)

    def test_crash_in_another_process_leaves_recoverable_checkpoint(self):
        # Exit inside the lock, without Python cleanup or Session.close().
        script = """
import sys
from pathlib import Path
from unittest.mock import patch
from adamcontroller.presets import Recall
from adamcontroller.recovery import save_journal
from adamcontroller.session import Session
import os

def crash(path, entry):
    save_journal(path, entry)
    if entry.phase == "left":
        os._exit(23)

with patch("socket.socket", side_effect=AssertionError):
    s = Session(recovery_dir=Path(sys.argv[1]))
    s.execute("demo")
    s.execute("step", -1)
    reading = s.execute("preset_read").preset
    target = reading.current.copy()
    target.sides[0]["brightness"] = 15
    target.sides[1]["delay"] = 61
    with patch("adamcontroller.recovery.save_journal", crash):
        s.execute("preset_apply", Recall(reading, target))
"""
        temp = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script, str(self.store)],
            cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ, TMPDIR=temp, TEMP=temp, TMP=temp),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 23, proc.stderr.decode(errors="replace"))
        self.assertIn("Interrupted", self.restart().history_warning)
        reading = self.read()
        self.assertTrue(reading.interrupted)
        self.assertEqual(reading.journal.checkpoint.sides[0]["brightness"], 15)
        self.assertEqual(reading.journal.checkpoint.sides[1]["delay"], 0)
        restored = self.recall(reading, reading.backup)
        self.assertEqual(restored.current.sides[0]["level"], -19)
        self.assertFalse(restored.interrupted)

    def test_verified_checkpoint_and_before_pair_survive_restart(self):
        applied = self.recall(self.initial, self.target)
        self.assertFalse(self.restart().history_warning)
        reviewed = self.read()
        self.assertEqual(reviewed.journal, applied.journal)
        self.assertEqual(reviewed.journal.checkpoint.sides, self.target.sides)
        self.assertEqual(reviewed.backup.sides, self.initial.current.sides)
        self.assertEqual(reviewed.current, self.initial.current)
        self.assertEqual(
            self.recall(reviewed, reviewed.journal.checkpoint).current, applied.current
        )

    def test_matching_baseline_still_requires_confirmation(self):
        self.interrupted()
        self.restart()
        reading = self.read()
        self.assertEqual(reading.current.sides, reading.backup.sides)
        self.assertTrue(reading.interrupted)
        with patch("adamcontroller.stereo.Stereo._write", side_effect=AssertionError):
            self.assertFalse(self.recall(reading, reading.backup).interrupted)

    def test_recovery_respects_lowered_trim_ceiling(self):
        self.session.execute("step", 1)
        original = self.read()
        self.recall(original, self.target, True)
        self.restart()
        preview = self.read()
        with self.assertRaisesRegex(ValueError, "ceiling"):
            self.session.execute("preset_apply", Recall(preview, preview.backup), ceiling=-24)
        self.assertEqual(self.read(), preview)

    def test_live_pair_cannot_access_saved_demo_recovery(self):
        self.interrupted()
        saved = self.path.read_bytes()
        devices = list(self.session.clients)
        with (
            patch("adamcontroller.session.Speaker", side_effect=devices),
            patch(
                "adamcontroller.session.backplate.read", side_effect=lambda d, **kw: d.panel.copy()
            ),
            patch("adamcontroller.recovery.read_journal", side_effect=AssertionError),
            patch("adamcontroller.stereo.Stereo._write", side_effect=AssertionError),
        ):
            self.session.execute("connect", ["192.0.2.1", "192.0.2.2"])
            reading = self.read()
            self.assertIsNone(reading.journal)
            self.assertIsNone(reading.backup)
            self.session.execute("enable")
            with self.assertRaisesRegex(ValueError, "Demo"):
                self.recall(reading, self.initial.current)
        self.assertEqual(self.path.read_bytes(), saved)

    def test_crash_while_recovering_keeps_original_destination(self):
        self.session.execute("step", -1)
        original = self.read()
        stopped = self.recall(original, self.target, True)
        with patch("adamcontroller.presets._apply_side", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.recall(stopped, stopped.backup)
        self.restart()
        reviewed = self.read()
        self.assertTrue(reviewed.journal.recovering)
        self.assertEqual(reviewed.journal.phase, "prepared")
        self.assertEqual(reviewed.backup.sides, original.current.sides)
        self.assertEqual(self.recall(reviewed, reviewed.backup).current, original.current)

    def test_model_switch_keeps_pending_journals_separate(self):
        stopped = self.interrupted()
        for model in ("A4V", "A44H", "A77H", "A8H"):
            self.assertFalse(self.restart(model).history_warning)
            pair = self.read()
            self.assertIsNone(pair.journal)
            target = pair.current.copy()
            target.sides[1]["delay"] = 40
            self.assertFalse(self.recall(pair, target).interrupted)
        self.assertIn("Interrupted", self.restart().history_warning)
        self.assertEqual(self.read().journal, stopped.journal)

    def test_missing_demo_model_rejected_without_overwriting_pending_file(self):
        self.interrupted()
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "model"):
            self.restart("Unknown")
        self.assertEqual(self.path.read_bytes(), original)

    def test_default_session_journal_is_temporary(self):
        isolated = Session()
        self.addCleanup(isolated.close)
        isolated.execute("demo")
        pair = isolated.execute("preset_read").preset
        isolated.execute("preset_apply", Recall(pair, self.target, True))
        path = presets._journal_path(isolated)
        self.assertTrue(path.is_file())
        isolated.close()
        self.assertFalse(path.exists())
        self.assertFalse(self.store.exists())

    def test_concurrent_writer_blocks_recall(self):
        with writer_lock(self.path), self.assertRaisesRegex(OSError, "busy"):
            self.interrupted()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.read(), self.initial)

    def test_stale_read_after_other_session_recall(self):
        peer = Session(recovery_dir=self.store)
        self.addCleanup(peer.close)
        peer.execute("demo")
        previous = peer.execute("preset_read").preset
        self.interrupted()
        with self.assertRaisesRegex(ValueError, "changed"):
            peer.execute("preset_apply", Recall(previous, self.target))
        self.assertEqual(peer.execute("preset_read").preset.current, self.initial.current)

    def test_no_write_if_initial_checkpoint_cannot_be_saved(self):
        with (
            patch("adamcontroller.recovery.save_journal", side_effect=OSError("Disk full")),
            patch("adamcontroller.presets._apply_side", side_effect=AssertionError),
            self.assertRaisesRegex(OSError, "Disk full"),
        ):
            self.interrupted()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.read(), self.initial)

    def test_stop_before_right_if_second_checkpoint_cannot_be_saved(self):
        def fail(path, entry):
            if entry.phase == "left":
                raise OSError("No space")
            save_journal(path, entry)

        with patch("adamcontroller.recovery.save_journal", side_effect=fail):
            failed = self.recall(self.initial, self.target)
        self.assertTrue(failed.interrupted)
        self.assertEqual(failed.journal.phase, "prepared")
        self.assertIn("No space", failed.warning)
        self.assertEqual(failed.current.sides[1], self.initial.current.sides[1])
        self.assertEqual(failed.backup.sides, self.initial.current.sides)

    def test_last_checkpoint_failure_does_not_report_success(self):
        def fail(path, entry):
            if entry.phase == "verified":
                raise OSError("Journal unavailable")
            save_journal(path, entry)

        with patch("adamcontroller.recovery.save_journal", side_effect=fail):
            failed = self.recall(self.initial, self.target)
        self.assertTrue(failed.interrupted)
        self.assertEqual(failed.journal.phase, "left")
        self.assertEqual(failed.current.sides, self.target.sides)
        self.assertEqual(self.recall(failed, failed.backup).current, self.initial.current)

    def test_mismatched_and_redundant_checkpoints_block_progress(self):
        with self.assertRaisesRegex(RuntimeError, "readback"):
            self.entry.advance(self.target)
        complete = replace(self.entry, phase="verified")
        with self.assertRaisesRegex(ValueError, "complete"):
            complete.advance(self.target)

    def test_package_roundtrip_and_private_names_omitted(self):
        for entry in (
            self.entry,
            replace(self.entry, phase="left"),
            replace(self.entry, phase="verified"),
        ):
            save_journal(self.package, entry)
            self.assertEqual(entry, load_package(self.package, "A7V"))
            raw = self.package.read_text()
            for private in ("Personal studio", "DEMO-L", "DEMO-R", "serial", "address", "endpoint"):
                self.assertNotIn(private, raw)
            with self.assertRaises(ValueError):
                load_preset(self.package)

    def test_package_invalid_json_extra_key_duplicate_oversize_and_checksum(self):
        save_journal(self.package, self.entry)
        raw = self.package.read_bytes()
        for invalid in (
            b"\xff",
            b"{",
            b"[]",
            b" " * 16385,
            raw.replace(b'"schema":', b'"schema":1,"schema":'),
            raw.replace(b'"schema":', b'"schemaX":1,"schema":'),
            raw.replace(b'"prepared"', b'"left"'),
        ):
            self.package.write_bytes(invalid)
            with self.assertRaises(ValueError):
                load_package(self.package, "A7V")

    def test_recomputed_checksum_does_not_authorize_malformed_data(self):
        save_journal(self.package, self.entry)
        original = json.loads(self.package.read_bytes())
        for field, value in (
            ("format", "other"),
            ("schema", True),
            ("schema", 2),
            ("recovering", 0),
            ("phase", "maybe"),
            ("started", -1),
            ("started", True),
            ("before", {}),
            ("target", [1, 2]),
            ("before", []),
        ):
            doc = dict(original)
            doc.pop("sha256")
            doc[field] = value
            doc["sha256"] = presets._checksum(doc)
            self.package.write_text(json.dumps(doc))
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                load_package(self.package, "A7V")

    def test_recomputed_checksum_cannot_inject_models_or_invalid_levels(self):
        for invalid in ({"model": "A4V"}, {"level": None}, {"brightness": 256}, {"level": True}):
            save_journal(self.package, self.entry)
            data = json.loads(self.package.read_bytes())
            data.pop("sha256")
            data["target"][1].update(invalid)
            data["sha256"] = presets._checksum(data)
            self.package.write_text(json.dumps(data))
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                load_package(self.package, "A7V")

    def test_wrong_model_package_cannot_be_applied(self):
        save_journal(self.package, self.entry)
        with self.assertRaisesRegex(ValueError, "A7V"):
            load_package(self.package, "A8H")

    def test_failed_atomic_replace_preserves_prior_file(self):
        save_journal(self.package, self.entry)
        original = self.package.read_bytes()
        with (
            patch("adamcontroller.presets.os.replace", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            save_journal(self.package, replace(self.entry, phase="left"))
        self.assertEqual(self.package.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [self.package])

    def test_invalid_journal_blocks_writes_until_preserved_separately(self):
        self.store.mkdir()
        self.path.write_bytes(b"corrupt")
        self.assertIn("recovery file", self.restart().history_warning)
        reviewed = self.read()
        self.assertIn("blocked", reviewed.journal_error)
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.recall(reviewed, self.target)
        saved = quarantine(self.store, "A7V")
        self.assertEqual(saved.read_bytes(), b"corrupt")
        self.assertEqual(self.read(), self.initial)

    def test_valid_journal_cannot_be_quarantined(self):
        stopped = self.interrupted()
        with self.assertRaisesRegex(ValueError, "valid"):
            quarantine(self.store, "A7V")
        self.assertEqual(self.read().journal, stopped.journal)
