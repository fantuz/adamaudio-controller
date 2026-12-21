"""Keyboard and display helpers shared by the desktop dialogs."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QComboBox, QFrame, QScrollArea, QStyle, QVBoxLayout, QWidget


def focus_key(dialog, widget, index):
    """The shortcut changes focus only. It never invokes an action or saves a value."""
    shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), dialog)
    shortcut.setContext(Qt.WidgetWithChildrenShortcut)
    hint = shortcut.key().toString(QKeySequence.NativeText)
    widget.setToolTip(f"{widget.accessibleName()} · {hint}")
    widget.setAccessibleDescription(f"{hint} to focus. {widget.accessibleDescription()}")

    def focus():
        if widget.isVisible() and widget.isEnabled():
            widget.setFocus(Qt.ShortcutFocusReason)
            parent = widget.parentWidget()
            while parent is not None and parent is not dialog:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(widget, 8, 8)
                parent = parent.parentWidget()

    shortcut.activated.connect(focus)
    return hint


def stable_scrollbar(area):
    # On short Windows desktops the outer scrollbar can animate through
    # an otherwise unchanged replay. Keep the thumb visible and stationary.
    area.verticalScrollBar().setStyleSheet("""
        QScrollBar { widget-animation-duration: 0; }
        QScrollBar:vertical {
            width:14px; background:#171b22; margin:0; border:0; border-radius:6px;
        }
        QScrollBar::handle:vertical {
            min-height:30px; background:#71859c; border-radius:6px;
        }
        QScrollBar::handle:vertical:pressed { background:#a5d9ff; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            height:0; border:0; background:transparent;
        }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
            background:transparent;
        }
    """)


class ScrollForm(QScrollArea):
    """Keep the form's minimum content size even on a short desktop."""

    def __init__(self, dialog):
        super().__init__(dialog)
        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self)
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName(dialog.windowTitle())
        body = QWidget()
        self.form = QVBoxLayout(body)
        self.setWidget(body)
        self.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)

    def fit(self, preferred):
        dialog = self.window()
        room = self.screen().availableGeometry()
        self.form.activate()
        bar = self.verticalScrollBar().sizeHint().width()
        width = min(max(preferred, self.form.minimumSize().width() + bar), room.width() - 32)
        height = max(self.form.minimumSize().height(), self.form.heightForWidth(width - bar))
        dialog.resize(width, min(height, room.height() - 48))


class ChoiceBox(QComboBox):
    """Keep the closed field compact and size its list for the current screen."""

    def __init__(self, name, parent=None):
        super().__init__(parent)
        # Install the list style before Qt creates the delegate. A native menu
        # can ignore maxVisibleItems and obscure the entire dialog.
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.setMaxVisibleItems(8)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(name)
        self.setAccessibleDescription("Open with F4. Choose with Enter or cancel with Escape.")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F4 and event.modifiers() == Qt.NoModifier:
            event.accept()
            if not event.isAutoRepeat():
                self.showPopup()
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        # Scrolling a page past a closed list must not silently edit settings.
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)

    def showPopup(self):
        if not self.count() or not self.isEnabled():
            return
        view = self.view()
        view.setAccessibleName(self.accessibleName())
        space = self.screen().availableGeometry()
        rows = min(self.count(), self.maxVisibleItems())
        height = max(28, view.fontMetrics().height() + 6)
        if rows * height + 4 > space.height():
            # Prefer a complete list when possible. Preserve legibility at high DPI.
            height = max(view.fontMetrics().height() + 1, (space.height() - 4) // rows)
        style = (
            f"QAbstractItemView::item {{ min-height: {height}px; padding: 0 8px; }}"
            "QAbstractItemView::item:selected { background: #334c53; color: #edf2f9; }"
        )
        if view.styleSheet() != style:
            view.setStyleSheet(style)
        # Reserve space for the scrollbar on short screens even when a list
        # had enough room on its previous display.
        extent = view.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        metrics = view.fontMetrics()
        widest = max(metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count()))
        width = max(view.sizeHintForColumn(0), widest + 16) + extent + 4
        view.setMinimumWidth(min(width, max(1, space.width() - 6)))
        super().showPopup()
        # Qt may crop the list to one side of the field, even when all desired
        # rows fit on screen. Overlap the field by the deficit on short desktops.
        popup = view.window()
        if view.isVisible() and popup is not self.window():
            rect = popup.geometry()
            frame = rect.height() - view.viewport().height()
            size = view.sizeHintForRow(0)
            if size > 0:
                rows = min(rows, max(1, (space.height() - frame) // size))
                bottom = rect.bottom()
                rect.setHeight(rows * size + frame)
                if rect.top() < self.mapToGlobal(self.rect().topLeft()).y():
                    rect.moveBottom(bottom)
            rect.setWidth(min(rect.width(), space.width()))
            rect.moveTop(max(space.top(), min(rect.top(), space.bottom() - rect.height() + 1)))
            rect.moveLeft(max(space.left(), min(rect.left(), space.right() - rect.width() + 1)))
            if rect != popup.geometry():
                popup.setGeometry(rect)
                view.doItemsLayout()
        if view.isVisible() and self.currentIndex() >= 0:
            view.scrollTo(view.currentIndex())
