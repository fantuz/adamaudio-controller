"""A Series history tests using isolated local files and synthetic devices."""

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from unittest.mock import patch

from adamcontroller.backplate import demo_defaults
from adamcontroller.history import History, history_serial


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "private" / "history.sqlite3"
        self.history = History(self.path)
        self.values = dict(demo_defaults(), bass=-2, treble=1, delay=46)
        self.serial = "TEST-RIGHT-0123456789"

    def record(self):
        return self.history.record(self.serial, "UNR", self.values, "Before edit")

    def test_model_and_serial_scope_preserves_legacy_history(self):
        legacy = self.record()
        self.assertEqual(history_serial("A7V", self.serial), self.serial)
        keys = [history_serial(name, self.serial) for name in ("A4V", "A44H", "A77H", "A8H")]
        self.assertEqual(len(set(keys)), 4)
        self.assertEqual(history_serial("A8H Right", self.serial), keys[-1])
        for key in keys:
            self.assertEqual(self.history.list(key), [])
            with self.assertRaises(ValueError):
                self.history.get(key, legacy.id)
            entry = self.history.record(key, "UNR", self.values, "Before edit")
            self.assertEqual(self.history.list(key), [entry])
            with self.assertRaises(ValueError):
                self.history.get(self.serial, entry.id)
        self.assertEqual(self.history.list(self.serial), [legacy])
        self.assertEqual(self.history.list("A4V:" + self.serial), [])
        self.assertNotIn(self.serial.encode(), self.path.read_bytes())
        for args in (("Sub10 PRO", "TEST"), ("A4V", ""), ("A44H", None), ("A8H", "A\0B")):
            with self.assertRaises(ValueError):
                history_serial(*args)

    def test_lazy_creation_persistence_and_detached_snapshots(self):
        with patch("adamcontroller.history._default_path", return_value=self.path):
            default = History()
        self.assertFalse(self.path.parent.exists())
        original = self.record()
        self.assertEqual(datetime.fromisoformat(original.created).tzinfo, timezone.utc)
        with self.assertRaises(FrozenInstanceError):
            original.mode = "Ext"
        self.values["bass"] = 0
        self.assertEqual(original.values["bass"], -2)
        self.assertEqual(default.get(self.serial, original.id), original)
        original.values["bass"] = 1
        self.assertEqual(self.history.list(self.serial)[0].values["bass"], -2)
        self.assertNotIn(self.serial.encode(), self.path.read_bytes())

    def test_serial_scope_newest_first_and_no_pruning(self):
        original = self.record()
        other = self.history.record("LEFT", "Pure", self.values, "Before restore")
        current = self.history.record(self.serial, "Ext", self.values, "Verified edit • delay")
        self.assertEqual(self.history.list(self.serial, 1), [current])
        self.assertEqual(self.history.list(self.serial), [current, original])
        self.assertEqual(self.history.list("LEFT"), [other])
        self.assertEqual(self.history.list("UNKNOWN"), [])
        with self.assertRaises(ValueError):
            self.history.get(self.serial, other.id)
        with self.assertRaises(ValueError):
            self.history.get(self.serial, 999)
        demo = History(self.path.with_name("demo.sqlite3"))
        self.assertEqual(demo.list(self.serial), [])

    def test_invalid_inputs_rejected_before_creating_file(self):
        for serial in ("", " ", None, 123, "bad\x00key"):
            with self.assertRaises(ValueError):
                self.history.record(serial, "UNR", self.values, "Before edit")
            with self.assertRaises(ValueError):
                self.history.list(serial)
            with self.assertRaises(ValueError):
                self.history.get(serial, 1)
        for mode, values, reason in (
            ("unknown", self.values, "Before edit"),
            (None, self.values, "Before edit"),
            ("Ext", {}, "Before edit"),
            ("UNR", dict(self.values, treble=True), "Before edit"),
            ("Pure", dict(self.values, delay=101), "Before edit"),
            ("Pure", self.values, " "),
            ("Pure", self.values, None),
        ):
            with self.assertRaises(ValueError):
                self.history.record(self.serial, mode, values, reason)
        for bad in (False, True, -5, 0, 1.5, 2**63):
            with self.assertRaises(ValueError):
                self.history.list(self.serial, bad)
            with self.assertRaises(ValueError):
                self.history.get(self.serial, bad)
        self.assertFalse(self.path.exists())

    def test_detects_changed_data_and_reassigned_monitor(self):
        original = self.record()
        other = self.history.record("LEFT", "Ext", self.values, "Before edit")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE history SET settings = ? WHERE id = ?",
                (json.dumps(demo_defaults()), original.id),
            )
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.history.get(self.serial, original.id)
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.history.list(self.serial)
        self.assertEqual(self.history.list("LEFT"), [other])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE history SET monitor = (SELECT monitor FROM history WHERE id = ?) "
                "WHERE id = ?",
                (original.id, other.id),
            )
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.history.get(self.serial, other.id)

    def test_metadata_and_checksum_damage(self):
        for column, value in (
            ("created", "2001-02-03T04:05:06+00:00"),
            ("mode", "Pure"),
            ("reason", "Verified edit"),
            ("checksum", "broken"),
            ("settings", b"garbage"),
        ):
            entry = self.record()
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute(f"UPDATE history SET {column} = ? WHERE id = ?", (value, entry.id))
            with self.assertRaisesRegex(ValueError, "Damaged"):
                self.history.get(self.serial, entry.id)

    def test_failed_insert_is_reported_and_rolled_back(self):
        old = self.record()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "CREATE TRIGGER blocked AFTER INSERT ON history "
                "BEGIN SELECT RAISE(ABORT, 'blocked'); END"
            )
        with self.assertRaisesRegex(OSError, "blocked"):
            self.record()
        self.assertEqual(self.history.list(self.serial), [old])

    def test_failed_commit_is_reported_and_rolled_back(self):
        old = self.record()
        # A shared reader lock permits BEGIN IMMEDIATE and INSERT, but blocks COMMIT.
        with closing(sqlite3.connect(self.path)) as reader:
            reader.execute("PRAGMA journal_mode = DELETE")
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM history").fetchall()
            connect = partial(sqlite3.connect, timeout=0.05)
            with patch("adamcontroller.history.sqlite3.connect", connect):
                with self.assertRaisesRegex(OSError, "locked"):
                    self.record()
        self.assertEqual(self.history.list(self.serial), [old])

    def test_unwritable_path_and_invalid_database(self):
        self.path.parent.write_text("blocked")
        with self.assertRaises(OSError):
            self.record()
        self.path.parent.unlink()
        self.path.parent.mkdir()
        self.path.write_bytes(b"invalid database")
        with self.assertRaises(OSError):
            self.record()
        self.assertEqual(self.path.read_bytes(), b"invalid database")

    def test_concurrent_connections_keep_all_rows(self):
        def save(index):
            return self.history.record(
                self.serial, "Pure", dict(self.values, brightness=index), f"Edit {index}"
            )

        with ThreadPoolExecutor(max_workers=4) as workers:
            entries = list(workers.map(save, range(16)))
        self.assertEqual(len({entry.id for entry in entries}), 16)
        self.assertEqual(self.history.list(self.serial), sorted(entries, key=lambda row: -row.id))
