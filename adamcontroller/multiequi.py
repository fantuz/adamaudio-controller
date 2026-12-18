"""Offline shared EQ comparison for project measurements and two silent examples."""

from PySide6.QtCore import QIODevice, QSaveFile, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QSizePolicy, QVBoxLayout

from .art import GOLD, MINT
from .diagnostics import STYLE, fill, table
from .dialogs import button, label, row
from .multieq import CONSERVATIVE, STANDARD, example, groups, optimize
from .project import Settings
from .studioplot import LILAC, ResponsePlot


def _legend(text, color):
    title = label("● " + text)
    title.setStyleSheet("color:" + color)
    return title


class MultiEQDialog(QDialog):
    """A read-only view. Only the explicit report export writes a local file."""

    def __init__(self, parent, curves, settings, custom=None):
        super().__init__(parent)
        self.setWindowTitle("Multi-position EQ  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        space = self.screen().availableGeometry().size() - QSize(32, 48)
        self.resize(QSize(990, 625).boundedTo(space))
        self.settings, self.custom = settings, custom
        self.total = len(curves)
        self.sets = groups(curves)
        self.examples = len(self.sets)
        self.result = None

        self.badge = label("", "pill")
        self.source = QComboBox()
        self.source.setAccessibleName("Position group")
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.source.setMinimumContentsLength(16)
        for index, group in enumerate(self.sets):
            c = group[0]
            origin = "Demo" if c.simulated else "Project"
            mic = "corrected" if c.corrected else "uncorrected"
            self.source.addItem(
                f"{origin} · {c.side} · {c.tag or 'Untagged'} · {mic} · {len(group)} curves"
            )
            if curves[settings.source] in group:
                self.source.setCurrentIndex(index)
        if getattr(parent, "demo_enabled", True):
            self.sets.extend((example(), example(conflict=True)))
            self.source.addItems(("Example · Shared peaks", "Example · Conflicting positions"))
        self.profile = QComboBox()
        self.profile.setAccessibleName("EQ profile")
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
        bottom = row(self.hint, self.save, button("Close", self.accept))
        bottom.setStretch(0, 1)
        layout.addLayout(bottom)

        self.source.currentIndexChanged.connect(self.refresh)
        self.profile.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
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
