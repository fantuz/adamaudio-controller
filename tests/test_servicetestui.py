"""No operator settings, hardware, microphone, playback or visible desktop required."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QScrollArea, QStyle, QWidget

from adamcontroller.homeassistant import home_assistant_yaml
from adamcontroller.servicetest import Package, Port, Result, Service
from adamcontroller.servicetestui import show_services
from adamcontroller.theme import STYLE
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class ServiceUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        driver = self.enterContext(
            patch("adamcontroller.audioio.audio_api", side_effect=AssertionError)
        )
        self.addCleanup(driver.assert_not_called)

    def dialog(self):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.setStyleSheet(STYLE)
        dialog = show_services(owner)
        self.addCleanup(dispose_window, dialog)
        self.app.processEvents()
        return dialog

    def wait(self, done):
        deadline = time.monotonic() + 15
        while not done() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(done())
        self.app.processEvents()

    def test_tools_and_connection_shortcut_are_passive_with_demo_off(self):
        self.enterContext(patch("adamcontroller.window.Integrations"))
        self.enterContext(patch.object(Controller, "make_tray"))
        self.enterContext(patch("adamcontroller.history._default_path", return_value=self.folder))
        settings = QSettings(str(self.folder / "empty.ini"), QSettings.IniFormat)
        with patch("socket.socket", side_effect=AssertionError):
            owner = Controller(settings=settings)
            self.addCleanup(dispose_window, owner)
            self.addCleanup(owner.shutdown)
            self.assertFalse(owner.demo_enabled)
            self.assertTrue(owner.services_action.isVisible())
            owner.services_action.trigger()
            dialog = owner.service_checks
            self.assertIsNone(dialog.job)
            self.assertFalse(dialog.save_button.isEnabled())
            owner.connections_action.trigger()
            shortcut = next(
                b
                for b in owner.connection_checks.findChildren(QPushButton)
                if b.text().startswith("Services ")
            )
            shortcut.click()
            self.assertIs(owner.service_checks, dialog)
            self.assertIsNone(owner.connection_checks.phone.server)
            dialog.close()
            self.assertIsNone(owner.service_checks)
            self.assertFalse(owner.demo_enabled)
            self.assertIsNone(owner.pair)

    def test_complete_run_responsive_details_scroll_and_export(self):
        dialog = self.dialog()
        dialog.resize(750, 550)
        dialog.ports[Service.LOCAL].setValue(8766)
        pending = []
        dialog.run_button.click()
        QTimer.singleShot(0, dialog, lambda: pending.append(dialog.job is not None))
        self.assertFalse(dialog.save_button.isEnabled())
        self.assertFalse(dialog.run_button.isEnabled())
        self.wait(lambda: dialog.job is None)
        self.assertEqual(pending, [True])
        self.assertFalse(dialog.timer.isActive())
        self.assertEqual(set(dialog.checks), set(Service))
        self.assertIn("free, distinct ports", dialog.note.text())
        self.assertIs(dialog.checks[Service.LOCAL].port, Port.DUPLICATE)
        for service, select in zip(Service, dialog.selection.buttons(), strict=True):
            self.assertIs(dialog.checks[service].result, Result.PASSED)
            select.click()
            self.assertIn(service.value, dialog.details.text())
            self.assertIn("expires", dialog.details.text())
            self.assertIn("SHA-256", dialog.details.text())
            self.assertIn(
                dialog.checks[service].certificate.fingerprint,
                dialog.details.text().replace(" ", ""),
            )
        for size in ((810, 635), (510, 390)):
            dialog.resize(*size)
            self.app.processEvents()
            scroll = dialog.findChild(QScrollArea)
            bar = scroll.verticalScrollBar()
            self.assertEqual(
                bar.style().styleHint(QStyle.SH_Widget_Animation_Duration, None, bar), 0
            )
            self.assertFalse(scroll.widget().autoFillBackground())
            self.assertFalse(scroll.viewport().autoFillBackground())
            for item in [*dialog.ports.values(), dialog.open_button, dialog.details]:
                scroll.ensureWidgetVisible(item, 0, 0)
                self.app.processEvents()
                center = item.mapTo(scroll.viewport(), item.rect().center())
                self.assertTrue(scroll.viewport().rect().contains(center))
            dialog.run_button.setFocus()
            self.app.processEvents()
            before = dialog.grab().toImage()
            for _ in range(3):
                self.app.processEvents()
                self.assertEqual(dialog.grab().toImage(), before)
        report = self.folder / "new.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(report), "")):
            dialog.save_button.click()
            self.assertEqual(len(json.loads(report.read_text())["checks"]), 4)
            dialog.save_button.click()
            self.assertIn("new file", dialog.note.text())
        dialog.ports[Service.LOCAL].setValue(8765)
        self.assertFalse(dialog.checks)
        self.assertFalse(dialog.save_button.isEnabled())
        self.assertNotIn("SHA-256", dialog.details.text())

    def test_package_checker_accepts_controller_export_and_reports_edits(self):
        dialog = self.dialog()
        path = self.folder / "test.yaml"
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            for text, expected in (
                ("!include private.yml", Package.OTHER),
                (home_assistant_yaml(9443), Package.LOCAL_PORT),
                (home_assistant_yaml(8765), Package.LOCAL),
            ):
                path.write_text(text, encoding="utf-8")
                dialog.open_button.click()
                self.wait(lambda: dialog.job is None)
                self.assertIs(dialog.package, expected)
                self.assertNotIn("private", dialog.package_note.text())
                self.assertTrue(dialog.save_button.isEnabled())
            dialog.ports[Service.LOCAL].setValue(9443)
            self.assertIsNone(dialog.package)
            self.assertFalse(dialog.save_button.isEnabled())

    def test_close_during_run_requests_cancellation_without_touching_deleted_widgets(self):
        dialog = self.dialog()
        stopped = Event()

        def running(ports, stop, progress):
            if stop.wait(5):
                stopped.set()

        with patch("adamcontroller.servicetestui.check_services", side_effect=running):
            dialog.run_button.click()
            dialog.close()
            self.assertFalse(dialog.timer.isActive())
            self.wait(stopped.is_set)
