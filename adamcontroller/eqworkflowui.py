"""Guided, file-only EQ analysis. Modal views keep the current fit stable."""

from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import QDialog, QFileDialog, QHeaderView, QSizePolicy, QVBoxLayout

from . import eqworkflow, multieq, reviewui
from .art import GOLD, MINT
from .desktopcontrols import ChoiceBox
from .diagnostics import STYLE
from .dialogs import button, label, row
from .meter import microphone_curve
from .project import Settings, check_size
from .response import ORIENTATIONS, corrected_copy
from .studioui import _Read


def _table(name, headers):
    table = reviewui.table(headers)
    table.setAccessibleName(name)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.setWordWrap(False)
    return table


class _FileDialog(QDialog):
    """Read a bounded file off the GUI thread and ignore results after close."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title + "  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        reviewui.fit_dialog(self, 855, 510)
        self.body = QVBoxLayout(self)
        self.body.addWidget(label(title, "heading", wrap=True))
        self.note = label("", wrap=True)
        self.job = None
        self.finished.connect(self._cancel)

    def _cancel(self):
        self.job = None

    def read(self, path):
        if self.job:
            return
        path = Path(path)
        kind = "project" if path.suffix.lower() == ".adamproj" else "response"
        self.job = _Read(path, kind)
        self.job.events.complete.connect(self._loaded, Qt.QueuedConnection)
        self.note.setText("Checking file…")
        self.setEnabled(False)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, object)
    def _loaded(self, job, data):
        if self.job is not job:
            return
        self.job = None
        self.setEnabled(True)
        if isinstance(data, str):
            self.note.setText(data[:220])
            return
        self.display(data[0] if job.kind == "project" else data)


class GuideDialog(_FileDialog):
    """Review screened positions before copying them into the open project."""

    def __init__(self, studio):
        super().__init__(studio, "Guided EQ")
        self.studio = studio
        self.demo_enabled = False  # Preview the selected rows only.
        self.project = button("Current project", self.use_project)
        self.project.setEnabled(bool(studio.curves))
        self.open = button("Open session…", self.choose)
        self.example = button("Example", self.simulate)
        self.example.setVisible(studio.demo_enabled)
        self.body.addLayout(
            row(label("1  Source", wrap=True), None, self.project, self.open, self.example)
        )
        self.source = ChoiceBox("Speaker and voicing group")
        self.source.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.source.setMinimumContentsLength(12)
        self.source.currentIndexChanged.connect(lambda _: self.select())
        self.body.addLayout(row(label("2  Review positions", wrap=True), self.source))
        self.grid = _table("Evidence for shared EQ", ["Use", "Position", "Clear takes", "Review"])
        self.body.addWidget(self.grid, 1)
        self.summary = reviewui.summary()
        self.body.addWidget(self.summary)
        self.sign = ChoiceBox("Mic file convention")
        self.sign.addItems(("Subtract", "Add"))
        self.sign.setToolTip("Subtract a measured mic response or add correction values.")
        self.angle = ChoiceBox("Mic orientation")
        self.angle.addItems(ORIENTATIONS)
        self.correct = button("Mic file…", self.apply)
        self.undo = button("Undo", lambda: self.select(keep_mic=True))
        self.undo.setToolTip("Return to this group's original curves.")
        self.body.addLayout(
            row(
                label("3  Optional mic file", wrap=True),
                self.sign,
                self.angle,
                self.correct,
                self.undo,
            )
        )
        self.preview = button("Preview EQ…", self.review, "primary")
        self.copy = button("Add to project", self.accept)
        self.body.addWidget(self.note)
        self.body.addLayout(
            row(
                label("4  Use included rows", wrap=True),
                None,
                self.preview,
                self.copy,
                button("Close", self.reject),
            )
        )
        self.use_project()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open room evidence",
            "",
            "Room session or report (*.adamroom *.json *.csv)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            self.read(path)

    def use_project(self):
        self.display(self.studio.curves, current=True)

    def simulate(self):
        if self.studio.demo_enabled:
            self.display(
                [replace(c, clear_takes=2) for c in multieq.example(five=True)], example=True
            )

    def display(self, curves, *, current=False, example=False):
        self.current = current
        self.example_group = example
        self.groups = eqworkflow.evidence_groups(curves)
        self.source.blockSignals(True)
        self.source.clear()
        selected = 0
        for i, group in enumerate(self.groups):
            c = group[0].curve
            kind = "Simulation" if c.simulated else "Imported"
            self.source.addItem(
                f"{kind} · {c.side or 'No side'} · {c.tag or 'Untagged'} · {c.mic_description}"
            )
            if current and any(
                item.curve is curves[self.studio.source.currentIndex()] for item in group
            ):
                selected = i
        if self.groups:
            self.source.setCurrentIndex(selected)
        self.source.setEnabled(bool(self.groups))
        self.source.blockSignals(False)
        self.select()

    def select(self, *, keep_mic=False):
        index = self.source.currentIndex()
        group = self.groups[index] if index >= 0 else ()
        self.selection = tuple(r.curve for r in group if r.included)
        if group and group[0].curve.mic:
            mic = group[0].curve.mic
            self.sign.setCurrentIndex(0 if mic.sign == "subtract" else 1)
            self.angle.setCurrentText(mic.orientation)
        elif not keep_mic:
            # Only Undo retries the same group. New evidence has no known orientation.
            self.sign.setCurrentIndex(0)
            self.angle.setCurrentText("Unknown")
        self._populate(group)
        self._refresh(False)

    def _populate(self, group):
        reviewui.populate(
            self.grid,
            [
                ("Include" if r.included else "Skip", r.curve.position or "—", r.clear, r.reason)
                for r in group
            ],
            {"Include": MINT, "Skip": GOLD},
        )
        for i, r in enumerate(group):
            if r.curve.total_takes:
                self.grid.item(i, 2).setToolTip(
                    f"{r.clear} clear out of {r.curve.total_takes} recorded."
                )
            for j, field in ((1, r.curve.position), (3, r.reason)):
                self.grid.item(i, j).setToolTip(f"<span>{escape(field)}</span>")
        if group:
            self.grid.setCurrentCell(0, 0)

    def _refresh(self, corrected):
        n = len(self.selection)
        count = self.grid.rowCount()
        self.preview.setEnabled(n >= 2)
        self.copy.setEnabled(n > 0 and (not self.current or corrected))
        self.undo.setEnabled(corrected)
        for field in (self.correct, self.sign, self.angle):
            field.setEnabled(n > 0 and not self.selection[0].corrected)
        detail = self.selection[0].mic_description if n else "No eligible positions"
        self.summary.setText(f"{n} of {count} included · {detail}")
        if not count:
            text = "Open a full .adamroom session to keep repeat evidence. Reports omit counts."
        elif n < 2:
            text = "Need two distinct clean positions for this side, voicing and mic correction."
        elif n < 3 or n > 12:
            text = "Preview available. Use 3–12 clean positions for a joint recommendation."
        else:
            text = (
                "Choose Preview EQ, then Validate EQ to compare both profiles. No speaker changes."
            )
        self.note.setText(text)

    def apply(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select microphone calibration",
            "",
            "Mic files (*.txt *.cal *.csv *.tsv *.dat)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        subtract = self.sign.currentIndex() == 0
        try:
            mic = microphone_curve(path, response=subtract)
            copies = tuple(
                corrected_copy(
                    c,
                    mic,
                    sign="subtract" if subtract else "add",
                    orientation=self.angle.currentText(),
                )
                for c in self.selection
            )
        except (OSError, ValueError) as exc:
            self.note.setText(str(exc)[:220])
            return
        self.selection = copies
        # Refresh the advice for the corrected positions while preserving skipped rows.
        updated = iter(eqworkflow.evidence_groups(copies)[0])
        group = self.groups[self.source.currentIndex()]
        self._populate([next(updated) if r.included else r for r in group])
        self._refresh(True)
        self.note.setText(
            f"Corrected copies only · {mic[0][0]:g}–{mic[0][-1]:g} Hz. "
            + (
                "Check orientation and microphone placement."
                if copies[0].mic_known
                else "Unknown orientation prevents a recommendation."
            )
        )

    def review(self):
        from .multiequi import MultiEQDialog

        settings = self.studio.settings() if self.studio.curves else Settings()
        view = MultiEQDialog(
            self,
            self.selection,
            replace(settings, source=0, after=1),
            self.studio.custom,
            example_follow_up=self.example_group and not self.selection[0].corrected,
        )
        try:
            view.exec()
        finally:
            view.deleteLater()

    def accept(self):
        if not self.copy.isEnabled():
            return
        try:
            check_size([*self.studio.curves, *self.selection], self.studio.custom)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        super().accept()


class FollowUpDialog(_FileDialog):
    def __init__(self, parent, plan, *, example=False):
        super().__init__(parent, "Check an independent follow-up")
        self.plan = plan
        self.example = button("Example follow-up", self.simulate)
        self.example.setVisible(example)
        self.allow_example = example
        self.open = button("Open follow-up…", self.choose, "primary")
        source = "Simulation" if plan.simulated else "Imported"
        hz = plan.average.hz
        self.body.addLayout(
            row(
                label(
                    f"{source} · {plan.side} · {plan.profile} · {plan.target} · {hz[0]:g}–{hz[-1]:g} Hz",
                    wrap=True,
                ),
                None,
                self.example,
                self.open,
            )
        )
        self.body.addWidget(
            label(
                "Keep the same microphone, position, input gain, routing and voicing. "
                "This check keeps the original cuts, target and level reference. No EQ is applied.",
                wrap=True,
            )
        )
        self.summary = reviewui.summary()
        self.body.addWidget(self.summary)
        self.grid = _table(
            "Error relative to target in dB",
            ["Result", "#", "Position", "Before", "Predicted", "Follow-up", "Benefit", "Residual"],
        )
        self.body.addWidget(self.grid, 1)
        self.body.addWidget(
            label(
                "All levels in dB. Benefit is the drop in RMS error. Residual is the RMS difference "
                "between follow-up and prediction. Only matched rows contribute to the mean.",
                wrap=True,
            )
        )
        self.json = button("Export JSON…", lambda: self.export("json"))
        self.csv = button("Export CSV…", lambda: self.export("csv"))
        self.body.addWidget(self.note)
        self.body.addLayout(row(None, self.json, self.csv, button("Close", self.reject)))
        self.clear()

    def clear(self):
        self.result = None
        self.grid.setRowCount(0)
        self.summary.setText("Open separate measurements to compare with this preview.")
        self.note.setText("Use a new room session, report or EQ project.")
        self.json.setEnabled(False)
        self.csv.setEnabled(False)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open follow-up",
            "",
            "Room or project (*.adamroom *.adamproj *.csv *.json)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            self.clear()
            self.read(path)

    def simulate(self):
        if self.allow_example:
            self.display(eqworkflow.example_follow_up())

    def display(self, curves):
        self.clear()
        self.result = eqworkflow.verify(self.plan, curves)
        self.summary.setText(self.result.summary)
        reviewui.populate(
            self.grid,
            [
                (
                    r.status,
                    i,
                    r.position,
                    f"{r.before:.3f}",
                    f"{r.predicted:.3f}",
                    "—" if r.follow_up is None else f"{r.follow_up:.3f}",
                    "—" if r.benefit is None else f"{r.benefit:+.3f}",
                    "—" if r.residual is None else f"{r.residual:.3f}",
                )
                for i, r in enumerate(self.result.rows, 1)
            ],
            {"Worse": GOLD, "Improved": MINT},
        )
        for i, r in enumerate(self.result.rows):
            self.grid.item(i, 2).setToolTip(f"<span>{escape(r.position)}</span>")
        self.grid.setCurrentCell(0, 0)
        self.note.setText("Exports use row numbers. Check independence and repeatability yourself.")
        self.json.setEnabled(True)
        self.csv.setEnabled(True)

    def export(self, extension):
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export follow-up",
            f"eq-follow-up.{extension}",
            f"{extension.upper()} (*.{extension})",
            options=QFileDialog.DontConfirmOverwrite | QFileDialog.DontUseNativeDialog,
        )
        if path:
            try:
                self.result.save(path, extension)
                self.note.setText("Saved the comparison with anonymous row numbers.")
            except ValueError as exc:
                self.note.setText(str(exc))
