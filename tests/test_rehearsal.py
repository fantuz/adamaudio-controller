"""Synthetic checks against the actual Demo recall and checkpoint path."""

import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller import presets
from adamcontroller.presets import save_preset
from adamcontroller.recovery import journal_path
from adamcontroller.rehearsal import MODELS, Rehearsal, example, rehearse, risks
from adamcontroller.session import Session


class Isolated(unittest.TestCase):
    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.history._default_path",
        ):
            self.enterContext(patch(name, side_effect=AssertionError(name)))


class RehearsalTests(Isolated):
    def test_both_restore_paths_for_each_model(self):
        self.assertEqual(set(MODELS), {"A4V", "A44H", "A7V", "A77H", "A8H"})
        for model in MODELS:
            start, target = example(model)
            for scenario in ("interrupt", "complete"):
                with self.subTest(model=model, scenario=scenario):
                    result = rehearse(start, target, scenario)
                    self.assertTrue(result.outcome.startswith("Restored"), result)
                    self.assertEqual(len(result.checks), 6)
                    for check in result.checks:
                        self.assertEqual(check.actual.sides, check.expected.sides)
                    right = start if scenario == "interrupt" else target
                    self.assertEqual(
                        result.checks[2].actual.sides, (target.sides[0], right.sides[1])
                    )
                    self.assertEqual(result.checks[3].actual.sides, start.sides)
                    self.assertEqual(result.checks[4].actual.sides, result.checks[2].actual.sides)
                    self.assertEqual(result.checks[-1].actual.sides, start.sides)

    def test_restart_opens_distinct_demo_and_discards_temporary_journal(self):
        sessions = []

        def create(*args, **kwargs):
            sessions.append(Session(*args, **kwargs))
            return sessions[-1]

        with patch("adamcontroller.rehearsal.Session", side_effect=create):
            result = rehearse(*example())
        self.assertTrue(result.outcome.startswith("Restored"))
        first, second = sessions
        self.assertIsNot(first, second)
        self.assertFalse(first.clients or second.clients)
        self.assertEqual(first.recovery_dir, second.recovery_dir)
        self.assertFalse(first.recovery_dir.parent.exists())

    def test_a8h_interrupted_recall_and_restore_keep_eight_entries_in_six_commits(self):
        connect = sqlite3.connect
        commands = []

        def traced(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(lambda sql: commands.append(sql.split()[0].upper()))
            return db

        before, target = example("A8H")
        with patch("adamcontroller.history.sqlite3.connect", traced):
            result = rehearse(before, target, "interrupt")
        self.assertTrue(result.outcome.startswith("Restored"), result)
        self.assertEqual(result.checks[-1].actual.sides, before.sides)
        # Each fresh pair commits both baselines together, then records the
        # pre-edit and verified Left panels separately. Right stays untouched.
        pair = ["BEGIN", "INSERT", "INSERT", "COMMIT"]
        panel = ["BEGIN", "INSERT", "COMMIT"]
        writes = [s for s in commands if s in ("BEGIN", "INSERT", "COMMIT", "ROLLBACK")]
        self.assertEqual(writes, (pair + panel + panel) * 2)

    def test_custom_input_and_redacted_evidence(self):
        start, target = example()
        start.sides[1].update(
            input="RCA", mute=True, voicing="Pure", brightness=255, delay=100, rear_leds=0, treble=1
        )
        target.sides[1].update(mute=False, alternate=1, presence=1, desk=-2)
        result = rehearse(
            start.copy("PRIVATE"), target.copy("example.invalid"), "complete", ceiling=-18
        )
        self.assertEqual(result.checks[-1].actual.sides, start.sides)
        self.assertIn("Right unmutes", risks(start, target))
        self.assertIn("Right input changes", risks(start, target))
        text = result.report()
        for private in (
            "PRIVATE",
            "example.invalid",
            "DEMO-L",
            "DEMO-R",
            "serial",
            "path",
            "endpoint",
        ):
            self.assertNotIn(private, text)
        doc = json.loads(text)
        self.assertTrue(doc["simulated"])
        self.assertEqual(doc["ceiling_db"], -9)
        self.assertEqual(doc["checks"][-1]["observed"], doc["baseline"])
        self.assertEqual(doc["checks"][2]["observed"], doc["target"])
        self.assertEqual(doc["target"]["Left"]["Delay"], "1.2 ms")
        self.assertEqual(doc["target"]["Left"]["Ext trim"], "-9.5 dB")
        start.sides[1]["treble"] = 0
        self.assertEqual(text, result.report())

    def test_stale_preview_is_rejected_before_backup_or_apply(self):
        with (
            patch("adamcontroller.presets._apply_side") as apply_side,
            patch("adamcontroller.history.History.record_pair") as baseline,
            patch("adamcontroller.history.History.record") as backup,
        ):
            result = rehearse(*example(), "stale")
        apply_side.assert_not_called()
        baseline.assert_not_called()
        backup.assert_not_called()
        self.assertTrue(result.outcome.startswith("Blocked as expected"))
        self.assertEqual(result.checks[-1].row(), ["Stale preview", "Match", "Front brightness"])

    def test_panel_history_failure_after_baseline_is_a_failed_checkpoint(self):
        # The portable backup and journal exist at this point. Retain their
        # verification evidence without leaking a private storage error.
        with patch("adamcontroller.history.History.record", side_effect=OSError("PRIVATE")) as edit:
            result = rehearse(*example(), "complete")
        edit.assert_called_once()
        self.assertEqual(result.outcome, "Failed · recall checkpoint mismatch")
        self.assertEqual(result.checks[1].stage, "Saved backup")
        self.assertEqual(result.checks[1].actual.sides, result.before.sides)
        self.assertNotIn("PRIVATE", result.report())

    def test_drift_in_untouched_channel_blocks_restoration(self):
        start, target = example()
        start.sides[1]["brightness"] = 255
        with patch("adamcontroller.presets._apply_side", wraps=presets._apply_side) as apply_side:
            result = rehearse(start, target, "drift")
        self.assertEqual(apply_side.call_count, 1)
        self.assertTrue(result.outcome.startswith("Blocked as expected"))
        self.assertEqual(result.checks[-1].row(), ["After restart", "Match", "Front brightness"])
        self.assertEqual(result.checks[-1].actual.sides[1]["brightness"], 254)
        self.assertEqual(
            json.loads(result.report())["checks"][-1]["differences"],
            {"Left": [], "Right": ["Front brightness"]},
        )

    def test_bad_input_rejected_before_session(self):
        start, target = example()
        with patch("adamcontroller.rehearsal.Session") as create:
            for index, change in (
                (0, {"level": None}),
                (1, {"level": 1}),
                (1, {"model": "A4V"}),
                (0, {"delay": -1}),
            ):
                for invalid in (0, 1):
                    args = [start.copy(), target.copy()]
                    args[invalid].sides[index].update(change)
                    with self.assertRaises(ValueError):
                        rehearse(*args)
            with self.assertRaises(ValueError):
                rehearse(start, start.copy())
            with self.assertRaises(ValueError):
                rehearse(start, target, "live")
            with self.assertRaises(ValueError):
                rehearse(start, target, ceiling=True)
            create.assert_not_called()

    def test_refuse_missing_or_mismatched_backup_before_write(self):
        with patch("adamcontroller.presets._apply_side") as apply_side:
            for name in (
                "adamcontroller.presets.save_preset",
                "adamcontroller.recovery.save_journal",
            ):
                with (
                    patch(name, side_effect=OSError("storage failure")),
                    self.assertRaises(OSError),
                ):
                    rehearse(*example())
            with (
                patch("adamcontroller.presets.load_preset", return_value=example()[1]),
                self.assertRaisesRegex(RuntimeError, "stereo backup"),
            ):
                rehearse(*example())
            apply_side.assert_not_called()

    def test_independent_final_readback_catches_single_step_error(self):
        start, target = example()
        original = presets._apply_side

        def corrupt(session, index, before, desired):
            original(session, index, before, desired)
            if index == 1 and desired == start.sides[1]:
                session.clients[1].set_level(desired["level"] + 1)

        with patch("adamcontroller.presets._apply_side", side_effect=corrupt):
            result = rehearse(start, target, "complete")
        self.assertTrue(result.outcome.startswith("Failed"))
        self.assertEqual(result.checks[-1].row(), ["Final readback", "Match", "Ext trim"])

    def test_damaged_on_disk_checkpoint_blocks_restore_after_restart(self):
        def create(*args, **kwargs):
            path = journal_path(kwargs["recovery_dir"], "A7V")
            if path.exists():
                path.write_text("{}")
            return Session(*args, **kwargs)

        with (
            patch("adamcontroller.rehearsal.Session", side_effect=create),
            patch("adamcontroller.presets._apply_side", wraps=presets._apply_side) as apply_side,
        ):
            result = rehearse(*example())
        self.assertEqual(apply_side.call_count, 1)
        self.assertIn("Failed · journal changed at restart", result.outcome)


class RehearsalWidgetTests(Isolated):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.widget = Rehearsal()
        self.addCleanup(self.widget.close)
        self.widget.resize(920, 470)
        self.widget.show()
        self.app.processEvents()

    def run_case(self, scenario, *, success=True):
        w = self.widget
        w.case.setCurrentIndex(w.case.findData(scenario))
        w.run_button.click()
        self.assertFalse(w.run_button.isEnabled())
        self.assertFalse(w.export.isEnabled())
        end = time.monotonic() + 10
        while w.job is not None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(w.job)
        self.assertTrue(w.run_button.isEnabled())
        self.assertEqual(w.export.isEnabled(), success)
        self.assertEqual(w.view.currentIndex(), int(success))

    def test_failed_run_discards_previous_export_and_private_errors(self):
        self.run_case("stale")
        with patch("adamcontroller.history.History.record_pair", side_effect=OSError("PRIVATE")):
            self.run_case("complete", success=False)
        self.assertIsNone(self.widget.result)
        self.assertIn("failed", self.widget.outcome.text())
        self.assertNotIn("PRIVATE", self.widget.outcome.text())

    def test_scenarios_and_export_are_bound_to_current_inputs(self):
        w = self.widget
        self.assertIn("Ext bypasses", w.warning.text())
        self.assertGreater(w.grid.rowCount(), 0)
        self.run_case("interrupt")
        self.assertEqual(w.grid.item(5, 2).text(), "Match")
        w.view.setCurrentIndex(0)
        self.assertEqual(w.grid.item(0, 2).text(), w.grid.item(0, 4).text())
        self.run_case("drift")
        self.assertEqual(w.grid.item(4, 2).text(), "Front brightness")
        path = self.folder / "report.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            w.export.click()
            self.assertEqual(json.loads(path.read_text(encoding="utf8"))["scenario"], "drift")
            path.write_text("keep")
            w.export.click()
            self.assertEqual(path.read_text(), "keep")
        w.ceiling.setCurrentIndex(w.ceiling.findData(-20))
        self.assertIsNone(w.result)
        self.assertFalse(w.export.isEnabled())
        self.assertFalse(w.run_button.isEnabled())
        w.ceiling.setCurrentIndex(w.ceiling.findData(0))
        self.assertTrue(w.run_button.isEnabled())

    def test_file_import_rejects_different_models_and_bad_checksums(self):
        w = self.widget
        path = self.folder / "settings.json"
        start, target = example("A8H")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            save_preset(path, start.copy("Custom start"))
            w.open_start.click()
            self.assertIn("matching model", w.notice.text())
            self.assertEqual(w.before.sides[0]["model"], "A7V")
            w.model.setCurrentText("A8H")
            w.open_start.click()
            self.assertEqual(w.before.name, "Custom start")
            save_preset(path, target.copy("Custom target"))
            w.open_target.click()
            self.assertEqual(w.target.name, "Custom target")
            path.write_text(path.read_text().replace("Custom target", "Corrupt"))
            w.open_target.click()
            self.assertIn("checksum", w.notice.text())
            self.assertEqual(w.target.name, "Custom target")
        self.run_case("complete")
        self.assertTrue(w.outcome.text().startswith("Restored"))
        w.example.click()
        self.assertFalse(w.export.isEnabled())
        self.assertEqual((w.before, w.target), (start, target))
