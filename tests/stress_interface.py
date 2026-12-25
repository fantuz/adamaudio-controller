"""Sample Demo frames, event-loop responsiveness and heap during Tools navigation."""

import argparse
import gc
import os
import time
import tracemalloc
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.theme import STYLE
from adamcontroller.toolswindow import ToolsWindow
from adamcontroller.window import Controller
from tests.interface_monitor import Heartbeat, check_callbacks, supervise
from tests.qt_helpers import dispose_window, press_focused


def browse(app, window, mark=lambda phase: None):
    mark("tools-open")
    window.open_tools()
    QTest.qWait(50)
    tools = app.activeModalWidget()
    assert isinstance(tools, ToolsWindow) and tools.search.hasFocus()
    try:
        mark("tools-navigate")
        press_focused(Qt.Key_F6, Qt.ShiftModifier)
        assert app.focusWidget() in tools.buttons.values()
        press_focused(Qt.Key_F6)
        assert tools.search.hasFocus()
        QTest.keyClick(tools.search, Qt.Key_Down)
        press_focused(Qt.Key_End)
        QTest.qWait(50)
        targets = [b for b in tools.buttons.values() if b.isVisible() and b.isEnabled()]
        assert targets[-1].hasFocus()
        view = tools.scroll.viewport()
        target = targets[-1]
        assert view.rect().contains(
            target.rect().translated(target.mapTo(view, target.rect().topLeft()))
        )
        QTest.keyClick(target, Qt.Key_Home)
        assert targets[0].hasFocus()
        press_focused(Qt.Key_PageDown)
        assert not targets[0].hasFocus() and app.focusWidget() in targets
        press_focused(Qt.Key_PageUp)
        assert targets[0].hasFocus()
        mark("tools-search")
        tools.search.setFocus()
        tools.search.setText("Virtual phone")
        press_focused(Qt.Key_Return)
        assert app.activeModalWidget() is tools
        assert tools.buttons[window.virtual_phone].hasFocus()
    finally:
        mark("tools-close")
        tools.reject()
    QTest.qWait(50)
    assert window.tools.hasFocus() and not app.activeModalWidget()


def exercise(seconds):
    app = QApplication([])
    app.setStyleSheet(STYLE)
    window = Controller(smoke=True)
    heartbeat = QTimer(window)
    heartbeat.setTimerType(Qt.PreciseTimer)
    try:
        window.show()
        window.activateWindow()
        deadline = time.monotonic() + 10
        while window.busy and time.monotonic() < deadline:
            QTest.qWait(25)
        assert window.pair and not window.busy and not window.live
        browse(app, window)
        frame = window.grab().toImage()
        assert not frame.isNull()
        count = window.monitor_log.completed
        tracemalloc.start()
        gc.collect()
        before = tracemalloc.get_traced_memory()[0]
        trace = Heartbeat()
        start = trace.start
        heartbeat.timeout.connect(trace.beat)
        heartbeat.start(100)
        samples = cycles = 0
        while time.monotonic() - start < seconds or cycles < seconds // 30:
            trace.mark("idle")
            QTest.qWait(1000)
            if (cycles + 1) * 30 <= min(time.monotonic() - start, seconds):
                browse(app, window, trace.mark)
                cycles += 1
                trace.mark("report")
                print(f"{time.monotonic() - start:.1f}s · {cycles} keyboard cycles", flush=True)
            trace.mark("dashboard-check")
            assert window.tools.hasFocus() and not window.live and not window.busy
            assert window.monitor_log.completed == count
            assert frame == window.grab().toImage(), f"Frame changed at sample {samples + 1}"
            samples += 1
        elapsed = time.monotonic() - start
        heartbeat.stop()
        trace.beat(tail=True)
        gc.collect()
        retained, peak = tracemalloc.get_traced_memory()
        print(f"Stable for {elapsed:.1f}s · {samples} samples · {cycles} cycles")
        print(
            f"100 ms heartbeat · {trace.ticks} ticks · {trace.delayed} gaps over 500 ms · "
            f"longest interval {trace.longest * 1000:.1f} ms (including tail)"
        )
        print("Tick distribution (ms) ·", " ".join(f"p{p}={trace.percentile(p)}" for p in (50, 95, 99)))
        print(f"Traced Python heap change {retained - before:+} bytes · peak {peak} bytes")
        assert retained - before < 1024 * 1024, "Retained Python heap grew by 1 MiB or more"
        assert trace.ticks and cycles == seconds // 30, "Incomplete event delivery or keyboard exercise"
    finally:
        heartbeat.stop()
        tracemalloc.stop()
        dispose_window(window)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=7200)
    parser.add_argument("--worker-marker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 86400:
        parser.error("Choose between 1 and 86400 seconds")
    if not __debug__:
        parser.error("Run the Demo checks without Python optimizations")
    if args.worker_marker is None:
        supervise(args.seconds)
        raise SystemExit(0)
    with (
        check_callbacks(),
        patch("socket.socket", side_effect=AssertionError) as net,
        patch("adamcontroller.audioio.audio_api", side_effect=AssertionError) as audio,
    ):
        exercise(args.seconds)
        net.assert_not_called()
        audio.assert_not_called()
    args.worker_marker.touch(exist_ok=False)
