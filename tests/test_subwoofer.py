"""Read-only bass management research with synthetic and local TCP devices."""

import json
import unittest
from contextlib import closing
from struct import pack
from unittest.mock import patch

from adamcontroller.explorer import inspect_monitor
from adamcontroller.lab import LabServer
from adamcontroller.reports import compare_reports
from adamcontroller.sample import SubSample, _class, _text
from adamcontroller.tcpreader import TcpReader


def inventory(snapshot):
    return {(r["ono"], r["property"]): r for r in snapshot.subwoofer["rows"]}


class BassTests(unittest.TestCase):
    def test_both_examples_over_loopback_without_writes(self):
        for model, hz, worker, decoded in (
            ("Sub8 PRO", 80, "Enabled", 16),
            ("Sub10 PRO", 90, "Disabled", 15),
        ):
            with self.subTest(model=model), LabServer(model) as lab:
                with closing(TcpReader("127.0.0.1", lab.port)) as reader:
                    snapshot = inspect_monitor(reader)
                self.assertEqual(lab.snapshot()["writes"], 0)
                self.assertEqual(snapshot.transport, "tcp")
                self.assertTrue(snapshot.subwoofer["read_only"])
                self.assertEqual(snapshot.subwoofer["classical_filters"], 2)
                self.assertEqual(snapshot.subwoofer["decoded"], decoded)
                self.assertNotIn("Firmware ID", snapshot.fields)
                rows = inventory(snapshot)
                self.assertEqual(rows[505, "Passband"]["value"], "Low-pass")
                self.assertEqual(rows[506, "Passband"]["value"], "High-pass")
                self.assertTrue(rows[505, "Frequency"]["value"].startswith(f"{hz} Hz"))
                self.assertEqual(rows[506, "Filter worker"]["value"], worker)
                self.assertIn("55 Hz", rows[507, "Frequency"]["value"])
                self.assertIn("2 raw", rows[508, "Switch index"]["value"])
                self.assertEqual(rows[509, "Metadata only"]["result"], "No decoder")
                if model == "Sub10 PRO":
                    self.assertEqual(rows[506, "Shape"]["result"], "Unsupported")
                    self.assertIsNone(rows[506, "Shape"]["value"])
                methods = {
                    n.ono: [r.method for r in snapshot.requests if r.ono == n.ono]
                    for n in snapshot.objects
                }
                self.assertEqual(methods[505], ["1.5", "4.1", "4.3", "4.5", "4.7", "2.1"])
                self.assertEqual(methods[506], methods[505])
                self.assertEqual(methods[507], ["1.5", "4.1"])
                self.assertEqual(methods[509], ["1.5"])

    def test_no_assumptions_from_object_numbers_roles_or_unknown_revisions(self):
        class Device(SubSample):
            def _call(self, ono, level, index):
                if (ono, level, index) == (100, 3, 6):
                    ids = [
                        (9, _class("1.1.1.9", 3)),
                        (505, _class("1.1.1.9.17", 3)),
                        (506, _class("1.1.1.9", 600)),
                        (710, _class("1.1.1.8", 3)),
                    ]
                    return 1, pack("!H", len(ids)) + b"".join(
                        pack("!I", number) + cid + pack("!I", 100) for number, cid in ids
                    )
                if ono in (505, 506, 710) and (level, index) == (1, 5):
                    return 1, _text("High-pass crossover")
                if (ono, level, index) == (710, 4, 1):
                    return 3, pack("!fff", 71, 20, 90)
                if ono in (9, 505, 506, 710):
                    raise AssertionError("Unexpected getter")
                return super()._call(ono, level, index)

        snapshot = inspect_monitor(Device(), simulated=True)
        rows = inventory(snapshot)
        self.assertEqual(len(rows), 3)
        self.assertIn("71 Hz", rows[710, "Frequency"]["value"])
        self.assertNotIn("High-pass", str(snapshot.export()))
        self.assertNotIn("Passband", str(rows))
        self.assertEqual(rows[505, "Metadata only"]["result"], "No decoder")
        self.assertEqual(rows[506, "Metadata only"]["result"], "No decoder")

    def test_malformed_values_do_not_become_settings_or_supplant_other_replies(self):
        class Device(SubSample):
            def _call(self, ono, level, index):
                if (ono, level, index) == (505, *method):
                    return count, payload
                return super()._call(ono, level, index)

        for method, count, payload, key in (
            ((4, 1), 1, pack("!f", 80), "Frequency"),
            ((4, 1), 3, pack("!fff", 81, 20, 80), "Frequency"),
            ((4, 1), 3, pack("!fff", float("nan"), 20, 80), "Frequency"),
            ((4, 1), 3, pack("!fff", 40, 20, float("inf")), "Frequency"),
            ((4, 1), 3, pack("!fff", -10, -20, 80), "Frequency"),
            ((4, 3), 1, b"\x00", "Passband"),
            ((4, 3), 1, b"\x09", "Passband"),
            ((4, 5), 2, b"\x01", "Shape"),
            ((4, 7), 3, pack("!HH", 4, 8), "Order"),
            ((4, 7), 3, pack("!HHH", 1, 2, 8), "Order"),
            ((2, 1), 1, b"\x02", "Filter worker"),
        ):
            with self.subTest(key=key, payload=payload):
                rows = inventory(inspect_monitor(Device(), simulated=True))
                self.assertEqual(rows[505, key]["result"], "Undecoded")
                self.assertIsNone(rows[505, key]["value"])
                self.assertEqual(rows[506, "Passband"]["value"], "High-pass")

    def test_partial_results_survive_budget_and_disconnect(self):
        with patch("adamcontroller.explorer.MAX_REQUESTS", 18):
            s = inspect_monitor(SubSample(), simulated=True)
        self.assertEqual(s.enumeration, "Partial")
        self.assertEqual(len(s.requests), 18)
        self.assertEqual(inventory(s)[505, "Frequency"]["result"], "OK")
        self.assertEqual(inventory(s)[505, "Passband"]["result"], "Not read")
        self.assertIn("80 Hz", s.objects[4].setting)

        class Interrupted(SubSample):
            transport, ip, port = "tcp", "192.0.2.12", 5555

            def _call(self, ono, level, index):
                if (ono, level, index) == (1, 3, 6):
                    return 1, _text("ADAM Audio") + _text(self.model) + _text("Test")
                if (ono, level, index) == (505, 4, 5):
                    raise TimeoutError()
                return super()._call(ono, level, index)

        s = inspect_monitor(Interrupted())
        self.assertEqual(s.enumeration, "Partial")
        self.assertEqual(inventory(s)[505, "Shape"]["result"], "Timeout")
        self.assertEqual(inventory(s)[505, "Order"]["result"], "Not read")
        self.assertIn("Low-pass", s.objects[4].setting)

    def test_property_comparison_redaction_and_backward_compatibility(self):
        class Adjusted(SubSample):
            def _call(self, ono, level, index):
                if (ono, level, index) == (505, 4, 1):
                    return 3, pack("!fff", 95, 40, 160)
                return super()._call(ono, level, index)

        original = inspect_monitor(SubSample(), simulated=True)
        adjusted = inspect_monitor(Adjusted(), simulated=True)
        a = original.export()
        b = adjusted.export(private=True)
        for identifier in ("Example sub filter", "DEMO-SUB", "response_hex"):
            self.assertNotIn(identifier, json.dumps(a))
            self.assertIn(identifier, json.dumps(b))
        changes = [r for r in compare_reports(a, b) if r["status"] != "Same"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["field"], "0x000001F9 OcaFilterClassical · Frequency")
        self.assertIn("95 Hz", changes[0]["after"])
        # Comparison works with the original schema and ignores derived summaries.
        del a["subwoofer"]
        self.assertEqual(compare_reports(a, b), compare_reports(original.export(), b))
        # When a property has no matching request, retain the full setting instead
        # of hiding a change or exposing an untrusted detail from the log.
        for report in (a, b):
            q = next(r for r in report["requests"] if r["ono"] == 505 and r["method"] == "4.1")
            q["detail"] = "private text"
        changes = [r for r in compare_reports(a, b) if r["status"] == "Changed"]
        self.assertEqual(len(changes), 1)
        self.assertIn("95 Hz", changes[0]["after"])
        self.assertNotIn("private text", str(changes))
