"""Inject failures without opening a desktop or causing a real native crash."""

import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.interface_monitor import check_callbacks, supervise


class InterfaceMonitor(unittest.TestCase):
    def test_worker_must_complete_and_exit_cleanly(self):
        def child(command, timeout):
            self.assertIn("faulthandler", command)
            self.assertEqual(timeout, 90)
            Path(command[-1]).touch(exist_ok=False)
            return subprocess.CompletedProcess(command, status)

        with patch("subprocess.run", side_effect=child):
            status = 3221225477  # simulated Windows access violation during shutdown
            with self.assertRaisesRegex(RuntimeError, "3221225477"):
                supervise(30)
            status = 0
            supervise(30)

    def test_early_exit_and_timeout(self):
        with patch("subprocess.run", return_value=Mock(returncode=0)):
            with self.assertRaisesRegex(RuntimeError, "before completing"):
                supervise(1)
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("worker", 61)):
            with self.assertRaisesRegex(RuntimeError, "exceeded"):
                supervise(1)

    def test_hook_reports_failure_and_restores_previous_handler(self):
        for owner in (sys, threading):
            with self.subTest(owner=owner.__name__), patch.object(owner, "excepthook") as hook:
                with self.assertRaisesRegex(RuntimeError, "Unhandled callback"), check_callbacks():
                    owner.excepthook(Mock())
                hook.assert_called_once()
                self.assertIs(owner.excepthook, hook)
