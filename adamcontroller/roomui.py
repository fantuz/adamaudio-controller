"""Guided, in-memory room measurements. Only the host handles audio devices."""

import math

import numpy as np
from PySide6.QtCore import (
    QIODevice,
    QObject,
    QRectF,
    QRunnable,
    QSaveFile,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QFileDialog, QGridLayout, QSizePolicy, QVBoxLayout, QWidget

from .acoustics import analyze, simulate
from .art import GOLD, INK, MINT, MUTED
from .dialogs import button, card, label, row
from .roomreport import Take, averages, csv_report, json_report, placement_advice, stereo_advice

SIDES = {"Left": MINT, "Right": GOLD, "Both": "#c7a5ff"}
TAGS = ("Untagged", "Pure", "UNR", "Ext")
POSITIONS = ("Seat", "20 cm left", "20 cm right", "20 cm forward", "20 cm back")
VIEWS = ("Response", "Phase", "Impulse", "Decay", "Waterfall")


class _Events(QObject):
    finished = Signal(object, object)


class _Analysis(QRunnable):
    """Only hold microphone samples until analysis finishes."""

    def __init__(self, rate, side, position, tag, level, recording, correction):
        super().__init__()
        self.events = _Events()
        self.rate, self.side, self.position, self.tag = rate, side, position, tag
        self.level, self.recording, self.correction = level, recording, correction

    def run(self):
        try:
            samples = self.recording
            if samples is None:
                samples = simulate(self.rate, self.side, self.position, self.level)
            result = analyze(samples, self.rate, self.side, self.level, correction=self.correction)
            take = Take(
                POSITIONS[self.position], self.tag, self.level, self.correction is not None, result
            )
        except Exception as exc:
            take = str(exc) or "Sweep analysis failed. Check the microphone and routing."
        self.events.finished.emit(self, take)


def _curve(m, view):
    if view == "Impulse":
        return m.impulse_ms, m.impulse
    if view == "Decay":
        return m.decay_ms, m.decay_db
    return m.frequency_hz, m.phase_deg if view == "Phase" else m.response_db


def _heatmap(db):
    # Uniform log-frequency bins run left to right. The first slice is at the top.
    colors = np.array(
        [[19, 27, 38], [44, 67, 112], [34, 148, 149], [107, 230, 188], [255, 213, 131]]
    )
    rgb = np.stack([np.interp(db, [-60, -45, -30, -15, 0], c) for c in colors.T], axis=-1)
    data = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w = db.shape
    return QImage(data.data, w, h, w * 3, QImage.Format_RGB888).copy()


class _Plot(QWidget):
    """Small linear-time / log-frequency plot. Trace tuples contain side, x, y, dashed."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 155)
        self.setMouseTracking(True)
        self.set_data("Response", [], None)

    def set_data(self, view, traces, focus):
        self.view, self.traces, self.focus = view, traces, focus
        self.heat = _heatmap(focus.waterfall_db) if view == "Waterfall" and focus else None
        self.hover = None
        self.update()

    def mouseMoveEvent(self, event):
        self.hover = event.position()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        try:
            self._draw(p)
        finally:
            p.end()

    def _draw(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(INK))
        p.drawRoundedRect(self.rect(), 8, 8)
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QColor(MUTED))
        if not self.traces:
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "No sweep here yet\n\nMeasure Left, then Right at the same mic position.",
            )
            return

        box = QRectF(43, 16, self.width() - 68, self.height() - 44)
        view = self.view
        log = view in ("Response", "Phase", "Waterfall")
        if log:
            ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
            if box.width() < 385:
                ticks = [20, 100, 500, 2000, 10000, 20000]
            xmin, xmax = 20, 20000
        elif view == "Impulse":
            xmin, xmax, ticks = -2, 60, range(0, 61, 10)
        else:
            xmin, xmax, ticks = 0, 500, range(0, 501, 100)

        def x_of(x):
            f = np.log10(x / xmin) / 3 if log else (x - xmin) / (xmax - xmin)
            return box.left() + f * box.width()

        if view == "Response":
            ymin = min(float(min(y)) for _, _, y, _ in self.traces)
            ymax = max(float(max(y)) for _, _, y, _ in self.traces)
            mid = 3 * round((ymax + ymin) / 6)
            step = max(3, 3 * math.ceil((max(ymax - mid, mid - ymin) + 0.5) / 6))
            low, high = mid - 2 * step, mid + 2 * step
        elif view == "Phase":
            low, high = -180, 180
        elif view == "Impulse":
            low, high = -1, 1
        elif view == "Decay":
            low, high = -60, 0
        else:
            low, high = float(self.focus.waterfall_ms[-1]), 0
            # Align cell centres with measured frequencies and time stamps.
            dx = box.width() / (2 * (self.heat.width() - 1))
            dy = box.height() / (2 * (self.heat.height() - 1))
            p.setClipRect(box)
            p.drawImage(box.adjusted(-dx, -dy, dx, dy), self.heat)
            p.setClipping(False)

        def y_of(y):
            return box.bottom() - (y - low) * box.height() / (high - low)

        for tick in ticks:
            x = x_of(tick)
            p.setPen(QColor("#2a323e") if self.heat is None else QColor(255, 255, 255, 28))
            p.drawLine(x, box.top(), x, box.bottom())
            p.setPen(QColor(MUTED))
            text = f"{tick // 1000}k" if tick >= 1000 else str(tick)
            p.drawText(QRectF(x - 22, box.bottom() + 4, 44, 18), Qt.AlignCenter, text)
        for tick in np.linspace(low, high, 5):
            y = y_of(tick)
            p.setPen(QColor("#303a47") if self.heat is None else QColor(255, 255, 255, 28))
            p.drawLine(box.left(), y, box.right(), y)
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, y - 9, 36, 18), Qt.AlignRight | Qt.AlignVCenter, f"{tick:g}")

        p.setClipRect(box)
        if self.heat is None:
            for side, x, y, dashed in self.traces:
                path = QPainterPath()
                for i, (px, py) in enumerate(zip(x_of(x), y_of(y))):
                    if not i or (view == "Phase" and abs(y[i] - y[i - 1]) > 180):
                        path.moveTo(px, py)
                    else:
                        path.lineTo(px, py)
                p.setPen(
                    QPen(
                        QColor(SIDES[side]),
                        1.3 if dashed else 1.8,
                        Qt.DashLine if dashed else Qt.SolidLine,
                    )
                )
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)

        if self.hover is None or not box.contains(self.hover):
            return
        frac = (self.hover.x() - box.left()) / box.width()
        value = xmin * 10 ** (3 * frac) if log else xmin + frac * (xmax - xmin)
        x = self.traces[0][1]
        n = int(np.argmin(abs(x - value)))
        parts = [f"{x[n]:.0f} Hz" if log else f"{x[n]:.2f} ms"]
        p.setPen(QColor("#eeeeee"))
        if self.heat is None:
            for side, _, y, dashed in self.traces:
                parts.append(f"{side[0]}{'*' if dashed else ''} {y[n]:.2f}")
        else:
            i = round((self.hover.y() - box.top()) / box.height() * (self.heat.height() - 1))
            ms = self.focus.waterfall_ms[i]
            parts += [f"{ms:g} ms", f"{self.focus.waterfall_db[i, n]:.1f} dB"]
            p.drawLine(box.left(), y_of(ms), box.right(), y_of(ms))
        px = x_of(x[n])
        p.drawLine(px, box.top(), px, box.bottom())
        txt = "   ".join(parts)
        w = min(box.width(), p.fontMetrics().horizontalAdvance(txt) + 20)
        rect = QRectF(min(px, box.right() - w), box.top(), w, 22)
        p.fillRect(rect, QColor("#324151"))
        p.drawText(rect, Qt.AlignCenter, txt)


def _combo(name, items, tip=""):
    widget = QComboBox()
    widget.setAccessibleName(name)
    widget.addItems(list(items))
    widget.setToolTip(tip)
    return widget


class RoomTab(QWidget):
    requested = Signal(str)
    measurement_done = Signal()
    busy_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.job = None
        self.busy = False
        self.takes = {}
        self.position = _combo(
            "Mic position", POSITIONS, "Move the mic from the seat at ear height."
        )
        self.tag = _combo(
            "Voicing tag", TAGS, "Label only. Set and check the actual voicing separately."
        )
        self.side = _combo("Sweep output", SIDES, "Both sends the same sweep to both speakers.")
        self.measure = button("Measure…", self._request, "primary")
        self.view = _combo("Chart", VIEWS)
        self.overlay = _combo(
            "Overlay", [], "Dashed lines compare matching responses at the same sweep level."
        )
        self.plot = _Plot()
        self.axis = label("")
        self.status = label("", wrap=True)
        self.guidance = label("", "", wrap=True)
        self.count = label("")
        self.count.setToolTip(
            "Export before changing devices, microphone calibration or closing this window."
        )
        self.csv = button("CSV…", lambda: self._save("csv"), "chip", "Export all frequency curves")
        self.json = button(
            "JSON…", lambda: self._save("json"), "chip", "Export all derived measurements"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(9)
        layout.addLayout(
            row(
                label("Mic position"),
                self.position,
                label("Voicing tag"),
                self.tag,
                label("Sweep"),
                self.side,
                None,
                self.measure,
            )
        )
        graph, body = card()
        body.setContentsMargins(12, 10, 12, 9)
        body.setSpacing(6)
        self.legend = {}
        for side in SIDES:
            self.legend[side] = label("● " + side)
        body.addLayout(row(self.view, label("Overlay"), self.overlay, None, *self.legend.values()))
        body.addWidget(self.plot, 1)
        body.addWidget(self.axis)
        stats, values = card()
        stats.setFixedWidth(200)
        values.setSpacing(6)
        values.setContentsMargins(13, 12, 13, 12)
        self.focus_title = label("", "kicker")
        values.addWidget(self.focus_title)
        table = QGridLayout()
        self.fields = {}
        for i, title in enumerate(
            ("Sweep", "Mic RMS", "Noise", "Peak", "SNR", "Arrival", "Polarity", "Echo")
        ):
            self.fields[title] = label("—", "")
            table.addWidget(label(title), i, 0)
            table.addWidget(self.fields[title], i, 1, Qt.AlignRight)
        self.fields["Echo"].setToolTip(
            "Strongest secondary peak within 50 ms. Reflections and ringing can both cause peaks."
        )
        self.fields["Arrival"].setToolTip(
            "Relative to the left acoustic cue. Combined sweeps have no single arrival."
        )
        self.fields["Mic RMS"].setToolTip(
            "Unweighted digital level during the sweep. Mic correction affects magnitude curves only."
        )
        values.addLayout(table, 1)
        self.quality = label("", wrap=True)
        values.addWidget(self.quality)
        charts = row(graph, stats)
        charts.setStretch(0, 1)
        layout.addLayout(charts, 1)
        layout.addWidget(self.guidance)
        layout.addLayout(row(self.status, self.count, self.csv, self.json))
        self.status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.tag.currentTextChanged.connect(self._tag_changed)
        for combo in (self.position, self.side, self.view, self.overlay):
            combo.currentTextChanged.connect(self._refresh)
        self._tag_changed()
        self.reset_source(48000, "", True)

    def _tag_changed(self):
        self.overlay.blockSignals(True)
        self.overlay.clear()
        self.overlay.addItems(
            ["Position avg", "Off", *(tag for tag in TAGS if tag != self.tag.currentText())]
        )
        self.overlay.blockSignals(False)
        self._refresh()

    def reset_source(self, sample_rate: int, source_id: str, simulated: bool):
        source = sample_rate, source_id, simulated
        if source == self.source:
            return
        self.stop()
        self.source = source
        self.takes.clear()
        self._refresh()

    def set_busy(self, busy):
        self.busy = busy
        self._enable()

    def _enable(self):
        free = not self.busy and self.job is None
        for control in (self.measure, self.side, self.position, self.tag):
            control.setEnabled(free)
        for action in (self.csv, self.json):
            action.setEnabled(free and bool(self.takes))

    def set_error(self, message):
        self.status.setText(message)
        self.status.setStyleSheet(f"color:{GOLD}")

    def stop(self):
        self.busy = False
        if self.job is not None:
            self._finish()
            self._status("Analysis cancelled.")
        self._enable()

    def _status(self, text):
        self.status.setStyleSheet("")
        self.status.setText(text)

    def _request(self):
        if self.source[2]:
            self._start(None, self.side.currentText(), -36.0, None)
        else:
            self.requested.emit(self.side.currentText())

    def accept_capture(self, recording, side, level_dbfs, correction=None):
        if self.source[2] or recording is None or side not in SIDES or self.job is not None:
            self.set_error("Unexpected recording. Check the source and try again.")
            self.measurement_done.emit()
            return
        self._start(recording, side, level_dbfs, correction)

    def _start(self, recording, side, level, correction):
        self.job = _Analysis(
            self.source[0],
            side,
            self.position.currentIndex(),
            self.tag.currentText(),
            level,
            recording,
            correction,
        )
        self._status("Analysing the sweep…")
        self._enable()
        self.job.events.finished.connect(self._complete, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(self.job)
        self.busy_changed.emit(True)

    def _finish(self):
        self.job = None
        self._enable()
        self.busy_changed.emit(False)
        self.measurement_done.emit()

    @Slot(object, object)
    def _complete(self, job, take):
        if job is not self.job:  # Cancelled or replaced, even after switching back to this source.
            return
        if isinstance(take, Take):
            self.takes[take.position, take.tag, take.reading.side] = take
            self.job = None
            self._refresh()
        else:
            self.set_error(take[:240])
        self._finish()

    def _refresh(self):
        if self.source is None:
            return
        self._enable()
        simulated = self.source[2]
        position, tag, side = (
            combo.currentText() for combo in (self.position, self.tag, self.side)
        )
        selected = {s: t for (p, v, s), t in self.takes.items() if (p, v) == (position, tag)}
        focus = selected.get(side) or next(iter(selected.values()), None)
        verb = "Simulate" if simulated else "Measure"
        self.measure.setText(f"{verb} {side}" + ("" if simulated else "…"))
        self.measure.setToolTip(
            f"Replace the {side} result for {position} · {tag}."
            if side in selected
            else f"Add a {side} result for {position} · {tag}."
        )
        unit = "sweep" if len(self.takes) == 1 else "sweeps"
        self.count.setText(f"Session only   ·   {len(self.takes)} {unit}")
        if not self.job and not self.busy:
            self._status(
                "Silent simulation. Voicing tags label the same room model."
                if simulated
                else "Left plays timing cues. "
                + (
                    f"Repeating replaces this {side} result."
                    if side in selected
                    else "Voicing tags only label results."
                )
            )
        self._chart(selected, focus)
        self._details(focus)
        if focus is None:
            text = (
                "Place the mic at ear height. Start with Left and keep the mic still for Right. "
                "Measure Both separately to check their combined response."
            )
        elif focus.reading.warnings:
            text = " ".join(focus.reading.warnings)
        elif selected.keys() >= {"Left", "Right"}:
            text = stereo_advice(selected["Left"], selected["Right"])
            if (
                selected["Left"].setup == selected["Right"].setup
                and not selected["Left"].reading.warnings
                and not selected["Right"].reading.warnings
            ):
                text += " " + placement_advice(focus.reading)
        else:
            missing = "Right" if "Left" in selected else "Left"
            text = (
                f"Measure {missing} here at the same level for stereo alignment. "
                + placement_advice(focus.reading)
            )
        self.guidance.setText(("Example   ·   " if simulated and focus else "") + text)

    def _chart(self, selected, focus):
        view = self.view.currentText()
        overlay = self.overlay.currentText()
        self.overlay.setEnabled(view == "Response")
        traces = []
        for side, legend in self.legend.items():
            take = selected.get(side)
            active = take is not None and (view != "Waterfall" or take is focus)
            color = SIDES[side] if active else "#727f90"
            legend.setStyleSheet(f"color:{color}; font-weight:600")
            if active:
                traces.append((side, *_curve(take.reading, view), False))
        note = ""
        if view == "Response" and overlay != "Off":
            counts = []
            for side, t in selected.items():
                if overlay == "Position avg":
                    matches = [
                        s
                        for s in self.takes.values()
                        if s.setup == t.setup and s.reading.side == side
                    ]
                    for avg in averages(matches):
                        traces.append((side, avg["frequency_hz"], avg["response_db"], True))
                        counts.append(f"{side[0]} × {len(avg['positions'])}")
                else:
                    other = self.takes.get((t.position, overlay, side))
                    if other and not other.reading.warnings and other.setup[1:] == t.setup[1:]:
                        traces.append((side, *_curve(other.reading, view), True))
            if any(dashed for *_, dashed in traces):
                note = "   ·   Dashed = " + overlay + "   " + "    ".join(counts)
            elif overlay == "Position avg":
                note = "   ·   Average needs two clear positions per side"
            else:
                note = f"   ·   Measure {overlay} here at the same sweep level"
        axes = {
            "Response": "Relative dB   /   Hz" + note,
            "Phase": "Degrees   /   Hz   ·   Arrival delay removed",
            "Impulse": "Normalised amplitude   /   ms from the direct peak",
            "Decay": "Energy decay in dB   /   ms",
            "Waterfall": "Time down in ms   /   Hz   ·   Dark −60 dB to gold 0 dB",
        }
        self.axis.setText(axes[view])
        self.plot.set_data(view, traces, focus.reading if focus else None)

    def _details(self, focus):
        if not focus:
            self.focus_title.setText("MIC CHECK")
            self.quality.setText("Arrival is relative to the left acoustic cue.")
            self.quality.setStyleSheet("")
            for value in self.fields.values():
                value.setText("—")
            return
        m = focus.reading
        self.focus_title.setText(m.side.upper() + "   /   " + ("CHECK" if m.warnings else "RESULT"))
        echo = max(m.reflections, key=lambda p: p[1], default=None)
        for key, value in {
            "Sweep": f"{focus.sweep_dbfs:.0f} dBFS",
            "Mic RMS": f"{m.level_dbfs:.1f} dBFS",
            "Noise": f"{m.noise_dbfs:.1f} dBFS",
            "Peak": f"{m.peak_dbfs:.1f} dBFS",
            "SNR": f"{m.snr_db:.1f} dB",
            "Arrival": "—" if m.delay_ms is None else f"{m.delay_ms:+.2f} ms",
            "Polarity": {-1: "Negative", 0: "—", 1: "Positive"}[m.polarity],
            "Echo": f"{echo[0]:.1f} ms, {echo[1]:.0f} dB" if echo else "—",
        }.items():
            self.fields[key].setText(value)
        self.quality.setStyleSheet(f"color:{GOLD if m.warnings else MINT}")
        correction = "Mic correction on" if focus.corrected else "Uncorrected mic"
        self.quality.setText(f"{correction}\nTiming vs left cue")

    def _save(self, kind):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export room measurements",
            "room." + kind,
            f"{kind.upper()} (*.{kind})",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path:
            return
        target = QSaveFile(path)
        try:
            report = csv_report if kind == "csv" else json_report
            data = report(self.takes.values(), self.source[2]).encode("utf-8")
            if (
                not target.open(QIODevice.WriteOnly)
                or target.write(data) != len(data)
                or not target.commit()
            ):
                raise OSError(target.errorString())
        except (OSError, ValueError, TypeError) as exc:
            self.set_error(f"Export failed. {exc}")
        else:
            self._status(f"Saved {len(self.takes)} measurements to {kind.upper()}.")
