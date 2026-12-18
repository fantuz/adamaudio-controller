"""Proof of queue behaviour and guarded recovery with no device or network access."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from adamcontroller import matchcycle, scenes
from adamcontroller.automation import Gateway, studio_snapshot
from adamcontroller.matchcycle import run_cycle
from adamcontroller.matchplan import build_plan, reference
from adamcontroller.studio import MAX_HISTORY, PAIR_MODELS, Studio


class MatchCycleTests(unittest.TestCase):
    def setUp(self):
        self.studio = Studio()
        self.pair = self.studio.rooms[0].pairs[0]
        self.twin = self.studio.rooms[3].pairs[0]
        self.input = reference()
        self.plan = build_plan(self.studio, self.pair.id, self.input)
        for name in (
            "socket.socket",
            "adamcontroller.automation.access_token",
            "pathlib.Path.open",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)

    def test_complete_and_interrupted_each_profile(self):
        self.assertEqual(set(PAIR_MODELS), {"A4V", "A44H", "A7V", "A77H", "A8H"})
        for model in PAIR_MODELS:
            pair = self.studio.add_room(model, (model,)).pairs[0]
            plan = build_plan(self.studio, pair.id, self.input)
            before = self.studio.document()
            for stop in (True, False):
                with self.subTest(model=model, interrupt=stop):
                    with patch.object(
                        matchcycle, "apply_plan", wraps=matchcycle.apply_plan
                    ) as apply:
                        result = run_cycle(self.studio, plan, interrupt=stop)
                    self.assertEqual(apply.call_count, 0 if stop else 1)
                    self.assertIs(result["interrupted"], stop)
                    for flag in ("restored", "stale_blocked", "bystanders_unchanged"):
                        self.assertIs(result[flag], True)
                    rows = result["events"]
                    self.assertEqual(
                        [r["stage"] for r in rows],
                        [
                            "Baseline",
                            "Queue expiry",
                            "Automation",
                            "Interrupted" if stop else "Match",
                            "Restored",
                            "Isolation",
                        ],
                    )
                    self.assertIn("500 ms", rows[1]["detail"])
                    self.assertIn("mute on", rows[2]["detail"])
                    if not stop:
                        self.assertIn("Left -10.5 dB", rows[3]["detail"])
                        self.assertIn("Right -8.5 dB", rows[3]["detail"])
                    self.assertEqual(rows[0]["detail"], rows[4]["detail"])
                    self.assertEqual(self.studio.document(), before)

    def test_muted_tight_ceiling_and_full_undo_remain_intact(self):
        s, pair = self.studio, self.pair
        for _ in range(MAX_HISTORY):
            s.apply(pair.id, "mute", not pair.muted)
        s.configure(pair.id, -37, -20, -20)
        s.apply(pair.id, "mute", True)
        plan = build_plan(s, pair.id, self.input)
        before = s.document()
        rows = run_cycle(s, plan)["events"]
        self.assertIn("mute off", rows[2]["detail"])
        self.assertIn("Left -20.0 dB", rows[3]["detail"])
        self.assertIn("mute on", rows[4]["detail"])
        self.assertEqual(before, s.document())
        self.assertEqual(len(pair.checkpoints), MAX_HISTORY)

    def test_same_model_twin_redaction_and_determinism(self):
        self.studio.rooms[0].name = "Private room"
        self.studio.apply(self.twin.id, "step", -1)
        before = self.studio.document()
        gateways = []

        def create(*args, **kwargs):
            gateway = Gateway(*args, **kwargs)
            gateways.append(gateway)
            return gateway

        with patch.object(matchcycle, "Gateway", side_effect=create):
            result = run_cycle(self.studio, self.plan)
            self.assertEqual(run_cycle(self.studio, self.plan), result)
        self.assertEqual(before, self.studio.document())
        self.assertNotEqual(gateways[0].token, gateways[1].token)
        text = json.dumps(result)
        for value in ("Private room", self.pair.id, self.twin.id, self.plan.before.id):
            self.assertNotIn(value, text)
        for gateway in gateways:
            self.assertIn(self.pair.id, gateway.http_base)
            self.assertNotIn(gateway.token, text)
            self.assertEqual(gateway.request(gateway.token, "status")[0], 503)

    def test_already_matched_traces_still_exercise_recovery(self):
        measurement = replace(self.input, left=replace(self.input.left, db=self.input.right.db))
        plan = build_plan(self.studio, self.pair.id, measurement)
        rows = run_cycle(self.studio, plan)["events"]
        self.assertEqual(rows[0]["detail"], rows[3]["detail"])
        self.assertEqual(rows[0]["detail"], rows[4]["detail"])

    def test_invalid_stale_or_changed_plan_rejected_before_automation(self):
        plans = [
            replace(self.plan, left_db=1.5),
            replace(self.plan, matched=replace(self.plan.matched, target_id=self.twin.id)),
            replace(
                self.plan, before=replace(self.plan.before, target_id=self.studio.groups[0].id)
            ),
        ]
        with patch.object(matchcycle, "Gateway") as gateway:
            for plan in plans:
                with self.assertRaises(ValueError):
                    run_cycle(self.studio, plan)
            with self.assertRaises(ValueError):
                run_cycle(self.studio, self.plan, interrupt=1)
            self.studio.configure(self.pair.id, self.pair.left, self.pair.right, -1)
            with self.assertRaises(ValueError):
                run_cycle(self.studio, self.plan)
            gateway.assert_not_called()

    def test_delayed_delivery_or_replayed_command_rejected(self):
        action = ("mute", True)
        for returns in ([action], [None, action, action], [None, ("step", 1)]):
            with (
                patch.object(Gateway, "take", side_effect=returns),
                patch.object(Studio, "apply") as apply,
            ):
                with self.assertRaises(ValueError):
                    run_cycle(self.studio, self.plan)
                apply.assert_not_called()

    def test_automation_readback_wrong_target_is_a_failure(self):
        def wrong_target(target, pairs):
            return studio_snapshot(self.twin.id, pairs)

        with patch.object(matchcycle, "studio_snapshot", side_effect=wrong_target):
            with self.assertRaisesRegex(ValueError, "readback"):
                run_cycle(self.studio, self.plan)

    def test_bystander_history_detected_even_if_levels_match(self):
        def extra_write(studio, plan):
            studio.apply(self.twin.id, "step", -1)
            studio.apply(self.twin.id, "step", 1)

        with patch.object(matchcycle, "apply_plan", side_effect=extra_write):
            with self.assertRaisesRegex(ValueError, "history"):
                run_cycle(self.studio, self.plan)
        self.assertEqual(self.twin.checkpoints, [])

    def test_drift_before_recovery_is_never_overwritten(self):
        apply = scenes.apply
        for stop in (False, True):
            recovery = []

            def drift(studio, scene, expected):
                if scene == self.plan.before and (
                    stop or expected.members == self.plan.matched.members
                ):
                    studio.apply(self.pair.id, "step", -1)
                    recovery.append(studio.pair(self.pair.id))
                return apply(studio, scene, expected)

            baseline = self.studio.document()
            with patch.object(scenes, "apply", side_effect=drift):
                with self.assertRaisesRegex(ValueError, "stale"):
                    run_cycle(self.studio, self.plan, interrupt=stop)
            self.assertEqual(len(recovery), 1)
            self.assertEqual(recovery[0].left, -19 if stop else -22)
            self.assertEqual(self.studio.document(), baseline)
