"""Desktop checks using temporary Demo projects. The schedule never touches hardware."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from adamcontroller.projects import Project
from adamcontroller.projectui import ProjectDialog
from adamcontroller.studio import Studio
from adamcontroller.studiorooms import StudioDialog
from adamcontroller.timeline import Cue


class ProjectUI(unittest.TestCase):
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
        self.file = self.root / "example.json"
        o = self.owner = StudioDialog(path=self.root / "studio.json")
        self.addCleanup(o.shutdown)
        self.addCleanup(o.close)
        o.show()
        self.group = o.studio.groups[0].id
        o.choose(self.group)
        self.initial = o.studio.document()
        self.d = d = ProjectDialog(o)
        self.addCleanup(d.close)
        self.addCleanup(setattr, d, "dirty", False)
        d.show()
        self.app.processEvents()

    def open(self):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.file), "")):
            self.d.open.click()

    def save(self, path=None):
        with patch.object(
            QFileDialog, "getSaveFileName", return_value=(str(path or self.file), "")
        ):
            self.d.save.click()

    def resume(self):
        self.d = ProjectDialog(self.owner)
        self.addCleanup(self.d.close)
        self.addCleanup(setattr, self.d, "dirty", False)
        self.d.show()
        self.app.processEvents()
        self.assertFalse(self.d.tabs.isEnabled())
        self.assertFalse(self.d.save.isEnabled())
        self.assertTrue(self.d.banner.isVisible())
        return self.d

    def test_automatic_recovery_after_interrupted_edits(self):
        d = self.d
        d.example.click()
        d.lower.click()
        before = d.project.document()
        end = time.monotonic() + 5
        while d.draft_timer.isActive() and time.monotonic() < end:
            QTest.qWait(20)
        self.assertEqual(Project.load(d.draft_path).document(), before)
        d.hide()  # No normal close or save, as on an interruption.
        restored = self.resume()
        restored.recover.click()
        self.assertEqual(restored.project.document(), before)
        self.assertIsNone(restored.run)
        self.assertFalse(restored.timer.isActive())
        self.assertTrue(restored.tabs.isEnabled())
        self.assertTrue(restored.dirty)
        self.assertEqual(self.owner.studio.document(), self.initial)
        self.save(restored.draft_path)
        self.assertTrue(restored.dirty)
        self.save()
        self.assertFalse(restored.dirty)
        self.assertFalse(restored.draft_path.exists())
        self.assertEqual(Project.load(self.file).document(), before)

    def test_keep_running_draft_reopens_stopped_and_explicit_discard_clears_it(self):
        d = self.d
        d.example.click()
        d.tabs.setCurrentIndex(1)
        d.start.click()
        d.skip.click()
        d.keep_draft.click()
        self.assertFalse(d.isVisible())
        self.assertFalse(d.timer.isActive())
        reopened = self.resume()
        reopened.recover.click()
        self.assertIsNone(reopened.run)
        self.assertEqual([p.left for p in reopened.studio.targets(self.group)], [-24, -24])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            reopened.reject()
        self.assertTrue(d.draft_path.exists())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            reopened.reject()
        self.assertFalse(d.draft_path.exists())
        self.assertEqual(self.owner.studio.document(), self.initial)

    def test_broken_draft_offers_fresh_copy_without_touching_studio(self):
        self.d.close()
        self.d.draft_path.write_bytes(b"{")
        d = self.resume()
        d.recover.click()
        self.assertTrue(d.banner.isVisible())
        self.assertIn("Cannot load", d.notice.text())
        d.fresh.click()
        self.assertTrue(d.tabs.isEnabled())
        self.assertEqual(d.draft_path.read_bytes(), b"{")
        self.assertEqual(self.owner.studio.document(), self.initial)

    def test_stale_source_and_external_draft_edits_survive_save_as(self):
        d = self.d
        d.example.click()
        self.save()
        self.open()
        d.lower.click()
        self.assertTrue(d.autosave())
        external = Project.from_studio(Studio())
        external.save(self.file)
        external.save(d.draft_path)
        other = self.file.read_bytes()
        self.save()
        self.assertTrue(d.dirty)
        self.assertEqual(self.file.read_bytes(), other)
        d.keep_draft.click()
        self.assertTrue(d.isVisible())
        self.save(self.root / "retained.json")
        self.assertFalse(d.dirty)
        self.assertEqual(d.draft_path.read_bytes(), other)

    def test_projects_entry_stops_services(self):
        self.owner.automation.start(0, 0, True)
        self.owner.lab.start()
        self.assertIsNotNone(self.owner.automation.gateway)
        self.assertIsNotNone(self.owner.lab.lab)
        opened = []
        with patch.object(
            ProjectDialog, "exec", lambda dialog: opened.append(dialog.studio.document())
        ):
            self.owner.projects.click()
        self.assertEqual(opened, [self.initial])
        self.assertIsNone(self.owner.automation.gateway)
        self.assertIsNone(self.owner.lab.lab)

    def test_capture_preview_jump_and_undo(self):
        d = self.d
        d.title.setText("Day")
        d.capture.click()
        day = d.saved.currentData()
        d.lower.click()
        d.mute.click()
        self.assertIn("Unmute", d.headline.text())
        self.assertEqual(d.grid.rowCount(), 2)
        self.assertIn("+0.5", d.grid.item(0, 3).text())
        d.target.setCurrentIndex(d.target.findData(d.studio.rooms[3].id))
        self.assertFalse(d.apply.isEnabled())
        d.title.setText("Second A7V")
        d.capture.click()
        d.saved.setCurrentIndex(d.saved.findData(day))
        self.assertEqual(d.target.currentData(), self.group)
        self.assertEqual(d.grid.rowCount(), 2)
        d.apply.click()
        self.assertTrue(all(not p.muted and p.left == -18 for p in d.studio.targets(self.group)))
        self.assertFalse(d.apply.isEnabled())
        d.grid.selectRow(1)
        d.undo.click()
        self.assertEqual(
            [(p.left, p.muted) for p in d.studio.targets(self.group)], [(-18, False), (-19, True)]
        )
        self.assertFalse(d.studio.rooms[3].pairs[0].checkpoints)
        self.assertEqual(self.owner.studio.document(), self.initial)

    def test_project_and_studio_require_separate_apply(self):
        d = self.d
        d.example.click()
        d.apply.click()
        self.assertEqual(d.studio.targets(self.group)[0].left, -24)
        self.assertEqual(self.owner.studio.document(), self.initial)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Cancel):
            d.transfer.click()
        self.assertEqual(self.owner.studio.document(), self.initial)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Apply):
            d.transfer.click()
        actual = Studio.load(self.owner.path)
        self.assertEqual(actual.targets(self.group)[0].left, -24)
        self.assertEqual(actual.rooms[3].pairs[0].left, -18)
        self.assertFalse(actual.rooms[3].pairs[0].history)
        self.assertEqual(actual.document(), self.owner.studio.document())

    def test_stale_transfer_blocks_both_pairs(self):
        d = self.d
        d.example.click()

        def drift():
            self.owner.studio.apply(self.owner.studio.targets(self.group)[1].id, "step", -1)
            return QMessageBox.Apply

        with patch.object(QMessageBox, "exec", side_effect=drift):
            d.transfer.click()
        self.assertIn("stale", d.notice.text())
        self.assertEqual([p.left for p in self.owner.studio.targets(self.group)], [-18, -19])

    def test_open_matching_model_but_foreign_identity(self):
        d = self.d
        other = Studio()
        d.reset(Project.from_studio(other))
        d.lower.click()
        d.title.setText("Foreign")
        d.capture.click()
        with patch.object(QMessageBox, "exec", side_effect=AssertionError) as box:
            d.transfer.click()
            box.assert_not_called()
        self.assertTrue(d.notice.text())
        self.assertEqual(self.owner.studio.document(), self.initial)

    def test_open_save_no_autostart_or_discard(self):
        d = self.d
        d.example.click()
        d.apply.click()
        self.save(self.owner.path)
        self.assertTrue(d.dirty)
        self.assertEqual(Studio.load(self.owner.path).document(), self.initial)
        self.save()
        self.assertFalse(d.dirty)
        d.new.click()
        self.assertFalse(d.project.cues)
        self.open()
        self.assertIsNone(d.run)
        self.assertFalse(d.timer.isActive())
        self.assertEqual(len(d.project.cues), 3)
        self.assertEqual(d.studio.targets(self.group)[0].left, -24)
        d.lower.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            self.open()
        self.assertEqual(d.studio.targets(self.group)[0].left, -25)
        self.file.write_bytes(b"{")
        self.open()
        self.assertIn("retained", d.notice.text())
        self.assertEqual(d.studio.targets(self.group)[0].left, -25)

    def test_timeline_stop_skip_and_restart(self):
        d = self.d
        d.example.click()
        d.tabs.setCurrentIndex(1)
        d.start.click()
        self.assertTrue(d.timer.isActive())
        self.assertFalse(d.tabs.isTabEnabled(0) or d.save.isEnabled() or d.open.isEnabled())
        self.assertEqual(d.run.index, 1)
        d.skip.click()
        self.assertEqual(d.run.index, 2)
        d.stop.click()
        d.tick()
        self.assertFalse(d.timer.isActive())
        self.assertEqual([p.left for p in d.studio.targets(self.group)], [-24, -24])
        d.start.click()
        self.assertEqual(d.run.index, 1)
        d.skip.click()
        d.skip.click()
        self.assertEqual(d.run.index, 3)
        self.assertIn("Complete", d.elapsed.text())
        self.assertTrue(d.tabs.isTabEnabled(0) and d.save.isEnabled())
        self.assertEqual([p.left for p in d.studio.targets(self.group)], [-18, -18])
        self.assertEqual(self.owner.studio.document(), self.initial)

    def test_timer_reaches_real_elapsed_boundary(self):
        d = self.d
        d.example.click()
        d.project.set_cues((Cue(1, d.project.scenes[1].id),))
        d.clear_run()
        d.tabs.setCurrentIndex(1)
        d.start.click()
        self.assertEqual(d.run.index, 0)
        end = time.monotonic() + 6
        while d.run.running and time.monotonic() < end:
            QTest.qWait(25)
        self.assertEqual(d.run.index, 1)
        self.assertFalse(d.timer.isActive())
        self.assertTrue(all(p.left == -24 for p in d.studio.targets(self.group)))

    def test_stop_on_cancelled_close_and_drift(self):
        d = self.d
        d.example.click()
        d.tabs.setCurrentIndex(1)
        d.start.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            d.reject()
        self.assertTrue(d.isVisible())
        self.assertFalse(d.timer.isActive())
        d.start.click()
        d.studio.apply(self.group, "mute", True)
        d.skip.click()
        self.assertFalse(d.timer.isActive())
        self.assertEqual(d.run.index, 1)
        self.assertEqual([p.left for p in d.studio.targets(self.group)], [-18, -18])
        d.start.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            d.reject()
        self.assertFalse(d.timer.isActive() or d.isVisible())

    def test_conflicting_cues_and_referenced_scene(self):
        d = self.d
        d.example.click()
        d.remove.click()
        self.assertIn("Remove cues", d.notice.text())
        d.tabs.setCurrentIndex(1)
        d.add.click()
        self.assertEqual(len(d.project.cues), 3)
        self.assertIn("one cue", d.notice.text())
        d.offset.setValue(2)
        d.add.click()
        self.assertEqual([c.seconds for c in d.project.cues], [0, 2, 5, 10])
        d.drop.click()
        self.assertEqual([c.seconds for c in d.project.cues], [0, 5, 10])

    def test_ab_temporary_copy_and_incompatible_selection(self):
        d = self.d
        d.example.click()
        original = d.studio.document()
        d.tabs.setCurrentIndex(2)
        d.switch_b.click()
        self.assertEqual(d.ab.active, "B")
        self.assertEqual(d.scratch.targets(self.group)[0].left, -24)
        d.switch_a.click()
        d.restore.click()
        self.assertIsNone(d.ab.active)
        self.assertFalse(d.restore.isEnabled())
        d.switch_b.click()
        d.tabs.setCurrentIndex(0)
        self.assertEqual(d.studio.document(), original)
        d.target.setCurrentIndex(0)
        d.title.setText("Different scope")
        d.capture.click()
        d.tabs.setCurrentIndex(2)
        d.b.setCurrentIndex(2)
        self.assertFalse(d.switch_a.isEnabled() or d.switch_b.isEnabled())
        self.assertIn("same pairs", d.ab_title.text())

    def test_stable_focus_and_long_name(self):
        d = self.d
        d.resize(960, 585)
        d.title.setText("Z" * 48)
        d.capture.click()
        for tab in range(3):
            d.tabs.setCurrentIndex(tab)
            d.tabs.tabBar().setFocus()
            QTest.qWait(60)
            before = d.grab().toImage()
            focus = d.focusWidget()
            QTest.qWait(70)
            self.assertEqual(d.grab().toImage(), before)
            self.assertIs(d.focusWidget(), focus)
            self.assertEqual(
                d.tabs.widget(tab).horizontalScrollBar().maximum(), 0, d.tabs.tabText(tab)
            )

    def test_large_text_reflows_project_controls(self):
        d = self.d
        font = d.font()
        font.setPointSize(18)
        d.setFont(font)
        d.resize(960, 585)
        d.title.setText("Z" * 48)
        d.capture.click()
        for tab in range(3):
            d.tabs.setCurrentIndex(tab)
            QTest.qWait(65)
            self.assertEqual(
                d.tabs.widget(tab).horizontalScrollBar().maximum(), 0, d.tabs.tabText(tab)
            )
