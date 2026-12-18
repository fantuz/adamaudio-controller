"""Project calibration is additive, isolated, bounded and never armed on load."""

import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from adamcontroller.balance import analyze, example, example_after
from adamcontroller.calibrationlog import MAX_CALIBRATIONS
from adamcontroller.matchplan import build_balance_plan
from adamcontroller.presets import _checksum
from adamcontroller.projects import MAX_SCENES, Project
from adamcontroller.scenes import capture
from adamcontroller.studio import Pair, Studio
from adamcontroller.timeline import Cue, Timeline


class CalibrationLogTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "project.json"
        self.studio = Studio()
        self.pair = self.studio.rooms[0].pairs[0].id
        self.peer = self.studio.rooms[3].pairs[0].id
        self.studio.apply(self.pair, "step", -1)
        self.project = p = Project.from_studio(self.studio)
        p.add(capture(p.studio, self.peer, "Original"))
        p.add(capture(p.studio, self.pair, "MATCHED 2"))
        p.set_cues((Cue(0, p.scenes[0].id), Cue(8, p.scenes[1].id)))
        self.samples = example()
        self.report = analyze(self.samples)
        self.plan = build_balance_plan(p.studio, self.pair, self.samples)

    def test_v2_project_preserves_scene_ids_cues_levels_and_undo_on_review(self):
        p = self.project
        p.save(self.path)
        self.assertEqual(json.loads(self.path.read_bytes())["schema"], 1)
        old = Project.load(self.path)
        self.assertEqual(old.calibrations, ())
        entry = old.record_calibration(self.pair, self.report, self.plan)
        self.assertEqual(entry.event, "review")
        self.assertEqual(
            (entry.worst_db, entry.predicted_worst_db, entry.after_worst_db), (1.5, 0.5, None)
        )
        self.assertEqual(old.studio.document(), p.studio.document())
        self.assertEqual(old.scenes[:2], p.scenes)
        self.assertEqual([s.name for s in old.scenes[2:]], ["Original 3", "Matched 3"])
        self.assertEqual(old.cues, p.cues)
        old.save(self.path)
        self.assertEqual(json.loads(self.path.read_bytes())["schema"], 2)
        with (
            patch.object(Timeline, "__init__", side_effect=AssertionError),
            patch.object(Pair, "_commit", side_effect=AssertionError),
        ):
            loaded = Project.load(self.path)
            self.assertEqual(loaded.document(), old.document())
            self.assertEqual(loaded.calibrations, (entry,))
        self.assertEqual(self.studio.document(), p.studio.document())

    def test_apply_then_observe_only_selected_pair_and_undo_after_reopen(self):
        p = self.project
        original = p.studio.document()
        applied = p.record_calibration(self.pair, self.report, self.plan, apply=True)
        self.assertEqual(applied.event, "applied")
        self.assertEqual(p.studio.pair(self.pair).left, -21)
        self.assertEqual(p.studio.pair(self.peer), self.studio.pair(self.peer))
        before = p.studio.document()
        follow = p.record_calibration(self.pair, analyze(self.samples, example_after()))
        self.assertEqual(follow.event, "follow-up")
        self.assertEqual(follow.predicted_worst_db, 0.5)
        self.assertEqual(follow.after_worst_db, 0.4)
        self.assertEqual(len(p.scenes), 4)
        self.assertEqual(p.studio.document(), before)
        p.save(self.path)
        saved = Project.load(self.path)
        self.assertEqual(saved.calibrations, (applied, follow))
        saved.studio.undo(self.pair)
        self.assertEqual(saved.studio.document(), original)
        self.assertEqual(self.studio.document(), original)

    def test_blocked_measurement_records_reason_without_scenes(self):
        p = self.project
        weak = analyze([replace(s, snr_db=5.0) for s in self.samples])
        self.assertTrue(weak["blocked"])
        entry = p.record_calibration(self.pair, weak)
        self.assertEqual(entry.event, "blocked")
        self.assertEqual(entry.blocked, weak["blocked"])
        self.assertIsNone(entry.predicted_worst_db)
        self.assertEqual(len(p.scenes), 2)
        self.assertEqual(p.studio.document(), self.studio.document())
        p.save(self.path)
        self.assertEqual(Project.load(self.path).calibrations, (entry,))

    def test_mismatch_stale_or_damaged_review_never_attaches_or_changes_levels(self):
        p = self.project
        initial = p.document()
        for key, report, plan in (
            (self.peer, self.report, self.plan),
            (self.pair, self.report, None),
            (self.pair, dict(self.report, corrected=True), self.plan),
            (self.pair, dict(self.report, blocked="bad"), self.plan),
            (self.pair, analyze(self.samples, example_after()), self.plan),
        ):
            with self.assertRaises(ValueError):
                p.record_calibration(key, report, plan, apply=True)
            self.assertEqual(p.document(), initial)
        p.studio.apply(self.pair, "mute", True)
        drift = p.document()
        with self.assertRaises(ValueError):
            p.record_calibration(self.pair, self.report, self.plan, apply=True)
        self.assertEqual(p.document(), drift)

    def test_capacity_failure_and_interruption_are_atomic(self):
        p = self.project
        initial = p.document()
        with (
            patch.object(Pair, "_commit", side_effect=ValueError("Interrupted")),
            self.assertRaises(ValueError),
        ):
            p.record_calibration(self.pair, self.report, self.plan, apply=True)
        self.assertEqual(p.document(), initial)
        with patch("adamcontroller.projects.MAX_BYTES", 1), self.assertRaises(ValueError):
            p.record_calibration(self.pair, self.report, self.plan, apply=True)
        self.assertEqual(p.document(), initial)
        p.scenes = tuple(capture(p.studio, self.pair, f"Scene {i}") for i in range(MAX_SCENES - 1))
        p.cues = ()
        before = p.document()
        with self.assertRaises(ValueError):
            p.record_calibration(self.pair, self.report, self.plan, apply=True)
        self.assertEqual(p.document(), before)
        entry = p.record_calibration(self.pair, self.report)
        p.calibrations = (entry,) * MAX_CALIBRATIONS
        with self.assertRaises(ValueError):
            p.record_calibration(self.pair, self.report)
        self.assertEqual(p.calibrations, (entry,) * MAX_CALIBRATIONS)

    def test_strict_history_loading_even_with_recalculated_checksum(self):
        p = self.project
        p.record_calibration(self.pair, self.report)
        p.save(self.path)
        base = json.loads(self.path.read_bytes())
        base.pop("sha256")
        for mutate in (
            lambda e: e.update(model="Sub8 PRO"),
            lambda e: e.update(confidence="Excellent"),
            lambda e: e.update(when="tomorrow"),
            lambda e: e.update(event="run"),
            lambda e: e.update(left_db=True),
            lambda e: e.update(left_db=1),
            lambda e: e.update(right_db=-1),
            lambda e: e.update(corrected=0),
            lambda e: e.update(pair_id="0" * 32),
            lambda e: e.update(warnings=["PRIVATE"]),
            lambda e: e.update(source_file="PRIVATE"),
            lambda e: e.update(readings=[]),
            lambda e: e.update(readings=e["readings"] * 2),
            lambda e: e["readings"][0].update(gaps=[True, 1, 1]),
            lambda e: e["readings"][0].update(repeats=99),
        ):
            doc = deepcopy(base)
            mutate(doc["calibrations"][0])
            doc["sha256"] = _checksum(doc)
            self.path.write_text(json.dumps(doc), encoding="utf-8")
            with (
                self.subTest(line=mutate.__code__.co_firstlineno),
                self.assertRaises(ValueError) as err,
            ):
                Project.load(self.path)
            self.assertNotIn("PRIVATE", str(err.exception))

    def test_earlier_history_cannot_be_reordered_or_overwritten(self):
        p = self.project
        first = p.record_calibration(self.pair, self.report)
        p.save(self.path)
        original = self.path.read_bytes()
        p.calibrations = (first, replace(first, when="2000-01-01T00:00:00Z"))
        with self.assertRaises(ValueError):
            p.save(self.path)
        self.assertEqual(self.path.read_bytes(), original)
