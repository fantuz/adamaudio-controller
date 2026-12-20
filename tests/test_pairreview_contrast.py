"""The history header must cover the space beyond its content-sized columns."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from adamcontroller.pairreviewui import PairReviewDialog
from adamcontroller.reviewui import populate
from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window
from tests.test_file_dialogs import luminance


class PairReviewContrast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_history_header_with_and_without_entries(self):
        owner = QWidget()
        self.addCleanup(dispose_window, owner)
        owner.live = False
        owner.sides = ("Left", "Right")
        owner.pair = (None, None)
        owner.setStyleSheet(STYLE)
        dialog = PairReviewDialog(owner)
        dialog.tabs.setCurrentIndex(1)
        dialog.resize(1040, 620)
        header = dialog.log.horizontalHeader()
        example = ("Complete", "2026-01-01 00:00:00", "set mute", "Verified", "Verified")
        for color in ("#ffffff", "#131313"):
            palette = QPalette()
            for role in (QPalette.Window, QPalette.Base, QPalette.Button):
                palette.setColor(role, QColor(color))
            header.setPalette(palette)
            dialog.show()
            for rows in ([], [example]):
                with self.subTest(palette=color, entries=len(rows)):
                    populate(dialog.log, rows)
                    self.app.processEvents()
                    view = header.viewport()
                    self.assertGreater(view.width() - header.length(), 12)
                    image = view.grab().toImage()
                    scale = image.devicePixelRatio()
                    # Compare the first section's padding with the unused header area.
                    padding = image.pixelColor(round(3 * scale), round(3 * scale))
                    for x in (header.length() + 4, view.width() - 4):
                        sample = image.pixelColor(round(x * scale), image.height() // 2)
                        self.assertEqual(sample.name(), padding.name())
                    # Measure the brightest rendered text in the first section.
                    text = max(
                        luminance(image.pixelColor(x, y))
                        for x in range(round(header.sectionSize(0) * scale))
                        for y in range(image.height())
                    )
                    self.assertGreaterEqual((text + 0.05) / (luminance(padding) + 0.05), 4.5)
