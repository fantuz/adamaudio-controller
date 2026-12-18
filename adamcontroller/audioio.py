"""Local 48 kHz audio I/O. The only signal that can reach a sink is the fixed sweep."""

from functools import cached_property
from time import monotonic

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer, Signal

from .acoustics import stimulus

RATE = 48000
LEVEL = -36.0


def audio_api():
    # Do not load audio drivers on startup or during a simulated session.
    from PySide6 import QtMultimedia

    return QtMultimedia


def choose_format(device, channels):
    api = audio_api()
    fmt = api.QAudioFormat()
    fmt.setSampleRate(RATE)
    for count in channels:
        fmt.setChannelCount(count)
        for name in ("Float", "Int32", "Int16"):
            fmt.setSampleFormat(getattr(api.QAudioFormat.SampleFormat, name))
            if device.isFormatSupported(fmt):
                return fmt
    raise ValueError("Unsupported format. Select a 48 kHz mic and a stereo 48 kHz output.")


def decode(data, fmt, channel):
    name = fmt.sampleFormat().name
    dtype, divisor = {"Float": ("=f4", 1), "Int16": ("=i2", 32768), "Int32": ("=i4", 2147483648)}[
        name
    ]
    pcm = np.frombuffer(data, dtype=dtype).reshape(-1, fmt.channelCount())
    mono = pcm[:, channel].astype(np.float32) / float(divisor)
    if not np.isfinite(mono).all():
        raise ValueError("Invalid microphone audio. Check the input device.")
    return mono


def encode_sweep(side, fmt):
    if side not in ("Left", "Right", "Both"):
        raise ValueError("Select Left, Right or Both.")
    sweep = stimulus(RATE, side, LEVEL)
    if (
        sweep.ndim != 2
        or sweep.shape[1] != 2
        or not np.isfinite(sweep).all()
        or np.max(np.abs(sweep)) > 10 ** (LEVEL / 20) + 1e-6
    ):
        raise ValueError("Sweep exceeded the playback limit.")
    name = fmt.sampleFormat().name
    if name == "Float":
        return sweep.astype("=f4").tobytes()
    bits = 16 if name == "Int16" else 32
    return np.rint(sweep * float(2 ** (bits - 1))).astype(f"=i{bits // 8}").tobytes()


def pink_demo():
    # A one-second repeating period makes the 1 s A/B comparison repeatable.
    hz = np.fft.rfftfreq(RATE, 1 / RATE)
    phase = np.random.default_rng(7).uniform(0, 2 * np.pi, len(hz))
    spectrum = np.exp(1j * phase) / np.sqrt(np.maximum(hz, 1))
    spectrum[(hz < 30) | (hz > 18000)] = 0
    x = np.fft.irfft(spectrum)
    return (x * (10 ** (-30 / 20) / np.std(x))).astype(np.float32)


class AudioStream(QObject):
    samples = Signal(object)
    captured = Signal(object, str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self.source = self.reader = self.sink = self.buffer = None
        self.attenuated = False
        self.cursor = 0
        self.recent = np.empty(0, dtype=np.float32)
        self.frames = []

    @cached_property
    def pink(self):
        return pink_demo()

    @property
    def running(self):
        return self.timer.isActive()

    def start(self, device=None, channel=0):
        self.stop()
        if device is not None:
            api = audio_api()
            self.fmt = choose_format(device, (1, 2) if channel == 0 else (2,))
            self.channel = channel
            self.source = api.QAudioSource(device, self.fmt, self)
            self.source.setBufferSize(RATE * self.fmt.bytesPerFrame() // 4)
            self.reader = self.source.start()
            if self.reader is None or self.source.error() != api.QtAudio.Error.NoError:
                self.stop()
                raise ValueError("Cannot open microphone. Check device access and permissions.")
            self.last_read = monotonic()
        self.timer.start()

    def check_input(self):
        if not self.running or self.source is None:
            raise ValueError("Start the microphone in Live meter before measuring.")
        if len(self.recent) < RATE or monotonic() - self.last_read > 0.4:
            raise ValueError("Wait for a full second of microphone input, then try again.")
        if np.max(np.abs(self.recent)) >= 0.98:
            raise ValueError("Microphone near clipping. Reduce input gain and try again.")
        if np.std(self.recent) < 1e-7:
            raise ValueError("No microphone signal. Check mute, permissions and input routing.")

    def measure(self, device, side):
        if self.sink is not None:
            raise ValueError("A measurement is already in progress.")
        self.check_input()
        api = audio_api()
        fmt = choose_format(device, (2,))
        pcm = encode_sweep(side, fmt)
        self.side = side
        self.frames = [self.recent[-RATE // 5 :].copy()]
        self.buffer = QBuffer(self)
        self.buffer.setData(pcm)
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.sink = api.QAudioSink(device, fmt, self)
        self.started = monotonic()
        self.duration = len(pcm) / (fmt.bytesPerFrame() * RATE)
        self.end_time = None
        self.sink.start(self.buffer)
        if self.sink.error() != api.QtAudio.Error.NoError:
            self._reset_sink()
            raise ValueError("Cannot open the selected stereo output.")

    def _reset_sink(self):
        if self.sink is not None:
            # reset discards pending audio immediately, including on Linux/macOS.
            self.sink.reset()
            self.sink.deleteLater()
            self.sink = None
        if self.buffer is not None:
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None
        self.frames = []

    def stop(self):
        self.timer.stop()
        self._reset_sink()
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
            self.source = self.reader = None
        self.recent = np.empty(0, dtype=np.float32)

    def _tick(self):
        try:
            if self.source is None:
                n = RATE * self.timer.interval() // 1000
                x = self.pink[self.cursor : self.cursor + n]
                self.cursor = (self.cursor + n) % RATE
                self.samples.emit(x * (10 ** (-0.5 / 20) if self.attenuated else 1))
                return
            self._read()
        except Exception as exc:
            self.stop()
            self.failed.emit(str(exc) or "Audio stopped unexpectedly.")

    def _read(self):
        api = audio_api().QtAudio
        now = monotonic()
        if self.source.error() != api.Error.NoError or self.source.state() in (
            api.State.StoppedState,
            api.State.SuspendedState,
        ):
            raise ValueError("Microphone stopped. Check permissions or reconnect the input.")
        if now - self.last_read > (0.4 if self.sink is not None else 2):
            raise ValueError("Microphone stalled. Check the input and try again.")
        frame = self.fmt.bytesPerFrame()
        n = self.reader.bytesAvailable() // frame
        if n:
            data = bytes(self.reader.read(n * frame))
            if data:
                block = decode(data, self.fmt, self.channel)
                self.last_read = now
                self.recent = np.concatenate((self.recent, block))[-RATE:]
                if self.sink is not None:
                    if np.max(np.abs(block)) >= 0.98:
                        raise ValueError("Stopped near microphone clipping. Reduce the level.")
                    self.frames.append(block)
                self.samples.emit(block)
        if self.sink is None:
            return
        state, error = self.sink.state(), self.sink.error()
        finished = state == api.State.IdleState and self.buffer.atEnd()
        if state in (api.State.StoppedState, api.State.SuspendedState) or (
            error != api.Error.NoError and not (finished and error == api.Error.UnderrunError)
        ):
            raise ValueError("Output interrupted. Check the playback device.")
        if now - self.started > self.duration + 3:
            raise ValueError("Playback timed out. Check the audio devices.")
        if finished and self.end_time is None:
            if now - self.started < self.duration - 0.35:
                raise ValueError("Playback ended early. Check the selected output.")
            self.end_time = now + 0.35
        if self.end_time and now >= self.end_time:
            recording = np.concatenate(self.frames)
            self._reset_sink()
            self.captured.emit(recording, self.side)
