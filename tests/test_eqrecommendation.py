"""Silent, cut-only guidance. Never assume a good average benefits every position."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller import eqvalidation as validation
from adamcontroller import multieq, project
from adamcontroller.cli import main
from adamcontroller.response import corrected_copy


class EQRecommendation(unittest.TestCase):
    def test_shared_peaks_and_conflict(self):
        for conflict, choice in ((False, "Standard"), (True, "No correction")):
            curves = multieq.example(conflict, five=True)
            result = validation.assess(curves)
            advice = result.recommendation
            self.assertEqual(advice.profile, choice)
            self.assertEqual(advice.evidence, "Demo")
            self.assertIn(advice.reason, validation.report(result))
            for strategy in result.strategies:
                preview = multieq.optimize(curves, profile=strategy.profile)
                worst = min(p.benefit for p in preview.positions)
                self.assertAlmostEqual(strategy.preview_worst, worst, places=8)
                mean = sum(p.benefit for p in strategy.predictions) / len(curves)
                self.assertAlmostEqual(strategy.mean_benefit, mean, places=8)
            if conflict:
                self.assertGreater(strategy.mean_benefit, 0)
                self.assertLess(strategy.worst_benefit, 0)
                self.assertIn("worse", advice.reason.lower())

    def test_small_extra_gain_prefers_conservative(self):
        curves = multieq.example(five=True)
        result = validation.assess(curves, project.Settings(max_filters=1, max_cut=3))
        self.assertEqual(result.recommendation.profile, "Conservative")
        first, second = result.strategies
        self.assertGreater(second.mean_benefit, first.mean_benefit)
        self.assertLess(second.mean_benefit - first.mean_benefit, 0.1)

    def test_full_preview_and_worst_holdout_can_veto_a_good_mean(self):
        first, second = validation.assess(multieq.example(five=True)).strategies
        # A profile can pass every held-out fit yet disappoint on the final fit.
        for minimum in (-0.2, 0.099, first.preview_worst - 0.01):
            weaker = replace(second, preview_worst=minimum)
            pick = validation._recommend(first, weaker, "Repeatable")
            self.assertEqual(pick.profile, "Conservative")
        positions = list(second.predictions)
        positions[0] = replace(positions[0], predicted=positions[0].before - 0.2)
        weaker = replace(second, predictions=tuple(positions))
        self.assertGreater(weaker.mean_benefit - first.mean_benefit, 0.1)
        self.assertEqual(validation._recommend(first, weaker, "Demo").profile, "Conservative")
        weak_first = replace(first, preview_worst=0)
        self.assertEqual(validation._recommend(weak_first, second, "Demo").profile, "Standard")
        self.assertEqual(
            validation._recommend(weak_first, second, "Limited").profile, "No correction"
        )
        self.assertEqual(
            validation._recommend(weak_first, replace(second, preview_worst=0.1), "Demo").profile,
            "Standard",
        )

    def test_flat_or_repeated_inputs_withhold_recommendation(self):
        curves = multieq.example()
        flat = [replace(c, db=np.zeros_like(c.db)) for c in curves]
        self.assertEqual(validation.assess(flat).recommendation.profile, "No correction")
        curves[1] = replace(curves[0], position="Second place")
        advice = validation.assess(curves).recommendation
        self.assertEqual(advice.profile, "No correction")
        self.assertIn("independent", advice.reason)

    def test_weakest_measured_position_limits_both_profiles(self):
        # Generated metadata here only exercises the same gates as imported responses.
        for count, corrected, evidence, choice in (
            (0, True, "Unknown", "No correction"),
            (1, True, "Single", "No correction"),
            (2, False, "Limited", "Conservative"),
            (2, True, "Repeatable", "Standard"),
        ):
            curves = [
                replace(c, simulated=False, clear_takes=3) for c in multieq.example(five=True)
            ]
            if corrected:
                curves = [
                    corrected_copy(c, ([20, 20000], [0, 0]), orientation="90°") for c in curves
                ]
            curves[-1] = replace(curves[-1], clear_takes=count)
            advice = validation.assess(curves).recommendation
            self.assertEqual((advice.evidence, advice.profile), (evidence, choice))


class EQRecommendationCLI(unittest.TestCase):
    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with (
            patch("socket.socket", side_effect=AssertionError("Unexpected network access")),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            status = main(["recommend-eq", *map(str, args)])
        self.assertEqual(status, expected, err.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue() + err.getvalue())
        if expected:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue())
        else:
            self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_cli_examples_match_desktop(self):
        for fixture, choice in (
            ("shared", "Standard"),
            ("one-cut", "Conservative"),
            ("conflict", "No correction"),
        ):
            data = json.loads(self.invoke("--example", fixture, "--json"))
            self.assertTrue(data["simulated"])
            self.assertTrue(data["prediction"])
            self.assertEqual(data["recommendation"], choice)
            self.assertEqual(len(data["profiles"]), 2)
            self.assertIn(choice, self.invoke("--example", fixture))

    def test_cli_project_preserves_data_and_requires_explicit_group(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "PRIVATE.adamproj"
        left = multieq.example(five=True)
        right = [
            replace(c, side="Right", tag="PRIVATE", name="PRIVATE")
            for c in multieq.example(True, five=True)
        ]
        path.write_text(project.project_text(left + right, project.Settings()), encoding="utf8")
        original = path.read_bytes()
        self.invoke("--project", path, expected=2)
        self.invoke("--project", path, "--group", 0, expected=2)
        self.invoke("--project", path, "--group", 3, expected=2)
        self.invoke("--project", "//PRIVATE/share", expected=2)
        self.invoke("--example", "shared", "--group", 1, expected=2)
        result = json.loads(self.invoke("--project", path, "--group", 2, "--json"))
        self.assertEqual(result["side"], "Right")
        self.assertEqual(result["recommendation"], "No correction")
        self.assertIn("Standard", self.invoke("--project", path, "--group", 1))
        self.assertEqual(path.read_bytes(), original)
