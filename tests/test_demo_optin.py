"""Normal desktop startup, upgrades and the Settings opt-in, with no network."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QStyle, QStyleOptionComboBox

from adamcontroller.diagnostics import Diagnostics
from adamcontroller.dialogs import Options, Setup
from adamcontroller.readinessui import Readiness
from adamcontroller.replayui import ReplayDialog
from adamcontroller.theme import STYLE
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class DemoPreferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = str(root / "test.ini")
        self.enterContext(patch("adamcontroller.history._default_path", return_value=root / "db"))
        self.enterContext(patch("adamcontroller.window.Integrations"))
        self.enterContext(patch.object(Controller, "make_tray"))
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.session.discover",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def start(self):
        w = Controller(settings=QSettings(self.path, QSettings.IniFormat))
        self.addCleanup(dispose_window, w)
        w.timer.stop()
        w.show()
        self.wait(w)
        return w

    def test_deferred_layout_does_not_outlive_the_controller(self):
        # Closing Tools immediately can destroy the native window before the next event turn.
        observed = []
        original = Controller.fit_controls

        def record(window):
            observed.append(window)
            original(window)

        with patch.object(Controller, "fit_controls", record):
            w = self.start()
            observed.clear()
            w.apply_desktop()
            self.app.processEvents()
            self.assertEqual(observed, [w, w])
            observed.clear()
            w.apply_desktop()
            dispose_window(w)
            QTest.qWait(20)
            self.assertEqual(observed, [w])

    def wait(self, w):
        deadline = time.monotonic() + 5
        while w.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(w.busy, w.note.text())
        self.app.processEvents()

    def choose(self, w, enabled, save=True):
        def edit(dialog):
            self.assertEqual(dialog.demo.isChecked(), w.demo_enabled)
            dialog.demo.setChecked(enabled)
            return Options.Accepted if save else Options.Rejected

        with patch.object(Options, "exec", edit):
            w.options()
        self.wait(w)

    def offline(self, w):
        self.assertFalse(w.demo_enabled or w.live or w.enabled or w.pair)
        self.assertFalse(w.session.clients)
        self.assertEqual(w.badge.text(), "OFFLINE")
        self.assertTrue(w.open_setup.isEnabled())
        self.assertTrue(w.demo_picker.isHidden())
        for control in (w.mute, w.fader, w.up, w.demo_picker, w.rear):
            self.assertFalse(control.isEnabled())
        self.assertFalse(w.lab_action.isVisible() or w.studio_action.isVisible())
        self.assertFalse(w.virtual_phone.isVisible() or w.discovery_lab.isVisible())
        self.assertFalse(w.rehearsal_action.isVisible())
        self.assertTrue(w.compare_diagnostics.isVisible())
        self.assertTrue(w.services_action.isVisible())

    def test_demo_only_diagnostics_and_services_entry(self):
        w = self.start()
        self.offline(w)
        with (
            patch("adamcontroller.discoverylabui.DiscoveryLabDialog") as lab,
            patch("adamcontroller.virtualphoneui.VirtualPhoneDialog") as phone,
            patch("adamcontroller.rehearsalui.RehearsalDialog") as rehearsal,
            patch("adamcontroller.diagnosticdiffui.DiagnosticComparison") as report,
            patch("adamcontroller.servicetestui.show_services") as services,
        ):
            w.open_discovery_lab()
            w.open_virtual_phone()
            lab.assert_not_called()
            phone.assert_not_called()
            w.open_automation_rehearsal()
            rehearsal.assert_not_called()
            w.compare_diagnostics.trigger()
            report.assert_called_once_with(w, demo=False)
            w.services_action.trigger()
            services.assert_called_once_with(w)
            self.choose(w, True)
            for action, dialog in (
                (w.discovery_lab, lab),
                (w.virtual_phone, phone),
                (w.rehearsal_action, rehearsal),
            ):
                self.assertTrue(action.isVisible() and action.isEnabled())
                action.trigger()
                dialog.assert_called_once_with(w)
                dialog.return_value.exec.assert_called_once_with()
            w.live = True
            try:
                w.open_discovery_lab()
                w.open_virtual_phone()
                w.open_automation_rehearsal()
                rehearsal.assert_called_once()
                lab.assert_called_once()
                phone.assert_called_once()
            finally:
                w.live = False

    def test_clean_start_no_implicit_demo_or_discovery(self):
        with patch("adamcontroller.session.VirtualSpeaker") as virtual:
            w = self.start()
            self.offline(w)
            self.choose(w, True, save=False)
            self.assertFalse(w.settings.contains("demoEnabled"))
            self.assertFalse(w.connect_pair(None))
            self.assertFalse(w.dispatch("demo"))
            self.assertFalse(w.dispatch("inspect", (0, None)))
            self.assertFalse(hasattr(Setup(w), "demo_button"))
            self.assertFalse(Diagnostics(w).targets)
            self.assertEqual(Readiness(w).tabs.count(), 1)
            replay = ReplayDialog(w)
            replay.toggle_play()
            self.assertFalse(replay.peers)
            self.assertIn("Settings", replay.note.text())
            with self.assertRaisesRegex(ValueError, "Demo pair"):
                w.automation.start(0, controls=True)
            w.poll()
            self.offline(w)
            virtual.assert_not_called()

    def test_settings_contrast_and_scrolling_at_short_height(self):
        self.check_preferences()

    def test_settings_contrast_with_light_viewport_fill(self):
        self.check_preferences(light_fill=True)

    def test_settings_without_stylesheet_with_light_viewport_fill(self):
        self.check_preferences(light_fill=True, styled=False)

    def check_preferences(self, *, light_fill=False, styled=True):
        w = self.start()
        dialog = Options(w)
        self.addCleanup(dispose_window, dialog)
        if styled:
            dialog.setStyleSheet(STYLE)
        else:
            # A partially styled control may keep its own dark native text palette.
            foreground = dialog.demo.palette()
            foreground.setColor(QPalette.WindowText, QColor(0, 0, 0))
            dialog.demo.setPalette(foreground)
        dialog.resize(540, 520)
        area = dialog.findChild(QScrollArea)
        viewport, body = area.viewport(), area.widget()
        if light_fill:
            # Exercise the light platform fill independently of the CI machine's theme.
            for widget in (viewport, body):
                palette = widget.palette()
                for role in (QPalette.Window, QPalette.Base):
                    palette.setColor(role, QColor(239, 239, 239))
                widget.setPalette(palette)
                widget.setAutoFillBackground(True)
        dialog.show()
        self.app.processEvents()
        frames, observations = {}, {}
        for stage in ("first", "settled"):
            if stage == "settled":
                QTest.qWait(50)
                self.app.processEvents()
            # Keep the original padding point beside the opt-in label, in physical pixels.
            image = frames[stage] = dialog.grab().toImage()
            point = dialog.demo.mapTo(dialog, QPoint(dialog.demo.width() - 3, 1))
            pixel = point * image.devicePixelRatio()
            color = image.pixelColor(pixel)
            observations[stage] = {
                "size": dialog.size().toTuple(),
                "viewport": viewport.geometry().getRect(),
                "body": body.geometry().getRect(),
                "auto_fill": [viewport.autoFillBackground(), body.autoFillBackground()],
                "demo": dialog.demo.geometry().getRect(),
                "visible": dialog.demo.isVisible(),
                "point": point.toTuple(),
                "in_view": viewport.rect().contains(viewport.mapFrom(dialog, point)),
                "pixel": pixel.toTuple(),
                "image": image.size().toTuple(),
                "dpr": image.devicePixelRatio(),
                "font": dialog.demo.fontInfo().family(),
                "styled": body.testAttribute(Qt.WA_StyleSheetTarget),
                "foreground": dialog.demo.palette().color(QPalette.WindowText).lightness(),
                "color": color.name(),
                "lightness": color.lightness(),
            }
        area.ensureWidgetVisible(dialog.hide)
        self.app.processEvents()
        corner = dialog.hide.mapTo(viewport, dialog.hide.rect().bottomRight())
        observations["bottom_right"] = corner.toTuple()
        observations["horizontal_max"] = area.horizontalScrollBar().maximum()
        report = json.dumps(observations)
        output = os.environ.get("ADAM_TEST_DIAGNOSTICS")
        if output:
            print(self._testMethodName, report)
        try:
            for stage in frames:
                sample = observations[stage]
                self.assertTrue(sample["visible"] and sample["in_view"], report)
                self.assertLess(sample["lightness"], 64, report)
                self.assertGreater(sample["foreground"], 180, report)
            self.assertTrue(viewport.rect().contains(corner), report)
            self.assertEqual(area.horizontalScrollBar().maximum(), 0, report)
        except AssertionError:
            # Opt in locally. Capture only the synthetic Preferences dialog, never the desktop.
            if output and Path(output).is_dir():
                prefix = f"{self._testMethodName}-{time.time_ns()}"
                for stage, frame in frames.items():
                    frame.save(str(Path(output) / f"{prefix}-{stage}.png"))
            raise

    def test_all_shortcut_ranges_fit_and_save_only_when_confirmed(self):
        w = self.start()

        def edit(dialog):
            dialog.setStyleSheet(STYLE)
            dialog.resize(540, 520)
            dialog.show()
            box = dialog.key_bank
            area = dialog.findChild(QScrollArea)
            box.setFocus()
            self.app.processEvents()
            area.ensureWidgetVisible(box)
            self.assertTrue(box.isVisible())
            self.assertEqual(box.currentData(), 9)
            for key, first in ((Qt.Key_Home, 1), (Qt.Key_End, 9), (Qt.Key_Up, 5)):
                QTest.keyClick(box, key)
                self.app.processEvents()
                self.assertEqual(box.currentData(), first)
                option = QStyleOptionComboBox()
                box.initStyleOption(option)
                text_rect = box.style().subControlRect(
                    QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, box
                )
                self.assertGreaterEqual(
                    text_rect.width(), box.fontMetrics().horizontalAdvance(box.currentText())
                )
                self.assertEqual(area.horizontalScrollBar().maximum(), 0)
            self.assertFalse(dialog.keys.isChecked())
            return answer

        with patch.object(Options, "exec", edit):
            for answer, expected in ((Options.Rejected, 9), (Options.Accepted, 5)):
                w.options()
                self.app.processEvents()
                self.assertEqual(w.first_key, expected)
                self.assertEqual(w.settings.value("first_key", 9, int), expected)
                self.assertFalse(w.keys)

    def test_old_model_save_restart_and_disconnect(self):
        prefs = QSettings(self.path, QSettings.IniFormat)
        prefs.setValue("demoModel", "A8H")
        prefs.setValue("endpoint0", "saved")
        prefs.sync()
        w = self.start()
        self.offline(w)
        self.choose(w, True)
        self.assertEqual(w.badge.text(), "DEMO")
        self.assertEqual([ch.model for ch in w.pair], ["A8H", "A8H"])
        self.assertTrue(w.demo_picker.isVisible())
        self.assertTrue(hasattr(Setup(w), "demo_button"))
        self.assertEqual(len(Diagnostics(w).targets), 4)
        self.assertEqual(Readiness(w).tabs.count(), 2)
        dispose_window(w)
        w = self.start()
        self.assertEqual(w.badge.text(), "DEMO")
        w.down.click()
        self.wait(w)
        self.choose(w, False)
        self.offline(w)
        self.assertIs(w.session.history, w.session._persistent)
        self.assertEqual(w.settings.value("endpoint0"), "saved")
        dispose_window(w)
        self.offline(self.start())

    def test_invalid_preference_and_active_lan_session(self):
        prefs = QSettings(self.path, QSettings.IniFormat)
        prefs.setValue("demoEnabled", "invalid")
        prefs.sync()
        w = self.start()
        self.offline(w)
        w.live = True
        w.addresses = ["saved"]
        with patch.object(w, "dispatch") as send:
            for enabled in (True, False):
                self.choose(w, enabled)
                self.assertEqual(w.settings.value("demoEnabled", type=int), int(enabled))
                self.assertEqual(w.addresses, ["saved"])
                self.assertTrue(w.live)
                self.assertFalse(w.enabled)
            send.assert_not_called()

    def test_connection_failure_never_starts_a_demo(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                w = self.start()
                self.choose(w, enabled)
                with (
                    patch("adamcontroller.session.Speaker", side_effect=OSError("offline")) as peer,
                    patch("adamcontroller.session.VirtualSpeaker") as demo,
                ):
                    self.assertTrue(w.connect_pair(["192.0.2.1"], use_positions=False))
                    self.wait(w)
                    peer.assert_called_once()
                    demo.assert_not_called()
                self.assertEqual(w.badge.text(), "OFFLINE")
                self.assertFalse(w.pair or w.session.clients or w.enabled)
                self.assertEqual(w.demo_enabled, enabled)
                self.assertIn("offline", w.note.text())
                dispose_window(w)
