"""Observe the Demo process from outside Qt, including shutdown and native exit."""

import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch


def supervise(seconds):
    with tempfile.TemporaryDirectory() as directory:
        marker = Path(directory) / "complete"
        command = [
            sys.executable,
            "-B",
            "-u",
            "-X",
            "faulthandler",
            "-m",
            "tests.stress_interface",
            "--seconds",
            str(seconds),
            "--worker-marker",
            str(marker),
        ]
        try:
            child = subprocess.run(command, timeout=seconds + 60)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Demo process exceeded the exercise and 60 s shutdown allowance") from exc
        if child.returncode:
            raise RuntimeError(f"Demo process failed with exit code {child.returncode}")
        if not marker.is_file():
            raise RuntimeError("Demo process exited before completing its checks")
        print("Demo checks complete and process exited cleanly")


@contextmanager
def check_callbacks():
    # Qt may report a callback exception through sys.excepthook and continue.
    # Keep the original traceback, then fail the run even on an otherwise clean exit.
    seen = False
    original, original_thread = sys.excepthook, threading.excepthook

    def failed(*args):
        nonlocal seen
        seen = True
        original(*args)

    def thread_failed(args):
        nonlocal seen
        seen = True
        original_thread(args)

    with patch.object(sys, "excepthook", failed), patch.object(threading, "excepthook", thread_failed):
        yield
    if seen:
        raise RuntimeError("Unhandled callback or worker exception during Demo checks")
