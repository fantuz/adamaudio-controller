"""Small, resolution-independent meter, enclosure illustration and app icon."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QSlider, QWidget

MINT = "#6be6bc"
GOLD = "#f6bf5d"
MUTED = "#98a5b7"
INK = "#101318"
PANEL = "#1b2029"


def brand(size=256):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(MINT))
    p.drawRoundedRect(1, 1, 62, 62, 16, 16)
    p.setPen(QPen(QColor(INK), 4.6, Qt.SolidLine, Qt.RoundCap))
    for i, h in enumerate((5, 12, 20, 8, 14, 5)):
        p.drawLine(12 + 8 * i, 32 - h, 12 + 8 * i, 32 + h)
    p.end()
    return pix


def db(n):
    if n is None:
        return "—"
    return (f"{n / 2:+.1f}" if n else "0.0").replace("-", "−")


class Monitor(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(55, 76)
        self.led = MINT

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(2, 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#090b0e"))
        p.drawRoundedRect(1, 1, 49, 73, 5, 5)
        frame = QLinearGradient(0, 0, 50, 70)
        frame.setColorAt(0, QColor("#404957"))
        frame.setColorAt(0.4, QColor("#212731"))
        frame.setColorAt(1, QColor("#151922"))
        p.setPen(QPen(QColor("#474e59"), 0.8))
        p.setBrush(frame)
        p.drawRoundedRect(QRectF(0.5, 0.5, 48, 71), 4, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0a0d11"))
        p.drawRoundedRect(7, 6, 35, 18, 6, 6)
        p.setBrush(QColor("#433624"))
        p.drawRect(17, 10, 15, 10)
        p.setPen(QPen(QColor(GOLD), 0.9))
        for i in range(18, 32, 2):
            p.drawLine(i, 11, i, 19)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.led))
        p.drawEllipse(QPointF(24.5, 4), 1.35, 1.35)
        cone = QRadialGradient(24.5, 44, 18)
        for stop, color in (
            (0, "#1a2028"),
            (0.29, "#303843"),
            (0.32, "#090a10"),
            (0.68, "#363c47"),
            (0.72, "#191d24"),
            (0.8, "#3d444d"),
            (0.92, "#101219"),
            (1, "#06070a"),
        ):
            cone.setColorAt(stop, QColor(color))
        p.setBrush(QBrush(cone))
        p.setPen(QPen(QColor("#484f5b"), 0.7))
        p.drawEllipse(QPointF(24.5, 44), 18, 18)
        p.setBrush(QColor("#07090b"))
        for x in (5, 27):
            p.drawRoundedRect(QRectF(x, 64, 17, 4), 1.7, 1.7)
        p.end()


class Fader(QSlider):
    step = Signal(int)
    commit = Signal(int)

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setRange(-40, 12)
        self.setFixedHeight(63)
        self.setAccessibleName("Linked monitor level in half-decibel steps")
        self.setToolTip("Drag and release to apply. Wheel or arrow keys adjust by 0.5 dB.")
        self.limit = 0
        self.floor = -40
        self.dimmed = False
        self.light = False

    def position(self, value):
        return 18 + (value + 40) * (self.width() - 36) / 52

    def at(self, event):
        n = round((event.position().x() - 18) * 52 / (self.width() - 36)) - 40
        return max(self.floor, min(self.limit, n))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.setValue(self.at(event))

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.setValue(self.at(event))

    def mouseReleaseEvent(self, event):
        if self.isSliderDown() and event.button() == Qt.LeftButton:
            self.setSliderDown(False)
            self.commit.emit(self.value())

    def wheelEvent(self, event):
        if event.angleDelta().y():
            self.step.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()

    def keyPressEvent(self, event):
        if (
            not self.isSliderDown()
            and event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier)
            and event.key() in (Qt.Key_Up, Qt.Key_Right, Qt.Key_Left, Qt.Key_Down)
        ):
            self.step.emit(1 if event.key() in (Qt.Key_Up, Qt.Key_Right) else -1)
        else:
            event.ignore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        accent = (
            ("#88521c" if self.dimmed else "#126450")
            if self.light
            else (GOLD if self.dimmed else MINT)
        )
        if not self.isEnabled():
            accent = "#60697a"
        p.setBrush(QColor("#b3bfca" if self.light else "#353d49"))
        p.drawRoundedRect(QRectF(18, 15, self.width() - 36, 6), 3, 3)
        x = self.position(self.value())
        p.setBrush(QColor(accent))
        p.drawRoundedRect(QRectF(18, 15, x - 18, 6), 3, 3)
        scale_font = QFont(self.font())
        scale_font.setPixelSize(13)
        scale_font.setWeight(QFont.Medium)
        p.setFont(scale_font)
        for n in range(-40, 13, 2):
            x0 = self.position(n)
            major = (n <= 0 and n % 10 == 0) or n == 12
            p.setPen(QPen(QColor("#596579" if n <= self.limit else "#343944"), 1))
            p.drawLine(QPointF(x0, 30), QPointF(x0, 38 if major else 34))
            if major:
                p.setPen(QColor("#384b60" if self.light else "#c2cedd"))
                label = str(n // 2).replace("-", "−") if n <= 0 else "+6"
                p.drawText(QRectF(x0 - 18, 38, 36, 21), Qt.AlignCenter, label)
        p.setPen(QPen(QColor("#995a00" if self.light else GOLD), 2))
        p.drawLine(QPointF(self.position(self.limit), 3), QPointF(self.position(self.limit), 9))
        p.setPen(QPen(QColor(accent if self.hasFocus() else INK), 2.5))
        p.setBrush(QColor("#f0f4fb" if self.isEnabled() else "#a7b2c3"))
        p.drawEllipse(QPointF(x, 18), 10, 10)
        if self.hasFocus():
            p.setPen(QPen(QColor("#13519c" if self.light else "#a5d9ff"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 7, 7)
        p.end()
