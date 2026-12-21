"""Exercise the themed Multi-position EQ popups, including their last rows (#181)."""

import os
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.multieq import STANDARD, example
from adamcontroller.multiequi import MultiEQDialog
from adamcontroller.project import Settings
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class MultiEQPopups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication([])
            app.setStyle("Fusion")
        cls.app = app
        cls.addClassCleanup(app.setStyleSheet, app.styleSheet())
        app.setStyleSheet(STYLE)

    def dialog(self, curves=()):
        for target in ("socket.socket", "adamcontroller.audioio.audio_api"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        dialog = MultiEQDialog(None, curves, Settings())
        self.addCleanup(dispose_window, dialog)
        dialog.move(4, 2)
        dialog.show()
        dialog.activateWindow()
        QTest.qWait(40)
        return dialog

    def open_list(self, box, *, mouse=False):
        self.addCleanup(box.hidePopup)
        box.setFocus()
        if mouse:
            QTest.mouseClick(box, Qt.LeftButton)
        else:
            QTest.keyClick(box, Qt.Key_F4)
        QTest.qWait(35)
        view = box.view()
        self.assertTrue(view.isVisible())
        return view

    def check_rows(self, box, view):
        area = view.viewport().rect()
        metrics = view.fontMetrics()
        available = view.screen().availableGeometry().width() - 6
        for i in range(box.count()):
            row = view.visualRect(view.model().index(i, 0))
            self.assertGreaterEqual(row.top(), area.top(), box.itemText(i))
            self.assertLessEqual(row.bottom(), area.bottom(), box.itemText(i))
            self.assertGreaterEqual(row.height(), metrics.height())
            width = metrics.horizontalAdvance(box.itemText(i)) + 16
            self.assertGreaterEqual(area.width(), min(width, available))
        self.assertEqual(view.verticalScrollBar().maximum(), 0)

    def exercise_examples(self, mouse):
        dialog = self.dialog()
        for box, count in ((dialog.source, 4), (dialog.profile, 2)):
            with self.subTest(field=box.accessibleName()):
                self.assertEqual(box.count(), count)
                self.assertEqual(box.currentIndex(), 0)
                view = self.open_list(box, mouse=mouse)
                self.check_rows(box, view)
                if mouse:
                    row = view.visualRect(view.model().index(count - 1, 0))
                    # Qt initially filters a release from the click that opened the list.
                    QTest.qWait(self.app.doubleClickInterval() + 30)
                    QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=row.center())
                else:
                    QTest.keyClick(view, Qt.Key_End)
                    QTest.keyClick(view, Qt.Key_Return)
                QTest.qWait(20)
                self.assertFalse(view.isVisible())
                self.assertEqual(box.currentIndex(), count - 1)
                result = dialog.result
                self.assertEqual(len(result.positions), 5)
                self.assertEqual(result.profile, dialog.profile.currentText())
                view = self.open_list(box, mouse=mouse)
                self.check_rows(box, view)
                QTest.keyClick(view, Qt.Key_Home)
                self.assertEqual(view.currentIndex().row(), 0)
                QTest.keyClick(view, Qt.Key_Escape)
                QTest.qWait(20)
                self.assertFalse(view.isVisible())
                self.assertIs(dialog.focusWidget(), box)
                self.assertEqual(box.currentIndex(), count - 1)
                self.assertIs(dialog.result, result)
        self.assertEqual(dialog.result.profile, STANDARD)
        self.assertIn("20 cm right", dialog.warning.text())

    def test_keyboard_selection_and_reopen(self):
        self.exercise_examples(mouse=False)

    def test_pointer_selection_and_reopen(self):
        self.exercise_examples(mouse=True)

    def test_many_project_groups_scroll_to_whole_rows(self):
        pair = example()[:2]
        curves = [replace(c, tag=f"Group {i}") for i in range(10) for c in pair]
        box = self.dialog(curves).source
        self.assertEqual(box.count(), 14)
        view = self.open_list(box)
        self.assertGreater(view.verticalScrollBar().maximum(), 0)
        self.assertLessEqual(view.window().width(), view.screen().availableGeometry().width())
        for key, expected in ((Qt.Key_End, 13), (Qt.Key_Home, 0)):
            QTest.keyClick(view, key)
            QTest.qWait(20)
            self.assertEqual(view.currentIndex().row(), expected)
            row = view.visualRect(view.currentIndex())
            area = view.viewport().rect()
            self.assertLessEqual(area.height(), 8 * row.height())
            self.assertGreaterEqual(row.top(), area.top())
            self.assertLessEqual(row.bottom(), area.bottom())
        QTest.keyClick(view, Qt.Key_Escape)
        self.assertEqual(box.currentIndex(), 0)
