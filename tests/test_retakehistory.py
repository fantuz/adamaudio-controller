"""Replacement decisions keep history, capture order and Check provenance."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from adamcontroller import survey, surveyinsights
from tests.test_surveyinsights import example, take


def check(number=0, **changes):
    return take(number, mode="Check", step_error=0, **changes)


def guided(rows):
    return next(x for x in survey.summary(rows)["locations"] if x["mode"] == "Guided")


class HistoryTests(unittest.TestCase):
    def test_replacement_counts_once_and_round_trips_both_schemas(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        rows = [check(), take(1, peak=0), take(2)]
        original = deepcopy(rows)
        self.assertTrue(guided(rows)["before"]["blocked"])
        changed = survey.choose_replacement(rows, 2, 3)
        self.assertEqual(rows, original)
        self.assertEqual(changed[1]["peak"], 0)
        self.assertEqual(guided(changed)["before"]["count"], 1)
        self.assertFalse(guided(changed)["before"]["blocked"])
        self.assertEqual(guided(changed)["bands"][0]["confidence"], "Indicative")
        for schema, data in [(1, rows), (2, changed)]:
            path = folder / f"session{schema}.json"
            survey.save(path, data)
            self.assertEqual(json.loads(path.read_text())["schema"], schema)
            self.assertEqual(survey.load(path), data)
            self.assertEqual(survey.summary(survey.load(path)), survey.summary(data))
        html = folder / "survey.html"
        survey.save(html, changed)
        raw = html.read_text(encoding="utf-8")
        self.assertIn("Replaced by take 3", raw)
        self.assertIn("Clipping risk", raw)
        self.assertEqual(survey.choose_replacement(changed, 2, None), original)

    def test_reject_mismatch_reuse_chain_and_failed_candidates(self):
        rows = [check(), take(1, peak=0)]
        full = [check()] + [take(i) for i in range(1, survey.MAX_ROWS)]
        self.assertEqual(survey.choose_replacement(full, 2, 120)[1]["replaced_by"], 120)
        with self.assertRaises(ValueError):
            survey.choose_replacement(full + [take(120)], 2, 121)
        for candidate in [
            take(3, peak=0),
            take(3, snr=12),
            take(3, side="Right"),
            take(3, stage="After"),
            take(3, rate=44100),
            take(3, processing="unknown"),
            take(3, zone="20 cm back"),
            take(3, origin="File"),
            take(3, mode="Check", step_error=0),
        ]:
            with self.assertRaises(ValueError):
                survey.choose_replacement(rows + [candidate], 2, 3)
        relabelled = [*rows, take(3, side="Right"), take(3)]
        with self.assertRaisesRegex(ValueError, "copy"):
            survey.choose_replacement(relabelled, 2, 4)
        changed = survey.choose_replacement(rows + [take(2), take(3), take(4)], 2, 4)
        for pair in ((4, 5), (3, 4), (1, True), (1, 1), (0, 2), (3, 2), (1, 6), (2, 3.0)):
            with self.assertRaises(ValueError):
                survey.choose_replacement(changed, *pair)

    def test_failed_check_remains_in_effect_and_cannot_be_backdated(self):
        rows = [check(1, peak=0), take(2), take(3), check(4), take(5)]
        changed = survey.choose_replacement(rows, 1, 4)
        self.assertIn("Failed microphone check.", guided(changed)["before"]["blocked"])
        self.assertEqual(list(survey.replacement_choices(changed, 2)), [5])
        with self.assertRaisesRegex(ValueError, "clean Check"):
            survey.choose_replacement(changed, 2, 3)
        changed = survey.choose_replacement(changed, 2, 5)
        self.assertEqual(guided(changed)["bands"][0]["confidence"], "Withheld")
        fixed = survey.choose_replacement([*changed, take(6)], 3, 6)
        self.assertEqual(guided(fixed)["bands"][0]["confidence"], "Repeatable")

    def test_analysis_recomputed_with_readiness_and_duplicate_protection(self):
        rows = example()
        original = rows[1]
        rows[1] = dict(original, peak=0)
        rows.append(original)
        self.assertEqual(surveyinsights.listening_area(rows)[0]["count"], 0)
        changed = survey.choose_replacement(rows, 2, len(rows))
        self.assertEqual(surveyinsights.listening_area(changed)[0]["count"], 24)
        self.assertEqual(surveyinsights.listening_area(changed, changed=True)[0]["count"], 0)
        duplicate = changed + [dict(original, side="Right")]
        self.assertEqual(surveyinsights.listening_area(duplicate)[0]["count"], 0)

    def test_replacing_reused_checks_does_not_requalify_earlier_takes(self):
        rows = example()
        rows[11] = dict(rows[0], stage="After")
        rows.append(check(30, stage="After"))
        rows = survey.choose_replacement(rows, 12, 23)
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertEqual(report["count"], 0)
        self.assertIn("Check was reused", report["bands"][0]["note"])
        self.assertTrue(any(a.reason == "Duplicate" for a in advice))
        rows = survey.choose_replacement([*rows, check(31)], 1, 24)
        self.assertEqual(surveyinsights.listening_area(rows)[0]["count"], 0)
        # Only captures taken after the new Checks can restore comparability.
        for i in (*range(2, 12), *range(13, 23)):
            rows.append(dict(rows[i - 1], snr=60 + i))
            rows = survey.choose_replacement(rows, i, len(rows))
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertFalse(advice)
        self.assertEqual(report["count"], 24)

    def test_unused_duplicate_does_not_taint_new_check_for_same_target(self):
        rows = example()
        reused = check(40)
        rows = [reused, dict(reused, stage="After"), *rows]
        advice, (report,) = surveyinsights.analyze(rows)
        self.assertTrue(any(a.reason == "Duplicate" for a in advice))
        self.assertEqual(report["count"], 24)

    def test_reject_tampered_and_inconsistent_metadata(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.json"
        rows = survey.choose_replacement([check(), take(1), take(2)], 2, 3)
        survey.save(path, rows)
        saved = json.loads(path.read_text())
        for schema, ref in [(1, 3), (2, True), (2, 1), (2, 4), (2, {}), (3, 3)]:
            obj = deepcopy(saved)
            obj["schema"] = schema
            obj["rows"][1]["replaced_by"] = ref
            obj["checksum"] = survey._checksum(obj["rows"])
            path.write_text(json.dumps(obj))
            with self.assertRaises(ValueError):
                survey.load(path)
