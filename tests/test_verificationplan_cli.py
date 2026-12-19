"""Offline verification plans from generated reports and saved inventories."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from adamcontroller import verificationplan
from adamcontroller.cli import main
from adamcontroller.inventory import Inventory
from adamcontroller.inventoryfile import load_report
from tests.test_inventory import sample


class VerificationPlanCliTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        self.before = self.folder / "baseline.json"
        self.after = self.folder / "later.json"
        self.output = self.folder / "plan.json"
        for target in (
            "socket.socket",
            "adamcontroller.cli.discover",
            "adamcontroller.cli.Speaker",
            "adamcontroller.cli.TcpReader",
        ):
            self.enterContext(patch(target, side_effect=AssertionError(target)))

    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["verification-plan", *map(str, args)])
        self.assertEqual(code, expected, err.getvalue())
        for private in ("PRIVATE", "192.0.2.", str(self.folder), "Traceback"):
            self.assertNotIn(private, out.getvalue() + err.getvalue())
        if expected:
            self.assertTrue(err.getvalue())
            self.assertEqual(out.getvalue(), "")
        else:
            self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_example_matches_two_saved_inventories_and_shared_plan(self):
        before, after = verificationplan.demo_reports()
        self.before.write_text(json.dumps(before), encoding="utf8")
        self.after.write_text(json.dumps(after), encoding="utf8")
        example = json.loads(self.invoke("--example", "--json"))
        archived = json.loads(
            self.invoke(self.before, "--after", self.after, "--json", "--save", self.output)
        )
        self.assertEqual(example, verificationplan.build_plan(before, after))
        self.assertEqual(archived, example)
        self.assertEqual(archived, json.loads(self.output.read_text(encoding="utf8")))
        self.assertEqual(example["format"], "adam-controller/verification-plan-1")
        self.assertEqual(example["hardware"], "NOT RUN")
        self.assertEqual([row["slot"] for row in example["slots"]], [1, 2])
        for row in example["slots"]:
            self.assertTrue(row["steps"])
            self.assertTrue(all(step["review"] == "pending" for step in row["steps"]))

    def test_baseline_alone_prints_text_and_saves_json(self):
        book = Inventory(1)
        book.finish(book.begin(0), sample("Sub8 PRO"))
        book.save(self.before)
        text = self.invoke(self.before, "--save", self.output)
        expected = verificationplan.build_plan(load_report(self.before))
        self.assertEqual(json.loads(self.output.read_text(encoding="utf8")), expected)
        self.assertEqual(text.strip(), verificationplan.format_plan(expected).strip())
        self.assertIn("NOT RUN", text)

    def test_requires_exactly_one_source_and_rejects_after_with_example(self):
        for flags in (
            (),
            ("--after", self.after),
            ("--example", self.before),
            (self.before, "--example"),
            ("--example", "--after", self.after),
        ):
            with (
                self.subTest(flags=flags),
                patch("adamcontroller.inventoryfile.load_report") as read,
            ):
                self.invoke(*flags, "--save", self.output, expected=2)
                read.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_missing_malformed_or_oversize_file_recovers_without_output(self):
        book = Inventory(1)
        book.finish(book.begin(0), sample())
        book.save(self.before)
        self.invoke(self.before, "--after", self.after, "--save", self.output, expected=2)
        for invalid in (b'{"PRIVATE":1}', b" " * 65537):
            self.after.write_bytes(invalid)
            self.invoke(self.after, "--save", self.output, expected=2)
            self.invoke(self.before, "--after", self.after, "--save", self.output, expected=2)
        self.assertFalse(self.output.exists())
        self.after.write_bytes(self.before.read_bytes())
        self.invoke(self.before, "--after", self.after, "--save", self.output)
        self.assertEqual(json.loads(self.output.read_text(encoding="utf8"))["hardware"], "NOT RUN")

    def test_failed_saves_preserve_both_inputs_and_existing_output(self):
        before, after = verificationplan.demo_reports()
        self.before.write_text(json.dumps(before), encoding="utf8")
        self.after.write_text(json.dumps(after), encoding="utf8")
        self.output.write_bytes(b"PRIVATE")
        for target in (self.before, self.after, self.output):
            original = target.read_bytes()
            self.invoke(self.before, "--after", self.after, "--save", target, "--json", expected=2)
            self.assertEqual(target.read_bytes(), original)
        self.invoke("--example", "--save", self.folder / "missing" / "plan.json", expected=2)
