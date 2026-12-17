"""Independent room-response checks and offscreen planner interaction."""

import os
import time
import unittest
from dataclasses import replace
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.alignment import (
    BAND,
    Alignment,
    baseline,
    finalists,
    listening_points,
    locations,
    rank_location,
)
from adamcontroller.alignmentui import AlignmentDialog
from adamcontroller.placement import Plan, response
from adamcontroller.placementui import PlacementTab


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        self.plan = Plan(sub=True)
        self.points = listening_points(self.plan, 0.2)

    def test_main_and_adjacent_seats(self):
        self.assertEqual([s.seat_x for s in self.points], [2, 1.8, 2.2])

    def test_single_seat(self):
        self.assertEqual(listening_points(self.plan, 0), (self.plan,))

    def test_near_wall(self):
        with self.assertRaisesRegex(ValueError, "seat x"):
            listening_points(replace(self.plan, seat_x=0.12), 0.2)

    def test_bounds(self):
        for span in (-1, True, 1.1, float("nan"), None):
            with self.subTest(span=span), self.assertRaises(ValueError):
                listening_points(self.plan, span)

    def test_requires_sub(self):
        with self.assertRaises(ValueError):
            listening_points(Plan(), 0.2)

    def test_fixed_position(self):
        self.assertEqual(list(locations(self.plan, False)), [(2, 0.3)])

    def test_never_duplicate_position(self):
        options = list(locations(replace(self.plan, sub_y=0.5), True))
        self.assertEqual(options, [(2, 0.5), (1, 0.5), (3, 0.5)])

    def test_listener_collision_excluded(self):
        seats = listening_points(replace(self.plan, sub_z=1.2), 0.2)
        self.assertFalse(rank_location(seats, (1.8, 1.92)))

    def test_score_weights_worst_seat(self):
        self.assertEqual(Alignment(self.plan, (1, 2, 6)).score, 4.5)

    def test_range_and_spacing(self):
        self.assertEqual((BAND[0], BAND[-1]), (30, 160))
        np.testing.assert_allclose(np.diff(np.log(BAND)), np.log(160 / 30) / 120)

    def test_all_ranked_errors_match_planner(self):
        candidates = rank_location(self.points, (1.1, 0.65), limit=12)
        self.assertEqual(len(candidates), 12)
        for result in candidates:
            for seat, err in zip(self.points, result.errors):
                alternative = replace(result.plan, seat_x=seat.seat_x)
                expected = np.sqrt(np.mean(response(alternative, BAND) ** 2))
                self.assertAlmostEqual(err, expected, places=9)

    def test_keeps_unusual_baseline_in_search(self):
        p = replace(self.plan, crossover=179, delay=22.85, sub_gain=-14.55, invert=True)
        seats = listening_points(p, 0)
        best = rank_location(seats, (p.sub_x, p.sub_y), 1)[0]
        self.assertLessEqual(best.score, baseline(seats).score + 1e-9)

    def test_reference_is_improved(self):
        top = rank_location(self.points, (2, 0.3), 1)[0]
        self.assertLess(top.score, baseline(self.points).score)
        self.assertEqual(top.plan.crossover, 100)
        self.assertEqual(top.plan.sub_gain, -3)
        self.assertFalse(top.plan.invert)

    def test_location_diversity(self):
        groups = [rank_location(self.points, pos) for pos in locations(self.plan, True)]
        ranked = finalists(groups)
        self.assertEqual(len(ranked), 10)
        self.assertTrue(all(g[0] in ranked for g in groups))
        self.assertEqual(ranked, sorted(ranked, key=lambda item: item.score))

    def test_reference_has_symmetric_side_errors(self):
        errors = baseline(self.points).errors
        self.assertAlmostEqual(errors[1], errors[2])

    def test_deterministic_no_mutation(self):
        a = rank_location(self.points, (1, 0.5))
        b = rank_location(self.points, (1, 0.5))
        self.assertEqual(a, b)
        self.assertEqual(self.plan, Plan(sub=True))

    def test_stores_best_inverted_polarity_if_needed(self):
        p = replace(self.plan, reflection=0, sub_y=4.85, seat_y=1.05)
        rows = rank_location((p,), (2, 4.85), limit=2000)
        inverted = next(a for a in rows if a.plan.invert and a.plan.delay == 0)
        self.assertAlmostEqual(baseline((inverted.plan,)).score, inverted.score)


class AlignmentWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(name, side_effect=AssertionError))
            self.addCleanup(guard.assert_not_called)

    def dialog(self, plan=Plan(sub=True)):
        d = AlignmentDialog(plan)
        self.addCleanup(d.close)
        d.show()
        return d

    def wait(self, d):
        end = time.monotonic() + 6
        while d.timer.isActive() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(d.use.isEnabled())

    def test_switch_seat_preserves_main_choice(self):
        d = self.dialog()
        self.wait(d)
        d.grid.setCurrentCell(1, 0)
        chosen = d.choice
        d.seat.setCurrentIndex(2)
        self.assertEqual(d.choice, chosen)
        self.assertEqual(d.map.plan.seat_x, 2.2)
        self.assertEqual(d.map.reference.seat_x, 2.2)
        self.assertEqual(d.choice.seat_x, 2)

    def test_cancel_stops_updates(self):
        d = self.dialog()
        d.reject()
        self.assertFalse(d.timer.isActive())
        self.assertFalse(d.result())

    def test_invalid_offsets_clear_previous_choice(self):
        d = self.dialog(replace(Plan(sub=True), seat_x=0.4))
        self.wait(d)
        d.span.setValue(0.5)
        self.assertIsNone(d.choice)
        self.assertFalse(d.use.isEnabled())
        self.assertEqual(d.grid.rowCount(), 0)
        d.span.setValue(0)
        self.wait(d)
        self.assertEqual(d.seat.count(), 1)

    def test_change_search_during_run(self):
        d = self.dialog()
        d.move.setChecked(False)
        self.wait(d)
        self.assertEqual({(a.plan.sub_x, a.plan.sub_y) for a in d.results}, {(2, 0.3)})

    def test_planner_enablement(self):
        tab = PlacementTab()
        self.addCleanup(tab.deleteLater)
        self.assertFalse(tab.align.isEnabled())
        tab.sub.click()
        self.assertTrue(tab.align.isEnabled())
        tab.fields["seat_x"].setValue(4)
        self.assertFalse(tab.align.isEnabled())

    def test_accept_preserves_original_as_reference(self):
        tab = PlacementTab()
        self.addCleanup(tab.deleteLater)
        tab.sub.click()
        before = tab.map.plan

        def choose(d):
            self.wait(d)
            d.accept()
            return d.result()

        with patch.object(AlignmentDialog, "exec", choose):
            tab.optimise()
        self.assertEqual(tab.map.reference, before)
        self.assertNotEqual(tab.map.plan, before)
        self.assertAlmostEqual(tab.map.plan.sub_gain, -3)
