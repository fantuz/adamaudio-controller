"""Measurements into single-pair Studio scenes with no network or audio."""

import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from adamcontroller import scenes
from adamcontroller.matchplan import (
    apply_plan,
    build_plan,
    reference,
    to_project,
    validate_plan,
)
from adamcontroller.projects import Project
from adamcontroller.response import Curve, rew_text
from adamcontroller.stereoreview import BANDS, Pair, file_pair, room_example
from adamcontroller.studio import PAIR_MODELS, Studio


def traces(offset, **flags):
    hz = np.geomspace(500, 2000, 193)
    return Pair(
        Curve("Private left", hz, np.zeros_like(hz) + offset, side="Left", **flags),
        Curve("Private right", hz, np.zeros_like(hz), side="Right", **flags),
    )


class MatchPlanTests(unittest.TestCase):
    def setUp(self):
        guard = self.enterContext(patch("socket.socket", side_effect=AssertionError("network")))
        self.addCleanup(guard.assert_not_called)
        self.studio = Studio()
        self.pair = self.studio.rooms[0].pairs[0]
        self.other = self.studio.rooms[3].pairs[0]

    def assert_rejected(self, plan):
        before = self.studio.document()
        for operation in (validate_plan, apply_plan, to_project):
            with self.subTest(operation=operation.__name__), self.assertRaises(ValueError):
                operation(self.studio, plan)
            self.assertEqual(self.studio.document(), before)

    def test_reference_all_profiles_and_bands(self):
        source = reference()
        self.assertEqual((source.left.hz[0], source.left.hz[-1]), (20, 20000))
        for model in PAIR_MODELS:
            pair = self.studio.add_room(model, (model,)).pairs[0]
            initial = self.studio.document()
            for band in BANDS:
                with self.subTest(model=model, band=band):
                    plan = build_plan(self.studio, pair.id, source, band)
                    self.assertEqual(plan.band, band)
                    self.assertTrue(plan.simulated)
                    self.assertFalse(plan.corrected)
                    self.assertEqual(plan.source, "reference")
                    self.assertIsNone(plan.actual_db)
                    self.assertIsNone(plan.after_source)
                    self.assertAlmostEqual(plan.gap_db, 1.50, delta=0.10)
                    self.assertEqual((plan.left_db, plan.right_db), (-1.5, 0.0))
                    self.assertAlmostEqual(plan.predicted_db, 0, delta=0.10)
                    with self.assertRaises(FrozenInstanceError):
                        plan.gap_db = 0.0
                    self.assertIsNone(validate_plan(self.studio, plan))
                    self.assertEqual(plan.before.members[0].levels, pair.current)
                    self.assertEqual(
                        plan.matched.members[0].levels, replace(pair.current, left=-21)
                    )
                    self.assertEqual(self.studio.document(), initial)

    def test_apply_only_one_twin_even_after_rename_and_reordering(self):
        self.studio.apply(self.pair.id, "mute", True)
        plan = build_plan(self.studio, self.pair.id, reference())
        self.studio.apply(self.other.id, "step", 1)
        self.studio.rename(self.studio.rooms[0].id, "Renamed")
        self.studio.rooms.reverse()
        saved = self.studio.document()
        self.assertEqual(apply_plan(self.studio, plan), (self.pair,))
        self.assertEqual((self.pair.left, self.pair.right), (-21, -17))
        self.assertTrue(self.pair.muted)
        self.assert_rejected(plan)
        self.studio.undo(self.pair.id)
        self.assertEqual(self.studio.document(), saved)

    def test_half_up_rounding_cut_only_and_no_op(self):
        for delta, left, right in ((-0.75, 0, -1), (0.24999, 0, 0), (0.25, -0.5, 0), (-6, 0, -6)):
            with self.subTest(delta=delta):
                plan = build_plan(self.studio, self.pair.id, traces(delta))
                self.assertEqual((plan.left_db, plan.right_db), (left, right))
                self.assertAlmostEqual(plan.predicted_db, delta + left - right, delta=0.0001)
                if left or right:
                    self.assertEqual(apply_plan(self.studio, plan), (self.pair,))
                    self.assertEqual(
                        (self.pair.left, self.pair.right), (-18 + 2 * left, -17 + 2 * right)
                    )
                    self.studio.undo(self.pair.id)
                else:
                    self.assertEqual(apply_plan(self.studio, plan), ())
                self.assertEqual(self.pair.history, [])

    def test_after_is_reported_separately_and_cannot_drive_the_cut(self):
        flags = dict(corrected=True, position="Private seat", tag="Ext")
        plan = build_plan(
            self.studio, self.pair.id, traces(-1.31, **flags), after=traces(0.42, **flags)
        )
        self.assertEqual((plan.gap_db, plan.predicted_db, plan.actual_db), (-1.31, 0.19, 0.42))
        self.assertEqual((plan.left_db, plan.right_db), (0, -1.5))
        self.assertTrue(plan.corrected)
        self.assertFalse(plan.simulated)
        self.assertEqual(plan.after_source, "files")
        self.assertNotIn("Private", repr(plan))
        self.assertEqual(self.pair.history, [])

    def test_incompatible_or_unsafe_followup(self):
        initial = traces(1.5)
        for after in (
            traces(0, tag="UNR"),
            traces(0, corrected=True),
            traces(0, position="Other"),
            traces(0, simulated=True),
            traces(6.1),
            False,
        ):
            with self.assertRaises(ValueError):
                build_plan(self.studio, self.pair.id, initial, after=after)
        self.assertEqual(self.pair.history, [])

    def test_reject_bad_band_missing_coverage_and_excessive_mismatch(self):
        for source, band in (
            (reference(), (20, 20000)),
            (traces(1), BANDS[1]),
            (traces(-6.01), BANDS[0]),
            (traces(np.linspace(-4, 4, 193)), BANDS[0]),
            (None, BANDS[0]),
        ):
            with self.assertRaises(ValueError):
                build_plan(self.studio, self.pair.id, source, band)
        self.assertEqual(self.pair.history, [])

    def test_reject_dim_and_out_of_range_trim_before_any_change(self):
        self.studio.apply(self.pair.id, "dim", True)
        with self.assertRaisesRegex(ValueError, "Dim"):
            build_plan(self.studio, self.pair.id, traces(0))
        self.assertTrue(self.pair.dimmed)
        self.studio.undo(self.pair.id)
        self.studio.configure(self.pair.id, -38, -40, -30)
        initial = self.studio.document()
        for offset in (1.5, -0.25):
            with self.assertRaises(ValueError):
                build_plan(self.studio, self.pair.id, traces(offset))
        self.assertEqual(self.studio.document(), initial)

    def test_single_room_single_group_read_only_or_missing_target(self):
        group = self.studio.add_group("Just one", (self.pair.id,))
        for key in (
            self.studio.rooms[0].id,
            group.id,
            self.studio.groups[0].id,
            "Sub10 PRO",
            self.pair.model,
            None,
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                build_plan(self.studio, key, reference())
        plan = build_plan(self.studio, self.other.id, reference())
        self.studio.remove(self.studio.rooms[3].id)
        self.assert_rejected(plan)

    def test_changed_settings_ceiling_or_model_require_a_new_plan(self):
        plan = build_plan(self.studio, self.pair.id, reference())
        for change in (
            lambda: self.studio.configure(self.pair.id, -18, -17, -1),
            lambda: self.studio.apply(self.pair.id, "mute", True),
            lambda: self.studio.apply(self.pair.id, "step", -1),
            lambda: self.studio.apply(self.pair.id, "dim", True),
        ):
            change()
            self.assert_rejected(plan)
            self.studio.undo(self.pair.id)
        self.pair.model = "A8H"
        self.assert_rejected(plan)

    def test_modified_scene_deltas_or_measurements_are_rejected(self):
        plan = build_plan(self.studio, self.pair.id, reference())
        scene = plan.matched
        member = scene.members[0]
        for change in (dict(left=-17), dict(muted=True), dict(ceiling=2), dict(right=-19)):
            altered = replace(member, levels=replace(member.levels, **change))
            self.assert_rejected(replace(plan, matched=replace(scene, members=(altered,))))
        for fields in (
            dict(predicted_db=1.0),
            dict(gap_db=0.0),
            dict(left_db=0.5),
            dict(left_db=-0.125),
            dict(right_db=-1.0),
            dict(source="files"),
            dict(band=BANDS[1]),
            dict(band=list(plan.band)),
            dict(simulated=False),
            dict(actual_db=float("nan")),
            dict(after_source=b"private invalid source"),
            dict(matched=plan.before),
        ):
            self.assert_rejected(replace(plan, **fields))
        self.assert_rejected(None)
        twin = build_plan(self.studio, self.other.id, reference())
        self.assert_rejected(replace(plan, matched=twin.matched, before=twin.before))

    def test_recheck_between_review_and_commit(self):
        plan = build_plan(self.studio, self.pair.id, reference())
        commit = scenes.apply

        def drift(*args):
            self.studio.apply(self.pair.id, "mute", True)
            return commit(*args)

        with (
            patch.object(scenes, "apply", side_effect=drift),
            self.assertRaisesRegex(ValueError, "stale"),
        ):
            apply_plan(self.studio, plan)
        self.assertTrue(self.pair.muted)
        self.assertEqual(self.pair.left, -18)
        self.assertEqual(len(self.pair.history), 1)

    def test_file_pair_to_stopped_project_roundtrip_and_independent_undo(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = (root / "private-A.txt", root / "private-B.txt")
            raw = traces(-2.13)
            for path, curve in zip(inputs, (raw.left, raw.right)):
                path.write_text(rew_text(curve), encoding="utf-8")
            self.studio.apply(self.pair.id, "step", -1)
            baseline = self.studio.document()
            plan = build_plan(self.studio, self.pair.id, file_pair(*inputs))
            project = to_project(self.studio, plan)
            self.assertEqual(project.studio.document(), baseline)
            output = root / "saved.json"
            project.save(output)
            self.assertNotIn("private", output.read_text(encoding="utf-8").lower())
            restored = Project.load(output)
            self.assertEqual(restored.cues, ())
            self.assertEqual(restored.scenes, (plan.before, plan.matched))
            self.assertEqual(restored.studio.document(), baseline)
            apply_plan(restored.studio, plan)
            self.assertEqual(restored.studio.pair(self.pair.id).right, -22)
            restored.studio.undo(self.pair.id)
            self.assertEqual(restored.studio.document(), baseline)
            self.assertEqual(self.studio.document(), baseline)

    def test_generated_room_measurement_preserves_provenance(self):
        plan = build_plan(self.studio, self.pair.id, room_example())
        self.assertTrue(plan.simulated)
        self.assertEqual(plan.source, "room example")
        self.assertAlmostEqual(plan.gap_db, 2.04, delta=0.01)
        self.assertEqual((plan.left_db, plan.right_db), (-2.0, 0.0))
