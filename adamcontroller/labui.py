"""Modeless, local-only test bench for the real controller and Explorer."""

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from .dialogs import button, card, label, row
from .lab import BUILDS, CHOICES, CONTROLS, MODELS, LabServer, display
from .models import active_model


class _Slot:
    def __init__(self, name, owner):
        self.server = None
        self.owner = owner
        self.previous = None
        self.frame, layout = card()
        layout.setSpacing(8)
        self.model = QComboBox()
        self.model.setAccessibleName(name + " model")
        self.model.addItems([*MODELS, "Off"])
        self.model.setCurrentText("A7V")
        layout.addLayout(row(label(name, "kicker"), None, self.model))
        self.address = QLineEdit()
        self.address.setReadOnly(True)
        self.address.setAccessibleName(name + " lab address")
        self.copy = button("Copy", self.copy_address, "chip")
        layout.addLayout(row(self.address, self.copy))
        self.serial = label("Stopped")
        self.replace = button("Change serial", self.change_identity, "chip")
        layout.addLayout(row(self.serial, None, self.replace))
        self.reading = label("—")
        self.counts = label("—")
        self.last = label("—", wrap=True)
        for field in (self.reading, self.counts, self.last):
            layout.addWidget(field)

        self.simulate_heading = label("SIMULATE A LOCAL CHANGE", "kicker")
        layout.addWidget(self.simulate_heading)
        self.sub_hint = label(
            "Explore synthetic Sub PRO levels, timing and bass management in Explorer. "
            "TCP inspection is read-only.",
            wrap=True,
        )
        layout.addWidget(self.sub_hint)
        self.setting = QComboBox()
        self.setting.setAccessibleName(name + " control")
        for key, spec in CONTROLS.items():
            if key != "identify":
                self.setting.addItem(spec.label, key)
        self.value = QComboBox()
        self.value.setAccessibleName(name + " value")
        self.apply = button("Apply", self.external, "chip")
        layout.addLayout(row(self.setting, self.value, self.apply))
        self.setting.currentIndexChanged.connect(self.fill_values)
        self.fill_values()

        layout.addWidget(label("REPLY BEHAVIOUR", "kicker"))
        self.latency = QSpinBox()
        self.latency.setRange(0, 1000)
        self.latency.setSuffix(" ms")
        self.latency.setAccessibleName(name + " reply latency in milliseconds")
        self.offline = QCheckBox("Timeout")
        layout.addLayout(row(label("Delay"), self.latency, None, self.offline))
        self.lost = QCheckBox("Apply next write but lose its reply")
        layout.addWidget(self.lost)
        self.unsupported = QComboBox()
        self.unsupported.setAccessibleName(name + " unavailable control")
        self.unsupported.addItem("None", "")
        for key, spec in CONTROLS.items():
            self.unsupported.addItem(spec.label, key)
        self.unavailable_caption = label("Unavailable")
        layout.addLayout(row(self.unavailable_caption, None, self.unsupported))
        self.firmware = QComboBox()
        self.firmware.setAccessibleName(name + " firmware scenario")
        for key in BUILDS:
            self.firmware.addItem(key.title(), key)
        self.firmware.setCurrentIndex(self.firmware.findData("reference"))
        layout.addLayout(row(label("Firmware example"), None, self.firmware))
        layout.addStretch()
        # Only an explicit click may arm a new loss. Other changes can arrive
        # before the poll notices that the worker has consumed the previous one.
        self.lost.toggled.connect(self.arm_loss)
        for signal in (
            self.offline.toggled,
            self.latency.valueChanged,
            self.unsupported.currentIndexChanged,
            self.firmware.currentIndexChanged,
        ):
            signal.connect(self.configure)
        self.model.currentTextChanged.connect(owner.update_buttons)
        self.refresh()

    def select_model(self, running):
        self.model.setEnabled(not running)
        monitor = bool(active_model(self.model.currentText()))
        self.sub_hint.setVisible(not monitor and self.model.currentText() != "Off")
        for widget in (
            self.simulate_heading,
            self.setting,
            self.value,
            self.apply,
            self.lost,
            self.unavailable_caption,
            self.unsupported,
        ):
            widget.setVisible(monitor)

    def fill_values(self):
        key = self.setting.currentData()
        spec = CONTROLS[key]
        values = CHOICES.get(key, range(spec.minimum, spec.maximum + 1))
        self.value.clear()
        for value in values:
            self.value.addItem(display(key, value), value)
        raw = self.server.snapshot()["values"].get(key) if self.server else None
        self.value.setCurrentIndex(max(0, self.value.findData(raw)))

    def start(self):
        if self.model.currentText() != "Off":
            self.server = LabServer(self.model.currentText())
            self.configure()
            self.address.setText(self.server.address)
            self.fill_values()
        self.refresh()

    def stop(self):
        if self.server:
            self.server.close()
            self.server = None
        self.previous = None
        self.address.clear()
        self.clear_faults()
        self.refresh()

    def clear_faults(self):
        self.lost.setChecked(False)
        self.offline.setChecked(False)
        self.latency.setValue(0)
        self.unsupported.setCurrentIndex(0)
        self.firmware.setCurrentIndex(self.firmware.findData("reference"))

    def arm_loss(self, checked):
        if self.server and not self.server.tcp:
            self.server.configure(lose_ack=checked)

    def configure(self):
        if self.server:
            self.server.configure(
                latency_ms=self.latency.value(),
                offline=self.offline.isChecked(),
                unsupported="" if self.server.tcp else self.unsupported.currentData(),
                firmware=self.firmware.currentData(),
            )

    def copy_address(self):
        QApplication.clipboard().setText(self.server.address)
        self.owner.note.setText("Copied. Paste into Explorer and select Read device.")

    def change_identity(self):
        self.server.replace_identity()
        self.refresh()

    def external(self):
        self.server.external(self.setting.currentData(), self.value.currentData())
        self.refresh()

    def refresh(self):
        if not self.server:
            self.address.setPlaceholderText("Start to assign a local port")
            self.serial.setText("Stopped")
            self.reading.setText("—")
            self.counts.setText("—")
            self.last.setText("—")
        else:
            state = self.server.snapshot()
            if self.previous == state:
                return
            self.previous = state
            self.serial.setText(state["serial"])
            values = state["values"]
            self.reading.setText(
                "  ·  ".join(display(k, values[k]) for k in ("level", "voicing", "input"))
                + ("  ·  muted" if values["mute"] == 5 else "  ·  unmuted")
                + ("  ·  asleep" if values["sleep"] else "")
                if values
                else "Read-only TCP · Copy to Explorer"
            )
            self.counts.setText(
                f"{state['requests']} requests   ·   {state['writes']} writes   ·   {state['dropped']} dropped"
            )
            self.last.setText(state["last"])
            with QSignalBlocker(self.lost):
                self.lost.setChecked(state["faults"].lose_ack)
        for widget in (self.copy, self.replace, self.firmware, self.latency, self.offline):
            widget.setEnabled(self.server is not None)
        for widget in (self.lost, self.unsupported, self.setting, self.value, self.apply):
            widget.setEnabled(self.server is not None and not self.server.tcp)


class LabDialog(QDialog):
    """Keep the controller available while simulated devices run in worker threads."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Virtual speaker lab  ·  ADAM Controller")
        self.scenarios = None
        self.scenarios_button = button("Scenarios…", self.open_scenarios, "chip")
        self.setStyleSheet("""
            QLineEdit, QSpinBox {
                background:#11151c; border:1px solid #39424f; padding:5px 8px;
                color:#edf2f9; border-radius:6px;
            }
            QSpinBox QLineEdit { border:0; padding:0; background:transparent; }
            QComboBox:disabled, QSpinBox:disabled, QCheckBox:disabled { color:#a4b1c3; }
            QLineEdit:focus, QSpinBox:focus { border-color:#6be6bc; }
        """)
        self.resize(790, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addLayout(
            row(
                label("Virtual speaker lab", "heading"),
                None,
                self.scenarios_button,
                button("Record and replay…", owner.open_recorder, "chip"),
                label("LOOPBACK ONLY", "pill"),
            )
        )
        layout.addWidget(
            label(
                "Connect lab starts the selected monitors in read-only mode. Enable control in the main "
                "window to test writes. For a Sub PRO, use Start only and copy its address to Explorer.",
                wrap=True,
            )
        )
        columns = QHBoxLayout()
        self.slots = [_Slot(name, self) for name in ("LEFT", "RIGHT")]
        for slot in self.slots:
            columns.addWidget(slot.frame, 1)
        layout.addLayout(columns)
        self.note = label(
            "No audio or physical devices. Closing this window stops both simulators.", wrap=True
        )
        layout.addWidget(self.note)
        self.start_button = button("Start only", self.start)
        self.connect_button = button("Connect lab", self.connect_monitors, "primary")
        self.clear_button = button("Clear faults", self.clear_faults)
        self.stop_button = button("Stop lab", self.stop)
        layout.addLayout(
            row(
                self.start_button,
                self.connect_button,
                self.clear_button,
                self.stop_button,
                None,
                button("Close", self.reject),
            )
        )
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        for slot in self.slots:
            self.timer.timeout.connect(slot.refresh)
        self.finished.connect(self.stop)
        self.update_buttons()

    def open_scenarios(self):
        from .scenarioui import Scenarios

        if self.scenarios is None:
            self.scenarios = Scenarios(self)
        self.scenarios.show()
        self.scenarios.raise_()
        self.scenarios.activateWindow()

    def update_buttons(self):
        running = any(slot.server for slot in self.slots)
        models = [slot.model.currentText() for slot in self.slots]
        self.start_button.setEnabled(not running and any(m != "Off" for m in models))
        self.connect_button.setEnabled(any(active_model(m) for m in models))
        self.clear_button.setEnabled(running)
        self.stop_button.setEnabled(running)
        for slot in self.slots:
            slot.select_model(running)

    def clear_faults(self):
        for slot in self.slots:
            slot.clear_faults()
        self.note.setText("Cleared faults. Settings and serials are unchanged.")

    def start(self):
        if not self.start_button.isEnabled():
            return
        try:
            for slot in self.slots:
                slot.start()
        except OSError as exc:
            self.stop()
            self.note.setText(f"Could not start the loopback lab. {exc}")
            return
        self.timer.start()
        self.update_buttons()
        self.note.setText(
            "Running locally. Copy any address into Explorer or connect the monitors."
        )

    def connect_monitors(self):
        if self.owner.live and not self.owner.loopback:
            self.note.setText("Switch to Demo in Connection before attaching lab monitors.")
            return
        if not any(slot.server for slot in self.slots):
            self.start()
        addresses = [s.server.address for s in self.slots if s.server and not s.server.tcp]
        if addresses:
            if self.owner.connect_pair(addresses, use_positions=False):
                self.note.setText(
                    "Look for LAB in the main window. Closing the lab stops the simulators."
                )
            else:
                self.note.setText("Controller busy. Select Connect lab again when ready.")

    def stop(self):
        if self.scenarios and (self.owner.closing or not self.isVisible()):
            self.scenarios.close()
        self.timer.stop()
        addresses = {s.server.address for s in self.slots if s.server}
        for slot in self.slots:
            slot.stop()
        self.update_buttons()
        self.note.setText("Stopped. Starting again assigns fresh addresses and serials.")
        if (
            addresses
            and self.owner.loopback
            and not self.owner.closing
            and addresses.intersection(self.owner.addresses or ())
        ):
            if not self.owner.connect_pair(None, demo_model=self.owner.demo_model):
                self.note.setText("Lab stopped during a request. Use Connection to return to Demo.")
