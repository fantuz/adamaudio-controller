"""Silent LR4 predictions from two separately measured, time-referenced transfer functions."""

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from .alignment import BAND
from .art import GOLD, MINT
from .dialogs import button, label, row
from .response import Curve, load_curves
from .reviewui import populate, summary, table
from .studioplot import ResponsePlot

LEGS = ("Either", "Sub only", "Main only")
CROSSOVERS = range(50, 121, 10)
STEP_MS = 0.25
LIMIT_MS = 12
BASELINE = 80


@dataclass(frozen=True, eq=False)
class Candidate:
    hz: int
    inverted: bool
    relative_ms: float
    ripple: float
    loss: float
    db: np.ndarray

    @property
    def score(self):
        return float(np.hypot(self.ripple, self.loss))

    @property
    def leg(self):
        if self.relative_ms == 0:
            return "None"
        return "Main" if self.relative_ms < 0 else "Sub"

    def record(self):
        return dict(
            crossover_hz=self.hz,
            invert_sub=self.inverted,
            delay_on=self.leg,
            delay_ms=abs(self.relative_ms),
            ripple_db=self.ripple,
            loss_db=self.loss,
            score_db=self.score,
        )


@dataclass(frozen=True)
class Result:
    simulated: bool
    corrected: bool
    allowed_delay: str
    before: Candidate
    choices: tuple[Candidate, ...]

    def report(self, selected):
        if selected not in self.choices:
            raise ValueError("Choose a result from the current search.")
        return {
            "format": "adamaudio-controller/sub-fit",
            "schema": 1,
            "prediction_only": True,
            "simulated": self.simulated,
            "mic_corrected": self.corrected,
            "assumptions": "Unfiltered traces, shared position, gain and timing. Ideal LR4, no gain changes.",
            "metric": "Hypotenuse of ripple about the dB mean and RMS cancellation loss in dB.",
            "grid": {
                "crossover_hz": list(CROSSOVERS),
                "allowed_delay": self.allowed_delay,
                "max_ms": LIMIT_MS,
                "step_ms": STEP_MS,
            },
            "before": self.before.record(),
            "selected": selected.record(),
            "best_per_crossover_and_polarity": [c.record() for c in self.choices],
            "frequency_hz": BAND.tolist(),
            "before_db": self.before.db.tolist(),
            "predicted_db": selected.db.tolist(),
        }


def example():
    """Inverted sub arriving 3.5 ms early. Complementary errors cancel at 80 Hz."""
    ratio = (BAND / BASELINE) ** 4

    def trace(name, amplitude, delay, offset):
        angle = ((offset - 0.36 * BAND * delay + 180) % 360) - 180
        return Curve(name, BAND, 20 * np.log10(amplitude), angle, simulated=True)

    return (
        trace("Demo main", 1 - 0.6 / (1 + ratio), 5, 0),
        trace("Demo sub", 1 + 0.6 * ratio / (1 + ratio), 1.5, 180),
    )


def _response(curve):
    if not isinstance(curve, Curve) or curve.phase is None:
        raise ValueError("Include frequency, level and phase in degrees on every REW row.")
    if curve.warnings:
        raise ValueError("Repeat the flagged measurement before alignment.")
    if curve.side or curve.position or curve.tag or curve.clear_takes:
        # The app's room sweep phase is relative to each trace's own peak.
        raise ValueError(
            "Use separate REW traces. Room reports remove the shared timing reference."
        )
    if curve.hz[0] > BAND[0] or curve.hz[-1] < BAND[-1]:
        raise ValueError("Each trace must span 30–160 Hz.")
    lo = np.searchsorted(curve.hz, BAND[0], side="right") - 1
    hi = np.searchsorted(curve.hz, BAND[-1]) + 1
    hz, phase = curve.hz[lo:hi], curve.phase[lo:hi]
    if np.max(np.diff(hz)) > 8 or np.max(np.abs(phase)) > 1e6:
        raise ValueError("Check phase units and export with gaps no wider than 8 Hz in the band.")
    radians = np.unwrap(np.deg2rad(phase))
    if np.max(np.abs(np.diff(radians))) >= np.deg2rad(170):
        raise ValueError("Ambiguous phase steps. Export with finer frequency spacing.")
    # Phase of a pure delay is linear in Hz. Interpolating wrapped angles would erase it.
    db = np.interp(BAND, hz, curve.db[lo:hi])
    return 10 ** (db / 20) * np.exp(1j * np.interp(BAND, hz, radians))


def search(main, sub, *, shared_reference=False, allowed_delay="Either"):
    """Rank one delay per crossover and polarity. Negative relative delay delays the main."""
    if shared_reference is not True:
        raise ValueError("Confirm the same timing, level and microphone position for both traces.")
    if allowed_delay not in LEGS:
        raise ValueError("Choose which output can be delayed.")
    a, b = _response(main), _response(sub)
    if main.simulated != sub.simulated or main.corrected != sub.corrected:
        raise ValueError("Use matching sources and the same microphone correction for both traces.")
    if np.array_equal(a, b):
        raise ValueError("The two responses are identical. Choose separate main and sub traces.")
    if np.median(abs(20 * np.log10(abs(a / b)))) > 24:
        raise ValueError(
            "Large level mismatch. Check the common gain reference and usable overlap."
        )

    delays = np.arange(-LIMIT_MS, LIMIT_MS + STEP_MS, STEP_MS)
    if allowed_delay == "Main only":
        delays = delays[delays <= 0]
    elif allowed_delay == "Sub only":
        delays = delays[delays >= 0]
    phasors = np.exp(-2j * np.pi * delays[:, None] * BAND / 1000)
    before = None
    choices = []
    for hz in CROSSOVERS:
        # LR4 low-pass and high-pass share the same phase, immaterial for magnitude.
        r = (BAND / hz) ** 4
        high, low = a * r / (1 + r), b / (1 + r)
        maximum = abs(high) + abs(low)
        for inverted in (False, True):
            signed = -low if inverted else low
            level = np.maximum(abs(high + signed * phasors), maximum * 1e-6)
            db = 20 * np.log10(level)
            ripple = np.std(db, axis=1)
            loss = np.sqrt(np.mean((20 * np.log10(maximum / level)) ** 2, axis=1))
            scores = np.hypot(ripple, loss)

            def candidate(i):
                return Candidate(
                    hz, inverted, float(delays[i]), float(ripple[i]), float(loss[i]), db[i].copy()
                )

            if hz == BASELINE and not inverted:
                before = candidate(int(np.argmin(abs(delays))))
            index = np.lexsort((abs(delays), scores))[0]
            choices.append(candidate(index))
    choices.sort(key=lambda c: (c.score, abs(c.relative_ms), c.inverted, abs(c.hz - BASELINE)))
    return Result(main.simulated, main.corrected, allowed_delay, before, tuple(choices))


class _Signals(QObject):
    loaded = Signal(object, object)


class _Import(QRunnable):
    def __init__(self, path, role):
        super().__init__()
        self.path, self.role = path, role
        self.events = _Signals()

    def run(self):
        try:
            traces = load_curves(self.path)
            if len(traces) != 1:
                raise ValueError("Choose a single measurement per file.")
            value = traces[0]
            _response(value)
        except Exception as exc:
            value = str(exc) or "Could not read this trace."
        self.events.loaded.emit(self, value)


class SubFit(QWidget):
    """Local analysis only. No speaker client or audio stream is created."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.job = self.result = None
        box = QVBoxLayout(self)
        box.setContentsMargins(1, 8, 1, 1)
        box.setSpacing(8)
        self.source = label("", "pill")
        self.demo = button("Example", self.reset)
        self.save = button("Export JSON…", self.export)
        self.main = button("Main REW…", lambda: self.browse(0))
        self.sub = button("Sub REW…", lambda: self.browse(1))
        box.addLayout(
            row(
                label("Subwoofer alignment", "heading"),
                self.source,
                None,
                self.demo,
                self.main,
                self.sub,
                self.save,
            )
        )
        self.names = label("")
        box.addWidget(self.names)
        self.check = QCheckBox("Unfiltered traces with shared timing, gain and mic position")
        self.check.toggled.connect(self.calculate)
        self.output = QComboBox()
        self.output.setAccessibleName("Available delay output")
        self.output.addItems(LEGS)
        self.output.currentIndexChanged.connect(self.calculate)
        box.addLayout(row(self.check, None, label("Delay on"), self.output))
        self.title = summary()
        box.addWidget(self.title)
        pane = QHBoxLayout()
        self.grid = table(["LR4 Hz", "Sub", "Delay ms", "Ripple", "Loss", "Score"])
        self.grid.setMinimumWidth(402)
        self.grid.setAccessibleName("Best delay for each crossover and sub polarity")
        self.grid.currentCellChanged.connect(self.preview)
        self.plot = ResponsePlot()
        self.plot.setMinimumSize(300, 155)
        pane.addWidget(self.grid, 6)
        pane.addWidget(self.plot, 5)
        box.addLayout(pane, 1)
        before, after = label("●  Before   80 Hz, normal, 0 ms"), label("●  Selected")
        before.setStyleSheet("color:" + GOLD)
        after.setStyleSheet("color:" + MINT)
        box.addLayout(
            row(label("Lower scores are better   ·   dB over 30–160 Hz"), None, before, after)
        )
        box.addWidget(
            label(
                "Ideal LR4 filters. Score combines RMS ripple and loss to cancellation. Each row shows the lowest score over 0–12 ms in 0.25 ms steps. No gain adjustment or device control.",
                wrap=True,
            )
        )
        self.notice = label("", wrap=True)
        box.addWidget(self.notice)
        if self.demo_enabled:
            self.reset()
        else:
            self.demo.hide()
            self.demo_active = False
            self.curves = [None, None]
            self.source.setText("LOCAL FILES")
            self.calculate()

    def reset(self):
        if not self.demo_enabled:
            return
        self.demo_active = True
        self.curves = list(example())
        self.source.setText("DEMO")
        self.check.blockSignals(True)
        self.check.setChecked(True)
        self.check.blockSignals(False)
        self.output.blockSignals(True)
        self.output.setCurrentIndex(0)
        self.output.blockSignals(False)
        self.calculate()

    def browse(self, role):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open unfiltered main or sub response",
            "",
            "REW text (*.txt *.frd *.dat *.csv *.tsv)",
        )
        if path:
            self.job = _Import(path, role)
            self.job.events.loaded.connect(self.loaded)
            self.busy(True)
            self.clear()
            self.notice.setText("Reading response…")
            QThreadPool.globalInstance().start(self.job)

    def busy(self, active):
        for control in (self.demo, self.main, self.sub, self.check, self.output):
            control.setEnabled(not active)

    @Slot(object, object)
    def loaded(self, job, trace):
        if self.job is not job:
            return
        self.job = None
        self.busy(False)
        if not isinstance(trace, Curve):
            self.calculate()
            self.notice.setText(f"Import rejected. Previous inputs retained. {trace}")
            return
        if self.demo_active:
            self.curves = [None, None]
            self.demo_active = False
        self.curves[job.role] = trace
        self.source.setText("SIMULATED" if trace.simulated else "IMPORTED")
        self.check.setChecked(False)
        self.calculate()

    def clear(self):
        self.save.setEnabled(False)
        self.result = None
        self.title.clear()
        self.grid.setRowCount(0)
        self.plot.render_result(None, True, (30, 160))

    def calculate(self):
        if self.job:
            return
        self.clear()
        self.notice.clear()
        names = [
            f"{role}   {self.names.fontMetrics().elidedText(c.name, Qt.ElideMiddle, 280) if c else 'Choose a trace'}"
            for role, c in zip(("Main", "Sub"), self.curves)
        ]
        self.names.setText("     /     ".join(names))
        if None in self.curves:
            self.title.setText("Import both REW traces with level and phase covering 30–160 Hz.")
            return
        try:
            self.result = search(
                *self.curves,
                shared_reference=self.check.isChecked(),
                allowed_delay=self.output.currentText(),
            )
        except ValueError as exc:
            self.title.setText(str(exc))
            return
        rows = []
        for c in self.result.choices:
            delay = f"{c.leg} {abs(c.relative_ms):.2f}" if c.relative_ms else "0"
            rows.append(
                [
                    c.hz,
                    "Invert" if c.inverted else "Normal",
                    delay,
                    f"{c.ripple:.2f}",
                    f"{c.loss:.2f}",
                    f"{c.score:.2f}",
                ]
            )
        populate(self.grid, rows)
        self.grid.setCurrentCell(0, 0)
        self.save.setEnabled(True)

    def preview(self):
        i = self.grid.currentRow()
        if not self.result or i < 0:
            return
        choice = self.result.choices[i]
        base = self.result.before
        timing = (
            f"Delay {choice.leg.lower()} {abs(choice.relative_ms):.2f} ms"
            if choice.relative_ms
            else "No delay"
        )
        self.title.setText(
            f"{choice.hz} Hz   ·   {'Invert sub' if choice.inverted else 'Normal sub'}   ·   {timing}"
            f"     /     Score   {base.score:.2f} → {choice.score:.2f} dB"
        )
        traces = SimpleNamespace(hz=BAND, before=base.db, after=choice.db)
        self.plot.render_result(traces, True, (30, 160))
        notes = []
        if abs(choice.relative_ms) == LIMIT_MS:
            notes.append("Delay at search limit.")
        if choice.score >= base.score - 0.005:
            notes.append("No clear improvement over the baseline.")
        if choice.ripple > base.ripple + 0.005:
            notes.append("Higher ripple than before.")
        if choice.loss > base.loss + 0.005:
            notes.append("Greater cancellation than before.")
        self.notice.setText(
            " ".join(notes)
            or "Prediction only. Verify the reference and the filter settings independently."
        )

    def export(self):
        if self.result is None or self.grid.currentRow() < 0:
            return
        selected = self.result.choices[self.grid.currentRow()]
        report = self.result.report(selected)
        path, _ = QFileDialog.getSaveFileName(
            self, "Export prediction to a new file", "sub-fit.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with Path(path).open("x", encoding="utf-8") as output:
                json.dump(report, output, indent=2, allow_nan=False)
                output.write("\n")
        except OSError:
            self.notice.setText("Could not export. Choose a new filename in a writable folder.")
        else:
            self.notice.setText("Saved prediction and candidate scores without file names.")
