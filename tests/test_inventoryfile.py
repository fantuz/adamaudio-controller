"""Format 1 compatibility, data minimization and bounded offline import."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller.inventory import Inventory, replay
from adamcontroller.inventoryfile import MAX_BYTES, load_report, validate_report
from adamcontroller.models import PROFILES
from adamcontroller.updates import firmware_check
from tests.test_inventory import APP, BUILD, sample


class InventoryFileTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(root) / "PRIVATE.json"
        self.now = 0
        self.book = Inventory(2, clock=lambda: self.now)
        for target in ("socket.socket", "adamcontroller.updates._index_path"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def roundtrip(self, book):
        self.path.unlink(missing_ok=True)
        book.save(self.path)
        original = self.path.read_bytes()
        doc = load_report(self.path)
        self.assertEqual(doc, json.loads(original))
        self.assertEqual(self.path.read_bytes(), original)
        return doc

    def observed(self, snapshot=None):
        self.book.finish(self.book.begin(0), snapshot or sample())
        return self.roundtrip(self.book)

    def reject_rows(self, doc, *changes):
        for change in changes:
            with self.subTest(change=change):
                with self.assertRaises(ValueError) as caught:
                    rows = [doc["slots"][0] | change, *doc["slots"][1:]]
                    validate_report(doc | {"slots": rows})
                self.assertNotIn("PRIVATE", str(caught.exception))

    def test_writer_profiles_protocols_and_unknown_evidence(self):
        for profile in PROFILES:
            for transport in ("udp", "tcp", "demo"):
                with self.subTest(model=profile.model, transport=transport):
                    snap = sample(profile.model, transport=transport)
                    snap.simulated = transport == "demo"
                    doc = self.observed(snap)
                    row = doc["slots"][0]
                    self.assertEqual(row["model"], profile.model)
                    self.assertEqual(row["support"], snap.support)
                    self.assertEqual(row["application"], APP if snap.a7v_controls else None)
        for snap in (sample("PRIVATE"), sample(transport="PRIVATE")):
            self.assertEqual(self.observed(snap)["slots"][0]["status"], "Unknown device")

    def test_pending_failed_recovered_and_expired_history(self):
        self.roundtrip(self.book)
        request = self.book.begin(0)
        self.roundtrip(self.book)
        self.book.finish(request)
        self.roundtrip(self.book)
        self.observed()
        self.now = 59
        request = self.book.begin(0)
        self.roundtrip(self.book)
        self.book.finish(request)
        doc = self.roundtrip(self.book)
        self.reject_rows(doc, {"application": APP, "build_id": BUILD}, {"bootloader": "1.2.3"})
        self.now = 60
        stale = self.roundtrip(self.book)
        self.reject_rows(
            stale, {"age_seconds": 59}, {"status": "No reply"}, {"bootloader": "1.2.3"}
        )
        self.assertEqual(self.observed()["slots"][0]["status"], "Reported")

    def test_partial_application_and_component_results(self):
        for snap in (
            sample(app=None, build=None),
            sample(app=None),
            sample(components="PRIVATE"),
            sample("Sub10 PRO", components="PRIVATE"),
        ):
            self.observed(snap)
        invalid = self.observed(sample(components="PRIVATE"))
        self.assertEqual(invalid["slots"][0]["build_id"], BUILD)
        self.reject_rows(invalid, {"bootloader": "1.2.3"})

    def test_replay_and_simulation_cannot_claim_network_evidence(self):
        for book, _ in replay():
            doc = self.roundtrip(book)
            self.assertTrue(doc["replay"])
            self.reject_rows(doc, {"source": "LAN UDP"})
        live = self.observed()
        with self.assertRaises(ValueError):
            validate_report(live | {"replay": True})
        demo = sample()
        demo.simulated = True
        self.book.finish(self.book.begin(1), demo)
        self.book.save(self.path.with_suffix(".mixed"))
        with self.assertRaises(ValueError):
            load_report(self.path.with_suffix(".mixed"))

    def test_dated_advice_validated_without_reading_a_local_index(self):
        snap = sample()
        with patch("adamcontroller.updates._index_path", return_value=None):
            snap.firmware_check = firmware_check(snap.profile, snap.fields)
        doc = self.observed(snap)
        self.assertEqual(doc["slots"][0]["comparison"], "older")
        self.reject_rows(
            doc,
            {"comparison": "newer"},
            {"reference": None},
            {"comparison": None},
            {"comparison": "PRIVATE"},
            {"reference": "PRIVATE"},
            {"source": "Demo"},
        )
        for verdict in ("older", "match", "newer"):
            doc["slots"][0].update(comparison=verdict, reference="local")
            self.assertEqual(validate_report(doc), doc)
        sub = self.observed(sample("Sub8 PRO"))
        self.reject_rows(sub, {"comparison": "match", "reference": "local"})

    def test_strict_top_level_shape_slot_order_and_defensive_copy(self):
        doc = self.observed()
        slots = doc["slots"]
        for change in (
            {"format": "adam-controller/inventory-preview-1"},
            {"expires_after_seconds": 60.0},
            {"expires_after_seconds": 61},
            {"replay": 0},
            {"Serial": "PRIVATE"},
            {"slots": []},
            {"slots": slots * 2},
            {"slots": list(reversed(slots))},
            {"slots": [slots[0], slots[0]]},
            {"slots": [None]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_report(doc | change)
        copy = validate_report(doc)
        doc["slots"][0]["application"] = "PRIVATE"
        doc["slots"].clear()
        self.assertEqual(copy["slots"][0]["application"], APP)
        self.assertEqual(len(copy["slots"]), 2)

    def test_reject_unknown_fields_and_inconsistent_identity_or_age(self):
        doc = self.observed()
        self.reject_rows(
            doc,
            {"slot": True},
            {"age_seconds": False},
            {"age_seconds": -1},
            {"age_seconds": 60},
            {"age_seconds": None},
            {"age_seconds": 1.1},
            {"status": "PRIVATE"},
            {"source": "PRIVATE"},
            {"model": "a7v"},
            {"model": ["PRIVATE"]},
            {"profile": "Sub PRO"},
            {"support": "Read-only AES70 preview"},
            {"Serial": "PRIVATE"},
            {"status": "No application query"},
            {"status": "Invalid application"},
            {"status": "Not read"},
        )
        doc["slots"][0].pop("reference")
        with self.assertRaises(ValueError):
            validate_report(doc)

    def test_reject_conflicting_build_and_bootloader_evidence(self):
        self.reject_rows(
            self.observed(),
            {"application": None},
            {"build_id": None},
            {"build_id": "0x10443106"},
            {"build_id": "0x00000000"},
            {"application": "2023-02-29 00:00:00"},
            {"bootloader": "1.2.3, #1 4.5.6"},
            {"bootloader": "1.2.3 "},
            {"bootloader": "PRIVATE"},
        )
        for snap in (sample(transport="tcp"), sample("Sub10 PRO"), sample("A4V")):
            self.reject_rows(
                self.observed(snap),
                {"status": "Reported", "application": APP, "build_id": BUILD},
                {
                    "status": "Invalid components",
                    "application": APP,
                    "build_id": BUILD,
                    "bootloader": None,
                },
            )

    def test_bootloader_uses_canonical_unsigned_32_bit_components(self):
        baseline = self.observed(sample("Sub8 PRO"))
        self.reject_rows(
            baseline,
            {"bootloader": "4294967296.1.2"},
            {"bootloader": "1.9999999999.2"},
            {"bootloader": "1.2.03"},
        )
        upper = self.observed(sample("Sub8 PRO", components="#0 0.4294967295.4294967295"))
        self.assertEqual(upper["slots"][0]["bootloader"], "0.4294967295.4294967295")

    def test_invalid_encoding_nesting_duplicates_size_and_recovery(self):
        doc = self.observed()
        raw = self.path.read_bytes()
        self.assertEqual(MAX_BYTES, 65536)
        limit = raw.ljust(MAX_BYTES)
        self.path.write_bytes(limit)
        self.assertEqual(load_report(self.path), doc)
        for data in (
            limit + b" ",
            raw.decode().encode("utf-16"),
            raw + b"\xff",
            raw.replace(b'"slot": 1', b'"slot": 1, "slot": 1'),
            raw.replace(b'"replay": false', b'"replay": false, "replay": false'),
            raw.replace(b'"age_seconds": 0', b'"age_seconds": NaN'),
            b"[" * 30000 + b"]" * 30000,
            b'{"PRIVATE":',
        ):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError) as caught:
                load_report(self.path)
            self.assertNotIn("PRIVATE", str(caught.exception))
        self.path.unlink()
        with self.assertRaises(OSError) as caught:
            load_report(self.path)
        self.assertNotIn("PRIVATE", str(caught.exception))
        single = Inventory(1)
        single.finish(single.begin(0), sample("Sub8 PRO"))
        self.assertEqual(len(self.roundtrip(single)["slots"]), 1)
