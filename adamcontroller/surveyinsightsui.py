"""Read-only survey retake guidance and listening-area comparison."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHeaderView,
    QVBoxLayout,
    QWidget,
)

from . import areaheatmap, survey, surveyio
from . import surveyinsights as insights
from .areaheatmapui import Heatmap
from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, summary, table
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


class TakeHistory(QDialog):
    """Choose a later retake, undo a choice or return to a specific Capture task."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.setWindowTitle("Take history  ·  ADAM Controller")
        self.dialog = dialog
        self.rows = dialog.rows
        self.targets = {
            t["replaced_by"]: i for i, t in enumerate(self.rows, 1) if "replaced_by" in t
        }
        self.duplicates = set()
        seen = set()
        for i, take in enumerate(self.rows, 1):
            if "replaced_by" in take:
                continue
            signature = survey._signature(take)
            if signature in seen:
                self.duplicates.add(i)
            seen.add(signature)
        fit_dialog(self, 855, 555)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Take history", "heading"))
        layout.addWidget(
            label(
                "Select an original and a later clean take with matching settings. "
                "The replacement counts only once. History and warnings stay in the survey.",
                wrap=True,
            )
        )
        self.grid = _grid(
            "Capture order and use in analysis",
            ("#", "Use", "Side", "Stage", "Mode", "Position", "Peak dBFS", "SNR dB"),
            115,
        )
        populate(
            self.grid,
            [
                (
                    i,
                    self.status(i, r),
                    r["side"],
                    r["stage"],
                    r["mode"],
                    r["zone"],
                    f"{r['peak']:.1f}",
                    f"{r['snr']:.1f}",
                )
                for i, r in enumerate(self.rows, 1)
            ],
        )
        layout.addWidget(self.grid, 1)
        self.detail = label("", wrap=True)
        layout.addWidget(self.detail)
        self.choice = ChoiceButton(
            "Replacement",
            "Only later, clean and independent takes of this target qualify.",
            "Choose take",
        )
        self.apply = button("Use replacement", self.apply_choice)
        self.resume = button("Resume target", self.resume_target)
        self.hint = label("", wrap=True)
        layout.addLayout(row(self.choice, self.apply))
        layout.addWidget(self.hint)
        layout.addLayout(row(self.resume, None, button("Cancel", self.reject)))
        self.grid.currentCellChanged.connect(self.inspect)
        self.grid.setCurrentCell(0, 0)

    def status(self, i, item):
        if "replaced_by" in item:
            return f"Replaced by #{item['replaced_by']}"
        if i in self.targets:
            return f"Replaces #{self.targets[i]}"
        if i in self.duplicates:
            return "Duplicate"
        return "Flagged" if survey.blockers(item) else "Included"

    def inspect(self):
        n = self.grid.currentRow() + 1
        if not n:
            return
        r = self.rows[n - 1]
        issues = list(dict.fromkeys(r["warnings"] + survey.blockers(r)))
        self.detail.setText(f"#{n} · {insights.setup_name(survey.profile(r))}  " + " ".join(issues))
        undo = "replaced_by" in r
        options = (
            []
            if undo
            else [
                (
                    f"#{i} · SNR {self.rows[i - 1]['snr']:.1f} dB · peak {self.rows[i - 1]['peak']:.1f} dBFS",
                    i,
                )
                for i in survey.replacement_choices(self.rows, n)
            ]
        )
        self.choice.reset_choices(options or [("No replacement", None)])
        self.choice.setEnabled(len(options) > 1)
        self.choice.setVisible(not undo)
        self.apply.setEnabled(undo or bool(options) and not self.dialog.conditions_changed)
        self.apply.setText("Undo replacement" if undo else "Use replacement")
        if undo:
            hint = "Restoring the original includes both takes in the analysis."
        elif self.dialog.conditions_changed:
            hint = "Review changed monitor settings before choosing a replacement."
        elif options:
            hint = (
                "Save as a new survey to keep your choice. Verify mic gain, routing and placement."
            )
        elif n in self.targets:
            hint = "This take is already a replacement. Undo the original choice to change it."
        else:
            hint = "No eligible later take. Run a clean Check before repeating this target."
        self.hint.setText(hint)

    def available(self):
        d = self.dialog
        if (
            self.rows is not d.rows
            or d.phone.server
            or d.player.active
            or d.job
            or d.readiness.stage
        ):
            self.hint.setText("Survey changed or busy. Close and reopen Take history.")
            return False
        return True

    def apply_choice(self):
        if not self.available() or not self.apply.isEnabled():
            return
        i = self.grid.currentRow() + 1
        new = self.choice.currentData()
        if new is not None and self.dialog.conditions_changed:
            self.hint.setText("Review changed monitor settings before choosing a replacement.")
            return
        try:
            self.dialog._replace(survey.choose_replacement(self.rows, i, new), True)
        except ValueError as exc:
            self.hint.setText(str(exc))
            return
        action = f"Replaced #{i} with #{new}." if new else f"Restored #{i} to the analysis."
        self.dialog.notice(
            action + " Original takes retained. Save as a new survey to keep this choice."
        )
        self.accept()

    def resume_target(self):
        if not self.available():
            return
        r = self.rows[self.grid.currentRow()]
        task = {k: r[k] for k in ("mode", "side", "stage", "zone")}
        self.dialog.select_retake(
            insights.Advice("Resume", task, insights.setup_name(survey.profile(r)), "")
        )
        self.accept()


class Retakes(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.advice = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 5, 7, 4)
        self.title = summary()
        self.history = button("Take history…", self.open_history)
        self.example = button("Retake example", self.load_example)
        layout.addLayout(row(self.title, None, self.example, self.history))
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
            "Use Take history to review earlier attempts and choose a replacement.",
            wrap=True,
        )
        controls = row(self.go, self.hint)
        controls.setStretch(1, 1)
        layout.addLayout(controls)
        self.empty_space = QWidget()
        layout.addWidget(self.empty_space, 1)

    def open_history(self):
        if not self.dialog.rows or not self.history.isEnabled():
            return
        view = TakeHistory(self.dialog)
        try:
            view.exec()
        finally:
            view.deleteLater()

    def load_example(self):
        d = self.dialog
        if not d.demo_enabled or d.rows or d.phone.server or not self.example.isEnabled():
            return
        # Deliberately constructed derived readings. No stream, recording or player.
        ref = dict(
            surveyio.target("Check"),
            origin="Demo",
            processing="off",
            rate=48000,
            levels=[-30.0] * 24,
            spread=[0.0] * 24,
            peak=-9,
            snr=43,
            drift=0,
            step_error=0,
            warnings=[],
        )
        valid = dict(ref, mode="Guided", step_error=None)
        d._replace([ref, dict(valid, peak=0), valid], True)
        d.notice("Demo · Open Take history and replace clipped take #2 with #3.")

    def update_rows(self, advice, has_data):
        self.example.setVisible(self.dialog.demo_enabled and not has_data)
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
        self.viewer = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 5, 7, 4)
        self.group = ChoiceButton(
            "Listening area",
            "Choose a side, source, sample rate and voice processing setting.",
            "Show setup",
        )
        self.group.currentIndexChanged.connect(self.refresh)
        self.heatmap = button("Heatmap…", self.open_heatmap)
        self.export = button("Export area…", self.save)
        self.export.setToolTip("Export all Guided setups to a new printable HTML or CSV file.")
        layout.addLayout(row(label("Listening area", "heading"), None, self.export))
        self.group.setStyleSheet("font-size:12px;")
        layout.addWidget(self.group)
        self.headline = summary()
        layout.addLayout(row(self.headline, self.heatmap))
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
        if self.viewer is not None:
            # A phone upload or changed Readiness can invalidate an open comparison.
            self.viewer.reject()
        self.reports = reports
        example = self.dialog.demo_enabled and not self.dialog.rows
        self.heatmap.setText("Heatmap example…" if example else "Heatmap…")
        self.heatmap.setEnabled(bool(reports) or example)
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

    def open_heatmap(self):
        if not self.heatmap.isEnabled() or self.viewer is not None:
            return
        if self.reports:
            reports, profile, index = self.reports, self.group.currentData(), self.grid.currentRow()
        elif self.dialog.demo_enabled and not self.dialog.rows:
            reports = areaheatmap.example()
            profile, index = reports[0]["profile"], survey.BANDS.index(100)
        else:
            return
        self.viewer = Heatmap(self, reports, profile, max(0, index))
        try:
            self.viewer.exec()
        finally:
            self.viewer.deleteLater()
            self.viewer = None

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
