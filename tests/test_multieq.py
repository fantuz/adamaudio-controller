"""Offline predictions across seats. No audio recordings or speaker settings."""

import json
import unittest
from dataclasses import replace

import numpy as np

from adamcontroller.correction import apply_filters
from adamcontroller.multieq import CONSERVATIVE, STANDARD, example, groups, optimize
from adamcontroller.project import CUSTOM, Settings
from adamcontroller.response import Curve, corrected_copy


class SharedCuts(unittest.TestCase):
    def setUp(self):
        self.curves = example()
        self.a, self.b, self.c = self.curves

    def test_conservative_finds_shared_peak_only(self):
        result = optimize(self.curves)
        self.assertEqual(result.profile, CONSERVATIVE)
        self.assertEqual(len(result.filters), 1)
        cut = result.filters[0]
        self.assertAlmostEqual(cut.frequency, 80, delta=2)
        self.assertTrue(-3 <= cut.gain <= -0.5)
        self.assertTrue(all(p.benefit > 0 for p in result.positions))

    def test_rank_by_mean_error_when_each_cut_is_removed(self):
        result = optimize(self.curves, profile=STANDARD)
        ranked = result.ranked_cuts()
        self.assertGreaterEqual(ranked[0][1], ranked[1][1])
        for cut, benefit in ranked:
            remaining = [c for c in result.filters if c != cut]
            errors = [
                np.sqrt(np.mean((p.before + apply_filters(p.hz, remaining) - p.target) ** 2))
                - p.rms_after
                for p in result.positions
            ]
            self.assertAlmostEqual(benefit, np.mean(errors))
        self.assertAlmostEqual(
            json.loads(result.report())["ranked_cuts"][0]["mean_contribution_db"], ranked[0][1]
        )

    def test_standard_does_not_fit_single_position_peak(self):
        result = optimize(self.curves, profile=STANDARD)
        self.assertEqual(len(result.filters), 2)
        np.testing.assert_allclose(sorted(f.frequency for f in result.filters), [80, 200], atol=4)
        self.assertTrue(all(f.gain < 0 for f in result.filters))

    def test_power_mean_improvement_cannot_mask_local_regression(self):
        conflict = example(conflict=True)
        standard = optimize(conflict, profile=STANDARD)
        self.assertGreater(standard.average.benefit, 0)
        self.assertGreater(sum(p.benefit for p in standard.positions), 0)
        worst = standard.positions[-1]
        self.assertLess(worst.benefit, 0)
        self.assertIn(worst.position, " ".join(standard.warnings))
        conservative = optimize(conflict)
        self.assertFalse(conservative.filters)
        self.assertIn("No useful shared cut", " ".join(conservative.warnings))

    def test_local_anomaly_has_no_shared_cut_even_in_standard(self):
        flat = replace(self.b, db=np.zeros_like(self.b.db))
        for profile in (STANDARD, CONSERVATIVE):
            result = optimize([self.a, flat], profile=profile)
            self.assertFalse(result.filters)
            self.assertEqual(result.average.benefit, 0)

    def test_equal_votes_do_not_constitute_a_majority(self):
        flat = replace(self.c, db=np.zeros_like(self.c.db))
        result = optimize([self.a, self.b, flat, replace(flat, position="Back")], profile=STANDARD)
        self.assertFalse(result.filters)

    def test_same_filter_response_at_every_position_and_power_mean(self):
        result = optimize(self.curves, profile=STANDARD)
        p = result.average
        expected = 10 * np.log10(np.mean([10 ** (v.before / 10) for v in result.positions], axis=0))
        np.testing.assert_allclose(p.before, expected)
        change = apply_filters(p.hz, result.filters)
        for v in [p, *result.positions]:
            np.testing.assert_allclose(v.predicted - v.before, change, atol=1e-12)
            self.assertAlmostEqual(v.rms_after, np.sqrt(np.mean((v.predicted - v.target) ** 2)))
            self.assertAlmostEqual(v.rms_before, np.sqrt(np.mean((v.before - v.target) ** 2)))

    def test_reordered_positions_and_constant_level_offsets(self):
        base = optimize(self.curves)
        shifted = optimize([self.c, replace(self.b, db=self.b.db + 33), self.a])
        self.assertEqual(base.filters, shifted.filters)
        self.assertEqual(
            [p.position for p in base.positions], [p.position for p in shifted.positions]
        )
        gains = [p.benefit for p in base.positions]
        self.assertEqual(gains, sorted(gains, reverse=True))
        np.testing.assert_allclose(base.average.before, shifted.average.before, atol=1e-12)

    def test_cut_limits_cover_intermediate_frequencies(self):
        for limit in (1, 2.5, 4.1, 6):
            result = optimize(self.curves, Settings(max_cut=limit), profile=STANDARD)
            self.assertTrue(result.filters)
            delta = apply_filters(np.geomspace(20, 20000, 50001), result.filters)
            self.assertGreaterEqual(delta.min(), -limit - 1e-9)
            self.assertLessEqual(delta.max(), 1e-9)
        self.assertEqual(
            len(optimize(self.curves, Settings(max_filters=1), profile=STANDARD).filters), 1
        )

    def test_peak_requires_real_measured_support(self):
        hz = np.array([20, 40, 80, 150, 500, 1000, 2000])
        spike = [replace(v, hz=hz, db=[0, 0, 15, 0, 0, 0, 0]) for v in self.curves]
        self.assertFalse(optimize(spike, profile=STANDARD).filters)

    def test_no_boost_for_deep_dips(self):
        dips = [replace(c, db=-2 * c.db) for c in self.curves]
        result = optimize(dips)
        self.assertFalse(result.filters)
        self.assertIn("Deep dips", " ".join(result.warnings))

    def test_interpolate_only_shared_band(self):
        hz = np.geomspace(55, 350, 120)
        limited = replace(self.b, hz=hz, db=np.interp(hz, self.b.hz, self.b.db))
        result = optimize([self.a, limited])
        np.testing.assert_allclose(result.average.hz[[0, -1]], [55, 350])
        self.assertIn("Restricted", " ".join(result.warnings))
        self.assertIn("midrange", " ".join(result.warnings))

    def test_empty_or_unsupported_band_rejected(self):
        for hz in ([600, 800], [20, 20000]):
            with self.subTest(hz=hz), self.assertRaises(ValueError):
                optimize([self.a, replace(self.b, hz=hz, db=[0, 0])])

    def test_custom_target_quality_and_coverage(self):
        settings = Settings(target=CUSTOM)
        custom = Curve("Test", [20, 20000], [0, 0], simulated=True)
        self.assertEqual(
            optimize(self.curves, settings, custom).filters, optimize(self.curves).filters
        )
        for other in (
            None,
            replace(custom, side="Both"),
            replace(custom, warnings=("Dropout",)),
            replace(custom, simulated=False),
            replace(custom, hz=[70, 100]),
        ):
            with self.subTest(target=other), self.assertRaises(ValueError):
                optimize(self.curves, settings, other)

    def test_all_compatibility_gates(self):
        for change in (
            dict(side=""),
            dict(side="Both"),
            dict(side="Right"),
            dict(simulated=False),
            dict(tag="UNR"),
            dict(corrected=True),
            dict(warnings=("Unstable repeats",)),
            dict(position=""),
            dict(position=" average "),
            dict(position=" SeaT "),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                optimize([self.a, replace(self.b, **change)])
        for curves in ([], [self.a]):
            with self.assertRaises(ValueError):
                optimize(curves)

    def test_strict_bounds(self):
        for settings in (
            Settings(low=0),
            Settings(low=800),
            Settings(max_cut=0),
            Settings(max_filters=7),
            Settings(max_cut=True),
            Settings(max_filters=False),
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                optimize(self.curves, settings)
        with self.assertRaises(ValueError):
            optimize(self.curves, profile="Maximum")

    def test_groups_exclude_invalid_averages_flagged_and_repeats(self):
        other = [replace(self.a, side="Right"), replace(self.b, side="Right")]
        curves = [
            self.a,
            replace(self.a, position="Average"),
            replace(self.c, warnings=("Check",)),
            replace(self.c, corrected=True),
            replace(self.c, side="Both"),
            self.b,
            *other,
        ]
        self.assertEqual(groups(curves), [(self.a, self.b), tuple(other)])
        self.assertFalse(groups([self.a, self.a]))

    def test_mic_repeat_evidence(self):
        real = [
            corrected_copy(
                replace(c, simulated=False, clear_takes=2),
                ([20, 20000], [0, 0]),
                orientation="90°",
            )
            for c in self.curves
        ]
        self.assertFalse(optimize(real).warnings)
        real[1] = replace(real[1], clear_takes=1)
        self.assertIn("Repeat", " ".join(optimize(real).warnings))

    def test_report_contains_shared_filters_without_source_file_names(self):
        curves = example(conflict=True)
        curves[0] = replace(curves[0], name="privatefilename.txt")
        result = optimize(curves, profile=STANDARD)
        raw = result.report()
        data = json.loads(raw)
        self.assertNotIn("privatefilename", raw)
        self.assertTrue(data["simulated"])
        self.assertEqual(len(data["predicted_filters"]), len(result.filters))
        self.assertEqual(data["warnings"], list(result.warnings))
        self.assertEqual(len(data["rms_error"]), 4)
        self.assertLess(data["rms_error"][-1]["improvement_db"], 0)
