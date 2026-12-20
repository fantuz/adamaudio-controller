"""Offline survey evidence, retakes, and report boundaries."""

import csv
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from adamcontroller import survey, surveyinsights, surveyio


def take(number=0, **changes):
    return dict(
        dict(
            surveyio.target("Guided"),
            origin="Demo",
            processing="off",
            rate=48000,
            levels=[-30.0] * 24,
            spread=[0.0] * 24,
            snr=40 + number / 100,
            peak=-7,
            drift=0,
            step_error=None,
            warnings=[],
        ),
        **changes,
    )


def example(sides=("Left",)):
    rows = []
    for side in sides:
        for stage in survey.STAGES:
            rows.append(take(len(rows), mode="Check", stage=stage, side=side, step_error=0))
            for i, zone in enumerate(survey.GUIDED):
                levels = [-30.0] * 24
                levels[5] += 5
                levels[9] -= 6
                levels[16] += i if stage == "Before" else 0
                levels[20] -= i / 2 if stage == "After" else 0
                for _ in range(2):
                    rows.append(
                        take(len(rows), zone=zone, side=side, stage=stage, levels=levels.copy())
                    )
    return rows


class SurveyInsights(unittest.TestCase):
    def test_two_independent_profiles_shapes_and_ranges(self):
        rows = example(("Left", "Right"))
        copy = deepcopy(rows)
        advice, reports = surveyinsights.analyze(rows)
        self.assertFalse(advice)
        self.assertEqual(rows, copy)
        self.assertEqual([r["profile"][1] for r in reports], ["Left", "Right"])
        for report in reports:
            self.assertEqual(report["count"], 24)
            bands = report["bands"]
            self.assertEqual(len(bands), 24)
            self.assertEqual({b["confidence"] for b in bands}, {"Repeatable"})
            self.assertEqual(bands[5]["flags"], ["Before peak (5/5)", "After peak (5/5)"])
            self.assertEqual(bands[9]["flags"], ["Before dip (5/5)", "After dip (5/5)"])
            self.assertAlmostEqual(report["best"]["change"], -4.0)
            self.assertAlmostEqual(report["worst"]["change"], 2.0)
            self.assertEqual(tuple(report["best"]["positions"]), survey.GUIDED)

    def test_partial_indicative_and_incompatible_are_explicit(self):
        rows = example()
        del rows[0]
        rows.pop()
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertEqual({a.reason for a in advice}, {"Check first", "Insufficient"})
        self.assertEqual(report["bands"][0]["confidence"], "Indicative")
        for field, value in (("rate", 44100), ("origin", "Phone"), ("processing", "unknown")):
            with self.subTest(field):
                split = [dict(r, **{field: value}) if r["stage"] == "After" else r for r in rows]
                if field == "origin":
                    split = [dict(r, origin="File") if r["stage"] == "Before" else r for r in split]
                advice, reports = surveyinsights.analyze(split)
                self.assertTrue(any(a.reason == "Incompatible" for a in advice))
                self.assertEqual([r["count"] for r in reports], [0, 0])
        advice, (report,) = surveyinsights.analyze(rows[:-1])
        self.assertTrue(any(a.reason == "Missing" for a in advice))
        self.assertEqual(report["bands"][0]["count"], 4)
        self.assertIsNone(report["best"])
        self.assertIsNone(report["worst"])

    def test_change_or_duplicate_withholds_and_recovery_recomputes(self):
        rows = example()
        for changed in (True, False):
            data = deepcopy(rows)
            if not changed:
                data[3] = dict(data[1], zone=data[3]["zone"])
            advice, (report,) = surveyinsights.analyze(data, changed=changed)
            self.assertEqual(advice[0].reason, "Settings changed" if changed else "Duplicate")
            self.assertTrue(all(not b["flags"] and b["change"] is None for b in report["bands"]))
            self.assertEqual(surveyinsights.listening_area(rows)[0]["count"], 24)
        advice, _ = surveyinsights.analyze([rows[1], rows[1]])
        self.assertIn("Duplicate", {a.reason for a in advice})

    def test_recomputed_flags_bad_check_and_unstable_band(self):
        rows = example()
        rows[0].update(peak=0, drift=700, snr=12, step_error=1.1)
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertTrue(
            {"Clipping", "Noise", "Timing", "Gain", "Failed Check"} <= {a.reason for a in advice}
        )
        self.assertEqual(report["count"], 0)
        rows = example()
        rows[1]["levels"][4] += 1.1
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertEqual(advice[0].reason, "Variable")
        self.assertEqual(report["count"], 23)
        self.assertIsNone(report["bands"][4]["before"])
        self.assertFalse(report["bands"][5]["flags"])

    def test_reusing_a_check_only_blocks_the_affected_side(self):
        rows = example(("Left", "Right"))
        rows[11] = dict(rows[0], stage="After")
        advice, (left, right) = surveyinsights.analyze(rows)
        self.assertEqual({a.reason for a in advice}, {"Duplicate"})
        self.assertIn("Check was reused", left["bands"][0]["note"])
        self.assertEqual((left["count"], right["count"]), (0, 24))

    def test_synthetic_guided_workflow_is_indicative_on_both_sides(self):
        rows = [
            surveyio.example(t)
            for stage in survey.STAGES
            for t in surveyio.sequence("Guided", stage)
        ]
        advice, reports = surveyinsights.analyze(rows)
        self.assertEqual({a.reason for a in advice}, {"Check first", "Insufficient"})
        self.assertEqual([r["count"] for r in reports], [24, 24])
        self.assertEqual({b["confidence"] for r in reports for b in r["bands"]}, {"Indicative"})

    def test_local_shape_needs_two_neighbours_and_three_positions(self):
        rows = example()
        for row in rows:
            row["levels"][0] += 6
            if row["zone"] in survey.GUIDED[2:]:
                row["levels"][5] = -30
            if row["zone"] in survey.GUIDED[3:]:
                row["levels"][9] = -30
        bands = surveyinsights.listening_area(rows)[0]["bands"]
        self.assertFalse(bands[0]["flags"])
        self.assertFalse(bands[5]["flags"])
        self.assertEqual(bands[9]["flags"], ["Before dip (3/5)", "After dip (3/5)"])

    def test_export_is_new_local_and_recomputed(self):
        rows = example()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        html, csv_file = root / "area.html", root / "area.csv"
        surveyinsights.save_area(html, rows)
        text = html.read_text(encoding="utf-8")
        self.assertIn("Before peak (5/5)", text)
        self.assertIn("Left · Demo", text)
        self.assertNotIn("<script", text)
        surveyinsights.save_area(csv_file, rows, changed=True)
        with csv_file.open(encoding="utf-8", newline="") as stream:
            records = list(csv.DictReader(stream))
        self.assertEqual(len(records), 120)
        self.assertTrue(
            all(r["confidence"] == "Withheld" and not r["range_change_db"] for r in records)
        )
        for file, data in (
            (html, rows),
            (root / "area.json", rows),
            (html, []),
            (html, [take(rate=0)]),
        ):
            with self.assertRaises(ValueError):
                surveyinsights.save_area(file, data)
        self.assertEqual(html.read_text(encoding="utf-8"), text)
