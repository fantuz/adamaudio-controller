"""Optional sustained offline exercise. Run python -m tests.stress_demo from the repo."""

import gc
import os
import time
import tracemalloc
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.dashboard import MonitorLog
from adamcontroller.session import Session
from adamcontroller.theme import STYLE
from adamcontroller.window import Controller


def stress():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    session = Session()
    log = MonitorLog()
    total = 0
    started = time.monotonic()
    try:
        for model in ("A4V", "A44H", "A7V", "A77H", "A8H"):
            for _ in range(10):
                baseline = session.execute("demo", model).channels
                assert all(c.model == model for c in baseline)
                for _ in range(2500):
                    for direction in (-1, 1):
                        log.begin("step", direction)
                        result = session.execute("step", direction)
                        log.record(result)
                        total += 1
                        assert tuple(c.level for c in result.channels) == (
                            (-19, -18) if direction < 0 else (-18, -17)
                        )
                assert result.channels == baseline
        assert (
            total == log.completed == 250000 and len(log.changes) == 100 and len(log.recent) == 120
        )
        print(
            f"Passed {total} linked half-steps in 50 Demo sessions in {time.monotonic() - started:.1f}s. "
            "Bounded log and timing buffers.",
            flush=True,
        )
    finally:
        session.close()
    window = Controller(smoke=True)
    try:
        window.show()
        window.activateWindow()
        window.rear.setFocus()
        # Let the worker run before checking readiness, even on a busy build host.
        deadline = time.monotonic() + 5
        while window.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()
        assert not window.busy and not window.live and window.pair
        QTest.qWait(100)
        current = window.grab().toImage()
        focus = window.focusWidget()
        count = window.monitor_log.completed
        tracemalloc.start()
        gc.collect()
        before = tracemalloc.get_traced_memory()[0]
        start = time.monotonic()
        for _ in range(12):
            QTest.qWait(5000)
            assert current == window.grab().toImage() and window.focusWidget() == focus
            assert not window.busy and window.monitor_log.completed == count
        gc.collect()
        delta = tracemalloc.get_traced_memory()[0] - before
        tracemalloc.stop()
        print(
            f"Idle frames and focus stable for {time.monotonic() - start:.1f}s. Traced Python heap change: {delta:+} bytes."
        )
        assert delta < 1024 * 1024
    finally:
        window.close()


if __name__ == "__main__":
    with (
        patch("socket.socket", side_effect=AssertionError) as net,
        patch("adamcontroller.audioio.audio_api", side_effect=AssertionError) as audio,
    ):
        stress()
        net.assert_not_called()
        audio.assert_not_called()
