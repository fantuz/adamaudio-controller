"""Read-only frequency and placement explorer for one Guided measurement setup."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QCheckBox,
    QDialog,
    QHeaderView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import areaheatmap, survey
from .desktopcontrols import ChoiceBox, ScrollForm, stable_scrollbar
from .dialogs import button, label, row
from .reviewui import fit_dialog, summary, table
from .surveymap import SurveyPlot, swatch


def _signed(value):
    return f"{value:+.1f}" if abs(value) >= 0.05 else "0.0"


class Heatmap(QDialog):
    def __init__(self, parent, reports, profile, band_index):
        super().__init__(parent)
        self.setWindowTitle("Listening area heatmap  ·  ADAM Controller")
        self.reports = reports
        self.profile = profile
        _, side, source, processing, rate = profile
        self.scroll = ScrollForm(self)
        stable_scrollbar(self.scroll)
        form = self.scroll.form
        form.setContentsMargins(16, 12, 16, 12)
        form.setSpacing(8)
        self.origin = label("SIMULATED" if source == "Demo" else "MEASURED", "pill")
        form.addLayout(
            row(
                label("Frequency heatmap", "heading", wrap=True),
                self.origin,
                None,
                button("Close", self.accept),
            )
        )
        form.addWidget(
            label(
                f"Guided  ·  {source}  ·  {rate / 1000:g} kHz  ·  Voice processing {processing}",
                wrap=True,
            )
        )
        self.view = ChoiceBox("Channel or stereo difference")
        self.view.addItems(["Left", "Right", areaheatmap.STEREO])
        self.view.setCurrentText(side)
        self.reference = ChoiceBox("Reference position")
        for zone in survey.GUIDED:
            self.reference.addItem("vs " + zone, zone)
        self.stage = ChoiceBox("Measurement stage or change")
        self.stage.addItems([*survey.STAGES, "Change"])
        self.controls = row(self.view, self.reference, self.stage)
        form.addLayout(self.controls)
        self.formula = label("", wrap=True)
        form.addWidget(self.formula)

        self.panels = QBoxLayout(QBoxLayout.LeftToRight)
        self.panels.setSpacing(14)
        self.grid = table([z.removeprefix("20 cm ").capitalize() for z in survey.GUIDED])
        self.grid.setAccessibleName("Frequency in Hz by position in relative dB")
        self.grid.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.grid.setAlternatingRowColors(False)
        self.grid.setMinimumHeight(223)
        self.grid.setRowCount(len(survey.BANDS))
        self.grid.setVerticalHeaderLabels([f"{hz:g} Hz" for hz in survey.BANDS])
        header = self.grid.verticalHeader()
        header.show()
        header.setSectionResizeMode(QHeaderView.Fixed)
        header.setMinimumSectionSize(21)
        header.setDefaultSectionSize(max(21, self.grid.fontMetrics().height() + 5))
        self.grid.horizontalHeader().setMinimumSectionSize(62)
        self.grid.setStyleSheet(
            self.grid.styleSheet()
            + """
            QTableWidget::item:selected {border:2px solid #8bf3d0; background:#274249;}
            QHeaderView {background:#26313e;}
            QTableCornerButton::section {background:#26313e;border:0;}
        """
        )
        # Switching between stacked and side-by-side panels can briefly fit
        # all 24 rows. Reserve the gutter so that cells never jump sideways.
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        stable_scrollbar(self.grid)
        self.panels.addWidget(self.grid, 3)

        context = QWidget()
        layout = QVBoxLayout(context)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = summary()
        layout.addWidget(self.heading)
        self.reading = label("", "", wrap=True)
        layout.addWidget(self.reading)
        self.plot = SurveyPlot()
        self.plot.setMinimumHeight(284)
        self.plot.setAccessibleName("Selected frequency by position")
        self.plot.selected.connect(self.select_zone)
        layout.addWidget(self.plot, 1)
        self.interpolate = QCheckBox("Show interpolated 10 cm estimates")
        self.interpolate.setToolTip(
            "Illustration only. Each estimate averages the two endpoint differences in dB."
        )
        self.interpolate.toggled.connect(self.inspect)
        layout.addWidget(self.interpolate)
        self.consistency = summary()
        layout.addWidget(self.consistency)
        self.overview = label("", wrap=True)
        layout.addWidget(self.overview)
        self.note = label("", wrap=True)
        layout.addWidget(self.note)
        self.panels.addWidget(context, 2)
        form.addLayout(self.panels, 1)
        form.addWidget(
            label(
                "Blue is negative. Gold is positive. Colour saturates at ±6 dB. "
                "Only the five original positions count toward the summary.",
                wrap=True,
            )
        )
        self.grid.setCurrentCell(band_index, 0)
        self.grid.currentCellChanged.connect(self.inspect)
        for box in (self.view, self.reference, self.stage):
            box.currentIndexChanged.connect(self.refresh)
        self.refresh()
        fit_dialog(self, 960, 746)
        self.grid.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        widths = sum(x.minimumSizeHint().width() for x in (self.view, self.reference, self.stage))
        self.controls.setDirection(
            QBoxLayout.TopToBottom if self.width() < widths + 64 else QBoxLayout.LeftToRight
        )
        narrow = self.width() < max(835, self.interpolate.minimumSizeHint().width() + 510)
        self.panels.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)

    def select_zone(self, name):
        self.grid.setCurrentCell(self.grid.currentRow(), survey.GUIDED.index(name))
        self.grid.setFocus()

    def refresh(self):
        view = self.view.currentText()
        self.stereo = view == areaheatmap.STEREO
        self.reference.setEnabled(not self.stereo)
        self.reference.setVisible(not self.stereo)
        reference = self.reference.currentData()
        self.bands = areaheatmap.matrix(self.reports, self.profile, view, reference)
        pairs = [band.summary(self.stereo) for band in self.bands if band.before]
        changes = [round(b - a, 1) for a, b in pairs]
        self.overview.setText(
            f"Across {len(changes)}/{len(self.bands)} bands  ·  "
            f"{sum(c < 0 for c in changes)} lower  ·  {sum(c > 0 for c in changes)} higher"
            if changes
            else "No comparable bands"
        )
        self.phase = self.stage.currentText()
        formula = (
            "Left minus Right at the same position"
            if self.stereo
            else f"{view} level at each position minus its level at {reference}"
        )
        if self.phase == "Change":
            formula += "  ·  Change = After difference minus Before difference"
        self.formula.setText(formula + "  ·  dB")
        with QSignalBlocker(self.grid):
            for i, band in enumerate(self.bands):
                values = band.positions(self.phase)
                for j, zone in enumerate(survey.GUIDED):
                    value = values.get(zone)
                    text = "—" if zone in band.missing else "Hold"
                    if value is not None:
                        text = _signed(value)
                    item = QTableWidgetItem(text)
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setBackground(swatch(value, 0))
                    tip = f"{band.hz:g} Hz · {zone} · {band.confidence} · {band.note}"
                    item.setToolTip(tip)
                    item.setData(Qt.AccessibleDescriptionRole, tip)
                    self.grid.setItem(i, j, item)
        self.inspect()

    def inspect(self):
        index, column = self.grid.currentRow(), self.grid.currentColumn()
        if min(index, column) < 0:
            return
        band = self.bands[index]
        zone = survey.GUIDED[column]
        self.heading.setText(f"{band.hz:g} Hz  ·  {band.confidence}")
        self.note.setText(band.note)
        self.plot.focus = zone
        cells = band.positions(self.phase)
        estimates = {}
        self.interpolate.setEnabled(bool(band.before))
        if band.before and self.interpolate.isChecked():
            estimates = band.positions(self.phase, interpolate=True)
            del estimates[areaheatmap.SEAT]
        self.plot.update_cells("Guided", cells, 0, estimates=estimates)
        comparison = band.summary(self.stereo)
        if comparison is None:
            self.reading.setText(
                f"{zone}  ·  " + ("Missing" if zone in band.missing else "On hold")
            )
            self.consistency.setText("Comparison withheld")
            return
        a, b = comparison
        metric = "Largest absolute L − R" if self.stereo else "Five-position range"
        self.consistency.setText(f"{metric}  ·  {a:.2f} → {b:.2f} dB")
        self.reading.setText(
            f"{zone}  ·  {self.phase}  {cells[zone]:+.2f} dB\n"
            f"Before {band.before[column]:+.2f}  ·  After {band.after[column]:+.2f} dB"
        )
