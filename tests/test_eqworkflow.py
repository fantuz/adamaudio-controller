"""Independent numerical, privacy and file checks for guided EQ. No audio devices."""

import csv
import io
import itertools
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller import eqvalidation, eqworkflow, multieq, project
from adamcontroller.acoustics import analyze, simulate
from adamcontroller.meter import microphone_curve
from adamcontroller.response import (
    Curve,
    comparison_warnings,
    corrected_copy,
    from_takes,
    load_curves,
)
from adamcontroller.roomreport import Take, json_report
from adamcontroller.roomsession import pack_take, session_bytes


def room_takes():
    """Use the app's silent fixture and known, separate peaks at three seats."""
    reading = analyze(simulate(48000, "Left"), 48000, "Left")
    result = []
    for source in multieq.example():
        response = np.interp(np.log(reading.frequency_hz), np.log(source.hz), source.db)
        for delta in (-0.01, 0):
            m = replace(reading, response_db=response + delta)
            result.append(Take(source.position, source.tag, -36, False, m))
    return result


def save_room(path, takes):
    path.write_bytes(session_bytes([pack_take(t) for t in takes], True, 0))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.takes = room_takes()

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.room = self.folder / "source.adamroom"
        self.path = self.folder / "project.adamproj"

    def test_full_session_to_saved_project_preserves_recommendation(self):
        save_room(self.room, self.takes)
        original = self.room.read_bytes()
        baseline = from_takes(self.takes[1::2], True, history=self.takes)
        curves = load_curves(self.room)
        self.assertEqual([c.clear_takes for c in curves], [2, 2, 2, 0])
        self.assertEqual(curves[-1].position, "Average")
        self.path.write_text(project.project_text(curves, project.Settings()))
        saved, settings, _ = project.read_project(self.path)
        self.assertEqual(settings, project.Settings())
        target = eqvalidation.assess(multieq.groups(baseline)[0])
        for group in (curves, saved):
            (rows,) = eqworkflow.evidence_groups(group)
            self.assertEqual(len(rows), 3)
            self.assertTrue(all(r.included and r.clear == "2" for r in rows))
            result = eqvalidation.assess([r.curve for r in rows])
            self.assertEqual(result.recommendation, target.recommendation)
            self.assertEqual(result.strategies, target.strategies)
        self.assertEqual(self.room.read_bytes(), original)

    def test_corrupt_history_rejected_legacy_reports_have_unknown_counts(self):
        save_room(self.room, self.takes)
        data = json.loads(self.room.read_bytes())
        data["measurements"][0]["response_db"][0] += 0.01
        self.room.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "integrity"):
            load_curves(self.room)
        report = json_report(self.takes[1::2], False)
        self.room.write_text(report, encoding="utf8")
        with self.assertRaisesRegex(ValueError, "original"):
            load_curves(self.room)
        report_path = self.room.with_suffix(".json")
        report_path.write_text(report, encoding="utf8")
        (rows,) = eqworkflow.evidence_groups(load_curves(report_path))
        self.assertTrue(all(r.clear == "Unknown" for r in rows))
        self.assertEqual(
            eqvalidation.assess([r.curve for r in rows]).recommendation.evidence, "Unknown"
        )

    def test_zero_clear_takes_and_unknown_repeat_history_are_distinct(self):
        t = self.takes[0]
        flagged = replace(t, reading=replace(t.reading, warnings=("Clipped",)))
        save_room(self.room, [flagged])
        curves = load_curves(self.room)
        self.path.write_text(project.project_text(curves, project.Settings()))
        reopened = project.read_project(self.path)[0]
        for c in (curves[0], reopened[0]):
            row = eqworkflow.evidence_groups([c])[0][0]
            self.assertFalse(row.included)
            self.assertEqual(row.clear, "0")
            self.assertEqual(c.total_takes, 1)
        self.assertEqual(
            eqworkflow.evidence_groups(from_takes([flagged], True))[0][0].clear, "Unknown"
        )
        with self.assertRaises(ValueError):
            replace(curves[0], total_takes=1, clear_takes=2)

    def test_unstable_latest_and_duplicate_rows_are_visible_and_excluded(self):
        takes = self.takes.copy()
        t = takes[0]
        takes[0] = replace(t, reading=replace(t.reading, delay_ms=t.reading.delay_ms + 1))
        save_room(self.room, takes)
        curves = load_curves(self.room)
        (group,) = eqworkflow.evidence_groups(curves)
        self.assertIn("Unstable", group[0].reason)
        self.assertFalse(group[0].included)
        self.assertEqual([r.included for r in group], [False, True, True])
        (group,) = eqworkflow.evidence_groups([*curves, replace(curves[1], position="20 CM LEFT ")])
        self.assertEqual([r.included for r in group], [False, False, True, False])
        self.assertIn("Duplicate", group[1].reason)

    def test_mic_identity_depends_on_parsed_values_sign_and_orientation_only(self):
        a, b = self.folder / "PRIVATE.txt", self.folder / "SECOND.cal"
        a.write_text("20 -0.0\n500 1\n20000 0\n")
        b.write_text("Serial PRIVATE\n20 0\n500 1.000\n20000 0\n")
        group = [
            corrected_copy(c, microphone_curve(file), sign="subtract", orientation="90°")
            for c, file in zip(multieq.example(), (a, b, a))
        ]
        self.assertEqual(len({c.mic for c in group}), 1)
        self.assertEqual(len(multieq.groups(group)[0]), 3)
        raw = project.project_text(group, project.Settings())
        for label in (a.name, b.name, "PRIVATE", "Serial"):
            self.assertNotIn(label, raw)
        self.path.write_text(raw)
        loaded, _, _ = project.read_project(self.path)
        self.assertEqual([c.mic for c in loaded], [c.mic for c in group])
        self.assertEqual(loaded[1].mic.sign, "subtract")
        self.assertEqual(loaded[1].mic.orientation, "90°")
        for changes in (
            {"sign": "add"},
            {"orientation": "0°"},
            {"digest": "1" * 64},
        ):
            other = replace(group[-1], mic=replace(group[-1].mic, **changes))
            mixed = [*group[:2], other]
            self.assertIn("Mixed mic", comparison_warnings(group[0], other)[0])
            self.assertEqual(len(multieq.groups(mixed)[0]), 2)
            self.assertEqual(len(eqworkflow.evidence_groups(mixed)), 2)
            for function in (multieq.optimize, eqvalidation.assess):
                with self.assertRaisesRegex(ValueError, "mic correction"):
                    function(mixed)
        changed = corrected_copy(
            multieq.example()[0],
            ([20, 500, 20000], [0, -1.1, 0]),
            sign="subtract",
            orientation="90°",
        )
        self.assertNotEqual(changed.mic.digest, loaded[0].mic.digest)

    def test_incomplete_identity_holds_advice_and_malformed_project_fails_closed(self):
        group = [corrected_copy(c, ([20, 20000], [0, 0])) for c in multieq.example()]
        self.assertEqual(eqvalidation.assess(group).recommendation.evidence, "Unknown mic")
        raw = project.project_text(group, project.Settings())
        legacy = json.loads(raw)
        legacy.pop("mic_corrections")
        self.path.write_text(json.dumps(legacy))
        old, _, _ = project.read_project(self.path)
        self.assertTrue(all(c.corrected and c.mic is None for c in old))
        self.assertEqual(eqvalidation.assess(old).recommendation.profile, "No correction")
        for invalid in (
            [],
            [None],
            "PRIVATE",
            [{"digest": "PRIVATE", "sign": "add", "orientation": "0°"}] * 3,
            [{"digest": "1" * 64, "sign": "auto", "orientation": "0°"}] * 3,
            [{"digest": "1" * 64, "sign": "add", "orientation": "20°"}] * 3,
        ):
            data = json.loads(raw)
            data["mic_corrections"] = invalid
            self.path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                project.read_project(self.path)
        with self.assertRaises(ValueError):
            replace(group[0], corrected=False)


def independent_delta(grid, cuts):
    """Evaluate complex biquad polynomials independently of the app's magnitude formula."""
    z = np.exp(-2j * np.pi * grid / 48000)
    transfer = np.ones_like(z)
    for cut in cuts:
        angle = 2 * np.pi * cut.frequency / 48000
        alpha = np.sin(angle) / (2 * cut.q)
        scale = 10 ** (cut.gain / 40)
        center = -2 * np.cos(angle) * z
        b = (1 + alpha * scale) + center + (1 - alpha * scale) * z**2
        a = (1 + alpha / scale) + center + (1 - alpha / scale) * z**2
        transfer *= b / a
    return 20 * np.log10(abs(transfer))


class FollowUpTests(unittest.TestCase):
    def test_120_combinations_against_independent_transfer_function(self):
        cases = itertools.product(
            ("Left", "Right"),
            ("Conservative", "Standard"),
            ("Flat", "Gentle tilt", "Bass lift", "Custom", "Flat + gain"),
            ((40, 500), (35, 450), (50, 600)),
            (2.5, 5.5),
        )
        count = 0
        for side, profile, target, (low, high), limit in cases:
            offset = 0.75 if target == "Flat + gain" else 0.0
            custom = Curve("Private", [20, 150, 20000], [0.3, -0.2, 0], simulated=True)
            setup = project.Settings(
                low=low, high=high, target="Flat" if offset else target, max_cut=limit
            )
            curves = [
                replace(c, side=side, db=c.db + 12 + 0.5 * i)
                for i, c in enumerate(multieq.example(five=True))
            ]
            plan = multieq.optimize(curves, setup, custom if target == "Custom" else None, profile)
            grid = plan.average.hz
            change = independent_delta(grid, plan.filters)
            follow_up = [
                replace(
                    c, hz=grid, db=np.interp(np.log(grid), np.log(c.hz), c.db) + change + offset
                )
                for c in reversed(curves)
            ]
            with patch("adamcontroller.multieq._fit", side_effect=AssertionError("Refit")):
                result = eqworkflow.verify(plan, follow_up)
            self.assertTrue(plan.filters, (side, profile, target, low, limit))
            self.assertEqual(len(result.scored), 5)
            for row, p in zip(result.rows, plan.positions):
                self.assertEqual(row.position, p.position)
                expected = np.linalg.norm(p.before + change + offset - p.target) / np.sqrt(
                    len(grid)
                )
                self.assertAlmostEqual(row.follow_up, expected, delta=0.01)
                self.assertAlmostEqual(row.residual, offset, delta=0.01)
                if not offset:
                    self.assertAlmostEqual(row.follow_up, row.predicted, delta=0.01)
                count += 1
        self.assertEqual(count, 600)

    def test_positive_mean_does_not_conceal_loss_or_omission(self):
        plan = multieq.optimize(multieq.example(five=True))
        result = eqworkflow.verify(plan, eqworkflow.example_follow_up()[:-1])
        self.assertGreater(np.mean([r.benefit for r in result.scored]), 0)
        self.assertIn("4/5 scored", result.summary)
        self.assertIn("1 worse", result.summary)
        rows = {r.position: r for r in result.rows}
        self.assertEqual(rows["20 cm right"].status, "Worse")
        self.assertLess(rows["20 cm right"].benefit, 0)
        self.assertEqual(rows["20 cm back"].status, "Missing")
        self.assertIsNone(rows["20 cm back"].benefit)

    def test_incompatible_ambiguous_and_repeated_inputs_are_never_scored(self):
        plan = multieq.optimize(multieq.example())
        base = plan.sources[0]
        after = replace(base, db=base.db + 1)
        for items, status in (
            ([base], "Repeated data"),
            ([replace(after, simulated=False)], "Different source"),
            ([replace(after, side="Right")], "Different side"),
            ([replace(after, tag="UNR")], "Different voicing"),
            ([replace(after, corrected=True)], "Different mic"),
            ([replace(after, warnings=("Check",))], "Flagged"),
            ([replace(after, hz=[20, 150, 1000], db=[4, 3, 2])], "Insufficient coverage"),
            ([after, after], "Duplicate"),
            ([after, replace(after, position=plan.sources[1].position)], "Repeated data"),
            ([], "Missing"),
        ):
            result = eqworkflow.verify(plan, items)
            self.assertFalse(result.scored)
            self.assertIn(status, [r.status for r in result.rows])
            self.assertTrue(all(r.residual is None for r in result.rows))

    def test_export_omits_private_labels_files_and_incomplete_scores(self):
        sources = [replace(c, tag="PRIVATE", name="PRIVATE") for c in multieq.example()]
        sources[0] = replace(sources[0], position="=PRIVATE")
        plan = multieq.optimize(sources)
        result = eqworkflow.verify(plan, [replace(sources[0], db=sources[0].db - 1)])
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for extension in ("csv", "json"):
            path = folder / f"summary.{extension}"
            result.save(path, extension)
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE", raw)
            with self.assertRaises(ValueError):
                result.save(path, extension)
            if extension == "json":
                data = json.loads(raw)
                rows = data["positions"]
                self.assertEqual(data["scored"], 1)
                self.assertEqual(sum(r["follow_up_rms_db"] is None for r in rows), 2)
            else:
                rows = list(csv.DictReader(io.StringIO(raw)))
                self.assertEqual(sum(r["follow_up_rms_db"] == "" for r in rows), 2)
            self.assertEqual(len(rows), 3)
            self.assertEqual([int(r["position"]) for r in rows], [1, 2, 3])
