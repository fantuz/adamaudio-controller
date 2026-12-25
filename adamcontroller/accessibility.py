"""Keyboard help and screen reader feedback for the controller window."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog, QGridLayout, QPushButton, QVBoxLayout

from .art import db
from .desktop import keys_for
from .dialogs import button, label, row

FOCUS_LEVEL = "Ctrl+L"


def describe(widget, name, description=""):
    # An identical background read should never prompt another announcement.
    if widget.accessibleName() != name:
        widget.setAccessibleName(name)
    if widget.accessibleDescription() != description:
        widget.setAccessibleDescription(description)


def describe_level(owner, value, stage=""):
    """Expose dB alongside Qt's native slider value, which counts half-steps."""
    fader = owner.fader
    title = owner.level_title.text().capitalize()
    reading = f"{stage}{db(value)} dB" if value is not None else "unavailable"
    state = owner.badge.text()
    if fader.isEnabled():
        detail = f"Arrow keys adjust by 0.5 dB. Range {db(fader.floor)} to {db(fader.limit)} dB."
        if len(owner.pair) == 2:
            detail += " Follows the louder channel and preserves balance."
        if owner.dimmed:
            detail += " Adjusting level cancels Dim restore."
    elif not owner.pair:
        detail = "No monitor reading."
    elif not owner.enabled:
        detail = "Controls locked."
    elif any(ch.sleep for ch in owner.pair):
        detail = "Monitor asleep."
    elif any(ch.voicing != "Ext" for ch in owner.pair):
        detail = "Level requires Ext on every monitor."
    elif value is None:
        detail = "Level unavailable."
    else:
        detail = "Balance exceeds the level limit."
    describe(fader, f"{title}, {reading}", f"{state}. {detail}")
    describe(owner.display, f"{title}, {reading}")
    for item, verb in ((owner.down, "Decrease"), (owner.up, "Increase")):
        describe(item, f"{verb} {title.lower()} by 0.5 dB", f"{state}. Current level {reading}.")


class ToolsButton(QPushButton):
    """Open Tools without waiting for platform-specific button animation."""

    def __init__(self):
        super().__init__("Tools…")
        self.setAccessibleName("Tools")
        self.setToolTip("Search tools or browse by category")
        self.setObjectName("bar")
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Enter, Qt.Key_Return) and event.modifiers() in (
            Qt.NoModifier,
            Qt.KeypadModifier,
        ):
            event.accept()
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)


class KeyboardGuide(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Keyboard guide")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Controller shortcuts", "heading"))
        layout.addWidget(
            label(
                "Controller and Tools shortcuts. Adjust level keys in Tools → Appearance & keys.",
                wrap=True,
            )
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        down, up, mute, dim = (key if key != "+" else "+ or =" for key in keys_for(owner.settings))
        for i, (keys, action) in enumerate(
            (
                (
                    QKeySequence(FOCUS_LEVEL).toString(QKeySequence.NativeText),
                    "Focus the level slider when available",
                ),
                ("Arrow keys", "Adjust the focused slider by 0.5 dB"),
                (down, "Decrease level by 0.5 dB"),
                (up, "Increase level by 0.5 dB"),
                (mute, "Mute or unmute"),
                (dim, "Dim or restore"),
                ("Tab / Shift+Tab", "Move forward or back"),
                ("F6 / Shift+F6", "Switch sections in Tools"),
                ("Space", "Press the focused button"),
                ("F1 / Esc", "Open or close this guide"),
            )
        ):
            grid.addWidget(label(keys, ""), i, 0)
            grid.addWidget(label(action, "", wrap=True), i, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addLayout(row(None, button("Close", self.reject, "primary")))
        self.resize(445, self.heightForWidth(445))
