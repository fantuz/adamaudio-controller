"""Render the real Demo controller in an isolated Qt process for each display scale."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class ViewportTests(unittest.TestCase):
    def test_controller_viewports(self):
        # Qt reads scale at QApplication creation. Leave the suite's shared app untouched.
        for scale in ("1", "1.25", "1.5", "2"):
            with self.subTest(scale=scale):
                env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale)
                env.pop("QT_SCREEN_SCALE_FACTORS", None)
                if sys.platform == "win32":
                    env["QT_QPA_FONTDIR"] = str(Path(env["WINDIR"]) / "Fonts")
                run = subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), "ViewportTests.render"],
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=45,
                )
                self.assertEqual(run.returncode, 0, run.stdout.decode(errors="replace"))

    def render(self):
        scale = float(os.environ["QT_SCALE_FACTOR"])
        from PySide6.QtCore import QSettings
        from PySide6.QtGui import QFont
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from adamcontroller.theme import STYLE
        from adamcontroller.window import Controller

        app = QApplication([])
        app.setStyle("Fusion")
        if sys.platform == "win32":
            app.setFont(QFont("Segoe UI", 10))
        app.setStyleSheet(STYLE)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("adamcontroller.history._default_path", return_value=root / "db"))
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        settings = QSettings(str(root / "prefs.ini"), QSettings.IniFormat)
        settings.setValue("demoModel", "A77H")  # Exercise the longer heading and picker text.
        w = Controller(smoke=True, settings=settings)
        self.addCleanup(w.close)
        w.show()
        deadline = time.monotonic() + 5
        while w.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(w.busy or w.live, w.note.text())
        self.assertEqual(w.badge.text(), "DEMO")
        self.assertEqual(w.demo_picker.currentText(), "A77H")
        self.assertEqual(w.model_heading.text(), "A77H Controller")

        self.check_eq_example()
        for light in (False, True):
            if light:
                settings.setValue("desktop/light", True)
                settings.setValue("desktop/large", True)
                for i in range(2):
                    settings.setValue(f"desktop/name{i}", "W" * 10)
                w.apply_desktop()
                w.paint_controls()
                for monitor in w.monitors:
                    self.assertIn("W" * 10, monitor.side.text())
            self.assertEqual(w.light_mode, light)
            for launch in (w.tools, w.demo_picker, *(m.more for m in w.monitors)):
                self.check_window(w, launch)
            for compact in (False, True):
                if compact:
                    w.toggle_view()
                    self.check_frame(w, scale, "compact entry")
                    w.resize(415, 300)
                    self.check_frame(w, scale, "compact minimum")
                self.assertEqual(w.full.isVisible(), compact)
                for control in (w.demo_picker, w.health, w.open_setup, w.mode_panel, w.rear):
                    self.assertEqual(control.isVisible(), not compact)
                for width in (720, 1024):
                    w.resize(width, 340 if compact else 630)
                    self.check_frame(w, scale, f"width {width}")
                    # Wider system fonts may need a larger minimum width.
                    self.assertEqual(w.width(), max(width, w.minimumWidth()))
            w.full.click()
            self.assertFalse(w.compact)
            self.assertEqual(w.width(), 1024)
            w.resize(720, 630)

    def check_window(self, w, launch):
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QPushButton

        launch.setFocus()
        launch.click()
        QTest.qWait(20)
        dialog = QApplication.activeModalWidget()
        self.assertIsNotNone(dialog)
        try:
            if launch is w.tools:
                self.assertEqual(dialog.scroll.horizontalScrollBar().maximum(), 0)
                dialog.buttons[w.studio_action].setFocus()
            if launch is w.demo_picker:
                self.assertEqual(dialog.options.horizontalScrollBar().maximum(), 0)
            for item in dialog.findChildren(QPushButton):
                if item.isVisible():
                    self.assertGreaterEqual(
                        item.width(), item.minimumSizeHint().width(), item.text()
                    )
            QTest.qWait(10)
            before = dialog.grab().toImage()
            focus = QApplication.focusWidget()
            w.paint_controls()
            QTest.qWait(10)
            self.assertEqual(before, dialog.grab().toImage())
            self.assertIs(QApplication.focusWidget(), focus)
        finally:
            dialog.reject()
            QTest.qWait(10)
        self.assertIs(QApplication.focusWidget(), launch)

    def check_eq_example(self):
        from PySide6.QtTest import QTest

        from adamcontroller.calibration import Calibration
        from adamcontroller.project import COMPARE, PLAN

        window = Calibration()
        studio = window.studio
        window.tabs.setCurrentIndex(2)
        scroll = window.tabs.currentWidget()
        window.resize(800, 600)
        window.show()
        self.addCleanup(window.deleteLater)
        studio.example()
        for mode in (PLAN, COMPARE):
            studio.mode.setCurrentText(mode)
            settings = studio.settings()
            controls = (
                (studio.after, studio.match) if mode == COMPARE else (studio.cut, studio.single_cut)
            )
            for width, height in ((800, 600), (768, 552), (1010, 728)):
                with self.subTest(mode=mode, size=(width, height)):
                    window.resize(width, height)
                    QTest.qWait(30)
                    self.assertEqual(studio.settings(), settings)
                    self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                    self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
                    for widget in (studio.export, studio.plot, studio.notice, *controls):
                        self.assertTrue(widget.isVisible())
                        bounds = widget.rect().translated(
                            widget.mapTo(scroll.viewport(), widget.rect().topLeft())
                        )
                        self.assertTrue(scroll.viewport().rect().contains(bounds), widget)
        window.hide()

    def check_frame(self, w, scale, case):
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLabel, QPushButton, QWidget

        QTest.qWait(15)
        context = f"{case}, light={w.light_mode}, compact={w.compact}, {w.size()}"
        self.assertGreaterEqual(w.width(), w.minimumSizeHint().width(), context)
        self.assertGreaterEqual(w.height(), w.minimumSizeHint().height(), context)
        siblings = {}
        for item in w.findChildren(QWidget):
            if item.window() is not w or not item.isVisible():
                continue
            parent, rect = item.parentWidget(), item.geometry()
            text = item.text() if isinstance(item, (QLabel, QPushButton)) else type(item).__name__
            msg = f"{context}, {text!r} at {rect}"
            self.assertTrue(parent.rect().contains(rect), msg)
            for other in siblings.setdefault(parent, []):
                self.assertFalse(rect.intersects(other), f"{msg} overlaps {other}")
            siblings[parent].append(rect)
            if isinstance(item, QLabel) and item.wordWrap():
                self.assertGreaterEqual(rect.height(), item.heightForWidth(rect.width()), msg)
            elif isinstance(item, (QLabel, QPushButton)) or item is w.demo_picker:
                self.assertGreaterEqual(rect.width(), item.minimumSizeHint().width(), msg)
                self.assertGreaterEqual(rect.height(), item.fontMetrics().height(), msg)

        # Compare this run to itself, never to another platform's font rasterization.
        before = w.grab().toImage()
        self.assertAlmostEqual(before.devicePixelRatio(), scale)
        self.assertAlmostEqual(before.width(), w.width() * scale, delta=1)
        self.assertEqual(before.pixelColor(2, 2).lightness() > 128, w.light_mode, context)
        w.poll()
        w.paint_controls()
        deadline = time.monotonic() + 5
        while w.busy and time.monotonic() < deadline:
            QTest.qWait(5)
        self.assertFalse(w.busy, context)
        QTest.qWait(10)
        self.assertEqual(before, w.grab().toImage(), context)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    unittest.main()
