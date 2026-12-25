"""Check Studio navigation on short displays with no connected equipment."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from adamcontroller.studiorooms import StudioDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


class CompactStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        for name in (
            "socket.socket",
            "adamcontroller.session.Speaker",
            "adamcontroller.audioio.audio_api",
        ):
            guard = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(guard.assert_not_called)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "studio.json"
        self.d = StudioDialog(path=path)
        self.addCleanup(dispose_window, self.d)
        self.d.show()
        self.d.activateWindow()
        QTest.qWait(50)
        self.done = next(b for b in self.d.findChildren(QPushButton) if b.text() == "Done")

    def test_tabs_reach_actions_without_scrolling_footer(self):
        d = self.d
        before = d.studio.document()
        room = d.screen().availableGeometry()
        self.assertLessEqual(d.width(), room.width())
        self.assertLessEqual(d.height(), room.height())
        for width, height in ((882, 523), (768, 452)):
            # Native Windows clamps oversized requests to the guest work area.
            # Exercise both offsets from the actual available screen size.
            if self.app.platformName() == "windows":
                width = min(width, room.width() - (32 if width == 882 else 48))
                height = min(height, room.height() - (48 if height == 523 else 64))
            d.resize(width, height)
            QTest.qWait(30)
            self.assertEqual((d.width(), d.height()), (width, height))
            for index in range(d.tabs.count()):
                d.tabs.setCurrentIndex(index)
                d.tabs.tabBar().setFocus()
                self.app.processEvents()
                actions = {
                    b
                    for b in d.tabs.currentWidget().findChildren(QPushButton)
                    if b.isEnabled() and b.isVisible()
                }
                for _ in range(50):
                    control = d.focusWidget()
                    self.assertIsNotNone(control)
                    if control in actions:
                        self.assertEqual(
                            control.visibleRegion().boundingRect(), control.rect(), control.text()
                        )
                        actions.remove(control)
                    self.assertEqual(self.done.visibleRegion().boundingRect(), self.done.rect())
                    if control is self.done:
                        break
                    QTest.keyClick(control, Qt.Key_Tab)
                    self.app.processEvents()
                self.assertIs(d.focusWidget(), self.done, d.tabs.tabText(index))
                self.assertFalse([b.text() for b in actions])
        self.assertEqual(d.studio.document(), before)

    def test_automation_idle_frames_and_focus(self):
        d = self.d
        d.resize(768, 452)
        d.tabs.setCurrentWidget(d.automation)
        d.automation.routes.setFocus()
        QTest.qWait(150)
        frame = d.grab().toImage()
        for _ in range(10):
            QTest.qWait(25)
            self.assertEqual(d.grab().toImage(), frame)
            self.assertIs(d.focusWidget(), d.automation.routes)
