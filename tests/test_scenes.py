"""Studio-only scene preflight, checkpoints and reversible A/B comparisons."""

import tempfile
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from unittest.mock import patch

from adamcontroller.scenes import Comparison, Member, apply, capture, compare, preview, validate
from adamcontroller.studio import MAX_HISTORY, MAX_NAME, PAIR_MODELS, Studio


class SceneTests(unittest.TestCase):
    def setUp(self):
        for name in ("socket.socket", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.s = Studio()
        self.group = self.s.groups[0]
        self.left, self.right = self.s.targets(self.group.id)
        self.other = self.s.rooms[3].pairs[0]
        self.assertEqual(self.left.model, self.other.model)

    def test_pair_room_and_group_snapshots_are_read_only(self):
        before = deepcopy(self.s.rooms)
        for target in (self.left, self.s.rooms[0], self.s.rooms[-1], self.group):
            scene = capture(self.s, target.id, "  Mix  ")
            self.assertRegex(scene.id, "^[0-9a-f]{32}$")
            self.assertEqual(scene.name, "Mix")
            self.assertEqual(scene.target_id, target.id)
            self.assertEqual(
                scene.members,
                tuple(Member(p.id, p.model, p.current) for p in self.s.targets(target.id)),
            )
            with self.assertRaises(FrozenInstanceError):
                scene.name = "Changed"
            with self.assertRaises(FrozenInstanceError):
                scene.members[0].levels.left = 0
            baseline = preview(self.s, scene)
            self.assertEqual(baseline, scene)
            self.assertFalse(apply(self.s, scene, baseline))
        self.assertEqual(self.s.rooms, before)

    def test_all_profiles_no_sub_selection_no_duplicate_model_crossover(self):
        selected = [p for r in self.s.rooms for p in r.pairs if p.id != self.other.id]
        self.assertEqual({p.model for p in selected}, set(PAIR_MODELS))
        group = self.s.add_group("Five pairs", [p.id for p in selected])
        scene = capture(self.s, group.id, "Normal")
        before = deepcopy(self.s.rooms)
        self.s.apply(group.id, "step", -1)
        self.s.apply(group.id, "mute", True)
        self.s.apply(group.id, "dim", True)
        self.s.rename(self.s.rooms[0].id, "Renamed")
        snapshot = preview(self.s, scene)
        self.assertTrue(all(m.levels.restore and m.levels.muted for m in snapshot.members))
        self.assertEqual(apply(self.s, scene, snapshot), tuple(selected))
        self.assertEqual([p.current for p in selected], [m.levels for m in scene.members])
        self.assertEqual(self.other, before[3].pairs[0])
        self.assertEqual([r.subs for r in self.s.rooms], [r.subs for r in before])

    def test_rejects_malformed_names_members_models_and_ids(self):
        valid = capture(self.s, self.group.id, "Mix")
        first, last = valid.members
        before = deepcopy(self.s.rooms)
        for name in (None, "", "  ", "bad\nname", "x" * (MAX_NAME + 1)):
            with self.assertRaises(ValueError):
                capture(self.s, self.group.id, name)
        for invalid in (
            None,
            replace(valid, id="X" * 32),
            replace(valid, id=True),
            replace(valid, name=" Mix "),
            replace(valid, target_id=None),
            replace(valid, target_id=self.left.id),
            replace(valid, target_id="0" * 32),
            replace(valid, members=list(valid.members)),
            replace(valid, members=()),
            replace(valid, members=(first, first)),
            replace(valid, members=(first, None)),
            replace(valid, members=(first, replace(last, levels={}))),
            replace(valid, members=(first, replace(last, model="Sub8 PRO"))),
            replace(valid, members=(first, replace(last, pair_id=self.other.id))),
        ):
            with self.subTest(scene=invalid), self.assertRaises(ValueError):
                validate(self.s, invalid)
        self.assertEqual(self.s.rooms, before)

    def test_changed_group_model_missing_or_ambiguous_id_is_not_a_fallback(self):
        scene = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.group.id, "step", -1)
        baseline = preview(self.s, scene)
        for mutate in (
            lambda s: s.remove_group(self.group.id),
            lambda s: s.groups.__setitem__(0, replace(self.group, members=(self.left.id,))),
            lambda s: s.groups.__setitem__(
                0, replace(self.group, members=(self.other.id, self.right.id))
            ),
            lambda s: setattr(s.pair(self.left.id), "model", "A8H"),
            lambda s: setattr(s.pair(self.left.id), "model", "Sub10 PRO"),
            lambda s: setattr(s.pair(self.other.id), "id", self.left.id),
        ):
            studio = deepcopy(self.s)
            mutate(studio)
            before = deepcopy(studio.rooms)
            with self.assertRaises(ValueError):
                apply(studio, scene, baseline)
            self.assertEqual(studio.rooms, before)

    def test_apply_requires_the_same_preview_and_includes_silent_drift(self):
        scene = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.group.id, "step", -1)
        baseline = preview(self.s, scene)
        for expected in (None, scene, replace(baseline, id="0" * 32)):
            with self.assertRaises(ValueError):
                apply(self.s, scene, expected)
        for change in (dict(muted=True), dict(ceiling=-8), dict(restore=1), dict(right=-19)):
            studio = deepcopy(self.s)
            last = studio.pair(self.right.id)
            last.current = replace(last.current, **change)
            before = deepcopy(studio.rooms)
            with self.assertRaisesRegex(ValueError, "stale"):
                apply(studio, scene, baseline)
            self.assertEqual(studio.rooms, before)

    def test_tighter_last_ceiling_checks_both_immediate_and_undimmed_levels(self):
        normal = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.group.id, "dim", True)
        dim = capture(self.s, self.group.id, "Dim")
        self.s.apply(self.left.id, "step", 1)
        self.s.configure(self.right.id, -28, -27, -24)
        before = deepcopy(self.s.rooms)
        for scene in (normal, dim):
            validate(self.s, scene)
            with self.assertRaisesRegex(ValueError, "ceiling"):
                preview(self.s, scene)
            with self.assertRaisesRegex(ValueError, "ceiling"):
                apply(self.s, scene, scene)
        self.assertEqual(self.s.rooms, before)

    def test_ceiling_is_local_dim_and_independent_undo_survive_save(self):
        self.s.apply(self.group.id, "dim", True)
        self.s.apply(self.left.id, "mute", True)
        quiet = capture(self.s, self.group.id, "Quiet")
        self.s.apply(self.group.id, "dim", False)
        self.s.apply(self.group.id, "mute", False)
        self.s.configure(self.right.id, -22, -23, -14)
        baseline = preview(self.s, quiet)
        apply(self.s, quiet, baseline)
        self.assertEqual(self.right.ceiling, -14)
        self.assertTrue(self.left.muted and self.left.dimmed and self.right.dimmed)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "studio.json"
        self.s.save(path)
        loaded = Studio.load(path)
        self.assertEqual(loaded.rooms, self.s.rooms)
        loaded.undo(self.left.id)
        self.assertEqual(loaded.pair(self.left.id).current, baseline.members[0].levels)
        self.assertEqual(loaded.pair(self.right.id), self.right)
        loaded.apply(self.right.id, "dim", False)
        self.assertEqual(loaded.pair(self.right.id).right, -17)
        self.assertEqual(loaded.pair(self.right.id).ceiling, -14)

    def test_only_changed_pairs_receive_undo_checkpoints(self):
        scene = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.right.id, "step", -1)
        self.assertEqual(apply(self.s, scene, preview(self.s, scene)), (self.right,))
        self.assertFalse(self.left.history)
        self.assertEqual(len(self.right.history), 2)
        self.assertTrue(self.right.history[-1].startswith("Scene"))

    def test_compare_by_id_with_reversed_target_order(self):
        back = self.s.add_group("Reversed", self.group.members[::-1])
        a = capture(self.s, self.group.id, "A")
        self.s.apply(self.left.id, "step", 1)
        self.s.apply(self.right.id, "mute", True)
        b = capture(self.s, back.id, "B")
        before = deepcopy(self.s.rooms)
        rows = compare(self.s, a, b)
        self.assertEqual(rows, tuple(zip(a.members, b.members[::-1])))
        self.assertEqual(rows[0][1].levels.left - rows[0][0].levels.left, 1)
        self.assertTrue(rows[1][1].levels.muted)
        self.assertEqual(self.s.rooms, before)
        session = Comparison(self.s, a, b)
        session.switch("A")
        self.assertEqual(preview(self.s, a), a)
        session.switch("B")
        self.assertEqual(preview(self.s, b), b)

    def test_comparison_rejects_mismatched_ids_and_unknown_actions(self):
        a = capture(self.s, self.left.id, "A")
        b = capture(self.s, self.other.id, "B")
        before = deepcopy(self.s.rooms)
        for action in (compare, Comparison):
            with self.assertRaisesRegex(ValueError, "same pairs"):
                action(self.s, a, b)
        alt = capture(self.s, self.s.rooms[0].id, "Same member")
        session = Comparison(self.s, a, alt)
        with self.assertRaises(ValueError):
            session.switch("Live")
        self.assertEqual(self.s.rooms, before)

    def test_external_change_blocks_both_switch_and_restore(self):
        a = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.group.id, "dim", True)
        b = capture(self.s, self.group.id, "Dim")
        session = Comparison(self.s, a, b)
        session.switch("A")
        self.s.apply(self.right.id, "mute", True)
        before = deepcopy(self.s.rooms)
        with self.assertRaises(ValueError):
            session.switch("B")
        with self.assertRaises(ValueError):
            session.restore()
        self.assertEqual(self.s.rooms, before)
        self.assertEqual(session.active, "A")

    def test_failed_second_pair_rolls_back_settings_and_full_undo_history(self):
        target = capture(self.s, self.group.id, "Normal")
        for i in range(MAX_HISTORY):
            self.s.apply(self.group.id, "step", 1 if i % 2 else -1)
        self.s.apply(self.group.id, "mute", True)
        expected = preview(self.s, target)
        before = self.s.document()
        with patch.object(self.right, "_commit"), self.assertRaisesRegex(ValueError, "match"):
            apply(self.s, target, expected)
        self.assertEqual(self.s.document(), before)

    def test_silent_setting_mismatch_never_advances_comparison(self):
        a = capture(self.s, self.left.id, "Normal")
        self.s.apply(self.left.id, "step", -1)
        b = capture(self.s, self.left.id, "Quiet")
        session = Comparison(self.s, a, b)
        with patch.object(self.left, "_commit"), self.assertRaisesRegex(ValueError, "match"):
            session.switch("A")
        self.assertIsNone(session.active)
        self.assertEqual(preview(self.s, b), b)

    def test_1000_switches_and_exact_restore_with_identical_model_bystander(self):
        a = capture(self.s, self.group.id, "Normal")
        self.s.apply(self.group.id, "step", -1)
        self.s.apply(self.left.id, "mute", True)
        b = capture(self.s, self.group.id, "Quiet")
        self.s.apply(self.group.id, "dim", True)
        self.s.configure(self.right.id, -26, -31, -12)
        original = [self.left.current, self.right.current]
        bystander = deepcopy(self.other)
        session = Comparison(self.s, a, b)
        for i in range(1000):
            scene = (a, b)[i % 2]
            session.switch("AB"[i % 2])
            for p, m, level in zip((self.left, self.right), scene.members, original):
                self.assertEqual(p.current, replace(m.levels, ceiling=level.ceiling))
                self.assertLessEqual(len(p.checkpoints), MAX_HISTORY)
            self.assertEqual(self.other, bystander)
        session.restore()
        self.assertEqual([self.left.current, self.right.current], original)
        self.assertEqual(self.other, bystander)
        self.assertIsNone(session.active)
        self.assertFalse(session.restore())
