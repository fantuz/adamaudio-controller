"""Synthetic ADAM Control systems. Never access real profiles or devices."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adamcontroller import vendor


def device(serial):
    return {
        "model": "A7V",
        "serialNumber": serial,
        "firmwareVersion": "2024-10-31 12:27:00",
        "name": "Private device name",
        "socketAddress": {"ip": "192.0.2.1", "port": 49494},
    }


def profile(delay, gain):
    return {
        "delay": {"delay": delay, "min_delay": 0, "max_delay": 10},
        "gain": {"gain": gain, "min_gain": -60, "max_gain": 12},
    }


class VendorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "system-state-internal.json"
        self.positions = {"Right": device("MONITOR-2"), "Left": device("MONITOR-1")}
        self.manual = dict(profile(1.7, -5.5), deviceCalibration={"private": "private filter"})
        self.profiles = {
            "Left": {
                "manual": self.manual,
                "flat": profile(0, 0),
                "soundId": dict(profile(1, 1), encryptedProfile="private calibration"),
            },
            "Right": {"flat": profile(10, 12)},
        }
        selected = {
            "systemType": "stereo-one-sub",
            "calibrationMode": "Flat",
            "devicesByPosition": self.positions,
            "calibrationProfilesByPosition": self.profiles,
        }
        self.data = {
            "selectedSystem": "Studio",
            "systems": {
                "Stale": {"devicesByPosition": {"Right": device("OLD")}},
                "Studio": selected,
            },
        }
        self.doc = {"schemaVersion": 2, "data": self.data}

    def read(self):
        self.path.write_text(json.dumps(self.doc), encoding="utf-8")
        return vendor.load(str(self.path))

    def test_selected_system_requires_exact_serial(self):
        layout = self.read()
        self.assertEqual(
            (layout.name, layout.layout, layout.mode), ("Studio", "stereo-one-sub", "Flat")
        )
        left = layout.match("MONITOR-1")
        self.assertEqual(left.position, "Left")
        self.assertEqual(left.firmware, "2024-10-31 12:27:00")
        self.assertIs(layout.match("MONITOR-2"), layout.devices["Right"])
        for wrong in ("OLD", "monitor-1", "MONITOR-1 ", "", "192.0.2.1", "Private device name"):
            self.assertIsNone(layout.match(wrong))
        for private in ("MONITOR-", "192.0.2.1", "Studio", "private"):
            self.assertNotIn(private, repr(layout))

    def test_profile_conversion_and_allowlist(self):
        layout = self.read()
        self.assertEqual(
            layout.devices["Left"].profiles,
            {"Manual": vendor.Profile(17, -5.5), "Flat": vendor.Profile(0, 0)},
        )
        self.assertEqual(layout.devices["Right"].profiles, {"Flat": vendor.Profile(100, 12)})
        self.assertFalse(hasattr(layout.devices["Right"], "socketAddress"))
        self.assertFalse(hasattr(layout.devices["Left"].profiles["Manual"], "deviceCalibration"))

    def test_a_series_models_match_by_model_and_serial(self):
        for raw, expected in (
            ("A4V", "A4V"),
            ("A44H", "A44H"),
            ("A7V", "A7V"),
            ("A77H", "A77H"),
            ("A8H", "A8H"),
            ("A8H-Left", "A8H"),
        ):
            with self.subTest(model=raw):
                self.positions["Left"]["model"] = raw
                layout = self.read()
                left = layout.match("MONITOR-1", expected)
                self.assertIs(left, layout.devices["Left"])
                self.assertIs(left, layout.match("MONITOR-1", raw))
                self.assertEqual(left.model, expected)
                self.assertEqual(left.profiles["Manual"], vendor.Profile(17, -5.5))
                wrong = "A4V" if expected == "A7V" else "A7V"
                self.assertIsNone(layout.match("MONITOR-1", wrong))
                self.assertIsNone(layout.match("monitor-1", expected))
                self.assertEqual(layout.match("MONITOR-2").model, "A7V")

    def test_no_rounding_or_clamping_delays(self):
        for value in (True, -0.1, 10.1, 0.04, 1.23, None, "0.5", []):
            self.manual["delay"]["delay"] = value
            self.assertEqual(
                self.read().devices["Left"].profiles["Manual"], vendor.Profile(None, -5.5)
            )
        self.manual["delay"].update(delay=0.7, max_delay=100)
        self.assertIsNone(self.read().devices["Left"].profiles["Manual"].delay)

    def test_bad_gain_independent_of_delay(self):
        for value in (False, -61, 13, None, "1", {}):
            self.manual["gain"]["gain"] = value
            self.assertEqual(
                self.read().devices["Left"].profiles["Manual"], vendor.Profile(17, None)
            )
        self.manual.clear()
        self.assertNotIn("Manual", self.read().devices["Left"].profiles)

    def test_missing_profile_and_invalid_cached_date_leave_valid_assignment(self):
        self.profiles.clear()
        self.positions["Left"]["firmwareVersion"] = "2024-13-01 00:00:00"
        left = self.read().devices["Left"]
        self.assertEqual(left.firmware, "")
        self.assertEqual(left.profiles, {})

    def test_other_models_and_positions_are_ignored(self):
        self.positions["Centre"] = device("EXTRA")
        self.positions["Left"]["name"] = "A7V"
        for model in ("Sub8 PRO", "Sub10 PRO", "S3H", "A7V studio", None, [], {}):
            self.positions["Left"]["model"] = model
            self.assertEqual(tuple(self.read().devices), ("Right",))
        del self.positions["Right"]
        with self.assertRaises(ValueError):
            self.read()

    def test_invalid_or_ambiguous_serial_rejected(self):
        for serial in (None, 123, "", " ", "MONITOR-2", " padded ", "bad\0key"):
            self.positions["Left"]["serialNumber"] = serial
            with self.assertRaises(ValueError) as exc:
                self.read()
            self.assertNotIn("MONITOR-2", str(exc.exception))

    def test_never_guess_selected_system_or_schema(self):
        for schema in (None, True, "2", 1, 2.0, 3):
            self.doc["schemaVersion"] = schema
            with self.assertRaises(ValueError):
                self.read()
        self.doc["schemaVersion"] = 2
        self.data["selectedSystem"] = "Missing"
        with self.assertRaises(ValueError):
            self.read()

    def test_rejects_damaged_files_without_exposing_their_contents(self):
        for data in (b"\xff", b"[]", b'{"private":1,"private":2}', b'{"private":NaN}', b"[" * 2000):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError) as exc:
                vendor.load(self.path)
            self.assertNotIn("private", str(exc.exception))
        with patch.object(vendor, "_MAX_BYTES", 8), self.assertRaisesRegex(ValueError, "exceeds"):
            self.read()

    def test_no_automatic_fallback_to_older_save_file(self):
        saved = self.path.with_name("system-state-save.json")
        saved.write_text(json.dumps(self.doc), encoding="utf-8")
        original = saved.read_bytes()
        with patch.object(vendor, "default_path", return_value=self.path):
            with self.assertRaises(OSError) as exc:
                vendor.load()
            self.assertNotIn(str(self.path), str(exc.exception))
            self.assertFalse(self.path.exists())
            self.positions.pop("Left")
            self.read()
            self.assertEqual(tuple(vendor.load().devices), ("Right",))
            self.assertIn("Left", vendor.load(saved).devices)
        self.assertEqual(saved.read_bytes(), original)

    def test_platform_defaults(self):
        parent = self.path.parent
        sub = Path("com.adam-audio.adam-control") / "system-configuration" / self.path.name
        with (
            patch.object(vendor.sys, "platform", "win32"),
            patch.dict(os.environ, APPDATA=str(parent)),
        ):
            self.assertEqual(vendor.default_path(), parent / sub)
        with (
            patch.object(vendor.sys, "platform", "darwin"),
            patch.object(Path, "home", return_value=parent),
        ):
            self.assertEqual(vendor.default_path(), parent / "Library/Application Support" / sub)
        with (
            patch.object(vendor.sys, "platform", "linux"),
            patch.dict(os.environ, XDG_CONFIG_HOME=str(parent), XDG_DATA_HOME=str(parent / "data")),
        ):
            self.assertEqual(vendor.default_path(), parent / sub)
            candidate = parent / "data" / sub
            candidate.parent.mkdir(parents=True)
            candidate.touch()
            self.assertEqual(vendor.default_path(), candidate)
