"""Backplate editor workflow with fake worker replies and no sockets."""

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from adamcontroller.backplate import demo_defaults
from adamcontroller.backup import load_backup, save_backup
from adamcontroller.layoutui import DelayPreview
from adamcontroller.panelui import PanelEditor
from adamcontroller.stereo import Channel


class ChangeLog(QObject):
    def __init__(self):
        super().__init__()
        self.events = []

    def eventFilter(self, item, event):
        if event.type() in (QEvent.EnabledChange, QEvent.StyleChange, QEvent.FocusOut):
            self.events.append((item, event.type()))
        return False


class PanelEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "panel.json"
        self.values = demo_defaults()
        self.w = QWidget()
        self.addCleanup(self.w.close)
        self.w.enabled = True
        self.w.live = False
        self.w.pair = (
            Channel("A7V", "TEST-L", -10, False, False, "XLR", "UNR"),
            Channel("A7V", "TEST-R", -13, False, False, "RCA", "Ext"),
        )
        self.w.dispatch = Mock(return_value=True)
        self.d = PanelEditor(self.w)
        self.addCleanup(self.d.hide)
        self.d.show()
        self.app.processEvents()
        self.assertTrue(self.d.timer.isActive())
        self.d.timer.stop()
        self.w.dispatch.assert_called_once_with("panel_read", 0)

    def respond(self, *, error="", **settings):
        self.d.results(
            SimpleNamespace(
                enabled=self.w.enabled,
                channels=self.w.pair,
                panel=self.values | settings,
                error=error,
            )
        )

    def load(self, mode, **settings):
        save_backup(self.path, self.values | settings, mode=mode)
        with patch(
            "adamcontroller.panelui.QFileDialog.getOpenFileName", return_value=(str(self.path), "")
        ):
            self.d.load.click()

    def test_read_only_synchronization_and_mode_change(self):
        self.w.enabled = False
        self.w.live = True
        self.respond()
        self.assertIn("XLR", self.d.info.text())
        self.assertIn("Rear knob", self.d.info.text())
        self.assertEqual(self.d.flag.text(), "READ ONLY")
        self.assertTrue(self.d.save.isEnabled())
        self.assertTrue(all(not field.isEnabled() for field in self.d.fields.values()))
        self.w.pair = (replace(self.w.pair[0], voicing="Ext"), self.w.pair[1])
        self.d.poll()
        self.respond(bass=1, delay=37)
        self.assertEqual(self.d.values["bass"].text(), "+2 dB")
        self.assertEqual(self.d.values["delay"].text(), "3.7 ms")
        self.assertIn("-5.0 dB", self.d.info.text())
        self.assertFalse(self.d.changes())
        self.load("Pure", brightness=89)
        self.assertFalse(self.d.apply.isEnabled())
        self.assertEqual(self.w.dispatch.call_args_list, [call("panel_read", 0)] * 2)

    def test_preview_and_confirmation_follow_the_selected_model(self):
        self.w.pair = (self.w.pair[0], replace(self.w.pair[1], model="A4V"))
        self.d = PanelEditor(self.w)
        self.addCleanup(self.d.hide)
        self.d.target.setCurrentIndex(1)
        self.respond()
        self.assertIn("A4V", self.d.target.currentText())
        with patch(
            "adamcontroller.panelui.QFileDialog.getSaveFileName", return_value=(str(self.path), "")
        ) as save:
            self.d.save.click()
        self.assertEqual(save.call_args.args[2], "A4V-panel.json")
        self.assertEqual(load_backup(self.path, model="A4V"), self.values)
        self.load("Ext", delay=10)
        self.assertIn("different model", self.d.notice.text())
        self.assertFalse(self.d.changes())
        self.assertFalse(self.d.apply.isEnabled())
        save_backup(self.path, self.values | {"delay": 10}, mode="Ext", model="A4V")
        with patch(
            "adamcontroller.panelui.QFileDialog.getOpenFileName", return_value=(str(self.path), "")
        ):
            self.d.load.click()
        self.assertEqual(self.d.changes(), {"delay": 10})
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as confirm:
            self.d.apply.click()
        self.assertIn("Right A4V", confirm.call_args.args[2])
        self.assertTrue(all(c.args[0] == "panel_read" for c in self.w.dispatch.call_args_list))

    def test_model_change_invalidates_edit_even_with_identical_serial(self):
        self.respond()
        self.d.fields["bass"].choices[1].click()
        self.d.poll()
        self.w.pair = (replace(self.w.pair[0], model="A8H"), self.w.pair[1])
        self.respond()
        self.assertIn("identity changed", self.d.notice.text())
        self.assertFalse(self.d.apply.isEnabled())
        self.assertFalse(self.d.history_button.isEnabled())

    def test_imported_delay_requires_matching_serial_and_model(self):
        preview = DelayPreview("TEST-R", 25, "Example", model="A44H")
        self.d = PanelEditor(self.w, preview)
        self.addCleanup(self.d.hide)
        self.respond()
        self.assertIn("No delay imported", self.d.notice.text())
        self.assertFalse(self.d.changes())
        self.assertFalse(self.d.apply.isEnabled())

    def test_dirty_conflict_survives_polls_until_reverted(self):
        self.respond()
        self.d.fields["treble"].choices[1].click()
        self.assertEqual(self.d.changes(), {"treble": 1})
        self.assertFalse(self.d.target.isEnabled())
        self.d.poll()
        self.respond()
        self.assertTrue(self.d.apply.isEnabled())
        self.d.poll()
        self.respond(treble=-1)
        self.assertEqual(self.d.values["treble"].text(), "-1.5 dB")
        self.assertEqual(self.d.draft["treble"], 1)
        self.assertFalse(self.d.apply.isEnabled())
        self.assertIn("changed", self.d.notice.text())
        self.d.revert.click()
        self.assertEqual(self.d.draft["treble"], -1)
        self.assertTrue(self.d.target.isEnabled())
        self.assertFalse(self.d.changes())
        self.assertTrue(
            all(item.args[0] == "panel_read" for item in self.w.dispatch.call_args_list)
        )

    def test_unchanged_reads_preserve_focus_styles_and_draft(self):
        self.w.live = True
        self.respond()
        for button in (self.d.history_button, self.d.apply):
            if button is self.d.apply:
                self.d.fields["bass"].choices[1].click()
            button.setFocus()
            self.app.processEvents()
            self.assertIs(self.d.focusWidget(), button)
            changes = ChangeLog()
            for widget in self.d.findChildren(QWidget):
                widget.installEventFilter(changes)
            before = self.d.draft.copy()
            self.d.updated.clear()
            with patch.object(self.d, "render", wraps=self.d.render) as render:
                for _ in range(3):
                    self.d.poll()
                    self.assertEqual(self.d.busy, "panel_read")
                    self.app.processEvents()
                    self.respond()
                    self.app.processEvents()
                render.assert_not_called()
            self.assertTrue(self.d.updated.text().startswith("Updated "))
            self.assertEqual(self.d.draft, before)
            self.assertIs(self.d.focusWidget(), button)
            self.assertEqual(changes.events, [])

    def test_switch_target_mid_read_waits_for_correct_reply(self):
        self.respond(bass=1)
        self.d.poll()
        self.d.target.setCurrentIndex(1)
        self.assertIsNone(self.d.channel)
        self.assertEqual(self.w.dispatch.call_count, 2)
        self.respond(bass=-2)
        self.w.dispatch.assert_called_with("panel_read", 1)
        self.assertFalse(self.d.save.isEnabled())
        self.assertEqual(self.d.reported, {})
        self.respond(delay=24)
        self.assertEqual(self.d.channel, self.w.pair[1])
        self.assertEqual(self.d.values["delay"].text(), "2.4 ms")

    def test_actions_during_poll_wait_for_valid_result(self):
        self.respond()
        self.d.poll()
        with patch("adamcontroller.panelui.HistoryDialog") as history:
            self.d.history_button.click()
            history.assert_not_called()
            self.respond()
            history.assert_called_once_with(self.d)
            history.return_value.exec.assert_called_once()
        self.d.poll()
        with patch(
            "adamcontroller.panelui.QFileDialog.getSaveFileName", return_value=(str(self.path), "")
        ) as save:
            self.d.save.click()
            save.assert_not_called()
            self.respond(desk=-1)
            self.assertEqual(load_backup(self.path)["desk"], -1)
        self.d.poll()
        with patch("adamcontroller.panelui.QFileDialog.getOpenFileName") as load:
            self.d.load.click()
            self.respond(error="Timed out")
            load.assert_not_called()

    def test_apply_during_poll_requires_fresh_unchanged_state_and_confirmation(self):
        self.respond()
        self.d.fields["treble"].choices[1].click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as confirm:
            self.d.poll()
            self.d.apply.click()
            confirm.assert_not_called()
            self.respond()
            confirm.assert_called_once()
            self.d.poll()
            self.d.apply.click()
            self.d.fields["bass"].choices[1].click()
            self.respond()
            confirm.assert_called_once()
            self.d.poll()
            self.d.apply.click()
            self.respond(desk=-1)
            confirm.assert_called_once()
        self.assertTrue(self.d.conflict)
        self.assertFalse(self.d.apply.isEnabled())
        self.assertTrue(all(c.args[0] == "panel_read" for c in self.w.dispatch.call_args_list))

    def test_close_during_background_read_waits_without_losing_click(self):
        self.respond()
        self.d.poll()
        self.d.done_button.click()
        self.assertTrue(self.d.isVisible())
        self.respond()
        self.assertFalse(self.d.isVisible())

    def test_load_and_apply_only_compatible_settings_after_explicit_confirmation(self):
        self.respond()
        self.d.target.setCurrentIndex(1)
        self.w.dispatch.assert_called_with("panel_read", 1)
        self.assertEqual(self.d.fields["brightness"].value.text(), "—")
        self.assertFalse(self.d.fields["bass"].choices[0].isChecked())
        self.respond()
        self.assertFalse(self.d.fields["bass"].isEnabled())
        self.assertTrue(self.d.fields["delay"].isEnabled())
        self.load("UNR", bass=-1, delay=6, brightness=0)
        self.assertIn("Backup from UNR", self.d.notice.text())
        self.assertIn("Bass", self.d.notice.text())
        self.assertIn("Zero brightness", self.d.notice.text())
        self.w.dispatch.reset_mock()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as question:
            self.d.apply.click()
            text = question.call_args.args[2]
            self.assertIn("Right", text)
            self.assertIn("0.6 ms", text)
            self.assertIn("Zero brightness", text)
            self.assertIn("Skipped in this mode", text)
            self.w.dispatch.assert_not_called()
            question.return_value = QMessageBox.Yes
            self.d.apply.click()
        self.w.dispatch.assert_called_once_with(
            "panel_apply", (1, self.values, {"delay": 6, "brightness": 0})
        )
        self.d.reject()
        self.assertTrue(self.d.isVisible())
        self.d.poll()
        self.assertEqual(self.w.dispatch.call_count, 1)
        self.respond(delay=6, brightness=0)
        self.assertIn("verified", self.d.notice.text())
        self.assertIn("skipped", self.d.notice.text())
        self.assertFalse(self.d.changes())
        self.assertEqual(self.d.reported["bass"], 0)

    def test_save_uses_monitor_reading_not_pending_edits(self):
        self.respond(desk=-1)
        self.d.fields["bass"].choices[1].click()
        with patch(
            "adamcontroller.panelui.QFileDialog.getSaveFileName", return_value=(str(self.path), "")
        ):
            self.d.save.click()
        report = load_backup(self.path)
        self.assertIn("Saved", self.d.notice.text())
        self.assertEqual(report, self.values | {"desk": -1})
        self.assertEqual(report.mode, "UNR")
        self.d.revert.click()
        self.path.write_text("{}", encoding="utf-8")
        with patch(
            "adamcontroller.panelui.QFileDialog.getOpenFileName", return_value=(str(self.path), "")
        ):
            self.d.load.click()
        self.assertIn("Could not load", self.d.notice.text())
        self.assertFalse(self.d.changes())
        self.assertFalse(self.d.apply.isEnabled())

    def test_sleep_identity_replacement_and_read_errors_never_enable_writes(self):
        self.w.pair = (replace(self.w.pair[0], sleep=True), self.w.pair[1])
        self.respond()
        self.assertFalse(self.d.fields["brightness"].isEnabled())
        self.d.poll()
        self.w.pair = (replace(self.w.pair[0], serial="different", sleep=False), self.w.pair[1])
        self.respond()
        self.assertIn("identity changed", self.d.notice.text())
        self.assertFalse(self.d.apply.isEnabled())
        self.assertFalse(self.d.save.isEnabled())
        self.assertFalse(self.d.load.isEnabled())

    def test_inflight_close_and_error(self):
        self.d.close()
        self.assertTrue(self.d.isVisible())
        self.respond(error="Timed out")
        self.assertIn("Timed out", self.d.notice.text())
        self.assertFalse(self.d.timer.isActive())
        self.d.close()
        self.assertFalse(self.d.isVisible())
