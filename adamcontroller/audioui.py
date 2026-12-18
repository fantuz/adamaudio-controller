"""Explicit local audio routing for the meter and room pages."""

import sys

from PySide6.QtCore import QMicrophonePermission, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .audioio import LEVEL, RATE, AudioStream, audio_api
from .dialogs import button, label, row


def _selector(name):
    box = QComboBox()
    box.setAccessibleName(name)
    box.setMinimumContentsLength(14)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    box.setMinimumWidth(150)
    return box


class AudioTools(QWidget):
    def __init__(self, meter, room, tabs, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.meter, self.room, self.tabs = meter, room, tabs
        self.stream = AudioStream(self)
        self.devices = None
        self.inputs = []
        self.outputs = []
        self.analyzing = False
        self.epoch = 0
        self.mic = _selector("Microphone")
        self.mic.addItem("Simulation" if self.demo_enabled else "Choose microphone…")
        self.channel = QComboBox()
        self.channel.setAccessibleName("Microphone channel")
        self.channel.addItems(["In 1", "In 2"])
        self.output = _selector("Stereo output for sweeps")
        self.output.addItem("Choose output…")
        self.find = button(
            "Find devices", self.discover, help_text="Refresh local audio devices. Stops audio."
        )
        self.step = QCheckBox("−0.5 dB")
        self.step.setToolTip("Attenuate the silent meter simulation by half a decibel.")
        self.step.toggled.connect(self._attenuate)
        self.start = button("Start demo", self.begin, "primary")
        self.abort = button("Stop", self.stop, "stopAudio", "Stop microphone and playback (Esc)")
        self.status = label("", wrap=True)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)
        body.addLayout(
            row(self.find, self.mic, self.channel, self.output, self.step, self.start, self.abort)
        )
        body.addWidget(self.status)
        self.mic.currentIndexChanged.connect(self.route_changed)
        self.channel.currentIndexChanged.connect(self.route_changed)
        self.output.currentIndexChanged.connect(self.output_changed)
        self.stream.samples.connect(meter.feed)
        self.stream.failed.connect(self.fail)
        self.stream.captured.connect(self._captured)
        self.meter.calibration_changed.connect(self._room_source)
        self.room.requested.connect(self.request)
        self.room.busy_changed.connect(self._busy)
        self.room.review_changed.connect(self._review_changed)
        self.room.files.mic.addActions(self.meter.load.menu().actions())
        self.room.files.mic.menuAction().setVisible(True)
        self.tabs.currentChanged.connect(self._page_changed)
        self.revision = 0
        self.route_changed()

    @property
    def simulated(self):
        return self.demo_enabled and self.mic.currentIndex() == 0

    @property
    def unselected(self):
        return not self.simulated and self.mic.currentIndex() <= 0

    def _source(self):
        if self.unselected:
            return ""
        if self.simulated:
            return "Simulation"
        device = self.inputs[self.mic.currentIndex() - 1]
        return f"{bytes(device.id()).hex()}-{self.channel.currentIndex()}"

    def _room_source(self):
        # Do not mix response curves from different calibration or routing contexts.
        self.revision += 1
        source = "" if self.unselected else f"session-{self.revision}"
        self.room.reset_source(RATE, source, self.simulated)

    def _attenuate(self, checked):
        self.stream.attenuated = checked
        if self.simulated and self.stream.running:
            level = "−30.5" if checked else "−30.0"
            self.status.setText(
                f"Simulated pink noise   ·   {level} dBFS RMS   ·   No recording or playback."
            )

    def _busy(self, busy):
        self.analyzing = busy
        self._controls()

    def _review_changed(self, reviewing):
        self.stop()
        if reviewing:
            self.status.setText("Offline session review   ·   Microphone and playback stopped.")

    def _page_changed(self, index):
        if index == 1 and self.room.reviewing:
            self._review_changed(True)
        self._controls()

    def _controls(self):
        locked = self.analyzing or self.stream.sink is not None
        reviewing = self.room.reviewing and self.tabs.currentIndex() == 1
        for w in (self.find, self.mic, self.channel, self.output, self.step):
            w.setEnabled(not locked and not reviewing)
        self.start.setEnabled(
            not self.unselected and not self.stream.running and not locked and not reviewing
        )
        self.abort.setEnabled(self.stream.running or locked)
        self.channel.setVisible(self.mic.currentIndex() > 0)
        self.output.setVisible(self.mic.currentIndex() > 0)
        room_demo = self.simulated and self.tabs.currentIndex() == 1
        self.step.setVisible(self.simulated and not room_demo)
        self.start.setVisible(not room_demo)
        self.start.setText("Start demo" if self.simulated else "Start mic")
        # Leave Stop, Esc and the dialog close action available during playback.
        self.tabs.tabBar().setEnabled(not locked)
        self.meter.setEnabled(not locked)

    def discover(self):
        self.stop()
        try:
            if self.devices is None:
                self.devices = audio_api().QMediaDevices(self)
                self.devices.audioInputsChanged.connect(self._lost_route)
                self.devices.audioOutputsChanged.connect(self._lost_route)
            self._load_devices(self.devices.audioInputs(), self.devices.audioOutputs())
            if not self.inputs:
                self.status.setText(
                    "No inputs found. Check the microphone and permissions, then refresh."
                )
            else:
                self.status.setText(
                    "Select a microphone and click Start mic. Only room sweeps use an output."
                )
        except (ImportError, RuntimeError, OSError) as exc:
            self.fail(f"Audio devices unavailable. {exc}")

    def _load_devices(self, inputs, outputs):
        self.inputs, self.outputs = inputs, outputs
        for box, devices in ((self.mic, inputs), (self.output, outputs)):
            with QSignalBlocker(box):
                while box.count() > 1:
                    box.removeItem(1)
                box.setCurrentIndex(0)
                for i, device in enumerate(devices, 1):
                    name = f"{i} · {device.description()}"
                    box.addItem(name)
                    box.setItemData(i, name, Qt.ItemDataRole.ToolTipRole)
        self.route_changed()

    def _lost_route(self):
        self.stop()
        self._load_devices([], [])
        self.status.setText(
            "Audio devices changed. Stopped audio. Find devices again to reconnect."
        )

    def route_changed(self):
        self.stop()
        self.meter.reset_source(RATE, self._source(), self.simulated)
        self._room_source()
        self._controls()
        if self.unselected:
            self.status.setText("Find devices and choose a microphone, or open a saved session.")
            return
        self.status.setText(
            "Silent simulation   ·   Start demo for the meter, or simulate a room sweep directly."
            if self.simulated
            else "Mic off   ·   Use fixed input gain. Disable automatic gain, noise suppression and monitoring."
        )

    def output_changed(self):
        self.epoch += 1
        self._room_source()
        self.status.setText(
            "Output selection changed. Room results cleared. Playback needs confirmation."
        )

    def begin(self):
        if (
            self.unselected
            or self.stream.running
            or self.analyzing
            or (self.room.reviewing and self.tabs.currentIndex() == 1)
        ):
            return
        self.meter.reset_source(RATE, self._source(), self.simulated)
        if self.simulated:
            self.stream.start()
            self._attenuate(self.step.isChecked())
        else:
            if sys.platform == "darwin":
                app = QApplication.instance()
                permission = QMicrophonePermission()
                state = app.checkPermission(permission)
                if state == Qt.PermissionStatus.Undetermined:
                    self.status.setText("Allow microphone access, then click Start mic again.")
                    app.requestPermission(permission, self, lambda *_: None)
                    return
                if state != Qt.PermissionStatus.Granted:
                    self.fail("Allow microphone access in Privacy & Security, then try again.")
                    return
            try:
                self.stream.start(
                    self.inputs[self.mic.currentIndex() - 1], self.channel.currentIndex()
                )
            except (ValueError, RuntimeError, OSError) as exc:
                self.fail(str(exc))
                return
            self.status.setText(
                "Mic on   ·   48 kHz   ·   Input stays local. Stop or press Esc to end."
            )
        self._controls()

    def _confirm(self, side):
        prompt = QMessageBox(self)
        prompt.setWindowTitle("Confirm audible measurement")
        prompt.setIcon(QMessageBox.Icon.Warning)
        prompt.setTextFormat(Qt.TextFormat.PlainText)
        prompt.setText(f"Play a 4.4 second test on {side} through {self.output.currentText()}?")
        prompt.setInformativeText(
            "Two timing chirps always play on LEFT, even for a right sweep. "
            "Peak −36 dBFS per output. Actual loudness depends on your hardware.\n\n"
            "Set the interface low, remove headphones, check routing and disable direct "
            "mic monitoring. In Ext the rear level knob is bypassed.\n\n"
            "Press Esc or Stop to interrupt. No speaker settings will change."
        )
        play = prompt.addButton("Play sweep", QMessageBox.ButtonRole.AcceptRole)
        cancel = prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.setDefaultButton(cancel)
        prompt.setEscapeButton(cancel)
        prompt.exec()
        return prompt.clickedButton() == play

    def request(self, side):
        if (
            self.room.reviewing
            or self.mic.currentIndex() <= 0
            or self.analyzing
            or self.stream.sink is not None
        ):
            return
        try:
            self.stream.check_input()
            index = self.output.currentIndex()
            if index <= 0:
                raise ValueError("Select a stereo output for the sweep above.")
        except ValueError as exc:
            self.room.set_error(str(exc))
            return
        epoch = self.epoch
        if not self._confirm(side) or self.epoch != epoch:
            return
        try:
            self.stream.measure(self.outputs[index - 1], side)
        except (ValueError, OSError, RuntimeError) as exc:
            self.fail(str(exc))
            return
        self.room.set_busy(True)
        self._controls()
        self.status.setText(
            f"Playing {side.lower()} sweep   ·   Timing cues on left   ·   Stop or Esc to cancel."
        )
        self.abort.setFocus()

    def _captured(self, recording, side):
        self.status.setText("Sweep finished   ·   Mic still on   ·   Stop or Esc to end.")
        self.room.set_busy(False)
        self.room.accept_capture(recording, side, LEVEL, self.meter.correction)
        self._controls()

    def fail(self, reason):
        self.stop()
        self.status.setText(str(reason)[:180])
        self.room.set_error(str(reason)[:180])

    def stop(self):
        self.epoch += 1
        self.stream.stop()
        self.meter.stop()
        self.room.stop()
        self.analyzing = False
        self._controls()
        self.status.setText("Stopped   ·   No recording or playback.")
