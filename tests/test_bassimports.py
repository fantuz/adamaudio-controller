"""Separate synthetic REW and Guided evidence from the geometry preview."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QFileDialog, QVBoxLayout, QWidget

from adamcontroller import bass, survey
from adamcontroller.alignment import BAND
from adamcontroller.bassimports import ReferenceBar, SurveyBar
from adamcontroller.response import Curve, rew_text
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_survey import take


def choose(button, path):
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
        button.click()


class BassImports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = QWidget()
        self.addCleanup(dispose_window, self.owner)
        self.owner.setStyleSheet(STYLE)
        stack = QVBoxLayout(self.owner)
        self.changed = Mock()
        self.ref = ReferenceBar(self.owner, self.changed)
        self.survey = SurveyBar(self.owner, self.changed)
        stack.addWidget(self.ref)
        stack.addWidget(self.survey)
        self.single = bass.Layout(subs=(bass.Sub(),))
        self.dual = bass.Layout(subs=(bass.Sub(), bass.Sub(x=3)))
        self.owner.resize(750, 250)
        self.owner.show()
        self.app.processEvents()

    def trace(self, index, source=None, phase=True):
        i = index if source is None else source
        curve = Curve(
            f"Source {i}",
            BAND,
            np.full_like(BAND, 75 - i),
            -0.36 * BAND * (5 - i) if phase else None,
            simulated=True,
        )
        path = self.folder / f"{index}.txt"
        path.write_text(rew_text(curve), encoding="utf-8")
        choose(self.ref.buttons[index], path)
        deadline = time.monotonic() + 10
        while self.ref.job and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(self.ref.job)

    def test_reference_requires_all_sources_and_confirmation(self):
        b = self.ref
        self.assertFalse(any(btn.isEnabled() for btn in b.buttons))
        b.refresh(self.dual)
        choose(b.buttons[0], "")
        self.assertFalse(b.using_rew)
        for i in range(3):
            self.trace(i)
            self.assertTrue(b.using_rew)
            self.assertEqual(b.check.isEnabled(), i == 2)
            with self.assertRaisesRegex(ValueError, "confirm"):
                b.get_response(self.dual)
        b.check.click()
        result = b.get_response(self.dual)
        self.app.processEvents()
        self.assertLessEqual(self.owner.minimumSizeHint().width(), 750)
        self.assertGreaterEqual(b.check.width(), b.check.sizeHint().width())
        np.testing.assert_array_equal(result.hz, BAND)
        self.assertEqual(len(result.subs), 2)
        self.assertIn("Simulated", b.info.text())
        b.refresh(self.single)
        self.assertFalse(b.buttons[2].isEnabled())
        self.assertFalse(b.check.isChecked())
        with self.assertRaisesRegex(ValueError, "Layout changed"):
            b.get_response(self.single)
        b.clear_button.click()
        self.assertFalse(b.using_rew)
        np.testing.assert_array_equal(b.get_response(self.single).hz, bass.FREQUENCIES)
        self.changed.assert_called()

    def test_bad_replacement_does_not_reuse_old_trace_or_geometry(self):
        b = self.ref
        b.refresh(self.single)
        self.trace(0)
        self.trace(1, source=0)
        b.check.click()
        self.assertFalse(b.check.isChecked())
        with self.assertRaisesRegex(ValueError, "identical"):
            b.get_response(self.single)
        self.trace(1)
        b.check.click()
        self.assertIsNotNone(b.traces)
        self.trace(1, phase=False)
        self.assertIsNone(b.traces)
        self.assertFalse(b.check.isEnabled())
        with self.assertRaisesRegex(ValueError, "Import rejected"):
            b.get_response(self.single)

    def test_late_read_does_not_replace_cleared_data(self):
        b = self.ref
        b.refresh(self.single)
        with patch("adamcontroller.bassimports.QThreadPool") as pool:
            choose(b.buttons[0], self.folder / "pending.txt")
            job = b.job
            pool.globalInstance.return_value.start.assert_called_once_with(job)
            b.clear()
            b._loaded(job, None, "late error")
            self.assertFalse(b.using_rew)
            self.assertFalse(b.problem)

    def load_rows(self, rows, name="survey.json"):
        path = self.folder / name
        survey.save(path, rows)
        choose(self.survey.open_button, path)

    def test_guided_selects_one_profile_stage_and_band(self):
        right = dict(side="Right", origin="File", rate=44100, processing="unknown")
        self.load_rows(
            [
                take(-4),
                take(zone=survey.GUIDED[1], levels=[-1 if f == 80 else -2 for f in survey.BANDS]),
                take(-2, "After"),
                take(-5, "After", zone=survey.GUIDED[1]),
                take(-8, **right),
                take(-4, zone=survey.GUIDED[3], **right),
                take(-10, mode="Roaming"),
            ]
        )
        b = self.survey
        self.assertEqual(b.profile.count(), 2)
        self.assertIn("Left · Phone", b.profile.currentText())
        b.refresh(79)
        self.assertEqual(set(b.values), {0, 1})
        self.assertAlmostEqual(b.values[1], 3)
        self.assertIn("80 Hz", b.info.text())
        self.assertIn("Indicative", b.info.text())
        b.refresh(100)
        self.assertAlmostEqual(b.values[1], 2)
        b.stage.setCurrentText("After")
        self.assertAlmostEqual(b.values[1], -3)
        b.profile.setCurrentIndex(1)
        self.assertIn("Right · File · 44.1 kHz", b.profile.currentText())
        self.assertFalse(b.values)
        b.stage.setCurrentText("Before")
        self.assertEqual(set(b.values), {0, 3})
        self.assertAlmostEqual(b.values[3], 4)
        self.app.processEvents()
        self.assertLessEqual(self.owner.minimumSizeHint().width(), 750)
        b.refresh(30)
        self.assertFalse(b.values)
        self.assertIn("unavailable", b.info.text())
        b.clear_button.click()
        self.assertEqual(b.profile.count(), 0)
        self.changed.assert_called()

    def test_withheld_missing_and_rejected_are_not_zeroes(self):
        b = self.survey
        self.load_rows(
            [
                take(-4),
                take(-1, zone=survey.GUIDED[1], snr=10),
                take(-2, side="Right", zone=survey.GUIDED[2]),
            ]
        )
        self.assertEqual(b.values, {0: 0})
        self.assertIn("Withheld", b.info.text())
        b.profile.setCurrentIndex(1)
        self.assertFalse(b.values)
        b.profile.setCurrentIndex(0)
        self.load_rows([take(mode="Roaming")], "roaming.json")
        self.assertFalse(b.values)
        self.assertIn("Import rejected", b.info.text())
        path = self.folder / "corrupt.json"
        path.write_text("{}", encoding="utf-8")
        choose(b.open_button, path)
        self.assertFalse(b.values)
        self.assertIn("Import rejected", b.info.text())
