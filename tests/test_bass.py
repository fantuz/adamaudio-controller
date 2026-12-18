"""Analytical crossover and delay checks, legacy parity and silent imported predictions."""

import json
import unittest
from dataclasses import FrozenInstanceError, replace
from math import dist
from unittest.mock import patch

import numpy as np

from adamcontroller import bass, placement
from adamcontroller.alignment import BAND
from adamcontroller.bass import Layout, Sub, filters, referenced, response
from adamcontroller.placement import Plan
from adamcontroller.response import Curve


class LayoutTests(unittest.TestCase):
    def test_only_silent_immutable_source_descriptions(self):
        with patch("socket.socket", side_effect=AssertionError("Network access")):
            a = Sub(model="Sub8 PRO")
            b = Sub(model="Sub10 PRO", x=3)
            layout = Layout(subs=(a, b), shared=True)
            with self.assertRaises(FrozenInstanceError):
                layout.subs[1].gain = -1
            with self.assertRaises(FrozenInstanceError):
                layout.room.seat_y = 1.9
            # Labels neither alter pressure nor grant different capabilities.
            generic = Layout(subs=(Sub(), Sub(x=3)))
            np.testing.assert_array_equal(response(layout).db, response(generic).db)

    def test_rejects_incompatible_shared_outputs_and_invalid_geometry(self):
        a = Sub()
        for kwargs in (
            dict(subs=[a]),
            dict(subs=("Sub8 PRO",)),
            dict(subs=(a,) * 3),
            dict(shared=1),
            dict(shared=True, subs=(a,)),
            dict(shared=True, subs=(a, Sub(gain=-1))),
            dict(shared=True, subs=(a, Sub(delay=0.1))),
            dict(shared=True, subs=(a, Sub(invert=True))),
            dict(hp_hz=False),
            dict(lp_hz=float("nan")),
            dict(hp_hz=181),
            dict(lp_hz=34),
            dict(hp="Unknown"),
            dict(lp=[]),
            dict(subs=(a, Sub(x=4))),
            dict(subs=(Sub(*Plan().seat),)),
            dict(room=Plan(sub=True)),
        ):
            with self.subTest(args=kwargs), self.assertRaises(ValueError):
                Layout(**kwargs)
        for kwargs in (
            dict(x=False),
            dict(y=0),
            dict(z=9),
            dict(gain=float("inf")),
            dict(delay=-1),
            dict(invert=0),
            dict(model="A7V"),
        ):
            with self.subTest(args=kwargs), self.assertRaises(ValueError):
                Sub(**kwargs)

    def test_old_planner_matches_full_sweep(self):
        for p in (
            Plan(),
            Plan(reflection=0, seat_x=2.35),
            Plan(sub=True),
            Plan(sub=True, seat_x=1.8, crossover=95, delay=3.75, invert=True, sub_gain=-2.5),
            Plan(sub=True, reflection=0.9, sub_x=1.1, sub_y=2.5, sub_z=0.2),
        ):
            with self.subTest(plan=p):
                layout = bass.from_plan(p)
                self.assertEqual(layout.sources, p.sources)
                np.testing.assert_allclose(
                    response(layout).db, placement.response(p), rtol=0, atol=1e-9
                )

    def test_grid_and_single_seat_are_identical(self):
        points = [[0.01, 0.01, 1], [2.0, 2.1, 1.2], [3.17, 0.35, 0.6]]
        freq = [20, 31.5, 97, 160, 300]
        for count in range(3):
            subs = (Sub(delay=3.5), Sub(x=2.6, gain=-2.3, delay=0.75, invert=True))[:count]
            layout = Layout(subs=subs, hp="BW1", lp="LR2", hp_hz=55, lp_hz=115)
            grid = bass.summed(layout, freq, points)
            self.assertEqual(grid.shape, (len(points), len(freq)))
            for row, point in zip(grid, points):
                np.testing.assert_allclose(row, response(layout, freq, point).total, atol=1e-12)

    def test_rejects_invalid_frequencies_and_positions(self):
        for freq in ([], [[80]], [80, 80], [0], [75, 31], [float("nan")], [True], [1j]):
            with self.subTest(freq=freq), self.assertRaises(ValueError):
                response(Layout(), freq)
        for point in ((0, 1, 2), (2, 2), (1, 2, float("inf")), (1.15, 0.46, 1.2)):
            with self.subTest(point=point), self.assertRaises(ValueError):
                response(Layout(), seat=point)


class FilterTests(unittest.TestCase):
    def test_complex_response_against_analogue_poles(self):
        # Independent pole expansion, including nonmatching passband edges.
        for family in bass.FILTERS:
            with self.subTest(family=family):
                layout = Layout(subs=(Sub(),), hp=family, lp=family, hp_hz=75, lp_hz=105)
                high, low = filters(layout, BAND)
                if family == "Off":
                    np.testing.assert_array_equal(high, np.ones_like(BAND))
                    np.testing.assert_array_equal(low, np.ones_like(BAND))
                    continue
                repetitions = 2 if family.startswith("LR") else 1
                order = int(family[-1]) // repetitions
                poles = np.exp(1j * np.pi * (0.5 + (np.arange(order) + 0.5) / order))
                for hp, cutoff, actual in ((True, 75, high), (False, 105, low)):
                    s = 1j * BAND / cutoff
                    numerator = s**order if hp else 1
                    result = (numerator / np.prod(s - poles[:, None], axis=0)) ** repetitions
                    np.testing.assert_allclose(actual, result, atol=1e-12, rtol=0)

    def test_stereo_bypasses_filters_and_reports_geometric_delay(self):
        room = Plan(reflection=0)
        layout = Layout(room, hp="BW4", hp_hz=175)
        r = response(layout)
        np.testing.assert_allclose(r.db, 0, atol=1e-11)
        np.testing.assert_allclose(r.loss, 0, atol=1e-11)
        ms = 1000 * dist(room.seat, room.sources[0]) / 343.0
        self.assertFalse(np.any(np.ma.getmaskarray(r.group_ms)))
        np.testing.assert_allclose(r.group_ms, ms, atol=1e-9, rtol=0)

    def test_lr2_and_lr4_polarity_and_half_cycle(self):
        room = Plan(reflection=0)
        sub = Sub(*room.sources[0])
        for shape, polarity in (("LR4", False), ("LR2", True)):
            with self.subTest(shape=shape):
                aligned = replace(sub, invert=polarity)
                layout = Layout(room, (aligned,), hp=shape, lp=shape)
                np.testing.assert_allclose(response(layout).db, 0, atol=1e-10)
                for bad in (replace(sub, invert=not polarity), replace(aligned, delay=6.25)):
                    nulled = response(replace(layout, subs=(bad,)), [80])
                    self.assertAlmostEqual(nulled.db[0], -100)
                    self.assertAlmostEqual(nulled.loss[0], 100)
                    self.assertEqual(nulled.phase.tolist(), [None])
                    self.assertEqual(nulled.group_ms.tolist(), [None])
                    json.dumps(nulled.group_ms.tolist(), allow_nan=False)

    def test_two_independent_delays_and_levels(self):
        room = Plan(reflection=0)
        a = Sub(0.9, 0.55, 0.2, -3, 4.25)
        b = Sub(3.0, 0.25, 0.5, 3, 0.75, True)
        layout = Layout(room, (a, b), hp="Off", lp="Off")
        r = response(layout, BAND)
        ref_distance = dist(room.seat, room.sources[0])
        for output, sub in zip(r.subs, layout.subs):
            length = dist(room.seat, sub.xyz)
            angle = -2 * np.pi * BAND * (length / 343 + sub.delay / 1000)
            phase = angle + np.pi * int(sub.invert)
            gain = 10 ** (sub.gain / 20) * ref_distance / length
            expected = gain * (np.cos(phase) + 1j * np.sin(phase))
            np.testing.assert_allclose(output, expected, atol=1e-12, rtol=0)
        self.assertAlmostEqual(r.headroom, float(max(0, max(r.db))))
        swapped = response(replace(layout, subs=(b, a)), BAND)
        np.testing.assert_allclose(swapped.total, r.total, atol=1e-12, rtol=0)
        np.testing.assert_allclose(swapped.loss, r.loss, atol=1e-12, rtol=0)

    def test_coincident_subs_cancel_or_add_coherently(self):
        sub = Sub()
        layout = Layout(subs=(sub, replace(sub, invert=True)))
        opposing = response(layout)
        np.testing.assert_allclose(opposing.total, opposing.main, atol=1e-12)
        aligned = response(replace(layout, subs=(sub, sub), shared=True))
        gain = bass.db(aligned.total - aligned.main) - bass.db(aligned.subs[0])
        np.testing.assert_allclose(gain, 20 * np.log10(2), atol=1e-9)

    def test_group_delay_rejects_null_neighbours_or_ambiguous_phase(self):
        hz = [20, 30, 40, 50, 60]
        masked = bass.group_delay([1, 1, 0, 1, 1], hz)
        self.assertEqual(masked.tolist(), [0.0, None, None, None, 0.0])
        phase_jump = np.exp(1j * np.deg2rad([0, 179, 180]))
        self.assertEqual(bass.group_delay(phase_jump, hz[:3]).tolist()[:2], [None, None])


class ReferenceTests(unittest.TestCase):
    @staticmethod
    def curves():
        freq = np.arange(26, 165, 2)

        def curve(name, db, ms):
            return Curve(name, freq, np.full_like(freq, db), (-0.36 * freq * ms) % 360)

        return curve("Main", 80, 8), curve("Sub A", 77, 4.5), curve("Sub B", 78, 6)

    def test_shared_reference_preserves_relative_levels_and_propagation(self):
        main, a, b = self.curves()
        traces = referenced((main, a, b), shared_reference=True)
        layout = Layout(subs=(Sub(delay=3.5), Sub(delay=2)))
        r = response(layout, BAND, traces=traces)
        s = 1j * BAND / 80
        high = s**4 / (s**2 + np.sqrt(2) * s + 1) ** 2
        low = 1 / (s**2 + np.sqrt(2) * s + 1) ** 2
        delay = np.exp(-2j * np.pi * BAND * 0.008)
        expected = (high + low * (10 ** (-3 / 20) + 10 ** (-2 / 20))) * delay
        np.testing.assert_allclose(r.total, expected, atol=1e-12, rtol=0)
        np.testing.assert_allclose(r.loss, 0, atol=1e-10)
        # The REW traces already include room propagation, so geometry is ignored.
        other = replace(layout, room=Plan(reflection=0, length=7))
        np.testing.assert_array_equal(response(other, BAND, traces=traces).db, r.db)

    def test_traces_are_bound_to_channel_count_grid_and_measured_location(self):
        traces = referenced(self.curves()[:2], shared_reference=True)
        layout = Layout(subs=(Sub(),))
        for args in (
            (Layout(), BAND, None),
            (Layout(subs=(Sub(), Sub())), BAND, None),
            (layout, BAND + 0.5, None),
            (layout, BAND, (1, 1, 1)),
        ):
            with self.assertRaises(ValueError):
                response(*args, traces=traces)

    def test_rejects_unreliable_missing_or_unrelated_third_trace(self):
        main, a, b = self.curves()
        for check in (False, 1, "yes"):
            with self.assertRaisesRegex(ValueError, "Confirm"):
                referenced((main, a), shared_reference=check)
        for bad in (
            a,
            None,
            replace(b, phase=None),
            replace(b, simulated=True),
            replace(b, corrected=True),
            replace(b, phase=np.arange(len(b.hz)) * 179),
            replace(b, warnings=("Clipped",)),
            replace(b, side="Left"),
            replace(b, db=b.db + 32),
            replace(b, hz=b.hz + 10),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                referenced((main, a, bad), shared_reference=True)
