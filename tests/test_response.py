"""REW interchange and v0.9 room reports without audio devices or network access."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.response import Curve, from_takes, load_curves, rew_text
from adamcontroller.roomreport import Take, csv_report, json_report


class ResponseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def read(self, text, name="test.txt"):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return load_curves(path)

    def test_rew_text_headers_comments_phase_and_locales(self):
        header = (
            "\ufeff* Measurement data saved by REW\n"
            "* Source: C:\\private\\do-not-open.wav\n"
            "* Measurement: Studio left\n"
            "* Freq (Hz)  SPL (dB)  Phase (degrees)\n"
        )
        for data in (
            "20.5 65.01 -3.5  sample notes\n 21 67 0\n",
            "20.5, 65.01, -3.5, comment\n21, 67, 0\n",
            "20.5,65.01,-3.5\n21,67,0\n",
            "20,5\t65,01\t-3,5\n21,0\t67,0\t0\n",
            "20,5 65,01 -3,5\n21 67 0\n",
            "20,5 ; 65,01 ; -3,5\n21;67;0\n",
            "2.05e1   6.501e1 -3.5e0  # note\n21 67 0\n",
            '"20.5","65.01","-3.5"\n"21","67","0"\n',
        ):
            with self.subTest(data=data):
                [curve] = self.read(header + data, "left.frd")
                self.assertEqual(curve.name, "Studio left")
                np.testing.assert_allclose(curve.hz, [20.5, 21])
                np.testing.assert_allclose(curve.db, [65.01, 67])
                np.testing.assert_allclose(curve.phase, [-3.5, 0])
                self.assertFalse(curve.simulated)

    def test_sparse_targets_and_rew_minimum(self):
        for text in (
            "Hz,dB\n20,2.5\n20000,-2.5\n",
            '"Frequency","Level"\n20, 2.5, first point\n20000, -2.5\n',
            "# A custom tilt\n20\t2.5\n20000\t-2.5\n",
            "20;2,5\n20000;-2,5\n",
        ):
            [target] = self.read(text, "tilt.csv")
            self.assertEqual(target.name, "tilt")
            self.assertIsNone(target.phase)
            np.testing.assert_allclose(target.db, [2.5, -2.5])
            with self.assertRaisesRegex(ValueError, "five"):
                rew_text(target)

    def test_rew_round_trip_preserves_flags_and_phase(self):
        curve = Curve(
            "A7V · studio",
            np.geomspace(20, 20000, 241),
            np.linspace(-9.0, 3.0, 241),
            np.linspace(-180.0, 180.0, 241),
            "Left",
            "Seat",
            "Pure",
            True,
            ("Possible clipping.",),
            True,
        )
        for item in (curve, replace(curve, phase=None)):
            text = rew_text(item)
            self.assertIn("Relative", text)
            self.assertIn("Simulated", text)
            data = [row.split("\t") for row in text.splitlines() if not row.startswith("*")]
            self.assertEqual(len(data), len(item.hz))
            self.assertTrue(all(len(row) == (2 if item.phase is None else 3) for row in data))
            [loaded] = self.read(text, "import.dat")
            for field in ("name", "position", "side", "tag", "corrected", "warnings", "simulated"):
                self.assertEqual(getattr(loaded, field), getattr(item, field))
            for field in ("hz", "db", "phase"):
                np.testing.assert_array_equal(getattr(loaded, field), getattr(item, field))

    def test_live_json_and_csv_share_all_measurements_and_power_means(self):
        m = analyze(simulate())
        left = Take("Seat", "Pure", -36.0, True, m)
        back = replace(
            left, position="20 cm back", reading=replace(m, response_db=m.response_db + 3)
        )
        flagged = replace(left, reading=replace(m, side="Right", warnings=("Check clipping.",)))
        takes = [left, back, flagged]
        live = from_takes(iter(takes), True)
        self.assertEqual(len(live), 4)
        self.assertEqual(live[-1].position, "Average")
        self.assertIsNone(live[-1].phase)
        self.assertEqual(live[2].warnings, flagged.reading.warnings)
        self.assertEqual(from_takes([], False), [])
        for report, filename in ((json_report, "room.json"), (csv_report, "room.csv")):
            curves = self.read(report(takes, True), filename)
            self.assertEqual(len(curves), len(live))
            for original, curve in zip(live, curves):
                self.assertTrue(curve.simulated)
                self.assertTrue(curve.corrected)
                self.assertEqual(bool(curve.warnings), bool(original.warnings))
                self.assertEqual(curve.name, original.name)
                np.testing.assert_array_equal(curve.hz, original.hz)
                np.testing.assert_array_equal(curve.db, original.db)
                np.testing.assert_array_equal(curve.phase, original.phase)
            if filename.endswith("json"):
                self.assertEqual(curves[2].warnings, live[2].warnings)

    def test_reject_inconsistent_non_numeric_or_non_frequency_files(self):
        for data in (
            "20 50\n",
            "20 0 1\n30 1\n",
            "20 1\n20 2\n",
            "2 3\n1 4\n",
            "0 1\n30 1\n",
            "20 nan\n30 2\n",
            "NaN 10\n20 1\n30 2\n",
            "20 -1 inf\n30 2 3\n",
            "20 2\n30 -1e999\n",
            "20 1 2 3\n30 4 5 6\n",
            "* Freq(Hz) Z(Ohms) Phase(degrees)\n20 3 0\n30 4 0\n",
            "20 1\n30 bad\n40 3\n",
            '* ADAM Controller: {"path":"x"}\n20 3\n40 2\n',
            "* Distortion data saved by REW\n20 1 0\n30 2 1\n",
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.read(data)
        for suffix in ("mdat", "zma"):
            with self.assertRaises(ValueError):
                self.read("20 3\n40 2\n", "unsupported." + suffix)

    def test_corrupt_native_metadata_and_size_limits(self):
        report = {
            "format": "adamaudio-controller/room",
            "schema": 1,
            "simulated": False,
            "measurements": [
                dict(
                    side="Left",
                    tag="UNR",
                    position="Seat",
                    corrected=True,
                    frequency_hz=[20, 100],
                    response_db=[1, -2],
                    warnings=[],
                )
            ],
        }
        for invalid in (
            {"schema": True},
            {"simulated": "False"},
            {"format": "other"},
            {"measurements": []},
            {"measurements": [{}]},
            {"averages": [None]},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.read(json.dumps(report | invalid), "native.json")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.read('{"schema":1,"schema":1}', "native.json")
        columns = csv_report([], False)
        with self.assertRaises(ValueError) as error:
            self.read(
                columns + "False,UNR,Seat,Left,private-path,-36,False,ok,20,2,0\n", "room.csv"
            )
        self.assertNotIn("private-path", str(error.exception))
        with patch("adamcontroller.response._MAX_BYTES", 4), self.assertRaises(ValueError):
            self.read("20 1\n30 2\n")
        with patch("adamcontroller.response._MAX_POINTS", 2), self.assertRaises(ValueError):
            self.read("20 1\n30 2\n40 1\n")
        with self.assertRaises(ValueError):
            load_curves(self.folder)
        with self.assertRaises(ValueError):
            load_curves(self.folder / "absent.txt")

    def test_curve_owns_data_and_validates_shapes_and_labels(self):
        hz = np.array([20.0, 40.0])
        curve = Curve("Example", hz, [-2, 1])
        hz[:] = 0
        self.assertEqual(curve.hz[0], 20)
        self.assertFalse(curve.db.flags.writeable)
        for invalid in (
            dict(name="Injected\n10 10"),
            dict(side="Bad"),
            dict(warnings="warning"),
            dict(corrected="false"),
            dict(phase=[1, 2, 3]),
            dict(hz=[[1], [2]]),
            dict(db=[True, 1]),
            dict(db=[float("inf"), 2]),
            dict(db=[1, 2, 3]),
            dict(hz=[20, 20]),
            dict(db=["1", "2"]),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replace(curve, **invalid)
