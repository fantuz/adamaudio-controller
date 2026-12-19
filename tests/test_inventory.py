"""Anonymous read-only firmware observations against a simulated clock."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.explorer import Snapshot
from adamcontroller.firmware import decode_application
from adamcontroller.inventory import FRESH_SECONDS, Inventory, replay
from adamcontroller.models import PROFILES

APP = "2024-01-02 03:04:05"
BUILD = "0x10443105"


def sample(model="A7V", *, app=APP, build=BUILD, components="#0 1.2.3", transport="udp"):
    return Snapshot(
        "192.0.2.5:49494",
        fields={
            "Manufacturer": "ADAM Audio",
            "Model": model,
            "Serial": "PRIVATE-0089",
            "Name": "PRIVATE",
            "Application firmware": app,
            "Firmware ID": build,
            "Firmware components": components,
        },
        notices=["PRIVATE"],
        firmware_check={"source": "PRIVATE", "package": "PRIVATE", "message": "PRIVATE"},
        transport=transport,
    )


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.inventory = Inventory(2, clock=lambda: self.now)
        for target in ("socket.socket", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def read(self, slot, snapshot):
        book = self.inventory
        other = book.rows()[1 - slot]
        book.finish(book.begin(slot), snapshot)
        self.assertEqual(book.rows()[1 - slot], other)
        return book.rows()[slot]

    def test_replay_original_cases_in_order(self):
        path = Path(__file__).parent / "fixtures" / "inventory-preview.json"
        for case in json.loads(path.read_text(encoding="utf8"))["cases"]:
            self.now += 1
            with self.subTest(event=case["event"], model=case["model"]):
                try:
                    stamp, build = decode_application(case["count"], bytes.fromhex(case["payload"]))
                except ValueError:
                    stamp = build = None
                reply = sample(case["model"], app=stamp, build=build)
                if case["event"] == "timeout":
                    reply = None
                row = self.read("LR".index(case["slot"]), reply)
                self.assertEqual(row["application"], case["expected"])
                if case["event"] == "bootloader-only":
                    self.assertEqual(row["bootloader"], "1.2.3")
                if case["event"] == "timeout":
                    self.assertEqual(row["age_seconds"], 2)
                    self.assertIsNone(row["bootloader"])

    def test_all_profiles_unknown_and_transport_gates(self):
        for item in PROFILES:
            with self.subTest(model=item.model):
                row = self.read(0, sample(item.model))
                self.assertEqual((row["model"], row["profile"]), (item.model, item.family))
                self.assertEqual(row["support"], item.support)
                self.assertEqual(row["application"], APP if item.a7v else None)
                self.assertEqual(row["build_id"], BUILD if item.a7v else None)
                self.assertEqual(row["bootloader"], "1.2.3")
        self.assertEqual(self.read(1, sample("A8H Right"))["model"], "A8H")
        tcp = self.read(1, sample(transport="tcp"))
        self.assertIsNone(tcp["application"])
        self.assertEqual(tcp["source"], "LAN TCP")
        self.assertIn("Read-only", tcp["support"])
        other = sample()
        other.fields["Manufacturer"] = "Unknown"
        for snapshot in (other, sample("PRIVATE Unknown"), sample(transport="PRIVATE")):
            row = self.read(0, snapshot)
            self.assertEqual(row["status"], "Unknown device")
            for key in ("model", "profile", "application", "build_id", "bootloader"):
                self.assertIsNone(row[key])

    def test_independent_validation_never_uses_package_or_component_as_build(self):
        for build in ("", "PRIVATE", "0x00000000", "0x10443106"):
            row = self.read(0, sample(build=build))
            self.assertIsNone(row["application"])
            self.assertIsNone(row["build_id"])
            self.assertEqual(row["bootloader"], "1.2.3")
        for invalid in ("#0 1.2.3, #0 1.2.4", "PRIVATE", "#0 " + "1" * 4096):
            row = self.read(0, sample(components=invalid))
            self.assertEqual(row["application"], APP)
            self.assertIsNone(row["bootloader"])

    def test_late_duplicate_superseded_and_foreign_replies(self):
        book = self.inventory
        first = book.begin(0)
        second = book.begin(0)
        peer = book.begin(1)
        self.assertFalse(book.finish(Inventory(1).begin(0), sample()))
        self.assertFalse(book.finish(first, sample()))
        self.assertTrue(book.finish(second, sample()))
        self.now = 3
        self.assertFalse(book.finish(second, sample("Sub8 PRO")))
        self.assertEqual(book.rows()[0]["age_seconds"], 3)
        self.assertEqual(book.rows()[0]["application"], APP)
        self.assertEqual(book.rows()[1]["status"], "Reading")
        self.now = FRESH_SECONDS - 1
        self.assertEqual(book.rows()[0]["application"], APP)
        self.now += 1
        self.assertFalse(book.finish(peer, sample()))
        self.assertEqual(book.rows()[1]["status"], "No reply")
        self.assertEqual(book.rows()[0]["status"], "Stale")
        self.assertTrue(all(r["application"] is None for r in book.rows()))
        self.assertEqual(self.read(0, sample())["application"], APP)
        dropped = book.begin(0)
        self.assertIsNone(book.rows()[0]["application"])
        book.finish(dropped)
        self.assertFalse(book.finish(dropped, sample()))
        self.assertIsNone(book.rows()[0]["build_id"])

    def test_anonymous_export_expiry_and_exclusive_create(self):
        self.read(0, sample())
        self.now = 4
        self.read(1, sample("PRIVATE", components="PRIVATE"))
        self.now = FRESH_SECONDS
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PRIVATE.json"
            self.inventory.save(path)
            data = path.read_text(encoding="utf8")
            doc = json.loads(data)
            self.assertEqual(doc["slots"], self.inventory.rows())
            self.assertFalse(doc["replay"])
            for private in ("PRIVATE", "192.0.2", "49494", APP, BUILD, "1.2.3", tmp):
                self.assertNotIn(private, data)
            with self.assertRaises(FileExistsError):
                self.inventory.save(path)
            self.assertEqual(path.read_text(encoding="utf8"), data)

    def test_dropped_initial_request_expires_even_without_a_callback(self):
        pending = self.inventory.begin(1)
        self.now = FRESH_SECONDS
        row = self.inventory.rows()[1]
        self.assertEqual(row["status"], "No reply")
        self.assertIsNone(row["age_seconds"])
        self.assertFalse(self.inventory.finish(pending, sample()))
        self.assertEqual(self.inventory.rows()[1], row)
        self.assertEqual(self.read(1, sample())["application"], APP)

    def test_rehearsal_timeline_and_slot_limits(self):
        steps = [book.rows() for book, _ in replay()]
        self.assertEqual([row[0]["application"] for row in steps], [APP, APP, None, None, APP, APP])
        self.assertEqual([row[1]["bootloader"] for row in steps], ["1.2.3"] * 5 + [None])
        self.assertEqual([row[1]["age_seconds"] for row in steps], [0, 5, 10, 15, 20, 60])
        for size in (0, 3, True):
            with self.assertRaises(ValueError):
                Inventory(size)
        for slot in (-1, 2, False):
            with self.assertRaises(ValueError):
                self.inventory.begin(slot)
