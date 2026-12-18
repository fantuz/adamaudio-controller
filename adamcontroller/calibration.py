"""Local acoustic measurements, stereo alignment and offline recording analysis."""

from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .audio_analysis import MAX_SECONDS, Recording, analyze_wav, delay_targets, match_levels
from .audioui import AudioTools
from .dialogs import button, card, label, row
from .meterui import MeterTab
from .placementui import PlacementTab
from .roomui import RoomTab
from .studioui import StudioTab

STYLE = """
QTabWidget::pane { border:0; margin-top:8px; }
QTabBar::tab { color:#aab8cb; background:#1b2029; padding:8px 16px;
  border-bottom:2px solid #35404f; }
QTabBar::tab:selected { color:#6be6bc; border-bottom:2px solid #6be6bc; }
QLabel#value { color:#6be6bc; font-size:16px; font-weight:600; }
QScrollArea, QScrollArea > QWidget > QWidget { border:none; background:transparent; }
QPushButton#stopAudio:enabled { color:#ff9ca6; border-color:#cc6976; }
"""


class _Events(QObject):
    finished = Signal(object)


class _Analysis(QRunnable):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.cancel = Event()
        self.events = _Events()

    def run(self):
        try:
            result = analyze_wav(self.path, self.cancel)
        except Exception as exc:
            result = str(exc) or "Incomplete or unsupported WAV file."
        if not self.cancel.is_set():
            self.events.finished.emit(result)


def _matrix(layout, headings):
    """A card with labelled rows and matching left/right columns."""
    frame, body = card()
    grid = QGridLayout()
    grid.setHorizontalSpacing(16)
    grid.setVerticalSpacing(13)
    for col, name in enumerate(("LEFT", "RIGHT"), 1):
        grid.addWidget(label(name, "kicker"), 0, col)
        grid.setColumnStretch(col, 1)
    for i, heading in enumerate(headings, 1):
        grid.addWidget(label(heading, ""), i, 0)
    body.addLayout(grid)
    layout.addWidget(frame)
    return grid


def _outputs(grid, index):
    cells = [label("—", "value") for _ in range(2)]
    for col, cell in enumerate(cells, 1):
        grid.addWidget(cell, index, col)
    return cells


def _inputs(grid, index, unit, digits, high):
    inputs = []
    for col, side in enumerate(("Left", "Right"), 1):
        field = QDoubleSpinBox()
        field.setDecimals(digits)
        field.setRange(0, high)
        # Qt leaves its special text in the editor when a user clicks and types.
        # A single space allows direct input without first selecting the text.
        field.setSpecialValueText(" ")
        field.setSingleStep(10**-digits)
        field.setSuffix(" " + unit)
        field.setAccessibleName(side + " " + unit)
        grid.addWidget(field, index, col)
        inputs.append(field)
    return inputs


class Calibration(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.setWindowTitle("Analysis & calibration  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        space = self.screen().availableGeometry().size() - QSize(32, 48)
        self.resize(QSize(1010, 728).boundedTo(space))
        self.job = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(8)
        layout.addLayout(
            row(
                label("Analysis & calibration", "heading"),
                None,
                label("No monitor settings changed."),
                button("Close", self.accept),
            )
        )
        self.tabs = QTabWidget()
        self.meter = MeterTab(self)
        self.room = RoomTab(self)
        self.placement = PlacementTab(self)
        self.studio = StudioTab(self.room, self)
        self.audio = AudioTools(self.meter, self.room, self.tabs, self)
        layout.addWidget(self.audio)
        for page, title in (
            (self.meter, "Live meter"),
            (self.room, "Room measurements"),
            (self.studio, "EQ && compare"),
            (self._alignment_page(), "Listening position"),
            (self._recording_page(), "Stereo WAV"),
            (self.placement, "Room planner"),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.tabs.addTab(scroll, title)
        layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._page)
        self.room.eq_requested.connect(self._review_eq)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = event.size()
        compact = size.width() < 920 or size.height() < 700
        if compact != self.studio.compact:
            self.tabs.tabBar().setStyleSheet(
                "QTabBar::tab { padding: 8px 8px; }" if compact else ""
            )
            self.studio.set_compact(compact)

    def _review_eq(self, take):
        if (
            self.audio.analyzing
            or self.audio.stream.sink is not None
            or self.studio.job is not None
        ):
            return
        self.tabs.setCurrentIndex(2)
        self.studio.plan_take(take)

    def _page(self, index):
        if index >= 2 or (index == 1 and self.audio.simulated):
            self.audio.stop()
        if index == 2:
            self.studio.room_ready()
        if index < 2 and self.audio.simulated:
            self.audio.status.setText(
                "Silent simulation   ·   No microphone or playback. Choose a side and click Simulate."
                if index == 1
                else "Silent simulation   ·   Start demo for the meter, or simulate a room sweep directly."
            )
        if index == 1 and self.room.reviewing:
            self.audio.status.setText(
                "Offline session review   ·   Microphone and playback stopped."
            )
        self.audio.setVisible(index < 2)

    def reject(self):
        if self.audio.stream.running or self.audio.analyzing:
            self.audio.stop()
        else:
            super().reject()

    def closeEvent(self, event):
        self.audio.stop()
        super().closeEvent(event)

    def _alignment_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(
            label(
                "At your listening position, measure one monitor at a time with the same calibrated meter, "
                "weighting and test signal. Measure distance from each tweeter to the microphone.",
                wrap=True,
            )
        )
        grid = _matrix(layout, ("Level (dB SPL)", "Distance (m)", "Gain change", "Delay target"))
        self.levels = _inputs(grid, 1, "dB SPL", 1, 160)
        self.distances = _inputs(grid, 2, "m", 2, 100)
        self.gains = _outputs(grid, 3)
        self.delays = _outputs(grid, 4)
        for field in self.levels + self.distances:
            field.valueChanged.connect(self.recalculate)
        self.guidance = label("", "", wrap=True)
        layout.addWidget(self.guidance)
        layout.addWidget(
            label(
                "Gain trims the louder side in 0.5 dB steps. Delay targets assume equal electronic latency "
                "and 343 m/s sound speed. Replace existing delays when using these targets. Recheck at the seat.",
                wrap=True,
            )
        )
        layout.addStretch()
        self.recalculate()
        return page

    def recalculate(self):
        spl = [field.value() for field in self.levels]
        metres = [field.value() for field in self.distances]
        for cell in self.gains + self.delays:
            cell.setText("—")
        notes = []
        if all(spl):
            delta = abs(spl[0] - spl[1])
            if delta > 6:
                notes.append(
                    "Level gap exceeds 6 dB. Check the setup and measure again before trimming."
                )
            else:
                for cell, value in zip(self.gains, match_levels(*spl)):
                    cell.setText(f"{value:.1f} dB")
                notes.append(f"Measured level difference is {delta:.1f} dB.")
        if all(metres):
            try:
                targets = delay_targets(*metres)
            except ValueError as exc:
                notes.append(str(exc))
            else:
                for cell, value in zip(self.delays, targets):
                    cell.setText(f"{value:.1f} ms")
                notes.append(f"Path lengths differ by {abs(metres[0] - metres[1]):.2f} m.")
        self.guidance.setText(
            " ".join(notes) or "Enter both levels or both distances to see a recommendation."
        )

    def _recording_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)
        self.open_file = button("Open stereo WAV…", self.choose, "primary")
        layout.addLayout(row(self.open_file, label("Integer PCM   ·   8 / 16 / 24 / 32 bit"), None))
        self.source = label(
            f"Reads up to the first {MAX_SECONDS} seconds or two million stereo frames.", wrap=True
        )
        layout.addWidget(self.source)
        grid = _matrix(layout, ("RMS", "Sample peak", "Full-scale samples"))
        self.rms, self.peak, self.rails = (_outputs(grid, i) for i in range(1, 4))
        self.result = label("", "", wrap=True)
        layout.addWidget(self.result)
        layout.addWidget(
            label(
                "Digital levels in dBFS describe the file. Measuring acoustic SPL requires a calibrated microphone. "
                "A full-scale sample can indicate clipping. Lower sample peaks cannot rule it out.",
                wrap=True,
            )
        )
        layout.addStretch()
        return page

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Select recording", "", "Stereo PCM WAV (*.wav *.WAV)"
        )
        if not name:
            return
        self.open_file.setEnabled(False)
        for cell in self.rms + self.peak + self.rails:
            cell.setText("—")
        self.result.clear()
        self.source.setText("Analysing…")
        self.job = _Analysis(Path(name))
        self.job.events.finished.connect(self._complete)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object)
    def _complete(self, result):
        self.open_file.setEnabled(True)
        source = self.job.path.name
        self.job = None
        if not isinstance(result, Recording):
            self.source.setText("Could not analyse the selected recording.")
            self.result.setText(str(result)[:160])
            return
        duration = result.frames / result.sample_rate
        self.source.setText(
            f"{source[:50]}   ·   {result.sample_rate} Hz   ·   {result.bit_depth} bit   ·   "
            f"{'first ' if result.partial else ''}{duration:.2f} s"
        )
        for i, channel in enumerate(result.channels):
            for field, value in ((self.rms[i], channel.rms), (self.peak[i], channel.peak)):
                field.setText("Silence" if value is None else f"{value:.2f} dBFS")
            self.rails[i].setText(f"{channel.full_scale_samples:,}")
        left, right = result.channels
        if left.full_scale_samples or right.full_scale_samples:
            self.result.setText(
                "Possible clipping. Check the recording level before comparing channels."
            )
        elif left.rms is None or right.rms is None:
            self.result.setText("At least one channel is silent. Check the source and routing.")
        else:
            delta = left.rms - right.rms
            side = "Left" if delta > 0 else "Right"
            msg = (
                "RMS levels match."
                if abs(delta) < 0.005
                else f"{side} RMS is {abs(delta):.2f} dB higher."
            )
            trim = min(match_levels(left.rms, right.rms))
            if abs(delta) > 6:
                msg += " Check that the test signals and recording gains were identical."
            elif trim:
                msg += f" For matched test signals and recording gains only, try {trim:.1f} dB on the {side.lower()}."
            self.result.setText(msg)

    def done(self, result):
        self.audio.stop()
        if not self.studio.confirm_close():
            return
        if self.job is not None:
            self.job.cancel.set()
        super().done(result)
