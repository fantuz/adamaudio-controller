"""Zero-centred comparison of stereo band gaps with accessible row inspection."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .art import GOLD, INK, MINT
from .balancereport import VALUES, extent

_COLORS = GOLD, MINT, "#c7b0ff"
_LABELS = "Before", "Predicted", "Follow-up"
_TEXT = "#c4cfdb"


def _details(row):
    return "   ·   ".join(
        f"{label} {row[key]:+.2f}" if row[key] is not None else label + " —"
        for key, label in zip(VALUES, _LABELS)
    )


class BalancePlot(QWidget):
    """Compare every seat side by side by band, or inspect one seat at full width."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(340, 190)
        self.setAccessibleName("Stereo balance, Left minus Right in dB")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.set_report(None)

    def sizeHint(self):
        return QSize(580, 210)

    def set_report(self, report, seat=None):
        self.rows = []
        self.columns = ()
        self.limit = 2
        self.current = 0
        if report:
            seats = report["seats"]
            self.limit = extent(seats)
            if seat is None:
                self.columns = tuple(b["name"] for b in seats[0]["bands"])
                self.rows = [(s["seat"], s["bands"]) for s in seats]
            else:
                selected = next((s for s in seats if s["seat"] == seat), None)
                if selected:
                    self.columns = (seat,)
                    self.rows = [(b["name"], [b]) for b in selected["bands"]]
        self.setMinimumHeight(max(190, 93 + 16 * len(self.rows)))
        self._describe()
        self.update()

    def _describe(self):
        if not self.rows:
            self.setAccessibleDescription("No stereo measurements")
            return
        title, col, data = self._cell()
        self.setAccessibleDescription(
            f"{title}, {col}. {_details(data)} dB. Use arrows to inspect other values."
        )

    def _cell(self):
        row, col = divmod(self.current, len(self.columns))
        title, values = self.rows[row]
        return title, self.columns[col], values[col]

    def _choose(self, index):
        count = len(self.rows) * len(self.columns)
        if count and 0 <= index < count and index != self.current:
            self.current = index
            self._describe()
            self.update()

    def keyPressEvent(self, event):
        width = len(self.columns)
        delta = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -width, Qt.Key_Down: width}.get(
            event.key()
        )
        if delta is not None:
            self._choose(self.current + delta)
            return
        super().keyPressEvent(event)

    def _grid(self):
        return (self.width() - 98) / len(self.columns), (self.height() - 93) / len(self.rows)

    def mouseMoveEvent(self, event):
        if self.rows:
            x, y = self._grid()
            col = int((event.position().x() - 90) // x)
            row = int((event.position().y() - 43) // y)
            if 0 <= col < len(self.columns):
                self._choose(row * len(self.columns) + col)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor(INK))
            p.setPen(QColor("#a5d9ff" if self.hasFocus() else "#384456"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
            if not self.rows:
                p.setPen(QColor(_TEXT))
                p.drawText(self.rect(), Qt.AlignCenter, "Add a stereo measurement")
                return
            self._paint(p)

    def _paint(self, p):
        width, height = self._grid()
        font = p.font()
        font.setPixelSize(11 if self.width() < 500 or height < 15 else 13)
        p.setFont(font)

        def text(x, y, w, h, value, color=_TEXT):
            p.setPen(QColor(color))
            label = p.fontMetrics().elidedText(value, Qt.ElideRight, int(w))
            p.drawText(QRectF(x, y, w, h), Qt.AlignCenter, label)

        text(3, 4, 87, 17, "L − R · dB")
        for i, heading in enumerate(self.columns):
            left = 90 + i * width
            text(left, 4, width, 17, heading)
            margin = min(width / 6, 18)
            for j, val in enumerate((f"−{self.limit}", "0", f"+{self.limit}")):
                text(left + j * (width / 2 - margin), 21, 2 * margin, 18, val)
        for i, (name, series) in enumerate(self.rows):
            top = 43 + i * height
            text(3, top, 87, height, name)
            for j, band in enumerate(series):
                left = 90 + j * width
                box = QRectF(left + 1, top + 0.5, width - 2, height - 1)
                chosen = i * len(self.columns) + j == self.current
                p.fillRect(box, QColor("#243c4b" if chosen else "#191f27"))
                center = box.center()
                p.setPen(QPen(QColor("#647689"), 1))
                p.drawLine(QPointF(center.x(), top), QPointF(center.x(), top + height))
                radius = min(4.4, height / 4, width / 12)
                markers = []
                for k, key in enumerate(VALUES):
                    value = band[key]
                    if value is None:
                        continue
                    x = center.x() + value / self.limit * (width / 2 - min(width / 6, 18))
                    y = center.y() + (k - 1) * radius * 0.85
                    markers.append((k, QPointF(x, y)))
                if band["predicted_db"] is not None:
                    p.setPen(QPen(QColor("#9daec0"), 1.6))
                    p.drawLine(markers[0][1], markers[1][1])
                for k, point in markers:
                    self._mark(p, point, k, radius)
        title, col, band = self._cell()
        text(
            4,
            self.height() - 47,
            self.width() - 8,
            18,
            f"{title}  ·  {col}   {band['hz'][0]}–{band['hz'][1]} Hz",
        )
        for k, key in enumerate(VALUES):
            value = band[key]
            reading = "—" if value is None else f"{value:+.2f}"
            colw = self.width() / 3
            x = k * colw
            self._mark(p, QPointF(x + 11, self.height() - 16), k, 4)
            caption = f"{_LABELS[k]}  {reading}"
            if p.fontMetrics().horizontalAdvance(caption) > colw - 20:
                caption = f"{('Start', 'Plan', 'After')[k]} {reading}"
            text(x + 18, self.height() - 26, colw - 20, 20, caption, _COLORS[k])

    @staticmethod
    def _mark(p, center, k, r):
        x, y = center.x(), center.y()
        p.setPen(QPen(QColor(INK), 1))
        p.setBrush(QColor(_COLORS[k]))
        if k == 0:
            p.drawEllipse(center, r, r)
        elif k == 1:
            p.drawPolygon(
                QPolygonF(
                    [QPointF(x - r, y), QPointF(x, y - r), QPointF(x + r, y), QPointF(x, y + r)]
                )
            )
        else:
            p.setPen(QPen(QColor(_COLORS[k]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(x - r, y - r, 2 * r, 2 * r))
        p.setBrush(Qt.NoBrush)
