"""Helpers for offscreen tests that pump Qt events without running app.exec()."""

from time import monotonic

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid


def press_focused(key, modifier=Qt.NoModifier):
    # A null target can terminate the native Qt test process before Python can report it.
    target = QApplication.focusWidget()
    if target is None or not isValid(target) or not target.isVisible() or not target.isEnabled():
        raise AssertionError("No active keyboard target for the simulated keypress")
    QTest.keyClick(target, key, modifier)


def click_popup_row(box, row):
    """Send one pointer selection. Keep the first failure, including silent misses."""
    view = box.view()
    viewport = view.viewport()
    app = QApplication.instance()
    index = view.model().index(row, 0)
    if not view.isVisible() or not index.isValid() or row == box.currentIndex():
        raise AssertionError("Expected an open list and a different, valid target row")
    if not QTest.qWaitForWindowExposed(view.window(), 1500):
        raise AssertionError("Popup did not reach the visible desktop")
    # Let Qt retire the release from the press that opened the popup. Then
    # move the pointer as a user would and measure the row after layout settles.
    QTest.qWait(app.doubleClickInterval() + 50)
    QTest.mouseMove(viewport, view.visualRect(index).center())
    QTest.qWait(20)
    bounds = view.visualRect(index)
    point = bounds.center()

    def state():
        return dict(
            visible=view.isVisible(),
            selected=box.currentIndex(),
            highlighted=view.currentIndex().row(),
            focus=box.window().focusWidget() is box,
            row_bounds=view.visualRect(index).getRect(),
            viewport=viewport.rect().getRect(),
        )

    before = state()
    if not before["visible"] or not viewport.rect().contains(bounds) or view.indexAt(point) != index:
        raise AssertionError(f"Target row {row} is not clickable: {before}")
    start = monotonic()
    QTest.mouseClick(viewport, Qt.LeftButton, pos=point)
    # Allow queued focus and commit signals to finish, never re-issue the click.
    QTest.qWait(20)
    while (view.isVisible() or box.currentIndex() != row) and monotonic() - start < 1.0:
        QTest.qWait(10)
    after = state()
    if after["visible"] or after["selected"] != row:
        raise AssertionError(
            f"Popup click missed on {app.platformName()} at {box.devicePixelRatioF():g}x, "
            f"row {row}, point ({point.x()}, {point.y()}), before={before}, after={after}"
        )


def dispose_window(window):
    """Close workers first, then finish deleting this fixture and its children."""
    if not isValid(window):
        return
    if not window.close():
        raise AssertionError("Test window refused to close")
    if isValid(window):
        window.deleteLater()
        QCoreApplication.sendPostedEvents(window, QEvent.DeferredDelete)
    if isValid(window):
        raise AssertionError("Test window survived deferred deletion")
