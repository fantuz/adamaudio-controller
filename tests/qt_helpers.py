"""Helpers for offscreen tests that pump Qt events without running app.exec()."""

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
