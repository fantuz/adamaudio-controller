"""Portable MIDI assignments and an isolated, input-free message preview."""

import json
from pathlib import Path

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from .dialogs import button, label, row
from .midi import ACTIONS, BANKS, DIALS, Bindings, MappingBanks, _describe, _unique
from .reviewui import fit_dialog, populate, save_text, table

_FORMAT = "adamcontroller-midi"
_LIMIT = 16 * 1024
_TYPES = {"note": 0x90, "cc": 0xB0}


def _assignments(bindings):
    commands = {
        action: {
            "channel": (status & 15) + 1,
            "type": "note" if status < 0xA0 else "cc",
            "number": number,
        }
        for action, (status, number) in bindings.commands.items()
    }
    return {"dial": DIALS[bindings.dial], "commands": commands}


def encode_profile(bindings):
    data = {"format": _FORMAT, "version": 1, **_assignments(bindings)}
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def encode_banks(banks):
    data = {
        "format": _FORMAT,
        "version": 2,
        "banks": {key: _assignments(banks.slots[key]) for key in BANKS},
    }
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _read(path, version, fields):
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
        or set(data) != {"format", "version"} | fields
        or data["format"] != _FORMAT
        or type(data["version"]) is not int
        or data["version"] != version
    ):
        raise ValueError(f"Expected an ADAM Controller MIDI profile, version {version}.")
    return {field: data[field] for field in fields}


def read_profile(path):
    return _parse(_read(path, 1, {"dial", "commands"}))


def read_banks(path):
    data = _read(path, 2, {"banks"})["banks"]
    if not isinstance(data, dict) or set(data) != set(BANKS):
        raise ValueError("Expected all four MIDI banks A–D.")
    return {key: _parse(data[key]) for key in BANKS}


def _parse(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"dial", "commands"}
        or not isinstance(data["commands"], dict)
    ):
        raise ValueError("Expected dial and commands in each MIDI bank.")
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


def simulate_sequence(draft, key, text):
    """Preview a series of values for one physical key with isolated edge state."""
    tokens = text.replace(",", " ").split()
    if not 1 <= len(tokens) <= 32:
        raise ValueError("Enter 1–32 values.")
    state = Bindings(draft.save())
    status, number = key
    rows = []
    for index, token in enumerate(tokens, 1):
        if token.lower() == "off" and status < 0xA0:
            message = (status - 0x10, number, 0)
        elif len(token) <= 3 and token.isascii() and token.isdigit() and int(token) < 128:
            message = (status, number, int(token))
        else:
            raise ValueError(f"Check value {index}. Use 0–127 or off for Note Off.")
        action = state.receive(message)
        if action:
            outcome = ACTIONS[action]
        elif key not in state.commands.values():
            outcome = "Unassigned key"
        elif key == state.commands.get("dial"):
            outcome = "Ignored dial value"
        elif key in state.held:
            outcome = "Held · no repeat"
        else:
            outcome = "Button release"
        rows.append((str(index), token, outcome))
    return rows


class SequenceDialog(QDialog):
    def __init__(self, parent, draft, key):
        super().__init__(parent)
        self.setWindowTitle("MIDI sequence preview")
        self.draft = draft
        self.key = key
        layout = QVBoxLayout(self)
        layout.addWidget(label(_describe(key), "heading"))
        layout.addWidget(
            label(
                "Enter up to 32 values (0–127), separated by spaces or commas. "
                "Use off for Note Off. Each run starts released. Nothing is sent.",
                wrap=True,
            )
        )
        self.values = QLineEdit()
        self.values.setAccessibleName("Sequence values")
        self.values.setStyleSheet(
            "QLineEdit {background:#262d37; color:#edf2f9; padding:6px 9px;"
            "border:1px solid #39424f; border-radius:6px;}"
            "QLineEdit:focus {border:2px solid #a5d9ff; padding:5px 8px;}"
        )
        if key == draft.commands.get("dial"):
            up, down = DIALS[draft.dial]
            self.values.setText(f"{up} {up} {down} 64")
        elif key[0] >= 0xB0:
            self.values.setText("64 127 63 64 0")
        else:
            self.values.setText("127 127 off 127 0")
        self.run = button("Preview", self.preview, "primary")
        self.values.returnPressed.connect(self.preview)
        self.values.textChanged.connect(self.clear)
        layout.addLayout(row(self.values, self.run))
        self.results = table(["Step", "Value", "Would request"])
        self.results.setAccessibleName("Simulated MIDI responses")
        layout.addWidget(self.results, 1)
        self.notice = label("", wrap=True)
        layout.addWidget(self.notice)
        layout.addLayout(row(None, button("Done", self.accept)))
        self.preview()
        fit_dialog(self, 560, 392)

    def clear(self):
        self.results.setRowCount(0)
        self.notice.setText("Preview to check these values.")

    def preview(self):
        try:
            rows = simulate_sequence(self.draft, self.key, self.values.text())
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        populate(self.results, rows)
        self.notice.setText(f"{len(rows)} messages simulated. Nothing sent.")


class MappingEditor(QDialog):
    """A private copy of one input's mappings, or an in-memory offline draft."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MIDI mapping editor")
        self.setModal(True)
        self.controller = controller
        self.source = controller.bindings if controller.port is not None else None
        self.name = controller.name
        # Studio Automation's project adapter intentionally owns a single profile.
        self.multiple = hasattr(controller, "banks")
        self.original = controller.banks.save() if self.source else controller.offline_draft
        self.original_setting = controller.saved_setting if self.source else None
        self.baseline = MappingBanks.load(self.original)
        self.banks = MappingBanks.load(self.original)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        state = "Connected input" if self.source else "Offline draft"
        self.offline = button("Use offline draft", self.use_offline)
        self.sample = button("Example", lambda: self.replace(example()))
        self.load = button("Import bank…" if self.multiple else "Import…", self.import_file)
        self.export = button("Export bank…" if self.multiple else "Export…", self.export_file)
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
        self.bank = QComboBox(self)
        self.bank.setAccessibleName("Bank to edit")
        for key in BANKS:
            self.bank.addItem(f"Bank {key}", key)
        self.bank.setCurrentIndex(BANKS.index(self.banks.active))
        if self.multiple:
            self.active = label("", "kicker")
            self.activate = button(
                "Set active", self.set_active, "", "Stage this bank for use after saving"
            )
            self.import_all = button("Import all…", lambda: self.import_file(all_banks=True))
            self.export_all = button("Export all…", self.export_banks)
            layout.addLayout(
                row(self.bank, self.activate, self.active, None, self.import_all, self.export_all)
            )
            self.bank.currentIndexChanged.connect(self.show_bank)
        else:
            self.bank.hide()
        self.grid = table(["Select an action", "Current", "Draft"])
        self.grid.setAccessibleName("Current and draft MIDI assignments")
        self.grid.verticalHeader().setDefaultSectionSize(24)
        self.grid.setMinimumHeight(130)
        layout.addWidget(self.grid, 1)
        self.dial = QComboBox()
        self.dial.setAccessibleName("Draft relative dial format")
        self.dial.addItems([_pair_text(i) for i in range(len(DIALS))])
        self.dial.setCurrentIndex(self.draft.dial)
        self.dial.currentIndexChanged.connect(self.change_dial)
        self.current_dial = label("")
        layout.addLayout(
            row(
                label("Relative CC dial", ""),
                None,
                self.current_dial,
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
        self.sequence = button("Sequence…", self.preview_sequence)
        self.reset = button("Reset draft", self.reset_all)
        layout.addLayout(
            row(
                self.reset,
                self.sequence,
                None,
                button("Cancel", self.reject),
                self.apply,
            )
        )
        self.grid.currentCellChanged.connect(self.select)
        self.refresh("Choose a row and assign a key, or try the example.")
        fit_dialog(self, 770, 570 if self.multiple else 508)

    @property
    def draft(self):
        return self.banks.slots[self.bank.currentData()]

    @property
    def before(self):
        return self.baseline.slots[self.bank.currentData()]

    def show_bank(self):
        self.refresh(
            f"Editing bank {self.bank.currentData()}. Choose Set active to stage a switch."
        )

    def set_active(self):
        self.banks.active = self.bank.currentData()
        self.refresh(f"Bank {self.banks.active} selected for use after saving. No actions sent.")

    def reset_all(self):
        self.banks = MappingBanks.load(self.original)
        self.bank.setCurrentIndex(BANKS.index(self.banks.active))
        self.refresh("Draft restored to its original assignments.")

    def use_offline(self):
        self.banks.slots = MappingBanks.load(self.controller.offline_draft).slots
        self.refresh("All four draft banks loaded. Review the active bank before applying.")

    def preview_sequence(self):
        dialog = SequenceDialog(self, self.draft, self.key())
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    @property
    def action(self):
        return tuple(ACTIONS)[self.grid.currentRow()]

    def refresh(self, text):
        if self.multiple:
            self.active.setText(f"DRAFT ACTIVE   {self.banks.active}")
            self.activate.setEnabled(self.bank.currentData() != self.banks.active)
        self.current_dial.setText("Current   " + _pair_text(self.before.dial))
        with QSignalBlocker(self.dial):
            self.dial.setCurrentIndex(self.draft.dial)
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
        self.banks.slots[self.bank.currentData()] = draft
        self.refresh(
            "Draft loaded. Select a row to test its assignment. Check all rows before saving."
        )

    def import_file(self, all_banks=False):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import four MIDI banks" if all_banks else "Import MIDI profile",
            "",
            "MIDI profiles (*.json)",
        )
        if path:
            try:
                if all_banks:
                    self.banks.slots = read_banks(path)
                    self.refresh(
                        "All four draft banks loaded. Review the active bank before applying."
                    )
                else:
                    self.replace(read_profile(path))
            except (ValueError, OSError) as exc:
                self.notice.setText(f"Import failed. {exc}")

    def export_file(self):
        save_text(self, "midi-profile.json", encode_profile(self.draft), self.notice)

    def export_banks(self):
        save_text(self, "midi-banks.json", encode_banks(self.banks), self.notice)

    def commit(self):
        c = self.controller
        saved = self.banks.save()
        if self.source is None:
            if c.port is not None or c.offline_draft != self.original:
                self.notice.setText(
                    "Input or draft changed. Export the draft or reopen the editor."
                )
                return
            c.offline_draft = saved
            self.accept()
            return
        changed = [k for k in BANKS if self.baseline.slots[k].save() != self.banks.slots[k].save()]
        if (
            QMessageBox.question(
                self,
                "Replace MIDI mappings?",
                f"Use bank {self.banks.active} on this input? Current bank: {self.baseline.active}.\n"
                f"Modified banks: {', '.join(changed) or 'none'}.\n"
                "Blank rows clear existing assignments. Release all buttons before switching.",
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
            or c.banks.save() != self.original
            or self.banks.save() != saved
            or c.saved_setting != self.original_setting
        ):
            self.notice.setText("Input or mappings changed. Export the draft or reopen the editor.")
            return
        try:
            c.persist(saved)
        except (OSError, ValueError) as exc:
            self.notice.setText(str(exc))
            return
        c.install(MappingBanks.load(saved))
        self.accept()
