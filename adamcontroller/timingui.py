"""Passive controller timings with a filterable trace and an alert threshold."""

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QDialog, QDoubleSpinBox, QToolTip, QVBoxLayout, QWidget

from .art import GOLD, MINT, MUTED, PANEL
from .dashboard import duration_text
from .dialogs import button, card, label, row
from .timing import summary


class Trace(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.setMouseTracking(True)
        self.setAccessibleName("Action durations in milliseconds, oldest to newest")
        self.values = ((), 250)

    def plot(self, samples, threshold):
        values = tuple(samples), threshold
        if self.values != values:
            self.values = values
            self.update()

    def mouseMoveEvent(self, event):
        samples, threshold = self.values
        x = (event.position().x() - 86) / max(1, self.width() - 107)
        if not samples or not 0 <= x <= 1:
            QToolTip.hideText()
            return
        i = round(x * (len(samples) - 1))
        s = samples[i]
        status = "Failed" if s.failed else "Slow" if s.ms >= threshold else "OK"
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f"{i + 1} / {len(samples)}    ·    {s.action.replace('_', ' ')}    ·    {duration_text(s.ms)}    ·    {status}",
            self,
        )

    def paintEvent(self, event):
        samples, threshold = self.values
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(PANEL))
        p.drawRoundedRect(QRectF(self.rect()), 12, 12)
        if not samples:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Waiting for controller actions")
            return
        top = max(0.1, max(s.ms for s in samples) * 1.1)
        x0, y0 = 86, self.height() - 32
        width, height = self.width() - x0 - 21, y0 - 21
        for i in range(5):
            y = y0 - height * i / 4
            p.setPen(QColor("#34404e"))
            p.drawLine(QPointF(x0, y), QPointF(x0 + width, y))
            p.setPen(QColor(MUTED))
            p.drawText(
                QRectF(2, y - 10, x0 - 11, 20),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{top * i / 4:.2f}" if top < 1 else f"{top * i / 4:.1f}",
            )
        p.drawText(x0, y0 + 21, "Oldest")
        p.drawText(x0 + width - 49, y0 + 21, "Latest")
        if threshold <= top:
            y = y0 - height * threshold / top
            p.setPen(QPen(QColor(GOLD), 1, Qt.DashLine))
            p.drawLine(QPointF(x0, y), QPointF(x0 + width, y))
        points = [
            QPointF(
                x0 + width * (i / (len(samples) - 1) if len(samples) > 1 else 1),
                y0 - height * s.ms / top,
            )
            for i, s in enumerate(samples)
        ]
        p.setPen(QPen(QColor("#499d92"), 2))
        for a, b in zip(points, points[1:]):
            p.drawLine(a, b)
        for point, s in zip(points, samples):
            if s.failed:
                p.setPen(QPen(QColor("#ff858f"), 2))
                for dy in (4, -4):
                    p.drawLine(point + QPointF(-4, dy), point + QPointF(4, -dy))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(GOLD if s.ms >= threshold else MINT))
                p.drawEllipse(point, 3.5, 3.5)


class TimingDialog(QDialog):
    def __init__(self, dashboard):
        super().__init__(dashboard)
        self.log = dashboard.owner.monitor_log
        self.setWindowTitle("Action timing")
        self.resize(750, 530)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.filter = QComboBox()
        self.filter.setAccessibleName("Filter by action")
        self.threshold = QDoubleSpinBox()
        self.threshold.setDecimals(0)
        self.threshold.setRange(1, 60000)
        self.threshold.setValue(self.log.threshold_ms)
        self.threshold.setSuffix(" ms")
        self.threshold.setAccessibleName("Warn at or above")
        layout.addLayout(
            row(
                label("Action timing", "heading"),
                None,
                self.filter,
                label("Warn at"),
                self.threshold,
            )
        )
        self.metrics = []
        tiles = row()
        for title in ("LAST", "MEDIAN", "P95", "P99", "JITTER"):
            panel, box = card()
            box.addWidget(label(title, "kicker"))
            tile = label("—", "heading")
            box.addWidget(tile)
            tiles.addWidget(panel, 1)
            self.metrics.append(tile)
        layout.addLayout(tiles)
        self.description = label("", wrap=True)
        layout.addWidget(self.description)
        self.trace = Trace()
        layout.addWidget(self.trace, 1)
        self.warning = label("", wrap=True)
        self.warning.setStyleSheet("color:" + GOLD)
        layout.addWidget(self.warning)
        layout.addWidget(
            label(
                "Up to 120 actions in completion order. Amber dots mark slow actions and red crosses mark failures. "
                "Jitter is the average absolute change between consecutive durations in this selection. "
                "Small samples can give the same P95, P99 and maximum.",
                wrap=True,
            )
        )
        layout.addLayout(
            row(
                label("Dashboard JSON includes every group and the trace."),
                None,
                button("Close", self.reject),
            )
        )
        self.filter.currentIndexChanged.connect(self.refresh)
        self.threshold.valueChanged.connect(self.set_threshold)
        dashboard.timer.timeout.connect(self.tick)

    def tick(self):
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def set_threshold(self, value):
        self.log.threshold_ms = int(value)
        self.parent().refresh()
        self.refresh()

    def refresh(self):
        samples = list(self.log.recent)
        choices = [""] + sorted({s.action for s in samples})
        if choices != [self.filter.itemData(i) for i in range(self.filter.count())]:
            keep = self.filter.currentData()
            with QSignalBlocker(self.filter):
                self.filter.clear()
                for action in choices:
                    self.filter.addItem(
                        action.replace("_", " ").capitalize() or "All actions", action
                    )
                self.filter.setCurrentIndex(max(0, self.filter.findData(keep)))
        action = self.filter.currentData()
        if action:
            samples = [s for s in samples if s.action == action]
        threshold = self.log.threshold_ms
        info = summary(samples, threshold)
        for k, tile in zip(("last_ms", "median_ms", "p95_ms", "p99_ms", "jitter_ms"), self.metrics):
            tile.setText(duration_text(info[k]))
        self.trace.plot(samples, threshold)
        self.description.setText(
            f"Duration in milliseconds    ·    {info['count']} samples    ·    Peak {duration_text(info['max_ms'])}    ·    {info['failed']} failed"
        )
        slow = [s for s in samples if s.ms >= threshold]
        self.warning.setText(
            f"{len(slow)} slow    ·    Most recent    {slow[-1].action.replace('_', ' ')}    {duration_text(slow[-1].ms)}"
            if slow
            else ""
        )
        self.warning.setVisible(bool(slow))
