"""Offline examples for #102. No live discovery, probe or firmware comparison."""

import json
import unittest
from pathlib import Path

from adamcontroller.firmware import decode_application
from adamcontroller.models import active_model, profile_for


class InventoryExamples(unittest.TestCase):
    def test_synthetic_replies_and_unknowns(self):
        source = Path(__file__).parent / "fixtures" / "inventory-preview.json"
        doc = json.loads(source.read_text(encoding="utf8"))
        self.assertEqual(doc["format"], "adam-controller/inventory-preview-1")
        self.assertIs(doc["synthetic"], True)
        self.assertEqual(len(doc["cases"]), 8)
        for case in doc["cases"]:
            with self.subTest(slot=case["slot"], event=case["event"]):
                self.assertEqual(
                    set(case), {"slot", "model", "event", "count", "payload", "expected"}
                )
                self.assertIn(case["slot"], ("L", "R"))
                profile = profile_for(
                    {"Manufacturer": "Simulation", "Model": case["model"]}, simulated=True
                )
                data = bytes.fromhex(case["payload"])
                if case["event"] == "unsupported":
                    self.assertFalse(profile and profile.a7v)
                    if case["model"] in ("Sub10 PRO", "Unknown"):
                        self.assertIsNone(active_model(case["model"]))
                    self.assertIsNone(case["expected"])
                    self.assertFalse(data)
                elif case["event"] == "reply":
                    self.assertTrue(profile.a7v)
                    stamp, build = decode_application(case["count"], data)
                    self.assertEqual((stamp, build), (case["expected"], "0x10443105"))
                else:
                    self.assertTrue(profile.a7v)
                    self.assertIsNone(case["expected"])
                    with self.assertRaises(ValueError):
                        decode_application(case["count"], data)
