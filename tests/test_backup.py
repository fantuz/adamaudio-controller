"""Portable backups and controller integration. All devices are synthetic."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.backplate import demo_defaults
from adamcontroller.backup import load_backup, save_backup
from adamcontroller.session import Session, VirtualSpeaker


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "panel.json"
        self.values = dict(demo_defaults(), bass=-2, treble=1, delay=99, alternate=1)
        save_backup(self.path, self.values, mode="Pure")

    def test_roundtrip(self):
        loaded = load_backup(self.path)
        self.assertEqual(loaded, self.values)
        self.assertEqual(loaded.mode, "Pure")
        self.assertEqual(loaded.model, "A7V")
        self.assertEqual(set(json.loads(self.path.read_text())["settings"]), set(demo_defaults()))

    def test_legacy_a7v_and_all_active_models_are_separate(self):
        old = self.path.read_bytes()
        save_backup(self.path, self.values, mode="Pure", model="A7V")
        self.assertEqual(self.path.read_bytes(), old)
        models = ("A4V", "A44H", "A7V", "A77H", "A8H")
        for source in models:
            save_backup(self.path, self.values, mode="Ext", model=source)
            doc = json.loads(self.path.read_bytes())
            self.assertEqual((doc["schema"], doc["model"]), (1, source))
            restored = load_backup(self.path, model=source)
            self.assertEqual((restored, restored.model), (self.values, source))
            for target in models:
                if source != target:
                    with self.subTest(source=source, target=target):
                        with self.assertRaisesRegex(ValueError, "different model"):
                            load_backup(self.path, model=target)
                        with self.assertRaisesRegex(ValueError, "relabeled"):
                            save_backup(self.path, restored, model=target)

    def test_variant_names_use_canonical_model_and_checksum_covers_model(self):
        save_backup(self.path, self.values, model="A8H Left")
        self.assertEqual(load_backup(self.path, model="A8H-R").model, "A8H")
        doc = json.loads(self.path.read_bytes())
        doc["model"] = "A77H"
        self.path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "checksum"):
            load_backup(self.path, model="A77H")

    def test_invalid_target_model_never_replaces_backup(self):
        for name in (None, "", "A7X", "Sub8 PRO", "Sub10 PRO", "Unknown A7V"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    save_backup(self.path, self.values, model=name)
                with self.assertRaises(ValueError):
                    load_backup(self.path, model=name)
        self.assertEqual(load_backup(self.path), self.values)

    def test_corrupt_or_incompatible(self):
        original = json.loads(self.path.read_text())
        for diff in (
            {"schema": True},
            {"model": "A8H"},
            {"extra": 2},
            {"sha256": "bad"},
            {"settings": dict(self.values, delay=20)},
            {"settings": {}},
            {"voicing": "unknown"},
        ):
            self.path.write_text(json.dumps(dict(original, **diff)))
            with self.assertRaises(ValueError):
                load_backup(self.path)
        for bad in (b'{"model":"A7V","model":"A7V"}', b"{", b" " * 20000):
            self.path.write_bytes(bad)
            with self.assertRaises(ValueError):
                load_backup(self.path)

    def test_invalid_and_failed_save_preserve_old_file(self):
        for diff in ({"delay": 1.5}, {"brightness": -1}, {"bass": True}, {"voicing": 2}):
            with self.assertRaises(ValueError):
                save_backup(self.path, dict(self.values, **diff))
        with patch.object(os, "replace", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                save_backup(self.path, demo_defaults())
        self.assertEqual(load_backup(self.path), self.values)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_demo_backup_restore_and_conflict(self):
        session = Session()
        self.addCleanup(session.close)
        session.execute("demo")
        orig = session.execute("panel_read", 0).panel
        save_backup(self.path, orig, mode="Ext")
        current = session.execute("panel_apply", (0, orig, {"delay": 42, "brightness": 210})).panel
        self.assertEqual(current["delay"], 42)
        self.assertEqual(session.execute("panel_read", 1).panel, orig)
        with self.assertRaises(ValueError):
            session.execute("panel_apply", (0, orig, {"delay": 33}))
        self.assertEqual(
            session.execute("panel_apply", (0, current, load_backup(self.path))).panel, orig
        )
        session.execute("set_voicing", "UNR")
        with self.assertRaises(ValueError):
            session.execute("panel_apply", (0, orig, {"delay": 20}))
        state = session.execute("panel_read", 0).panel
        session.execute("panel_apply", (0, state, {"treble": -1}))
        self.assertEqual(session.execute("inspect", (0, None)).snapshot.fields["Treble"], "Step -1")
        session.execute("lock")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            session.execute("panel_apply", (0, state, {}))

    def test_single_serial_bound_reads_and_lock(self):
        session = Session()
        self.addCleanup(session.close)
        s = VirtualSpeaker("demo-private", -3)
        with (
            patch("adamcontroller.session.Speaker", return_value=s),
            patch("adamcontroller.session.backplate.read", return_value=self.values) as read,
            patch("adamcontroller.session.backplate.apply") as write,
        ):
            session.execute("connect_single", ["192.0.2.9"])
            self.assertEqual(session.execute("panel_read", 0).panel, self.values)
            read.assert_called_once_with(s, validate=True)
            session.execute("panel_read", 0)
            read.assert_called_with(s, validate=False)
            with self.assertRaisesRegex(RuntimeError, "locked"):
                session.execute("panel_apply", (0, self.values, {"delay": 12}))
            session.execute("enable")
            s.serial = "different"
            with self.assertRaises(RuntimeError):
                session.execute("panel_apply", (0, self.values, {"delay": 12}))
            write.assert_not_called()
