"""Portable MIDI assignments and an isolated, input-free message preview."""

import json
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from .dialogs import button, label, row
from .midi import ACTIONS, DIALS, Bindings, _describe
from .reviewui import fit_dialog, populate, save_text, table

_FORMAT = "adamcontroller-midi"
_LIMIT = 16 * 1024
_TYPES = {"note": 0x90, "cc": 0xB0}


def encode_profile(bindings):
    commands = {
        action: {
            "channel": (status & 15) + 1,
            "type": "note" if status < 0xA0 else "cc",
            "number": number,
        }
        for action, (status, number) in bindings.commands.items()
    }
    data = {"format": _FORMAT, "version": 1, "dial": DIALS[bindings.dial], "commands": commands}
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated field or action in MIDI profile.")
    return result


def read_profile(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("MIDI profiles must fit in 16 KiB.")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Expected a UTF-8 MIDI profile in JSON format.") from exc
    if (
        not isinstance(data, dict)
        or set(data) != {"format", "version", "dial", "commands"}
        or data["format"] != _FORMAT
        or type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["commands"], dict)
    ):
        raise ValueError("Expected an ADAM Controller MIDI profile, version 1.")
    pair = data["dial"]
    if (
        not isinstance(pair, list)
        or len(pair) != 2
        or any(type(n) is not int for n in pair)
        or tuple(pair) not in DIALS
    ):
        raise ValueError("Unsupported relative CC dial format.")
    bindings = Bindings()
    bindings.dial = DIALS.index(tuple(pair))
    for action, item in data["commands"].items():
        if (
            not isinstance(item, dict)
            or set(item) != {"channel", "type", "number"}
            or type(item["channel"]) is not int
            or not 1 <= item["channel"] <= 16
            or not isinstance(item["type"], str)
            or item["type"] not in _TYPES
        ):
            raise ValueError("Expected a Note or CC number on channel 1–16 for each action.")
        status = _TYPES[item["type"]] + item["channel"] - 1
        bindings.assign(action, status, item["number"])
    return bindings


def example():
    draft = Bindings()
    for i, action in enumerate(ACTIONS):
        if action == "dial":
            draft.assign(action, 0xB0, 16)
        else:
            draft.assign(action, 0x90, 36 + i)
    return draft


def _spin(low, high):
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setStyleSheet(
        "QSpinBox {background:#262d37; color:#edf2f9; padding:5px; min-width:56px;}"
        "QSpinBox QLineEdit {background:transparent;}"
    )
    return spin


def _pair_text(index):
    up, down = DIALS[index]
    return f"+ {up}   /   − {down}"


class MappingEditor(QDialog):
    """A private copy of one input's mappings, or an in-memory offline draft."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MIDI mapping editor")
        self.setModal(True)
        self.controller = controller
        self.source = controller.bindings if controller.port is not None else None
        self.name = controller.name
        self.original = self.source.save() if self.source else controller.offline_draft
        self.before = Bindings(self.original)
        self.draft = Bindings(self.original)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        state = "Connected input" if self.source else "Offline draft"
        self.offline = button(
            "Use offline draft", lambda: self.replace(Bindings(controller.offline_draft))
        )
        self.sample = button("Example", lambda: self.replace(example()))
        self.load = button("Import…", self.import_file)
        self.export = button("Export…", self.export_file)
        layout.addLayout(
            row(label(state, "heading"), None, self.offline, self.sample, self.load, self.export)
        )
        self.offline.setVisible(bool(self.source and controller.offline_draft))
        description = (
            f"Review changes for {self.name}. Test messages never reach the monitors."
            if self.source
            else "No MIDI input needed. Test messages never reach the monitors."
        )
        layout.addWidget(label(description, wrap=True))
        self.grid = table(["Select an action", "Current", "Draft"])
        self.grid.verticalHeader().setDefaultSectionSize(24)
        self.grid.setMinimumHeight(130)
        layout.addWidget(self.grid, 1)
        self.dial = QComboBox()
        self.dial.addItems([_pair_text(i) for i in range(len(DIALS))])
        self.dial.setCurrentIndex(self.draft.dial)
        self.dial.currentIndexChanged.connect(self.change_dial)
        layout.addLayout(
            row(
                label("Relative CC dial", ""),
                None,
                label("Current   " + _pair_text(self.before.dial)),
                label("Draft"),
                self.dial,
            )
        )

        self.channel = _spin(1, 16)
        self.kind = QComboBox()
        self.kind.addItems(["Note", "CC"])
        self.kind.currentIndexChanged.connect(self.change_kind)
        self.number = _spin(0, 127)
        self.value = _spin(0, 127)
        self.assign = button("Assign", self.map_key)
        self.clear = button("Clear", self.unmap)
        self.test = button("Test message", self.preview)
        controls = QGridLayout()
        for i, (title, widget) in enumerate(
            (
                ("Channel", self.channel),
                ("Type", self.kind),
                ("Number", self.number),
                ("Value", self.value),
                ("", self.assign),
                ("", self.clear),
                ("", self.test),
            )
        ):
            if title:
                controls.addWidget(label(title), 0, i)
                widget.setAccessibleName(title)
            controls.addWidget(widget, 1, i)
        layout.addLayout(controls)
        self.notice = label("", "", wrap=True)
        self.notice.setMinimumHeight(38)
        layout.addWidget(self.notice)
        self.apply = button(
            "Apply to input…" if self.source else "Keep draft", self.commit, "primary"
        )
        layout.addLayout(
            row(
                button("Reset draft", lambda: self.replace(Bindings(self.original))),
                None,
                button("Cancel", self.reject),
                self.apply,
            )
        )
        self.grid.currentCellChanged.connect(self.select)
        self.refresh("Choose a row and assign a key, or try the example.")
        fit_dialog(self, 694, 508)

    @property
    def action(self):
        return tuple(ACTIONS)[self.grid.currentRow()]

    def refresh(self, text):
        selected = max(0, self.grid.currentRow())
        rows = [
            (
                title,
                _describe(self.before.commands.get(action)),
                _describe(self.draft.commands.get(action)),
            )
            for action, title in ACTIONS.items()
        ]
        populate(self.grid, rows)
        self.grid.selectRow(selected)
        self.select()
        self.notice.setText(text)

    def change_kind(self, index):
        self.number.setMaximum(119 if index else 127)

    def change_dial(self, index):
        self.draft.dial = index
        if self.action == "dial":
            self.value.setValue(DIALS[index][0])
        self.notice.setText("Draft dial format updated. Test both directions.")

    def select(self):
        index = self.grid.currentRow()
        if index < 0:
            return
        dial = self.action == "dial"
        default = (0xB0, 16) if dial else (0x90, 36 + index)
        status, number = self.draft.commands.get(self.action, default)
        self.channel.setValue((status & 15) + 1)
        self.kind.setCurrentIndex(int(status >= 0xB0))
        self.kind.setEnabled(not dial)
        self.number.setValue(number)
        self.value.setValue(DIALS[self.draft.dial][0] if dial else 127)
        self.clear.setEnabled(self.action in self.draft.commands)
        self.notice.setText(
            f"Editing {ACTIONS[self.action]}. Assign stores the key. Value is for testing only."
        )

    def key(self):
        return (
            _TYPES[self.kind.currentText().lower()] + self.channel.value() - 1,
            self.number.value(),
        )

    def map_key(self):
        try:
            self.draft.assign(self.action, *self.key())
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.refresh(f"Assigned {ACTIONS[self.action]} in the draft. Use Test message to preview.")

    def unmap(self):
        self.draft.commands.pop(self.action, None)
        self.refresh("Cleared in draft only.")

    def preview(self):
        # Every test represents a fresh press or tick. Never touch live held keys
        # or emit a shortcut, even when a real device is currently connected.
        message = (*self.key(), self.value.value())
        result = Bindings(self.draft.save()).receive(message)
        if result:
            outcome = f"Would request {ACTIONS[result]}"
        elif self.key() not in self.draft.commands.values():
            outcome = "Unassigned key"
        elif self.key() == self.draft.commands.get("dial"):
            outcome = "Ignored dial value"
        else:
            outcome = "Button release"
        self.notice.setText(
            f"{_describe(self.key())}   ·   Value {message[2]}   →   {outcome}. Nothing sent."
        )

    def replace(self, draft):
        self.draft = draft
        self.dial.setCurrentIndex(draft.dial)
        self.refresh(
            "Draft loaded. Select a row to test its assignment. Check all rows before saving."
        )

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import MIDI profile", "", "MIDI profiles (*.json)"
        )
        if path:
            try:
                self.replace(read_profile(path))
            except (ValueError, OSError) as exc:
                self.notice.setText(f"Import failed. {exc}")

    def export_file(self):
        save_text(self, "midi-profile.json", encode_profile(self.draft), self.notice)

    def commit(self):
        c = self.controller
        if self.source is None:
            c.offline_draft = self.draft.save()
            self.accept()
            return
        if (
            QMessageBox.question(
                self,
                "Replace MIDI mappings?",
                "Replace all mappings and the dial format for this input? Blank rows clear existing assignments.",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        # Device loss can occur during the nested confirmation event loop.
        if (
            c.port is None
            or c.name != self.name
            or c.bindings is not self.source
            or c.bindings.save() != self.original
        ):
            self.notice.setText("Input or mappings changed. Export the draft or reopen the editor.")
            return
        previous = c.settings.value(c.key)
        c.settings.setValue(c.key, self.draft.save())
        c.settings.sync()
        if c.settings.status() != QSettings.NoError:
            if previous is None:
                c.settings.remove(c.key)
            else:
                c.settings.setValue(c.key, previous)
            self.notice.setText("Cannot save mappings. Active assignments are unchanged.")
            return
        # Preserve presses observed while the dialog was open until release.
        c.bindings.commands = self.draft.commands.copy()
        c.bindings.dial = self.draft.dial
        self.accept()
