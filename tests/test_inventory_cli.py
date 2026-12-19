"""Compare saved firmware evidence without connecting to monitors."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from adamcontroller import inventorydiff
from adamcontroller.cli import main
from adamcontroller.inventory import Inventory, replay
from adamcontroller.inventoryfile import load_report
from tests.test_inventory import sample


class InventoryCliTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        self.before = self.folder / "before.json"
        self.after = self.folder / "after.json"
        self.output = self.folder / "comparison.json"
        for target in (
            "socket.socket",
            "adamcontroller.cli.discover",
            "adamcontroller.cli.Speaker",
        ):
            self.enterContext(patch(target, side_effect=AssertionError(target)))

    def invoke(self, *extra, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["inventory-diff", str(self.before), str(self.after), *map(str, extra)])
        self.assertEqual(code, expected, err.getvalue())
        for private in ("PRIVATE", "192.0.2.", str(self.folder), "Traceback"):
            self.assertNotIn(private, out.getvalue() + err.getvalue())
        if expected:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_changed_application_matches_shared_comparison_and_saved_json(self):
        inventory = Inventory(1)
        inventory.finish(inventory.begin(0), sample())
        inventory.save(self.before)
        updated = sample(app="2024-01-02 03:04:06", build="0x10443106")
        inventory.finish(inventory.begin(0), updated)
        inventory.save(self.after)
        result = json.loads(self.invoke("--json", "--save", self.output))
        expected = inventorydiff.compare_reports(load_report(self.before), load_report(self.after))
        self.assertEqual(result, expected)
        self.assertEqual(result, json.loads(self.output.read_text(encoding="utf8")))
        self.assertEqual(result["slots"][0]["application"], "changed")
        self.assertEqual(result["slots"][0]["bootloader"], "match")

    def test_replay_with_stale_reading_is_successful_and_text_is_consistent(self):
        events = replay()
        inventory, _ = next(events)
        inventory.save(self.before)
        for inventory, _ in events:
            pass
        inventory.save(self.after)
        result = json.loads(self.invoke("--json"))
        self.assertEqual(result["slots"][1]["bootloader"], "unknown")
        summary = self.invoke()
        self.assertIn("Slot 1", summary)
        self.assertEqual(summary.strip(), inventorydiff.format_comparison(result).strip())

    def test_exclusive_output_protects_inputs_and_existing_files(self):
        inventory, _ = next(replay())
        inventory.save(self.before)
        inventory.save(self.after)
        existing = self.folder / "other.json"
        existing.write_bytes(b"PRIVATE")
        for path in (self.before, self.after, existing):
            original = path.read_bytes()
            self.invoke("--save", path, "--json", expected=2)
            self.assertEqual(path.read_bytes(), original)
        self.invoke("--save", self.folder / "missing" / "new.json", expected=2)
        self.invoke("--save", self.output)
        self.assertTrue(self.output.is_file())

    def test_missing_or_malformed_input_creates_no_partial_result_then_recovers(self):
        inventory, _ = next(replay())
        inventory.save(self.before)
        self.invoke("--save", self.output, expected=2)
        self.after.write_bytes(b'{"PRIVATE": 1}')
        self.invoke("--json", "--save", self.output, expected=2)
        self.assertFalse(self.output.exists())
        self.after.write_bytes(self.before.read_bytes())
        result = json.loads(self.invoke("--json", "--save", self.output))
        self.assertEqual(result, json.loads(self.output.read_text(encoding="utf8")))
