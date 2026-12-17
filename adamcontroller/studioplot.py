"""Frequency plot for plans and measurement comparisons."""

import math

import numpy as np
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .art import GOLD, INK, MINT, MUTED

LILAC = "#c3a7ff"
MAX_PLOT_PIXELS = 4 * 1024 * 1024  # One 32-bit backing pixmap per plot, up to 16 MiB.


def _hz(f):
    return f"{f / 1000:g}k" if f >= 1000 else f"{f:g}"


class ResponsePlot(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(340, 194)
        self.setMouseTracking(True)
        self.setAccessibleName("Frequency response in decibels")
        self.render_result(None, False, (40, 500))

    def render_result(self, result, comparing, band, names=("Before", "After")):
        self._background = None
        self.band = band
        self.hover = None
        self.traces = []
        self.hz = self.log_hz = self.x = self.y = None
        if result is not None:
            self.hz = result.hz
            self.traces.append((names[0], result.before, GOLD))
            if comparing:
                self.traces.append((names[1], result.after, MINT))
            else:
                self.traces.extend(
                    [("Target", result.target, LILAC), ("Predicted", result.predicted, MINT)]
                )
            self.log_hz = np.log10(self.hz)
            # Limit the display cost for dense imports. Exports retain the original grid.
            self.x = np.linspace(self.log_hz[0], self.log_hz[-1], min(3000, max(750, len(self.hz))))
            self.y = [np.interp(self.x, self.log_hz, values) for _, values, _ in self.traces]
        self.update()

    def changeEvent(self, event):
        if event.type() in (
            QEvent.StyleChange,
            QEvent.PaletteChange,
            QEvent.FontChange,
            QEvent.LayoutDirectionChange,
        ):
            self._background = None
        super().changeEvent(event)

    def mouseMoveEvent(self, event):
        self.hover = event.position()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(45, 16, self.width() - 70, self.height() - 45)
        if not self.traces:
            self._draw_static(p, box)
            return
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        # Cache only this view. Large displays still draw directly at native resolution.
        dpr = self.devicePixelRatioF()
        width, height = math.ceil(self.width() * dpr), math.ceil(self.height() * dpr)
        key = (self.size(), dpr, p.font().key())
        if self._background is None or self._background[0] != key:
            self._background = None
            if width * height <= MAX_PLOT_PIXELS:
                layer = QPixmap(width, height)
                if not layer.isNull():
                    layer.setDevicePixelRatio(dpr)
                    layer.fill(Qt.transparent)
                    with QPainter(layer) as canvas:
                        canvas.setRenderHint(QPainter.RenderHint.Antialiasing)
                        canvas.setFont(font)
                        self._draw_static(canvas, box)
                    self._background = (key, layer)
        if self._background is None:
            self._draw_static(p, box)
        else:
            p.drawPixmap(0, 0, self._background[1])
        if self.hover is not None and box.contains(self.hover):
            self._draw_hover(p, box)

    def _draw_static(self, p, box):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(INK))
        p.drawRoundedRect(self.rect(), 8, 8)
        p.setPen(QColor(MUTED))
        if not self.traces:
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Import a response, use room takes or open the example.",
            )
            return
        minimum = min(float(np.min(y)) for y in self.y)
        maximum = max(float(np.max(y)) for y in self.y)
        step = max(2, math.ceil((maximum - minimum) / 5))
        bottom = math.floor(minimum / step) * step
        top = max(bottom + step * 4, math.ceil(maximum / step) * step)
        x0, x1 = self.x[0], self.x[-1]

        def xpos(f):
            return box.left() + (np.log10(f) - x0) / (x1 - x0) * box.width()

        def ypos(y):
            return box.bottom() - (y - bottom) / (top - bottom) * box.height()

        start = max(box.left(), xpos(self.band[0]))
        end = min(box.right(), xpos(self.band[1]))
        if end > start:
            p.fillRect(
                QRectF(start, box.top(), end - start, box.height()), QColor(95, 217, 182, 14)
            )
        for db in range(bottom, top + 1, step):
            py = ypos(db)
            p.setPen(QColor("#2c3543"))
            p.drawLine(box.left(), py, box.right(), py)
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, py - 10, 39, 20), Qt.AlignRight | Qt.AlignVCenter, f"{db:g}")
        last = -100
        for f in (
            20,
            30,
            40,
            50,
            63,
            80,
            100,
            125,
            160,
            200,
            250,
            315,
            400,
            500,
            630,
            800,
            1000,
            1250,
            1600,
            2000,
            2500,
            3150,
            4000,
            5000,
            6300,
            8000,
            10000,
            12500,
            16000,
            20000,
        ):
            px = xpos(f)
            if px < box.left() - 0.1 or px > box.right() + 0.1 or px - last < 44:
                continue
            last = px
            p.setPen(QColor("#2c3543"))
            p.drawLine(px, box.top(), px, box.bottom())
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(px - 22, box.bottom() + 4, 44, 19), Qt.AlignCenter, _hz(f))
        p.setClipRect(box)
        p.setBrush(Qt.NoBrush)
        xx = box.left() + (self.x - x0) / (x1 - x0) * box.width()
        for (_, _, color), y in zip(self.traces, self.y):
            pen = QPen(QColor(color), 1.8)
            if color == LILAC:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            path = QPainterPath()
            for i, (px, py) in enumerate(zip(xx, ypos(y))):
                if i:
                    path.lineTo(px, py)
                else:
                    path.moveTo(px, py)
            p.drawPath(path)

    def _hover_text(self, frac):
        # The display grid can omit narrow peaks in a dense import.
        x = self.log_hz[0] + frac * (self.log_hz[-1] - self.log_hz[0])
        parts = [f"{10**x:.1f} Hz"]
        for name, db, _ in self.traces:
            parts.append(f"{name} {np.interp(x, self.log_hz, db):+.2f}")
        return "    ".join(parts)

    def _draw_hover(self, p, box):
        line = self._hover_text((self.hover.x() - box.left()) / box.width())
        p.setClipRect(box)
        p.setPen(QColor("#dce4ed"))
        p.drawLine(self.hover.x(), box.top(), self.hover.x(), box.bottom())
        width = min(box.width(), p.fontMetrics().horizontalAdvance(line) + 18)
        tip = QRectF(min(box.right() - width, self.hover.x()), box.top(), width, 23)
        p.fillRect(tip, QColor("#354052"))
        p.drawText(tip, Qt.AlignCenter, line)
