"""The operator's checklist is separate from both control and offline review."""

import csv
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from adamcontroller.backplate import SPECS, demo_defaults
from adamcontroller.qualification import (
    CASES,
    LED_CASES,
    MAX_BYTES,
    MAX_NOTE,
    MAX_RECORDS,
    Qualification,
    _checksum,
)
from adamcontroller.stereo import Channel

PAIR = (
    Channel("A7V", "PRIVATE-L", -4, False, False, "XLR", "Ext"),
    Channel("A7V", "PRIVATE-R", -7, False, False, "XLR", "Ext"),
)
PANELS = (dict(demo_defaults(), brightness=255), dict(demo_defaults(), delay=3))


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.book = Qualification(PAIR, "Demo")
        self.left, self.right = self.book.readings(PAIR, "Demo", PANELS)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def record(self, case, side="Left", reading=None):
        value = self.left if side == "Left" else self.right
        options = {"readback": "Matched"} if case in LED_CASES else {}
        self.book.record(case, side, "PASS", "Observed as expected", reading or value, **options)

    def test_all_steps_in_order_and_scoped_independent_channels(self):
        self.assertEqual([c.code for c in CASES], [f"H{i:02d}" for i in range(1, 27)])
        for case in CASES:
            self.record(case.code)
            self.assertEqual(self.book.status(case.code, "Right"), "NOT RUN")
            self.record(case.code, "Right")
        self.assertEqual(self.book.passed, 52)
        self.book.export(self.root / "report", "json")
        report = json.loads((self.root / "report").read_bytes())
        self.assertEqual(report["scope"], "Hardware NOT RUN")
        self.assertEqual(report["acoustics"], "NOT RUN")
        self.assertEqual(len(report["rows"]), 52)

    def test_discovery_outcome_does_not_confirm_or_reject_cabinet_identity(self):
        self.book.record(
            "H01", "Left", "PASS", "Readback checked", self.left, discovery="Not found"
        )
        self.book.record(
            "H01", "Right", "INCONCLUSIVE", "Missing evidence", self.right, discovery="Found"
        )
        self.record("H03")
        with self.assertRaisesRegex(ValueError, "H01"):
            self.record("H03", "Right")
        self.assertEqual(len(self.book.outstanding()), 50)
        self.assertEqual(
            self.book.outstanding(attempted_only=True), [(CASES[0], "Right", "INCONCLUSIVE")]
        )
        self.record("H01", "Right")
        self.assertFalse(self.book.outstanding(attempted_only=True))
        self.assertEqual(len(self.book.history("H01", "Right")), 2)
        with self.assertRaises(ValueError):
            self.book.record("H01", "Left", "FAIL", "Missing evidence", None, discovery="PRIVATE")

    def test_visible_checks_reject_missing_or_contradictory_evidence_and_retain_retest(self):
        for side in self.book.sides:
            self.record("H01", side)
            self.record("H03", side)
        for case in LED_CASES:
            for reading, observation, readback, reason in (
                (self.left, "Observed as expected", "Not checked", "intermediate"),
                (self.left, "Observed as expected", "Differed", "intermediate"),
                (self.left, "Readback checked", "Matched", "observation"),
                (replace(self.left, panel=None), "Observed as expected", "Matched", "Snapshot"),
                (replace(self.left, mute=True), "Observed as expected", "Matched", "Mute"),
            ):
                with self.assertRaisesRegex(ValueError, reason):
                    self.book.record(case, "Left", "PASS", observation, reading, readback=readback)
            self.book.record(
                case, "Left", "INCONCLUSIVE", "Missing evidence", self.left, readback="Matched"
            )
            self.record(case)
        self.book.save(self.root / "private")
        copy = Qualification.resume(self.root / "private", PAIR, "Demo")
        copy.export(self.root / "report", "json")
        rows = json.loads((self.root / "report").read_bytes())["rows"]
        left = [r for r in rows if r["case"] == "H09" and r["side"] == "Left"]
        self.assertEqual(
            [(r["operator_readback"], r["observation"], r["result"]) for r in left],
            [
                ("Matched", "Missing evidence", "INCONCLUSIVE"),
                ("Matched", "Observed as expected", "PASS"),
            ],
        )
        self.assertEqual(copy.status("H09", "Right"), "NOT RUN")

    def test_ambiguous_order_wrong_monitor_and_source_rejected(self):
        for pair in ((), PAIR * 2, (PAIR[0], replace(PAIR[0], serial="private-l"))):
            with self.assertRaises(ValueError):
                Qualification(pair, "LAN")
        for pair, source in (
            (PAIR, "LAN"),
            (PAIR, "Lab"),
            (PAIR[::-1], "Demo"),
            ((replace(PAIR[0], serial="replacement"), PAIR[1]), "Demo"),
        ):
            with self.assertRaises(ValueError):
                self.book.readings(pair, source)
        for reading in (self.right, replace(self.left, source="LAN")):
            with self.assertRaises(ValueError):
                self.record("H01", reading=reading)
        self.assertEqual(self.book.count, 0)

    def test_baseline_prerequisites_and_recovery_compare_all_values(self):
        with self.assertRaisesRegex(ValueError, "H01"):
            self.record("H03")
        self.record("H01")
        with self.assertRaisesRegex(ValueError, "Snapshot & recovery"):
            self.record("H03", reading=replace(self.left, panel=None))
        with self.assertRaisesRegex(ValueError, "Trim unavailable"):
            self.record("H03", reading=replace(self.left, trim_steps=None))
        self.record("H03")
        with self.assertRaisesRegex(ValueError, "every monitor"):
            self.record("H09")
        self.record("H01", "Right")
        self.record("H03", "Right")
        self.record("H09")
        for field, value in (
            ("trim_steps", -8),
            ("input", "RCA"),
            ("mute", True),
            ("sleep", True),
            ("voicing", "UNR"),
        ):
            with self.assertRaisesRegex(ValueError, "differ"):
                self.record("H26", reading=replace(self.left, **{field: value}))
        for index, spec in enumerate(SPECS.values()):
            panel = list(self.left.panel)
            panel[index] = spec.minimum if panel[index] != spec.minimum else spec.maximum
            with self.assertRaisesRegex(ValueError, "differ"):
                self.record("H26", reading=replace(self.left, panel=tuple(panel)))
        self.book.record("H03", "Left", "FAIL", "Unexpected behaviour", self.left)
        with self.assertRaisesRegex(ValueError, "baseline differs"):
            self.record("H03", reading=replace(self.left, trim_steps=0))
        self.record("H03")
        self.record("H26")
        self.assertEqual(self.book.status("H26", "Right"), "NOT RUN")

    def test_single_and_missing_reading_and_operator_evidence(self):
        single = Qualification(PAIR[:1], "Demo")
        with self.assertRaisesRegex(ValueError, "matching"):
            single.record("H01", "Monitor", "PASS", "Readback checked", None)
        single.record("H01", "Monitor", "PASS", "Readback checked", self.left)
        with self.assertRaisesRegex(ValueError, "pair"):
            single.record("H02", "Monitor", "PASS", "Readback checked", self.left)
        single.record("H02", "Monitor", "BLOCKED", "Prerequisite missing", None)
        with self.assertRaisesRegex(ValueError, "observation"):
            single.record("H06", "Monitor", "PASS", "Readback checked", self.left)
        with self.assertRaises(ValueError):
            single.record("H06", "Monitor", "PASS", "Deferred", self.left)
        self.assertEqual(single.passed, 1)

    def test_failures_retests_private_resume_and_redaction(self):
        note = "PRIVATE =SUM(A2:A7) <script> test"
        self.book.record("H01", "Left", "FAIL", "Unexpected behaviour", self.left, note)
        self.record("H01")
        path = self.root / "private.json"
        self.book.save(path)
        reopened = Qualification.resume(path, PAIR, "Demo")
        self.assertEqual(reopened.history("H01", "Left"), self.book.history("H01", "Left"))
        self.assertEqual(reopened.passed, 1)
        self.assertNotIn("PRIVATE-L", path.read_text(encoding="utf8"))
        for targets, source in ((PAIR[::-1], "Demo"), (PAIR, "LAN")):
            with self.assertRaises(ValueError):
                Qualification.resume(path, targets, source)
        with self.assertRaises(FileExistsError):
            reopened.save(path)
        for kind in ("json", "csv", "html"):
            with self.assertRaises(FileExistsError):
                reopened.export(path, kind)
            dest = self.root / f"report.{kind}"
            reopened.export(dest, kind)
            report = dest.read_text(encoding="utf8")
            self.assertIn("Hardware NOT RUN", report)
            self.assertIn("Front brightness 255", report)
            for private in ("PRIVATE", self.left.binding, self.right.binding, "SUM(", "<script>"):
                self.assertNotIn(private, report)
            with self.assertRaises(ValueError):
                Qualification.resume(dest, PAIR, "Demo")
        with (self.root / "report.csv").open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["result"] for r in rows[:3]], ["FAIL", "PASS", "NOT RUN"])
        self.assertEqual(len(rows), 53)

    def test_boundaries_damage_duplicate_and_untrusted_public_text(self):
        path = self.root / "save.json"
        self.record("H01")
        self.book.save(path)
        doc = json.loads(path.read_bytes())
        bad = self.root / "bad.json"
        for data in (
            b"{",
            b"[" * 3000,
            b'{"x":1,"x":2}',
            b" " * (MAX_BYTES + 1),
            path.read_bytes().replace(b"PASS", b"FAIL"),
        ):
            bad.write_bytes(data)
            with self.assertRaises(ValueError):
                Qualification.resume(bad, PAIR, "Demo")
        for change in (
            {"side": "=SUM(X)"},
            {"result": "fake"},
            {"case": "H99"},
            {"observation": "private"},
            {"note": "x" * (MAX_NOTE + 1)},
            {"reading": {"trim_steps": 9}},
        ):
            altered = {**doc, "attempts": [{**doc["attempts"][0], **change}]}
            altered.pop("checksum")
            altered["checksum"] = _checksum(altered)
            bad.write_text(json.dumps(altered), encoding="utf8")
            with self.assertRaises(ValueError):
                Qualification.resume(bad, PAIR, "Demo")
        self.assertEqual(self.book.passed, 1)

    def test_session_limit_rejects_one_over_without_evicting_failures(self):
        for _ in range(MAX_RECORDS):
            self.book.record("H01", "Left", "BLOCKED", "Missing evidence", None, "x" * MAX_NOTE)
        with self.assertRaisesRegex(ValueError, "full"):
            self.record("H01")
        path = self.root / "bounded.json"
        self.book.save(path)
        self.assertEqual(Qualification.resume(path, PAIR, "Demo").count, MAX_RECORDS)
