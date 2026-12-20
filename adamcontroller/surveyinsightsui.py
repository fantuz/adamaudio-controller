"""Read-only survey retake guidance and listening-area comparison."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QAbstractItemView, QFileDialog, QHeaderView, QVBoxLayout, QWidget

from . import surveyinsights as insights
from .dialogs import button, label, row
from .reviewui import populate, summary, table
from .selectorwindow import ChoiceButton
from .surveyinsights import db


def _grid(name, headings, height):
    grid = table(headings)
    grid.setAccessibleName(name)
    grid.setMinimumHeight(height)
    grid.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    head = grid.horizontalHeader()
    head.setSectionResizeMode(QHeaderView.ResizeToContents)
    head.setStretchLastSection(True)
    head.setStyleSheet("QHeaderView {background:#26313e; color:#c1ccdb;}")
    grid.setStyleSheet(
        grid.styleSheet()
        + """
        QScrollBar {background:#171d26;}
        QScrollBar:vertical {width:13px;}
        QScrollBar:horizontal {height:13px;}
        QScrollBar::handle {background:#62788d; min-height:24px; min-width:24px; border-radius:6px;}
        QScrollBar::add-line, QScrollBar::sub-line {height:0; width:0;}
        QScrollBar::add-page, QScrollBar::sub-page {background:transparent;}
    """
    )
    return grid


class Retakes(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.advice = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 5, 7, 4)
        self.title = summary()
        layout.addWidget(self.title)
        layout.addWidget(
            label(
                "Choose a row to review the next step. Selecting a target only updates Capture. "
                "It never starts a test or removes takes.",
                wrap=True,
            )
        )
        self.grid = _grid(
            "Retake recommendations",
            ("Reason", "Stage", "Side", "Mode", "Position"),
            168,
        )
        self.grid.currentCellChanged.connect(self.inspect)
        layout.addWidget(self.grid, 1)
        self.setup = label("", "kicker", wrap=True)
        self.action = label("", "", wrap=True)
        layout.addWidget(self.setup)
        layout.addWidget(self.action)
        self.go = button("Select target", self.select)
        self.hint = label(
            "Save the original first. For failed or mismatched takes use New and repeat Check.",
            wrap=True,
        )
        controls = row(self.go, self.hint)
        controls.setStretch(1, 1)
        layout.addLayout(controls)
        self.empty_space = QWidget()
        layout.addWidget(self.empty_space, 1)

    def update_rows(self, advice, has_data):
        self.advice = advice
        title = "No retakes flagged" if has_data else "Start with Check"
        if advice:
            title = "1 recommendation" if len(advice) == 1 else f"{len(advice)} recommendations"
        self.title.setText(title)
        with QSignalBlocker(self.grid):
            populate(
                self.grid,
                [
                    (
                        item.reason,
                        *((item.task or {}).get(k, "—") for k in ("stage", "side", "mode", "zone")),
                    )
                    for item in advice
                ],
            )
            if advice:
                self.grid.setCurrentCell(0, 0)
                self.grid.scrollToTop()
        self.grid.setVisible(bool(advice))
        self.empty_space.setVisible(not advice)
        for item in (self.go, self.setup, self.hint):
            item.setVisible(bool(advice))
        self.inspect()

    def inspect(self):
        index = self.grid.currentRow()
        if index < 0:
            self.setup.clear()
            self.action.setText("Use Next missing on Capture for new positions and channels.")
            self.go.setText("Select target")
            self.go.setEnabled(False)
            return
        item = self.advice[index]
        self.setup.setText(item.setup)
        self.action.setText(item.action)
        self.go.setText("Select target" if item.task else "Open Readiness")
        self.go.setEnabled(True)

    def select(self):
        index = self.grid.currentRow()
        if index >= 0:
            self.dialog.select_retake(self.advice[index])


class ListeningArea(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.reports = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 5, 7, 4)
        self.group = ChoiceButton(
            "Listening area",
            "Choose a side, source, sample rate and voice processing setting.",
            "Show setup",
        )
        self.group.currentIndexChanged.connect(self.refresh)
        self.export = button("Export area…", self.save)
        self.export.setToolTip("Export all Guided setups to a new printable HTML or CSV file.")
        layout.addLayout(row(label("Listening area", "heading"), None, self.export))
        self.group.setStyleSheet("font-size:12px;")
        layout.addWidget(self.group)
        self.headline = summary()
        layout.addWidget(self.headline)
        layout.addWidget(
            label(
                "Five-position range in dB · Smaller means more even levels. Select a band to see "
                "relative levels and possible peaks or dips. No corrections are applied.",
                wrap=True,
            )
        )
        self.grid = _grid(
            "Listening area by band",
            ("Confidence", "Hz", "Paired", "Before", "After", "Change", "Possible shape"),
            161,
        )
        self.grid.currentCellChanged.connect(self.inspect)
        layout.addWidget(self.grid, 2)
        self.detail = label("", wrap=True)
        layout.addWidget(self.detail)
        self.levels = _grid(
            "Relative levels by position", ("Position", "Before dB", "After dB"), 133
        )
        layout.addWidget(self.levels, 1)

    def update_rows(self, reports):
        self.reports = reports
        old = self.group.currentData()
        choices = [(insights.setup_name(r["profile"], compact=True), r["profile"]) for r in reports]
        with QSignalBlocker(self.group):
            self.group.reset_choices(choices or [("No Guided takes", None)])
            for i, (_, profile) in enumerate(choices):
                if profile == old:
                    self.group.setCurrentIndex(i)
        self.group.setEnabled(len(reports) > 1)
        self.export.setEnabled(bool(reports))
        self.refresh()

    def refresh(self):
        self.grid.setVisible(bool(self.reports))
        self.levels.setVisible(bool(self.reports))
        if not self.reports:
            self.headline.setText("Record Guided takes at the seat and four nearby positions.")
            self.detail.setText("Use Before and After with matching settings on each side.")
            self.grid.setRowCount(0)
            self.levels.setRowCount(0)
            return
        report = self.reports[self.group.currentIndex()]
        self.headline.setText(insights.overview(report))
        with QSignalBlocker(self.grid):
            index = max(0, self.grid.currentRow())
            populate(
                self.grid,
                [
                    (
                        b["confidence"],
                        f"{b['hz']:g}",
                        f"{b['count']}/5",
                        db(b["before"]),
                        db(b["after"]),
                        db(b["change"]),
                        " · ".join(b["flags"]) or "—",
                    )
                    for b in report["bands"]
                ],
                {"Withheld": "#ffb395", "Indicative": "#f8c76f", "Repeatable": "#79ebc8"},
            )
            self.grid.setCurrentCell(index, 0)
        self.inspect()

    def inspect(self):
        index = self.grid.currentRow()
        if index < 0 or not self.reports:
            return
        band = self.reports[self.group.currentIndex()]["bands"][index]
        note = band["note"]
        if band["confidence"] == "Withheld":
            note += " Raw levels below are for diagnosis only."
        self.detail.setText(f"{band['hz']:g} Hz  ·  " + note)
        populate(
            self.levels,
            [
                (zone, db(data["before"]), db(data["after"]))
                for zone, data in band["positions"].items()
            ],
        )

    def save(self):
        path, kind = QFileDialog.getSaveFileName(
            self, "Export all Guided setups", "listening-area.html", "HTML (*.html);;CSV (*.csv)"
        )
        if not path:
            return
        if kind == "CSV (*.csv)" and path.lower().endswith(".html"):
            path = path[:-5] + ".csv"
        try:
            insights.save_area(path, self.dialog.rows, changed=self.dialog.conditions_changed)
            self.dialog.notice("Listening area exported. All Guided setups included.")
        except ValueError as exc:
            self.dialog.notice(str(exc))
