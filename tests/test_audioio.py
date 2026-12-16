"""Full local signal path with inert endpoints. No device discovery, input or sound."""

import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QAudioFormat, QtAudio
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adamcontroller.acoustics import simulate
from adamcontroller.audioio import LEVEL, RATE, choose_format, decode, encode_sweep
from adamcontroller.calibration import Calibration


class Endpoint:
    def __init__(self, kind="Float", channels=1):
        self.kind = kind
        self.channels = channels

    def id(self):
        return b"simulated-device"

    def description(self):
        return "Mock audio"

    def isFormatSupported(self, fmt):
        return (
            fmt.channelCount() == self.channels
            and fmt.sampleRate() == RATE
            and fmt.sampleFormat().name == self.kind
        )


class AudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.clock = 5.0
        clock = patch("adamcontroller.audioio.monotonic", side_effect=lambda: self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.api = SimpleNamespace(
            QtAudio=QtAudio, QAudioFormat=QAudioFormat, QAudioSource=Mock(), QAudioSink=Mock()
        )
        backend = patch("adamcontroller.audioio.audio_api", return_value=self.api)
        backend.start()
        self.addCleanup(backend.stop)
        self.src, self.sink = self.api.QAudioSource(), self.api.QAudioSink()
        for endpoint in (self.src, self.sink):
            endpoint.error.return_value = QtAudio.Error.NoError
            endpoint.state.return_value = QtAudio.State.ActiveState
        self.api.QAudioSource.reset_mock()
        self.api.QAudioSink.reset_mock()
        self.window = Calibration()
        self.audio = self.window.audio
        self.stream = self.audio.stream
        self.room = self.window.room
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def _feed(self, x):
        reader = self.src.start.return_value
        data = np.asarray(x, dtype="=f4").tobytes()
        reader.bytesAvailable.return_value = len(data)
        reader.read.return_value = data
        self.stream._tick()
        reader.bytesAvailable.return_value = 0

    def _route(self):
        self.audio._load_devices([Endpoint()], [Endpoint(channels=2)])
        self.audio.mic.setCurrentIndex(1)
        self.audio.output.setCurrentIndex(1)
        self.api.QAudioSource.assert_not_called()
        self.api.QAudioSink.assert_not_called()
        with patch("adamcontroller.audioui.sys.platform", "win32"):
            self.audio.start.click()
        self.assertTrue(self.stream.running)
        self.window.tabs.setCurrentIndex(1)

    def _sweep(self):
        self._route()
        self._feed(self.stream.pink)
        with patch.object(self.audio, "_confirm", return_value=True):
            self.room.measure.click()
        self.api.QAudioSink.assert_called_once()
        self.assertFalse(self.audio.find.isEnabled())
        self.assertFalse(self.room.measure.isEnabled())

    def test_simulated_step_and_restart_never_open_hardware(self):
        meter = self.window.meter
        for _ in range(2):
            self.audio.start.click()
            self.audio.step.setChecked(False)
            for _ in range(30):
                self.stream._tick()
            meter.saved["A"][0].click()
            self.audio.step.setChecked(True)
            for _ in range(30):
                self.stream._tick()
            meter.saved["B"][0].click()
            self.assertAlmostEqual(meter.captures["B"] - meter.captures["A"], -0.5, places=3)
            self.audio.abort.click()
            self.assertFalse(self.stream.running)
        self.api.QAudioSink.assert_not_called()
        self.api.QAudioSource.assert_not_called()

    def test_only_fixed_peak_stereo_pcm_can_reach_output(self):
        for fmt_name in ("Int16", "Int32", "Float"):
            fmt = choose_format(Endpoint(fmt_name, 2), (1, 2))
            data = encode_sweep("Right", fmt)
            left, right = [decode(data, fmt, ch) for ch in range(2)]
            self.assertEqual(len(left), int(RATE * 4.4))
            self.assertFalse(left[RATE : RATE * 3].any())
            self.assertFalse(right[: RATE // 2].any())
            self.assertTrue(left.any())
            self.assertAlmostEqual(max(abs(right)), 10 ** (LEVEL / 20), delta=0.00002)
        with self.assertRaises(ValueError):
            choose_format(Endpoint(), (2,))
        with patch("adamcontroller.audioio.stimulus", return_value=np.ones((100, 2))):
            with self.assertRaisesRegex(ValueError, "limit"):
                encode_sweep("Both", fmt)

    def test_missing_or_silent_input_clipping_and_cancel(self):
        self._route()
        with patch.object(self.audio, "_confirm", return_value=False) as prompt:
            self.room.measure.click()
            for invalid in (np.zeros(RATE), np.ones(RATE)):
                self._feed(invalid)
                self.room.measure.click()
            prompt.assert_not_called()
            self._feed(self.stream.pink)
            self.audio.output.setCurrentIndex(0)
            self.room.measure.click()
            prompt.assert_not_called()
            self.audio.output.setCurrentIndex(1)
            self.room.measure.click()
            prompt.assert_called_once()
        self.api.QAudioSink.assert_not_called()

    def test_live_branch_with_two_fake_endpoints_and_synthetic_recording(self):
        self._sweep()
        self.stream.buffer.readAll()
        for block in np.array_split(simulate(side="Left"), 44):
            self.clock += 0.1
            self._feed(block)
        self.sink.state.return_value = QtAudio.State.IdleState
        self.sink.error.return_value = QtAudio.Error.UnderrunError
        for _ in range(6):
            self.clock += 0.1
            self._feed(np.zeros(RATE // 10))
        self.assertIsNone(self.stream.sink)
        deadline = time.monotonic() + 8
        while self.room.job and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(len(self.room.takes), 1, self.room.status.text())
        self.assertTrue(self.audio.find.isEnabled())
        self.assertTrue(self.stream.running)
        self.audio.output.setCurrentIndex(0)
        self.assertFalse(self.room.takes)
        self.window.tabs.setCurrentIndex(2)
        self.assertFalse(self.stream.running)

    def test_route_loss_during_confirmation_invalidates_consent(self):
        self._route()
        self._feed(self.stream.pink)

        def disconnect(_side):
            self.audio._lost_route()
            return True

        with patch.object(self.audio, "_confirm", side_effect=disconnect):
            self.room.measure.click()
        self.api.QAudioSink.assert_not_called()
        self.assertFalse(self.stream.running)

    def _assert_stopped(self):
        self.sink.reset.assert_called_once()
        self.src.stop.assert_called_once()
        self.assertFalse(self.stream.running)
        self.assertFalse(self.stream.frames)
        self.assertFalse(self.room.takes)
        self.assertTrue(self.audio.find.isEnabled())

    def test_esc_immediately_discards_audio(self):
        self._sweep()
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        self._assert_stopped()

    def test_close_during_measurement(self):
        self._sweep()
        self.window.close()
        self._assert_stopped()

    def test_device_disconnection_stops_input_and_output(self):
        self._sweep()
        self.audio._lost_route()
        self._assert_stopped()
        self.assertTrue(self.audio.simulated)

    def test_nonfinite_or_clipped_capture_stops_playback(self):
        self._sweep()
        self._feed([0.99])
        self._assert_stopped()
        fmt = choose_format(Endpoint(), (1,))
        with self.assertRaises(ValueError):
            decode(np.float32(np.nan).tobytes(), fmt, 0)

    def test_mic_stall_stops_playback(self):
        self._sweep()
        self.clock += 0.5
        self.stream._tick()
        self._assert_stopped()

    def test_sink_failure_stops_input(self):
        self._sweep()
        self.sink.error.return_value = QtAudio.Error.IOError
        self.stream._tick()
        self._assert_stopped()
