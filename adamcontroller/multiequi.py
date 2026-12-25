"""Offline shared EQ comparison for project measurements and silent examples."""

from html import escape

from PySide6.QtCore import QIODevice, QSaveFile, QSize, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHeaderView,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
)

from . import eqvalidation, reviewui
from .art import GOLD, MINT
from .desktopcontrols import ChoiceBox
from .diagnostics import STYLE, fill, table
from .dialogs import button, label, row
from .multieq import CONSERVATIVE, STANDARD, example, groups, optimize
from .project import Settings
from .studioplot import LILAC, ResponsePlot


def _legend(text, color):
    title = label("● " + text)
    title.setStyleSheet("color:" + color)
    return title


class ValidationDialog(QDialog):
    """Show each prediction next to the competing strategy on the same position."""

    def __init__(self, parent, group, settings, custom):
        super().__init__(parent)
        self.setWindowTitle("EQ validation  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        reviewui.fit_dialog(self, 900, 570)
        layout = QVBoxLayout(self)
        self.advice = label("EQ validation", "heading", wrap=True)
        layout.addWidget(self.advice)
        self.status = label("Testing each position in turn…", wrap=True)
        layout.addWidget(self.status)
        self.reason = label("Testing each profile. No EQ is applied.", wrap=True)
        layout.addWidget(self.reason)
        self.summary = reviewui.summary()
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.positions = reviewui.table(
            ["Result", "Held out", "Profile", "Before dB", "Predicted dB", "Benefit dB"]
        )
        self.bands = reviewui.table(["Hz", "Profile", "Improved", "Worse", "Mean benefit dB"])
        self.decision = reviewui.table(
            ["Profile", "Held-out mean", "Held-out min", "Preview min", "Meets floor"]
        )
        for grid, name in (
            (self.positions, "Positions"),
            (self.bands, "Frequency consistency"),
            (self.decision, "Why this choice?"),
        ):
            grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
            grid.horizontalHeader().setStretchLastSection(True)
            grid.setAccessibleName(name)
            self.tabs.addTab(grid, name)
        layout.addWidget(self.tabs, 1)
        self.detail = label("", wrap=True)
        layout.addWidget(self.detail)
        self.save = button("Printable report…", self.export)
        self.save.setEnabled(False)
        self.note = label("Close to cancel.", wrap=True)
        controls = row(self.note, self.save, button("Close", self.reject))
        controls.setStretch(0, 1)
        layout.addLayout(controls)
        self.result = None
        self.steps = eqvalidation.assessment_steps(group, settings, custom)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.finished.connect(self.cancel)
        self.positions.currentCellChanged.connect(self.inspect)
        self.tabs.currentChanged.connect(self.inspect)
        self.timer.start(1)

    def cancel(self):
        self.timer.stop()
        self.steps.close()

    def advance(self):
        try:
            progress = next(self.steps)
        except (ValueError, ArithmeticError) as exc:
            self.cancel()
            self.status.setText(str(exc))
            self.note.clear()
            return
        if isinstance(progress, str):
            self.status.setText(progress)
            return
        self.cancel()
        self.result = progress
        heading = progress.heading
        if len(progress.tag) > 28:
            heading = heading.replace(progress.tag, progress.tag[:27] + "…", 1)
        self.status.setText(heading)
        self.status.setToolTip(f"<span>{escape(progress.heading)}</span>")
        self.advice.setText(progress.recommendation.title)
        self.reason.setText(progress.recommendation.reason + " Prediction only. No EQ is applied.")
        reviewui.populate(
            self.decision,
            [
                (
                    s.profile,
                    f"{s.mean_benefit:+.3f} dB",
                    f"{s.worst_benefit:+.3f} dB",
                    f"{s.preview_worst:+.3f} dB",
                    "Yes" if s.meets_floor else "No",
                )
                for s in progress.strategies
            ],
        )
        self.summary.setText("\n".join(s.summary for s in progress.strategies))
        if any(s.confidence == "Conflict" for s in progress.strategies):
            self.summary.setStyleSheet("font-weight:600; color:" + GOLD)
        self.tests = [
            (s.profile, p)
            for pair in zip(*(s.predictions for s in progress.strategies))
            for s, p in zip(progress.strategies, pair)
        ]
        reviewui.populate(
            self.positions,
            [
                (
                    p.outcome,
                    p.position,
                    profile,
                    f"{p.before:.3f}",
                    f"{p.predicted:.3f}",
                    f"{p.benefit:+.3f}",
                )
                for profile, p in self.tests
            ],
            {"Worse": GOLD, "Improved": MINT},
        )
        reviewui.populate(
            self.bands,
            [
                (f"{b.low:.1f}–{b.high:.1f}", s.profile, b.improved, b.worse, f"{b.mean:+.3f}")
                for pair in zip(*(s.bands for s in progress.strategies))
                for s, b in zip(progress.strategies, pair)
            ],
        )
        for i, (_, prediction) in enumerate(self.tests):
            self.positions.item(i, 1).setToolTip(f"<span>{escape(prediction.position)}</span>")
        self.positions.setCurrentCell(0, 0)
        self.save.setEnabled(True)
        self.note.setText(
            " ".join(progress.warnings) or "Verify predictions with independent measurements."
        )
        self.inspect()

    def inspect(self):
        if not self.result:
            return
        if self.tabs.currentWidget() is self.decision:
            self.detail.setText(eqvalidation.RULE)
        elif self.tabs.currentWidget() is self.bands:
            self.detail.setText(
                "Each band counts held-out positions with lower or higher RMS error. Unchanged positions count toward neither."
            )
        elif self.positions.currentRow() >= 0:
            _, p = self.tests[self.positions.currentRow()]
            self.detail.setText(
                "Benefit is the drop in predicted RMS error. Cuts fitted without this position · "
                + eqvalidation.cuts_text(p)
            )

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export EQ validation",
            "eq-validation.html",
            "HTML (*.html)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            eqvalidation.save(path, self.result)
            self.note.setText(
                "Saved both profiles. Review position names and voicing before sharing."
            )
        except ValueError as exc:
            self.note.setText(str(exc))


class MultiEQDialog(QDialog):
    """A read-only view. Only the explicit report export writes a local file."""

    def __init__(self, parent, curves, settings, custom=None, *, example_follow_up=False):
        super().__init__(parent)
        self.setWindowTitle("Multi-position EQ  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        space = self.screen().availableGeometry().size() - QSize(32, 48)
        self.resize(QSize(990, 625).boundedTo(space))
        self.settings, self.custom = settings, custom
        self.example_follow_up = example_follow_up
        self.total = len(curves)
        self.sets = groups(curves)
        self.examples = len(self.sets)
        self.result = None

        self.badge = label("", "pill")
        self.source = ChoiceBox("Position group")
        self.source.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.source.setMinimumContentsLength(16)
        for index, group in enumerate(self.sets):
            c = group[0]
            origin = "Demo" if c.simulated else "Project"
            mic = c.mic_description
            self.source.addItem(
                f"{origin} · {c.side} · {c.tag or 'Untagged'} · {mic} · {len(group)} curves"
            )
            if curves[settings.source] in group:
                self.source.setCurrentIndex(index)
        if getattr(parent, "demo_enabled", True):
            self.sets.extend((example(), example(conflict=True)))
            self.source.addItems(("Example · Shared peaks", "Example · Conflicting positions"))
            self.sets.extend((example(five=True), example(True, five=True)))
            self.source.addItems(("Five positions · Shared peaks", "Five positions · Conflict"))
        self.profile = ChoiceBox("EQ profile")
        self.profile.addItems((CONSERVATIVE, STANDARD))
        self.profile.setToolTip(
            "Conservative requires improvement at every position. "
            "Standard can trade a local loss for improvement across a majority."
        )
        self.context = label("", wrap=True)
        self.summary = label("", "metric", wrap=True)

        self.grid = table(["Position", "Before", "Predicted", "Benefit"], [0, 63, 81, 71])
        self.grid.setMinimumWidth(329)
        self.grid.setAccessibleName("RMS error in dB by position, largest benefit first")
        self.grid.currentCellChanged.connect(self.choose)
        self.chart = ResponsePlot()
        self.chart.setMinimumWidth(318)
        self.title = label("", "kicker")
        self.filters = label("", "", wrap=True)
        self.filters.setToolTip(
            "Ranked by the mean increase in position error when this cut is removed. Contributions need not sum to the combined benefit."
        )
        self.warning = label("", wrap=True)
        self.warning.setStyleSheet("color:" + GOLD)
        self.hint = label("", wrap=True)
        self.save = button("Export JSON…", self.export)
        self.validate = button("Validate EQ…", self.assess)
        self.follow_up = button("Follow-up…", self.verify)
        self.follow_up.setToolTip("Check this preview against a separate saved measurement.")
        self.validate.setToolTip(
            "Fit both profiles while leaving one position out. Use 3–12 positions."
        )
        self.save.setToolTip("Report includes position labels and voicing. Review before sharing.")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(7)
        layout.addLayout(row(label("Multi-position EQ", "heading"), None, self.badge))
        layout.addLayout(row(label("Source"), self.source, label("Profile"), self.profile))
        layout.addWidget(self.context)
        layout.addWidget(self.summary)
        legend = row(
            self.title,
            None,
            _legend("Before", GOLD),
            _legend("Target", LILAC),
            _legend("Predicted", MINT),
        )
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        legend.setStretch(0, 1)
        layout.addLayout(legend)
        graphs = row(self.grid, self.chart)
        graphs.setStretch(0, 4)
        graphs.setStretch(1, 6)
        layout.addLayout(graphs, 1)
        layout.addWidget(self.filters)
        layout.addWidget(self.warning)
        bottom = row(
            self.hint, self.validate, self.follow_up, self.save, button("Close", self.accept)
        )
        bottom.setStretch(0, 1)
        layout.addLayout(bottom)

        self.source.currentIndexChanged.connect(self.refresh)
        self.profile.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.validate.setEnabled(False)
        self.follow_up.setEnabled(False)
        index = self.source.currentIndex()
        if index < 0:
            self.badge.setText("OFFLINE")
            self.summary.setText("Add two or more clean positions for one side in EQ & compare.")
            for widget in (self.source, self.profile, self.save):
                widget.setEnabled(False)
            return
        group = self.sets[index]
        demo = index >= self.examples
        self.badge.setText("SIMULATION" if group[0].simulated else "OFFLINE")
        if demo:
            self.hint.setText(
                "For your own curves, add two or more clean positions for one side in EQ & compare."
            )
        else:
            self.hint.setText(
                f"Using {len(group)} of {self.total} project curves. Check mic, placement and gain. Remeasure to verify."
            )
        self.result = None
        self.grid.setRowCount(0)
        self.chart.render_result(None, False, (40, 500))
        for w in (self.context, self.summary, self.title, self.filters, self.warning):
            w.clear()
        self.save.setEnabled(False)
        try:
            result = optimize(
                group,
                Settings() if demo else self.settings,
                None if demo else self.custom,
                self.profile.currentText(),
            )
        except (ValueError, ArithmeticError) as exc:
            self.warning.setText(str(exc))
            return
        self.result = result
        self.follow_up.setEnabled(True)
        self.validate.setEnabled(3 <= len(group) <= eqvalidation.MAX_POSITIONS)
        self.save.setEnabled(True)
        p = result.average
        self.context.setText(
            f"{result.side} · {result.target} · {p.hz[0]:g}–{p.hz[-1]:g} Hz · "
            f"Up to {result.max_filters} {'cut' if result.max_filters == 1 else 'cuts'} · "
            f"{result.max_cut:g} dB limit · Preview only. No speaker changes."
        )
        self.summary.setText(
            f"RMS error across {len(result.positions)} positions  ·  "
            f"Power mean {p.rms_before:.2f} → {p.rms_after:.2f} dB"
        )
        rows = (p, *result.positions)
        fill(
            self.grid,
            [
                (v.position, f"{v.rms_before:.2f}", f"{v.rms_after:.2f}", f"{v.benefit:+.3f}")
                for v in rows
            ],
        )
        for i, v in enumerate(rows):
            if v.benefit:
                self.grid.item(i, 3).setForeground(QColor(MINT if v.benefit > 0 else GOLD))
        self.grid.setCurrentCell(0, 0)
        cuts = [
            f"{f.frequency:g} Hz  {f.gain:+g} dB  Q {f.q:g}  ({benefit:+.2f} dB)"
            for f, benefit in result.ranked_cuts()
        ]
        self.filters.setText(
            "Shared cuts (benefit)    " + "    /    ".join(cuts) if cuts else "No cuts suggested"
        )
        self.warning.setText(" ".join(result.warnings))

    def choose(self, index, *_):
        if self.result is None or index < 0:
            return
        current = (self.result.average, *self.result.positions)[index]
        self.title.setText(f"{current.position}   ·   RMS error in dB   ·   Select a row to plot")
        self.chart.render_result(current, False, (current.hz[0], current.hz[-1]))

    def assess(self):
        index = self.source.currentIndex()
        if self.result is None or not self.validate.isEnabled():
            return
        demo = index >= self.examples
        view = ValidationDialog(
            self,
            self.sets[index],
            Settings() if demo else self.settings,
            None if demo else self.custom,
        )
        try:
            view.exec()
        finally:
            view.cancel()
            view.deleteLater()

    def verify(self):
        from .eqworkflowui import FollowUpDialog

        if self.result is None:
            return
        demo = self.source.currentIndex() >= self.examples or self.example_follow_up
        view = FollowUpDialog(self, self.result, example=demo)
        try:
            view.exec()
        finally:
            view.deleteLater()

    def export(self):
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export multi-position preview",
            "multi-position-eq.json",
            "JSON (*.json)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        raw = self.result.report().encode("utf-8")
        output = QSaveFile(path)
        if output.open(QIODevice.WriteOnly) and output.write(raw) == len(raw) and output.commit():
            self.hint.setText("Saved preview. Review position labels and voicing before sharing.")
        else:
            self.hint.setText("Could not save the preview. Check the destination.")
