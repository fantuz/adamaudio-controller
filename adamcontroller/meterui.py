"""Live input metering. The enclosing dialog owns the audio stream."""

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .meter import Meter, curve_summary, microphone_curve
from .stepcheck import LIMIT, Cycle, Series

MINT = "#6be6bc"
MUTED = "#a8b5c6"
GOLD = "#ffcb74"


def _number(db, offset=0):
    if db is None:
        return "—"
    return f"{db + offset:.1f}" if math.isfinite(db) else "−∞"


def _accent(widget, color=MINT):
    widget.setStyleSheet(f"color:{color}; font-weight:600; font-size:16px;")


class _Spectrum(QWidget):
    """Logarithmic frequency axis, displayed power per FFT bin or per band."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 115)
        self.meter = None
        self.offset = None
        self.bands = True
        self.setAccessibleName("Input spectrum")
        self.setToolTip(
            "400 ms Hann window. FFT shows peak bin power per pixel. "
            "Third octaves sum power in each band. Both include weighting and mic correction."
        )

    def paintEvent(self, event):
        meter = self.meter
        plot = QRectF(38, 11, self.width() - 57, self.height() - 36)
        painter = QPainter(self)
        font = painter.font()
        font.setPixelSize(11)
        painter.setFont(font)
        painter.fillRect(plot, QColor("#141921"))
        top = 0.0 if self.offset is None else math.ceil(self.offset / 10) * 10
        upper = min(20_000, meter.rate / 2) if meter else 20_000
        scale = plot.width() / math.log10(upper / 20)
        for i in range(5):
            y = plot.top() + plot.height() * i / 4
            painter.setPen(QColor("#323a47"))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(MUTED))
            painter.drawText(
                QRectF(0, y - 8, 33, 16), Qt.AlignRight | Qt.AlignVCenter, f"{top - i * 25:.0f}"
            )
        for hz, text in (
            (20, "20"),
            (50, "50"),
            (100, "100"),
            (200, "200"),
            (500, "500"),
            (1000, "1k"),
            (2000, "2k"),
            (5000, "5k"),
            (10000, "10k"),
            (20000, "20k"),
        ):
            if hz > upper:
                break
            x = plot.left() + math.log10(hz / 20) * scale
            painter.setPen(QColor("#29303c"))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.setPen(QColor(MUTED))
            painter.drawText(QRectF(x - 18, plot.bottom() + 3, 36, 18), Qt.AlignCenter, text)
        if not meter or meter.count < 4:
            painter.drawText(
                plot, Qt.AlignCenter, "Listening…" if meter and meter.count else "Waiting for audio"
            )
            return
        painter.setClipRect(plot)
        if self.bands:
            x = scale * np.log10(meter.bands / 20)
            power = meter.third_octaves
        else:
            valid = (meter.frequencies >= 20) & (meter.frequencies <= upper)
            pixel = np.rint(scale * np.log10(meter.frequencies[valid] / 20)).astype(int)
            bins = np.full(int(plot.width()) + 1, -1.0)
            np.maximum.at(bins, pixel, meter.spectrum[valid])
            x = np.flatnonzero(bins >= 0)
            power = bins[x]
        db = 10 * np.log10(np.maximum(power, 1e-30)) + (self.offset or 0)
        y = plot.top() + (top - db).clip(0, 100) * plot.height() / 100
        if self.bands:
            width = scale / 10 - 2
            for center, height in zip(x, y):
                painter.fillRect(
                    QRectF(plot.left() + center - width / 2, height, width, plot.bottom() - height),
                    QColor(MINT),
                )
        else:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(MINT), 1.5))
            painter.drawPolyline(QPolygonF([QPointF(plot.left() + px, py) for px, py in zip(x, y)]))


class MeterTab(QWidget):
    calibration_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.source = None
        self._correction = self._offset = self.meter = None
        self.file_name = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(10)
        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self._live_panel(), 2)
        body.addWidget(self._check_panel(), 1)
        layout.addLayout(body, 1)
        layout.addWidget(self._calibration_panel())
        self.stop()

    @property
    def correction(self):
        return self._correction

    @property
    def spl_offset(self):
        return self._offset

    def _live_panel(self):
        frame, layout = card()
        self.units = label("", "pill")
        self.weight = QComboBox()
        self.weight.setAccessibleName("Frequency weighting")
        self.weight.addItems(["Z", "A", "C"])
        self.weight.setToolTip("Z is flat. Changing weighting resets averages and captures.")
        self.weight.currentIndexChanged.connect(self._restart)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Spectrum detail")
        self.mode.addItems(["⅓ octave", "FFT"])
        self.mode.currentIndexChanged.connect(self._display)
        layout.addLayout(
            row(
                self.units,
                None,
                self.weight,
                self.mode,
                button("Reset", self._restart, "chip", "Reset levels and captures"),
            )
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        self.stats = []
        for index, name in enumerate(("RMS", "Leq", "Peak · dBFS", "Headroom · dB")):
            grid.setColumnStretch(index, 1)
            grid.addWidget(label(name), 0, index)
            value = label("—", "heading")
            grid.addWidget(value, 1, index)
            self.stats.append(value)
        layout.addLayout(grid)
        self.plot = _Spectrum()
        layout.addWidget(self.plot, 1)
        self.elapsed = label("")
        self.clip = label("")
        self.clip.setToolTip("Raw sample peak ≥ 99.9% of full scale. Reset to clear.")
        layout.addLayout(row(self.elapsed, None, self.clip))
        return frame

    def _check_panel(self):
        frame, layout = card()
        layout.setSpacing(8)
        self.target = QComboBox()
        self.target.addItems(["−0.5 dB", "+0.5 dB"])
        self.target.setAccessibleName("Expected change from A to B")
        self.target.currentIndexChanged.connect(self._display)
        layout.addLayout(row(label("STEP CHECK", "kicker"), None, self.target))
        self.instructions = label("", wrap=True)
        layout.addWidget(self.instructions)
        grid = QGridLayout()
        self.saved = {}
        for i, name in enumerate(("Noise", "A", "B")):
            item = button("Save " + name, lambda key=name: self._save(key), "chip")
            value = label("—")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.saved[name] = (item, value)
            grid.addWidget(item, i, 0)
            grid.addWidget(value, i, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self.delta = label("B − A    —", "")
        _accent(self.delta)
        self.margin = label("", wrap=True)
        layout.addWidget(self.delta)
        layout.addWidget(self.margin)
        self.record = button(
            "Record A",
            self._record,
            "chip",
            "Capture A, then B after the step, then A again at the original level. Wait a full second after each change.",
        )
        self.repeats = button(
            "Repeats…",
            self._review,
            "chip",
            "Review complete cycles or open saved readings.",
        )
        layout.addLayout(row(self.record, self.repeats))
        self.target.currentIndexChanged.connect(self._reset_cycles)
        layout.addStretch()
        return frame

    def _calibration_panel(self):
        frame, layout = card()
        layout.setSpacing(7)
        self.load = button("Mic file", lambda: None, "chip")
        menu = QMenu(self.load)
        menu.addAction("Mic response · subtract dB", lambda: self._import(True))
        menu.addAction("Correction · add dB", lambda: self._import(False))
        self.load.setMenu(menu)
        self.load.setToolTip("Use ascending Hz and dB columns. Sensitivity headers are ignored.")
        self.file = label("")
        self.reference = QDoubleSpinBox()
        self.reference.setDecimals(1)
        self.reference.setRange(19.9, 130)
        # A single space lets users type directly into the unset spin box.
        self.reference.setSpecialValueText(" ")
        self.reference.setSuffix(" dB")
        self.reference.setAccessibleName("Known external reference level in dB SPL")
        self.apply = button("Set SPL", self._reference, "chip")
        self.apply.setToolTip(
            "Select Z. Enter the known level of a calibrator or a matching Z-weighted meter. "
            "Use the same input gain throughout."
        )
        self.clear = button("Clear", self._clear, "chip", "Remove mic file and SPL reference")
        self.reference.valueChanged.connect(self._display)
        layout.addLayout(
            row(
                self.load,
                self.file,
                None,
                label("Known SPL"),
                self.reference,
                self.apply,
                self.clear,
            )
        )
        self.guidance = label("", wrap=True)
        layout.addWidget(self.guidance)
        return frame

    def reset_source(self, sample_rate, source_id, simulated):
        source = (sample_rate, source_id, simulated) if source_id or simulated else None
        changed = self.source != source
        self.source = source
        if changed:
            self._correction = self._offset = None
            self.file_name = ""
            self.reference.setValue(self.reference.minimum())
        if source is None:
            self._reset_cycles()
            self.stop()
            return
        self.meter = Meter(sample_rate, self.weight.currentText(), self._correction)
        self._reset_view()

    def stop(self):
        self.meter = None
        self.partial = []
        self._reset_view()

    def _restart(self):
        if self.meter:
            self.reset_source(*self.source)
        else:
            self._reset_cycles()
            self._reset_view()

    def _reset_cycles(self):
        self.cycles = []
        self.partial = []
        self.last_capture = 0
        self._cycle_controls()

    def _cycle_controls(self):
        self.record.setText(("Record A", "Record B", "Return A")[len(self.partial)])
        self.repeats.setText(f"Repeats ({len(self.cycles)})…")
        capture = self.meter.capture if self.meter else None
        self.record.setEnabled(
            bool(
                capture is not None
                and -240 <= capture <= 180
                and self.meter.count - self.last_capture >= 10
                and len(self.cycles) < LIMIT
            )
        )

    def _record(self):
        self._cycle_controls()
        if not self.record.isEnabled():
            return
        self.partial.append(self.meter.capture)
        self.last_capture = self.meter.count
        if len(self.partial) == 3:
            self.cycles.append(Cycle(*self.partial))
            self.partial.clear()
        self._cycle_controls()

    def _review(self):
        from .stepui import StepReview

        target = (-0.5, 0.5)[self.target.currentIndex()]
        recorded = (
            Series(target, tuple(self.cycles), "simulation" if self.source[2] else "meter")
            if self.cycles
            else None
        )
        dialog = StepReview(self, recorded, target)
        dialog.exec()
        dialog.deleteLater()

    def _reset_view(self):
        if self.meter or not hasattr(self, "cycles"):
            self._reset_cycles()
        self.captures = {}
        self.last_a = 0
        self.plot.meter = self.meter
        self.plot.offset = self._offset
        self.file.setText(
            self.file.fontMetrics().elidedText(self.file_name or "No file", Qt.ElideMiddle, 144)
        )
        self.file.setToolTip(
            self.file_name + ("\n" + curve_summary(self._correction) if self._correction else "")
        )
        simulated = self.source and self.source[2]
        self.instructions.setText(
            "Save A, toggle −0.5 dB above, wait a full second, then save B. "
            "The demo has no room noise."
            if simulated
            else "Save a second of room noise, then A and B with a steady signal. "
            "Change only the level between takes."
        )
        self.load.setEnabled(bool(self.source and not simulated))
        self.clear.setEnabled(self._correction is not None or self._offset is not None)
        self.reference.setEnabled(bool(self.source and not simulated))
        if simulated:
            self.guidance.setText("Simulated input. Microphone calibration requires a real source.")
        elif self._offset is not None:
            self.guidance.setText(
                f"SPL estimate · reference offset {self._offset:+.1f} dB. "
                "Recalibrate after changing mic, analog gain or processing."
            )
        elif self._correction is not None:
            hz, _ = self._correction
            coverage = (
                " Outside this range the end values are held."
                if hz[0] > 20 or hz[-1] < 20000
                else ""
            )
            self.guidance.setText(
                curve_summary(self._correction) + ". Relative level only." + coverage
            )
        else:
            self.guidance.setText(
                "Turn off automatic gain and noise suppression. For SPL, choose Z and enter a "
                "known meter or calibrator reading."
            )
        self._display()

    def feed(self, samples):
        if self.meter and self.meter.feed(samples):
            self._display()

    def _save(self, key):
        if not self.meter or self.meter.capture is None:
            return
        if key == "A":
            self.captures.pop("B", None)
            self.last_a = self.meter.count
        self.captures[key] = self.meter.capture
        self._display()

    def _display(self):
        self._cycle_controls()
        meter = self.meter
        simulated = self.source and self.source[2]
        offset = self._offset or 0
        unit = "dBFS" if self._offset is None else "dB SPL"
        self.units.setText(("DEMO · " if simulated else "") + unit)
        self.plot.bands = self.mode.currentIndex() == 0
        self.plot.update()
        values = ["—"] * 4
        if meter and meter.count:
            values = [
                _number(meter.rms, offset),
                _number(meter.leq, offset),
                _number(meter.peak),
                _number(max(0, -meter.peak)) if math.isfinite(meter.peak) else "∞",
            ]
        for number, widget in zip(values, self.stats):
            widget.setText(number)
        self.elapsed.setText(f"100 ms RMS · Leq {meter.elapsed:.1f} s" if meter else "Stopped")
        overload = meter and meter.clipped
        self.clip.setText("CLIP · reset" if overload else "")
        color = GOLD if overload else MUTED
        if self.clip.property("color") != color:
            self.clip.setProperty("color", color)
            self.clip.setStyleSheet(f"color:{color}; font-size:12px;")
        ready = meter is not None and meter.capture is not None
        self.apply.setEnabled(
            bool(ready and not simulated and meter.kind == "Z" and self.reference.value() >= 20)
        )
        for name, (action, value) in self.saved.items():
            action.setEnabled(
                ready
                and (name != "Noise" or not simulated)
                and (name != "B" or ("A" in self.captures and meter.count - self.last_a >= 10))
            )
            value.setText(
                _number(self.captures[name], offset) + " " + unit if name in self.captures else "—"
            )
        if "B" in self.captures:
            diff = self.captures["B"] - self.captures["A"]
            error = diff - (-0.5, 0.5)[self.target.currentIndex()]
            self.delta.setText(f"B − A   {diff:+z.2f} dB")
            self.margin.setText(f"Error {error:+z.2f} dB" + self._above_noise())
        else:
            self.delta.setText("B − A    —")
            if "Noise" in self.captures and ready:
                margin = meter.capture - self.captures["Noise"]
                self.margin.setText(f"Live level {margin:+.1f} dB above noise")
            else:
                self.margin.setText(
                    "Saves the last second of audio."
                    if ready
                    else "Waiting for 1 s of clean signal."
                )

    def _above_noise(self):
        if "Noise" not in self.captures:
            return ""
        low = min(self.captures["A"], self.captures["B"]) - self.captures["Noise"]
        return f" · {low:.1f} dB above noise" if low >= 10 else " · Low signal over noise"

    def _import(self, response):
        source = self.source
        if not source or source[2] or not self.isEnabled():
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Microphone response" if response else "Microphone correction",
            "",
            "Microphone text (*.txt *.cal *.csv *.frd);;All files (*)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path or not self.isEnabled() or self.source != source:
            return
        try:
            curve = microphone_curve(path, response=response)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Cannot load microphone file", str(error))
            return
        if max(abs(curve[1])) > 12:
            choice = QMessageBox.question(
                self,
                "Check microphone units",
                curve_summary(curve)
                + ". This is a large correction. Check the file, orientation and sign. Use it for relative measurements?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if choice != QMessageBox.Yes or self.source != source or not self.isEnabled():
                return
        self.file_name = ("− " if response else "+ ") + Path(path).name
        self._correction = curve
        self._offset = None
        self.reference.setValue(self.reference.minimum())
        self._restart()
        self.calibration_changed.emit()

    def _reference(self):
        if not self.meter or self.source[2] or not self.isEnabled():
            return
        try:
            self._offset = self.meter.reference_offset(self.reference.value())
        except ValueError as error:
            QMessageBox.warning(self, "Reference unavailable", str(error))
            return
        self._restart()
        self.calibration_changed.emit()

    def _clear(self):
        self._correction = self._offset = None
        self.file_name = ""
        self.reference.setValue(self.reference.minimum())
        self._restart()
        self.calibration_changed.emit()
