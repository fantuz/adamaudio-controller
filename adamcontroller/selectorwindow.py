"""Explicit, keyboard-friendly choices for controls beside sliders."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QDialog, QListWidget, QPushButton, QVBoxLayout

from .dialogs import button, label, row

_STYLE = """
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item {
    color: #edf2f9; background: #1b2029; border: 2px solid #303946;
    border-radius: 8px; padding: 9px 12px; margin: 3px 0;
}
QListWidget::item:hover { background: #293443; border-color: #536677; }
QListWidget::item:selected { background: #183e38; color: #acffdf; border-color: #6be6bc; }
QListWidget:focus::item:selected { border-color: #a5d9ff; }
"""


class ChoiceDialog(QDialog):
    """Stage exactly one selection. Closing the window leaves the caller unchanged."""

    def __init__(self, source):
        super().__init__(source)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(source.title)
        self.setStyleSheet(_STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addLayout(
            row(
                label(source.title, "heading"),
                None,
                label("Current · " + source.currentText(), "pill"),
            )
        )
        layout.addWidget(label(source.hint, "", wrap=True))
        self.options = QListWidget()
        self.options.setAccessibleName(source.title)
        self.options.setUniformItemSizes(True)
        self.options.addItems([text for text, _ in source.choices])
        self.options.setCurrentRow(source.currentIndex())
        layout.addWidget(self.options)
        self.confirm = button(source.confirm_text, self.accept, "primary")
        self.cancel = button("Cancel", self.reject)
        self.confirm.setEnabled(False)
        self.options.currentRowChanged.connect(
            lambda i: self.confirm.setEnabled(i >= 0 and i != source.currentIndex())
        )
        layout.addLayout(row(None, self.cancel, self.confirm))
        self.setTabOrder(self.options, self.confirm)
        self.setTabOrder(self.confirm, self.cancel)
        self.options.setFocus()
        self.ensurePolished()
        height = self.options.sizeHintForRow(0) * min(6, self.options.count())
        self.resize(410, self.sizeHint().height() - self.options.sizeHint().height() + height)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                if self.focusWidget() in (self.confirm, self.cancel):
                    self.focusWidget().click()
                elif self.confirm.isEnabled():
                    self.confirm.setFocus()
            return
        super().keyPressEvent(event)


class ChoiceButton(QPushButton):
    """Show the active value. Only a confirmed dialog selection activates a new value."""

    currentIndexChanged = Signal(int)
    textActivated = Signal(str)

    def __init__(self, title, hint, confirm):
        super().__init__()
        self.title = title
        self.hint = hint
        self.confirm_text = confirm
        self.choices = []
        self._index = -1
        self.dialog = None
        self.setAccessibleName(title)
        self.setToolTip(hint)
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.choose)

    def addItem(self, text, data=None):
        self.choices.append((text, data))
        if self._index < 0:
            self.setCurrentIndex(0)

    def addItems(self, labels):
        for text in labels:
            self.addItem(text)

    def reset_choices(self, choices):
        if self.dialog:
            self.dialog.reject()
        self.choices = list(choices)
        self._index = -1
        self.setCurrentIndex(0)

    def currentIndex(self):
        return self._index

    def currentText(self):
        return self.choices[self._index][0] if self._index >= 0 else ""

    def currentData(self):
        return self.choices[self._index][1] if self._index >= 0 else None

    def setCurrentText(self, text):
        for i, (name, _) in enumerate(self.choices):
            if name == text:
                self.setCurrentIndex(i)
                return

    def setCurrentIndex(self, index):
        if not 0 <= index < len(self.choices) or index == self._index:
            return
        if self.dialog:
            self.dialog.reject()
        self._index = index
        self.setText(self.currentText().replace("&", "&&") + "   ›")
        self.setAccessibleName(f"{self.title}, {self.currentText()}")
        self.setAccessibleDescription(self.hint)
        self.currentIndexChanged.emit(index)

    def choose(self):
        if self.dialog or not self.isEnabled() or len(self.choices) < 2:
            return
        self.dialog = ChoiceDialog(self)
        self.dialog.finished.connect(self._finished)
        self.dialog.open()

    def _finished(self, result):
        dialog, self.dialog = self.dialog, None
        index = dialog.options.currentRow()
        if not self.isVisible() or not self.isEnabled():
            return
        self.window().activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        if result == QDialog.Accepted and index >= 0 and index != self._index:
            self.setCurrentIndex(index)
            self.textActivated.emit(self.currentText())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_F4) or (
            event.key() == Qt.Key_Down and event.modifiers() == Qt.AltModifier
        ):
            if not event.isAutoRepeat():
                self.choose()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange and not self.isEnabled() and self.dialog:
            self.dialog.reject()

    def hideEvent(self, event):
        if self.dialog:
            self.dialog.reject()
        super().hideEvent(event)
