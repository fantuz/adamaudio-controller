"""The desktop and CLI produce the same plan, with the same offline boundary."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog

from adamcontroller.cli import main
from adamcontroller.verificationplan import demo_reports
from adamcontroller.verificationplanui import VerificationPlanDialog
from adamcontroller.window import Controller
from tests.qt_helpers import dispose_window


class PlanIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for target in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.cli.discover",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

    def test_action_available_offline_but_example_requires_demo_without_live_targets(self):
        with (
            patch("adamcontroller.window.Integrations"),
            patch.object(Controller, "make_tray"),
            patch("adamcontroller.history._default_path", return_value=self.root / "db"),
            patch("adamcontroller.verificationplanui.show_plan") as show,
        ):
            window = Controller(
                settings=QSettings(str(self.root / "prefs.ini"), QSettings.IniFormat)
            )
            self.addCleanup(dispose_window, window)
            window.timer.stop()
            self.assertFalse(window.live or window.demo_enabled)
            self.assertIn(window.plan_action, dict(window.tool_groups)["Diagnostics"])
            window.plan_action.trigger()
            show.assert_called_once_with(window, demo=False)
            with patch.object(window, "demo_enabled", True):
                window.plan_action.trigger()
                show.assert_called_with(window, demo=True)
                with patch.object(window, "live", True):
                    window.plan_action.trigger()
                    show.assert_called_with(window, demo=False)
            self.assertEqual(show.call_count, 3)
            self.assertFalse(window.live or window.busy or window.pair)

    def test_same_files_and_identical_plan_across_interfaces(self):
        panel = VerificationPlanDialog(None)
        self.addCleanup(dispose_window, panel)
        paths = []
        for button, data in zip((panel.baseline, panel.followup), demo_reports(), strict=True):
            path = self.root / f"{len(paths)}.json"
            path.write_text(json.dumps(data), encoding="utf8")
            paths.append(str(path))
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                button.click()
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                main(["verification-plan", *paths[:1], "--after", paths[1], "--json"]), 0
            )
        self.assertEqual(json.loads(out.getvalue()), panel.plan)
        self.assertEqual(panel.plan["hardware"], "NOT RUN")
        self.assertNotIn(str(self.root), out.getvalue())
