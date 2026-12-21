"""Independent calculations and evidence gates for area heatmaps."""

import unittest
from copy import deepcopy

from adamcontroller import areaheatmap, survey, surveyinsights
from tests.test_surveyinsights import example


class AreaHeatmap(unittest.TestCase):
    def test_reference_and_midpoints_do_not_change_original_positions(self):
        reports = surveyinsights.listening_area(example())
        original = deepcopy(reports)
        profile = reports[0]["profile"]
        for index, reference in enumerate(survey.GUIDED):
            bands = areaheatmap.matrix(reports, profile, "Left", reference)
            self.assertEqual([b.hz for b in bands], list(survey.BANDS))
            b = bands[16]
            self.assertEqual(b.confidence, "Repeatable")
            for i, zone in enumerate(survey.GUIDED):
                self.assertAlmostEqual(b.positions("Before")[zone], i - index)
                self.assertAlmostEqual(b.positions("Change")[zone], index - i)
                self.assertAlmostEqual(b.positions("Before", interpolate=True)[zone], i / 2 - index)
            self.assertAlmostEqual(b.summary(False)[0], 4)
            self.assertAlmostEqual(b.summary(False)[1], 0)
        self.assertEqual(reports, original)

    def test_stereo_sign_and_change_at_every_position_and_band(self):
        rows = example(("Left", "Right"))
        for row in rows:
            if row["side"] == "Right":
                i = survey.GUIDED.index(row["zone"])
                offset = i - 3 if row["stage"] == "Before" else 2 - i
                row["levels"] = [v + offset for v in row["levels"]]
        reports = surveyinsights.listening_area(rows)
        for report in reports:
            bands = areaheatmap.matrix(reports, report["profile"], areaheatmap.STEREO)
            for band in bands:
                self.assertAlmostEqual(band.summary(True)[0], 3)
                self.assertAlmostEqual(band.summary(True)[1], 2)
                for i, zone in enumerate(survey.GUIDED):
                    self.assertAlmostEqual(band.positions("Before")[zone], 3 - i)
                    self.assertAlmostEqual(band.positions("After")[zone], i - 2)
                    self.assertAlmostEqual(band.positions("Change")[zone], i * 2 - 5)
                    self.assertAlmostEqual(band.positions("Change", interpolate=True)[zone], i - 5)

    def test_missing_or_incompatible_channel_is_not_a_zero(self):
        for mismatch in (None, {"rate": 44100}, {"processing": "unknown"}, {"origin": "File"}):
            with self.subTest(mismatch=mismatch):
                rows = example(("Left", "Right"))
                rows = [
                    dict(row, origin="Phone")
                    if row["side"] == "Left"
                    else dict(row, **({"origin": "Phone"} | mismatch))
                    for row in rows
                    if row["side"] == "Left" or mismatch
                ]
                reports = surveyinsights.listening_area(rows)
                bands = areaheatmap.matrix(reports, reports[0]["profile"], areaheatmap.STEREO)
                for band in bands:
                    self.assertIn("No matching Right", band.note)
                    self.assertIsNone(band.summary(True))
                    self.assertEqual(band.positions("Before", interpolate=True), {})

    def test_weakest_channel_governs_stereo_and_does_not_block_left(self):
        rows = example(("Left", "Right"))
        rows.pop()
        rows[-1]["levels"][2] -= 8
        rows[-3]["levels"][3] += 1.01
        reports = surveyinsights.listening_area(rows)
        key = reports[0]["profile"]
        bands = areaheatmap.matrix(reports, key, areaheatmap.STEREO)
        self.assertEqual(bands[2].confidence, "Indicative")
        self.assertEqual(bands[3].confidence, "Withheld")
        self.assertIsNone(bands[3].summary(True))
        self.assertTrue(
            all(v is None for v in bands[3].positions("After", interpolate=True).values())
        )
        self.assertEqual(areaheatmap.matrix(reports, key, "Left")[3].confidence, "Repeatable")
        # Remove the last remaining take for that target.
        reports = surveyinsights.listening_area(rows[:-1])
        b = areaheatmap.matrix(reports, key, areaheatmap.STEREO)[2]
        self.assertEqual(b.missing, {survey.GUIDED[-1]})
        self.assertNotIn(survey.GUIDED[-1], b.positions("Change", interpolate=True))
        self.assertIsNone(b.summary(True))

    def test_reused_take_and_changed_readiness_prevent_estimates(self):
        rows = example(("Left", "Right"))
        for changed in (True, False):
            if not changed:
                rows[-1] = dict(rows[2], side="Right", zone=survey.GUIDED[-1], stage="After")
            reports = surveyinsights.listening_area(rows, changed=changed)
            bands = areaheatmap.matrix(reports, reports[0]["profile"], areaheatmap.STEREO)
            for band in bands:
                self.assertEqual(band.confidence, "Withheld")
                self.assertIn("changed" if changed else "reused", band.note)
                self.assertFalse(band.before or band.after)
                self.assertTrue(
                    all(v is None for v in band.positions("After", interpolate=True).values())
                )

    def test_demo_example_is_deterministic_and_indicative(self):
        reports = areaheatmap.example()
        self.assertEqual(reports, areaheatmap.example())
        self.assertEqual(
            [r["profile"][1:3] for r in reports], [("Left", "Demo"), ("Right", "Demo")]
        )
        bands = areaheatmap.matrix(reports, reports[0]["profile"], "Left")
        self.assertEqual({b.confidence for b in bands}, {"Indicative"})
        a, b = bands[3].summary(False)
        self.assertAlmostEqual(a, 6.80, delta=0.01)
        self.assertAlmostEqual(b, 1.87, delta=0.01)
