"""Independent LR4 transfer functions and offline import, ranking and export."""

import json
import os
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.response import Curve
from adamcontroller.subfit import BAND, STEP_MS, SubFit, example, search


class SubFitTests(unittest.TestCase):
    def setUp(self):
        self.main, self.sub = example()

    def test_known_error_recovery(self):
        result = search(self.main, self.sub, shared_reference=True)
        best = result.choices[0]
        self.assertEqual(
            (best.hz, best.inverted, best.leg, best.relative_ms), (80, True, "Sub", 3.5)
        )
        self.assertLess(best.score, 1e-10)
        np.testing.assert_allclose(best.db, 0, atol=1e-10)
        self.assertGreater(result.before.score, 1.28)
        self.assertEqual(len(result.choices), 16)
        self.assertEqual(
            {(c.hz, c.inverted) for c in result.choices},
            {(hz, inv) for hz in range(50, 121, 10) for inv in [False, True]},
        )
        scores = [c.score for c in result.choices]
        self.assertEqual(scores, sorted(scores))

    def test_against_complex_analog_filters(self):
        result = search(self.main, self.sub, shared_reference=True)
        for c in (result.before, *result.choices):
            with self.subTest(candidate=c.record()):
                s = 1j * BAND / c.hz
                low = 1 / (1 + np.sqrt(2) * s + s**2) ** 2
                high = low * s**4
                a = high * 10 ** (self.main.db / 20) * np.exp(1j * np.deg2rad(self.main.phase))
                b = low * 10 ** (self.sub.db / 20) * np.exp(1j * np.deg2rad(self.sub.phase))
                b *= -1 if c.inverted else 1
                tau = abs(c.relative_ms) / 1000
                if c.leg == "Main":
                    a *= np.exp(-2j * np.pi * BAND * tau)
                else:
                    b *= np.exp(-2j * np.pi * BAND * tau)
                db = 20 * np.log10(abs(a + b))
                loss = 20 * np.log10(abs(a) + abs(b)) - db
                np.testing.assert_allclose(c.db, db, rtol=0, atol=1e-9)
                self.assertAlmostEqual(c.loss, np.sqrt(np.mean(loss**2)), places=9)
                self.assertAlmostEqual(c.ripple, np.std(db), places=9)

    def test_subsample_timing_and_wrapped_phase(self):
        # Use a second frequency grid, known shared latency and both signs of timing error.
        hz = np.arange(25, 166, 2)
        ratio = (hz / 90) ** 4
        main = Curve("Main", hz, 78 + 20 * np.log10(1 - 0.4 / (1 + ratio)), (-0.36 * hz * 11) % 360)
        for delay, flip in [(-4.8, True), (-2.1, False), (0, False), (2.09, True), (6.3, False)]:
            with self.subTest(delay=delay, flip=flip):
                phase = (-0.36 * hz * (11 - delay) + 180 * flip) % 360
                sub = Curve("Sub", hz, 78 + 20 * np.log10(1 + 0.4 * ratio / (1 + ratio)), phase)
                best = search(main, sub, shared_reference=True).choices[0]
                self.assertEqual((best.hz, best.inverted), (90, flip))
                self.assertAlmostEqual(best.relative_ms, delay, delta=STEP_MS)

    def test_only_permitted_leg_and_reference(self):
        for allowed, excluded in [("Main only", "Sub"), ("Sub only", "Main")]:
            result = search(self.main, self.sub, shared_reference=True, allowed_delay=allowed)
            self.assertNotIn(excluded, [c.leg for c in result.choices])
        for ref in [None, False, 1, "yes"]:
            with self.assertRaisesRegex(ValueError, "Confirm"):
                search(self.main, self.sub, shared_reference=ref)
        with self.assertRaisesRegex(ValueError, "output"):
            search(self.main, self.sub, shared_reference=True, allowed_delay="Both")

    def test_reject_unsuitable_sources(self):
        wrong = [
            self.main,
            replace(self.sub, phase=None),
            replace(self.sub, side="Left"),
            replace(self.sub, warnings=("clipped",)),
            replace(self.sub, corrected=True),
            replace(self.sub, simulated=False),
            replace(self.sub, db=self.sub.db + 60),
            replace(self.sub, hz=BAND + 1),
            replace(self.sub, hz=BAND - 1),
            replace(self.sub, phase=self.sub.phase + 1e7),
            replace(self.sub, phase=np.arange(len(BAND)) * 179),
            Curve("Coarse", [30, 160], [60, 60], [0, 0], simulated=True),
        ]
        for i, sub in enumerate(wrong):
            with self.subTest(i=i), self.assertRaises(ValueError):
                search(self.main, sub, shared_reference=True)

    def test_report_excludes_labels_and_stale_selections(self):
        result = search(replace(self.main, name="private"), self.sub, shared_reference=True)
        choice = result.choices[-1]
        report = result.report(choice)
        self.assertEqual(report["selected"], choice.record())
        np.testing.assert_equal(report["predicted_db"], choice.db)
        self.assertTrue(report["simulated"] and report["prediction_only"])
        self.assertNotIn("private", json.dumps(report, allow_nan=False))
        with self.assertRaises(ValueError):
            result.report(replace(choice, hz=41))


class SubFitUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.w = SubFit()
        self.addCleanup(self.w.close)
        self.w.resize(920, 470)
        self.w.show()
        self.app.processEvents()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def load(self, button, name, trace):
        path = self.root / name
        columns = [trace.hz, trace.db]
        if trace.phase is not None:
            columns.append(trace.phase)
        np.savetxt(path, np.column_stack(columns))
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            button.click()
        deadline = time.monotonic() + 5
        while self.w.job is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(self.w.job)

    def test_demo_and_new_import_clear_stale_state(self):
        w = self.w
        self.assertEqual(w.grid.rowCount(), 16)
        self.assertIn("3.50 ms", w.title.text())
        self.assertFalse(w.grab().isNull())
        w.output.setCurrentText("Main only")
        self.assertFalse(any(c.leg == "Sub" for c in w.result.choices))
        w.demo.click()
        self.assertEqual(w.output.currentText(), "Either")
        main, sub = example()
        self.load(w.main, "main.txt", main)
        self.assertFalse(w.check.isChecked())
        self.assertFalse(w.save.isEnabled())
        self.assertEqual(w.grid.rowCount(), 0)
        self.load(w.sub, "bad.txt", replace(sub, phase=None))
        self.assertIn("Import rejected", w.notice.text())
        self.assertIsNone(w.result)
        self.load(w.sub, "sub.txt", sub)
        self.assertIn("Confirm", w.title.text())
        w.check.click()
        self.assertTrue(w.save.isEnabled())
        self.assertIn("3.50 ms", w.title.text())
        self.assertFalse(w.result.simulated)
        self.load(w.sub, "another.txt", main)
        self.assertFalse(w.check.isChecked())
        w.check.click()
        self.assertIn("identical", w.title.text())
        self.assertFalse(w.save.isEnabled())

    def test_export_selected_row_and_no_overwrite(self):
        w = self.w
        path = self.root / "prediction.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            w.grid.setCurrentCell(5, 0)
            choice = w.result.choices[5]
            self.assertIn(f"{choice.score:.2f} dB", w.title.text())
            w.save.click()
            first = path.read_bytes()
            self.assertEqual(json.loads(first)["selected"], choice.record())
            w.grid.setCurrentCell(0, 0)
            w.save.click()
            self.assertIn("new filename", w.notice.text())
            self.assertEqual(path.read_bytes(), first)
