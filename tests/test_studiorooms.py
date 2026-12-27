"""Studio integration across the real Qt views, isolated settings and synthetic speakers."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from adamcontroller.audit import firmware_example
from adamcontroller.studio import Studio
from adamcontroller.studiorooms import PairEditor, SetupEditor, StudioDialog
from adamcontroller.window import Controller


class StudioDesktop(unittest.TestCase):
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
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "studio.json"
        self.d = d = StudioDialog(path=self.path)
        self.addCleanup(d.shutdown)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        self.s = d.studio
        self.a, self.b = self.s.rooms[0], self.s.rooms[3]
        self.group = self.s.groups[0]

    def test_pair_editor_limits_and_persistent_independent_undo(self):
        d = self.d
        d.reduce.click()
        d.mute.click()
        d.choose(self.b.id)
        d.raise_level.click()
        pair = self.b.pairs[0]
        editor = PairEditor(d, self.s, pair, "B")
        editor.fields[0].setValue(-9.2)
        with self.assertRaises(ValueError):
            editor.commit()
        editor.fields[0].setValue(-9.5)
        editor.fields[2].setValue(-8.0)
        editor.commit()
        d.changed()
        d.raise_level.click()
        self.assertIn("No pair changed", d.message.text())
        d.close()
        again = StudioDialog(path=self.path)
        self.addCleanup(again.shutdown)
        self.addCleanup(again.close)
        again.show()
        self.assertEqual(again.target.currentData(), self.a.id)
        again.undo.click()
        self.assertFalse(again.studio.pair(self.a.pairs[0].id).muted)
        self.assertEqual(again.studio.pair(pair.id).left, -19)
        again.choose(self.b.id)
        again.undo.click()
        self.assertEqual(again.studio.pair(pair.id).left, -17)
        self.assertEqual(again.studio.pair(self.a.pairs[0].id).left, -19)

    def test_create_duplicate_rename_link_and_delete(self):
        d = self.d
        d.tabs.setCurrentIndex(1)

        def save(editor, name):
            editor.name.setText(name)
            editor.accept()
            self.assertTrue(editor.result())
            d.topology_changed(editor.result_id)
            self.assertEqual(d.target.currentData(), editor.result_id)
            return editor.result_id

        create = SetupEditor(d, self.s, "New room")
        create.pickers[2].setCurrentText("Sub8 PRO")
        create.pickers[3].setCurrentText("Sub10 PRO")
        room = self.s.room(save(create, "Remote"))
        self.assertEqual(d.rooms.item(d.rooms.currentRow(), 1).text(), "2.2")
        self.assertEqual(d.speakers.table.rowCount(), 19)
        save(SetupEditor(d, self.s, "Rename room", room), "Studio 6")
        copy = self.s.room(save(SetupEditor(d, self.s, "Duplicate room", room), "Copy"))
        group = SetupEditor(d, self.s, "New group")
        for index in (-2, -1):
            group.members.item(group.members.count() + index).setCheckState(Qt.Checked)
        save(group, "Both copies")
        d.use_group.click()
        self.assertEqual(d.tabs.currentIndex(), 0)
        d.dim.click()
        self.assertTrue(room.pairs[0].dimmed and copy.pairs[0].dimmed)
        self.assertFalse(self.a.pairs[0].dimmed)
        d.restore.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            d.remove(True)
            d.choose(copy.id)
            d.remove(False)
        self.assertEqual(len(Studio.load(self.path).rooms), 6)

    def test_dashboard_reports_sync_faults_and_read_only_sub(self):
        d = self.d
        panel = d.speakers
        d.tabs.setCurrentWidget(panel)
        d.lab.start()
        self.assertEqual(panel.table.rowCount(), 15)

        def cells(i):
            return [panel.table.item(i, col).text() for col in range(panel.table.columnCount())]

        self.assertIn("Match", cells(0))
        self.assertIn("Lab 2024-10-31", cells(0))
        d.reduce.click()
        self.assertIn("Drift", cells(0))
        self.assertIn("Match", cells(3))
        d.lab.table.setCurrentCell(0, 0)
        d.lab._fault()
        self.assertIn("Offline", cells(0))
        self.assertIn("Check", cells(0))
        panel.attach(firmware_example()[0])
        self.assertIn("Sim 2022-07-06", cells(0))
        panel.table.selectRow(2)
        self.assertIn("Read only", cells(2))
        self.assertIn("TCP", panel.info.text())
        with self.assertRaises(ValueError):
            panel.attach(firmware_example()[1])
        d.lab.stop()
        self.assertIn("Off", cells(0))
        panel.table.selectRow(0)
        panel.clear.click()
        self.assertIn("Unknown", cells(0))

    def test_calibration_preview_is_tied_to_pair_and_writes_nothing(self):
        d = self.d
        original = self.path.read_bytes()
        d.metres[1].setValue(1.84)
        self.assertIn("Left", d.delay.text())
        d.choose(self.b.id)
        self.assertIn("0.00 ms", d.delay.text())
        d.choose(self.a.id)
        self.assertIn("0.99 ms", d.delay.text())
        self.assertEqual(original, self.path.read_bytes())

    def test_lock_and_faulted_save(self):
        with self.assertRaises(ValueError):
            StudioDialog(path=self.path)
        with patch.object(Studio, "save", side_effect=ValueError("disk error")):
            self.d.reduce.click()
            self.assertTrue(self.d.dirty)
            self.assertTrue(self.d.save.isVisible())
            self.assertEqual(Studio.load(self.path).rooms[0].pairs[0].left, -18)
        self.d.save.click()
        self.assertFalse(self.d.dirty)
        self.assertEqual(Studio.load(self.path).rooms[0].pairs[0].left, -19)

    def test_stale_command_and_topology_change_disarm(self):
        d = self.d
        d.automation.start(0, 0, True)
        g = d.automation.gateway
        self.assertEqual(g.request(g.token, "mute", True)[0], 202)
        d.choose(self.b.id)
        self.assertIsNone(g.take())
        self.assertIsNone(d.automation.gateway)
        d.lab.start()
        d.automation.start(0, 0, True)
        d.topology_changed(self.s.duplicate(self.b.id, "Another pair").id)
        self.assertIsNone(d.automation.gateway)
        self.assertIsNone(d.lab.lab)
        self.assertFalse(any(p.muted for r in self.s.rooms for p in r.pairs))

    def test_stable_frames_while_automation_polls(self):
        d = self.d
        d.choose(self.group.id)
        d.automation.start(0, 0, True)
        d.tabs.setCurrentWidget(d.speakers)
        d.speakers.table.selectRow(3)
        d.speakers.table.setFocus()
        QTest.qWait(60)
        focus = d.focusWidget()
        frame = d.grab().toImage()
        for _ in range(12):
            d.automation.tick()
            d.inventory()
            QTest.qWait(10)
            self.assertEqual(frame, d.grab().toImage())
            self.assertIs(focus, d.focusWidget())
        self.assertEqual(d.speakers.table.currentRow(), 3)

    def test_review_tab_stops_lab_and_automation(self):
        d = self.d
        d.lab.start()
        d.automation.start(0, 0, True)
        self.assertIsNotNone(d.lab.lab)
        self.assertIsNotNone(d.automation.gateway)
        d.tabs.setCurrentWidget(d.workflow)
        self.assertIsNone(d.lab.lab)
        self.assertIsNone(d.automation.gateway)
        self.assertIn("stopped before", d.workflow.notice.text())

    def test_open_from_controller_stops_single_pair_access(self):
        controller = Controller(smoke=True)
        self.addCleanup(controller.close)
        controller.show()
        for _ in range(200):
            if controller.pair and not controller.busy:
                break
            QTest.qWait(10)
        self.assertTrue(controller.pair)
        original = controller.pair
        controller.automation.start(0)
        closed = []

        def inspect():
            window = QApplication.activeModalWidget()
            if isinstance(window, StudioDialog):
                window.reduce.click()
                closed.append(window)
                window.accept()

        QTimer.singleShot(0, inspect)
        controller.studio_action.trigger()
        self.assertEqual(len(closed), 1)
        self.assertIsNone(controller.automation.gateway)
        self.assertFalse(controller.layout_open)
        self.assertEqual(controller.pair, original)
        controller.live = True
        controller.open_studio()
        controller.live = False
        self.assertIn("Demo", controller.note.text())
