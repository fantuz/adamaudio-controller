"""Check the same themed popup geometry across controller features."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller import (
    audioui,
    bassui,
    libraryui,
    projectui,
    rehearsalui,
    roomui,
    studioui,
    surveyui,
)
from adamcontroller.desktopcontrols import ChoiceBox
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


def fields():
    items = ("Before", "After", "Change", "Five positions conflict")
    for factory in (audioui._selector, projectui._select):
        box = factory("Group")
        box.addItems(items)
        yield factory.__module__, box
    for factory in (
        studioui._choose,
        roomui._combo,
        bassui._choice,
        libraryui._choice,
        surveyui._choices,
        rehearsalui._choice,
    ):
        yield factory.__module__, factory("Group", items)


def clipped_rows(view, area=None):
    """Report even a one-pixel partial row, ignoring fully scrolled-out items."""
    if area is None:
        area = view.viewport().rect()
    for i in range(view.model().rowCount()):
        index = view.model().index(i, 0)
        rect = view.visualRect(index)
        if rect.intersects(area) and not area.contains(rect):
            yield i


class DesktopChoices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def place(self, box):
        parent = QWidget()
        self.addCleanup(dispose_window, parent)
        box.setParent(parent)
        parent.resize(210, 86)
        box.setFixedWidth(155)
        box.move(14, 20)
        # A keyboard-only comparison must not open the list under the pointer.
        # Qt can highlight a hovered row without committing a different choice.
        screen = parent.screen().availableGeometry()
        pointer = QCursor.pos()
        x = screen.left() + 8 if pointer.x() >= screen.center().x() else screen.right() - 240
        y = screen.top() + 8 if pointer.y() >= screen.center().y() else screen.bottom() - 120
        parent.move(x, y)
        parent.show()
        parent.activateWindow()
        box.setFocus()
        self.assertTrue(QTest.qWaitForWindowExposed(parent, 1500))
        QTest.qWait(25)

    def open_list(self, box):
        QTest.keyClick(box, Qt.Key_F4)
        self.addCleanup(box.hidePopup)
        view = box.view()
        self.assertTrue(QTest.qWaitForWindowExposed(view.window(), 1500))
        QTest.qWait(35)
        self.assertTrue(view.isVisible())
        self.assertEqual(view.accessibleName(), box.accessibleName())
        self.assertEqual(list(clipped_rows(view)), [])
        return view

    def test_short_lists_and_preview_stability(self):
        for area, box in fields():
            with self.subTest(area=area):
                self.place(box)
                for expected in (0, 3):
                    view = self.open_list(box)
                    self.assertEqual(view.verticalScrollBar().maximum(), 0)
                    metrics = view.fontMetrics()
                    for i in range(box.count()):
                        row = view.visualRect(view.model().index(i, 0))
                        self.assertTrue(view.viewport().rect().contains(row))
                        self.assertGreaterEqual(row.height(), metrics.height())
                        self.assertGreaterEqual(
                            row.width(), metrics.horizontalAdvance(box.itemText(i)) + 16
                        )
                    before = view.viewport().grab().toImage()
                    self.assertFalse(before.isNull())
                    highlight = view.currentIndex().row()
                    QTest.qWait(35)
                    self.assertEqual(
                        (highlight, view.currentIndex().row()),
                        (expected, expected),
                        f"Highlight changed, hover={view.viewport().underMouse()}",
                    )
                    self.assertEqual(before, view.viewport().grab().toImage())
                    self.assertEqual(box.currentIndex(), expected)
                    QTest.keyClick(view, Qt.Key_Home if expected else Qt.Key_End)
                    QTest.keyClick(view, Qt.Key_Escape if expected else Qt.Key_Return)
                    QTest.qWait(20)
                    self.assertFalse(view.isVisible())
                    self.assertEqual(box.currentIndex(), 3)
                    self.assertIs(box.window().focusWidget(), box)

    def test_whole_pages_and_limits(self):
        for count in (1, 8, 9, 32):
            with self.subTest(count=count):
                box = ChoiceBox("Choices")
                box.addItems([str(i) for i in range(count)])
                self.place(box)
                view = self.open_list(box)
                self.assertEqual(view.verticalScrollBar().maximum() > 0, count > 8)
                for key in (Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Home):
                    QTest.keyClick(view, key)
                    QTest.qWait(20)
                    self.assertEqual(list(clipped_rows(view)), [])
                    self.assertTrue(
                        view.viewport().rect().contains(view.visualRect(view.currentIndex()))
                    )
                QTest.keyClick(view, Qt.Key_Escape)
                self.assertEqual(box.currentIndex(), 0)

    def test_probe_catches_partial_bottom_row(self):
        box = ChoiceBox("Partial")
        box.addItems(["One", "Two"])
        self.place(box)
        view = self.open_list(box)
        area = view.viewport().rect()
        area.setBottom(view.visualRect(view.model().index(1, 0)).bottom() - 1)
        self.assertEqual(list(clipped_rows(view, area)), [1])

    def test_empty_disabled_and_editable(self):
        box = ChoiceBox("Saved address")
        self.place(box)
        box.showPopup()
        self.assertFalse(box.view().isVisible())
        box.addItems(["One", "Two"])
        box.setDisabled(True)
        box.showPopup()
        self.assertFalse(box.view().isVisible())
        box.setEnabled(True)
        box.setEditable(True)
        box.setEditText("Draft")
        box.setFocus()
        view = self.open_list(box)
        QTest.keyClick(view, Qt.Key_End)
        QTest.keyClick(view, Qt.Key_Escape)
        self.assertEqual(box.currentText(), "Draft")
