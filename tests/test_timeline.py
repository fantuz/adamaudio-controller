"""Demo-only timelines use elapsed seconds. No sleeps or real clock are needed."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from adamcontroller.scenes import apply, capture
from adamcontroller.studio import MAX_HISTORY, PAIR_MODELS, Studio
from adamcontroller.timeline import MAX_CUES, MAX_SECONDS, Cue, Timeline, validate_cues


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Demo only")))
        self.studio = Studio()
        self.group = self.studio.groups[0]
        self.main, self.desk = self.studio.targets(self.group.id)
        self.other = self.studio.rooms[3].pairs[0]
        self.assertEqual(self.main.model, self.other.model)
        draft = deepcopy(self.studio)
        draft.apply(self.main.id, "step", -1)
        self.lower = capture(draft, self.main.id, "Lower")
        draft.apply(self.desk.id, "mute", True)
        self.quiet = capture(draft, self.studio.rooms[1].id, "Quiet")
        self.reset = capture(self.studio, self.group.id, "Reset")
        self.scenes = self.lower, self.quiet, self.reset
        self.cues = Cue(1, self.lower.id), Cue(3, self.quiet.id), Cue(8, self.reset.id)

    def start(self):
        return Timeline(self.studio, self.scenes, self.cues)

    def test_draft_validation_and_invalid_times(self):
        self.assertIsNone(validate_cues((), ()))
        with self.assertRaises(ValueError):
            Timeline(self.studio, (), ())
        for seconds in (-1, 86_401, 1.0, True, "0", None):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                Cue(seconds, self.lower.id)
        for scene_id in ("", None, 2, "z" * 32, [], "f" * 31):
            with self.subTest(scene_id=scene_id), self.assertRaises(ValueError):
                Cue(1, scene_id)
        with self.assertRaises(FrozenInstanceError):
            self.cues[0].seconds = 0

    def test_reject_invalid_plans_before_writing(self):
        before = deepcopy(self.studio.rooms)
        for scenes, cues in (
            (self.scenes, self.cues[::-1]),
            (self.scenes, (self.cues[0], Cue(1, self.quiet.id))),
            (self.scenes, self.cues + (Cue(9, self.group.id),)),
            (self.scenes, tuple(Cue(i, self.lower.id) for i in range(MAX_CUES + 1))),
            (self.scenes + (self.lower,), self.cues),
            (self.scenes, self.cues + (None,)),
            (self.scenes + ([],), self.cues),
            (list(self.scenes), self.cues),
            (self.scenes, list(self.cues)),
        ):
            with self.assertRaises(ValueError):
                Timeline(self.studio, scenes, cues)
        self.assertEqual(self.studio.rooms, before)

    def test_exact_boundaries_repeat_no_op_and_overlapping_targets(self):
        original = deepcopy(self.studio.rooms)
        run = self.start()
        self.assertTrue(run.running)
        self.assertEqual(run.index, 0)
        self.assertEqual(run.advance(0), [])
        self.assertEqual(self.studio.rooms, original)
        self.assertEqual(run.advance(1), [self.cues[0]])
        self.assertEqual((self.main.left, self.main.right), (-19, -18))
        self.assertFalse(self.desk.muted)
        self.assertEqual(run.advance(1), [])
        self.assertEqual(run.advance(2), [])
        self.assertEqual(run.advance(3), [self.cues[1]])
        self.assertTrue(self.desk.muted)
        self.assertEqual(run.index, 2)
        self.assertEqual(run.advance(8), [self.cues[2]])
        self.assertFalse(run.running)
        self.assertEqual(run.advance(9), [])
        self.assertEqual(run.index, 3)
        for i, pair in enumerate((self.main, self.desk)):
            self.assertEqual(pair.current, original[i].pairs[0].current)
            self.assertEqual(len(pair.history), 2)
        self.assertEqual(self.studio.rooms[2:], original[2:])

    def test_delayed_tick_fires_each_scene_once_in_order(self):
        cues = (Cue(0, self.lower.id), Cue(2, self.lower.id), Cue(MAX_SECONDS, self.reset.id))
        run = Timeline(self.studio, self.scenes, cues)
        self.assertFalse(self.main.history)
        with patch("adamcontroller.timeline.apply", wraps=apply) as fired:
            self.assertEqual(run.advance(0), [cues[0]])
            self.assertEqual(run.advance(0), [])
            self.assertEqual(run.advance(MAX_SECONDS + 1), list(cues[1:]))
            self.assertEqual(run.advance(MAX_SECONDS + 1), [])
            self.assertEqual(
                [c.args[1].id for c in fired.call_args_list], [c.scene_id for c in cues]
            )
        self.assertEqual(len(self.main.history), 2)  # The second cue was already satisfied.

    def test_stop_and_explicit_new_run(self):
        run = self.start()
        run.advance(1)
        before = deepcopy(self.studio.rooms)
        run.stop()
        run.stop()
        fresh = self.start()
        self.assertEqual(run.advance(8), [])
        self.assertEqual(self.studio.rooms, before)
        self.assertEqual(run.index, 1)
        self.assertEqual(fresh.advance(8), list(self.cues))
        self.assertEqual((self.main.left, self.main.right), (-18, -17))

    def test_bad_clock_stops_without_replaying_or_skipping_to_next_scene(self):
        for elapsed in (-1, 0, True, 0.5, None):
            with self.subTest(elapsed=elapsed):
                run = self.start()
                run.advance(1)
                with self.assertRaises(ValueError):
                    run.advance(elapsed)
                self.assertFalse(run.running)
                self.assertEqual(run.advance(8), [])
                self.assertEqual(run.index, 1)
                self.assertFalse(self.desk.muted)

    def test_preflight_future_ceiling_and_dim_restore(self):
        draft = deepcopy(self.studio)
        draft.apply(self.desk.id, "dim", True)
        dim = capture(draft, self.desk.id, "Dim")
        self.studio.configure(self.desk.id, -21, -22, -20)
        before = deepcopy(self.studio.rooms)
        with self.assertRaises(ValueError):
            Timeline(self.studio, (self.lower, dim), (self.cues[0], Cue(40, dim.id)))
        self.assertEqual(self.studio.rooms, before)
        # Only scheduled scenes must fit. A compatible scene preserves today's ceiling.
        self.studio.configure(self.main.id, -20, -20, -18)
        run = Timeline(self.studio, (self.lower, dim), (self.cues[0],))
        run.advance(1)
        self.assertEqual((self.main.left, self.main.right, self.main.ceiling), (-19, -18, -18))

    def test_changed_future_pair_or_group_blocks_earlier_cue(self):
        for change in (
            lambda: self.studio.apply(self.desk.id, "step", -1),
            lambda: self.studio.configure(self.desk.id, -18, -17, -1),
            lambda: self.studio.remove_group(self.group.id),
        ):
            run = self.start()
            change()
            prior = deepcopy(self.studio.rooms)
            with self.assertRaises(ValueError):
                run.advance(1)
            self.assertEqual(run.index, 0)
            self.assertFalse(run.running)
            self.assertEqual(run.advance(8), [])
            self.assertEqual(self.studio.rooms, prior)

    def test_drift_after_partial_run_and_unchanged_bystanders(self):
        run = self.start()
        self.studio.apply(self.other.id, "mute", True)
        run.advance(1)
        self.assertTrue(self.other.muted)
        self.studio.apply(self.main.id, "step", 1)
        prior = deepcopy(self.studio.rooms)
        with self.assertRaises(ValueError):
            run.advance(8)
        self.assertFalse(run.running)
        self.assertEqual(run.index, 1)
        self.assertEqual(self.studio.rooms, prior)

    def test_incomplete_apply_stops_before_next_cue(self):
        run = self.start()
        with patch("adamcontroller.timeline.apply", return_value=()) as calls:
            with self.assertRaises(ValueError):
                run.advance(8)
            calls.assert_called_once()
        self.assertFalse(run.running)
        self.assertEqual(run.advance(8), [])
        self.assertEqual(run.index, 0)
        self.assertFalse(self.desk.muted)

    def test_full_schedule_all_five_models_no_duplicate_writes(self):
        pairs = [p for r in self.studio.rooms for p in r.pairs if p.id != self.other.id]
        self.assertEqual(set(PAIR_MODELS), {p.model for p in pairs})
        group = self.studio.add_group("Five models", tuple(p.id for p in pairs))
        original = capture(self.studio, group.id, "Listen")
        draft = deepcopy(self.studio)
        draft.apply(group.id, "mute", True)
        quiet = capture(draft, group.id, "Mute")
        cues = tuple(Cue(i, original.id if i % 2 else quiet.id) for i in range(MAX_CUES))
        run = Timeline(self.studio, (quiet, original), cues)
        for i in range(MAX_CUES):
            self.assertEqual(run.advance(i), [cues[i]])
            self.assertTrue(all(p.muted == (i % 2 == 0) for p in pairs))
            self.assertEqual(run.advance(i), [])
        self.assertFalse(run.running)
        self.assertTrue(all(len(p.history) == MAX_HISTORY for p in pairs))
        self.assertFalse(self.other.history)
