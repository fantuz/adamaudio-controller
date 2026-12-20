"""Exercise all qualification selectors in the running app's theme (#150)."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller.qualification import CASES, PHASES
from adamcontroller.qualificationui import show_qualification
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_qualification import PAIR


class QualificationPopups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if cls.app is None:
            cls.app = QApplication([])
            cls.app.setStyle("Fusion")
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.live = False
        owner.pair = PAIR
        d = self.dialog = show_qualification(owner)
        QWidget.move(d, 6, 2)
        QTest.qWait(40)
        if "QUALIFICATION_TEST_SCALE" in os.environ:
            self.assertAlmostEqual(
                d.devicePixelRatioF(), float(os.environ["QUALIFICATION_TEST_SCALE"])
            )
        self.assertIn("Hardware NOT RUN", d.mode.text())

    def selectors(self):
        d = self.dialog
        yield from (d.side, d.discovery, d.outcome, d.observed, d.format, d.phase)
        for phase in PHASES:
            d.phase.setCurrentText(phase)
            self.assertEqual(
                [d.step.itemData(i) for i in range(d.step.count())],
                [case.code for case in CASES if case.phase == phase],
            )
            yield d.step
        d.phase.setCurrentIndex(1)
        d.step.setCurrentIndex(0)
        yield d.readback

    def test_observation_interval_background_and_text(self):
        d = self.dialog
        d.phase.setCurrentIndex(1)
        d.scroll.ensureWidgetVisible(d.interval, 0, 1)
        d.interval.setValue(120)
        d.ready.setFocus()
        QTest.qWait(30)
        edit = d.interval.lineEdit()
        self.assertTrue(edit.isVisible())
        self.assertGreaterEqual(edit.width(), edit.fontMetrics().horizontalAdvance(edit.text()))
        image = edit.grab().toImage()
        samples = [
            image.pixelColor(x, y).lightness()
            for y in range(image.height())
            for x in range(image.width())
        ]
        self.assertLess(sorted(samples)[len(samples) // 2], 100)
        self.assertGreater(max(samples), 160)

    def open_list(self, box):
        if box is not self.dialog.format:
            self.dialog.scroll.ensureWidgetVisible(box, 0, 1)
        box.setFocus()
        box.showPopup()
        QTest.qWait(30)
        view = box.view()
        self.assertTrue(view.isVisible())
        return view

    def check_closed(self, box, selection):
        QTest.qWait(15)
        self.assertFalse(box.view().isVisible())
        self.assertIs(self.dialog.focusWidget(), box)
        self.assertEqual(box.currentIndex(), selection)
        self.assertEqual(self.dialog.book.count, 0)

    def test_full_rows_on_first_open_and_escape_preserves_selection(self):
        for box in self.selectors():
            for start in sorted({0, box.count() // 2, box.count() - 1}):
                with self.subTest(field=box.accessibleName(), first=box.itemText(0), start=start):
                    box.setCurrentIndex(start)
                    view = self.open_list(box)
                    try:
                        area = view.viewport().rect()
                        metrics = view.fontMetrics()
                        screen_width = view.screen().availableGeometry().width()
                        for i in range(box.count()):
                            rect = view.visualRect(view.model().index(i, 0))
                            self.assertGreaterEqual(rect.top(), area.top(), box.itemText(i))
                            self.assertLessEqual(rect.bottom(), area.bottom(), box.itemText(i))
                            self.assertGreaterEqual(rect.height(), metrics.height())
                            width = metrics.horizontalAdvance(box.itemText(i)) + 16
                            self.assertGreaterEqual(area.width(), min(width, screen_width - 6))
                        self.assertEqual(view.verticalScrollBar().maximum(), 0)
                        # Sample the padding near the bottom, away from any glyphs.
                        image = view.viewport().grab().toImage()
                        self.assertFalse(image.isNull())
                        self.assertLess(image.pixelColor(4, image.height() - 3).lightness(), 128)
                        QTest.keyClick(view, Qt.Key_Home if start else Qt.Key_End)
                        self.assertNotEqual(view.currentIndex().row(), start)
                        QTest.keyClick(view, Qt.Key_Escape)
                        self.check_closed(box, start)
                    finally:
                        box.hidePopup()

    def test_select_last_and_return_to_first_with_keyboard_and_pointer(self):
        for box in self.selectors():
            for method in ("keyboard", "pointer"):
                for target in (box.count() - 1, 0):
                    with self.subTest(box=box.accessibleName(), method=method, row=target):
                        view = self.open_list(box)
                        try:
                            if method == "keyboard":
                                QTest.keyClick(view, Qt.Key_End if target else Qt.Key_Home)
                                QTest.keyClick(view, Qt.Key_Return)
                            else:
                                row = view.visualRect(view.model().index(target, 0))
                                self.assertTrue(view.viewport().rect().contains(row.center()))
                                QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=row.center())
                            self.check_closed(box, target)
                        finally:
                            box.hidePopup()

    def test_entry_count(self):
        d = self.dialog
        self.assertIn("0 entries", d.progress.text())
        for count in ("1 entry", "2 entries"):
            d.outcome.setCurrentText("NOT RUN")
            d.observed.setCurrentText("Deferred")
            d.record.click()
            self.assertIn(count + " · Unsaved", d.progress.text())
