"""Version safety checks on disposable private Studio data."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.presets import _checksum, _save_json
from adamcontroller.studio import Studio
from adamcontroller.studiorecovery import RETAIN, preview, protected_save, versions


class StudioRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "studio.json"
        self.studio = Studio()
        self.studio.save(self.path)
        self.original = self.path.read_bytes()
        self.digest = _checksum(self.studio.document())

    def persist(self):
        self.digest = protected_save(self.studio, self.path, self.digest)

    def test_preview_compares_ids_and_uses_independent_file(self):
        s = self.studio
        self.persist()
        self.assertFalse(versions(self.path))
        s.remove_group(s.groups[0].id)
        s.apply(s.rooms[0].id, "mute", True)
        s.duplicate(s.rooms[3].id, "Main copy")
        self.persist()
        (backup,) = versions(self.path)
        current = self.path.read_bytes()
        plan = preview(backup, s)
        self.assertIn(("Changed", "Room"), [row[:2] for row in plan.rows])
        self.assertIn(("Removed", "Room"), [row[:2] for row in plan.rows])
        self.assertIn(("Added", "Group"), [row[:2] for row in plan.rows])
        self.assertEqual(sum(row[0] == "Changed" for row in plan.rows), 1)
        copy = self.path.with_name("recovered.json")
        plan.recover(copy)
        self.assertEqual(self.path.read_bytes(), current)
        self.assertEqual(copy.read_bytes(), self.original)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_rejects_existing_files_and_changed_source(self):
        plan = preview(self.path)
        with self.assertRaises(ValueError):
            plan.recover(self.path)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.studio.rename(self.studio.rooms[0].id, "New")
        self.studio.save(self.path)
        copy = self.path.with_name("new.json")
        with self.assertRaisesRegex(ValueError, "changed"):
            plan.recover(copy)
        self.assertFalse(copy.exists())

    def test_external_edit_interruption_and_retry(self):
        self.studio.rename(self.studio.rooms[0].id, "Edit")
        other = Studio()
        other.save(self.path)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.persist()
        self.assertEqual(Studio.load(self.path).rooms, other.rooms)
        self.path.write_bytes(self.original)
        with patch("adamcontroller.presets.os.replace", side_effect=OSError):
            with self.assertRaises(ValueError):
                self.persist()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.persist()
        self.assertEqual(len(versions(self.path)), 1)
        self.assertEqual(Studio.load(self.path).rooms, self.studio.rooms)

    def test_corruption_or_invalid_schema_never_published(self):
        for mutate in (
            lambda d: d.update(schema=0),
            lambda d: d.update(schema=2),
            lambda d: d.update(armed=True),
            lambda d: d["rooms"][1].update(name=d["rooms"][0]["name"]),
            lambda d: d["groups"][0].update(members=["e" * 32]),
        ):
            doc = self.studio.document()
            mutate(doc)
            _save_json(self.path, doc)
            with self.assertRaises(ValueError):
                preview(self.path)
        self.path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            self.persist()
        self.assertEqual(self.path.read_bytes(), b"broken")

    def test_bounded_history_ignores_unrelated_files_and_rejects_swapped_version(self):
        s = self.studio
        for i in range(RETAIN + 2):
            s.rename(s.rooms[0].id, f"Desk {i}")
            self.persist()
            if i == 0:
                marker = versions(self.path)[0].with_name("other.json")
                marker.write_bytes(b"private")
        self.assertEqual(marker.read_bytes(), b"private")
        history = versions(self.path)
        self.assertEqual(len(history), RETAIN)
        self.assertEqual(Studio.load(history[0]).rooms[0].name, f"Desk {RETAIN}")
        history[0].write_bytes(history[1].read_bytes())
        with self.assertRaisesRegex(ValueError, "changed"):
            preview(history[0])

    def test_failed_main_save_keeps_single_verified_checkpoint(self):
        self.studio.rename(self.studio.rooms[0].id, "Edit")
        with patch.object(self.studio, "save", side_effect=ValueError("interrupted")):
            with self.assertRaises(ValueError):
                self.persist()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(versions(self.path)[0].read_bytes(), self.original)
        self.persist()
        self.assertEqual(len(versions(self.path)), 1)

    def test_failed_primary_save_at_capacity_preserves_every_backup(self):
        room = self.studio.rooms[0]
        for i in range(RETAIN):
            self.studio.rename(room.id, f"Desk {i}")
            self.persist()
        history = versions(self.path)
        self.assertEqual(len(history), RETAIN)
        folder = history[0].parent
        # A newer-looking file with a valid Studio payload but the wrong digest
        # must neither suppress the snapshot nor displace a valid older backup.
        corrupt = folder / f"20990101T000000000000Z-{self.digest}.json"
        corrupt.write_bytes(self.original)
        directory = folder / f"19000101T000000000000Z-{self.digest}.json"
        directory.mkdir()
        primary = self.path.read_bytes()
        self.studio.rename(room.id, "Next version")
        with patch.object(self.studio, "save", side_effect=ValueError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.persist()
        self.assertEqual(self.path.read_bytes(), primary)
        pending, *kept = versions(self.path)
        self.assertEqual(pending.read_bytes(), primary)
        self.assertEqual(kept, history)
        self.persist()
        self.assertEqual(versions(self.path), [pending, *history[:-1]])
        self.assertFalse(history[-1].exists())
        self.assertEqual(corrupt.read_bytes(), self.original)
        self.assertTrue(directory.is_dir())

    def test_dim_restore_levels_are_visible_in_preview(self):
        studio = self.studio
        pair = studio.rooms[0].pairs[0]
        studio.apply(pair.id, "dim", True)
        self.persist()
        studio.configure(pair.id, -30, -29, 0)
        studio.apply(pair.id, "dim", True)
        status, _, current, copy = preview(self.path, studio).rows[0]
        self.assertEqual(status, "Changed")
        self.assertIn("restore +5.0 dB", current)
        self.assertIn("restore +11.0 dB", copy)
