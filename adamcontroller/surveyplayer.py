"""Local, opt-in playback of fixed survey signals. No network handlers or remote controls."""

from time import monotonic

import numpy as np
from PySide6.QtCore import QBuffer, QEvent, QIODevice, Qt, QTimer, Signal
from PySide6.QtWidgets import QInputDialog, QMessageBox, QSizePolicy, QWidget

from . import audioio, survey_signal
from .dialogs import button, label, row
from .surveyio import DURATION, target


def _encode(mode, side, fmt):
    signal = survey_signal.stimulus(mode, side)
    if (
        signal.shape != (round(DURATION[mode] * audioio.RATE), 2)
        or not np.isfinite(signal).all()
        or np.max(abs(signal)) > 10 ** (-36 / 20) + 1e-7
    ):
        raise ValueError("Signal exceeds the playback limit.")
    if side == "Left" or mode != "Guided":
        if signal[:, int(side == "Left")].any():
            raise ValueError("Unexpected signal on the unselected channel.")
    else:
        # On a Right sweep only the two reference chirps can use Left.
        left = signal[:, 0].copy()
        for t in (0.4, 4.13):
            start = round(t * audioio.RATE)
            left[start : start + round(0.08 * audioio.RATE)] = 0
        if left.any():
            raise ValueError("Unexpected Left signal outside the timing cues.")
    name = fmt.sampleFormat().name
    if name == "Float":
        return signal.astype("=f4", copy=False).tobytes()
    bits = {"Int16": 16, "Int32": 32}[name]
    return np.trunc(signal * float(2 ** (bits - 1))).astype(f"=i{bits // 8}").tobytes()


class SurveyPlayer(QWidget):
    """Require a local output choice and a new confirmation on every take."""

    changed = Signal(bool)
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.active = False
        self.devices = self.route = self.task = None
        self.selector = self.prompt = self.pending = None
        self.buffer = self.sink = None
        self.find = button("Audio output…", self._choose)
        self.description = label("None selected")
        self.description.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.play = button("Play test…", self._prepare)
        self.abort = button("Stop", self._cancel, "stopAudio")
        layout = row(self.find, self.description, self.play, self.abort)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setStretch(1, 1)
        self.setLayout(layout)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self._refresh()

    def _refresh(self):
        self.find.setEnabled(not self.active)
        self.play.setEnabled(bool(self.task and self.route and not self.active))
        self.abort.setEnabled(self.active)
        self.description.setText(self.route[1] if self.route else "None selected")

    def configure(self, task):
        try:
            new = target(**task) if task is not None else None
        except (TypeError, ValueError):
            self.configure(None)
            raise ValueError("Select a valid survey target.") from None
        if self.task != new:
            self.task = new
            self.stop()
            self._refresh()

    def _choose(self):
        if self.active or self.selector:
            return
        try:
            if self.devices is None:
                self.devices = audioio.audio_api().QMediaDevices(self)
                self.devices.audioOutputsChanged.connect(self._lost_route)
            options = [
                (bytes(d.id()), d.description()) for d in self.devices.audioOutputs() if d.id()
            ]
        except (ImportError, RuntimeError, OSError):
            self._lost_route()
            return
        if not options:
            self._lost_route()
            return
        dialog = self.selector = QInputDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle("Audio output")
        dialog.setLabelText("Select the stereo output connected to the monitors.")
        dialog.setStyleSheet(
            "QListView { background: #1b2029; selection-background-color: #285443; }"
        )
        dialog.setOption(QInputDialog.UseListViewForComboBoxItems)
        names = {f"{i} · {name}": (key, name) for i, (key, name) in enumerate(options, 1)}
        dialog.setComboBoxItems(["Choose an output", *names])
        dialog.setOkButtonText("Select")

        def selected(result):
            if dialog is self.selector:
                self.selector = None
                if result == QInputDialog.Accepted:
                    self.route = names.get(dialog.textValue())
                    self._refresh()

        dialog.finished.connect(selected)
        dialog.open()

    def _lost_route(self):
        self.route = None
        self.stop()
        self._refresh()
        self.message.emit("Output unavailable or changed. Select a stereo output again.")

    def _device(self):
        matches = [
            d for d in self.devices.audioOutputs() if (bytes(d.id()), d.description()) == self.route
        ]
        if len(matches) != 1:
            raise ValueError("Output changed. Select a stereo output again.")
        return matches[0]

    def _prepare(self):
        if self.active or self.selector or not self.play.isEnabled() or not self.isVisible():
            return
        mode, side = self.task["mode"], self.task["side"]
        try:
            fmt = audioio.choose_format(self._device(), (2,))
            self.pending = fmt, _encode(mode, side, fmt)
        except (ImportError, OSError, RuntimeError, ValueError):
            self._lost_route()
            return
        prompt = self.prompt = QMessageBox(self)
        prompt.setAttribute(Qt.WA_DeleteOnClose)
        prompt.setIcon(QMessageBox.Warning)
        prompt.setWindowTitle("Confirm audible survey")
        prompt.setTextFormat(Qt.PlainText)
        prompt.setText(f"Play {mode} on {side} for {DURATION[mode]} s through {self.route[1]}?")
        cues = (
            "Both timing chirps play on LEFT, including for a Right sweep."
            if mode == "Guided"
            else f"Pink noise and white timing markers play only on {side}."
        )
        prompt.setInformativeText(
            f"{cues} Peak −36 dBFS. Actual loudness depends on your equipment.\n\n"
            "Set the interface low, remove headphones, check routing and disable direct mic "
            "monitoring. Ext bypasses the rear knob. Remote clipping cannot stop playback.\n\n"
            "Start the phone recording, then choose Play now. Press Stop or Esc to interrupt."
        )
        self.confirm = prompt.addButton("Play now", QMessageBox.AcceptRole)
        cancel = prompt.addButton(QMessageBox.Cancel)
        prompt.setDefaultButton(cancel)
        prompt.setEscapeButton(cancel)
        prompt.finished.connect(self._answer)
        self.active = True
        self._refresh()
        self.changed.emit(True)
        if self.prompt is prompt:
            prompt.open()

    def _answer(self):
        if self.prompt is None or self.sender() is not self.prompt:
            return
        prompt, self.prompt = self.prompt, None
        if prompt.clickedButton() != self.confirm or not self.isVisible() or not self.isEnabled():
            self.stop()
            return
        try:
            fmt, pcm = self.pending
            self.pending = None
            api = audioio.audio_api()
            device = self._device()
            if not device.isFormatSupported(fmt):
                raise ValueError("Output format changed.")
            self.buffer = QBuffer(self)
            self.buffer.setData(pcm)
            if not self.buffer.open(QIODevice.ReadOnly):
                raise ValueError("Cannot open test signal.")
            sink = self.sink = api.QAudioSink(device, fmt, self)
            self.started = monotonic()
            sink.start(self.buffer)
            # The backend may notify a device change during start().
            if sink is not self.sink:
                return
            if sink.error() != api.QtAudio.Error.NoError:
                raise ValueError("Output error.")
        except (ImportError, RuntimeError, ValueError, OSError):
            self._lost_route()
            return
        self.timer.start()
        self.abort.setFocus()
        self.message.emit("Playing test. Stop or Esc interrupts playback.")

    def _tick(self):
        if self.sink is None:
            return
        try:
            audio = audioio.audio_api().QtAudio
            state, error = self.sink.state(), self.sink.error()
            done = state == audio.State.IdleState and self.buffer.atEnd()
            elapsed = monotonic() - self.started
            duration = DURATION[self.task["mode"]]
            if (
                state in (audio.State.StoppedState, audio.State.SuspendedState)
                or (
                    error != audio.Error.NoError
                    and not (done and error == audio.Error.UnderrunError)
                )
                or elapsed > duration + 2
                or (done and elapsed < duration - 0.35)
            ):
                self._lost_route()
            elif done:
                self.stop()
                self.message.emit("Playback finished. Wait for the recording to finish.")
        except (RuntimeError, OSError):
            self._lost_route()

    def stop(self):
        self.timer.stop()
        for field in ("selector", "prompt"):
            dialog = getattr(self, field)
            if dialog:
                setattr(self, field, None)
                dialog.reject()
        self.pending = None
        if self.sink is not None:
            self.sink.reset()
            self.sink.deleteLater()
            self.sink = None
        if self.buffer is not None:
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None
        if self.active:
            self.active = False
            self._refresh()
            self.changed.emit(False)

    def reset_route(self):
        """Restored data never inherits an output route or an open selector."""
        self.stop()
        self.route = None
        if self.devices is not None:
            self.devices.deleteLater()
            self.devices = None
        self._refresh()

    def _cancel(self):
        self.stop()
        self.message.emit("Playback stopped. Repeat with a fresh recording.")

    def keyPressEvent(self, event):
        if self.active and event.key() == Qt.Key_Escape:
            self._cancel()
        else:
            super().keyPressEvent(event)

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange and not self.isEnabled():
            self.stop()
        super().changeEvent(event)
