"""Simulated discovery is isolated and navigable without a pointer."""

import os
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QStyle

from adamcontroller.discoverylabui import DiscoveryLabDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance


def frame_difference(before, after):
    """Locate unexpected changes in physical pixels without exporting screenshots."""
    if before.size() != after.size():
        return f"render size changed from {before.size()} to {after.size()}"

    def pixels(frame):
        image = frame.convertToFormat(QImage.Format_RGBA8888)
        return (
            np.frombuffer(image.constBits(), np.uint8)
            .copy()
            .reshape(image.height(), image.width(), 4)
        )

    y, x = np.where(np.any(pixels(before) != pixels(after), axis=2))
    if not len(y):
        return "image metadata changed"
    return f"{len(y)} changed pixels inside ({x.min()}, {y.min()})–({x.max()}, {y.max()})"


class DiscoveryLabUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def test_input_text_is_legible_on_both_desktop_palettes(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.show()
        for color in ("white", "#242426"):
            for spin in d.inputs.values():
                palette = spin.palette()
                palette.setColor(QPalette.Base, QColor(color))
                spin.setPalette(palette)
                spin.setValue(spin.maximum())
            self.app.processEvents()
            for spin in d.inputs.values():
                image = (
                    spin.grab(spin.lineEdit().geometry())
                    .toImage()
                    .convertToFormat(QImage.Format_RGBA8888)
                )
                pixels = np.frombuffer(image.constBits(), np.uint8).reshape(-1, 4)[:, :3]
                background = QColor(*np.median(pixels, axis=0).astype(int).tolist())
                text = QColor(*pixels[pixels.sum(axis=1).argmax()].tolist())
                self.assertGreaterEqual(
                    (luminance(text) + 0.05) / (luminance(background) + 0.05), 4.5
                )

    def test_popup_keyboard_and_selection(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.move(6, 2)
        d.show()
        QTest.qWait(30)
        for box in (d.scenario, d.adapter):
            box.setFocus()
            box.showPopup()
            QTest.qWait(30)
            view = box.view()
            try:
                self.assertTrue(view.isVisible())
                QTest.keyClick(view, Qt.Key_End)
                QTest.qWait(30)
                self.assertEqual(view.currentIndex().row(), box.count() - 1)
                self.assertTrue(
                    view.viewport().rect().contains(view.visualRect(view.currentIndex()))
                )
                QTest.keyClick(view, Qt.Key_Escape)
                self.assertEqual(box.currentIndex(), 0)
            finally:
                box.hidePopup()

    def test_short_window_scrollbar_is_stable_and_reaches_timeline(self):
        d = DiscoveryLabDialog()
        self.addCleanup(dispose_window, d)
        d.resize(575, 320)
        d.show()
        QTest.qWait(35)
        bar = d.area.verticalScrollBar()
        self.assertTrue(bar.isVisible())
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.style().styleHint(QStyle.SH_Widget_Animation_Duration, None, bar), 0)
        QTest.keyClick(bar, Qt.Key_End)
        QTest.qWait(35)
        self.assertEqual(bar.value(), bar.maximum())
        view = d.area.viewport()
        self.assertTrue(view.rect().contains(d.trace.mapTo(view, d.trace.rect().bottomLeft())))
        before = d.grab().toImage()
        self.assertFalse(before.isNull())
        d.replay.click()
        QTest.qWait(35)
        after = d.grab().toImage()
        if before != after:
            self.fail(f"Replay at bottom: {frame_difference(before, after)}")
        QTest.keyClick(bar, Qt.Key_Home)
        self.assertEqual(bar.value(), 0)

    def test_keyboard_replay_and_frame_stability(self):
        with patch("socket.socket", side_effect=AssertionError) as net:
            d = DiscoveryLabDialog()
            self.addCleanup(dispose_window, d)
            d.show()
            d.activateWindow()
            QTest.qWait(60)
            self.assertTrue(d.scenario.hasFocus())
            self.assertIn("Verified read-only", d.status.text())
            QTest.keyClick(d.scenario, Qt.Key_End)
            self.assertIn("identity changed", d.advice.text())
            QTest.keyClick(d.scenario, Qt.Key_Tab)
            self.assertTrue(d.adapter.hasFocus())
            d.inputs["loss"].setValue(100)
            self.assertIn("Timeout", d.status.text())
            self.assertIn("Attempts 3", d.status.text())
            d.reset.click()
            self.assertIn("Verified read-only", d.status.text())
            changes = QSignalSpy(d.trace.model().dataChanged)
            for width in (575, 920, 575):
                d.resize(width, 550)
                QTest.qWait(35)
                self.assertLessEqual(d.width(), width)
                self.assertEqual(d.area.horizontalScrollBar().maximum(), 0)
                for field in (d.scenario, d.adapter, d.replay, d.reset, *d.inputs.values()):
                    self.assertTrue(field.accessibleName() or field.text())
                    self.assertTrue(field.parentWidget().rect().contains(field.geometry()))
                self.assertGreater(d.trace.viewport().height(), d.trace.rowHeight(0))
                before = d.grab().toImage()
                self.assertFalse(before.isNull())
                d.replay.click()
                QTest.qWait(35)
                after = d.grab().toImage()
                if before != after:
                    self.fail(f"Replay at {width} px: {frame_difference(before, after)}")
                self.assertEqual(changes.count(), 0, "Identical results rewrote the timeline")
            d.inputs["loss"].setValue(100)
            self.assertGreater(changes.count(), 0)
            self.assertIn("Timeout", d.status.text())
            net.assert_not_called()
