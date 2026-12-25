"""Exercise Multi-position EQ with real Qt mouse events in five fresh processes."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic
from unittest.mock import patch

SCALES = ("1", "1.25", "1.5", "1.75", "2")


def exercise(scale, selections):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from adamcontroller.multiequi import MultiEQDialog
    from adamcontroller.project import Settings
    from adamcontroller.theme import STYLE
    from tests.interface_monitor import check_callbacks
    from tests.qt_helpers import click_popup_row, dispose_window

    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    with (
        check_callbacks(),
        patch("socket.socket", side_effect=AssertionError("Network access")) as net,
        patch("adamcontroller.audioio.audio_api", side_effect=AssertionError("Audio access")) as audio,
    ):
        dialog = MultiEQDialog(None, (), Settings())
        try:
            dialog.move(4, 2)
            dialog.show()
            dialog.activateWindow()
            assert QTest.qWaitForWindowExposed(dialog, 1500), "Demo dialog was not exposed"
            ratio = dialog.devicePixelRatioF()
            assert abs(ratio - float(scale)) < 0.01, f"Expected {scale}x, found {ratio}x"
            assert (dialog.source.count(), dialog.profile.count()) == (4, 2)
            start = monotonic()
            for n in range(selections):
                field = "Source" if n % 2 == 0 else "Profile"
                box = dialog.source if n % 2 == 0 else dialog.profile
                row = box.count() - 1 if n % 4 < 2 else 0
                try:
                    box.setFocus()
                    QTest.mouseClick(box, Qt.LeftButton)
                    QTest.qWait(35)
                    click_popup_row(box, row)
                    assert dialog.result.profile == dialog.profile.currentText()
                    assert len(dialog.result.positions) == (5 if dialog.source.currentIndex() else 3)
                    assert dialog.focusWidget() is box
                except Exception as exc:
                    raise AssertionError(f"{scale}x {field} selection {n + 1} failed") from exc
                finally:
                    box.hidePopup()
                if (n + 1) % 20 == 0:
                    print(f"{scale}x · {n + 1}/{selections} selections", flush=True)
            print(f"{app.platformName()} {scale}x · {monotonic() - start:.1f}s")
        finally:
            dispose_window(dialog)
        net.assert_not_called()
        audio.assert_not_called()


def matrix(selections):
    with tempfile.TemporaryDirectory() as directory:
        for scale in SCALES:
            marker = Path(directory) / scale
            subprocess.run(
                [
                    sys.executable, "-B", "-u", "-X", "faulthandler", "-m", "tests.stress_popups",
                    "--per-scale", str(selections), "--worker-marker", str(marker),
                ],
                env=dict(os.environ, QT_SCALE_FACTOR=scale),
                check=True,
                timeout=60 + selections * 4,
            )
            if not marker.is_file():
                raise RuntimeError(f"{scale}x ended before completing the selection checks")
    print(f"PASS · {selections * len(SCALES)} pointer selections across {len(SCALES)} scales")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-scale", type=int, default=100)
    parser.add_argument("--worker-marker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not __debug__ or not (4 <= args.per_scale <= 1000) or args.per_scale % 4:
        parser.error("Use Python without -O and a multiple of four from 4 to 1000")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if args.worker_marker is None:
        matrix(args.per_scale)
    else:
        exercise(args.worker_marker.name, args.per_scale)
        args.worker_marker.touch(exist_ok=False)
