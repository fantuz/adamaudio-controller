"""A searchable, keyboard-accessible home for the controller's existing actions."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, label, row
from .reviewui import fit_dialog

STYLE = """
QLineEdit {
    background:#1b2029; color:#edf2f9; border:2px solid #39424f;
    padding:8px 10px; border-radius:8px; selection-background-color:#33546a;
    placeholder-text-color:#afbed1;
}
QLineEdit:focus { border-color:#a5d9ff; }
QListWidget, QScrollArea, QScrollArea > QWidget > QWidget {
    background:transparent; border:none; outline:none;
}
QListWidget::item {
    padding:10px 12px; margin:2px; color:#c6d0dd; border:2px solid transparent;
    border-radius:7px;
}
QListWidget::item:hover { background:#222b35; }
QListWidget::item:selected { background:#1e4039; color:#9bf7d8; }
QListWidget::item:selected:focus { border-color:#6be6bc; }
QPushButton#tool {
    text-align:left; padding:10px 14px; border:2px solid #303946;
    border-radius:8px; background:#202731; color:#edf2f9;
}
QPushButton#tool:hover { background:#2b3744; border-color:#596d83; }
QPushButton#tool:pressed { background:#15232b; }
QPushButton#tool:focus { border-color:#a5d9ff; }
QPushButton#tool:disabled { background:#171b22; border-color:#252d38; color:#929ead; }
QScrollBar:vertical { width:12px; background:#171b22; border-radius:6px; }
QScrollBar::handle:vertical { background:#57667a; min-height:28px; border-radius:6px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
"""


class ToolsWindow(QDialog):
    """Filter the original QActions without copying their command or permission logic."""

    def __init__(self, owner, groups):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Tools  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        self.launcher = owner.tools
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search all tools")
        self.search.setAccessibleName("Search all tools")
        self.search.setAccessibleDescription(
            "F6 moves between search, categories and results. In a search, Enter focuses "
            "the first available match. Press Enter again to choose. Use Up and Down "
            "to browse and Page Up and Page Down to skip."
        )
        self.search.setClearButtonEnabled(True)
        self.search.installEventFilter(self)
        header = row(label("Tools", "heading"), self.search)
        header.setSpacing(20)
        layout.addLayout(header)

        self.categories = QListWidget()
        self.categories.setAccessibleName("Tool categories")
        self.categories.setAccessibleDescription(
            "Select a category to filter. F6 moves to results."
        )
        self.categories.addItem("All tools")
        self.categories.setCurrentRow(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        pane = QWidget()
        self.scroll.setWidget(pane)
        columns = row(self.categories, self.scroll)
        columns.setSpacing(12)
        columns.setStretch(1, 1)
        layout.addLayout(columns, 1)
        listing = QVBoxLayout(pane)
        listing.setContentsMargins(0, 0, 8, 0)
        listing.setSpacing(8)
        self.buttons = {}
        self.reveal = QTimer(self)
        self.reveal.setSingleShot(True)
        self.reveal.timeout.connect(self._reveal_focus)
        self.scroll.viewport().installEventFilter(self)
        self.sections = []
        for name, actions in groups:
            self.categories.addItem(name)
            heading = label(name.upper(), "kicker")
            heading.setContentsMargins(2, 5, 0, 1)
            listing.addWidget(heading)
            self.sections.append((heading, actions))
            for action in actions:
                entry = button("", lambda a=action: self._launch(a), "tool")
                entry.installEventFilter(self)
                self.buttons[action] = entry
                listing.addWidget(entry)
                action.changed.connect(self._refresh)
        self.empty = label("No matching tools", "", wrap=True)
        listing.addWidget(self.empty)
        listing.addStretch()
        self.count = label("")
        self.keys = label("↑ ↓   Browse    PgUp PgDn   Skip    Enter   Choose")
        layout.addLayout(row(self.count, None, self.keys, None, button("Close", self.reject)))
        self.search.textChanged.connect(self._filter)
        self.categories.currentRowChanged.connect(self._category)
        QShortcut(QKeySequence.Find, self, activated=self._find)
        QShortcut(QKeySequence("F6"), self, activated=lambda: self._move_section(1))
        QShortcut(QKeySequence("Shift+F6"), self, activated=lambda: self._move_section(-1))
        self._refresh()
        self.search.setFocus()
        fit_dialog(self, 590, 548)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_columns()

    def _fit_columns(self):
        # A narrow window keeps every group in a single searchable column.
        rail = self.categories
        rail.setFixedWidth(rail.sizeHintForColumn(0) + 20)
        wide = self.width() >= rail.width() + max(365, self.minimumWidth() + 12)
        if not wide:
            rail.setCurrentRow(0)
        self.layout().setSpacing(14 if wide else 8)
        rail.setVisible(wide)
        self.keys.setVisible(wide)

    def _find(self):
        self.search.setFocus()
        self.search.selectAll()

    def _move_section(self, step):
        """Change focus only. A narrow window has no category rail."""
        controls = [self.search]
        if self.categories.isVisible():
            controls.append(self.categories)
        target = next((b for b in self.buttons.values() if b.isVisible() and b.isEnabled()), None)
        if target:
            controls.append(target)
        current = self.focusWidget()
        if current in self.buttons.values():
            current = target
        index = controls.index(current) if current in controls else (-1 if step > 0 else 0)
        controls[(index + step) % len(controls)].setFocus(Qt.ShortcutFocusReason)

    def _filter(self):
        # A search always includes other categories.
        with QSignalBlocker(self.categories):
            self.categories.setCurrentRow(0)
        self._refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def _category(self):
        with QSignalBlocker(self.search):
            self.search.clear()
        self._refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def _refresh(self):
        words = self.search.text().casefold().split()
        category = self.categories.currentRow()
        count = 0
        enabled = []
        for index, (heading, actions) in enumerate(self.sections, 1):
            previous = count
            for action in actions:
                entry = self.buttons[action]
                title = action.text().removesuffix("…")
                caption = title.replace("&&", "&")
                text = f"{heading.text()} {caption}".casefold()
                shown = (
                    action.isVisible()
                    and category in (0, index)
                    and all(word in text for word in words)
                )
                if entry.hasFocus() and not (shown and action.isEnabled()):
                    self.search.setFocus()
                if entry.text() != title:
                    entry.setText(title)
                    entry.setAccessibleName(caption)
                entry.setEnabled(action.isEnabled())
                entry.setVisible(shown)
                if shown:
                    if action.isEnabled():
                        enabled.append((entry, heading.text()))
                    else:
                        entry.setAccessibleDescription(f"{heading.text()}. Unavailable.")
                count += int(shown)
            heading.setVisible(count > previous)
        self.empty.setVisible(count == 0)
        self.count.setText(f"{count} tool" + ("" if count == 1 else "s"))
        self.keys.setText(
            "↑ ↓   Browse    Enter   Focus, then choose"
            if words and enabled
            else "↑ ↓   Browse    PgUp PgDn   Skip    Enter   Choose"
        )
        self.count.setAccessibleName(self.count.text() + " matching")
        status = f"{len(enabled)} available. F6 moves between sections."
        if self.count.accessibleDescription() != status:
            self.count.setAccessibleDescription(status)
        for i, (entry, section) in enumerate(enabled, 1):
            detail = f"{section}. {i} of {len(enabled)} available. Enter to open."
            if entry.accessibleDescription() != detail:
                entry.setAccessibleDescription(detail)
        # Reserve the longest available caption even while filtering. Font
        # metrics can differ substantially between native and offscreen Qt.
        widest = max(
            (b.sizeHint().width() for a, b in self.buttons.items() if a.isVisible()), default=0
        )
        margins = self.layout().contentsMargins()
        gutter = self.scroll.widget().layout().contentsMargins().right()
        scrollbar = self.scroll.verticalScrollBar().sizeHint().width()
        self.setMinimumWidth(
            margins.left()
            + margins.right()
            + widest
            + gutter
            + scrollbar
            + 2 * self.scroll.frameWidth()
        )
        self._fit_columns()

    def _reveal_focus(self):
        # A resize can hide the category rail and add a scrollbar in two
        # separate layout passes. Use the final viewport and the current focus.
        target = self.focusWidget()
        if target not in self.buttons.values() or not target.isVisible():
            return
        view = self.scroll.viewport()
        rect = target.rect().translated(target.mapTo(view, target.rect().topLeft()))
        bar = self.scroll.verticalScrollBar()
        if rect.bottom() >= view.height():
            bar.setValue(bar.value() + rect.bottom() - view.height() + 1)
        elif rect.top() < 0:
            bar.setValue(bar.value() + rect.top())

    def eventFilter(self, widget, event):
        if event.type() in (QEvent.FocusIn, QEvent.Resize, QEvent.Move):
            if widget is self.scroll.viewport() or widget.hasFocus():
                self.reveal.start(0)
        if event.type() == QEvent.KeyPress and not event.modifiers():
            arrow = event.key() in (Qt.Key_Up, Qt.Key_Down)
            page = event.key() in (Qt.Key_PageUp, Qt.Key_PageDown)
            edge = widget is not self.search and event.key() in (Qt.Key_Home, Qt.Key_End)
            if arrow or page or edge:
                targets = [b for b in self.buttons.values() if b.isVisible() and b.isEnabled()]
                if targets:
                    forward = event.key() in (Qt.Key_Down, Qt.Key_PageDown, Qt.Key_End)
                    current = targets.index(widget) if widget in targets else (-1 if forward else 0)
                    if edge:
                        index = -1 if forward else 0
                    elif page:
                        height = max(
                            1, targets[0].height() + self.scroll.widget().layout().spacing()
                        )
                        step = max(1, self.scroll.viewport().height() // height - 1)
                        index = max(
                            0, min(len(targets) - 1, current + (step if forward else -step))
                        )
                    else:
                        index = (current + (1 if forward else -1)) % len(targets)
                    target = targets[index]
                    target.setFocus(Qt.TabFocusReason)
                    self.scroll.ensureWidgetVisible(target, 0, 8)
                return True
        return super().eventFilter(widget, event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Enter, Qt.Key_Return):
            if event.isAutoRepeat() or event.modifiers() & ~Qt.KeypadModifier:
                return
            focused = self.focusWidget()
            # Some results immediately change a level. A search can only move focus.
            if focused is self.search and self.search.text().strip():
                for entry in self.buttons.values():
                    if entry.isVisible() and entry.isEnabled():
                        entry.setFocus(Qt.TabFocusReason)
                        break
            elif isinstance(focused, QPushButton):
                focused.click()
            return
        super().keyPressEvent(event)

    def done(self, result):
        super().done(result)
        self.launcher.window().activateWindow()
        self.launcher.setFocus()

    def _launch(self, action):
        if (
            self.isVisible()
            and self.launcher.isEnabled()
            and self.buttons[action].isVisible()
            and action.isEnabled()
            and action.isVisible()
        ):
            self.accept()
            action.trigger()
