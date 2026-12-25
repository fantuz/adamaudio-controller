"""Exercise timing diagnostics and preserve a missed pointer selection."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from adamcontroller.desktopcontrols import ChoiceBox
from tests.interface_monitor import Heartbeat
from tests.qt_helpers import click_popup_row, dispose_window


class DesktopStability(unittest.TestCase):
    def test_timer_includes_work_that_ended_before_the_next_tick(self):
        # Inject a known 640 ms delay. The next timer fires in a different phase.
        trace = Heartbeat(clock=iter([0, 0.02, 0.66, 0.71, 0.81]).__next__)
        trace.mark("tools-open")
        trace.mark("idle")
        with patch("builtins.print") as output:
            trace.beat()
            trace.beat()
        output.assert_called_once()
        report = output.call_args.args[0]
        self.assertIn("tools-open=640.0", report)
        self.assertIn("idle=70.0", report)
        self.assertEqual((trace.ticks, trace.delayed), (2, 1))
        self.assertAlmostEqual(trace.longest, 0.71)
        self.assertEqual(trace.percentile(50), "100")
        self.assertEqual(trace.percentile(99), ">500")

    def test_strict_threshold_and_delayed_shutdown_sample(self):
        trace = Heartbeat(clock=iter([0, 0.5, 0.5, 1.3]).__next__)
        with patch("builtins.print") as output:
            trace.beat()
            output.assert_not_called()
            trace.mark("dashboard-check")
            trace.beat(tail=True)
        self.assertIn("tail", output.call_args.args[0])
        self.assertIn("dashboard-check=800.0", output.call_args.args[0])
        self.assertEqual((trace.ticks, trace.delayed), (1, 1))
        self.assertEqual(trace.percentile(99), "500")

    def test_missed_pointer_click_is_diagnosed_without_retry(self):
        app = QApplication.instance() or QApplication([])
        box = ChoiceBox("Test choice")
        self.addCleanup(dispose_window, box)
        box.addItems(["First", "Second"])
        box.show()
        app.processEvents()
        box.showPopup()
        self.addCleanup(box.hidePopup)
        with patch("tests.qt_helpers.QTest.mouseClick") as missed:
            with self.assertRaisesRegex(AssertionError, "Popup click missed") as failure:
                click_popup_row(box, 1)
        missed.assert_called_once()
        for field in ("point", "before", "after", "visible", "focus", "selected", "row_bounds"):
            self.assertIn(field, str(failure.exception))
        self.assertEqual(box.currentIndex(), 0)
