"""Synthetic relative levels only. The planner never opens a speaker or audio API."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from adamcontroller import acoustics, balance
from adamcontroller.balance import Sample, analyze, example, example_after
from adamcontroller.response import Curve
from adamcontroller.roomreport import Take
from adamcontroller.roomsession import pack_take, session_bytes
from adamcontroller.stereoreview import Pair, file_pair


def sample(gap=1.5, seat="Seat", gain=0.0, **flags):
    hz = np.geomspace(20, 20000, 961)
    gap = np.asarray(gap)
    if gap.shape == (3,):
        gap = np.choose(np.searchsorted([250, 2000], hz), gap)
    left = Curve("private L", hz, np.full_like(hz, gain) + gap)
    right = Curve("private R", hz, np.full_like(hz, gain))
    return Sample(seat, Pair(left, right), **flags)


class BalanceTests(unittest.TestCase):
    def test_worst_case_with_follow_up_in_different_order(self):
        result = analyze(example(), example_after()[::-1])
        self.assertEqual(result["suggested_db"], dict(left=-1.0, right=0.0))
        self.assertEqual([r["gap_db"] for r in result["seats"]], [1.5, 1, 0.5])
        self.assertEqual([r["predicted_db"] for r in result["seats"]], [0.5, 0, -0.5])
        self.assertEqual([r["actual_db"] for r in result["seats"]], [0.4, 0.1, -0.35])
        self.assertEqual(result["worst_db"], 1.5)
        self.assertEqual(result["predicted_worst_db"], 0.5)
        self.assertEqual(result["after_worst_db"], 0.4)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertIn(balance.DEMO, result["warnings"])
        self.assertNotEqual(result["confidence"], "High")

    def test_unbalanced_repeat_counts_do_not_give_one_seat_more_weight(self):
        result = analyze([sample(-1.5)] * 5 + [sample(-0.5, "Seat 1")])
        self.assertEqual(result["suggested_db"], dict(left=0, right=-1))
        self.assertEqual(result["seats"][0]["repeats"], 5)
        self.assertIsNone(result["after_worst_db"])
        self.assertNotIn("private", json.dumps(result))

    def test_multiband_uses_individual_gaps_and_conservative_ties(self):
        result = analyze([sample((1.5, 0.5, 0.5))])
        self.assertEqual(result["suggested_db"]["left"], -1)
        self.assertEqual(result["worst_db"], 1.5)
        seat = result["seats"][0]
        self.assertEqual(seat["gap_db"], 0.5)
        self.assertEqual([r["name"] for r in seat["bands"]], ["Bass", "Midrange", "Treble"])
        self.assertEqual([r["predicted_db"] for r in seat["bands"]], [0.5, -0.5, -0.5])
        for gap, cut in [(0, 0), (0.25, 0), (0.26, -0.5), (0.75, -0.5), (6, -6)]:
            self.assertEqual(analyze([sample(gap)])["suggested_db"]["left"], cut)

    def test_conflicts_and_quality_problems_never_offer_a_cut(self):
        cases = [
            ([sample(-0.5), sample(1, "Seat 2")], balance.CONFLICT),
            ([sample((1, -1, 1))], balance.CONFLICT),
            ([sample((2, 0, 0))], balance.CONFLICT),
            ([sample(6.001)], balance.EXTREME),
            ([sample(np.linspace(-12, 12, 961))], balance.EXTREME),
            ([sample(snr_db=19.99)], balance.NOISE),
            ([sample(peak_dbfs=balance.CLIP)], balance.CLIPPING),
            ([sample(clock_ppm=-501)], balance.CLOCK),
            ([sample(unstable=True)], balance.UNSTABLE),
            ([sample(), sample(gain=0.21)], balance.UNSTABLE),
            ([sample(), sample(1.71)], balance.UNSTABLE),
            ([sample(), sample(1.5 + np.sin(np.arange(961)) * 3)], balance.UNSTABLE),
        ]
        for group, problem in cases:
            with self.subTest(problem=problem):
                result = analyze(group)
                self.assertEqual(result["blocked"], problem)
                self.assertEqual(result["confidence"], "Low")
                self.assertIsNone(result["suggested_db"])
                self.assertIsNone(result["predicted_worst_db"])
                self.assertIsNone(result["seats"][0]["bands"][1]["predicted_db"])

    def test_noise_color_and_drift_evidence(self):
        flags = dict(snr_db=20, clock_ppm=-500, peak_dbfs=-1)
        x, y = sample(**flags), sample(gain=0.2, **flags)
        self.assertEqual(analyze([x, y])["confidence"], "Moderate")
        corr = ([20, 100, 1000, 20000], [-5, -2, 1, 7])
        corrected = [replace(s, pair=s.pair.correct(corr)) for s in (x, y)]
        result = analyze(corrected)
        self.assertEqual(result["confidence"], "High")
        self.assertEqual(result["suggested_db"], dict(left=-1.5, right=0))
        self.assertFalse(x.pair.left.corrected)
        self.assertEqual(
            result["quality"],
            dict(min_snr_db=20, max_clock_ppm=500, peak_dbfs=-1, repeat_span_db=0.2),
        )
        self.assertEqual(analyze(corrected[:1])["confidence"], "Moderate")
        with self.assertRaises(ValueError):
            corrected[0].pair.correct(corr)
        with self.assertRaises(ValueError):
            analyze([x, *corrected])

    def test_invalid_metadata_and_limits(self):
        x = sample()
        for changes in (
            dict(seat="Private"),
            dict(unstable=1),
            dict(snr_db=True),
            dict(clock_ppm=float("nan")),
            dict(peak_dbfs=float("inf")),
            dict(rate=1),
            dict(sweep_dbfs=0),
            dict(pair=object()),
        ):
            with self.assertRaises(ValueError):
                replace(x, **changes)
        with self.assertRaises(ValueError):
            replace(example()[0], seat="Seat 12")
        for bad in (
            [],
            [x] * 61,
            [sample(seat=s) for s in balance.SEATS[:13]],
            [None],
            [x, *example()],
            [x, replace(x, rate=44100)],
        ):
            with self.assertRaises(ValueError):
                analyze(bad)
        for bad in (example()[:1], [x], [sample(peak_dbfs=0)], None):
            with self.assertRaises(ValueError):
                analyze(example(), bad)

    def test_rew_files_and_sparse_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory) / "mine.txt", Path(directory) / "other.txt"
            for path, y in [(a, 68), (b, 70)]:
                path.write_text("".join(f"{hz} {y}\n" for hz in np.geomspace(20, 20000, 241)))
            result = analyze([Sample("Seat 1", file_pair(a, b))])
            self.assertEqual(result["suggested_db"]["right"], -2.0)
            self.assertIn(balance.MISSING, result["warnings"])
            self.assertNotIn("mine", json.dumps(result))
            b.write_text("20 70\n20000 70\n")
            with self.assertRaisesRegex(ValueError, "1/6"):
                analyze([Sample("Seat 1", file_pair(a, b))])

    def test_session_uses_all_paired_takes_and_selected_voicing(self):
        m = acoustics.analyze(acoustics.simulate())
        left = Take("Seat", "Ext", -36.0, False, replace(m, response_db=np.ones(241)))
        right = replace(left, reading=replace(m, side="Right", response_db=np.zeros(241)))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private.json"

            def load(*takes):
                path.write_bytes(session_bytes([pack_take(t) for t in takes], True, 0))
                return balance.from_session(path)

            group = load(left, right, replace(left, tag="Pure"), left, right)
            result = analyze(group)
            self.assertEqual(result["seats"][0]["repeats"], 2)
            self.assertEqual(result["suggested_db"]["left"], -1)
            drift = replace(left, reading=replace(left.reading, delay_ms=m.delay_ms + 0.3))
            self.assertEqual(analyze(load(left, right, drift, right))["blocked"], balance.UNSTABLE)
            for takes in (
                (left,),
                (left, right, left),
                (replace(left, reading=replace(m, warnings=("clipped",))), right),
                (left, replace(right, reading=replace(right.reading, polarity=-m.polarity))),
            ):
                with self.assertRaises(ValueError):
                    load(*takes)
