"""Verification planning stays offline and never qualifies a physical operation."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.theme import STYLE
from adamcontroller.verificationplan import build_plan, demo_reports, format_plan
from adamcontroller.verificationplanui import VerificationPlanDialog
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance


class VerificationPlanUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        self.before, self.after = demo_reports()
        self.baseline = self.file("baseline", self.before)
        self.followup = self.file("followup", self.after)

    def file(self, name, content):
        path = self.folder / f"PRIVATE-{name}.json"
        path.write_text(json.dumps(content), encoding="utf8")
        return path

    def open(self, *, demo=False):
        dialog = VerificationPlanDialog(None, demo=demo)
        self.addCleanup(dispose_window, dialog)
        dialog.setStyleSheet(STYLE)
        dialog.resize(500, 460)
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.hardware.isVisible())
        self.assertEqual(dialog.hardware.accessibleName(), "Hardware NOT RUN")
        return dialog

    def press(self, control):
        self.assertTrue(control.isEnabled())
        self.assertTrue(control.isVisible())
        control.setFocus()
        QTest.keyClick(control, Qt.Key_Space)
        self.app.processEvents()

    def choose(self, control, path, *, save=False):
        method = "getSaveFileName" if save else "getOpenFileName"
        with patch.object(QFileDialog, method, return_value=(str(path), "")) as picker:
            self.press(control)
        picker.assert_called_once()

    def test_start_without_demo_and_open_a_single_baseline(self):
        dialog = self.open()
        self.assertFalse(dialog.sample.isVisible())
        dialog.sample.click()
        self.assertIsNone(dialog.plan)
        for control in (
            dialog.followup, dialog.remove_followup, dialog.export_text, dialog.export_json
        ):
            self.assertFalse(control.isEnabled())
        self.choose(dialog.baseline, "")
        self.assertIsNone(dialog.plan)
        single = self.before | {"slots": self.before["slots"][:1]}
        self.choose(dialog.baseline, self.file("one", single))
        self.assertEqual(dialog.plan, build_plan(single))
        self.assertEqual(dialog.tabs.count(), 1)
        self.assertIn("Baseline only", dialog.progress.text())
        self.assertTrue(dialog.followup.isEnabled())
        self.assertTrue(dialog.export_json.isEnabled())
        self.assertTrue(dialog.export_text.isEnabled())
        QTest.keyClick(dialog, Qt.Key_Escape)
        self.assertFalse(dialog.isVisible())

    def test_keyboard_review_is_independent_and_preserves_focus(self):
        dialog = self.open(demo=True)
        self.press(dialog.sample)
        self.assertEqual(dialog.plan, build_plan(self.before, self.after))
        left, right = [slot["steps"][0]["id"] for slot in dialog.plan["slots"]]
        reviewed = dialog.choices[left]["reviewed"]
        self.press(reviewed)
        self.assertTrue(reviewed.isChecked())
        self.assertIs(dialog.focusWidget(), reviewed)
        self.assertEqual(dialog.reviews, {left: "reviewed"})
        QTest.keyClick(dialog.tabs, Qt.Key_Tab, Qt.ControlModifier)
        self.app.processEvents()
        self.assertEqual(dialog.tabs.currentIndex(), 1)
        self.assertTrue(dialog.choices[right]["pending"].isChecked())
        self.press(dialog.choices[right]["attention"])
        self.assertEqual(dialog.reviews, {left: "reviewed", right: "attention"})
        self.assertIn("1 reviewed", dialog.progress.text())
        self.assertIn("1 attention", dialog.progress.text())
        self.assertEqual(dialog.plan, build_plan(self.before, self.after, reviews=dialog.reviews))
        self.press(dialog.choices[right]["pending"])
        self.assertEqual(dialog.reviews, {left: "reviewed"})
        self.assertEqual(dialog.plan["hardware"], "NOT RUN")
        self.assertTrue(dialog.hardware.isVisible())

    def test_replacing_inputs_or_removing_followup_clears_marks(self):
        dialog = self.open()
        self.choose(dialog.baseline, self.baseline)
        for control, path, expected in (
            (dialog.followup, self.followup, build_plan(self.before, self.after)),
            (dialog.followup, self.baseline, build_plan(self.before, self.before)),
            (dialog.remove_followup, None, build_plan(self.before)),
            (dialog.followup, self.followup, build_plan(self.before, self.after)),
            (dialog.baseline, self.followup, build_plan(self.after)),
        ):
            self.press(next(iter(dialog.choices.values()))["reviewed"])
            self.assertTrue(dialog.reviews)
            if path is None:
                self.press(control)
            else:
                self.choose(control, path)
            self.assertEqual(dialog.reviews, {})
            self.assertEqual(dialog.plan, expected)
            self.assertTrue(all(buttons["pending"].isChecked() for buttons in dialog.choices.values()))
        self.assertIsNone(dialog.after)

    def test_bad_file_and_cancel_preserve_previous_reviews_then_recover(self):
        dialog = self.open(demo=True)
        self.press(dialog.sample)
        key = next(iter(dialog.choices))
        self.press(dialog.choices[key]["attention"])
        original = dialog.plan
        bad = self.file("bad", {"serial": "PRIVATE"})
        for control in (dialog.baseline, dialog.followup):
            for path in (bad, self.folder / "PRIVATE-missing.json", ""):
                self.choose(control, path)
                self.assertIs(dialog.plan, original)
                self.assertEqual(dialog.reviews, {key: "attention"})
                self.assertTrue(dialog.choices[key]["attention"].isChecked())
                self.assertIn("unchanged", dialog.notice.text())
                self.assertNotIn("PRIVATE", dialog.notice.text())
        self.choose(dialog.baseline, self.followup)
        self.assertEqual(dialog.plan, build_plan(self.after))
        self.assertFalse(dialog.reviews)
        self.assertNotIn("unchanged", dialog.notice.text())

    def test_new_json_and_text_exports_only_with_safe_errors(self):
        dialog = self.open()
        self.choose(dialog.baseline, self.baseline)
        self.choose(dialog.followup, self.followup)
        self.press(next(iter(dialog.choices.values()))["reviewed"])
        original = self.baseline.read_bytes()
        self.choose(dialog.export_json, self.baseline, save=True)
        self.assertIn("protected", dialog.notice.text())
        self.assertEqual(self.baseline.read_bytes(), original)
        self.choose(dialog.export_text, self.folder / "PRIVATE" / "missing.txt", save=True)
        self.assertIn("another location", dialog.notice.text())
        self.assertNotIn("PRIVATE", dialog.notice.text())
        self.choose(dialog.export_text, "", save=True)
        output = self.folder / "plan.json"
        printable = self.folder / "plan.txt"
        self.choose(dialog.export_json, output, save=True)
        self.choose(dialog.export_text, printable, save=True)
        data = output.read_text(encoding="utf8")
        report = printable.read_text(encoding="utf8")
        self.assertEqual(json.loads(data), dialog.plan)
        self.assertEqual(report.strip(), format_plan(dialog.plan).strip())
        self.assertNotIn("PRIVATE", data + report + dialog.notice.text())
        self.assertEqual(dialog.plan["hardware"], "NOT RUN")

    def test_narrow_light_desktop_preserves_tab_contrast_and_scrolling(self):
        dialog = self.open(demo=True)
        palette = QPalette()
        for role in (QPalette.Base, QPalette.Window, QPalette.Button):
            palette.setColor(role, QColor("white"))
        dialog.setPalette(palette)
        self.press(dialog.sample)
        for item in (dialog.baseline, dialog.sample, dialog.hardware, dialog.export_json):
            self.assertTrue(dialog.rect().contains(item.geometry()))
        bar = dialog.tabs.tabBar()
        for page in (0, 1):
            dialog.tabs.setCurrentIndex(page)
            self.app.processEvents()
            image = dialog.grab().toImage()
            for index in (0, 1):
                rect = bar.tabRect(index)
                point = bar.mapTo(dialog, QPoint(rect.left() + 7, rect.center().y()))
                bg = image.pixelColor(point * image.devicePixelRatio())
                fg = QColor("#6be6bc" if index == page else "#bac7d7")
                dark, light = sorted((luminance(fg), luminance(bg)))
                self.assertGreaterEqual((light + 0.05) / (dark + 0.05), 4.5)
            scroll = dialog.tabs.currentWidget()
            last = dialog.plan["slots"][page]["steps"][-1]["id"]
            target = dialog.choices[last]["reviewed"]
            scroll.ensureWidgetVisible(target)
            self.app.processEvents()
            self.assertTrue(target.visibleRegion().contains(target.rect().center()))
            self.press(target)
            self.assertEqual(dialog.reviews[last], "reviewed")
