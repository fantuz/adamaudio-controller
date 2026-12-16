"""Published GetReading wire layouts, with no equipment required."""

import unittest
from struct import pack

from adamcontroller.sensors import decode_reading, reading_method


class SensorTests(unittest.TestCase):
    def test_only_exact_sensor_classes(self):
        for cls in ("", "1.1.2", "1.1.2.1", "1.1.2.2.1.7", "1.1.1.2", "1.1.2.12", None):
            with self.subTest(cls=cls):
                self.assertIsNone(reading_method(cls))
                with self.assertRaises(ValueError):
                    decode_reading(cls, 1, b"\x01")

    def test_level_sensor_inheritance_and_gain(self):
        # 5.1 on OcaAudioLevelSensor retrieves its law, not its reading.
        for cls in ("1.1.2.2", "1.1.2.2.1", "1.1.2.10"):
            with self.subTest(cls=cls):
                self.assertEqual(reading_method(cls), (4, 1))
                raw = bytes.fromhex("c1440000 c2f00000 00000000")
                self.assertEqual(decode_reading(cls, 3, raw), "-12.25 dB (range -120 to 0 dB)")

    def test_physical_units(self):
        for idx, unit in ((3, "s"), (4, "Hz"), (5, "°C"), (7, "V"), (8, "A")):
            with self.subTest(idx=idx):
                cls = f"1.1.2.{idx}"
                self.assertEqual(reading_method(cls), (4, 1))
                result = decode_reading(cls, 3, pack("!3f", 21.5, 0, 99))
                self.assertEqual(result, f"21.5 {unit} (range 0 to 99 {unit})")

    def test_basic_numeric_sensor_formats(self):
        for idx, code in enumerate("bhiqBHIQfd", start=2):
            with self.subTest(code=code):
                cls = f"1.1.2.1.{idx}"
                self.assertEqual(reading_method(cls), (5, 1))
                value = -7 if code.islower() else 7
                raw = pack("!3" + code, value, min(value, 0), 10)
                self.assertEqual(
                    decode_reading(cls, 3, raw), f"{value} (range {min(value, 0)} to 10)"
                )
        raw = pack("!3Q", 2**64 - 2, 0, 2**64 - 1)
        self.assertTrue(decode_reading("1.1.2.1.9", 3, raw).startswith("18446744073709551614 "))

    def test_power_and_factor(self):
        cls = "1.1.2.11"
        self.assertEqual(reading_method(cls), (4, 1))
        self.assertEqual(
            decode_reading(cls, 4, pack("!4f", 42, 0.75, 0, 90)),
            "42 W (range 0 to 90 W) · power factor 0.75",
        )
        with self.assertRaises(ValueError):
            decode_reading(cls, 4, pack("!4f", 42, 1.5, 0, 90))

    def test_boolean(self):
        cls = "1.1.2.1.1"
        self.assertEqual(reading_method(cls), (5, 1))
        self.assertEqual(decode_reading(cls, 1, b"\x00"), "False")
        self.assertEqual(decode_reading(cls, 1, b"\x01"), "True")
        for count, data in ((1, b"\x02"), (1, b"\x00\x01"), (True, b"\x01"), (3, b"\x00")):
            with self.assertRaises(ValueError):
                decode_reading(cls, count, data)

    def test_incorrect_reading_size_message(self):
        for cls, size in (("1.1.2.1.1", "1 byte"), ("1.1.2.2", "12 bytes")):
            with (
                self.subTest(cls=cls),
                self.assertRaisesRegex(ValueError, f"^Expected {size} for GetReading$"),
            ):
                decode_reading(cls, 1, b"")

    def test_invalid_numeric_replies(self):
        valid = pack("!3f", 0, -80, 0)
        for count, data in (
            (3, None),
            (3, b""),
            (3, valid[:-1]),
            (3, valid + b"\x00"),
            (1, valid),
            (1, valid[:4]),
            (3, pack("!3f", 0, 1, -1)),
            (3, pack("!3f", 3, 0, 1)),
            (3, pack("!3f", float("nan"), 0, 1)),
            (3, pack("!3f", 1, 0, float("inf"))),
        ):
            with self.subTest(count=count, data=data):
                with self.assertRaises(ValueError):
                    decode_reading("1.1.2.2.1", count, data)
