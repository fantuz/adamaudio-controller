"""Project-only calibration, offline entry points and target binding."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QWidget

from adamcontroller import balance
from adamcontroller.balanceui import BalanceDialog
from adamcontroller.cli import main
from adamcontroller.matchplan import build_balance_plan, validate_plan
from adamcontroller.projects import Project
from adamcontroller.studio import Studio
from adamcontroller.workflow import rehearse
from tests.qt_helpers import dispose_window


class Offline(unittest.TestCase):
    def test_rollback_and_conflicts_every_pair(self):
        s = Studio()
        original = s.document()
        for room in s.rooms:
            for p in room.pairs:
                plan = build_balance_plan(s, p.id, balance.example())
                self.assertEqual((plan.left_db, plan.right_db), (-1.0, 0.0))
                for interrupt in (True, False):
                    report = rehearse(s, plan, interrupt)
                    self.assertTrue(report["cycle"]["restored"])
                    self.assertEqual(s.document(), original)
                with self.assertRaises(ValueError):
                    validate_plan(s, replace(plan, balance_key="0" * 64))
        with self.assertRaises(ValueError):
            build_balance_plan(s, s.groups[0].id, balance.example())

    def call(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(["balance", "--json", *map(str, args)])
        self.assertIn(result, (0, 1, 2))
        return result, stdout.getvalue(), stderr.getvalue()

    def test_export_cli(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "copy.json"
        for ext in ["csv", "json", "html"]:
            output = root / ("review." + ext)
            code, text, err = self.call("--example-after", "--output", output)
            self.assertEqual(code, 0, err)
            self.assertEqual(
                json.loads(text), balance.analyze(balance.example(), balance.example_after())
            )
            payload = output.read_bytes()
            self.assertEqual(self.call("--output", output)[0], 2)
            self.assertEqual(output.read_bytes(), payload)
        self.assertEqual(self.call("--model", "A77H", "--project-out", path)[0], 0)
        p = Project.load(path)
        self.assertEqual((len(p.scenes), p.cues, p.calibrations[0].model), (2, (), "A77H"))
        self.assertEqual(self.call("--project-out", path)[0], 2)

    def test_file_pairs_and_confirmation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        args = []
        for i, sample in enumerate(balance.example()):
            args += ["--pair", sample.seat]
            for curve in (sample.pair.left, sample.pair.right):
                path = root / f"{i}-{curve.side}.txt"
                path.write_text("".join(f"{x:.8f} {y:.3f}\n" for x, y in zip(curve.hz, curve.db)))
                args.append(path)
        self.assertIn("--same-reference", self.call(*args)[2])
        rc, text, err = self.call(*args, "--same-reference")
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(text)["predicted_worst_db"], 0.5)
        self.assertNotIn(str(root), text)
        self.assertEqual(self.call("--after-session", "bad.json")[0], 2)


class ProjectReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.owner = QWidget()
        self.addCleanup(dispose_window, self.owner)
        self.project = p = Project(Studio())
        self.key = p.studio.rooms[0].pairs[0].id
        self.owner.target = QComboBox(self.owner)
        self.owner.target.addItem("First", self.key)
        self.d = BalanceDialog(self.owner, p)
        self.d.show()
        self.app.processEvents()

    def test_controls_history_and_rehearsal(self):
        d, p = self.d, self.project
        initial = p.studio.document()
        d.filter.setCurrentIndex(1)
        self.assertEqual(d.grid.rowCount(), 1)
        d.interrupt.click()
        self.assertFalse(d.apply.isEnabled() or d.attach.isEnabled())
        self.assertEqual(initial, p.studio.document())
        d.simulate.click()
        self.assertTrue(d.apply.isEnabled())
        self.assertEqual(d.events.item(0, 0).text(), "Baseline")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            d.apply.click()
        self.assertEqual(p.calibrations, ())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertEqual(p.calibrations[0].event, "applied")
        self.assertFalse(d.apply.isEnabled())
        self.assertEqual(len(p.scenes), 2)
        d.demo_after.click()
        d.record.click()
        self.assertEqual(p.calibrations[-1].event, "follow-up")
        self.assertEqual(p.calibrations[-1].after_worst_db, 0.4)
        self.assertEqual(len(p.scenes), 2)

    def test_project_target_change_during_confirmation(self):
        d, p = self.d, self.project
        d.rehearse()
        before = p.document()

        def change(*args):
            d.pair.setCurrentIndex(3)
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", side_effect=change):
            d.apply.click()
        self.assertEqual(p.document(), before)
        self.assertIsNone(d.verified)

    def test_measurements_and_stale_pair(self):
        d, p = self.d, self.project
        d.add_samples(balance.example(), True, False)
        d.add_samples(balance.example_after()[:1], False, True)
        d.refresh()
        self.assertFalse(d.simulate.isEnabled())
        d.add_samples(balance.example_after()[1:], False, True)
        d.refresh()
        d.simulate.click()
        p.studio.apply(self.key, "step", -1)
        d.attach.click()
        self.assertFalse(p.scenes or p.calibrations)
        self.assertFalse(d.apply.isEnabled())
        d.drop_after()
        d.simulate.click()
        d.attach.click()
        self.assertEqual(len(p.scenes), 2)
        self.assertEqual(p.calibrations[-1].event, "review")
