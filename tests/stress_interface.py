"""Sample Demo frames for 30 minutes, with repeated keyboard navigation in Tools."""

import argparse
import os
import time
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.theme import STYLE
from adamcontroller.toolswindow import ToolsWindow
from adamcontroller.window import Controller


def browse(app, window):
    window.open_tools()
    QTest.qWait(50)
    tools = app.activeModalWidget()
    assert isinstance(tools, ToolsWindow) and tools.search.hasFocus()
    try:
        QTest.keyClick(tools.search, Qt.Key_Down)
        QTest.keyClick(app.focusWidget(), Qt.Key_End)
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
    finally:
        tools.reject()
    QTest.qWait(50)
    assert window.tools.hasFocus() and not app.activeModalWidget()


def exercise(seconds):
    app = QApplication([])
    app.setStyleSheet(STYLE)
    window = Controller(smoke=True)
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
        start = time.monotonic()
        samples = cycles = 0
        while time.monotonic() - start < seconds:
            QTest.qWait(1000)
            if time.monotonic() - start >= (cycles + 1) * 30:
                browse(app, window)
                cycles += 1
                print(f"{time.monotonic() - start:.1f}s · {cycles} keyboard cycles", flush=True)
            assert window.tools.hasFocus() and not window.live and not window.busy
            assert window.monitor_log.completed == count
            assert frame == window.grab().toImage(), f"Frame changed at sample {samples + 1}"
            samples += 1
        print(f"Stable for {time.monotonic() - start:.1f}s · {samples} samples · {cycles} cycles")
    finally:
        window.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=1800)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 86400:
        parser.error("Choose between 1 and 86400 seconds")
    with (
        patch("socket.socket", side_effect=AssertionError) as net,
        patch("adamcontroller.audioio.audio_api", side_effect=AssertionError) as audio,
    ):
        exercise(args.seconds)
        net.assert_not_called()
        audio.assert_not_called()
