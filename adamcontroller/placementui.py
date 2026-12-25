"""Interactive room map, boundary paths, resonances and idealized crossover planning."""

import csv
from dataclasses import asdict, fields
from math import dist, log

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, label, row
from .placement import (
    FREQUENCIES,
    LIMITS,
    SPEED,
    Plan,
    csv_rows,
    first_dip,
    load_plan,
    modes,
    response,
    save_plan,
)


class Diagram(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(735, 222)
        self.setAccessibleName("Simulated room plan and relative pressure at seat")
        self.plan = self.reference = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#171e27"))
        plan = self.plan
        if not plan:
            p.setPen(QColor("#ffbac3"))
            p.drawText(
                self.rect(), Qt.AlignCenter, "Check the dimensions below to show a prediction."
            )
            p.end()
            return
        hint = QColor("#b2c1d3")
        mint = QColor("#6be6bc")
        gold = QColor("#ffc566")
        scale = min(215 / plan.width, (self.height() - 46) / plan.length)
        w, h = plan.width * scale, plan.length * scale
        left, top = (250 - w) / 2, (self.height() - h) / 2

        def pos(location):
            return QPointF(left + scale * location[0], top + scale * location[1])

        p.setPen(QPen(hint, 1))
        p.drawText(QRectF(0, 0, 250, 21), Qt.AlignCenter, "Front wall")
        p.drawRect(QRectF(left, top, w, h))
        seat = pos(plan.seat)
        for i, s in enumerate(plan.sources):
            point = pos(s)
            p.setPen(QPen(QColor("#577685"), 1, Qt.DashLine))
            p.drawLine(point, seat)
            p.setPen(Qt.NoPen)
            p.setBrush(mint if i < 2 else gold)
            p.drawRoundedRect(QRectF(point.x() - 9, point.y() - 9, 18, 18), 4, 4)
            p.setPen(QColor("#122029"))
            p.drawText(QRectF(point.x() - 9, point.y() - 10, 18, 20), Qt.AlignCenter, "LRS"[i])
        p.setBrush(QColor("#d9c6ff"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(seat, 6, 6)
        p.setPen(hint)
        p.drawText(
            QRectF(0, self.height() - 21, 250, 20), Qt.AlignCenter, "●  Listener    S  Subwoofer"
        )
        area = QRectF(298, 36, self.width() - 327, self.height() - 68)

        def x(f):
            return area.left() + area.width() * log(f / 20) / log(15)

        def y(db):
            return area.top() + area.height() * (12 - db) / 36

        for db in range(-24, 13, 6):
            p.setPen(QColor("#506073" if db == 0 else "#303d4e"))
            p.drawLine(QPointF(area.left(), y(db)), QPointF(area.right(), y(db)))
            p.setPen(hint)
            p.drawText(QRectF(252, y(db) - 10, 40, 20), Qt.AlignRight | Qt.AlignVCenter, str(db))
        for f in (20, 30, 50, 80, 120, 200, 300):
            p.setPen(QColor("#303d4e"))
            p.drawLine(QPointF(x(f), area.top()), QPointF(x(f), area.bottom()))
            p.setPen(hint)
            p.drawText(QRectF(x(f) - 20, area.bottom() + 5, 40, 21), Qt.AlignCenter, str(f))
        p.setPen(mint)
        p.drawText(298, 21, "Prediction   ·   dB vs direct pair    /    Hz")
        if self.reference:
            p.setPen(gold)
            p.drawText(self.width() - 108, 21, "Reference")
        p.setClipRect(area)
        p.setBrush(Qt.NoBrush)
        for item, ink in [(self.reference, gold), (plan, mint)]:
            if item:
                path = QPainterPath()
                for i, (f, db) in enumerate(zip(FREQUENCIES, response(item))):
                    (path.lineTo if i else path.moveTo)(x(f), y(db))
                p.setPen(QPen(ink, 2))
                p.drawPath(path)
        p.end()


class PlacementTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 6)
        self.fields = {}
        self.map = Diagram()
        self.pin = button("Set reference", self.remember, "primary")
        self.clear = button("Clear", self.forget)
        self.save = button("Save…", lambda: self.file("save"))
        self.export = button("Export CSV…", lambda: self.file("csv"))
        layout.addLayout(
            row(
                label("Room planner", "heading"),
                label("Simulation only   ·   metres"),
                None,
                self.pin,
                self.clear,
                button("Open…", lambda: self.file("open")),
                self.save,
                self.export,
            )
        )
        layout.addWidget(self.map, 1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        layout.addLayout(grid)
        defaults = {f.name: f.default for f in fields(Plan)}
        groups = [
            [
                ("width", "Width"),
                ("length", "Length"),
                ("height", "Height"),
                ("reflection", "Reflection"),
            ],
            [
                ("left", "Left gap"),
                ("right", "Right gap"),
                ("front", "Front gap"),
                ("tweeter", "Tweeter Z"),
            ],
            [
                ("seat_x", "Seat X"),
                ("seat_y", "Seat Y"),
                ("ear", "Ear Z"),
                ("crossover", "LR4 · Hz"),
            ],
            [("sub_x", "Sub X"), ("sub_y", "Sub Y"), ("sub_z", "Sub Z"), ("sub_gain", "Sub · dB")],
        ]
        for n, col in enumerate(groups):
            for i, (key, title) in enumerate(col):
                grid.addWidget(label(title), i, 2 * n)
                grid.addWidget(self.field(key, defaults[key], title), i, 2 * n + 1)
        self.sub = QCheckBox("Include sub")
        self.review = button(
            "Room review…",
            self.review_plan,
            "chip",
            "Compare main speaker placements or inspect saved decay curves.",
        )
        self.invert = QCheckBox("Invert sub")
        self.align = button(
            "Optimise sub…",
            self.optimise,
            "chip",
            "Include a subwoofer to compare simulated alignments for nearby seats.",
        )
        self.sub.toggled.connect(self.refresh)
        self.invert.toggled.connect(self.refresh)
        layout.addLayout(
            row(
                self.sub,
                self.invert,
                label("Sub delay · ms"),
                self.field("delay", 0, "Sub delay in milliseconds"),
                self.align,
                self.review,
                None,
                label("X left · Y front · Z floor", wrap=True),
            )
        )
        self.info = label("", "", wrap=True)
        layout.addWidget(self.info)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Mode · Hz", "Indices (X Y Z)", "Type", "Seat coupling"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setMinimumHeight(114)
        self.table.setMaximumHeight(180)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setStyleSheet(
            "QTableWidget {background:#19202a; gridline-color:#35404f;} QHeaderView::section {background:#26313e; padding:4px;}"
        )
        layout.addWidget(self.table)
        layout.addWidget(
            label(
                "Ideal sources and one reflection per wall. The separate mode table estimates pressure overlap up to 200 Hz. Neither plot measures your room or applies EQ.",
                wrap=True,
            )
        )
        self.refresh()

    def field(self, key, value, title):
        field = QDoubleSpinBox()
        field.setRange(*LIMITS[key])
        field.setDecimals(0 if key == "crossover" else 2)
        field.setSingleStep(1 if key == "crossover" else 0.5 if key == "sub_gain" else 0.05)
        if not self.demo_enabled and key in ("width", "length", "height"):
            field.setMinimum(field.minimum() - field.singleStep())
            field.setSpecialValueText(" ")
            field.setValue(field.minimum())
        else:
            field.setValue(value)
        field.setKeyboardTracking(False)
        field.setAccessibleName(title)
        field.setStyleSheet("padding:2px 6px;")
        field.valueChanged.connect(self.refresh)
        self.fields[key] = field
        return field

    def refresh(self):
        for key in ("sub_x", "sub_y", "sub_z", "sub_gain", "crossover", "delay"):
            self.fields[key].setEnabled(self.sub.isChecked())
        self.invert.setEnabled(self.sub.isChecked())
        try:
            if any(self.fields[k].value() < LIMITS[k][0] for k in ("width", "length", "height")):
                raise ValueError("Enter width, length and height or open a saved room plan.")
            plan = Plan(
                **{k: w.value() for k, w in self.fields.items()},
                sub=self.sub.isChecked(),
                invert=self.invert.isChecked(),
            )
        except ValueError as exc:
            plan = None
            self.info.setText(str(exc))
        self.map.plan = plan
        self.align.setEnabled(bool(plan and plan.sub))
        self.map.update()
        self.clear.setEnabled(self.map.reference is not None)
        for w in (self.save, self.export, self.pin):
            w.setEnabled(plan is not None)
        if not plan:
            self.table.setRowCount(0)
            return
        left, right = plan.sources[:2]
        d1, d2 = dist(left, plan.seat), dist(right, plan.seat)
        diff = abs(d1 - d2) / SPEED * 1000
        timing = (
            f"{'L' if d1 < d2 else 'R'} earlier by {diff:.2f} ms"
            if diff > 0.005
            else "Equal arrival"
        )
        self.info.setText(
            f"L / R paths   {d1:.2f} / {d2:.2f} m    ·    {timing}    ·    Front wall opposition   {first_dip(plan, left):.0f} / {first_dip(plan, right):.0f} Hz"
        )
        rows = modes(plan)
        self.table.setRowCount(len(rows))
        self.table.setUpdatesEnabled(False)
        for index, (hz, axes, weight) in enumerate(rows):
            kind = ("Axial", "Tangential", "Oblique")[2 - axes.count(0)]
            for j, value in enumerate(
                (f"{hz:.1f}", "   ".join(map(str, axes)), kind, f"{weight:.0%}")
            ):
                item = self.table.item(index, j)
                if not item:
                    item = QTableWidgetItem()
                    self.table.setItem(index, j, item)
                item.setText(value)
        self.table.setUpdatesEnabled(True)

    def review_plan(self):
        from .roomreviewui import RoomReview

        dialog = RoomReview(self, self.map.plan, self.demo_enabled)
        if dialog.exec() and dialog.choice is not None:
            self.map.reference = self.map.plan
            self.set_plan(dialog.choice)
        dialog.deleteLater()

    def optimise(self):
        from .alignmentui import AlignmentDialog

        dialog = AlignmentDialog(self.map.plan, self)
        if dialog.exec():
            self.map.reference = self.map.plan
            self.set_plan(dialog.choice)
        dialog.deleteLater()

    def remember(self):
        self.map.reference = self.map.plan
        self.refresh()

    def forget(self):
        self.map.reference = None
        self.refresh()

    def set_plan(self, plan):
        for k, v in asdict(plan).items():
            w = self.fields[k] if k in self.fields else getattr(self, k)
            with QSignalBlocker(w):
                (w.setChecked if type(v) is bool else w.setValue)(v)
        self.refresh()

    def file(self, action):
        choose = QFileDialog.getOpenFileName if action == "open" else QFileDialog.getSaveFileName
        ext = "csv" if action == "csv" else "json"
        path, _ = choose(
            self,
            "Room placement",
            "" if action == "open" else "placement." + ext,
            f"Placement (*.{ext})",
        )
        if not path:
            return
        try:
            if action == "open":
                self.set_plan(load_plan(path))
            elif action == "save":
                save_plan(path, self.map.plan)
            else:
                with open(path, "w", encoding="utf-8", newline="") as out:
                    csv.writer(out).writerows(csv_rows(self.map.plan, self.map.reference))
        except (ValueError, OSError) as exc:
            self.info.setText(str(exc))
