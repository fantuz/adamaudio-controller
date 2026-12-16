"""File-only model, privacy and partial-observation checks using synthetic data."""

import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from adamcontroller import audit, backup, presets
from adamcontroller.backplate import demo_defaults
from adamcontroller.explorer import inspect_monitor
from adamcontroller.sample import Sample, SubSample
from adamcontroller.session import VirtualSpeaker


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError("No network")))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "input.json"
        self.report = self.root / "report.json"

    def snapshot(self, model="A7V", private=True):
        speaker = Sample(VirtualSpeaker("PRIVATE-42", -12, model))
        return inspect_monitor(speaker, simulated=True).export(private=private)

    def export(self, report):
        report.save(self.report)
        raw = self.report.read_bytes()
        doc = json.loads(raw)
        digest = doc.pop("sha256")
        expected = json.dumps(doc, sort_keys=True, separators=(",", ":"))
        self.assertEqual(hashlib.sha256(expected.encode()).hexdigest(), digest)
        for text in (
            "PRIVATE",
            "192.0.2.4",
            "DEMO-L",
            "DEMO-R",
            "endpoint",
            "response_hex",
            "serialNumber",
        ):
            self.assertNotIn(text.encode(), raw)
        self.assertEqual(doc["format"], "adamaudio-controller/audit")
        self.assertEqual(len(doc["rows"]), len(report.rows))
        with self.assertRaises(FileExistsError):
            report.save(self.report)
        self.assertEqual(self.report.read_bytes(), raw)
        return doc

    def test_profile_by_position_through_validated_stereo_file(self):
        layout, preset = audit.profile_example()
        presets.save_preset(self.path, preset.copy("PRIVATE scene"))
        profile = audit.load_controller(self.path)
        report = audit.compare_profiles(layout, profile, "Flat")
        self.assertIn("2/2", report.summary)
        self.assertEqual(
            [(row.group, row.result) for row in report.rows if row.item == "Delay"],
            [("Left", "-0.4 ms"), ("Right", "Same")],
        )
        self.assertEqual(
            [row.result for row in report.rows if row.item == "Gain / Ext trim"],
            ["Reference only"] * 2,
        )
        self.assertEqual(self.export(report)["kind"], "profiles")
        other = audit.compare_profiles(layout, profile, "Manual")
        self.assertEqual([r.result for r in other.rows if r.item == "Delay"], ["Same", "-0.3 ms"])
        with self.assertRaises(ValueError):
            audit.compare_profiles(layout, profile, "SoundID")

    def test_panel_backup_exact_model_missing_position_unavailable_delay(self):
        layout, _ = audit.profile_example()
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H"):
            with self.subTest(model=model):
                backup.save_backup(
                    self.path, dict(demo_defaults(), delay=8), mode="Pure", model=model
                )
                panel = audit.load_controller(self.path)
                self.assertEqual(panel.model, model)
                report = audit.compare_profiles(layout, panel, "Manual", "Right")
                if model == "A7V":
                    self.assertEqual(
                        next(r.result for r in report.rows if r.item == "Delay"), "+0.5 ms"
                    )
                else:
                    self.assertEqual(len(report.rows), 1)
                    self.assertEqual(report.rows[0].result, "Model mismatch")
        layout.devices.pop("Right")
        layout.devices["Left"].profiles.clear()
        _, preset = audit.profile_example()
        rows = audit.compare_profiles(layout, preset, "Manual").rows
        self.assertTrue(any(r.result == "Position missing" for r in rows))
        self.assertTrue(any(r.item == "Delay" and r.result == "Unavailable" for r in rows))
        self.assertFalse(any(r.group == "Right" and r.item == "Delay" for r in rows))

    def test_strict_json_controller_checksums_and_size(self):
        for bad in ('{"a":1,"a":2}', "[]", '{"key":NaN}', "[" * 3000, " " * 16385):
            self.path.write_text(bad)
            with self.assertRaises(ValueError):
                audit.load_controller(self.path)
        _, preset = audit.profile_example()
        for save in (
            lambda: presets.save_preset(self.path, preset),
            lambda: backup.save_backup(self.path, demo_defaults()),
        ):
            save()
            doc = json.loads(self.path.read_bytes())
            doc["sha256"] = "x" * 64
            self.path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "checksum"):
                audit.load_controller(self.path)

    def test_firmware_id_date_validation_bootloader_and_build_change(self):
        before, after = audit.firmware_example()
        report = audit.compare_firmware(before, after)
        self.assertIn("later build", report.summary)
        self.assertIn("2 settings changed", report.summary)
        self.assertEqual(next(r.result for r in report.rows if r.item == "Bootloader #0"), "Same")
        self.assertTrue(
            any(r.group == "Capabilities" and r.result == "After only" for r in report.rows)
        )
        self.assertIn("Identity unverified", report.context)
        for key, value in (
            ("Firmware ID", "0x12BEC6C0"),
            ("Application firmware", "2022-01-02 12:40:20"),
            ("Firmware components", "#0 0.1.1, #0 1.2.3"),
            ("Ext trim", "10.0 dB"),
            ("Input", "PRIVATE"),
            ("Voicing", "Unknown"),
            ("OCA version", "1 PRIVATE"),
        ):
            doc = self.snapshot()
            doc["fields"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.evidence(doc)

    def test_serial_order_model_and_source_guards(self):
        src = audit.evidence(self.snapshot())
        self.assertNotIn("PRIVATE", repr(src))
        for other in (
            replace(src, serial="PRIVATE-43"),
            replace(src, model="A4V"),
            replace(src, simulated=False),
            replace(src, captured=src.captured.replace(year=2020)),
        ):
            with self.subTest(other=other), self.assertRaises(ValueError) as exc:
                audit.compare_firmware(src, other)
            self.assertNotIn("PRIVATE", str(exc.exception))
        clone = replace(src, serial="")
        self.assertIn("Identity unverified", audit.compare_firmware(src, clone).context)
        self.assertIn("Serials match", audit.compare_firmware(src, src).context)
        self.assertIn(
            "Transports differ", audit.compare_firmware(src, replace(src, transport="tcp")).context
        )

    def test_private_import_and_output_are_bounded_and_redacted(self):
        raw = self.snapshot()
        raw.update(
            endpoint="192.0.2.4", notices=["PRIVATE detail"], firmware_check={"source": "PRIVATE"}
        )
        raw["objects"][0]["role"] = "PRIVATE"
        raw["requests"][0].update(response_hex="PRIVATE", detail="PRIVATE", getter="PRIVATE")
        raw["fields"].update(Name="PRIVATE", **{"Device revision": "PRIVATE"})
        self.path.write_bytes(json.dumps(raw).encode("utf-16"))
        before = audit.load_evidence(self.path)
        changed = deepcopy(raw)
        changed["requests"][0]["result"] = "Timeout"
        changed["fields"]["Voicing"] = "Pure"
        changed["raw_limits"]["Ext trim"] = [-120, 24]
        changed["objects"].pop()
        changed["objects"].reverse()
        report = audit.compare_firmware(before, audit.evidence(changed))
        self.assertIn("Partial snapshot", report.context)
        self.assertIn("1 setting changed", report.summary)
        self.assertTrue(
            any(r.item == "Ext trim limits" and r.result == "After only" for r in report.rows)
        )
        self.assertTrue(any(r.group == "Reads" and r.after == "Timeout" for r in report.rows))
        self.assertTrue(
            any(r.group == "Capabilities" and r.result == "Before only" for r in report.rows)
        )
        self.assertTrue(self.export(report)["simulated"])

    def test_subwoofer_and_non_a7v_no_inferred_firmware_or_settings_change_on_range(self):
        doc = inspect_monitor(SubSample(), simulated=True).export()
        a = audit.evidence(doc)
        gain = next(node for node in doc["objects"] if node["ono"] == 501)
        self.assertIn("range", gain["setting"])
        gain["setting"] = "-6.5 dB (range -20 to 6)"
        report = audit.compare_firmware(a, audit.evidence(doc))
        self.assertIn("application unconfirmed", report.summary)
        self.assertFalse(any(r.group == "Settings" and r.result == "Changed" for r in report.rows))
        self.assertTrue(
            any(r.group == "Capabilities" and r.result == "Changed" for r in report.rows)
        )
        for model in ("A4V", "A44H", "A77H", "A8H"):
            current = audit.evidence(self.snapshot(model, False))
            self.assertFalse(current.serial)
            self.assertEqual(current.model, model)
            self.assertNotIn(("Firmware", "Build ID"), current.values)

    def test_sub_pro_filter_fields_are_independent_and_strict(self):
        for model in ("Sub8 PRO", "Sub10 PRO"):
            doc = inspect_monitor(SubSample(model), simulated=True).export()
            original = audit.evidence(doc)
            obj = next(node for node in doc["objects"] if node["ono"] == 505)
            obj["setting"] = obj["setting"].replace("Low-pass", "High-pass")
            result = audit.compare_firmware(original, audit.evidence(doc))
            changes = [r.item for r in result.rows if r.result == "Changed"]
            self.assertEqual(changes, ["0x000001F9 Passband"])
            obj["setting"] = "PRIVATE"
            with self.assertRaises(ValueError):
                audit.evidence(doc)

    def test_reject_bad_snapshots_without_exposing_content(self):
        for bad in ('{"a":"PRIVATE","a":0}', "[]", '{"key":Infinity}', " " * ((8 << 20) + 1)):
            self.path.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError) as exc:
                audit.load_evidence(self.path)
            self.assertNotIn("PRIVATE", str(exc.exception))
        for name, value in (
            ("started", "PRIVATE"),
            ("fields", None),
            ("objects", {}),
            ("redacted", 1),
            ("requests", [{}]),
            ("raw_limits", {"Delay": [1, "PRIVATE"]}),
        ):
            raw = self.snapshot()
            raw[name] = value
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit.evidence(raw)
