"""Connection setup and desktop preferences."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .session import endpoint


def label(text, name="hint", wrap=False):
    w = QLabel(text)
    w.setObjectName(name)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(wrap)
    return w


def button(text, slot, name="", help_text=""):
    item = QPushButton(text)
    item.setAutoDefault(False)
    item.setObjectName(name)
    item.setCursor(Qt.PointingHandCursor)
    item.clicked.connect(lambda checked=False: slot())
    if help_text:
        item.setToolTip(help_text)
    return item


def row(*widgets):
    box = QHBoxLayout()
    box.setSpacing(8)
    for widget in widgets:
        if widget is None:
            box.addStretch()
        else:
            box.addWidget(widget)
    return box


def card(horizontal=False):
    frame = QFrame()
    frame.setObjectName("card")
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    layout.setContentsMargins(15, 14, 15, 14)
    layout.setSpacing(10)
    return frame, layout


class Setup(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Monitor pair")
        self.setMinimumWidth(422)
        self.setModal(True)
        self.owner = parent
        self.fields = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 22, 23, 22)
        layout.setSpacing(13)
        layout.addWidget(label("Connect your A7Vs", "heading"))
        layout.addWidget(
            label(
                "Connect each monitor to your LAN. Keep XLR or RCA connected for audio. Close other monitor control apps.",
                wrap=True,
            )
        )
        self.search = button("Find monitors on this network", self.scan)
        layout.addWidget(self.search)
        for i, side in enumerate(("LEFT", "RIGHT")):
            layout.addWidget(label(side + "   /   IPv4 ADDRESS", "kicker"))
            field = QComboBox()
            field.setEditable(True)
            field.setInsertPolicy(QComboBox.NoInsert)
            field.lineEdit().setPlaceholderText("Enter IPv4 address or select a monitor")
            field.setEditText(str(parent.settings.value(f"endpoint{i}", "")))
            field.setMaxVisibleItems(5)
            self.fields.append(field)
            layout.addWidget(field)
        self.help = label(
            "Discovery uses mDNS. You can also enter IP addresses directly. The default UDP port is 49494.",
            wrap=True,
        )
        self.help.setMinimumHeight(53)
        layout.addWidget(self.help)
        self.flip = button("Swap L / R", self.swap)
        self.link = button("Connect read-only", self.connect_pair, "primary")
        layout.addLayout(row(self.flip, None, self.link))
        layout.addWidget(button("Use simulated monitors", self.use_demo))
        self.adjustSize()

    def swap(self):
        a, b = self.fields
        x, y = a.currentText(), b.currentText()
        a.setEditText(y)
        b.setEditText(x)

    def scan(self):
        if self.owner.dispatch("discover"):
            self.search.setText("Searching…")
            for b in [self.link, self.search, self.flip]:
                b.setEnabled(False)

    def results(self, result):
        for b in [self.link, self.search, self.flip]:
            b.setEnabled(True)
        self.search.setText("Search again")
        if not result.found:
            self.help.setText(
                result.error
                or "No OCA devices found. Check cables and the local network, or enter both IP addresses above."
            )
            return
        for i, field in enumerate(self.fields):
            field.clear()
            for name, ip, port in result.found:
                field.addItem(f"{ip}:{port}  ·  {name}")
            field.setCurrentIndex(i if i < field.count() else -1)
        self.help.setText(
            f"Found {len(result.found)} OCA device(s). Verify the addresses and channel order. Only A7V pairs can be controlled."
        )

    def connect_pair(self):
        values = [f.currentText().split("  ·  ")[0].strip() for f in self.fields]
        try:
            left, right = [endpoint(v) for v in values]
            if left[0] == right[0]:
                raise ValueError("Select two different speakers.")
        except ValueError as exc:
            self.help.setText(str(exc))
            return
        if self.owner.connect_pair(values):
            self.accept()

    def use_demo(self):
        if self.owner.connect_pair(None):
            self.accept()


class Options(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Preferences")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 22, 23, 22)
        layout.setSpacing(14)
        layout.addWidget(label("Preferences", "heading"))
        self.ceiling = QDoubleSpinBox()
        self.ceiling.setRange(-20, 6)
        self.ceiling.setDecimals(1)
        self.ceiling.setSingleStep(0.5)
        self.ceiling.setSuffix(" dB")
        self.ceiling.setValue(owner.ceiling / 2)
        self.ceiling.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.ceiling.setFixedWidth(95)
        layout.addLayout(
            row(
                label("Maximum level", ""),
                None,
                button("−", self.ceiling.stepDown),
                self.ceiling,
                button("+", self.ceiling.stepUp),
            )
        )
        layout.addWidget(
            label(
                "Limits level commands to the louder monitor in 0.5 dB steps. It won’t change the current level or limit other controllers.",
                wrap=True,
            )
        )
        self.keys = QCheckBox("Enable global shortcuts")
        self.keys.setChecked(owner.keys)
        layout.addWidget(self.keys)
        frame, keys = card()
        for key, name in [
            ("F9 / F10", "Level down / up"),
            ("F11", "Mute / unmute"),
            ("F12", "Dim / restore"),
        ]:
            keys.addLayout(row(label(name), None, label("Ctrl + Shift + " + key, "")))
        layout.addWidget(frame)
        layout.addWidget(
            label(
                "You can map a programmable USB dial to these shortcuts. In the main window, use the fader or the − and + keys.",
                wrap=True,
            )
        )
        self.auto = QCheckBox("Sleep on Windows lock and wake on unlock")
        self.auto.setChecked(owner.auto)
        if sys.platform == "win32":
            layout.addWidget(self.auto)
            layout.addWidget(
                label(
                    "Only wakes a pair that this session put to sleep. Requires control to be enabled and both speakers online.",
                    wrap=True,
                )
            )
        self.hide = QCheckBox("Close to the system tray")
        self.hide.setChecked(owner.hide_on_close)
        self.hide.setEnabled(owner.tray is not None)
        layout.addWidget(self.hide)
        layout.addLayout(
            row(None, button("Cancel", self.reject), button("Save", self.accept, "primary"))
        )
