"""Project Library persistence, corruption and offline recovery (temporary files only)."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from adamcontroller import library
from adamcontroller.backplate import demo_defaults
from adamcontroller.backup import save_backup
from adamcontroller.library import Library
from adamcontroller.projects import Project
from adamcontroller.studio import Studio


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.lib = Library(self.root / "library")
        self.src = self.root / "desk.json"
        save_backup(self.src, demo_defaults(), mode="UNR")
        self.original = self.src.read_bytes()
        self.studio = self.root / "other.json"
        Project(Studio()).save(self.studio)

    def test_initial_copy_metadata_discovery_and_isolation(self):
        desk = self.lib.add(self.src, title="Über", tags=["Studio 2"], favorite=True)
        room = self.lib.add(self.studio)
        self.assertEqual((desk.kind, desk.models, desk.revision), ("Backup", ("A7V",), 1))
        self.assertEqual(self.lib.entries(), [room, desk])
        self.assertEqual(self.lib.entries("üBER", model="A7V", favorite=True), [desk])
        self.assertEqual(self.lib.entries("studio 2"), [desk])
        self.assertEqual(self.lib.entries(kind="Studio"), [room])
        self.assertEqual(self.lib.entries(model="A8H", kind="Backup"), [])
        self.assertEqual(self.lib.entries("%"), [])
        self.assertNotEqual(self.lib.path(desk.uid), self.src)
        self.assertEqual(self.lib.path(desk.uid).read_bytes(), self.original)
        self.assertEqual(self.lib.status(desk.uid), "Current")
        updated = self.lib.update(desk.uid, title="Named", tags=(), favorite=False)
        self.assertEqual(Library(self.lib.root).entries("NAMED"), [updated])
        self.assertEqual(self.lib.entries(favorite=True), [])
        self.assertEqual(self.lib.entries("studio 2"), [])
        self.assertEqual(self.src.read_bytes(), self.original)
        with patch.object(library, "_read", side_effect=AssertionError):
            self.assertEqual(self.lib.entries(), [room, updated])

    def test_capture_outside_edits_and_restore_to_new_file_only(self):
        entry = self.lib.add(self.src)
        save_backup(self.src, dict(demo_defaults(), brightness=40))
        modified = self.src.read_bytes()
        self.assertEqual(self.lib.status(entry.uid), "Changed")
        v = self.lib.checkpoint(entry.uid, "For dusk")
        self.assertEqual(self.lib.versions(entry.uid)[0], v)
        self.assertEqual(v.rev, 2)
        self.assertEqual(self.lib.status(entry.uid), "Current")
        self.assertEqual(self.lib.path(entry.uid).read_bytes(), modified)
        with self.assertRaises(ValueError):
            self.lib.restore(entry.uid, 1, self.src)
        self.assertEqual(self.src.read_bytes(), modified)
        self.src.unlink()
        self.assertEqual(self.lib.status(entry.uid), "Missing")
        with self.assertRaises(OSError):
            self.lib.checkpoint(entry.uid, "Missing")
        copy = self.lib.restore(entry.uid, 1, self.root / "restored.json")
        self.assertEqual(copy.read_bytes(), self.original)
        with self.assertRaises(ValueError):
            self.lib.relink(entry.uid, copy)
        self.assertEqual(self.lib.get(entry.uid).source, str(self.src))
        latest = self.lib.restore(entry.uid, 2, self.root / "latest.json")
        self.lib.relink(entry.uid, latest)
        self.assertEqual(self.lib.status(entry.uid), "Current")

    def test_foreign_revision_or_bad_inputs_preserve_previous_item(self):
        item = self.lib.add(self.src)
        before = list(self.lib.root.glob("copies/*.json"))
        damaged = self.root / "bad.json"
        damaged.write_bytes(b"{")
        for path in (self.studio, damaged, self.root, "//share/unknown"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.lib.checkpoint(item.uid, "Bad", path=path)
        self.assertEqual(self.lib.get(item.uid), item)
        self.assertEqual(list(self.lib.root.glob("copies/*.json")), before)
        with self.assertRaises(ValueError):
            self.lib.restore(item.uid, 1, self.lib.root / "invalid.json")
        for value in (-1, 0, 2, 1.0, True, "1", 2**64):
            with self.assertRaises(ValueError):
                self.lib.path(item.uid, value)
        with self.assertRaises(ValueError):
            self.lib.path("../desk")
        with patch.object(library, "MAX_BYTES", len(self.original) - 1):
            with self.assertRaises(ValueError):
                self.lib.add(self.src)

    def test_rename_label_and_capacity_limits(self):
        tags = tuple(f"Tag {i}" for i in range(16))
        item = self.lib.add(self.src, title="a" * 120, tags=tags)
        for invalid in (
            {"title": " "},
            {"title": "a" * 121},
            {"favorite": 1},
            {"tags": "abc"},
            {"tags": ("same", "Same")},
            {"tags": tags + ("one",)},
            {"tags": ("b" * 33,)},
            {"title": "hi\nworld"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.lib.add(self.src, **invalid)
        for text in ("", "\n", "x" * 121):
            with self.assertRaises(ValueError):
                self.lib.checkpoint(item.uid, text)
        with patch.object(library, "MAX_ENTRIES", 2):
            with self.assertRaises(ValueError):
                self.lib.import_group([self.src, self.studio])
            self.lib.add(self.src)
            with self.assertRaises(ValueError):
                self.lib.add(self.src)

    def test_index_rebuild_without_originals(self):
        item = self.lib.add(self.src, tags=("Near",))
        self.src.unlink()
        self.lib.index_path.write_bytes(b"broken search index")
        with self.assertRaises(OSError):
            self.lib.entries()
        self.assertEqual(self.lib.path(item.uid).read_bytes(), self.original)
        self.assertEqual(self.lib.rebuild(), 1)
        self.assertEqual(self.lib.entries("near"), [item])
        self.lib.index_path.unlink()
        self.assertEqual(self.lib.entries(), [item])
        self.assertEqual(self.lib.status(item.uid), "Missing")

    def test_bad_copy_cannot_replace_valid_destination_or_remove_good_history(self):
        uid = self.lib.add(self.src).uid
        save_backup(self.src, dict(demo_defaults(), desk=-1))
        self.lib.checkpoint(uid, "Later")
        self.lib.path(uid).write_bytes(self.original)
        self.assertEqual(self.lib.status(uid), "Damaged")
        with self.assertRaises(ValueError):
            self.lib.restore(uid, 2, self.root / "invalid.json")
        self.assertFalse((self.root / "invalid.json").exists())
        with self.assertRaises(ValueError):
            self.lib.prune(uid, 1)
        self.assertEqual(self.lib.path(uid, 1).read_bytes(), self.original)

    def test_damaged_version_metadata_blocks_history(self):
        uid = self.lib.add(self.src).uid
        with closing(sqlite3.connect(self.lib.root / "records.sqlite3")) as db, db:
            db.execute("UPDATE versions SET label='untrusted'")
        with self.assertRaises(ValueError):
            self.lib.versions(uid)
        with self.assertRaises(ValueError):
            self.lib.path(uid)

    def test_prune_keeps_numbers_and_shared_copies(self):
        uid = self.lib.add(self.src).uid
        duplicate = self.lib.duplicate(uid)
        self.assertNotEqual(duplicate.uid, uid)
        self.assertEqual(self.lib.status(duplicate.uid), "Detached")
        with patch.object(library, "MAX_VERSIONS", 2):
            save_backup(self.src, dict(demo_defaults(), delay=5))
            self.lib.checkpoint(uid, "Delay")
            with self.assertRaises(ValueError):
                self.lib.checkpoint(uid, "No capacity")
            for keep in (0, 3, True, 1.1):
                with self.assertRaises(ValueError):
                    self.lib.prune(uid, keep)
            with self.assertRaises(ValueError):
                self.lib.prune(uid, 1, expected=1)
            self.assertEqual(self.lib.prune(uid, 1, expected=2), 1)
            with self.assertRaises(ValueError):
                self.lib.path(uid, 1)
            self.assertEqual(self.lib.path(duplicate.uid).read_bytes(), self.original)
            self.assertEqual(self.lib.checkpoint(uid, "Delay repeated").rev, 3)
            self.assertEqual([v.rev for v in self.lib.versions(uid)], [3, 2])
        self.assertEqual(self.lib.prune(uid, 5), 0)

    def test_interrupted_insert_and_checkpoint_leave_no_partial_records(self):
        uid = self.lib.add(self.src).uid
        save_backup(self.src, dict(demo_defaults(), delay=8))
        with patch.object(library, "_save", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                self.lib.checkpoint(uid, "Interrupted")
        self.assertEqual(self.lib.path(uid).read_bytes(), self.original)
        self.assertEqual(self.lib.get(uid).revision, 1)
        self.assertEqual(len(self.lib.versions(uid)), 1)
        with patch("adamcontroller.library.os.replace", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                self.lib.add(self.studio)
        self.assertEqual(len(self.lib.entries()), 1)
        self.assertEqual(self.lib.checkpoint(uid, "Retried").rev, 2)

    def test_group_limits_atomic_import_and_detached_sources(self):
        with self.assertRaises(ValueError):
            self.lib.import_group([self.src, self.studio], titles=["one"])
        with self.assertRaises(ValueError):
            self.lib.import_group([self.src] * 34)
        with patch.object(library, "MAX_GROUP_BYTES", len(self.original)):
            with self.assertRaises(ValueError):
                self.lib.import_group([self.src, self.studio])
        self.assertEqual(self.lib.entries(), [])
        self.assertFalse(list(self.lib.root.glob("copies/*.json")))
        a, b = self.lib.import_group([self.src, self.studio], titles=("One", "Two"))
        self.assertEqual((a.title, b.title), ("One", "Two"))
        self.assertEqual(a.links, (b.uid,))
        self.assertIsNone(b.source)
        self.lib.checkpoint(a.uid, "New", path=self.src, detached=True)
        self.src.unlink()
        self.studio.unlink()
        self.assertIsNone(self.lib.get(a.uid).source)
        self.assertEqual(
            self.lib.checkpoint(a.uid, "Again").sha256, self.lib.versions(a.uid)[1].sha256
        )
        self.assertEqual(self.lib.status(b.uid), "Detached")
        self.lib.unlink(a.uid, b.uid)
        self.assertEqual(self.lib.get(a.uid).links, ())
        self.lib.link(b.uid, a.uid)
        self.assertEqual(self.lib.get(b.uid).links, (a.uid,))
        with self.assertRaises(ValueError):
            self.lib.link(b.uid, b.uid)
        with self.assertRaises(ValueError):
            self.lib.link(b.uid, a.uid)
