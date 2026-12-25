"""Observe the Demo process from outside Qt, including shutdown and native exit."""

import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch


class Heartbeat:
    """Account for each interval, even if an operation ends before the next tick."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.start = self.last = self.entered = clock()
        self.phase = "idle"
        self.parts = {}
        self.bins = [0] * 502  # milliseconds, including an overflow bin
        self.longest = 0.0
        self.ticks = self.delayed = 0

    def mark(self, phase):
        now = self.clock()
        self.parts[self.phase] = self.parts.get(self.phase, 0) + now - self.entered
        self.entered = now
        self.phase = phase

    def beat(self, *, tail=False):
        self.mark(self.phase)
        gap = self.entered - self.last
        self.longest = max(self.longest, gap)
        if not tail:
            self.ticks += 1
            self.bins[min(round(gap * 1000), 501)] += 1
        if gap > 0.5:
            self.delayed += 1
            parts = ", ".join(f"{key}={value * 1000:.1f}" for key, value in self.parts.items())
            print(
                f"Gap at {self.entered - self.start:.3f}s · {gap * 1000:.1f} ms · "
                f"{'tail' if tail else 'timer'} · phase ms [{parts}]",
                flush=True,
            )
        self.parts.clear()
        self.last = self.entered

    def percentile(self, percent):
        """Nearest rank over completed ticks only, rounded to milliseconds."""
        need = (self.ticks * percent + 99) // 100
        for ms, count in enumerate(self.bins):
            need -= count
            if need <= 0:
                return str(ms) if ms <= 500 else ">500"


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
