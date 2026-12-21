"""Connection setup and desktop preferences."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .desktopcontrols import ChoiceBox, ScrollForm, focus_key
from .discovery import Scan
from .models import A_SERIES, PROFILES
from .platforms import KEY_BANKS
from .protocol import distinct_targets
from .searchretry import SearchRetry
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
        self.setWindowTitle("Monitor connection")
        self.setModal(True)
        self.owner = parent
        self.fields = []
        self.body = ScrollForm(self)
        layout = self.body.form
        layout.setContentsMargins(23, 22, 23, 22)
        layout.setSpacing(13)
        layout.addWidget(label("Connect A Series monitors", "heading"))
        self.intro = label(
            "Close other controllers. A4V, A44H, A77H and A8H controls are experimental. "
            "Use Explorer for Sub PRO.",
            wrap=True,
        )
        layout.addWidget(self.intro)
        self.search = button("Find monitors", self.scan)
        self.details = button("LAN details…", self.show_details)
        self._scan = None
        self.finished.connect(self.stop_scan)
        layout.addLayout(row(self.search, self.details))
        self.single = QCheckBox("Control one monitor only")
        layout.addWidget(self.single)
        self.positions = QCheckBox("Match saved or ADAM Control positions by serial")
        self.positions.setChecked(True)
        self.positions.setToolTip(
            "A verified pair can be reordered. Uncheck to keep the entered order."
        )
        layout.addWidget(self.positions)
        self.captions = []
        for i, side in enumerate(("LEFT", "RIGHT")):
            self.captions.append(label(side + "   /   IPv4 ADDRESS", "kicker"))
            layout.addWidget(self.captions[-1])
            field = ChoiceBox(side.title() + " monitor IPv4 address")
            field.setEditable(True)
            field.setInsertPolicy(ChoiceBox.NoInsert)
            field.lineEdit().setAccessibleName(field.accessibleName())
            field.lineEdit().setPlaceholderText("Enter IPv4 address or select a monitor")
            field.setEditText(str(parent.settings.value(f"endpoint{i}", "")))
            field.setMaxVisibleItems(5)
            hint = focus_key(self, field, i + 1)
            if i == 0:
                self.first_address_hint = hint
            self.fields.append(field)
            layout.addWidget(field)
        self.help = label(
            "Discovery uses mDNS. You can also enter IP addresses directly. The default UDP port is 49494.",
            wrap=True,
        )
        self.help.setMinimumHeight(53)
        self._search_fields = None
        self.retry = SearchRetry(self, self.scan, self.help)
        for field in self.fields:
            field.currentTextChanged.connect(self.retry.edited)
        layout.addWidget(self.help)
        self.flip = button("Swap L / R", self.swap)
        self.link = button("Connect read-only", self.connect_pair, "primary")
        self.reconnect = button(
            "Reconnect",
            self.reconnect_pair,
            help_text="Verify the previous identities read-only. Timeouts retry after 5 and 15 s.",
        )
        self.reconnect.setVisible(parent.verified_link is not None)
        layout.addLayout(row(self.flip, None, self.reconnect, self.link))
        if getattr(parent, "demo_enabled", True):
            self.demo_model = ChoiceBox("Simulated monitor model")
            self.demo_model.addItems([p.model for p in PROFILES if p.family == A_SERIES])
            self.demo_model.setCurrentText(getattr(parent, "demo_model", "A7V"))
            self.demo_button = button("Use simulated monitors", self.use_demo)
            layout.addLayout(row(label("Demo model"), self.demo_model, None, self.demo_button))
        self.single.toggled.connect(self.single_mode)
        if parent.addresses and len(parent.addresses) == 1:
            self.single.setChecked(True)
            self.fields[0].setEditText(parent.addresses[0])
        for field in self.fields:
            field.currentTextChanged.connect(self.check_previous)
        self.single.toggled.connect(self.check_previous)
        self.check_previous()
        self.update_search()
        self.fit_content()

    def fit_content(self):
        self.body.fit(470)

    def single_mode(self, checked):
        name = "Monitor IPv4 address" if checked else "Left monitor IPv4 address"
        self.fields[0].setAccessibleName(name)
        self.fields[0].lineEdit().setAccessibleName(name)
        self.fields[0].setToolTip(f"{name} · {self.first_address_hint}")
        self.captions[0].setText(("MONITOR" if checked else "LEFT") + "   /   IPv4 ADDRESS")
        for widget in (self.fields[1], self.captions[1], self.flip):
            widget.setVisible(not checked)
        if not checked:
            self.fit_content()

    def swap(self):
        self.retry.edited()
        self.positions.setChecked(False)
        a, b = self.fields
        x, y = a.currentText(), b.currentText()
        a.setEditText(y)
        b.setEditText(x)

    def show_details(self):
        from .lanui import LanDetails

        self.retry.cancel()
        dialog = LanDetails(self)
        if dialog.exec():
            self.owner.scan_interface = dialog.adapter.currentData()
            self.owner.reconnect_once = (
                self.owner.verified_link if dialog.recover.isChecked() else None
            )
            self.update_search()
            self.help.setText(
                "Reconnect armed for one read-only interruption. Close this window to resume polling."
                if self.owner.reconnect_once
                else "Adapter selected for the next search. Direct connections use system routing."
            )
        dialog.deleteLater()

    def update_search(self):
        address = self.owner.scan_interface
        self.search.setText(f"Find via {address}" if address else "Find monitors")

    def stop_scan(self):
        if self._scan:
            self._scan.cancel.set()

    def scan(self, retry=False):
        if self._scan:
            self.stop_scan()
            self.help.setText("Cancelling search…")
            return
        scan = Scan(self.owner.scan_interface, retry)
        if retry and self.owner.last_scan:
            scan.profiles.extend(self.owner.last_scan["windows_profiles"])
        if self.owner.dispatch("discover", scan):
            self._scan = scan
            self.retry.begin(retry)
            self._search_fields = tuple(f.currentText() for f in self.fields)
            self.search.setText("Cancel search")
            for b in [self.link, self.details, self.flip, self.reconnect]:
                b.setEnabled(False)

    def results(self, result):
        scan, self._scan = self._scan, None
        for b in [self.link, self.details, self.flip]:
            b.setEnabled(True)
        self.update_search()
        self.check_previous()
        original, self._search_fields = self._search_fields, None
        if scan and scan.cancel.is_set():
            self.retry.cancel()
            self.help.setText("Search cancelled. Existing addresses kept.")
            return
        if original is not None and original != tuple(f.currentText() for f in self.fields):
            self.retry.cancel()
            self.help.setText("Search finished. Kept the addresses you edited.")
            return
        status = result.scan["outcome"] if result.scan else "No OCA devices found"
        self.retry.finish(result, f"{status}. See LAN details or enter an IPv4 address.")
        if result.error or not result.found:
            return
        for i, field in enumerate(self.fields):
            field.clear()
            for name, ip, port in result.found:
                field.addItem(f"{ip}:{port}  ·  {name}")
            field.setCurrentIndex(i if i < field.count() else -1)
        self.help.setText(
            f"Found {len(result.found)} OCA device(s). Check the addresses and channel order. For one speaker, select ‘Control one monitor only’."
        )

    def entered(self):
        return [
            f.currentText().split("  ·  ")[0].strip()
            for f in self.fields[: 1 if self.single.isChecked() else 2]
        ]

    def check_previous(self):
        link = self.owner.verified_link
        self.reconnect.setEnabled(bool(not self._scan and link and link.matches(self.entered())))

    def reconnect_pair(self):
        self.retry.cancel()
        link = self.owner.verified_link
        if link and link.matches(self.entered()) and self.owner.reconnect_verified(link):
            self.accept()

    def connect_pair(self):
        self.retry.cancel()
        values = self.entered()
        try:
            addresses = [endpoint(v) for v in values]
            if not distinct_targets(addresses):
                raise ValueError("Select two different speakers.")
        except ValueError as exc:
            self.help.setText(str(exc))
            return
        if self.owner.connect_pair(values, use_positions=self.positions.isChecked()):
            self.accept()

    def use_demo(self):
        if not getattr(self.owner, "demo_enabled", True):
            return
        if self.owner.connect_pair(None, demo_model=self.demo_model.currentText()):
            self.accept()


class _PreferencesBody(QWidget):
    def paintEvent(self, event):
        # A platform fill can precede stylesheet polish, including on the first frame.
        with QPainter(self) as painter:
            painter.fillRect(event.rect(), QColor("#101318"))


def _level_row(title, spin):
    # Native dialog buttons can request 80 px each, even for a single symbol.
    minus, plus = button("−", spin.stepDown), button("+", spin.stepUp)
    spin.setAccessibleName(title)
    spin.setAccessibleDescription("Use the arrow keys for 0.5 dB steps.")
    minus.setAccessibleName(f"Decrease {title.lower()} by 0.5 dB")
    plus.setAccessibleName(f"Increase {title.lower()} by 0.5 dB")
    for step in (minus, plus):
        step.setFixedWidth(48)
    return row(label(title, ""), None, minus, spin, plus)


class Options(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Preferences")
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor("#101318"))
        palette.setColor(QPalette.WindowText, QColor("#edf2f9"))
        self.setPalette(palette)
        self.setMinimumWidth(470)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.addWidget(label("Preferences", "heading"))
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        body = _PreferencesBody()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(3, 5, 12, 5)
        layout.setSpacing(10)
        scroll.setWidget(body)
        # Keep the dark fill explicit even if Qt re-enables a platform background.
        scroll.viewport().setObjectName("preferencesViewport")
        body.setObjectName("preferencesBody")
        scroll.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)
        outer.addWidget(scroll, 1)
        self.demo = QCheckBox("Enable Demo mode")
        self.demo.setChecked(getattr(owner, "demo_enabled", False))
        layout.addWidget(self.demo)
        layout.addWidget(
            label(
                "Use simulated monitors and examples. Start disconnected when off. Saved projects and live connections stay unchanged.",
                wrap=True,
            )
        )
        self.ceiling = QDoubleSpinBox()
        self.ceiling.setRange(-20, 6)
        self.ceiling.setDecimals(1)
        self.ceiling.setSingleStep(0.5)
        self.ceiling.setSuffix(" dB")
        self.ceiling.setValue(owner.ceiling / 2)
        self.ceiling.setFixedWidth(116)
        layout.addLayout(_level_row("Maximum level", self.ceiling))
        layout.addWidget(
            label(
                "Limits level commands to the louder monitor in 0.5 dB steps. It won’t change the current level or limit other controllers.",
                wrap=True,
            )
        )
        self.dim = QDoubleSpinBox()
        self.dim.setRange(0.5, 20)
        self.dim.setDecimals(1)
        self.dim.setSingleStep(0.5)
        self.dim.setSuffix(" dB")
        self.dim.setValue(owner.dim_steps / 2)
        self.dim.setFixedWidth(116)
        layout.addLayout(_level_row("Dim attenuation", self.dim))
        focus_key(self, self.ceiling, 1)
        focus_key(self, self.dim, 2)
        self.blink = QCheckBox("Flash front LEDs on changes")
        self.blink.setChecked(owner.blink)
        layout.addWidget(self.blink)
        self.beep = QCheckBox("Also play the system beep")
        self.beep.setChecked(owner.beep)
        layout.addWidget(self.beep)
        layout.addWidget(
            label(
                "One pulse per confirmed level step or fader release. A beep can be audible on your audio outputs. Both options leave speaker brightness unchanged.",
                wrap=True,
            )
        )
        self.keys = QCheckBox("Enable global shortcuts")
        self.keys.setChecked(owner.keys)
        self.key_bank = ChoiceBox("Global shortcut keys")
        focus_key(self, self.key_bank, 3)
        for first in KEY_BANKS:
            self.key_bank.addItem(f"Ctrl + Shift + F{first}–F{first + 3}", first)
        first = getattr(owner, "first_key", 9)
        if type(first) is not int or first not in KEY_BANKS:
            first = 9
        self.key_bank.setCurrentIndex(self.key_bank.findData(first))
        layout.addWidget(self.keys)
        layout.addWidget(self.key_bank)
        self.key_map = label("", "", wrap=True)
        self.key_bank.currentIndexChanged.connect(self.show_key_map)
        self.show_key_map()
        layout.addWidget(self.key_map)
        layout.addWidget(
            label(
                "Assign these shortcuts to a USB dial or Stream Deck. The − and + keys work in the main window.",
                wrap=True,
            )
        )
        self.auto = QCheckBox("Sleep on lock, wake on unlock")
        self.auto.setChecked(owner.auto)
        if sys.platform == "win32":
            layout.addWidget(self.auto)
            layout.addWidget(
                label(
                    "Only wakes monitors that this session put to sleep. Requires enabled control and all selected monitors online.",
                    wrap=True,
                )
            )
        self.hide = QCheckBox("Close to the system tray")
        self.hide.setChecked(owner.hide_on_close)
        self.hide.setEnabled(owner.tray is not None)
        layout.addWidget(self.hide)
        layout.addStretch()
        outer.addLayout(
            row(None, button("Cancel", self.reject), button("Save", self.accept, "primary"))
        )
        self.resize(560, min(760, self.screen().availableGeometry().height() - 48))

    def showEvent(self, event):
        super().showEvent(event)
        # Native controls can retain black text across a stylesheet polish. Use the
        # final control palettes, including the inactive window and disabled states.
        for field in self.findChildren(QCheckBox) + self.findChildren(QLabel):
            palette = field.palette()
            changed = False
            for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
                if palette.color(group, QPalette.WindowText).lightness() <= 180:
                    color = "#a8b5c6" if group == QPalette.Disabled else "#edf2f9"
                    palette.setColor(group, QPalette.WindowText, QColor(color))
                    changed = True
            if changed:
                field.setPalette(palette)

    def show_key_map(self):
        first = self.key_bank.currentData()
        self.key_map.setText(
            f"F{first} Level down    ·    F{first + 1} Level up    ·    "
            f"F{first + 2} Mute    ·    F{first + 3} Dim"
        )
