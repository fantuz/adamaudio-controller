"""Independent byte examples for OCP.1 block and descriptor decoding."""

import unittest
from dataclasses import FrozenInstanceError

from adamcontroller.oca import (
    Member,
    class_name,
    decode_class,
    decode_members,
    decode_model,
    decode_string,
)


class OcaDecoders(unittest.TestCase):
    def test_non_recursive_members(self):
        # Object ID, field count, 16-bit ID fields and class version.
        data = bytes.fromhex(
            "0002 01010002 0005 0001 0001 0001 0001 0002 0001"
            "     0101000B 0004 0001 0001 0001 0004 0003"
        )
        members = decode_members(data, recursive=False, parent=101)
        self.assertEqual(
            members,
            [Member(0x01010002, 101, "1.1.1.1.2", 1), Member(0x0101000B, 101, "1.1.1.4", 3)],
        )
        with self.assertRaises(FrozenInstanceError):
            members[0].ono = 5

    def test_recursive_members(self):
        # Child first: the container can appear later in the response.
        data = bytes.fromhex(
            "0002 0502000B 0005 0001 0001 0002 0002 0001 0003 01000001"
            "     01000001 0003 0001 0001 0003           0001 00000064"
        )
        self.assertEqual(
            decode_members(data, recursive=True),
            [Member(0x0502000B, 0x01000001, "1.1.2.2.1", 3), Member(0x01000001, 100, "1.1.3", 1)],
        )
        for end in range(len(data)):
            with self.subTest(end=end), self.assertRaises(ValueError):
                decode_members(data[:end], recursive=True)

    def test_empty_list(self):
        self.assertEqual(decode_members(b"\0\0", True), [])
        self.assertEqual(decode_members(b"\0\0", False), [])

    def test_members_reject_invalid_numbers_sizes_and_trailing_bytes(self):
        for data in (
            "0001 00000000 0001 0001 0001",
            "0001 00000064 0001 0001 0001",
            "0001 00000065 0001 0001 0001 00000064",
            "0000 00",
            "ffff",
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_members(bytes.fromhex(data), recursive=False)
        with self.assertRaises(ValueError):
            decode_members(bytes.fromhex("0001 00000065 0001 0001 0001 00000000"), True)
        with self.assertRaises(ValueError):
            decode_members(b"\0" * 65536, True)

    def test_unknown_classes_keep_all_numeric_fields(self):
        data = bytes.fromhex("0006 0001 0001 ffff 0010 b0cd 0080 0002")
        class_id, version = decode_class(data)
        self.assertEqual((class_id, version), ("1.1.65535.16.45261.128", 2))
        self.assertEqual(class_name(class_id), "Unknown")
        self.assertEqual(class_name("1.1.2.2.1.999"), "Unknown")

    def test_class_names(self):
        for number, name in {
            "1": "OcaRoot",
            "1.1.3": "OcaBlock",
            "1.1.2.2": "OcaLevelSensor",
            "1.1.2.2.1": "OcaAudioLevelSensor",
            "1.1.2.5": "OcaTemperatureSensor",
            "1.1.1.1.2": "OcaInt8Actuator",
            "1.1.2.1.10": "OcaFloat32Sensor",
            "1.1.1.4": "OcaSwitch",
            "1.1.1.5": "OcaGain",
            "1.3.1": "OcaDeviceManager",
        }.items():
            self.assertEqual(class_name(number), name)

    def test_bad_class(self):
        for data in ("", "0000 0001", "0001 0001 0000", "0001 0001 0001 ff", "ffff 01"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_class(bytes.fromhex(data))

    def test_unicode_counts_are_codepoints(self):
        self.assertEqual(decode_string(b"\0\0"), "")
        self.assertEqual(decode_string(b"\0\4" + "Ä高🔈x".encode()), "Ä高🔈x")
        fields = b"\0\4" + "ÄDÄM".encode() + b"\0\3A7V\0\0"
        self.assertEqual(decode_model(fields), ("ÄDÄM", "A7V", ""))
        with self.assertRaises(ValueError):
            decode_model(fields + b"\0")
        with self.assertRaises(ValueError):
            decode_model(fields[:-1])

    def test_bad_text(self):
        for data in (b"", b"\0\1", b"\0\0a", b"\0\1\xc0\x80", b"\0\1\xf1\x80", b"\xff\xff"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_string(data)
