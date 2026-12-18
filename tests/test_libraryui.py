"""Installed and source UI checks for the offline project library."""

import csv
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QMessageBox,
)

from adamcontroller import bass, bassio
from adamcontroller.library import Library
from adamcontroller.libraryui import LibraryDialog, _report
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class ProjectLibraryUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for name in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.session.discover",
            "adamcontroller.session.Speaker",
            "adamcontroller.phone.PhoneServer.start",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.lib = Library(self.folder / "library")
        self.a = self.folder / "Desk.json"
        self.b = self.folder / "Second.json"
        for path, hz in ((self.a, 80), (self.b, 110)):
            plan = bass.Layout(subs=(bass.Sub(model="Sub8 PRO"),), hp_hz=hz, lp_hz=hz)
            bassio.save(path, bassio.Workspace(plan))

    def wait(self, d):
        end = time.monotonic() + 15
        while d.job and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()
        self.assertIsNone(d.job, d.status.text())
        self.assertFalse(d.blocked)
        self.assertTrue(d.content.isEnabled())

    def dialog(self, *, demo=False):
        d = LibraryDialog(root=self.lib.root, demo=demo)

        def finish():
            try:
                self.wait(d)
            finally:
                dispose_window(d)

        self.addCleanup(finish)
        d.resize(960, 680)
        d.show()
        self.wait(d)
        return d

    def choose(self, d, action, path, *, save=False):
        method = "getSaveFileName" if save else "getOpenFileName"
        with patch.object(QFileDialog, method, return_value=(str(path), "")) as pick:
            action.click()
            self.wait(d)
            pick.assert_called_once()

    def test_empty_and_opt_in(self):
        d = self.dialog()
        self.assertFalse(d.example.isVisible())
        d.load_example()
        self.assertFalse(d.entries)
        self.assertFalse(d.export_button.isEnabled())
        self.assertTrue(d.tabs.isTabEnabled(4))
        self.assertFalse(d.tabs.isTabEnabled(2))
        invalid = self.folder / "bad.json"
        invalid.write_bytes(b"{")
        self.choose(d, d.add, invalid)
        self.assertFalse(d.entries)
        self.assertTrue(d.status.text())
        self.choose(d, d.add, self.a)
        self.assertEqual(d.selected.kind, "Bass")
        self.assertEqual(d.selected.title, "Desk")
        self.assertTrue(d.thumb.isVisible())
        self.assertIn("Current", d.state.text())
        self.assertFalse(d.compare.isEnabled())

    def test_tools_opens_offline_without_auto_starting_demo(self):
        self.enterContext(
            patch("adamcontroller.history._default_path", return_value=self.folder / "db")
        )
        self.enterContext(patch("adamcontroller.window.Integrations"))
        self.enterContext(patch.object(Controller, "make_tray"))
        owner = Controller(settings=QSettings(str(self.folder / "prefs.ini"), QSettings.IniFormat))
        self.addCleanup(dispose_window, owner)
        owner.timer.stop()
        self.assertIn(owner.library_action, dict(owner.tool_groups)["Studio"])
        with patch("adamcontroller.libraryui.LibraryDialog") as popup:
            owner.library_action.trigger()
            popup.assert_called_once_with(owner, demo=False)
            popup.return_value.exec.assert_called_once()
            self.assertFalse(owner.layout_open)
            self.assertFalse(owner.demo_enabled)
            self.assertFalse(owner.live)
            self.assertFalse(owner.enabled)

    def test_search_and_type_popup_remain_keyboard_accessible(self):
        self.lib.add(self.a, title="<b>Desk</b>")
        d = self.dialog()
        d.activateWindow()
        d.search.setFocus()
        QTest.qWait(20)
        QTest.keyClick(d.search, Qt.Key_Return)
        self.assertIs(d.focusWidget(), d.listing)
        self.assertEqual(d.caption.textFormat(), Qt.PlainText)
        self.assertIn("&lt;b&gt;", d.listing.model().index(0, 0).data(Qt.ToolTipRole))
        d.kind.setFocus()
        d.kind.showPopup()
        try:
            QTest.qWait(20)
            view = d.kind.view()
            self.assertTrue(view.isVisible())
            last = view.visualRect(view.model().index(d.kind.count() - 1, 0))
            self.assertLessEqual(last.bottom(), view.viewport().rect().bottom())
            QTest.keyClick(view, Qt.Key_End)
            QTest.keyClick(view, Qt.Key_Escape)
        finally:
            d.kind.hidePopup()
        self.assertEqual(d.kind.currentIndex(), 0)
        self.assertEqual(d.selected.title, "<b>Desk</b>")

    def test_example_pages_and_idle(self):
        d = self.dialog(demo=True)
        d.example.click()
        self.wait(d)
        self.assertGreater(len(d.entries), 1, d.status.text())
        self.assertGreaterEqual(len(d.history), 2)
        self.assertTrue(d.selected.links)
        for i in range(5):
            with self.subTest(page=i):
                d.tabs.setCurrentIndex(i)
                self.app.processEvents()
                self.assertEqual(d.tabs.currentIndex(), i)
                self.assertEqual(d.tabs.currentWidget().horizontalScrollBar().maximum(), 0)
                self.assertFalse(d.grab().isNull())
        d.tabs.setCurrentIndex(2)
        d.compare.click()
        self.wait(d)
        self.assertTrue(d.diff.items.rows, d.status.text())
        d.diff.setFocus()
        self.app.processEvents()
        before = d.diff.grab().toImage()
        for _ in range(8):
            self.app.processEvents()
            self.assertEqual(d.diff.grab().toImage(), before)
        d.tabs.setCurrentIndex(3)
        d.review.click()
        self.wait(d)
        self.assertTrue(d.observations.items.rows, d.status.text())

    def test_filter_and_edit(self):
        self.lib.add(self.a)
        item = self.lib.add(self.b, title="Reference", tags=["Nearfield"], favorite=True)
        d = self.dialog()
        d.search.setText("NEARFIELD")
        self.wait(d)
        self.assertEqual([e.uid for e in d.visible_entries], [item.uid])
        d.search.clear()
        d.favorites.click()
        self.assertEqual(len(d.visible_entries), 1)
        d.kind.setCurrentText("Studio")
        self.assertIsNone(d.selected)
        self.assertFalse(d.tabs.isTabEnabled(3))
        d.reset.click()
        d.model.setCurrentText("Sub8 PRO")
        self.wait(d)
        self.assertEqual(len(d.visible_entries), 2)
        d.listing.selectRow(next(i for i, e in enumerate(d.visible_entries) if e.uid == item.uid))
        self.wait(d)

        def change(editor):
            for field in editor.findChildren(QLineEdit):
                if field.accessibleName() == "Library title":
                    field.setText("Reference 2")
                elif field.accessibleName() == "Comma-separated tags":
                    field.setText("Upstairs, Studio")
            editor.findChild(QCheckBox).setChecked(False)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", change):
            d.edit.click()
        self.wait(d)
        updated = self.lib.get(item.uid)
        self.assertEqual(updated.title, "Reference 2")
        self.assertEqual(updated.tags, ("Upstairs", "Studio"))
        self.assertFalse(updated.favorite)
        self.assertEqual(d.selected.uid, item.uid)

    def test_checkpoints_overlay_csv_and_stale_calibration(self):
        original = self.lib.add(self.a)
        d = self.dialog()
        d.tabs.setCurrentIndex(1)
        d.checkpoint.click()
        self.assertIn("name", d.status.text())
        d.name.setText("New crossover")
        self.choose(d, d.import_version, self.b)
        self.assertEqual(d.tabs.currentIndex(), 1)
        self.assertEqual(d.history[0].label, "New crossover")
        self.assertEqual(self.lib.get(original.uid).source, str(self.b))
        d.tabs.setCurrentIndex(2)
        self.assertEqual((d.before.currentData(), d.after.currentData()), (1, 2))
        d.compare.click()
        self.wait(d)
        self.assertEqual(len(d.plot.traces), 2)
        self.assertNotEqual(d.plot.traces[0], d.plot.traces[1])
        rows = d.diff.items.rows
        self.assertGreaterEqual(len(rows), 2)
        saved = self.folder / "changes.csv"
        self.choose(d, d.export_csv, saved, save=True)
        with saved.open(encoding="utf-8-sig", newline="") as file:
            values = list(csv.reader(file))
        self.assertEqual(len(values), len(rows) + 1)
        self.assertEqual(tuple(values[1][:2]), rows[0][:2])
        d.before.setCurrentIndex(0)
        self.assertFalse(d.compare.isEnabled())
        self.assertFalse(d.export_csv.isEnabled())
        self.assertFalse(d.plot.isVisible())
        d.tabs.setCurrentIndex(3)
        d.review.click()
        self.wait(d)
        observations = d.observations.items.rows
        self.assertTrue(any("stale" in warning for *_, warning in observations))
        self.assertTrue(any("V2" in r[0] and "Predicted" in r[1] for r in observations))

    def test_csv_escapes_text_and_never_replaces_existing_files(self):
        path = self.folder / "comparison.csv"
        _report(path, [("=test", "  @cue", "+formula", "-1")])
        with path.open(encoding="utf-8-sig", newline="") as file:
            self.assertTrue(all(cell.startswith("'") for cell in list(csv.reader(file))[1]))
        original = path.read_bytes()
        with self.assertRaises(ValueError):
            _report(path, [])
        self.assertEqual(path.read_bytes(), original)

    def test_recovery_is_independent_and_pruning_needs_consent(self):
        item = self.lib.add(self.a)
        d = self.dialog()
        self.a.write_bytes(self.b.read_bytes())
        d.refresh.click()
        self.wait(d)
        self.assertIn("Changed", d.state.text())
        d.tabs.setCurrentIndex(1)
        d.name.setText("After")
        d.checkpoint.click()
        self.wait(d)
        self.assertEqual(d.selected.revision, 2)
        d.revisions.selectRow(1)
        restored = self.folder / "restored.json"
        self.choose(d, d.copy, restored, save=True)
        self.assertEqual(bassio.load(restored).current.hp_hz, 80)
        self.choose(d, d.copy, self.a, save=True)
        self.assertEqual(self.a.read_bytes(), self.b.read_bytes())
        self.assertIn("new filename", d.status.text())
        d.keep.setValue(1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            d.prune.click()
        self.assertEqual(len(self.lib.versions(item.uid)), 2)
        d.duplicate.click()
        self.wait(d)
        self.assertNotEqual(d.selected.uid, item.uid)
        self.assertIsNone(d.selected.source)
        self.assertEqual(bassio.load(self.lib.path(d.selected.uid)).current.hp_hz, 80)
        d.listing.selectRow(next(i for i, e in enumerate(d.visible_entries) if e.uid == item.uid))
        self.wait(d)
        d.tabs.setCurrentIndex(1)
        d.keep.setValue(1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.prune.click()
        self.wait(d)
        self.assertEqual([v.rev for v in d.history], [2])
        self.assertEqual(len(self.lib.entries()), 2)

    def test_relink_and_rebuild(self):
        item = self.lib.add(self.a)
        moved = self.folder / "moved.json"
        self.a.rename(moved)
        d = self.dialog()
        self.assertIn("Missing", d.state.text())
        self.choose(d, d.relink, self.b)
        self.assertEqual(self.lib.get(item.uid).source, str(self.a))
        self.choose(d, d.relink, moved)
        self.assertEqual(d.selected.source, str(moved))
        self.assertIn("Current", d.state.text())
        self.lib.index_path.write_bytes(b"broken index")
        d.refresh.click()
        self.wait(d)
        self.assertIn("index", d.status.text().lower())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.rebuild.click()
        self.wait(d)
        self.assertEqual(d.selected.uid, item.uid)
        self.assertEqual(len(d.history), 1)
        self.assertIn("Rebuilt", d.status.text())

    def test_link_and_unlink(self):
        self.lib.add(self.a)
        self.lib.add(self.b)
        d = self.dialog()
        item = d.selected
        d.tabs.setCurrentIndex(3)
        with patch.object(QDialog, "exec", return_value=QDialog.Accepted):
            d.link.click()
        self.wait(d)
        self.assertEqual(len(d.related), 1)
        self.assertEqual(self.lib.get(item.uid).links, (d.related[0].uid,))
        d.unlink.click()
        self.wait(d)
        self.assertEqual(d.related, [])
        self.assertEqual(self.lib.get(item.uid).links, ())
        self.assertEqual(len(d.entries), 2)

    def test_privacy_first_and_inspected_archive_only(self):
        self.lib.add(self.a)
        d = self.dialog()
        d.tabs.setCurrentIndex(4)
        self.assertFalse(d.full.isChecked())
        report = self.folder / "private.adamproject"
        full = self.folder / "full.adamproject"
        self.choose(d, d.export_button, report, save=True)
        self.choose(d, d.open_archive, report)
        self.assertFalse(d.import_button.isEnabled())
        self.assertIn("Report only", d.manifest.toPlainText())
        d.full.click()
        self.choose(d, d.export_button, full, save=True)
        d.tabs.setCurrentIndex(0)
        d.tabs.setCurrentIndex(4)
        self.assertFalse(d.full.isChecked())
        self.choose(d, d.open_archive, full)
        self.assertTrue(d.import_button.isEnabled())
        data = full.read_bytes()
        full.write_bytes(report.read_bytes())
        d.import_button.click()
        self.wait(d)
        self.assertEqual(len(self.lib.entries()), 1)
        self.assertFalse(d.import_button.isEnabled())
        full.write_bytes(data)
        self.choose(d, d.open_archive, full)
        d.import_button.click()
        self.wait(d)
        self.assertEqual(len(self.lib.entries()), 2)
        self.assertIsNone(d.selected.source)
        self.assertEqual(d.tabs.currentIndex(), 0)

    def test_late_status_does_not_replace_newer_selection(self):
        self.lib.add(self.a)
        self.lib.add(self.b)
        d = self.dialog()
        ready = Event()
        release = Event()
        original = d.library.status

        def wait_for_query(uid):
            ready.set()
            release.wait(5)
            return "Missing"

        start_id = d.selected.uid
        with patch.object(d.library, "status", side_effect=wait_for_query):
            d.listing.selectRow(1)
            try:
                self.assertTrue(ready.wait(5))
                d.search.setText("no match")
                self.assertIsNone(d.selected)
                d.search.clear()
                self.assertEqual(d.selected.uid, start_id)
            finally:
                release.set()
        self.wait(d)
        self.assertEqual(original(start_id), "Current")
        self.assertIn("Current", d.state.text())
        self.assertEqual(d.selected.uid, start_id)
        d.tabs.setCurrentIndex(1)
        d.activateWindow()
        QTest.qWait(25)
        QTest.keyClick(d, Qt.Key_F, Qt.ControlModifier)
        self.app.processEvents()
        self.assertEqual(d.tabs.currentIndex(), 0)
