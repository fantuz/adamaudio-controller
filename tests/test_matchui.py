"""Offscreen Studio walkthroughs using generated data and temporary files."""

import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.acoustics import analyze, simulate
from adamcontroller.matchplan import reference
from adamcontroller.matchui import MatchDialog
from adamcontroller.projects import Project
from adamcontroller.response import rew_text
from adamcontroller.roomreport import Take
from adamcontroller.roomsession import pack_take, session_bytes
from adamcontroller.stereoreview import BANDS
from adamcontroller.studio import Studio
from adamcontroller.studiorooms import StudioDialog
from adamcontroller.workflow import demo_match


class MatchUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
            "adamcontroller.audioio.audio_api",
            "adamcontroller.midi._open_input",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = StudioDialog(path=self.root / "studio.json")
        self.addCleanup(self.owner.shutdown)
        self.addCleanup(self.owner.close)
        self.owner.show()
        self.studio = self.owner.studio
        self.group = self.studio.groups[0].id
        self.owner.choose(self.group)
        self.original = self.studio.document()
        self.d = MatchDialog(self.owner)
        self.addCleanup(self.d.close)
        self.d.show()
        self.app.processEvents()

    def load(self, button, *paths, answer=QMessageBox.Yes):
        with (
            patch.object(
                QFileDialog, "getOpenFileName", side_effect=[(str(path), "") for path in paths]
            ),
            patch.object(QMessageBox, "question", return_value=answer),
        ):
            button.click()
        deadline = time.monotonic() + 10
        while self.d.job is not None and time.monotonic() < deadline:
            time.sleep(0.01)
            self.app.processEvents()
        self.assertIsNone(self.d.job)
        self.assertTrue(self.d.pair.isEnabled() and self.d.tabs.isEnabled())

    def write(self, button, path):
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            button.click()

    def files(self, gap, position="PRIVATE"):
        example = reference()
        paths = []
        for name, item in (
            ("L", replace(example.left, db=example.right.db + gap)),
            ("R", example.right),
        ):
            path = self.root / f"PRIVATE-{name}-{gap}.txt"
            path.write_text(rew_text(replace(item, position=position)), encoding="utf-8")
            paths.append(path)
        return paths

    def test_studio_entry_stops_services_and_pins_highlighted_pair(self):
        owner = self.owner
        owner.automation.start(0, 0, True)
        owner.lab.start()
        self.assertIsNotNone(owner.automation.gateway)
        self.assertIsNotNone(owner.lab.lab)
        owner.pairs.selectRow(1)
        opened = []

        def inspect(dialog):
            opened.append((dialog.pair.currentData(), owner.automation.gateway, owner.lab.lab))

        with patch.object(MatchDialog, "exec", inspect):
            owner.match.click()
        self.assertEqual(opened, [(self.studio.targets(self.group)[1].id, None, None)])
        self.assertEqual(self.studio.document(), self.original)

    def test_reference_report_and_project_reopen(self):
        d = self.d
        self.assertEqual([field.text() for field in d.readings], ["+1.50 dB", "0.00 dB", "—"])
        self.assertEqual(d.trims.item(0, 3).text(), "−10.5")
        self.assertFalse(d.tabs.isTabEnabled(1))
        self.assertFalse(d.apply.isEnabled() or d.after_pair.isEnabled())
        with patch("socket.socket", side_effect=AssertionError("No listener")):
            d.run.click()
        self.assertEqual(d.report, demo_match())
        self.assertEqual(d.events.rowCount(), 6)
        self.assertEqual(d.tabs.currentIndex(), 1)
        self.assertTrue(d.apply.isEnabled() and d.save.isEnabled())
        report = self.root / "report.json"
        project = self.root / "project.json"
        self.write(d.export, report)
        self.write(d.save, project)
        self.assertEqual(json.loads(report.read_bytes()), d.report)
        self.assertNotIn(self.studio.rooms[0].name, report.read_text(encoding="utf8"))
        reopened = Project.load(project)
        self.assertEqual((reopened.scenes, reopened.cues), ((d.plan.before, d.plan.matched), ()))
        self.assertEqual(reopened.studio.document(), self.original)
        for button, path in ((d.export, report), (d.save, project)):
            path.write_bytes(b"keep")
            self.write(button, path)
            self.assertEqual(path.read_bytes(), b"keep")
            self.assertIn("new filename", d.notice.text())
        self.assertEqual(self.studio.document(), self.original)

    def test_interruption_only_allows_report_and_retry(self):
        d = self.d
        d.run.click()
        d.tabs.setCurrentIndex(0)
        d.interrupt.click()
        self.assertEqual(d.report, demo_match(interrupt=True))
        self.assertEqual(d.events.item(3, 0).text(), "Interrupted")
        self.assertTrue(d.export.isEnabled())
        self.assertFalse(d.save.isEnabled() or d.apply.isEnabled())
        d.transfer()
        self.assertEqual(self.studio.document(), self.original)
        d.tabs.setCurrentIndex(0)
        d.run.click()
        self.assertTrue(d.apply.isEnabled() and d.save.isEnabled())

    def test_group_selection_apply_cancel_commit_and_undo(self):
        d = self.d
        spectator, chosen = self.studio.targets(self.group)
        d.pair.setCurrentIndex(1)
        d.run.click()
        self.assertEqual(d.plan.before.target_id, chosen.id)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            d.apply.click()
        self.assertEqual(self.studio.document(), self.original)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.apply.click()
        self.assertFalse(d.isVisible())
        self.assertEqual(self.owner.pairs.key(), chosen.id)
        self.assertEqual((chosen.left, chosen.right), (-21, -17))
        self.assertEqual((spectator.left, spectator.right), (-18, -17))
        self.assertFalse(spectator.checkpoints)
        self.assertEqual(Studio.load(self.owner.path).document(), self.studio.document())
        self.owner.undo.click()
        self.assertEqual(Studio.load(self.owner.path).document(), self.original)

    def test_target_and_band_switch_clear_prior_report(self):
        d = self.d
        for index, band in enumerate(BANDS):
            d.band.setCurrentIndex(index)
            self.assertEqual(d.plan.band, band)
            self.assertIsNone(d.report)
            d.run.click()
            self.assertEqual(d.report["measurement"]["band_hz"], list(band))
        d.pair.setCurrentIndex(1)
        self.assertEqual(d.tabs.currentIndex(), 0)
        self.assertIsNone(d.report)
        self.assertFalse(d.apply.isEnabled() or d.export.isEnabled())
        d.run.click()
        self.owner.choose(self.studio.rooms[3].id)
        with patch.object(QMessageBox, "question", side_effect=AssertionError("stale target")):
            d.apply.click()
        self.assertIn("target changed", d.notice.text())
        self.assertFalse(d.apply.isEnabled())
        self.assertEqual(self.studio.document(), self.original)

    def test_second_read_after_confirmation_preserves_external_change(self):
        d = self.d
        d.run.click()
        pair = self.studio.pair(d.pair.currentData())

        def change(*args):
            self.studio.apply(pair.id, "step", 1)
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", side_effect=change):
            d.apply.click()
        self.assertIn("stale", d.notice.text())
        self.assertEqual((pair.left, pair.right, len(pair.checkpoints)), (-17, -16, 1))
        self.assertIsNone(d.report)
        self.assertTrue(d.isVisible())

    def test_dim_and_failed_rehearsal_block_transfer(self):
        d = self.d
        self.studio.apply(d.pair.currentData(), "dim", True)
        d.example.click()
        self.assertIn("Dim", d.notice.text())
        self.assertIsNone(d.plan)
        self.assertFalse(d.run.isEnabled() or d.interrupt.isEnabled())
        d.pair.setCurrentIndex(1)
        d.run.click()
        d.tabs.setCurrentIndex(0)
        with patch("adamcontroller.matchui.rehearse", side_effect=ValueError("Drift detected")):
            d.run.click()
        self.assertIn("Drift", d.notice.text())
        self.assertIsNone(d.report)
        self.assertFalse(d.apply.isEnabled() or d.save.isEnabled())

    def test_observed_after_is_distinct_from_prediction_and_rejects_mismatched_position(self):
        d = self.d
        before = self.files(-1.0)
        after = self.files(-0.2)
        self.load(d.open_pair, *before)
        self.assertEqual(d.plan.right_db, -1.0)
        self.assertTrue(d.after_pair.isEnabled())
        self.load(d.after_pair, *after)
        self.assertEqual(d.plan.predicted_db, 0)
        self.assertAlmostEqual(d.plan.actual_db, -0.2)
        self.assertEqual(d.readings[2].text(), "−0.20 dB")
        d.run.click()
        self.assertEqual(d.report, demo_match(files=before, after_files=after, same_reference=True))
        self.assertNotIn("PRIVATE", json.dumps(d.report))
        d.tabs.setCurrentIndex(0)
        self.load(d.after_pair, *self.files(1, "Other"))
        self.assertIsNone(d.plan)
        self.assertFalse(d.run.isEnabled() or d.tabs.isTabEnabled(1))
        d.clear_after.click()
        self.assertIsNone(d.plan.actual_db)
        self.assertTrue(d.run.isEnabled())
        d.pair.setCurrentIndex(1)
        self.assertEqual(d.plan.source, "reference")

    def test_import_cancel_failure_and_no_change(self):
        d = self.d
        left, right = self.files(0)
        plan = d.plan
        self.load(d.open_pair, left, "")
        self.load(d.open_pair, left, right, answer=QMessageBox.No)
        self.assertIs(d.plan, plan)
        self.load(d.open_pair, left, right)
        self.assertIn("No half-step", d.proposal.text())
        d.run.click()
        self.assertFalse(d.apply.isEnabled())
        d.tabs.setCurrentIndex(0)
        self.load(d.open_pair, left, left)
        self.assertIn("retained", d.notice.text())
        self.assertIsNone(d.report)
        self.assertFalse(d.apply.isEnabled())

    def test_session_and_follow_up(self):
        path = self.root / "room.json"
        records = [
            pack_take(Take("Seat", "Ext", -36.0, False, analyze(simulate(side=side), side=side)))
            for side in ("Left", "Right")
        ]
        path.write_bytes(session_bytes(records, True, 1))
        d = self.d
        self.load(d.session, path)
        self.assertEqual(d.plan.source, "room session")
        self.load(d.after_session, path)
        self.assertEqual(d.plan.actual_db, d.plan.gap_db)
        d.run.click()
        self.assertEqual(
            d.report, demo_match(session=path, after_session=path, same_reference=True)
        )

    def test_large_text_and_long_room_keep_focus_and_layout(self):
        d = self.d
        d.pair.setItemText(0, "W" * 48 + "   ·   A   A7V")
        d.setStyleSheet(d.styleSheet() + "\nQWidget {font-size:18px;}")
        d.resize(960, 640)
        for tab in (0, 1):
            if tab:
                d.run.click()
            self.assertEqual(d.tabs.currentIndex(), tab)
            d.tabs.tabBar().setFocus()
            QTest.qWait(75)
            scroll = d.tabs.currentWidget()
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
            before = d.grab().toImage()
            focus = d.focusWidget()
            QTest.qWait(75)
            self.assertEqual(before, d.grab().toImage())
            self.assertIs(focus, d.focusWidget())
