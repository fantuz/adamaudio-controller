"""CLI regression tests against generated files, with audio and network disabled."""

import json
import math
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from adamcontroller.cli import main


class AnalysisCliTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(tmp)
        self.file = self.folder / "PRIVATE-room.json"
        self.rew = self.folder / "PRIVATE-response.txt"
        self.hz = [20 * 2 ** (n / 12) for n in range(120)]
        self.db = [75 + 7 * math.exp(-((math.log2(hz / 100) / 0.3) ** 2)) for hz in self.hz]
        self.rew.write_text(
            "* Frequency (Hz) SPL (dB) Phase (degrees)\n"
            + "".join(f"{hz} {db} 0\n" for hz, db in zip(self.hz, self.db)),
            encoding="utf-8",
        )
        self.room()

    def room(self, simulated=False):
        items = []
        for side, change, warnings in (
            ("Left", 0, []),
            ("Right", 2, []),
            ("Both", 1, []),
            ("Left", 0, ["Check clipping"]),
        ):
            items.append(
                dict(
                    position="Seat" if not warnings else "Front",
                    tag="UNR",
                    side=side,
                    corrected=True,
                    frequency_hz=self.hz,
                    response_db=[db + change for db in self.db],
                    warnings=warnings,
                )
            )
        report = {
            "format": "adamaudio-controller/room",
            "schema": 1,
            "simulated": simulated,
            "measurements": items,
        }
        self.file.write_text(json.dumps(report), encoding="utf-8")

    def invoke(self, *argv, expected=0):
        out, err = StringIO(), StringIO()
        with (
            patch("socket.socket", side_effect=AssertionError("Unexpected network access")),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            status = main([str(arg) for arg in argv])
        self.assertEqual(status, expected, err.getvalue())
        result, error = out.getvalue(), err.getvalue()
        for secret in ("PRIVATE", str(self.folder), "Traceback"):
            self.assertNotIn(secret, result + error)
        if expected:
            self.assertFalse(result)
            self.assertTrue(error)
            return error
        self.assertFalse(error)
        return result

    def test_list_curves_and_private_labels(self):
        rows = json.loads(self.invoke("curves", self.file, "--json"))
        self.assertEqual([r["index"] for r in rows], [1, 2, 3, 4])
        self.assertEqual(rows[2]["side"], "Both")
        self.assertEqual(rows[3]["warnings"], ["Check clipping"])
        self.assertTrue(rows[0]["corrected"])
        self.assertIn("Check clipping", self.invoke("curves", self.file))
        (row,) = json.loads(self.invoke("curves", self.rew, "--json"))
        self.assertEqual(row["points"], len(self.hz))
        self.assertTrue(row["phase"])
        doc = json.loads(self.file.read_text())
        doc["measurements"][0]["tag"] = "C:\\PRIVATE\\mic"
        doc["measurements"][0]["warnings"] = ["/PRIVATE/rooms"]
        self.file.write_text(json.dumps(doc))
        self.invoke("curves", self.file)
        self.invoke("curves", self.file, "--json")

    def test_plan_text_json_and_export(self):
        self.assertIn("prediction", self.invoke("plan", self.rew))
        plan = json.loads(
            self.invoke(
                "plan",
                self.file,
                "--index",
                2,
                "--target",
                "gentle-tilt",
                "--max-cut",
                3.5,
                "--max-filters",
                1,
                "--json",
            )
        )
        self.assertEqual(plan["curve"]["side"], "Right")
        self.assertEqual(plan["target"], "Gentle tilt")
        self.assertFalse(plan["simulated"])
        self.assertTrue(plan["prediction"])
        self.assertEqual(len(plan["filters"]), 1)
        self.assertTrue(-3.5 <= plan["filters"][0]["gain_db"] < 0)
        self.assertLess(plan["rms_after_db"], plan["rms_before_db"])
        self.assertEqual(len(plan["predicted_db"]), len(plan["frequency_hz"]))
        eq = self.invoke("plan", self.rew, "--eq-text")
        self.assertTrue(eq.startswith("Filter 1: ON PK Fc "))
        self.assertIn(" Hz Gain -", eq)

    def test_room_csv_target_propagates_simulation_and_quality(self):
        target = self.folder / "PRIVATE-target.csv"
        data = (
            "simulated,tag,position,side,rate_hz,sweep_dbfs,corrected,quality,"
            "frequency_hz,response_db,phase_deg\n"
            + "".join(
                f"True,UNR,Seat,Right,48000,-36,False,ok,{freq},0,0\n"
                for freq in (20, 40, 500, 2000, 20000)
            )
        )
        target.write_text(data, encoding="utf-8")
        args = ("plan", self.rew, "--custom-target", target)
        self.assertTrue(json.loads(self.invoke(*args, "--json"))["simulated"])
        self.invoke(*args, "--eq-text", expected=2)
        self.invoke(*args, "--eq-text", "--allow", expected=2)
        self.assertIn("SIMULATED", self.invoke(*args, "--eq-text", "--allow-simulation"))
        target.write_text(data.replace(",Right,", ",Both,"), encoding="utf-8")
        self.assertIn("Both", self.invoke(*args, "--json", expected=2))
        target.write_text(data.replace(",ok,", ",check,"), encoding="utf-8")
        self.invoke(*args, "--eq-text", "--allow-simulation", expected=2)

    def test_custom_target_requires_single_curve_covering_range(self):
        target = self.folder / "PRIVATE-target.txt"
        target.write_text("20 3\n80 3\n250 0\n1000 0\n20000 0\n")
        plan = json.loads(self.invoke("plan", self.rew, "--custom-target", target, "--json"))
        self.assertEqual(plan["target"], "Custom")
        self.invoke("plan", self.file, "--custom-target", self.file, expected=2)
        target.write_text("80 0\n500 0\n")
        self.invoke("plan", self.file, "--custom-target", target, expected=2)
        target.write_text("20 0\n500 0\n3000 0\n")
        self.invoke("plan", target, "--eq-text", expected=2)

    def test_simulation_acknowledgement_and_quality_gates(self):
        self.room(simulated=True)
        self.assertIn("SIMULATED", self.invoke("curves", self.file))
        self.assertIn("SIMULATED", self.invoke("plan", self.file))
        self.assertTrue(json.loads(self.invoke("plan", self.file, "--json"))["simulated"])
        self.assertIn("--allow-simulation", self.invoke("plan", self.file, "--eq-text", expected=2))
        eq = self.invoke("plan", self.file, "--eq-text", "--allow-simulation")
        self.assertTrue(eq.startswith("# SIMULATED"))
        for index in (3, 4):
            self.invoke("plan", self.file, "--index", index, "--json", expected=2)
            self.invoke(
                "plan", self.file, "--index", index, "--eq-text", "--allow-simulation", expected=2
            )

    def test_compare_index_selection_matching_and_warnings(self):
        self.room(simulated=True)
        args = (
            "compare-response",
            self.file,
            self.file,
            "--before-index",
            2,
            "--after-index",
            1,
            "--low",
            80,
            "--high",
            250,
        )
        raw = json.loads(self.invoke(*args, "--json"))
        self.assertTrue(raw["simulated"])
        self.assertFalse(raw["matched"])
        self.assertAlmostEqual(raw["peak_db"], 2)
        self.assertAlmostEqual(raw["delta_db"][0], -2)
        self.assertEqual(raw["frequency_hz"][0], 80)
        self.assertEqual(raw["frequency_hz"][-1], 250)
        matched = json.loads(self.invoke(*args, "--match", "--json"))
        self.assertAlmostEqual(matched["offset_db"], 2)
        self.assertAlmostEqual(matched["rms_db"], 0)
        self.assertTrue(matched["matched"])
        view = self.invoke("compare-response", self.file, self.file, "--before-index", 4)
        self.assertIn("Check clipping", view)
        self.assertIn("SIMULATED", view)

    def test_compare_shows_mic_correction_warnings(self):
        for a, b in ((self.file, self.rew), (self.rew, self.file)):
            args = ("compare-response", a, b)
            self.assertIn("Mixed mic correction", self.invoke(*args))
            self.assertIn(
                "Mixed mic correction", json.loads(self.invoke(*args, "--json"))["warnings"][0]
            )
        self.assertIn("Both corrected", self.invoke("compare-response", self.file, self.file))
        self.assertEqual(
            json.loads(self.invoke("compare-response", self.rew, self.rew, "--json"))["warnings"],
            [],
        )

    def test_compare_requires_consistent_simulation_flags(self):
        self.room(simulated=True)
        for before, after in ((self.file, self.rew), (self.rew, self.file)):
            error = self.invoke("compare-response", before, after, "--json", expected=2)
            self.assertIn("simulated", error)
        self.room(simulated=False)
        result = json.loads(self.invoke("compare-response", self.rew, self.file, "--json"))
        self.assertFalse(result["simulated"])
        self.assertIsInstance(result["rms_db"], float)
        self.assertTrue(all(isinstance(v, float) for v in result["delta_db"]))

    def test_input_errors_do_not_print_partial_data_or_paths(self):
        for bad in (
            ("--index", "0"),
            ("--index", "5"),
            ("--low", "19"),
            ("--high", "20001"),
            ("--low", "500"),
            ("--max-cut", "nan"),
            ("--max-cut", 0.9),
            ("--max-cut", 7),
            ("--max-filters", 0),
            ("--max-filters", 7),
            ("--max-filters", 2.5),
            ("--target", "unknown"),
            ("--allow-simulation",),
            ("--eq-text", "--json"),
            ("--target", "Flat", "--custom-target", self.rew),
        ):
            with self.subTest(options=bad):
                self.invoke("plan", self.file, *bad, expected=2)
        self.invoke("compare-response", self.file, self.rew, "--high", "inf", expected=2)
        self.invoke("compare-response", self.file, self.rew, "--after-index", 2, expected=2)
        self.invoke("curves", self.folder / "PRIVATE-missing.txt", expected=2)
        self.rew.write_text("500 NaN\n200 2\n")
        self.invoke("curves", self.rew, "--json", expected=2)

    def test_imports_are_lazy_and_qt_free(self):
        # Fresh interpreter so the GUI test suite cannot mask eager imports.
        subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from adamcontroller.cli import main
assert 'numpy' not in sys.modules
assert main(['plan', '--help']) == 0
assert main(['balance', '--help']) == 0
assert 'numpy' not in sys.modules
assert main(['plan', sys.argv[1]]) == 0
assert main(['balance', '--example-after', '--json']) == 0
assert 'PySide6' not in sys.modules
""",
                str(self.rew),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
