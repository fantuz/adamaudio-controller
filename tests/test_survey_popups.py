"""Exercise the open Capture lists in the desktop theme (#65)."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller import survey, surveyio
from adamcontroller.surveyui import SurveyDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class SurveyPopups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if cls.app is None:
            cls.app = QApplication([])
            cls.app.setStyle("Fusion")
        # Match the app-wide theme before the boxes create their delegates.
        # The platform default alone can hide the clipped-row regression.
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for path in (
            "adamcontroller.audioio.audio_api",
            "adamcontroller.phone.PhoneServer.start",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
        ):
            guard = self.enterContext(patch(path, side_effect=AssertionError(path)))
            self.addCleanup(guard.assert_not_called)
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.demo_enabled = True
        d = self.dialog = SurveyDialog(owner)
        self.addCleanup(dispose_window, d)
        d.resize(1000, 723)
        d.move(6, 2)
        d.show()
        d.activateWindow()
        QTest.qWait(40)
        if "SURVEY_TEST_SCALE" in os.environ:
            self.assertAlmostEqual(d.devicePixelRatioF(), float(os.environ["SURVEY_TEST_SCALE"]))
        self.assertTrue(d.example.isEnabled())
        self.assertTrue(d.example.isVisible())
        self.assertEqual(d.mode.currentText(), "Check")
        self.assertFalse(d.zone.isEnabled())
        self.assertEqual(d.zone.currentText(), "Seat")

    def fields(self):
        d = self.dialog
        d.mode.setCurrentText("Guided")
        yield d.mode, "mode", list(survey.LOCATIONS)
        for mode in ("Guided", "Roaming"):
            d.mode.setCurrentText(mode)
            yield d.zone, "zone", list(survey.LOCATIONS[mode])
        yield d.side, "side", ["Left", "Right"]
        yield d.stage, "stage", list(survey.STAGES)

    def open_list(self, box):
        box.setFocus()
        box.showPopup()
        QTest.qWait(30)
        view = box.view()
        self.assertTrue(view.isVisible())
        return view

    def check_closed(self, box, expected):
        QTest.qWait(15)
        self.assertFalse(box.view().isVisible())
        d = self.dialog
        self.assertIs(d.focusWidget(), box)
        self.assertEqual(d.task(), expected)
        self.assertEqual(d.player.task, expected)
        self.assertEqual(d.phone.task, expected)
        self.assertFalse(d.player.active)
        self.assertIsNone(d.phone.server)
        self.assertFalse(d.rows)
        self.assertIsNone(d.job)

    def test_every_row_fits_on_open_and_escape_preserves_selection(self):
        for box, field, labels in self.fields():
            self.assertEqual([box.itemText(i) for i in range(box.count())], labels)
            for start in sorted({0, len(labels) // 2, len(labels) - 1}):
                with self.subTest(field=field, choices=labels, start=start):
                    box.setCurrentIndex(start)
                    previous = self.dialog.task()
                    view = self.open_list(box)
                    try:
                        area = view.viewport().rect()
                        for i, label in enumerate(labels):
                            index = view.model().index(i, 0)
                            rect = view.visualRect(index)
                            self.assertGreaterEqual(rect.top(), area.top(), label)
                            self.assertLessEqual(rect.bottom(), area.bottom(), label)
                            self.assertGreaterEqual(rect.height(), view.fontMetrics().height())
                            self.assertGreaterEqual(
                                area.width(), view.fontMetrics().horizontalAdvance(label) + 16
                            )
                        self.assertEqual(view.verticalScrollBar().maximum(), 0)
                        self.assertEqual(view.horizontalScrollBar().maximum(), 0)
                        QTest.keyClick(view, Qt.Key_Home if start else Qt.Key_End)
                        self.assertNotEqual(view.currentIndex().row(), start)
                        QTest.keyClick(view, Qt.Key_Escape)
                        self.check_closed(box, previous)
                    finally:
                        box.hidePopup()

    def test_keyboard_and_pointer_reach_final_choice_and_update_target(self):
        for box, field, labels in self.fields():
            for method in ("key", "pointer"):
                with self.subTest(field=field, choices=labels, method=method):
                    box.setCurrentIndex(0)
                    target = self.dialog.task()
                    target[field] = labels[-1]
                    if field == "mode":
                        target["zone"] = survey.LOCATIONS[labels[-1]][0]
                    view = self.open_list(box)
                    try:
                        if method == "key":
                            QTest.keyClick(view, Qt.Key_End)
                            QTest.keyClick(view, Qt.Key_Return)
                        else:
                            index = view.model().index(len(labels) - 1, 0)
                            position = view.visualRect(index).center()
                            self.assertTrue(view.viewport().rect().contains(position))
                            QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=position)
                        self.check_closed(box, surveyio.target(**target))
                    finally:
                        box.hidePopup()
