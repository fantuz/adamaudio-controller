"""Offline checks of profile portability, microphone response and synthetic ambient noise."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from adamcontroller.miclab import (
    FORMAT,
    MicLab,
    Profile,
    _Details,
    example_profile,
    load_library,
    reference_pair,
    save_library,
    simulate_pair,
)
from adamcontroller.presets import _save_json
from adamcontroller.response import corrected_copy


def transfer(curve):
    return 10 ** (curve.db / 20) * np.exp(1j * np.deg2rad(curve.phase))


class ReferenceTests(unittest.TestCase):
    def test_stereo_reference(self):
        left, right = reference_pair()
        self.assertEqual((left.side, right.side), ("Left", "Right"))
        np.testing.assert_array_equal(left.hz, right.hz)
        self.assertLessEqual(np.diff(np.log2(left.hz)).max(), 1 / 12)
        self.assertEqual((left.hz[0], left.hz[-1]), (20, 20000))
        self.assertGreater(np.ptp(left.db), 10)
        self.assertTrue(left.simulated and right.simulated)
        np.testing.assert_allclose(
            transfer(right) / transfer(left),
            10 ** (-1.5 / 20) * np.exp(-2j * np.pi * left.hz * 0.00075),
            atol=1e-10,
            rtol=0,
        )

    def test_noiseless_correction(self):
        for ref, trial in zip(reference_pair(), simulate_pair(), strict=True):
            out = trial.output
            self.assertTrue(out.simulated and out.corrected)
            self.assertEqual((out.side, out.position, out.tag), (ref.side, "Seat", "Ext"))
            self.assertTrue(np.isinf(trial.snr))
            np.testing.assert_allclose(trial.before, 1.5 + 0.7 * np.log2(ref.hz / 1000))
            self.assertLess(np.max(abs(trial.after)), 0.1)
            np.testing.assert_allclose(transfer(out), transfer(ref), atol=1e-10, rtol=0)
            with self.assertRaisesRegex(ValueError, "already"):
                corrected_copy(out, example_profile().correction)

    def test_different_bias_and_wrong_sign(self):
        trial, _ = simulate_pair(bias=2.5, tilt=-0.1)
        np.testing.assert_allclose(trial.after, 1 - 0.8 * np.log2(trial.output.hz / 1000))
        trial, _ = simulate_pair(replace(example_profile(), convention="Correction"))
        np.testing.assert_allclose(trial.after, 2 * trial.before)

    def test_noise_power_and_repeatability(self):
        for snr in (45, 30, 20, 12, 3):
            trials = simulate_pair(snr=snr)
            for ref, trial, repeat, expected in zip(
                reference_pair(), trials, simulate_pair(snr=snr), (snr, snr - 1.5), strict=True
            ):
                clean = transfer(ref)
                noise = transfer(trial.output) - clean
                measured = 10 * np.log10(np.mean(abs(clean) ** 2) / np.mean(abs(noise) ** 2))
                self.assertAlmostEqual(measured, expected, places=8)
                self.assertAlmostEqual(trial.snr, expected, places=8)
                np.testing.assert_array_equal(trial.after, repeat.after)
                np.testing.assert_array_equal(trial.output.phase, repeat.output.phase)
                if expected < 20:
                    with self.assertRaisesRegex(ValueError, "flagged"):
                        trial.output.require_eq_input()
                else:
                    trial.output.require_eq_input()
            self.assertFalse(np.array_equal(trials[0].after, trials[1].after))

    def test_limited_coverage(self):
        clipped = Profile("Test", "0°", "Correction", [100, 10000], [0, 0])
        for trial in simulate_pair(clipped):
            self.assertTrue(np.all((100 <= trial.output.hz) & (trial.output.hz <= 10000)))
            np.testing.assert_array_equal(trial.before, trial.after)
        with self.assertRaises(ValueError):
            simulate_pair(replace(clipped, hz=[51, 51.0001]))

    def test_reject_invalid_trial_settings(self):
        for args in (
            dict(snr=-1),
            dict(snr=True),
            dict(snr=81),
            dict(bias=np.nan),
            dict(bias=-13),
            dict(tilt=4),
            dict(tilt=np.inf),
        ):
            with self.subTest(**args), self.assertRaises(ValueError):
                simulate_pair(**args)


class MicFiles(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "library.json"
        self.source = folder / "private-name.cal"
        self.source.write_text("Serial: SECRET123\n20 1 10\n1000 2 12\n20000 -2 5\n")


class ProfileTests(MicFiles):
    def setUp(self):
        super().setUp()
        self.first = Profile.read(self.source, "Desk", "0°", "Response")
        self.second = replace(self.first, alias="Seat", angle="90°", convention="Correction")

    def test_portable_library(self):
        save_library(self.path, [self.first, self.second], self.second.alias)
        self.source.unlink()
        raw = self.path.read_text()
        self.assertNotIn("private-name", raw)
        self.assertNotIn("SECRET123", raw)
        (a, b), selected = load_library(self.path)
        self.assertEqual(selected, "Seat")
        self.assertEqual(a.record(), self.first.record())
        self.assertEqual(b.record(), self.second.record())
        np.testing.assert_array_equal(a.correction[1], [-1, -2, 2])
        np.testing.assert_array_equal(b.correction[1], [1, 2, -2])

    def test_save_failures_preserve_last_copy(self):
        save_library(self.path, [self.first])
        original = self.path.read_bytes()
        with (
            patch("adamcontroller.presets.os.replace", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            save_library(self.path, [self.second])
        self.assertEqual(original, self.path.read_bytes())
        self.assertIsNone(load_library(self.path)[1])

    def test_reject_bad_profiles(self):
        for fields in (
            dict(alias=" C"),
            dict(alias="D:/file"),
            dict(alias=""),
            dict(angle="bad"),
            dict(convention=""),
            dict(hz=[1, 2, 3]),
            dict(hz=[20, 20, 21]),
            dict(hz=[20, 20000, 500001]),
            dict(db=[0, np.nan, 2]),
            dict(db=[0, 61, 2]),
            dict(db=[True, 0, 1]),
            dict(db=[2, 3]),
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(self.first, **fields)

    def test_collection_limits(self):
        large = replace(self.first, hz=np.geomspace(20, 20000, 60001), db=np.zeros(60001))
        for profiles in (
            [],
            [example_profile()],
            [self.first, replace(self.first, alias="desk")],
            [replace(self.first, alias=str(n)) for n in range(17)],
            [large, replace(large, alias="Large")],
        ):
            with self.assertRaises(ValueError):
                save_library(self.path, profiles)
        self.assertFalse(self.path.exists())

    def test_damaged_library(self):
        save_library(self.path, [self.first])
        raw = self.path.read_text()
        for bad in (
            raw.replace("Desk", "Changed"),
            raw.replace('"schema":', '"schema": 1, "schema":'),
            "{}",
            "[]",
            "not JSON",
            "NaN",
        ):
            self.path.write_text(bad)
            with self.assertRaises(ValueError):
                load_library(self.path)
        self.path.write_text(raw)
        with (
            patch("adamcontroller.miclab.MAX_BYTES", 50),
            self.assertRaisesRegex(ValueError, "12 MiB"),
        ):
            load_library(self.path)

    def test_valid_checksum_still_requires_valid_data(self):
        item = self.first.record()
        valid = dict(format=FORMAT, schema=1, selected="Desk", profiles=[item])
        for update in (
            dict(format="other"),
            dict(schema=True),
            dict(selected="Unknown"),
            dict(path="secret"),
            dict(profiles=[item, item]),
            dict(profiles=[None]),
            dict(profiles=[dict(item, path="private")]),
            dict(profiles=[dict(item, db=[0, 0, False])]),
        ):
            _save_json(self.path, valid | update)
            self.assertIn("sha256", json.loads(self.path.read_text()))
            with self.assertRaises(ValueError):
                load_library(self.path)


class LabTests(MicFiles):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        for module in ("audioio", "audioui"):
            audio = self.enterContext(
                patch(f"adamcontroller.{module}.audio_api", side_effect=AssertionError)
            )
            self.addCleanup(audio.assert_not_called)
        self.w = MicLab()
        self.addCleanup(self.w.close)
        self.w.resize(920, 470)
        self.w.show()
        self.app.processEvents()
        self.sent = []
        self.w.pair_ready.connect(lambda *pair: self.sent.append(pair))

    def import_profile(self):
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.source), "")),
            patch.object(_Details, "exec", return_value=QDialog.Accepted),
        ):
            self.w.add.click()

    def test_explicit_pair_transfer_and_noise_gate(self):
        w = self.w
        self.assertIn("0.00", w.rms.text())
        self.assertIn("SPL", w.quality.text())
        with self.assertRaises(ValueError):
            w.selected_correction()
        w.noise.setCurrentIndex(3)
        self.assertFalse(w.review.isEnabled())
        self.assertIn("below", w.quality.text())
        w.side.setCurrentIndex(1)
        self.assertIn("18.5", w.snr.text())
        w.review.click()
        w.noise.setCurrentIndex(2)
        self.assertTrue(w.review.isEnabled())
        w.bias.setValue(0)
        w.tilt.setValue(0)
        self.assertIn("Error increased", w.quality.text())
        w.reset()
        self.assertFalse(self.sent)
        w.review.click()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([c.side for c in self.sent[0]], ["Left", "Right"])
        self.assertTrue(all(c.corrected and c.simulated for c in self.sent[0]))

    def test_import_edit_switch_and_remove(self):
        w = self.w
        self.import_profile()
        self.assertEqual(w.profile.currentText(), "Mic 1")
        np.testing.assert_array_equal(w.selected_correction()[1], [-1, -2, 2])

        def change(dialog):
            dialog.alias.setText("Front")
            dialog.angle.setCurrentText("90°")
            dialog.sign.setCurrentIndex(1)
            return QDialog.Accepted

        with patch.object(_Details, "exec", change):
            w.edit.click()
        self.assertEqual(w.profile.currentText(), "Front")
        self.assertIn("90°", w.summary.text())
        self.import_profile()
        self.assertEqual(w.profile.count(), 3)
        w.profile.setCurrentIndex(1)
        np.testing.assert_array_equal(w.selected_correction()[1], [1, 2, -2])
        with patch.object(
            QMessageBox, "question", side_effect=[QMessageBox.Cancel, QMessageBox.Yes]
        ):
            w.remove.click()
            self.assertEqual(w.profile.count(), 3)
            w.remove.click()
        self.assertEqual(w.profile.count(), 2)
        self.assertFalse(w.edit.isEnabled())
        self.assertFalse(w.remove.isEnabled())

    def test_library_workflow_replacement_and_failure(self):
        w = self.w
        self.import_profile()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.path), "")):
            w.save.click()
        self.assertFalse(w.dirty)
        self.import_profile()
        self.assertTrue(w.dirty)
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")),
            patch.object(
                QMessageBox, "question", side_effect=[QMessageBox.Cancel, QMessageBox.Yes]
            ),
        ):
            w.open.click()
            self.assertEqual(w.profile.count(), 3)
            w.open.click()
            self.assertEqual(w.profile.count(), 2)
            self.assertEqual(w.profile.currentText(), "Mic 1")
            self.path.write_text("bad")
            w.open.click()
            self.assertIn("Invalid", w.message.text())
            self.assertEqual(w.profile.currentText(), "Mic 1")

    def test_invalid_import_and_insufficient_coverage(self):
        w = self.w
        self.source.write_text("20 1\n20000 invalid\n")
        self.import_profile()
        self.assertEqual(w.profile.count(), 1)
        self.assertFalse(w.save.isEnabled())
        self.source.write_text("51 1\n51.0001 2\n")
        self.import_profile()
        self.assertFalse(w.review.isEnabled())
        self.assertFalse(w.trials)
        self.assertEqual(w.rms.text(), "—")
        w.profile.setCurrentIndex(0)
        self.assertTrue(w.review.isEnabled())
