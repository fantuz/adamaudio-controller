import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.integrity import write_manifest
from adamcontroller.readinessui import Readiness


class ReadinessDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dialog = Readiness()
        self.addCleanup(self.dialog.close)
        self.dialog.show()
        self.app.processEvents()

    def wait(self, page):
        deadline = time.monotonic() + 8
        while page.busy and time.monotonic() < deadline:
            time.sleep(0.01)
            self.app.processEvents()
        self.assertFalse(page.busy)

    def test_keyboard_export_and_refuse_overwrite(self):
        page = self.dialog.checks
        self.assertFalse(page.export.isEnabled())
        self.assertIs(self.dialog.focusWidget(), page.run_button)
        QTest.keyClick(page.run_button, Qt.Key_Space)
        self.wait(page)
        self.assertEqual(page.grid.rowCount(), 11)
        self.assertEqual(page.grid.item(10, 1).text(), "Studio review")
        self.assertIn("11 of 11", page.status.text())
        file = self.folder / "report.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(file), "")):
            page.export.click()
            self.assertEqual(json.loads(file.read_bytes()), page.report)
            file.write_text("preserve")
            page.export.click()
            self.assertEqual(file.read_text(), "preserve")
            self.assertIn("new filename", page.notice.text())

    def test_damaged_installation_and_recheck(self):
        self.dialog.tabs.setCurrentIndex(1)
        page = self.dialog.install
        for filename in (
            "ADAM Controller.exe",
            "adamctl.exe",
            "_internal/LICENSE",
            "_internal/licenses/Versions.txt",
        ):
            path = self.folder / filename
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"test")
        write_manifest(self.folder, "windows")
        path.write_bytes(b"lost")
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.folder)):
            page.choose.click()
            self.wait(page)
            self.assertIn("DAMAGED", page.status.text())
            self.assertEqual(page.grid.item(0, 0).text(), "Changed")
            self.assertNotIn(str(self.folder), json.dumps(page.report))
            path.write_bytes(b"test")
            page.choose.click()
            self.wait(page)
            self.assertIn("OK", page.status.text())
            self.assertEqual(page.grid.rowCount(), 0)

    def test_background_check_isolated_failure_and_retry(self):
        page = self.dialog.checks
        gate = Event()

        def slow():
            gate.wait(4)
            raise ValueError("private")

        page.start(slow)
        try:
            self.assertFalse(page.run_button.isEnabled())
            page.start(lambda: self.fail("parallel job"))
            self.dialog.tabs.setCurrentIndex(1)
            self.assertEqual(self.dialog.tabs.currentIndex(), 1)
        finally:
            gate.set()
        self.wait(page)
        self.assertFalse(page.export.isEnabled())
        self.assertNotIn("private", page.status.text())
        self.assertTrue(page.run_button.isEnabled())
        page.run_button.click()
        self.wait(page)
        self.assertTrue(page.export.isEnabled())
