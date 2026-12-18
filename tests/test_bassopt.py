"""Analytic bass maps, independent seat checks and bounded, silent ranking."""

import math
import unittest
from dataclasses import replace
from unittest.mock import patch

import numpy as np

from adamcontroller.alignment import BAND
from adamcontroller.bass import Layout, Sub, response
from adamcontroller.bassopt import PRIORITIES, SEATS, heatmap, optimise, points, score, sensitivity
from adamcontroller.placement import Plan


class BassScores(unittest.TestCase):
    def test_seats_follow_guided_order(self):
        layout = Layout(room=Plan(seat_x=1.5, seat_y=2, ear=0.9))
        self.assertEqual(len(SEATS), 5)
        np.testing.assert_allclose(
            points(layout),
            [
                (1.5, 2, 0.9),
                (1.3, 2, 0.9),
                (1.7, 2, 0.9),
                (1.5, 1.8, 0.9),
                (1.5, 2.2, 0.9),
            ],
        )

    def test_invalid_seats_never_silently_dropped(self):
        with self.assertRaisesRegex(ValueError, "20 cm forward"):
            optimise(Layout(room=Plan(seat_y=0.1)), PRIORITIES[0])
        with self.assertRaisesRegex(ValueError, "20 cm back"):
            score(Layout(subs=(Sub(x=2, y=2.12, z=1.2),)))
        with self.assertRaisesRegex(ValueError, "priority"):
            score(Layout(), "loudest")

    def test_all_metrics_against_individual_responses(self):
        layout = Layout(
            subs=(Sub(gain=-4), Sub(x=2.6, y=3.7, delay=3, invert=True)),
            hp="BW2",
            lp="LR4",
            hp_hz=86,
        )
        traces = [response(layout, BAND, seat=p) for p in points(layout)]
        levels = np.stack([r.db for r in traces])
        loss = np.stack([r.loss for r in traces])
        offset = -levels.mean()
        rms = np.array(
            [math.sqrt(sum((x + offset) ** 2 for x in row) / len(row)) for row in levels]
        )
        spread = math.sqrt(np.mean((levels.max(axis=0) - levels.min(axis=0)) ** 2))
        for i, priority in enumerate(PRIORITIES):
            result = score(layout, priority)
            self.assertAlmostEqual(result.offset, offset, places=9)
            np.testing.assert_allclose(result.rms, rms, atol=1e-9, rtol=0)
            self.assertAlmostEqual(result.mean, rms.mean(), places=9)
            self.assertAlmostEqual(result.worst, rms.max(), places=9)
            self.assertAlmostEqual(result.spread, spread, places=9)
            penalty = np.sqrt(np.mean((loss[0] if i == 0 else loss) ** 2))
            self.assertAlmostEqual(result.loss, penalty, places=9)
            expected = (
                rms[0],
                math.hypot((rms.mean() + rms.max()) / 2, 0.25 * spread),
                math.hypot(rms.max() / 2, spread),
            )[i]
            self.assertAlmostEqual(result.value, math.hypot(expected, penalty / 2), places=9)

    def test_global_level_match_keeps_seat_differences(self):
        layout = Layout()
        self.addCleanup(score.cache_clear)
        score.cache_clear()
        # Constant at each location but louder on the right. Individual normalisation
        # would hide these differences and produce a misleading zero error.
        levels = np.array([0, -3, 3, 0, 0])[:, None] * np.ones_like(BAND)
        with patch("adamcontroller.bassopt._paths", return_value=(10 ** ((levels + 8) / 20),)):
            result = score(layout)
        self.assertAlmostEqual(result.offset, -8)
        self.assertAlmostEqual(result.spread, 6)
        self.assertAlmostEqual(result.worst, 3)

    def test_independent_sensitivity_and_physical_bounds(self):
        a, b = Sub(delay=0), Sub(x=3, delay=25)
        layout = Layout(subs=(a, b))
        changes = sensitivity(layout)
        self.assertEqual(len(changes), 6)
        self.assertEqual(
            changes["Sub A +0.25 ms"],
            score(replace(layout, subs=(replace(a, delay=0.25), b))).value,
        )
        self.assertEqual(
            changes["Seat 10 cm forward"], score(replace(layout, room=Plan(seat_y=1.82))).value
        )
        self.assertNotIn("Seat 10 cm left", sensitivity(Layout(room=Plan(seat_x=0.25))))

    def test_shared_output_moves_both_delays(self):
        layout = Layout(subs=(Sub(delay=1), Sub(x=3, delay=1)), shared=True)
        changes = sensitivity(layout)
        self.assertEqual(len(changes), 6)
        moved = tuple(replace(s, delay=0.75) for s in layout.subs)
        self.assertEqual(changes["Both subs -0.25 ms"], score(replace(layout, subs=moved)).value)


class BassSearch(unittest.TestCase):
    def setUp(self):
        for path in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(path, side_effect=AssertionError(path)))
            self.addCleanup(guard.assert_not_called)

    def test_main_pair_move_is_optional(self):
        layout = Layout()
        self.assertEqual(optimise(layout), (score(layout),))
        results = optimise(layout, move=True)
        self.assertEqual(len(results), 10)
        self.assertLessEqual(results[0].value, score(layout).value)
        self.assertTrue(any(c.layout.room != layout.room for c in results))
        self.assertTrue(all(not c.layout.subs for c in results))
        self.assertEqual(layout, Layout())

    def test_recover_known_inverted_sub_early_by_three_and_half_ms(self):
        # Independent synthetic transfer functions at five positions. At 80 Hz
        # their LR4-weighted amplitude errors cancel across the whole band.
        layout = Layout(subs=(Sub(),))
        ratio = (BAND / 80) ** 4
        a = (1 - 0.6 / (1 + ratio)) * np.exp(-2j * np.pi * BAND * 0.005)
        b = -(1 + 0.6 * ratio / (1 + ratio)) * np.exp(-2j * np.pi * BAND * 0.0015)
        raw = tuple(np.tile(x, (5, 1)) for x in (a, b))
        self.addCleanup(score.cache_clear)
        score.cache_clear()
        with patch("adamcontroller.bassopt._paths", return_value=raw):
            best = optimise(layout)[0]
        self.assertEqual((best.layout.hp_hz, best.layout.lp_hz), (80, 80))
        self.assertTrue(best.layout.subs[0].invert)
        self.assertAlmostEqual(best.layout.subs[0].delay, 3.5, delta=0.25)
        self.assertLess(best.value, 1e-9)

    def test_independent_subs_swap_preserves_rank_and_models(self):
        a = Sub(model="Sub8 PRO", gain=-9, delay=1.25)
        b = Sub(x=3, y=3.71, model="Sub10 PRO", invert=True)
        layout = Layout(subs=(a, b), hp_hz=84, lp_hz=72)
        forward = optimise(layout)
        swapped = optimise(replace(layout, subs=(b, a)))
        self.assertGreater(len(forward), 1)
        self.assertEqual(len(forward), len(swapped))
        self.assertLessEqual(forward[0].value, score(layout).value)
        for row, other in zip(forward, swapped):
            self.assertEqual(row.layout.subs, other.layout.subs[::-1])
            self.assertEqual(
                (row.layout.hp_hz, row.layout.lp_hz), (other.layout.hp_hz, other.layout.lp_hz)
            )
            self.assertAlmostEqual(row.value, other.value, places=9)
            self.assertEqual(tuple(s.model for s in row.layout.subs), (a.model, b.model))

    def test_shared_search_preserves_link_and_progress(self):
        steps = []
        layout = Layout(subs=(Sub(), Sub(x=3)), shared=True)
        ranked = optimise(layout, PRIORITIES[2], move=True, progress=steps.append)
        self.assertTrue(all(type(step) is int for step in steps))
        self.assertEqual((steps[0], steps[-1]), (0, 100))
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(len(ranked), 10)
        self.assertEqual([s.value for s in ranked], sorted(s.value for s in ranked))
        self.assertLessEqual(ranked[0].value, score(layout, PRIORITIES[2]).value)
        for row in ranked:
            self.assertTrue(row.layout.shared)
            a, b = row.layout.subs
            self.assertEqual((a.delay, a.gain, a.invert), (b.delay, b.gain, b.invert))
            self.assertEqual(score(row.layout, PRIORITIES[2]), row)

    def test_cancel_discards_partial_rankings(self):
        layout = Layout(subs=(Sub(), Sub(x=3)))
        steps = []
        self.assertFalse(optimise(layout, cancel=lambda: True))
        result = optimise(layout, move=True, cancel=lambda: len(steps) >= 3, progress=steps.append)
        self.assertEqual(result, ())
        self.assertGreater(steps[-1], 0)
        self.assertLess(steps[-1], 100)
        self.assertEqual(layout, Layout(subs=(Sub(), Sub(x=3))))

    def test_disabled_filters_keep_original_frequencies(self):
        layout = Layout(subs=(Sub(),), hp="Off", lp="Off", hp_hz=112, lp_hz=66)
        for choice in optimise(layout, PRIORITIES[0]):
            self.assertEqual((choice.layout.hp_hz, choice.layout.lp_hz), (112, 66))


class BassMap(unittest.TestCase):
    def test_every_cell_against_two_direct_waves(self):
        plan = Plan(reflection=0)
        layout = Layout(room=plan)
        hz = 110
        grid = heatmap(layout, hz, 7, 5)
        self.assertEqual(grid.shape, (5, 7))
        for i, j in np.ndindex(grid.shape):
            pos = ((j + 0.5) * plan.width / 7, (i + 0.5) * plan.length / 5, plan.ear)
            a, b = (math.dist(pos, s) for s in plan.sources)
            power = a**-2 + b**-2 + 2 * math.cos(2 * math.pi * hz * (a - b) / 343) / (a * b)
            expected = 10 * math.log10(power / (1 / a + 1 / b) ** 2)
            self.assertAlmostEqual(grid[i, j], expected, places=9)
        np.testing.assert_allclose(grid[:, 3], 0, atol=1e-10)

    def test_reflections_with_two_subs_and_a_masked_cell(self):
        layout = Layout(subs=(Sub(x=0.5, y=0.5, z=1.2), Sub(x=3, gain=-3, delay=4)))
        grid = heatmap(layout, 80, 4, 5)
        self.assertTrue(np.isnan(grid[0, 0]))
        self.assertEqual(np.isnan(grid).sum(), 1)
        for i, j in np.ndindex(grid.shape):
            if (i, j) == (0, 0):
                continue
            trace = response(layout, [80], (j + 0.5, i + 0.5, 1.2))
            self.assertAlmostEqual(grid[i, j], trace.db[0], places=9)

    def test_all_masked_is_allowed(self):
        layout = Layout(room=Plan(seat_x=1), subs=(Sub(x=2, y=2.5, z=1.2),))
        self.assertTrue(np.isnan(heatmap(layout, 90, 1, 1)).all())

    def test_bounds(self):
        for hz, x, y in (
            (19, 2, 2),
            (301, 2, 2),
            (float("nan"), 2, 2),
            (20, True, 1),
            (20, 0, 1),
            (20, 1, 257),
        ):
            with self.subTest(hz=hz, x=x, y=y), self.assertRaises(ValueError):
                heatmap(Layout(), hz, x, y)
