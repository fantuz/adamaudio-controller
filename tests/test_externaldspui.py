"""Desktop and CLI share the same offline external-DSP interchange."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.cli import main
from adamcontroller.externaldsp import build_plan
from adamcontroller.externaldspui import ExternalDspDialog
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class ExternalDspUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="PRIVATE-")))
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "PySide6.QtWidgets.QApplication.beep",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        self.dialog = ExternalDspDialog(None)
        self.addCleanup(dispose_window, self.dialog)
        self.dialog.show()
        self.app.processEvents()

    def click(self, control):
        control.setFocus()
        QTest.keyClick(control, Qt.Key_Space)
        self.app.processEvents()

    def test_topologies_are_visible_read_only_and_never_live(self):
        self.assertEqual(self.dialog.badge.accessibleName(), "OFFLINE · APPLY UNAVAILABLE")
        self.assertTrue(self.dialog.preview.isReadOnly())
        self.assertEqual(self.dialog.plan, build_plan())
        self.dialog.topology.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(self.dialog.plan, build_plan("active-2x4"))
        text = self.dialog.preview.toPlainText()
        self.assertIn("conflict", text)
        self.assertIn("Hardware · NOT RUN", text)
        self.assertIn("unrelated", text)
        self.assertIn("Input left → output 1 → main-left", text)
        self.assertIn("Out 3 · sub-left", text)
        self.assertIn("sub low-pass · manual · 150 Hz", text)
        self.assertIn("mains delay · unknown", text)

    def test_export_open_and_cli_are_identical(self):
        self.dialog.topology.setCurrentIndex(1)
        output = self.folder / "handoff.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(output), "")):
            self.click(self.dialog.export_json)
        saved = json.loads(output.read_text(encoding="utf8"))
        self.assertEqual(saved, self.dialog.plan)
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["external-dsp", "--validate", str(output), "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue()), self.dialog.plan)

        self.dialog.topology.setCurrentIndex(0)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(output), "")):
            self.click(self.dialog.open_button)
        self.assertEqual(self.dialog.plan, saved)
        self.assertEqual(self.dialog.topology.currentData(), "active-2x4")
        self.assertIn("Validated offline", self.dialog.notice.text())

    def test_bad_file_and_existing_output_are_safe(self):
        output = self.folder / "PRIVATE.json"
        output.write_bytes(b"PRIVATE")
        original = output.read_bytes()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(output), "")):
            self.click(self.dialog.open_button)
        self.assertIn("valid interchange", self.dialog.notice.text())
        self.assertNotIn("PRIVATE", self.dialog.notice.text())
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(output), "")):
            self.click(self.dialog.export_json)
        self.assertEqual(output.read_bytes(), original)
        self.assertIn("protected", self.dialog.notice.text())

    def test_main_window_exposes_the_offline_handoff_in_calibration(self):
        with (
            patch("adamcontroller.window.Integrations"),
            patch.object(Controller, "make_tray"),
            patch("adamcontroller.history._default_path", return_value=self.folder / "db"),
            patch("adamcontroller.externaldspui.show_external_dsp") as show,
        ):
            window = Controller(
                settings=QSettings(str(self.folder / "prefs.ini"), QSettings.IniFormat)
            )
            self.addCleanup(dispose_window, window)
            window.timer.stop()
            self.assertIn(window.external_dsp_action, dict(window.tool_groups)["Calibration"])
            window.external_dsp_action.trigger()
            show.assert_called_once_with(window)
            self.assertFalse(window.live or window.busy or window.pair or window.layout_open)


if __name__ == "__main__":
    unittest.main()
