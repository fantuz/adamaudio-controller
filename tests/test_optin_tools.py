"""Exercise file-only desktop tools with Demo disabled, without any hardware."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from adamcontroller import audit, presets
from adamcontroller.auditui import AuditDialog
from adamcontroller.calibration import Calibration
from adamcontroller.healthui import HealthDialog
from adamcontroller.miclab import Profile
from adamcontroller.multiequi import MultiEQDialog
from adamcontroller.placement import Plan
from adamcontroller.project import Settings
from adamcontroller.response import Curve
from adamcontroller.stepcheck import Cycle, Series, csv_text
from adamcontroller.stepui import StepReview
from adamcontroller.stereoreview import Pair
from adamcontroller.workbench import Workbench
from tests.qt_helpers import dispose_window


def curve(side, position="Seat"):
    hz = np.geomspace(20, 20000, 721)
    db = 4 * np.exp(-0.5 * (np.log2(hz / 80) / 0.2) ** 2)
    return Curve(side, hz, db, side=side, position=position, tag="Pure")


class OptInToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = QWidget()
        self.owner.demo_enabled = False
        self.addCleanup(dispose_window, self.owner)
        self.guard("audioio.audio_api", "audioui.audio_api", "audioio.pink_demo", "roomui.simulate")

    def guard(self, *targets):
        for target in targets:
            guard = self.enterContext(
                patch("adamcontroller." + target, side_effect=AssertionError(target))
            )
            self.addCleanup(guard.assert_not_called)

    def test_health_and_audits_wait_for_files(self):
        vendor, pair = audit.profile_example()
        path = self.root / "pair.json"
        presets.save_preset(path, pair)
        self.guard(
            "audit.profile_example",
            "audit.firmware_example",
            "healthui.profile_example",
            "healthui.firmware_example",
        )
        health = HealthDialog(self.owner)
        self.assertIsNone(health.report)
        self.assertTrue(health.example.isHidden())
        self.assertFalse(health.save.isEnabled())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            health.open_pair.click()
        self.assertIsNotNone(health.report)
        self.assertTrue(health.save.isEnabled())
        self.assertTrue(health.compare.isEnabled())
        nested = QWidget(self.owner)
        nested.owner = self.owner
        snapshot = HealthDialog(nested, pair)
        self.assertTrue(snapshot.example.isHidden())
        self.assertIsNotNone(snapshot.report)

        dialog = AuditDialog(self.owner)
        for page in (dialog.profiles, dialog.firmware):
            self.assertTrue(page.example.isHidden())
            self.assertEqual(page.sources, [None, None])
            self.assertFalse(page.save.isEnabled())
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch("adamcontroller.vendor.load", return_value=vendor),
        ):
            dialog.profiles.first.click()
            self.assertFalse(dialog.profiles.save.isEnabled())
            dialog.profiles.second.click()
        self.assertTrue(dialog.profiles.save.isEnabled())
        self.assertFalse(dialog.profiles.report.simulated)

    def test_workbench_imports_without_trials(self):
        self.guard(
            "miclab.example_profile",
            "miclab.simulate_pair",
            "workbench.reference",
            "workbench.room_example",
            "workbench.Rehearsal",
            "subfit.example",
        )
        w = Workbench(self.owner)
        self.assertEqual(w.tabs.count(), 3)
        self.assertIsNone(w.rehearsal)
        self.assertFalse(w.mic.trials)
        self.assertFalse(w.mic.profiles)
        self.assertIsNone(w.stereo.report)
        self.assertFalse(w.stereo.json.isEnabled())
        self.assertTrue(w.stereo.room.isHidden())
        self.assertEqual(w.sub.curves, [None, None])
        self.assertFalse(w.sub.save.isEnabled())
        self.assertTrue(w.sub.main.isEnabled())
        profile = Profile("Desk", "0°", "Correction", [20, 20000], [0, -1])
        w.mic._set_profiles([profile], profile.alias, dirty=False)
        self.assertTrue(w.mic.save.isEnabled())
        self.assertFalse(w.mic.trials)
        w.stereo.loaded(Pair(curve("Left"), curve("Right")), "")
        self.assertTrue(w.stereo.json.isEnabled())
        self.assertTrue(w.stereo.pin.isEnabled())
        w.stereo.mic.click()
        self.assertTrue(w.stereo.pair.left.corrected)

    def test_analysis_waits_for_an_explicit_input_and_handles_device_loss(self):
        self.guard("studioui.example", "multiequi.example", "stepui.simulate")
        w = Calibration(self.owner)
        audio = w.audio
        self.assertFalse(audio.simulated)
        self.assertFalse(audio.start.isEnabled())
        self.assertFalse(w.room.measure.isEnabled())
        self.assertTrue(w.room.session.isEnabled())
        self.assertFalse(w.room.files.recoveries[1].isVisible())
        self.assertTrue(w.studio.example_button.isHidden())
        self.assertIsNone(w.placement.map.plan)
        self.assertFalse(w.placement.save.isEnabled())
        w.placement.set_plan(Plan(width=4.2, length=5.1, height=2.7))
        self.assertTrue(w.placement.save.isEnabled())
        self.assertIsNone(w.meter.source)
        with patch.object(audio.stream, "start") as start:
            audio.begin()
            mic = Mock()
            mic.description.return_value = "Offline fixture"
            mic.id.return_value = b"fixture"
            audio._load_devices([mic], [])
            self.assertFalse(audio.start.isEnabled())
            audio.mic.setCurrentIndex(1)
            self.assertTrue(audio.start.isEnabled())
            self.assertTrue(w.room.measure.isEnabled())
            audio._lost_route()
            audio.begin()
            self.assertFalse(audio.start.isEnabled())
            self.assertFalse(w.room.measure.isEnabled())
            start.assert_not_called()

        steps = StepReview(w.meter)
        self.assertIsNone(steps.series)
        self.assertFalse(steps.save.isEnabled())
        self.assertTrue(steps.example.isHidden())
        path = self.root / "cycles.csv"
        series = Series(-0.5, (Cycle(-30, -30.5, -30),) * 4, "file")
        path.write_bytes(csv_text(series).encode("utf-8"))
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            steps.open_file.click()
        self.assertTrue(steps.save.isEnabled())

        empty = MultiEQDialog(w.studio, [], Settings())
        self.assertEqual(empty.source.count(), 0)
        self.assertFalse(empty.save.isEnabled())
        curves = [curve("Left"), curve("Left", "Side")]
        project = MultiEQDialog(w.studio, curves, Settings())
        self.assertEqual(project.source.count(), 1)
        self.assertTrue(project.save.isEnabled(), project.warning.text())
