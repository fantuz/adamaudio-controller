"""Keyboard, geometry and background status on synthetic desktop dialogs."""

import os
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QPushButton,
    QWidget,
)

from adamcontroller.desktop import DesktopOptions
from adamcontroller.desktopcontrols import ChoiceBox
from adamcontroller.dialogs import Options, Setup
from adamcontroller.taskprogress import JobTimes, TaskProgress
from adamcontroller.theme import STYLE
from adamcontroller.workbench import Workbench
from tests.qt_helpers import dispose_window


def geometry_problems(controls):
    """Check actual sibling geometry, including text with the current Qt font."""
    visible = [w for w in controls if w.isVisible()]
    for a, b in combinations(visible, 2):
        if a.parentWidget() is b.parentWidget() and a.geometry().intersects(b.geometry()):
            yield "overlap", a.geometry(), b.geometry()
    for control in visible:
        if isinstance(control, QLabel) and control.wordWrap():
            continue
        if isinstance(control, (QLabel, QCheckBox, QPushButton)):
            width = control.fontMetrics().horizontalAdvance(control.text())
            if width > control.width():
                yield "clipped", control.text(), width, control.width()


class DesktopAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        owner = self.owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.settings = QSettings(str(root / "demo.ini"), QSettings.IniFormat)
        owner.session = Mock()
        owner.verified_link = owner.tray = owner.scan_interface = None
        owner.channel_names = ("Left", "Right")
        owner.keys = owner.blink = owner.beep = owner.auto = owner.hide_on_close = False
        owner.ceiling, owner.dim_steps = 0, 16
        owner.addresses = ()
        owner.demo_enabled = True

    def show(self, dialog):
        self.addCleanup(dispose_window, dialog)
        dialog.show()
        dialog.activateWindow()
        QTest.qWait(40)
        return dialog

    def shortcut(self, dialog, index):
        key = (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4)[index - 1]
        QTest.keyClick(dialog, key, Qt.ControlModifier)
        QTest.qWait(20)

    def test_geometry_probe_detects_overlap_and_clipping(self):
        parent = self.show(QWidget())
        a, b = QLabel("Wide label", parent), QLabel("Next", parent)
        for item in (a, b):
            item.setGeometry(0, 0, 4, 22)
            item.show()
        issues = {p[0] for p in geometry_problems([a, b])}
        self.assertEqual(issues, {"clipped", "overlap"})

    def test_connection_focus_and_labels_follow_single_mode(self):
        d = self.show(Setup(self.owner))
        controls = d.body.widget().findChildren(QWidget)
        self.assertFalse(list(geometry_problems(controls)))
        for index, field in enumerate(d.fields, 1):
            self.shortcut(d, index)
            self.assertIs(d.focusWidget(), field)
            name = ("Left", "Right")[index - 1] + " monitor IPv4 address"
            self.assertEqual(field.lineEdit().accessibleName(), name)
            self.assertEqual(
                QAccessible.queryAccessibleInterface(field).text(QAccessible.Name), name
            )
        original_hint = d.fields[0].toolTip()
        d.single.setChecked(True)
        self.assertEqual(d.fields[0].toolTip(), original_hint.replace("Left monitor", "Monitor"))
        d.single.setChecked(False)
        self.assertEqual(d.fields[0].toolTip(), original_hint)
        d.single.setChecked(True)
        self.assertEqual(d.fields[0].lineEdit().accessibleName(), "Monitor IPv4 address")
        self.shortcut(d, 2)
        self.assertFalse(d.fields[1].isVisible())
        self.assertIsNone(d._scan)

    def test_preferences_distinguish_both_level_controls_and_keep_values(self):
        d = self.show(Options(self.owner))
        d.resize(540, 400)
        for i, field in enumerate((d.ceiling, d.dim, d.key_bank), 1):
            self.shortcut(d, i)
            self.assertIs(d.focusWidget(), field)
            self.assertTrue(field.accessibleName())
        steps = [b for b in d.findChildren(QPushButton) if b.text() in ("−", "+")]
        names = {QAccessible.queryAccessibleInterface(b).text(QAccessible.Name) for b in steps}
        self.assertEqual(len(names), 4)
        self.assertTrue(all("0.5 dB" in name for name in names))
        self.assertEqual((d.ceiling.value(), d.dim.value()), (0, 8))

    def test_appearance_shortcuts_in_a_short_window(self):
        d = self.show(DesktopOptions(self.owner))
        d.resize(430, 340)
        prior = [b.currentText() for b in d.boxes]
        for index, field in enumerate(d.boxes, 1):
            self.shortcut(d, index)
            self.assertIs(d.focusWidget(), field)
            viewport = d.body.viewport()
            self.assertTrue(viewport.rect().contains(field.mapTo(viewport, field.rect().center())))
        self.assertFalse(list(geometry_problems(d.body.widget().findChildren(QWidget))))
        self.assertEqual([b.currentText() for b in d.boxes], prior)

    def test_workbench_keyboard_uses_available_pages_only(self):
        d = self.show(Workbench(self.owner))
        for index in (4, 2, 1, 3):
            self.shortcut(d, index)
            self.assertEqual(d.tabs.currentIndex(), index - 1)
            self.assertTrue(d.tabs.tabBar().accessibleTabName(index - 1))
        self.assertTrue(all(b.accessibleName() for b in d.findChildren(QComboBox)))
        self.assertIsNone(d.rehearsal.job)

    def test_rehearsal_ceiling_list_fits_and_escape_keeps_choice(self):
        d = self.show(Workbench(self.owner))
        self.shortcut(d, 4)
        box = d.rehearsal.ceiling
        seen = box.currentIndex()
        box.setFocus()
        QTest.keyClick(box, Qt.Key_F4)
        QTest.qWait(35)
        view = box.view()
        try:
            self.assertTrue(view.isVisible())
            area = view.viewport().rect()
            row = view.visualRect(view.currentIndex())
            self.assertGreaterEqual(row.height(), view.fontMetrics().height())
            self.assertLessEqual(area.height(), 8 * row.height())
            self.assertTrue(area.contains(row), (area, row))
            self.assertGreater(view.verticalScrollBar().maximum(), 0)
            QTest.keyClick(view, Qt.Key_End)
            QTest.keyClick(view, Qt.Key_Escape)
            QTest.qWait(20)
            self.assertFalse(view.isVisible())
            self.assertEqual(box.currentIndex(), seen)
            self.assertIs(d.focusWidget(), box)
        finally:
            box.hidePopup()

    def test_long_choice_uses_more_room_than_the_field(self):
        box = ChoiceBox("Profile")
        box.addItems(["One", "A longer example title"])
        box.setFixedWidth(105)
        self.show(box)
        box.move(QPoint(12, 12))
        box.showPopup()
        try:
            QTest.qWait(40)
            view = box.view()
            available = view.viewport().width()
            required = view.fontMetrics().horizontalAdvance(box.itemText(1)) + 16
            self.assertGreaterEqual(
                available, min(required, box.screen().availableGeometry().width() - 6)
            )
        finally:
            box.hidePopup()

    def test_pending_status_and_elapsed_times_are_independent_of_result(self):
        progress = TaskProgress("Rehearsal")
        self.addCleanup(dispose_window, progress)
        times = JobTimes(requested=10.0)
        with patch("adamcontroller.taskprogress.perf_counter", side_effect=[10, 11, 18, 19, 19.25]):
            progress.watch(times)
            self.assertIn("Queued", progress.text())
            times.begin()
            progress.refresh()
            self.assertIn("Still waiting", progress.text())
            times.end()
            progress.finish()
        self.assertIn("Queue 1000 ms · Work 8000 ms · Delivery 250 ms", progress.text())
        self.assertFalse(progress.timer.isActive())
        self.assertNotIn("success", progress.text().lower())
