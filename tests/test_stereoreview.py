"""Generated stereo curves, simulated impulses and local command-line reports only."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from html import unescape
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.cli import main
from adamcontroller.miclab import reference_pair
from adamcontroller.response import Curve, rew_text
from adamcontroller.roomreport import Take, json_report
from adamcontroller.roomsession import pack_take, session_bytes
from adamcontroller.stereoreview import (
    BANDS,
    Pair,
    analyze_pair,
    assessment,
    early_arrivals,
    file_pair,
    findings,
    from_room,
    html_report,
    peaks,
    recommendation,
    report_text,
    session_pair,
)


def flat_pair(gap, hz=None):
    if hz is None:
        hz = np.geomspace(20, 4000, 481)
    return Pair(
        Curve("L", hz, np.full_like(hz, 70.0) + gap), Curve("R", hz, np.full_like(hz, 70.0))
    )


class StereoReviewTests(unittest.TestCase):
    def test_known_pair_all_matching_bands_and_peaks(self):
        pair = Pair(*reference_pair())
        self.assertEqual(set(BANDS), {(500, 2000), (200, 2000), (1000, 4000)})
        for band in BANDS:
            with self.subTest(band=band):
                result = analyze_pair(pair, band)
                self.assertEqual(result["common_band_hz"], list(band))
                self.assertEqual(result["left_minus_right_db"], 1.5)
                self.assertEqual(result["spread_db"], 0)
                self.assertEqual(result["suggested_db"], {"left": -1.5, "right": 0})
                self.assertEqual(result["predicted_residual_db"], 0)
                self.assertIsNone(result["arrivals"])
                for side in ("left", "right"):
                    detected = sorted(result["peaks"][side], key=lambda item: item["hz"])
                    self.assertEqual(len(detected), 3)
                    for peak, hz in zip(detected, (63, 112, 197)):
                        self.assertAlmostEqual(peak["hz"], hz, delta=0.05 * hz)
                        self.assertGreaterEqual(peak["local_db"], 3)

    def test_half_up_steps_cut_only_the_louder_side(self):
        for magnitude, cut in [
            (0, 0),
            (0.249, 0),
            (0.25, 0.5),
            (0.75, 1),
            (1.74, 1.5),
            (5.75, 6),
            (6, 6),
        ]:
            for sign in (1, -1):
                gap = sign * magnitude
                with self.subTest(gap=gap):
                    result = analyze_pair(flat_pair(gap))
                    self.assertFalse(result["blocked"])
                    self.assertEqual(
                        result["suggested_db"],
                        {
                            "left": -cut if sign == 1 else 0,
                            "right": -cut if sign == -1 else 0,
                        },
                    )
                    self.assertAlmostEqual(result["predicted_residual_db"], gap - sign * cut)
                    if cut:
                        self.assertIn("Left" if sign == 1 else "Right", recommendation(result))
                    else:
                        self.assertIn("No", recommendation(result))

    def test_out_of_bounds_gap_or_spread_blocks_advice(self):
        hz = np.geomspace(500, 2000, 193)
        # The 90th minus 10th percentile of a linear ramp is 80% of its range.
        at_limit = analyze_pair(flat_pair(np.linspace(-3.75, 3.75, 193), hz))
        self.assertEqual(at_limit["spread_db"], 6.0)
        self.assertFalse(at_limit["blocked"])
        for gap in (6.001, -6.001, np.linspace(-4, 4, 193)):
            result = analyze_pair(flat_pair(gap, hz))
            self.assertTrue(result["blocked"])
            self.assertEqual(recommendation(result), result["blocked"])
            self.assertIsNone(result["suggested_db"])
            self.assertIsNone(result["predicted_residual_db"])

    def test_mismatch_and_invalid_source_rejected(self):
        left, right = reference_pair()
        for changes in (
            dict(side="Left"),
            dict(side="Both"),
            dict(position="Other"),
            dict(tag="Pure"),
            dict(corrected=True),
            dict(simulated=False),
            dict(warnings=("clipping",)),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Pair(left, replace(right, **changes))
        with self.assertRaises(ValueError):
            Pair(right, left)
        with self.assertRaises(ValueError):
            Pair(left, right, source="PRIVATE")
        with self.assertRaises(ValueError):
            analyze_pair(Pair(left, right), (100, 2000))

    def test_incomplete_and_sparse_spectra(self):
        for hz in (
            np.geomspace(501, 2000, 193),
            np.geomspace(500, 1999, 193),
            np.geomspace(500, 2000, 12),
        ):
            with self.assertRaisesRegex(ValueError, "1/6"):
                analyze_pair(flat_pair(0, hz))
        edge = flat_pair(1, np.geomspace(500, 2000, 13))
        result = analyze_pair(edge)
        self.assertIsNone(result["peaks"]["left"])
        self.assertEqual(peaks(flat_pair(1).left), [])
        self.assertTrue(all(row[2] == "Unavailable" for row in findings(result)))

    def test_correction_is_shared_and_does_not_mutate_input(self):
        raw = Pair(*reference_pair())
        correction = ([20, 1000, 20000], [4, -0.25, -2])
        corrected = raw.correct(correction)
        self.assertFalse(raw.left.corrected or raw.right.corrected)
        self.assertTrue(corrected.left.corrected and corrected.right.corrected)
        self.assertEqual(analyze_pair(corrected)["left_minus_right_db"], 1.5)
        with self.assertRaises(ValueError):
            corrected.correct(correction)
        with self.assertRaises(ValueError):
            assessment(corrected, before=raw)

    def test_before_after_compares_absolute_gap_and_marks_voicing(self):
        before = flat_pair(-2)
        after = flat_pair(0.5)
        after = Pair(*(replace(c, tag="Ext") for c in (after.left, after.right)))
        report = assessment(after, before=before)
        self.assertEqual(
            report["comparison"], {"absolute_gap_reduction_db": 1.5, "voicing_changed": True}
        )
        self.assertEqual(
            assessment(before, before=after)["comparison"]["absolute_gap_reduction_db"], -1.5
        )
        self.assertEqual(json.loads(report_text(report)), report)
        self.assertIn("Voicing", html_report(report))
        for change in (dict(position="Other"), dict(simulated=True)):
            changed = Pair(*(replace(c, **change) for c in (after.left, after.right)))
            with self.assertRaises(ValueError):
                assessment(changed, before=before)

    def test_impulse_window_floor_polarity_and_peak_spacing(self):
        times = np.arange(-1.0, 52.0, 0.25)
        samples = np.zeros_like(times)
        for t, value in (
            (0, -1),
            (0.75, 0.7),
            (1, -0.2),
            (2, 0.1),
            (3, 0.049),
            (50, 0.05),
            (50.25, 0.8),
        ):
            samples[times == t] = value
        arrivals = early_arrivals(times, samples)
        np.testing.assert_allclose(arrivals, [(1, 20 * np.log10(0.2)), (50, 20 * np.log10(0.05))])
        samples[times != 0] = 0
        self.assertEqual(early_arrivals(times, samples), ())

    def test_bad_impulses_rejected(self):
        times = [-1, 0, 1, 2]
        for axis, samples in [
            (times, [0, 0, 0, 0]),
            (times, [0, 1, 0]),
            (times, [0, 0, 1, 0]),
            (times, [0, 1, np.nan, 0]),
            ([-1, 0, 1, np.inf], [0, 1, 0, 0]),
            ([-1, 0, 0, 2], [0, 1, 0, 0]),
        ]:
            with self.subTest(axis=axis, samples=samples), self.assertRaises(ValueError):
                early_arrivals(axis, samples)


class StereoFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.takes = [
            Take("Seat", "Ext", -36.0, False, analyze(simulate(side=side), side=side))
            for side in ("Left", "Right")
        ]
        cls.records = [pack_take(t) for t in cls.takes]

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.paths = [self.root / f"PRIVATE-{side}.txt" for side in ("L", "R")]
        self.session = self.root / "PRIVATE-session.json"

    def write_pair(self):
        curves = [
            replace(c, name="PRIVATE-FILE", position="PRIVATE-SEAT", tag="PRIVATE-TAG")
            for c in reference_pair()
        ]
        for path, curve in zip(self.paths, curves):
            path.write_text(rew_text(curve), encoding="utf-8")
        return Pair(*curves)

    def cli(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with (
            patch("socket.socket", side_effect=AssertionError("Unexpected network access")),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            status = main(["stereo-review", *map(str, args)])
        self.assertEqual(status, expected, err.getvalue())
        output, error = out.getvalue(), err.getvalue()
        for secret in (self.root.name, "PRIVATE", "Traceback"):
            self.assertNotIn(secret, output + error)
        self.assertFalse(output if expected else error)
        return error if expected else output

    def test_synthetic_room_impulse_timing_and_demo_command(self):
        pair = from_room(self.takes, True, "room example")
        report = assessment(pair)
        for side, offset in [("left", 0.0), ("right", 0.4)]:
            times = [arrival["ms"] for arrival in report["current"]["arrivals"][side]]
            np.testing.assert_allclose(times, np.array([3.2, 7.5, 14]) + offset, atol=0.1, rtol=0)
        actual = json.loads(self.cli("--demo", "--json"))
        self.assertEqual(actual, report)

    def test_session_and_full_room_json_roundtrip(self):
        expected = assessment(from_room(self.takes, True))
        for data in (session_bytes(self.records, True, 1), json_report(self.takes, True).encode()):
            self.session.write_bytes(data)
            self.assertEqual(assessment(session_pair(self.session)), expected)
            args = ("--session", self.session, "--same-reference", "--json")
            self.assertEqual(json.loads(self.cli(*args)), expected)

    def test_selected_seat_and_unstable_history(self):
        left = self.takes[0]
        other = pack_take(replace(left, position="20 cm left"))
        records = [*self.records, other]
        self.session.write_bytes(session_bytes(records, True, 2))
        with self.assertRaisesRegex(ValueError, "both"):
            session_pair(self.session)
        self.session.write_bytes(session_bytes(records, True, 0))
        self.assertEqual(session_pair(self.session).left.position, "Seat")
        louder = replace(left.reading, level_dbfs=left.reading.level_dbfs + 1)
        records.append(pack_take(replace(left, reading=louder)))
        self.session.write_bytes(session_bytes(records, True, 0))
        with self.assertRaisesRegex(ValueError, "unstable"):
            session_pair(self.session)

    def test_session_integrity_and_malformed_input(self):
        data = json.loads(session_bytes(self.records, True, 0))
        data["simulated"] = False
        self.session.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "integrity"):
            session_pair(self.session)
        self.write_pair()
        self.paths[1].write_text("500 3\n1000 NaN\n", encoding="utf-8")
        self.cli("--same-reference", "--pair", *self.paths, expected=2)

    def test_duplicate_file_rejected_even_without_side_labels(self):
        path = self.paths[0]
        path.write_text(rew_text(flat_pair(0).left), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "independent"):
            file_pair(path, path)
        self.cli("--same-reference", "--pair", path, path, expected=2)

    def test_no_file_access_without_full_reference_confirmation(self):
        for source in [
            ("--pair", *self.paths),
            ("--session", self.session),
            ("--demo", "--before", *self.paths),
        ]:
            with (
                self.subTest(source=source),
                patch.object(Path, "open", side_effect=AssertionError),
                patch.object(Path, "samefile", side_effect=AssertionError),
            ):
                self.assertIn("--same-reference", self.cli(*source, expected=2))
        self.write_pair()
        self.cli("--pair", *self.paths, "--same", expected=2)

    def test_missing_files_do_not_disclose_paths(self):
        for source in [("--session", self.session), ("--pair", *self.paths)]:
            with self.subTest(mode=source[0]):
                self.cli(*source, "--same-reference", expected=2)
        share = "//example.invalid/PRIVATE/response.txt"
        with (
            patch.object(Path, "open", side_effect=AssertionError),
            patch.object(Path, "samefile", side_effect=AssertionError),
        ):
            self.cli("--session", share, "--same-reference", expected=2)
            self.cli("--pair", self.paths[0], share, "--same-reference", expected=2)

    def test_cli_matches_shared_analysis_and_drops_labels(self):
        pair = self.write_pair()
        args = ("--pair", *self.paths, "--band", "200-2000", "--same-reference")
        report = assessment(pair, (200, 2000))
        self.assertEqual(json.loads(self.cli(*args, "--json")), report)
        self.assertEqual(unescape(self.cli(*args, "--html")).strip(), html_report(report))
        self.assertIn(recommendation(report["current"]), self.cli(*args))
        self.assertIn(
            "Reduction in absolute gap +0.00 dB", self.cli(*args, "--before", *self.paths)
        )
        self.assertEqual(
            json.loads(self.cli(*args, "--before", *self.paths, "--json")),
            assessment(pair, (200, 2000), pair),
        )
