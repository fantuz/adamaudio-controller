"""Profile selection, standard actuator reads and offline package comparisons."""

import json
import tempfile
import unittest
from pathlib import Path
from struct import error, pack
from unittest.mock import patch

from adamcontroller.actuators import decode_setting, setting_method
from adamcontroller.explorer import inspect_monitor
from adamcontroller.models import profile_for
from adamcontroller.reports import compare_reports
from adamcontroller.sample import SubSample, _class, _text
from adamcontroller.updates import firmware_check


def fields(model):
    return {"Manufacturer": "ADAM Audio", "Model": model, "Name": "A7V"}


class Fixture(SubSample):
    ip = "192.0.2.20"
    port = 49494

    def __init__(self, model="A8H", maker="ADAM Audio"):
        self.model = model
        self.maker = maker
        self.calls = []

    def _call(self, ono, level, index):
        self.calls.append((ono, level, index))
        if (ono, level, index) == (1, 3, 6):
            return 1, _text(self.maker) + _text(self.model) + _text("Rev A")
        if (ono, level, index) == (1, 3, 4):
            return 1, _text("A7V")
        return super()._call(ono, level, index)


class ModelTests(unittest.TestCase):
    def test_tcp_never_inherits_vendor_queries_even_if_model_is_a7v(self):
        device = Fixture("A7V")
        device.transport = "tcp"
        report = inspect_monitor(device)
        self.assertEqual(report.export()["support"], "Read-only AES70 preview")
        self.assertFalse(report.a7v_controls)
        self.assertFalse(any(ono > 504 for ono, _, _ in device.calls))
        self.assertEqual(report.firmware_check["comparison"], "unknown")

    def test_specific_aliases_only(self):
        for name, expected in [
            ("A8H L", "A8H"),
            ("A8H-Right", "A8H"),
            ("a8hr", "A8H"),
            ("SUB 8 PRO", "Sub8 PRO"),
            ("Sub10Pro", "Sub10 PRO"),
        ]:
            self.assertEqual(profile_for(fields(name)).model, expected)
        for model in ("Sub8", "Sub10", "Sub10 MK2", "A7V studio", "not A7V", "S3H", ""):
            device = Fixture(model)
            s = inspect_monitor(device)
            self.assertIsNone(s.profile)
            self.assertEqual({q[0] for q in device.calls}, {1})
            self.assertEqual(s.firmware_check, {})
        for maker in ("Other", "", "Simulation"):
            device = Fixture("A7V", maker)
            self.assertIsNone(inspect_monitor(device).profile)
            self.assertEqual({q[0] for q in device.calls}, {1})

    def test_exact_advertised_classes_only_even_when_numbers_match_a7v(self):
        class Device(Fixture):
            def _call(self, ono, level, index):
                if (ono, level, index) == (100, 3, 6):
                    return 1, pack("!HI", 1, 0x03030079) + _class("1.1.1.4.99") + pack("!I", 100)
                if ono == 0x03030079:
                    if (level, index) != (1, 5):
                        raise AssertionError("Unverified switch getter")
                    return 1, _text("Front LED Brightness")
                return super()._call(ono, level, index)

        s = inspect_monitor(Device("Sub10 PRO"))
        self.assertFalse(s.objects[0].setting)
        self.assertNotIn("Front brightness", s.fields)

    def test_standard_controls_and_diff(self):
        s = inspect_monitor(Fixture())
        self.assertEqual(
            [node.setting for node in s.objects],
            ["-6.5 dB (range -24 to 6)", "Non-inverted", "0.003 s (range 0 to 0.02)", "Unmuted"],
        )
        old = s.export()
        s.objects[0].setting = "-3 dB"
        changes = [r for r in compare_reports(old, s.export()) if r["status"] == "Changed"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["field"], "0x000001F5 OcaGain")
        self.assertNotIn("Example gain", str(old))

    def test_scalar_classes_and_rejected_values(self):
        for i, fmt in enumerate("BbhiqBHIQfd", 1):
            cid = f"1.1.1.1.{i}"
            self.assertEqual(setting_method(cid), (5, 1))
            self.assertEqual(
                decode_setting(cid, 1, pack("!" + fmt, 1)), "True" if i == 1 else "1 raw"
            )
        self.assertIsNone(setting_method("1.1.1.1.12"))
        self.assertEqual(decode_setting("1.1.1.4", 1, pack("!H", 5)), "5 raw")
        for cid, count, data in [
            ("1.1.1.2", 1, b"\x05"),
            ("1.1.1.4", 1, b"\x01"),
            ("1.1.1.4", 3, pack("!HHH", 11, 0, 10)),
            ("1.1.1.1.1", 1, b"\x02"),
            ("1.1.1.5", 1, pack("!f", float("inf"))),
            ("1.1.1.5", 2, bytes(8)),
        ]:
            with self.subTest(cid=cid), self.assertRaises((ValueError, error)):
                decode_setting(cid, count, data)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "index.json"
        self.enterContext(patch("adamcontroller.updates._index_path", return_value=self.path))
        self.path.write_text(json.dumps({"aseries": "0x12bec6c0", "subpro": "1.0.4"}))

    def check(self, model, firmware_id=None):
        f = fields(model)
        f["Firmware components"] = "#0  1.0.3, #1  1.0.3"
        if firmware_id:
            f["Firmware ID"] = firmware_id
        return firmware_check(profile_for(f), f)

    def test_older_matching_newer_and_absent_application(self):
        for build, expected in [
            ("0x09CC9701", "older"),
            ("0x12BEC6C0", "match"),
            ("0x15A49780", "newer"),
            (None, "unknown"),
        ]:
            info = self.check("A7V", build)
            self.assertEqual(info["comparison"], expected)
            self.assertEqual(info["package"], "0x12BEC6C0")
            self.assertIn("Local", info["source"])
            self.assertNotIn(str(self.path), str(info))

    def test_components_and_non_a7v_models_never_imply_current_firmware(self):
        for model in ("A4V", "Sub8 PRO", "Sub10 PRO"):
            info = self.check(model, "0x12BEC6C0")
            self.assertEqual(info["comparison"], "unknown")
            self.assertEqual(info["package"], "0x12BEC6C0" if model == "A4V" else "1.0.4")
            self.assertIn("Global Settings", info["instructions"])

    def test_missing_invalid_or_oversized_index_uses_dated_reference(self):
        self.path.unlink()
        self.assertIn("reference", self.check("A7V")["source"])
        for raw in (
            b"[1]",
            b"\xff",
            b"{}",
            b'{"aseries":"0x00000000","subpro":"bad"}',
            b" " * 8192 + b'{"subpro":"1.0.5"}',
        ):
            self.path.write_bytes(raw)
            for model in ("A7V", "Sub8 PRO"):
                self.assertIn("reference", self.check(model)["source"])
