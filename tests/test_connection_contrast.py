"""Check the painted Connection checks pages in the controller theme (#150)."""

import os
import unittest
from types import SimpleNamespace

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from adamcontroller.connectionui import ConnectionDialog
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance


class ConnectionContrast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def open_dialog(self, background):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.automation = SimpleNamespace(gateway=None, http=None, osc=None)
        owner.browser = SimpleNamespace(remote=None)
        owner.midi = SimpleNamespace(port=None)
        dialog = ConnectionDialog(owner)
        self.addCleanup(dispose_window, dialog)
        phone = dialog.phone
        # Set the desktop surface roles locally, without changing other windows.
        palette = QPalette()
        for role in (QPalette.Window, QPalette.Base, QPalette.Button):
            palette.setColor(role, QColor(background))
        for i in range(dialog.tabs.count()):
            dialog.tabs.widget(i).widget().setPalette(palette)
        for widget in (dialog.tabs.tabBar(), phone.port, phone.cert, phone.key):
            widget.setPalette(palette)
        owner.setStyleSheet(STYLE)
        dialog.resize(840, 640)
        dialog.show()
        return dialog

    def check_contrast(self, text, surface):
        low, high = sorted(map(luminance, (text, surface)))
        self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, (text.name(), surface.name()))

    def check_paint(self, dialog, widget, rect=None):
        # Grab the composited background beneath transparent labels. Tab text is
        # painted by the style and can differ from the tab bar's palette.
        self.assertTrue(widget.isVisible())
        region = QRect(rect or widget.rect())
        region.moveTopLeft(widget.mapTo(dialog, region.topLeft()))
        image = dialog.grab(region).toImage().convertToFormat(QImage.Format_RGBA8888)
        self.assertFalse(image.isNull())
        pixels = np.frombuffer(image.constBits(), np.uint8).reshape(-1, 4)[:, :3]
        surface = QColor(*np.median(pixels, axis=0).astype(int).tolist())
        ink = QColor(*pixels[pixels.sum(axis=1).argmax()].tolist())
        self.check_contrast(ink, surface)

    def test_both_pages_and_tabs_on_open_and_return(self):
        for background in ("white", "#242426"):
            dialog = self.open_dialog(background)
            bar = dialog.tabs.tabBar()
            for page in (0, 1, 0):
                dialog.tabs.setCurrentIndex(page)
                dialog.refresh()
                self.app.processEvents()
                for tab in (0, 1):
                    with self.subTest(background=background, page=page, tab=tab):
                        self.check_paint(dialog, bar, bar.tabRect(tab).adjusted(5, 4, -5, -4))
                with self.subTest(background=background, page=page):
                    value = dialog.phone.note if page else dialog.values["Controller status"]
                    dialog.tabs.currentWidget().ensureWidgetVisible(value)
                    self.check_paint(dialog, value)
            self.assertIsNone(dialog.phone.server)

    def test_phone_fields_placeholders_and_selection(self):
        for background in ("white", "#242426"):
            dialog = self.open_dialog(background)
            dialog.tabs.setCurrentIndex(1)
            self.app.processEvents()
            phone = dialog.phone
            for field, edit in (
                ("host", phone.host.lineEdit()),
                ("port", phone.port.findChild(QLineEdit)),
                ("certificate", phone.cert),
                ("key", phone.key),
            ):
                with self.subTest(background=background, field=field):
                    dialog.tabs.currentWidget().ensureWidgetVisible(edit)
                    self.check_paint(dialog, edit)
                    palette = edit.palette()
                    self.check_contrast(palette.text().color(), palette.base().color())
                    self.check_contrast(
                        palette.highlightedText().color(), palette.highlight().color()
                    )
            self.assertIsNone(phone.server)
