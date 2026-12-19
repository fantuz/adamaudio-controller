"""File and active-reading workflows with no real monitor or file chooser."""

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

from adamcontroller.inventory import Inventory
from adamcontroller.inventorycompareui import ComparisonDialog
from adamcontroller.inventorydiff import compare_reports
from adamcontroller.inventoryui import InventoryDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance
from tests.test_inventory import sample
from tests.test_inventorydiff import changed, observations


class CompareUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for target in ("socket.socket", "adamcontroller.session.Speaker"):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = self.file("base", observations(sample(), sample()))
        self.later = self.file("later", observations(sample(), changed()))
        self.now = 0
        self.current = Inventory(1, clock=lambda: self.now)
        self.current.finish(self.current.begin(0), sample())

    def file(self, name, doc):
        path = self.folder / f"{name}.json"
        path.write_text(json.dumps(doc), encoding="utf8")
        return path

    def open(self, current=None):
        panel = ComparisonDialog(None, current)
        self.addCleanup(dispose_window, panel)
        panel.resize(500, 460)
        panel.show()
        self.app.processEvents()
        return panel

    def choose(self, button, path):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            button.setFocus()
            QTest.keyClick(button, Qt.Key_Space)
            self.app.processEvents()

    def test_archive_only_with_keyboard_and_independent_columns(self):
        panel = self.open()
        self.assertFalse(panel.export.isEnabled())
        self.assertFalse(panel.use_current.isVisible())
        self.choose(panel.before, self.base)
        self.assertFalse(panel.export.isEnabled())
        self.choose(panel.after, self.later)
        self.assertEqual(
            panel.report,
            compare_reports(observations(sample(), sample()), observations(sample(), changed())),
        )
        self.assertIn("Match", panel.pages[0].summary.text())
        panel.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertIn("Changed", panel.pages[1].summary.text())
        self.assertIn("0x10443106", panel.pages[1].cells["after", 2].text())
        self.assertTrue(panel.export.isEnabled())
        self.assertFalse(panel.timer.isActive())
        for control in (panel.before, panel.after, panel.export, panel.close_button):
            self.assertTrue(panel.rect().contains(control.geometry()))
        QTest.keyClick(panel, Qt.Key_Escape)
        self.assertFalse(panel.isVisible())

    def test_failed_load_and_cancel_preserve_previous_pair_and_allow_recovery(self):
        panel = self.open(self.current)
        self.choose(panel.before, self.base)
        good = panel.report
        self.choose(panel.after, self.file("private", {"name": "PRIVATE"}))
        self.assertIn("unchanged", panel.notice.text())
        self.assertNotIn("PRIVATE", panel.notice.text())
        self.assertTrue(panel.follow)
        self.choose(panel.before, "")
        self.assertEqual(panel.report, good)
        self.choose(panel.after, self.later)
        self.assertFalse(panel.follow)
        self.assertFalse(panel.timer.isActive())
        self.assertEqual(panel.report["slots"][1]["application"], "changed")
        panel.use_current.click()
        self.assertTrue(panel.timer.isActive())
        self.assertEqual(panel.report, good)
        panel.reject()
        self.assertFalse(panel.timer.isActive())

    def test_light_desktop_tabs_and_summary_stay_readable(self):
        panel = self.open()
        palette = QPalette()
        for role in (QPalette.Base, QPalette.Window, QPalette.Button):
            palette.setColor(role, QColor("white"))
        panel.setPalette(palette)
        panel.setStyleSheet(STYLE)
        self.choose(panel.before, self.base)
        self.choose(panel.after, self.later)
        bar = panel.tabs.tabBar()
        for index in (0, 1):
            panel.tabs.setCurrentIndex(index)
            self.app.processEvents()
            image = panel.grab().toImage()

            def contrast(point, foreground):
                bg = image.pixelColor(point * image.devicePixelRatio())
                dark, light = sorted((luminance(QColor(foreground)), luminance(bg)))
                ratio = (light + 0.05) / (dark + 0.05)
                self.assertGreaterEqual(ratio, 4.5, (index, point, bg.name(), foreground))

            for position in (0, 1):
                rect = bar.tabRect(position)
                padding = QPoint(rect.left() + 7, rect.center().y())
                contrast(bar.mapTo(panel, padding), "#6be6bc" if position == index else "#bac7d7")
            summary = panel.pages[index].summary
            contrast(summary.mapTo(panel, QPoint(2, -2)), "#edf2f9")

    def test_expiry_in_save_chooser_and_protected_paths(self):
        panel = self.open(self.current)
        self.choose(panel.before, self.base)
        self.assertEqual(panel.report["slots"][0]["application"], "match")
        path = self.folder / "report.json"

        def expire(*args, **kwargs):
            self.now = 60
            return str(path), ""

        with patch.object(QFileDialog, "getSaveFileName", side_effect=expire):
            panel.export.click()
            content = path.read_bytes()
            self.assertEqual(json.loads(content), panel.report)
            self.assertEqual(panel.report["slots"][0]["application"], "unknown")
            self.assertIn("Stale", panel.pages[0].cells["after", 1].text())
            self.current.finish(self.current.begin(0), changed())
            panel.export.click()
            self.assertIn("protected", panel.notice.text())
            self.assertEqual(content, path.read_bytes())
            self.assertEqual(panel.report["slots"][0]["application"], "changed")

    def test_inventory_button_passes_only_the_active_inventory(self):
        owner = InventoryDialog(None, self.current, demo=True)
        self.addCleanup(dispose_window, owner)
        with patch("adamcontroller.inventorycompareui.show_comparison") as show:
            owner.compare.click()
            show.assert_called_once_with(owner, self.current)
            owner.example.click()
            owner.compare.click()
            self.assertIsNot(owner.current, self.current)
            show.assert_called_with(owner, owner.current)
        self.assertEqual(self.current.report(), observations(sample()))
