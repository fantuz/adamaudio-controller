"""Portable Studio projects remain offline, isolated and disarmed."""

import json
import stat
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from adamcontroller.presets import _checksum
from adamcontroller.projects import FORMAT, MAX_BYTES, MAX_SCENES, Project
from adamcontroller.scenes import apply, capture, preview
from adamcontroller.studio import MAX_GROUPS, MAX_HISTORY, MAX_NAME, MAX_ROOMS, Pair, Studio
from adamcontroller.timeline import MAX_CUES, Cue, Timeline


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "PRIVATE.json"
        self.studio = Studio()
        self.group = self.studio.groups[0]
        self.main, self.desk = self.studio.targets(self.group.id)
        self.other = self.studio.rooms[3].pairs[0]
        self.reference = capture(self.studio, self.group.id, "Reference")
        self.studio.apply(self.group.id, "dim", True)
        self.studio.apply(self.desk.id, "mute", True)
        self.dim = capture(self.studio, self.group.id, "Dimmed")
        self.project = Project.from_studio(self.studio)
        self.project.add(self.reference)
        self.project.add(self.dim)
        self.project.set_cues((Cue(0, self.reference.id), Cue(60, self.dim.id)))

    def test_working_copy_keeps_independent_history_and_ids(self):
        self.assertEqual(self.other.model, self.main.model)
        saved = self.studio.document()
        copy = self.project.studio
        self.assertEqual(copy.document(), saved)
        copy.undo(self.desk.id)
        copy.rename(copy.rooms[0].id, "New room")
        copy.apply(self.main.id, "step", 1)
        self.assertEqual(self.studio.document(), saved)
        self.assertTrue(self.desk.muted)
        self.assertFalse(copy.pair(self.desk.id).muted)
        self.assertEqual(copy.pair(self.other.id), self.other)
        self.assertIsNot(copy.pair(self.other.id), self.other)
        self.assertIsNot(copy.pair(self.other.id).checkpoints, self.other.checkpoints)

    def test_reopen_disarmed_even_with_a_zero_second_cue(self):
        before = self.project.studio.document()
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch.object(Timeline, "__init__", side_effect=AssertionError),
            patch.object(Pair, "_commit", side_effect=AssertionError),
        ):
            self.project.save(self.path)
            restored = Project.load(self.path)
            self.assertEqual(restored.studio.document(), before)
            self.assertEqual(restored.cues, self.project.cues)
            self.assertEqual(restored.scenes, self.project.scenes)
            self.assertTrue(restored.studio.pair(self.desk.id).muted)
        body = json.loads(self.path.read_bytes())
        self.assertEqual(body.pop("sha256"), _checksum(body))
        self.assertEqual(body.keys(), {"format", "schema", "studio", "scenes", "cues"})
        self.assertEqual((body["format"], body["schema"]), (FORMAT, 1))
        self.assertNotIn("PRIVATE", self.path.read_text(encoding="utf-8"))
        self.assertEqual(body["cues"][0], {"seconds": 0, "scene_id": self.reference.id})
        run = Timeline(restored.studio, restored.scenes, restored.cues)
        run.advance(0)
        self.assertFalse(restored.studio.pair(self.desk.id).muted)
        self.assertTrue(self.project.studio.pair(self.desk.id).muted)
        self.assertEqual(restored.studio.pair(self.other.id), self.other)

    def test_scene_undo_survives_save_and_valid_replacement(self):
        self.project.save(self.path)
        studio = self.project.studio
        apply(studio, self.reference, preview(studio, self.reference))
        self.project.save(self.path)
        other = Project.load(self.path)
        self.assertEqual(other.studio.document(), studio.document())
        self.assertEqual(other.scene(self.dim.id), self.dim)
        other.studio.undo(self.main.id)
        self.assertEqual(other.studio.pair(self.main.id), self.main)
        self.assertEqual(other.studio.pair(self.desk.id), studio.pair(self.desk.id))
        self.assertFalse(studio.pair(self.main.id).dimmed)
        self.assertEqual(other.studio.pair(self.other.id), self.other)

    def test_edits_are_checked_before_replacement(self):
        saved = self.project.scenes
        cues = self.project.cues
        extra = capture(self.studio, self.main.id, "Main alone")
        for invalid in (
            replace(extra, name="rEFerence"),
            replace(extra, id=self.main.id),
            replace(extra, id=self.dim.id),
            replace(extra, target_id=self.group.id),
            replace(extra, members=[]),
            None,
        ):
            with self.subTest(scene=invalid), self.assertRaises(ValueError):
                self.project.add(invalid)
            self.assertIs(self.project.scenes, saved)
        for invalid in (cues[::-1], cues * 2, list(cues), (Cue(1, extra.id),), None):
            with self.subTest(cues=invalid), self.assertRaises(ValueError):
                self.project.set_cues(invalid)
            self.assertIs(self.project.cues, cues)
        for key in (extra.id, self.dim.id):
            with self.assertRaises(ValueError):
                self.project.remove(key)
            self.assertIs(self.project.scenes, saved)
        self.project.add(extra)
        self.project.remove(extra.id)
        self.assertEqual(self.project.scenes, saved)
        self.project.set_cues(())
        self.project.remove(self.dim.id)
        with self.assertRaises(ValueError):
            self.project.scene(self.dim.id)

    def test_tighter_ceiling_cannot_be_relaxed_by_loading_a_project(self):
        self.project.studio.configure(self.desk.id, -30, -30, -30)
        self.project.save(self.path)
        loaded = Project.load(self.path)
        before = loaded.studio.document()
        with self.assertRaises(ValueError):
            Timeline(loaded.studio, loaded.scenes, loaded.cues)
        self.assertEqual(loaded.studio.document(), before)

    def test_interrupted_replacement_and_stale_targets_keep_last_save(self):
        self.project.save(self.path)
        original = self.path.read_bytes()
        self.project.set_cues(())
        with (
            patch("adamcontroller.presets.os.replace", side_effect=OSError("PRIVATE")),
            self.assertRaises(ValueError) as err,
        ):
            self.project.save(self.path)
        self.assertNotIn("PRIVATE", str(err.exception))
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), original)
        self.project.studio.remove_group(self.group.id)
        with self.assertRaises(ValueError):
            self.project.save(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(len(Project.load(self.path).cues), 2)

    def test_never_replace_other_files_or_damaged_backups(self):
        self.studio.save(self.path)
        for raw in (
            self.path.read_bytes(),
            b"",
            b"{",
            b'{"format":"adamaudio-controller/project"}',
        ):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.project.save(self.path)
            self.assertEqual(self.path.read_bytes(), raw)
        with self.assertRaises(ValueError):
            self.project.save(self.folder)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_invalid_paths_and_links_never_read_or_write(self):
        for operation in (self.project.save, Project.load):
            with (
                patch.object(Path, "open", side_effect=AssertionError),
                patch("adamcontroller.projects._save_json", side_effect=AssertionError),
            ):
                with patch.object(Path, "lstat", side_effect=AssertionError):
                    for path in ("//PRIVATE/share/file", r"\\PRIVATE\share\file", None):
                        with self.assertRaises(ValueError) as err:
                            operation(path)
                        self.assertNotIn("PRIVATE", str(err.exception))
                with patch.object(Path, "lstat") as get_info:
                    for mode in (stat.S_IFLNK, stat.S_IFDIR, stat.S_IFIFO):
                        get_info.return_value.st_mode = mode
                        with self.assertRaises(ValueError):
                            operation(self.path)
            with self.assertRaises(ValueError) as err:
                operation(self.folder / "PRIVATE" / "missing.json")
            self.assertNotIn("PRIVATE", str(err.exception))

    def test_reject_bad_file_even_if_checksum_is_recalculated(self):
        self.project.save(self.path)
        original = json.loads(self.path.read_bytes())
        original.pop("sha256")
        before = self.project.studio.document()
        for change in (
            lambda d, s, c: d.update(schema=True),
            lambda d, s, c: d.update(format="adamaudio-controller/project"),
            lambda d, s, c: d.update(armed=True),
            lambda d, s, c: d["studio"].update(token="PRIVATE"),
            lambda d, s, c: d["studio"]["groups"][0].update(members=[self.other.id]),
            lambda d, s, c: d["studio"]["rooms"][0]["pairs"][0].update(address="PRIVATE"),
            lambda d, s, c: s.update(target_id=self.other.id),
            lambda d, s, c: s.update(name=self.dim.name.upper()),
            lambda d, s, c: s.update(id=self.group.id),
            lambda d, s, c: s.update(id=self.dim.id),
            lambda d, s, c: s.update(file="PRIVATE"),
            lambda d, s, c: s["members"][0].update(pair_id=self.other.id),
            lambda d, s, c: s["members"][0].update(model="Sub8 PRO"),
            lambda d, s, c: s["members"][0]["levels"].update(muted=0),
            lambda d, s, c: s["members"][0]["levels"].update(restore=25),
            lambda d, s, c: s["members"][0]["levels"].update(ceiling=100),
            lambda d, s, c: s["members"][0]["levels"].update(play=True),
            lambda d, s, c: d.update(scenes=[s] * (MAX_SCENES + 1)),
            lambda d, s, c: c.update(seconds=False),
            lambda d, s, c: c.update(scene_id=self.main.id),
            lambda d, s, c: c.update(running=True),
            lambda d, s, c: d.update(cues=[c] * (MAX_CUES + 1)),
        ):
            doc = deepcopy(original)
            change(doc, doc["scenes"][0], doc["cues"][0])
            doc["sha256"] = _checksum(doc)
            self.path.write_text(json.dumps(doc), encoding="utf-8")
            with (
                self.subTest(line=change.__code__.co_firstlineno),
                self.assertRaises(ValueError) as err,
            ):
                Project.load(self.path)
            self.assertNotIn("PRIVATE", str(err.exception))
            self.assertEqual(self.project.studio.document(), before)

    def test_strict_document_and_resource_limits(self):
        self.project.save(self.path)
        valid = self.path.read_bytes()
        for raw in (
            b"[]",
            b"{",
            b'{"schema":1,' + valid[1:],
            valid.replace(b"Reference", b"Altered"),
            b"[" * 4000,
            b"\xff",
            b" " * (MAX_BYTES + 1),
        ):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                Project.load(self.path)

    def test_maximum_project_roundtrip(self):
        studio = Studio(_empty=True)
        label = "\U0001f3b5" * (MAX_NAME - 3)
        for i in range(MAX_ROOMS):
            studio.add_room(f"{label}r{i:02}", ("A77H", "A77H"), ("Sub10 PRO",) * 2)
        members = [p.id for room in studio.rooms for p in room.pairs]
        for i in range(MAX_GROUPS):
            studio.add_group(f"{label}g{i:02}", members)
        target = studio.groups[0].id
        for i in range(MAX_HISTORY):
            studio.apply(target, "step", -1 if i % 2 else 1)
        scenes = tuple(capture(studio, target, f"{label}s{i:02}") for i in range(MAX_SCENES))
        cues = tuple(Cue(i, scenes[i % MAX_SCENES].id) for i in range(MAX_CUES))
        project = Project(studio, scenes, cues)
        with self.assertRaises(ValueError):
            project.add(capture(studio, target, "Extra"))
        project.save(self.path)
        self.assertLess(self.path.stat().st_size, MAX_BYTES)
        loaded = Project.load(self.path)
        self.assertEqual(loaded.studio.document(), studio.document())
        self.assertEqual(loaded.scenes, scenes)
        self.assertEqual(loaded.cues, cues)
