"""Shared read-only result tables and local exports for offline tools."""

from PySide6.QtCore import QIODevice, QSaveFile, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
)

from .dialogs import label


def fit_dialog(dialog, width, height):
    space = dialog.screen().availableGeometry().size() - QSize(32, 48)
    dialog.resize(QSize(width, height).boundedTo(space))


def table(headers):
    grid = QTableWidget(0, len(headers))
    grid.setHorizontalHeaderLabels(headers)
    grid.setSelectionBehavior(QAbstractItemView.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SingleSelection)
    grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
    # Arrow keys navigate read-only results. Tab must reach the next control
    # even when the review contains hundreds of observations.
    grid.setTabKeyNavigation(False)
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    grid.verticalHeader().hide()
    grid.setAlternatingRowColors(True)
    grid.setStyleSheet("""
    QTableWidget {background:#171c24; alternate-background-color:#1d242e;
        color:#edf2f9; gridline-color:#303d4e; font-size:13px;}
    QHeaderView::section {background:#26313e;color:#c1ccdb; padding:4px;border:0;font-size:12px;}
    QTableWidget::item:selected {background:#2d514e; color:white;}
    """)
    return grid


def populate(grid, rows, colors=None):
    grid.setUpdatesEnabled(False)
    try:
        grid.setRowCount(len(rows))
        for i, values in enumerate(rows):
            for j, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                item.setToolTip(str(text))
                if colors and j == 0 and text in colors:
                    item.setForeground(QColor(colors[text]))
                grid.setItem(i, j, item)
    finally:
        grid.setUpdatesEnabled(True)


def summary():
    line = label("", "", wrap=True)
    line.setStyleSheet("font-size:15px; font-weight:600; color:#6be6bc;")
    return line


def save_text(parent, filename, text, notice):
    path, _ = QFileDialog.getSaveFileName(
        parent, "Export", filename, "Files (*." + filename.rsplit(".", 1)[1] + ")"
    )
    if not path:
        return
    out = QSaveFile(path)
    data = text.encode("utf-8")
    if not out.open(QIODevice.WriteOnly) or out.write(data) != len(data) or not out.commit():
        notice.setText("Export failed. " + out.errorString())
        return
    notice.setText("Saved " + path)
