"""Offscreen metering, with synthetic arrays standing in for every source."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.meterui import MeterTab
from adamcontroller.theme import STYLE


class MeterViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tab = MeterTab()
        self.addCleanup(self.tab.close)
        self.tab.setStyleSheet(STYLE)
        self.tab.resize(900, 510)
        self.tone = np.sin(np.arange(48_000) * np.pi / 24) * 0.1

    def test_demo_gain_check_and_reset(self):
        tab = self.tab
        tab.reset_source(48_000, "demo", True)
        tab.show()
        tab.feed(self.tone * 0.01)
        self.assertIn("DEMO", tab.units.text())
        self.assertFalse(tab.apply.isEnabled())
        self.assertFalse(tab.load.isEnabled())
        self.assertFalse(tab.saved["Noise"][0].isEnabled())
        tab.feed(self.tone)
        tab.saved["A"][0].click()
        self.assertFalse(tab.saved["B"][0].isEnabled())
        tab.feed(self.tone * 10 ** (-0.5 / 20))
        tab.saved["B"][0].click()
        self.assertIn("-0.50 dB", tab.delta.text())
        self.assertIn("+0.00 dB", tab.margin.text())
        self.assertFalse(tab.grab().isNull())
        tab.target.setCurrentIndex(1)
        self.assertIn("-1.00 dB", tab.margin.text())
        tab.mode.setCurrentIndex(1)
        self.assertFalse(tab.grab().isNull())
        tab.weight.setCurrentText("C")
        self.assertFalse(tab.captures)
        self.assertEqual(tab.meter.count, 0)
        tab.feed([1])
        self.assertIn("CLIP", tab.clip.text())
        tab.stop()
        tab.feed(self.tone)
        self.assertFalse(tab.saved["A"][0].isEnabled())
        self.assertEqual(tab.stats[0].text(), "—")

    def test_noise_margin_is_relative_to_measured_baseline(self):
        tab = self.tab
        tab.reset_source(48_000, "mic", False)
        for key, scale in (("Noise", 0.01), ("A", 1), ("B", 10 ** (-0.5 / 20))):
            tab.feed(self.tone * scale)
            tab.saved[key][0].click()
        self.assertIn("39.5 dB", tab.margin.text())

    def test_reference_is_specific_to_a_real_input_path(self):
        tab = self.tab
        for other in ((48_000, "second", False), (44_100, "first", False), (48_000, "first", True)):
            tab.reset_source(48_000, "first", False)
            self.assertIn("dBFS", tab.units.text())
            tab.feed(self.tone)
            self.assertFalse(tab.apply.isEnabled())
            QTest.keyClicks(tab.reference, "94")
            tab.apply.click()
            self.assertAlmostEqual(tab.spl_offset, 117.0103, places=4)
            tab.feed(self.tone)
            self.assertIn("dB SPL", tab.units.text())
            self.assertEqual(tab.stats[0].text(), "94.0")
            self.assertEqual(tab.stats[2].text(), "-20.0")
            tab.stop()
            tab.reset_source(48_000, "first", False)
            self.assertIsNotNone(tab.spl_offset)
            tab.reset_source(*other)
            self.assertIsNone(tab.spl_offset)
            self.assertIn("dBFS", tab.units.text())

    def test_curve_change_invalidates_reference_and_disabled_meter_blocks_edits(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "mic.cal"
        path.write_text("100 -2\n10000 -2")
        tab = self.tab
        tab.reset_source(48_000, "first", False)
        tab.feed(self.tone)
        tab.reference.setValue(94)
        tab.apply.click()
        self.assertIsNotNone(tab.spl_offset)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            tab.load.menu().actions()[0].trigger()
        self.assertIsNone(tab.spl_offset)
        self.assertEqual(tuple(tab.correction[1]), (2, 2))
        tab.feed(self.tone)
        self.assertEqual(tab.stats[0].text(), "-21.0")
        tab.setEnabled(False)
        tab.clear.click()
        tab.apply.click()
        self.assertIsNotNone(tab.correction)
        self.assertIsNone(tab.spl_offset)
        tab.setEnabled(True)
        tab.clear.click()
        self.assertIsNone(tab.correction)
