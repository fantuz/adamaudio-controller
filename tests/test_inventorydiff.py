"""Historical firmware comparisons use slot order, never a guessed identity."""

import json
import tempfile
import unittest
from pathlib import Path

from adamcontroller.inventory import Inventory, replay
from adamcontroller.inventorydiff import compare_reports, format_comparison, save_comparison
from tests.test_inventory import sample


def observations(*snapshots):
    inventory = Inventory(len(snapshots), clock=lambda: 0)
    for index, snapshot in enumerate(snapshots):
        if snapshot:
            inventory.finish(inventory.begin(index), snapshot)
    return inventory.report()


def changed():
    return sample(app="2024-01-02 03:04:06", build="0x10443106")


class ComparisonTests(unittest.TestCase):
    def test_identical_models_never_reordered_and_evidence_is_detached(self):
        before = observations(sample(), changed())
        after = observations(changed(), sample())
        diff = compare_reports(before, after)
        self.assertEqual([r["application"] for r in diff["slots"]], ["changed", "changed"])
        self.assertEqual([r["bootloader"] for r in diff["slots"]], ["match", "match"])
        before["slots"][0].clear()
        text = format_comparison(diff)
        self.assertIn("0x10443105", text)
        self.assertIn("0x10443106", text)
        self.assertIn("cannot confirm device identity", text)
        self.assertNotIn("PRIVATE", text)

    def test_components_are_independent_and_absent_versions_never_match(self):
        initial = observations(sample())
        for current, application, bootloader in (
            (sample(components="#0 2.0.0"), "match", "changed"),
            (sample(components="invalid"), "match", "unknown"),
            (sample(build=None, app=None), "unknown", "match"),
            (sample(app="wrong"), "unknown", "match"),
            (None, "unknown", "unknown"),
        ):
            with self.subTest(application=application, bootloader=bootloader):
                slot = compare_reports(initial, observations(current))["slots"][0]
                self.assertEqual(
                    (slot["application"], slot["bootloader"]), (application, bootloader)
                )
        sub = observations(sample("Sub10 PRO"))
        slot = compare_reports(sub, sub)["slots"][0]
        self.assertEqual((slot["application"], slot["bootloader"]), ("unknown", "match"))

    def test_missing_slot_does_not_hide_the_other_position(self):
        one, two = observations(sample()), observations(sample(), sample())
        for before, after in ((one, two), (two, one)):
            primary, missing = compare_reports(before, after)["slots"]
            self.assertEqual(primary["application"], "match")
            self.assertEqual(missing["slot"], 2)
            self.assertEqual(missing["bootloader"], "unknown")
            self.assertIn("Slot absent", format_comparison(compare_reports(before, after)))

    def test_never_mix_sources_or_infer_equality_across_models(self):
        real_fixture = observations(sample())
        simulated = sample()
        simulated.simulated = True
        demo = observations(simulated)
        for before, after in (
            (real_fixture, observations(sample("A4V"))),
            (real_fixture, observations(sample(transport="tcp"))),
            (real_fixture, demo),
            (demo, next(replay())[0].report()),
        ):
            result = compare_reports(before, after)["slots"][0]
            for key in ("bootloader", "application"):
                self.assertEqual(result[key], "incompatible")

    def test_stale_and_failed_reads_never_replace_a_saved_snapshot(self):
        now = 0
        current = Inventory(1, clock=lambda: now)
        current.finish(current.begin(0), sample())
        archived = current.report()
        now = 60
        for status in ("Stale", "No reply"):
            if status == "No reply":
                current.finish(current.begin(0), sample())
                current.finish(current.begin(0))
            result = compare_reports(archived, current.report())["slots"][0]
            self.assertEqual(result["after"]["status"], status)
            self.assertEqual(result["application"], "unknown")
            self.assertIsNone(result["after"]["build_id"])
        self.assertEqual(archived["slots"][0]["age_seconds"], 0)
        self.assertEqual(compare_reports(archived, archived)["slots"][0]["application"], "match")

    def test_exports_are_exclusive_and_cannot_be_reopened_as_inventories(self):
        report = compare_reports(observations(sample()), observations(changed()))
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "out.json"
            save_comparison(dest, report)
            with self.assertRaises(FileExistsError):
                save_comparison(dest, report)
            self.assertEqual(json.loads(dest.read_text(encoding="utf8")), report)
        with self.assertRaises(ValueError):
            compare_reports(report, observations(sample()))
