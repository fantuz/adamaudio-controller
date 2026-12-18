"""Silent room sketches and response plots. Paint only precomputed data."""

from math import ceil, floor, log

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .art import GOLD, INK, MINT, MUTED

BLUE = "#8bc6ff"
LILAC = "#c3a7ff"
PINK = "#ff909f"
PALETTE = (BLUE, GOLD, LILAC, PINK)
SCALE = ("#2762b4", "#4589b2", "#293c4b", "#e09548", "#f9d27a")


class FrequencyPlot(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(title)
        self.setMinimumSize(320, 185)
        self.traces = []

    def display(self, hz, traces, unit="dB", bounds=None, cursor=None):
        self.hz = hz
        self.traces = traces
        self.unit = unit
        self.cursor = cursor
        if bounds is None:
            values = np.asarray([v for _, v, _ in traces])
            finite = values[np.isfinite(values)]
            low, high = (min(0, finite.min()), max(0, finite.max())) if finite.size else (-1, 1)
            step = max(1, ceil((high - low) / 4))
            low = floor(low / step) * step
            bounds = low, low + step * 5
        self.bounds = bounds
        self.setAccessibleDescription(
            f"{hz[0]:g} to {hz[-1]:g} Hz, {unit}. " + ", ".join(name for name, _, _ in traces)
        )
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor(INK))
            if not self.traces:
                return
            p.setRenderHint(QPainter.Antialiasing)
            font = p.font()
            font.setPixelSize(11)
            p.setFont(font)
            # Let the legend wrap on narrow displays.
            x, y = 52, 17
            for name, _, color in self.traces:
                w = p.fontMetrics().horizontalAdvance(name) + 36
                if x > 52 and x + w > self.width():
                    x, y = 52, y + 18
                p.setPen(QPen(QColor(color), 2.4))
                p.drawLine(x, y - 4, x + 15, y - 4)
                p.setPen(QColor("#e1e8f1"))
                p.drawText(x + 20, y, name)
                x += w
            p.setPen(QColor(MUTED))
            p.drawText(12, 17, self.unit)
            box = QRectF(49, y + 15, self.width() - 75, self.height() - y - 46)
            low, high = self.bounds
            xmin, xmax = log(self.hz[0]), log(self.hz[-1])

            def xpos(hz):
                return box.left() + box.width() * (log(hz) - xmin) / (xmax - xmin)

            def ypos(v):
                return box.bottom() - box.height() * (v - low) / (high - low)

            for v in np.linspace(low, high, 6):
                p.setPen(QColor("#465464" if v == 0 else "#28303e"))
                p.drawLine(QPointF(box.left(), ypos(v)), QPointF(box.right(), ypos(v)))
                p.setPen(QColor(MUTED))
                p.drawText(
                    QRectF(0, ypos(v) - 9, 42, 18), Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}"
                )
            previous = -100
            for f in (20, 30, 40, 50, 60, 80, 100, 120, 160, 200, 250, 300):
                x = xpos(f)
                if not box.left() - 1 <= x <= box.right() + 1 or x - previous < 32:
                    continue
                previous = x
                p.setPen(QColor("#28303e"))
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(x - 20, box.bottom() + 4, 40, 19), Qt.AlignCenter, str(f))
            p.drawText(11, self.height() - 11, "Hz")
            p.setClipRect(box.adjusted(-1, -1, 1, 1))
            if self.cursor is not None:
                x = xpos(self.cursor)
                p.setPen(QPen(QColor(MUTED), 1, Qt.DashLine))
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            for name, values, color in self.traces:
                path = QPainterPath()
                previous = None
                for f, v in zip(self.hz, values):
                    if not np.isfinite(v):
                        previous = None
                        continue
                    if previous is None or self.unit == "°" and abs(v - previous) > 180:
                        path.moveTo(xpos(f), ypos(v))
                    else:
                        path.lineTo(xpos(f), ypos(v))
                    previous = v
                p.setPen(QPen(QColor(color), 2.3 if color == MINT else 1.5))
                p.drawPath(path)


class RoomView(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Simulated room, front at top")
        self.setMinimumSize(270, 220)
        self.room = None
        self.image = None

    def display(self, room, sources, levels=None):
        self.room = room
        self.sources = sources
        self.image = None
        self.setAccessibleDescription(
            f"{room.width:g} by {room.length:g} m. Seat {room.seat_x:g}, {room.seat_y:g} m."
        )
        if levels is not None:
            # The same scale is used at every frequency. Do not fill unknown cells.
            palette = np.array([QColor(c).getRgb() for c in SCALE], dtype=float)
            pixels = np.stack(
                [np.interp(levels, (-12, -6, 0, 6, 12), channel) for channel in palette.T], axis=-1
            )
            pixels[~np.isfinite(levels)] = QColor(INK).getRgb()
            pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
            h, w, _ = pixels.shape
            self.image = QImage(pixels.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.update()

    def paintEvent(self, event):
        if self.room is None:
            return
        room = self.room
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor(INK))
            font = p.font()
            font.setPixelSize(12)
            p.setFont(font)
            w, h = self.width(), self.height()
            footer = 51 if self.image else 20
            ratio = min((w - 40) / room.width, (h - 30 - footer) / room.length)
            width, length = ratio * room.width, ratio * room.length
            rect = QRectF((w - width) / 2, (h + 30 - footer - length) / 2, width, length)
            p.setPen(QColor(MUTED))
            p.drawText(
                QRectF(0, 0, w, 24),
                Qt.AlignCenter,
                f"Front   ·   {room.width:g} × {room.length:g} m",
            )
            if self.image:
                p.drawImage(rect, self.image)
                grad = QLinearGradient(22, 0, w - 22, 0)
                for i, c in enumerate(SCALE):
                    grad.setColorAt(i / 4, QColor(c))
                p.fillRect(QRectF(22, h - 34, w - 44, 7), grad)
                for i, v in enumerate(("−12", "−6", "0 dB", "+6", "+12")):
                    p.drawText(QRectF((w - 44) * i / 4, h - 25, 44, 22), Qt.AlignCenter, v)
            else:
                p.fillRect(rect, QColor("#1a202a"))
                p.setPen(QPen(QColor("#384152"), 1, Qt.DotLine))
                for f in np.arange(0.5, room.width, 0.5):
                    x = rect.left() + f * ratio
                    p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                for f in np.arange(0.5, room.length, 0.5):
                    y = rect.top() + f * ratio
                    p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.setPen(QColor("#667588"))
            p.drawRect(rect)

            def point(position):
                return rect.topLeft() + QPointF(position[0] * ratio, position[1] * ratio)

            seat = point(room.seat)
            if not self.image:
                p.setPen(QPen(QColor("#7896ab"), 1, Qt.DashLine))
                for source in self.sources[:2]:
                    p.drawLine(seat, point(source))
            # Subs can sit directly below a monitor. Keep both labels visible,
            # with a leader to the exact source when its label has to move.
            used = [QRectF(seat.x() - 8, seat.y() - 8, 16, 16)]
            for name, source in zip(("L", "R", "A", "B"), self.sources):
                center = point(source)
                base = QRectF(center.x() - 11, center.y() - 11, 22, 22)
                tile = base
                for dx, dy in (
                    (0, 0),
                    (0, 26),
                    (0, -26),
                    (-26, 0),
                    (26, 0),
                    (-26, 26),
                    (26, 26),
                    (-26, -26),
                    (26, -26),
                    (0, 52),
                    (0, -52),
                ):
                    option = base.translated(dx, dy)
                    if not QRectF(0, 18, w, h - footer - 5).contains(option):
                        continue
                    if not any(other.intersects(option) for other in used):
                        tile = option
                        break
                used.append(tile)
                if tile != base:
                    p.setPen(QPen(QColor("#f2f4ff"), 1))
                    p.drawLine(center, tile.center())
                    p.setBrush(QColor(INK))
                    p.drawEllipse(center, 2, 2)
                p.setPen(QPen(QColor(INK), 1.4))
                p.setBrush(QColor(MINT if name in ("L", "R") else GOLD))
                p.drawRoundedRect(tile, 5, 5)
                p.drawText(tile, Qt.AlignCenter, name)
            p.setPen(QPen(QColor("#ffffff"), 1.8))
            p.setBrush(QColor(INK))
            p.drawEllipse(seat, 7, 7)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(seat, 2, 2)
