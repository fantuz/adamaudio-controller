"""Qt file and input dialogs must stay legible on a light desktop."""

import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListView,
    QSpinBox,
    QTreeView,
    QWidget,
)

from adamcontroller.theme import STYLE
from tests.qt_helpers import dispose_window


def luminance(color):
    def linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, color.getRgbF()[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class DialogContrast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sample = self.folder / "Studio left.cal"
        self.sample.write_text("1000 0.0\n", encoding="utf-8")
        self.owner = QWidget()
        self.addCleanup(dispose_window, self.owner)

    def show(self, dialog):
        # Reproduce a light system palette without changing the global test application.
        light = QPalette()
        for role in (QPalette.Window, QPalette.Base, QPalette.Button, QPalette.AlternateBase):
            light.setColor(role, QColor("white"))
        dialog.setPalette(light)
        self.owner.setStyleSheet(STYLE)
        dialog.show()

    def picker(self, mode, accept=QFileDialog.AcceptOpen):
        dialog = QFileDialog(self.owner)
        dialog.setOption(QFileDialog.DontUseNativeDialog)
        dialog.setAcceptMode(accept)
        dialog.setFileMode(mode)
        dialog.setDirectory(str(self.folder))
        dialog.setSidebarUrls([QUrl.fromLocalFile(str(self.folder))])
        dialog.setNameFilters(["Microphone text (*.txt *.cal *.csv *.frd)", "All files (*)"])
        dialog.setViewMode(QFileDialog.Detail)
        dialog.resize(660, 476)
        self.show(dialog)
        return dialog

    def check_colors(self, widget):
        for group in (QPalette.Active, QPalette.Inactive):
            for text, surface in (
                (QPalette.Text, QPalette.Base),
                (QPalette.HighlightedText, QPalette.Highlight),
            ):
                colors = [widget.palette().color(group, role) for role in (text, surface)]
                low, high = sorted(map(luminance, colors))
                self.assertGreaterEqual(
                    (high + 0.05) / (low + 0.05),
                    4.5,
                    (widget.objectName(), group, [color.name() for color in colors]),
                )

    def check_surface(self, widget):
        # Sections and viewports can paint over a correct palette.
        self.assertTrue(widget.isVisible())
        image = widget.grab().toImage().convertToFormat(QImage.Format_Grayscale8)
        self.assertFalse(image.isNull())
        pixels = np.frombuffer(image.constBits(), dtype=np.uint8)
        rows = pixels.reshape(image.height(), image.bytesPerLine())[:, : image.width()]
        self.assertLess(float(np.median(rows)), 90, widget.objectName())

    def test_microphone_picker_first_paint_selection_and_views(self):
        dialog = self.picker(QFileDialog.ExistingFile)
        tree = dialog.findChild(QTreeView, "treeView")
        sidebar = dialog.findChild(QListView, "sidebar")
        edit = dialog.findChild(QLineEdit, "fileNameEdit")
        for phase in ("first", "settled"):
            with self.subTest(phase=phase):
                for control in (tree, sidebar, edit):
                    self.check_colors(control)
                for surface in (
                    tree.viewport(),
                    tree.header().viewport(),
                    sidebar.viewport(),
                    edit,
                ):
                    self.check_surface(surface)
            QTest.qWait(30)
        for name in ("lookInCombo", "fileTypeCombo"):
            box = dialog.findChild(QComboBox, name)
            self.check_surface(box)
            self.check_colors(box.view())
        dialog.setViewMode(QFileDialog.List)
        listing = dialog.findChild(QListView, "listView")
        self.check_colors(listing)
        self.check_surface(listing.viewport())
        edit.setFocus()
        edit.setText(self.sample.name)
        edit.selectAll()
        self.assertEqual(edit.selectedText(), self.sample.name)
        dialog.accept()
        self.assertEqual(dialog.result(), QFileDialog.Accepted)
        self.assertEqual(Path(dialog.selectedFiles()[0]).resolve(), self.sample.resolve())

    def test_save_filter_and_cancel_do_not_create_a_file(self):
        dialog = self.picker(QFileDialog.AnyFile, QFileDialog.AcceptSave)
        dialog.selectNameFilter("All files (*)")
        self.assertEqual(dialog.selectedNameFilter(), "All files (*)")
        edit = dialog.findChild(QLineEdit, "fileNameEdit")
        self.check_colors(edit)
        edit.setText("new.csv")
        QTest.keyClick(edit, Qt.Key_Escape)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(dialog.result(), QFileDialog.Rejected)
        self.assertFalse((self.folder / "new.csv").exists())

    def test_directory_picker_navigation(self):
        dialog = self.picker(QFileDialog.Directory)
        child = self.folder / "Profiles"
        child.mkdir()
        dialog.setDirectory(str(child))
        self.check_surface(dialog.findChild(QTreeView, "treeView").viewport())
        self.assertEqual(Path(dialog.directory().absolutePath()).resolve(), child.resolve())
        dialog.reject()

    def test_input_dialog_text_and_number(self):
        dialog = QInputDialog(self.owner)
        dialog.setTextValue("Nearfield")
        self.show(dialog)
        edit = dialog.findChild(QLineEdit)
        self.check_surface(edit)
        self.check_colors(edit)
        dialog.setIntValue(75)
        spin = dialog.findChild(QSpinBox)
        self.check_surface(spin)
        self.check_colors(spin)
        self.assertEqual(spin.value(), 75)
        dialog.reject()
