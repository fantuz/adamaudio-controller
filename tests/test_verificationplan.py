"""Offline planning cannot establish monitor identity or hardware qualification."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.inventory import Inventory, replay
from adamcontroller.inventoryfile import validate_report
from adamcontroller.models import PROFILES
from adamcontroller.verificationplan import build_plan, demo_reports, format_plan, save_plan
from tests.test_inventory import sample
from tests.test_inventorydiff import observations


class VerificationPlanTests(unittest.TestCase):
    def setUp(self):
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.updates._index_path",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def test_demo_checklist_keeps_identical_models_separate(self):
        before, after = demo_reports()
        plan = build_plan(before, after)
        self.assertEqual(plan["format"], "adam-controller/verification-plan-1")
        self.assertEqual(plan["hardware"], "NOT RUN")
        first, second = plan["slots"]
        self.assertEqual([first["slot"], second["slot"]], [1, 2])
        self.assertIn("Application match", first["status"])
        self.assertIn("Application changed", second["status"])
        for slot in (first, second):
            self.assertEqual((slot["model"], slot["source"]), ("A7V", "Demo"))
            self.assertIn("Bootloader match", slot["status"])
            self.assertIn("identity", slot["steps"][0]["detail"])
        before["slots"][0].clear()
        after.clear()
        self.assertEqual(plan, build_plan(*demo_reports()))

    def test_marks_are_scoped_to_one_step_and_cannot_claim_hardware_evidence(self):
        pair = demo_reports()
        pending = build_plan(*pair)
        ids = [step["id"] for slot in pending["slots"] for step in slot["steps"]]
        self.assertEqual(len(set(ids)), 8)
        marks = {ids[0]: "reviewed", ids[4]: "attention"}
        plan = build_plan(*pair, reviews=marks)
        for slot in plan["slots"]:
            for step in slot["steps"]:
                self.assertEqual(step["review"], marks.get(step["id"], "pending"))
        full = build_plan(*pair, reviews=dict.fromkeys(ids, "reviewed"))
        self.assertEqual(full["hardware"], "NOT RUN")
        self.assertIn("NOT RUN", format_plan(full))
        self.assertNotIn("PASS", format_plan(full))
        self.assertEqual(build_plan(*pair), pending)
        for invalid in (
            {"PRIVATE": "reviewed"},
            {ids[0]: "pending"},
            {ids[0]: "passed"},
            {ids[0]: True},
            {ids[0]: ["PRIVATE"]},
            {1: "attention"},
            [],
        ):
            with self.subTest(reviews=invalid), self.assertRaises(ValueError):
                build_plan(*pair, reviews=invalid)
        with self.assertRaises(ValueError):
            build_plan(observations(sample()), reviews=marks)

    def test_baseline_guidance_by_profile_and_transport(self):
        for profile in PROFILES:
            with self.subTest(model=profile.model):
                plan = build_plan(observations(sample(profile.model)))
                (slot,) = plan["slots"]
                self.assertEqual(slot["model"], profile.model)
                self.assertIn("No follow-up", slot["status"])
                text = " ".join(format_plan(plan).split())
                self.assertIn("LAN UDP", text)
                if profile.a7v:
                    self.assertIn("firmware ID", text)
                    self.assertIn("separate backup", text)
                    self.assertIn("voicing", text)
                else:
                    self.assertIn("read-only", text)
                    self.assertIn(
                        "experimental" if profile.family == "A Series" else "Sub PRO", text
                    )
        tcp = build_plan(observations(sample(transport="tcp")))
        text = " ".join(format_plan(tcp).split())
        self.assertIn("read-only TCP", text)
        self.assertIn("application build unknown", text)

    def test_stale_failed_incomplete_and_unidentified_records(self):
        now = 0
        book = Inventory(1, clock=lambda: now)
        before = observations(sample())
        book.finish(book.begin(0), sample())
        now = 60
        stale = book.report()
        book.finish(book.begin(0), sample())
        book.finish(book.begin(0))
        for status, after in (
            ("Stale", stale),
            ("No reply", book.report()),
            ("Not read", observations(None)),
            ("Unknown device", observations(sample("PRIVATE"))),
        ):
            with self.subTest(status=status):
                slot = build_plan(before, after)["slots"][0]
                self.assertIn(status, slot["status"])
                self.assertIn("Application unknown", slot["status"])
                self.assertIn("Bootloader unknown", slot["status"])
        unknown = format_plan(build_plan(observations(sample("PRIVATE"))))
        self.assertIn("profile unknown", unknown)
        self.assertNotIn("PRIVATE", unknown)

    def test_components_and_missing_positions_have_independent_verdicts(self):
        pair = observations(sample(), sample())
        loader = observations(sample(app=None, build=None, components="#0 1.2.4"))
        for before, after in ((pair, loader), (loader, pair)):
            first, missing = build_plan(before, after)["slots"]
            self.assertIn("Application unknown", first["status"])
            self.assertIn("Bootloader changed", first["status"])
            self.assertEqual(missing["slot"], 2)
            self.assertIn("Slot absent", missing["status"])
            self.assertIn("missing", missing["steps"][2]["detail"])

    def test_mixed_sources_models_and_replay_do_not_claim_compatibility(self):
        demo, _ = demo_reports()
        example = next(replay())[0].report()
        lan = observations(sample(), sample())
        for before, after, reason in (
            (demo, lan, "Different sources"),
            (lan, observations(sample(transport="tcp")), "Different sources"),
            (lan, observations(sample("A4V")), "Different models"),
            (demo, example, "Replay and ordinary readings"),
        ):
            with self.subTest(reason=reason):
                slot = build_plan(before, after)["slots"][0]
                self.assertIn(reason, slot["status"])
                self.assertIn("incompatible", slot["status"])
                self.assertIsNone(slot["model"])
                self.assertIsNone(slot["source"])
        self.assertIn("Demo replay", format_plan(build_plan(example)))

    def test_private_fields_rejected_and_both_formats_protect_destinations(self):
        first = observations(sample())
        invalid = first | {"Serial": "PRIVATE"}
        for args in ((invalid,), (first, invalid)):
            with self.assertRaises(ValueError) as caught:
                build_plan(*args)
            self.assertNotIn("PRIVATE", str(caught.exception))
        plan = build_plan(first, reviews={"slot-1-recovery": "attention"})
        with tempfile.TemporaryDirectory() as folder:
            for text in (True, False):
                path = Path(folder) / ("PRIVATE.txt" if text else "PRIVATE.json")
                save_plan(path, plan, text=text)
                raw = path.read_text(encoding="utf-8")
                for value in ("PRIVATE", "192.0.2.", folder):
                    self.assertNotIn(value, raw)
                if text:
                    self.assertEqual(raw, format_plan(plan) + "\n")
                    self.assertIn("[attention]", raw)
                else:
                    self.assertEqual(json.loads(raw), plan)
                    with self.assertRaises(ValueError):
                        validate_report(json.loads(raw))
                with self.assertRaises(FileExistsError):
                    save_plan(path, plan, text=not text)
                self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_tampered_review_never_reaches_disk_or_printout(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.json"
            plan = build_plan(*demo_reports())
            for target, key, forged in (
                (plan, "hardware", "PASS"),
                (plan["slots"][0], "status", "PRIVATE"),
                (plan["slots"][1]["steps"][0], "detail", "PRIVATE"),
            ):
                with patch.dict(target, {key: forged}):
                    with self.assertRaises(ValueError):
                        format_plan(plan)
                    with self.assertRaises(ValueError):
                        save_plan(path, plan)
                    self.assertFalse(path.exists())
            save_plan(path, plan)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), plan)
