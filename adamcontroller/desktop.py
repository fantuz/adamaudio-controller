"""Local, non-hardware desktop preferences. Keep the physical side explicit."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit

from .desktopcontrols import ChoiceBox, ScrollForm, focus_key
from .dialogs import button, label, row

ACTIONS = {"down": "−0.5 dB", "up": "+0.5 dB", "mute": "Mute", "dim": "Dim"}
DEFAULTS = ("-", "+", "M", "D")
KEYS = tuple("-+ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
COLOURS = {
    "Default": "",
    "Mint": "#54cead",
    "Blue": "#6c9df9",
    "Rose": "#e47894",
    "Amber": "#d99838",
    "Violet": "#a48ded",
}


def keys_for(settings):
    values = tuple(settings.value("shortcut/" + name, key) for name, key in zip(ACTIONS, DEFAULTS))
    if not all(v in KEYS for v in values) or len(set(values)) != 4:
        return DEFAULTS
    return values


def load_keys(settings):
    pairs = list(zip(keys_for(settings), ACTIONS))
    return pairs + [("=", action) for key, action in pairs if key == "+"]


class DesktopOptions(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Appearance & keys")
        self.settings = s = owner.settings
        self.body = ScrollForm(self)
        layout = self.body.form
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(label("Controller window", "heading"))
        self.toggles = {}
        for key, text in [
            ("top", "Keep controller above other windows"),
            ("light", "Light controller surface"),
            ("large", "Larger level and transport controls"),
        ]:
            control = QCheckBox(text)
            control.setChecked(s.value("desktop/" + key, False, bool))
            self.toggles[key] = control
            layout.addWidget(control)
        layout.addWidget(
            label("Stereo labels   ·   local to the left and right slots", "kicker", True)
        )
        self.channels = []
        for i, side in enumerate(("Left", "Right")):
            field = QLineEdit(owner.channel_names[i])
            field.setAccessibleName(side + " nickname")
            field.setPlaceholderText("Optional name")
            field.setMaxLength(10)
            field.setStyleSheet("background:#252c38; padding:6px;")
            color = ChoiceBox(side + " accent")
            color.addItems(list(COLOURS))
            color.setCurrentText(str(s.value(f"desktop/color{i}", "Default")))
            self.channels.append((field, color))
            layout.addLayout(row(label(side, ""), field, color))
        layout.addWidget(
            label("In-app shortcuts   ·   separate from global hotkeys", "kicker", True)
        )
        self.boxes = []
        for title, selected in zip(ACTIONS.values(), keys_for(s)):
            box = ChoiceBox(title + " shortcut")
            box.addItems(KEYS)
            box.setCurrentText(selected)
            layout.addLayout(row(label(title, ""), None, box))
            self.boxes.append(box)
            focus_key(self, box, len(self.boxes))
        self.info = label("The + shortcut also accepts =.", wrap=True)
        layout.addWidget(self.info)
        layout.addLayout(
            row(
                button("Reset keys", self.reset),
                None,
                button("Cancel", self.reject),
                button("Save", self.accept, "primary"),
            )
        )
        self.body.fit(430)

    def reset(self):
        for box, key in zip(self.boxes, DEFAULTS):
            box.setCurrentText(key)

    def accept(self):
        if len({box.currentText() for box in self.boxes}) != len(self.boxes):
            self.info.setText("Choose a different key for each action.")
            return
        super().accept()

    def save(self):
        for key, field in self.toggles.items():
            self.settings.setValue("desktop/" + key, field.isChecked())
        for i, (field, color) in enumerate(self.channels):
            self.settings.setValue(f"desktop/name{i}", field.text().strip())
            self.settings.setValue(f"desktop/color{i}", color.currentText())
        for action, box in zip(ACTIONS, self.boxes):
            self.settings.setValue("shortcut/" + action, box.currentText())


# Scope overrides to the main window's own controls, leaving child dialogs dark.
DAY = """
QWidget#main { background:#eff3f8; }
QFrame#card[deck="true"] { background:white; border:1px solid #cad3df; }
QLabel[deck="true"] { color:#193345; }
QLabel#units[deck="true"] { color:#45566a; }
QLabel#pill[deck="true"] { background:#ffe8bb; color:#81470b; }
QPushButton[deck="true"], QComboBox[deck="true"] { background:#e0e9f2; color:#162e40; border-color:#abbcca; }
QPushButton[deck="true"]:hover { background:#c7deef; }
QPushButton[deck="true"]:disabled { color:#75828e; background:#edf1f4; }
QPushButton[deck="true"]:checked, QPushButton#primary[deck="true"] { color:white; background:#126450; }
QPushButton#mute[deck="true"]:checked { background:#ac2340; }
QPushButton#dim[deck="true"]:checked { background:#88521c; }
QPushButton[deck="true"]:focus, QComboBox[deck="true"]:focus { border-color:#13519c; }
QPushButton[deck="true"]:checked:focus, QPushButton#primary[deck="true"]:focus,
QPushButton#mute[deck="true"]:checked:focus, QPushButton#dim[deck="true"]:checked:focus { border-color:#9bd9ff; }
"""


def apply_appearance(w):
    s = w.settings
    light = w.light_mode = s.value("desktop/light", False, bool)
    w.channel_names = []
    for i, m in enumerate(w.monitors):
        w.channel_names.append(str(s.value(f"desktop/name{i}", ""))[:10])
        color = COLOURS.get(str(s.value(f"desktop/color{i}", "Default")))
        m.frame.setStyleSheet(f"QFrame#card {{border-left:4px solid {color};}}" if color else "")
    if light:
        from PySide6.QtWidgets import QWidget

        for item in w.findChildren(QWidget):
            if item.window() is w:
                item.setProperty("deck", True)
    large = s.value("desktop/large", False, bool)
    w.fader.light = light
    w.fader.update()
    for item in (w.down, w.up):
        item.setFixedSize(60 if large else 44, 54 if large else 43)
    for item in (w.sleep, w.dim, w.mute):
        item.setMinimumHeight(46 if large else 26)
    w.setStyleSheet((DAY if light else "") + ("QLabel#big {font-size:68px;}" if large else ""))
    top = s.value("desktop/top", False, bool)
    if bool(w.windowFlags() & Qt.WindowStaysOnTopHint) != top:
        visible = w.isVisible()
        w.setWindowFlag(Qt.WindowStaysOnTopHint, top)
        if visible:
            w.show()
