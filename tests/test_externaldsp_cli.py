"""CLI parity for the offline external-DSP interchange contract."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from adamcontroller.cli import main


class ExternalDspCliTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        self.output = self.folder / "handoff.json"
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
            code = main(["external-dsp", *map(str, args)])
        self.assertEqual(code, expected, err.getvalue())
        combined = out.getvalue() + err.getvalue()
        for private in ("PRIVATE", str(self.folder), "192.168.", "Traceback"):
            self.assertNotIn(private, combined)
        if expected:
            self.assertTrue(err.getvalue())
            self.assertFalse(out.getvalue())
        else:
            self.assertFalse(err.getvalue())
        return out.getvalue()

    def test_examples_save_validate_and_match_text(self):
        transparent = json.loads(
            self.invoke("--example", "transparent-front-end", "--json", "--save", self.output)
        )
        self.assertEqual(transparent["mode"], "offline-preview")
        self.assertEqual(transparent["topology"], "transparent-front-end")
        self.assertEqual(json.loads(self.output.read_text(encoding="utf8")), transparent)
        archived = json.loads(self.invoke("--validate", self.output, "--json"))
        self.assertEqual(archived, transparent)
        text = self.invoke("--validate", self.output)
        self.assertIn("External DSP semantic interchange", text)
        self.assertIn("apply unavailable", text)

    def test_active_is_non_applying_and_records_legacy_conflict(self):
        active = json.loads(self.invoke("--example", "active-2x4", "--json"))
        self.assertEqual(active["topology"], "active-2x4")
        self.assertEqual(active["mapping"][2]["status"], "conflict")
        self.assertEqual(active["evidence"]["hardware"], "not-run")
        self.assertEqual(active["downstream_stages"][0]["value"], 150.0)

    def test_missing_invalid_and_existing_outputs_recover(self):
        self.invoke("--validate", self.output, expected=2)
        self.output.write_text("{}", encoding="utf8")
        self.invoke("--validate", self.output, expected=2)
        original = self.output.read_bytes()
        self.invoke(
            "--example", "transparent-front-end", "--save", self.output, expected=2
        )
        self.assertEqual(self.output.read_bytes(), original)
        self.invoke("--example", "other", expected=2)


if __name__ == "__main__":
    unittest.main()
