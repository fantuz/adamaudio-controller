"""An offline zone comparison. Every colored cell comes from a labeled observation."""

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QVBoxLayout, QWidget

from . import survey
from .dialogs import button, label, row
from .reviewui import populate, table
from .selectorwindow import ChoiceButton
from .survey_signal import BANDS

_TINTS = {"Withheld": "#ffb395", "Repeatable": "#79ebc8", "Indicative": "#b9d8ff"}


def _db(value):
    return "—" if value is None else f"{value:+z.1f}"


def swatch(value, reference):
    if value is None:
        return QColor("#1b222d")
    if reference is None:
        return QColor("#313f4e")
    amount = min(1, abs(value - reference) / 6)
    end = (32, 97, 147) if value < reference else (135, 82, 20)
    return QColor(*(round(a + (b - a) * amount) for a, b in zip((49, 63, 78), end)))


class SurveyPlot(QWidget):
    """Only the labeled regions are drawn. Global walks sit outside the room quadrants."""

    selected = Signal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 215)
        self.setAccessibleName("Observed room zones in relative dB")
        self.mode = None
        self.focus = ""

    def update_cells(self, mode, cells, reference, *, estimates=None):
        self.mode, self.cells, self.reference = mode, cells, reference
        self.estimates = estimates or {}
        self.setAccessibleDescription(
            ", ".join(
                f"{zone} {_db(value)} dB"
                + (
                    f", interpolated at 10 cm {_db(self.estimates[zone])} dB"
                    if zone in self.estimates
                    else ""
                )
                for zone, value in cells.items()
                if value is not None
            )
            or "No observations for this view"
        )
        self.update()

    def _rectangles(self):
        if not self.mode:
            return {}
        if self.mode == "Guided":
            # Seat at centre, then 20 cm left/right/front/back in POSITIONS order.
            points = ((1, 1), (0, 1), (2, 1), (1, 0), (1, 2))
        elif self.mode == "Roaming":
            # The third column is a separate set of whole-route summaries.
            points = ((2, 0), (2, 1), (0, 0), (1, 0), (0, 1), (1, 1))
        else:
            points = ((0, 0),)
        cols, rows = max(x for x, y in points) + 1, max(y for x, y in points) + 1
        width = (self.width() - 12) / cols
        height = (self.height() - 54) / rows
        return {
            zone: QRectF(9 + x * width, 31 + y * height, width - 6, height - 6)
            for zone, (x, y) in zip(survey.LOCATIONS[self.mode], points)
        }

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            for name, box in self._rectangles().items():
                if box.contains(event.position()) and name in self.cells:
                    self.selected.emit(name)
                    return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor("#141a22"))

            def text(x, y, w, h, content, size=12, color="#b7c8da"):
                font = p.font()
                font.setPixelSize(size)
                font.setBold(size > 13)
                p.setFont(font)
                p.setPen(QColor(color))
                p.drawText(
                    QRectF(x, y, w, h),
                    Qt.AlignCenter,
                    p.fontMetrics().elidedText(content, Qt.ElideRight, int(w) - 4),
                )

            if not self.mode:
                text(0, 0, self.width(), self.height(), "No measured positions")
                return
            title = {
                "Guided": "Front  ·  20 cm from seat",
                "Roaming": "Front wall      |      Full routes",
                "Check": "Stationary microphone check",
            }[self.mode]
            text(0, 3, self.width(), 23, title)
            for name, box in self._rectangles().items():
                value = self.cells.get(name)
                p.setBrush(swatch(value, self.reference))
                p.setPen(
                    QPen(
                        QColor("#8bf3d0" if name == self.focus else "#344151"),
                        2 if name == self.focus else 1,
                    )
                )
                p.drawRoundedRect(box, 8, 8)
                y = box.center().y() - (9 if name in self.estimates else 0)
                caption = name.removeprefix("20 cm ").capitalize()
                text(box.x(), y - 19, box.width(), 16, caption)
                reading = _db(value) if value is not None or name not in self.cells else "Hold"
                text(
                    box.x(),
                    y - 3,
                    box.width(),
                    22,
                    reading,
                    16,
                    "#f3f6fa" if value is not None else "#9faebe",
                )
                if name in self.estimates:
                    text(
                        box.x(),
                        y + 19,
                        box.width(),
                        16,
                        f"10 cm ≈ {_db(self.estimates[name])}",
                        11,
                        "#edf2f9",
                    )
            text(
                0,
                self.height() - 25,
                self.width(),
                21,
                "dB  ·  —  no take    /    Hold  unreliable",
            )


class SurveyMap(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 5, 2, 2)
        layout.setSpacing(8)
        self.group = ChoiceButton(
            "Measurement set",
            "Each view keeps channel, source, sample rate and voice processing together.",
            "View set",
        )
        self.band = ChoiceButton(
            "Third-octave band", "Read the same band in all measured locations.", "View band"
        )
        for hz in BANDS:
            self.band.addItem(f"{hz:g} Hz", hz)
        self.band.setCurrentText("100 Hz")
        self.view = ChoiceButton(
            "Map reading",
            "Change is After minus Before. Spread shows variation along a roaming route.",
            "View map",
        )
        self.history = button("Takes", self.refresh)
        self.history.setCheckable(True)
        # Keep all three full labels reachable even with wide platform fallback fonts.
        layout.addLayout(row(self.group, None, self.history))
        self.caption = label("", wrap=True)
        layout.addLayout(row(self.band, self.view, None, self.caption))
        self.plot = SurveyPlot()
        self.plot.selected.connect(self._select)
        self.grid = table(["Zone", "Before", "After", "Change"])
        self.grid.setAccessibleName("Survey values in dB")
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.verticalHeader().hide()
        self.grid.verticalHeader().setDefaultSectionSize(30)
        self.grid.setMinimumWidth(310)
        self.grid.currentCellChanged.connect(self.inspect)
        layout.addLayout(row(self.plot, self.grid), 1)
        self.legend = label("", wrap=True)
        layout.addWidget(self.legend)
        self.detail = label("", "", wrap=True)
        self.detail.setMinimumHeight(44)
        layout.addWidget(self.detail)
        layout.addWidget(
            label(
                "Relative to the test signal. Keep mic, gain and voicing fixed. "
                "No monitor changes or absolute SPL.",
                wrap=True,
            )
        )
        self.group.currentIndexChanged.connect(self._switch)
        self.band.currentIndexChanged.connect(self.refresh)
        self.view.currentIndexChanged.connect(self.refresh)
        self.set_rows([])

    def set_rows(self, rows):
        clean = survey.validate(rows)
        report = survey.summary(clean)
        self.rows, self.report = clean, report
        profiles = list(dict.fromkeys(survey.profile(r) for r in clean))
        choices = []
        for key in profiles:
            mode, side, source, proc, rate = key
            choices.append((f"{mode} · {side} · {source} · {rate / 1000:g} kHz · {proc}", key))
        with QSignalBlocker(self.group):
            self.group.reset_choices(choices or [("No takes", None)])
            if clean:
                self.group.setCurrentIndex(profiles.index(survey.profile(clean[-1])))
        self.group.setEnabled(len(choices) > 1)
        self.history.setEnabled(bool(clean))
        if not clean:
            self.history.setChecked(False)
        self.band.setEnabled(bool(clean))
        self._switch()

    def _switch(self):
        key = self.group.currentData()
        self.active = [(i, r) for i, r in enumerate(self.rows, 1) if survey.profile(r) == key]
        self.locations = {
            p["zone"]: p for p in self.report["locations"] if survey.profile(p) == key
        }
        choices = [(s, (s.lower(), "level_db")) for s in survey.STAGES]
        choices.append(("Change", (None, "change_db")))
        if key and key[0] == "Roaming":
            choices.extend((f"{s} spread", (s.lower(), "spread_db")) for s in survey.STAGES)
        with QSignalBlocker(self.view):
            self.view.reset_choices(choices)
            if self.active:
                self.view.setCurrentText(self.active[-1][1]["stage"])
        self.refresh()

    def _select(self, name):
        if name in self.zones:
            self.grid.setCurrentCell(self.zones.index(name), 0)

    def refresh(self):
        key = self.group.currentData()
        history = self.history.isChecked()
        self.plot.setVisible(not history)
        self.view.setEnabled(bool(key) and not history)
        self.history.setText("Map" if history else "Takes")
        index = self.band.currentIndex()
        self.zones = []
        if not key:
            self.caption.setText("Record a microphone check or open a saved survey.")
            self.legend.clear()
            self.detail.clear()
            with QSignalBlocker(self.grid):
                self.grid.setRowCount(0)
            self.plot.update_cells(None, {}, 0)
            self.grid.hide()
            return
        mode, _, _, proc, _ = key
        self.caption.setText(f"{survey.take_count(len(self.active))} · Voice processing {proc}")
        self.grid.show()
        if history:
            headers = (
                "#",
                "Stage",
                "Zone",
                "Level",
                "Spread",
                "SNR",
                "Peak",
                "Drift",
                "Step error",
            )
            data = [
                (
                    str(i),
                    r["stage"],
                    r["zone"],
                    _db(r["levels"][index]),
                    f"{r['spread'][index]:.1f}" if mode == "Roaming" else "—",
                    f"{r['snr']:.1f}",
                    f"{r['peak']:.1f}",
                    f"{r['drift']:z.0f}",
                    _db(r["step_error"]),
                )
                for i, r in self.active
            ]
            self.legend.setText(
                "Peak in dBFS · Drift in ppm · Other values in dB. "
                "Spread is the 90th to 10th percentile gap along the route."
            )
        else:
            headers = ("Zone", "Before", "After", "Change")
            self.zones = [name for name in survey.LOCATIONS[mode] if name in self.locations]
            data = self._map(mode, index)
        selected = self.grid.currentRow()
        with QSignalBlocker(self.grid):
            head = self.grid.horizontalHeader()
            head.setStretchLastSection(False)
            self.grid.setColumnCount(len(headers))
            self.grid.setHorizontalHeaderLabels(headers)
            head.setSectionResizeMode(QHeaderView.ResizeToContents)
            head.setStretchLastSection(True)
            populate(self.grid, data)
            self.grid.setCurrentCell(min(max(0, selected), len(data) - 1), 0)
        self.inspect()

    def _map(self, mode, index):
        stage, metric = self.view.currentData()
        anchor = survey.REFERENCE.get(mode)
        values = {}
        data = []
        for name in self.zones:
            band = self.locations[name]["bands"][index]
            a, b = band["before"] or {}, band["after"] or {}
            data.append(
                (name, _db(a.get("level_db")), _db(b.get("level_db")), _db(band["change_db"]))
            )
            if stage and not band[stage]:
                continue
            if stage is None and not (a and b):
                continue
            value = band[stage][metric] if stage else band[metric]
            withheld = band["confidence"] == "Withheld"
            if metric == "level_db" and values.get(anchor) is not None:
                withheld |= band[stage].get("offset_confidence") == "Withheld"
            values[name] = None if withheld else value
        reference = values.get(anchor) if metric == "level_db" else 0
        if not any(value is not None for value in values.values()):
            text = (
                "No comparable observations in this view. Check the stage and recording settings."
            )
        elif metric == "spread_db":
            text = "Gold shows greater variation. Spread is the widest 90th to 10th percentile gap in dB."
        elif not stage:
            text = (
                "Change = After minus Before. Blue is lower, gold higher. Table shows relative dB."
            )
        elif not anchor:
            text = "Stationary check in relative dB. Open Takes to inspect the gain step."
        elif reference is None:
            text = f"No usable {anchor} reference in this stage. Levels in relative dB. Offsets withheld."
        else:
            text = f"Blue below {anchor} ({reference:+.1f} dB), gold above."
        self.map_legend = text
        self.legend.setText(self.map_legend)
        self.plot.update_cells(mode, values, reference)
        return data

    def inspect(self):
        i = self.grid.currentRow()
        if i < 0:
            return
        if self.history.isChecked():
            n, r = self.active[i]
            flags = list(dict.fromkeys(r["warnings"] + survey.blockers(r)))
            replaced = f"Replaced by take {r['replaced_by']} · " if "replaced_by" in r else ""
            self.detail.setText(
                f"Take {n} · " + replaced + (" ".join(flags) or "No signal warnings.")
            )
            self.detail.setStyleSheet("color:#edf2f9")
            return
        zone = self.zones[i]
        self.plot.focus = zone
        self.plot.update()
        place = self.locations[zone]
        band = place["bands"][self.band.currentIndex()]
        status = band["confidence"]
        stage, metric = self.view.currentData()
        message = self.map_legend
        if metric == "level_db" and band[stage] and self.plot.reference is not None:
            observation = band[stage]
            if observation.get("offset_confidence") == "Withheld":
                message += "  ·  Offset withheld. Check for warnings or copied takes."
            elif "offset_db" in observation:
                message += (
                    f"  ·  {zone} {_db(observation['offset_db'])} dB vs {place['reference']}"
                    f" ({observation['offset_confidence']})"
                )
        self.legend.setText(message)
        parts = [status, zone]
        for stage in ("before", "after"):
            if place[stage]:
                parts.append(
                    f"{stage.title()} ×{place[stage]['distinct']} · "
                    f"{band[stage]['span_db']:.1f} dB span"
                )
        self.detail.setStyleSheet("color:" + _TINTS[status])
        self.detail.setText("   ·   ".join(parts) + "\n" + band["note"])
