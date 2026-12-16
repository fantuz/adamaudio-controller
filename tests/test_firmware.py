"""Independent A7V startup records and failure paths. No hardware or saved files needed."""

import unittest
from struct import pack
from unittest.mock import patch

from adamcontroller.explorer import inspect_monitor
from adamcontroller.firmware import decode_application
from adamcontroller.protocol import StatusError
from adamcontroller.reports import compare_reports
from adamcontroller.sample import Sample, _text
from adamcontroller.session import VirtualSpeaker

OLD = bytes.fromhex("80000000 00000001 09cc9701 00000004")
NEW = bytes.fromhex("80000000 00000001 12bec6c0 00000004")


class Fixture(Sample):
    ip = "192.0.2.3"
    port = 49494

    def __init__(self, reply, manufacturer="ADAM Audio", model="A7V"):
        super().__init__(VirtualSpeaker("EXAMPLE", -8))
        self.reply = reply
        self.model = model
        self.manufacturer = manufacturer
        self.queries = 0

    def _call(self, ono, level, index, arg=b""):
        if (ono, level, index) == (1, 3, 4):
            return 1, _text("A7V")
        if (ono, level, index) == (1, 3, 6):
            if not self.model:
                raise StatusError(8)
            return 1, _text(self.manufacturer) + _text(self.model) + _text("HW v1.5")
        if (ono, level, index) == (0x03050023, 3, 4):
            self.queries += 1
            if arg != b"\x04":
                raise AssertionError("Unexpected application selector")
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply
        return super()._call(ono, level, index, arg)


class ApplicationFirmwareTests(unittest.TestCase):
    def test_both_recorded_generations(self):
        self.assertEqual(decode_application(4, OLD), ("2022-07-06 09:28:01", "0x09CC9701"))
        self.assertEqual(decode_application(4, NEW), ("2024-10-31 12:27:00", "0x12BEC6C0"))

    def test_unknown_shape_marker_version_and_selector_rejected(self):
        for count, data in [
            (1, NEW),
            (3, NEW),
            (5, NEW),
            (4, b""),
            (4, NEW[:-1]),
            (4, NEW + b"\0"),
            (4, b"\x00" + NEW[1:]),
            (4, NEW[:7] + b"\x02" + NEW[8:]),
            (4, NEW[:-1] + b"\x03"),
        ]:
            with self.subTest(count=count, data=data), self.assertRaises(ValueError):
                decode_application(count, data)

    def test_calendar_validation(self):
        def record(year, month, day, hour=0, minute=0, second=0):
            code = year << 26 | month << 22 | day << 17 | hour << 12 | minute << 6 | second
            return pack("!4I", 0x80000000, 1, code, 4)

        self.assertEqual(
            decode_application(4, record(4, 2, 29, 23, 59, 59))[0], "2024-02-29 23:59:59"
        )
        for fields in [
            (3, 2, 29),
            (4, 13, 1),
            (4, 0, 1),
            (4, 12, 0),
            (4, 11, 31),
            (4, 1, 1, 24),
            (4, 1, 1, 12, 60),
            (4, 1, 1, 12, 59, 60),
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                decode_application(4, record(*fields))

    def test_skip_on_user_assigned_name_only_or_other_model_or_manufacturer(self):
        for manufacturer, model in [("Other", "A7V"), ("ADAM Audio", "A8H"), ("ADAM Audio", "")]:
            with self.subTest(manufacturer=manufacturer, model=model):
                device = Fixture((4, NEW), manufacturer, model)
                report = inspect_monitor(device)
                self.assertEqual(device.queries, 0)
                self.assertNotIn("Application firmware", report.fields)

    def test_query_is_counted_towards_request_budget(self):
        with patch("adamcontroller.explorer.MAX_REQUESTS", 5):
            device = Fixture((4, NEW))
            report = inspect_monitor(device)
            self.assertEqual(device.queries, 0)
            self.assertIn("budget", report.notices[0])

    def test_bad_or_absent_firmware_results_still_allow_other_diagnostics(self):
        for reply, result in [
            (StatusError(11), "Unsupported"),
            (StatusError(17), "Rejected"),
            (TimeoutError(), "Timeout"),
            ((4, NEW[:12]), "Undecoded"),
            ((4, NEW[:8] + bytes(4) + NEW[12:]), "Undecoded"),
        ]:
            with self.subTest(result=result):
                device = Fixture(reply)
                report = inspect_monitor(device)
                self.assertEqual(device.queries, 1)
                self.assertNotIn("Application firmware", report.fields)
                self.assertNotIn("Firmware ID", report.fields)
                self.assertIn("Ext trim", report.fields)
                requests = [r for r in report.requests if r.getter == "Application firmware"]
                self.assertEqual([r.result for r in requests], [result])

    def test_version_change_visible_in_redacted_snapshot_diff(self):
        a, b = [inspect_monitor(Fixture((4, data))).export() for data in (OLD, NEW)]
        changes = {
            r["field"]: (r["before"], r["after"])
            for r in compare_reports(a, b)
            if r["status"] == "Changed"
        }
        self.assertEqual(
            changes,
            {
                "Application firmware": ("2022-07-06 09:28:01", "2024-10-31 12:27:00"),
                "Firmware ID": ("0x09CC9701", "0x12BEC6C0"),
            },
        )
