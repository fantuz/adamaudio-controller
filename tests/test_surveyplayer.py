"""Exercise only inert virtual output mocks, never a real device or microphone."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtMultimedia import QAudioFormat, QtAudio
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from adamcontroller import audioio, survey_signal
from adamcontroller.surveyio import target
from adamcontroller.surveyplayer import SurveyPlayer, _encode
from tests.qt_helpers import dispose_window


class Outputs(QObject):
    audioOutputsChanged = Signal()

    def __init__(self):
        super().__init__()
        device = Mock()
        device.id.return_value = b"unique"
        device.description.return_value = "Studio <example>"
        device.isFormatSupported.return_value = True
        self.audioOutputs = Mock(return_value=[device])


class SurveyPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.devices = Outputs()
        self.sink = Mock()
        self.sink.error.return_value = QtAudio.Error.NoError
        self.sink.state.return_value = QtAudio.State.ActiveState
        self.api = SimpleNamespace(
            QtAudio=QtAudio,
            QAudioFormat=QAudioFormat,
            QAudioSink=Mock(return_value=self.sink),
            QMediaDevices=Mock(return_value=self.devices),
        )
        self.backend = self.enterContext(patch.object(audioio, "audio_api", return_value=self.api))
        self.clock = self.enterContext(
            patch("adamcontroller.surveyplayer.monotonic", return_value=5)
        )
        self.player = SurveyPlayer()
        self.addCleanup(dispose_window, self.player)
        self.player.configure(target("Guided", "Right"))
        self.messages, self.changes = [], []
        self.player.message.connect(self.messages.append)
        self.player.changed.connect(self.changes.append)
        self.player.show()
        self.app.processEvents()

    def select(self):
        w = self.player
        w.find.click()
        self.assertIsNotNone(w.selector)
        w.selector.setTextValue(w.selector.comboBoxItems()[1])
        w.selector.accept()
        self.app.processEvents()
        self.assertTrue(w.play.isEnabled())

    def start(self):
        self.select()
        w = self.player
        w.play.click()
        self.assertTrue(w.active)
        self.assertIsNotNone(w.prompt)
        self.assertIn("Studio <example>", w.prompt.text())
        self.assertIn("LEFT", w.prompt.informativeText())
        self.assertIn("clipping", w.prompt.informativeText())
        self.assertEqual(w.prompt.defaultButton(), w.prompt.button(QMessageBox.Cancel))
        w.confirm.click()
        self.app.processEvents()
        self.assertTrue(w.active, self.messages)
        self.assertIs(w.sink, self.sink)
        self.assertTrue(w.timer.isActive())
        self.sink.start.assert_called_once_with(w.buffer)

    def test_no_automatic_discovery_output_selection_or_start(self):
        w = self.player
        self.backend.assert_not_called()
        self.assertLessEqual(w.sizeHint().height(), 55)
        self.assertLessEqual(w.minimumSizeHint().width(), 800)
        w.find.click()
        w.selector.accept()
        self.assertFalse(w.play.isEnabled())
        self.select()
        w.play.click()
        w.prompt.button(QMessageBox.Cancel).click()
        self.assertFalse(w.active)
        self.assertEqual(self.changes, [True, False])
        self.api.QAudioSink.assert_not_called()

    def test_confirmation_cannot_survive_changed_target_or_route(self):
        w = self.player
        self.select()
        w.play.click()
        w.configure(target("Check", "Left"))
        self.assertFalse(w.active)
        self.assertIsNone(w.prompt)
        w.play.click()
        self.devices.audioOutputsChanged.emit()
        self.assertFalse(w.active)
        self.assertIsNone(w.route)
        self.select()
        w.play.click()
        self.devices.audioOutputs.return_value[0].id.return_value = b"replacement"
        w.confirm.click()
        self.assertFalse(w.active)
        self.assertFalse(w.play.isEnabled())
        self.api.QAudioSink.assert_not_called()

    def test_stop_escape_hide_and_device_changes_discard_pending_audio(self):
        w = self.player
        for action in (
            w.abort.click,
            lambda: QTest.keyClick(w.abort, Qt.Key_Escape),
            self.devices.audioOutputsChanged.emit,
            w.hide,
        ):
            self.sink.reset_mock()
            self.start()
            self.assertFalse(w.find.isEnabled())
            action()
            self.assertFalse(w.active)
            self.assertFalse(w.timer.isActive())
            self.assertIsNone(w.buffer)
            self.sink.reset.assert_called_once()

    def test_route_change_during_start_cannot_rearm_timer(self):
        w = self.player
        self.select()
        w.play.click()
        self.sink.start.side_effect = lambda _: self.devices.audioOutputsChanged.emit()
        w.confirm.click()
        self.assertFalse(w.active)
        self.assertFalse(w.timer.isActive())
        self.assertIsNone(w.route)
        self.sink.reset.assert_called_once()

    def test_interrupted_early_and_timed_out_outputs_require_reselection(self):
        w = self.player
        for state, elapsed in (
            (QtAudio.State.StoppedState, 1),
            (QtAudio.State.IdleState, 0.5),
            (QtAudio.State.ActiveState, 9),
        ):
            self.sink.reset_mock()
            self.sink.state.return_value = QtAudio.State.ActiveState
            self.start()
            w.buffer.readAll()
            self.sink.state.return_value = state
            self.clock.return_value += elapsed
            w._tick()
            self.assertFalse(w.active)
            self.assertFalse(w.play.isEnabled())
            self.assertIsNone(w.route)
            self.sink.reset.assert_called_once()

    def test_completion_requires_another_confirmation(self):
        w = self.player
        self.start()
        w.buffer.readAll()
        self.sink.state.return_value = QtAudio.State.IdleState
        self.sink.error.return_value = QtAudio.Error.UnderrunError
        self.clock.return_value += 4.4
        w._tick()
        self.assertFalse(w.active)
        self.assertIn("finished", self.messages[-1])
        w.play.click()
        self.assertIsNotNone(w.prompt)
        self.api.QAudioSink.assert_called_once()

    def test_only_bounded_stereo_reference_reaches_sink(self):
        fmt = QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(2)
        for mode, side, name in (
            ("Check", "Left", "Int16"),
            ("Roaming", "Right", "Int32"),
            ("Guided", "Right", "Float"),
        ):
            fmt.setSampleFormat(getattr(QAudioFormat.SampleFormat, name))
            pcm = _encode(mode, side, fmt)
            expected = survey_signal.stimulus(mode, side)
            for index in (0, 1):
                samples = audioio.decode(pcm, fmt, index)
                self.assertLessEqual(max(abs(samples)), 10 ** (-36 / 20) + 1e-7)
                np.testing.assert_allclose(samples, expected[:, index], atol=1 / 32768)
        for bad in (1, np.nan, -0.001):
            wrong = np.zeros((5 * 48000, 2))
            wrong[900, 1] = bad
            with patch.object(survey_signal, "stimulus", return_value=wrong):
                with self.assertRaises(ValueError):
                    _encode("Check", "Left", fmt)
