"""EQ planning and before/after comparisons. No speaker or audio I/O."""

from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
    QRunnable,
    QSaveFile,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QInputDialog,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .art import GOLD, MINT
from .correction import TARGETS, check_target_range, eq_text
from .desktopcontrols import ChoiceBox
from .dialogs import button, card, label, row
from .meter import curve_summary, microphone_curve
from .project import (
    COMPARE,
    CUSTOM,
    PLAN,
    Settings,
    analyze,
    band_changes,
    check_size,
    csv_text,
    example,
    project_text,
    read_project,
)
from .response import (
    ORIENTATIONS,
    Curve,
    comparison_warnings,
    corrected_copy,
    from_takes,
    load_curves,
    rew_text,
)
from .roominsights import confidence
from .studioplot import LILAC, ResponsePlot

FORMATS = "Responses (*.adamroom *.txt *.frd *.dat *.csv *.json *.tsv);;All files (*)"
PROJECTS = "Controller project (*.adamproj);;All files (*)"

COMPACT_STYLE = """
QPushButton, QComboBox, QDoubleSpinBox {
    padding: 3px 5px; min-height: 18px; font-size: 12px;
}
QPushButton#chip { padding: 3px 5px; }
"""


class _Signals(QObject):
    complete = Signal(object, object)


class _Read(QRunnable):
    def __init__(self, path, kind):
        super().__init__()
        self.path = path
        self.kind = kind
        self.events = _Signals()

    def run(self):
        try:
            value = read_project(self.path) if self.kind == "project" else load_curves(self.path)
        except Exception as exc:
            value = str(exc) or "Unable to read this file."
        self.events.complete.emit(self, value)


def _choose(name, items=()):
    combo = ChoiceBox(name)
    combo.addItems(items)
    return combo


def _field(name, lo, hi, value, suffix="", decimals=0):
    field = QDoubleSpinBox()
    field.setAccessibleName(name)
    field.setRange(lo, hi)
    field.setDecimals(decimals)
    field.setSingleStep(0.5 if decimals else 1)
    field.setSuffix(suffix)
    field.setValue(value)
    field.setKeyboardTracking(False)
    return field


def _legend(text, color):
    word = label("●  " + text)
    word.setStyleSheet("color: " + color)
    return word


def _menu(text):
    trigger = button(text, lambda: None)
    popup = QMenu(trigger)
    trigger.setMenu(popup)
    return trigger, popup


class StudioTab(QWidget):
    def __init__(self, room, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.room = room
        self.curves = []
        self.custom = self.result = self.job = None
        self.loading = False
        self.dirty = False
        self.mode = _choose("Analysis", (PLAN, COMPARE))
        self.source = _choose("Before response")
        self.after = _choose("After response")
        for combo in (self.source, self.after):
            combo.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(14)
            combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.target = _choose("Target response", TARGETS)
        self.target_file = button("Load target…", lambda: self._open("target"), "chip")
        self.low = _field("Low limit in Hz", 20, 19999, 40, " Hz")
        self.high = _field("High limit in Hz", 21, 20000, 500, " Hz")
        self.cut = _field("Cut limit in dB", 1, 6, 6, " dB", 1)
        self.count = _field("Maximum filter count", 1, 6, 4)
        self.match = QCheckBox("Match levels")
        self.match.setToolTip(
            "Shift After by a constant offset for a shape comparison. Raw data stays unchanged."
        )
        self.use_room = button(
            "Add room takes",
            self.room_ready_to_add,
            help_text="Copy current takes and position averages as independent responses.",
        )
        self.import_file = button("Import…", lambda: self._open("response"), "primary")
        self.example_button = button("Example", self.example)
        self.mic_file, mic_menu = _menu("Mic file")
        self.mic_file.setToolTip(
            "Create a corrected copy of Before. Check the file sign and microphone orientation."
        )
        mic_menu.addAction("Mic response · subtract dB…", lambda: self._correct(True))
        mic_menu.addAction("Correction · add dB…", lambda: self._correct(False))
        orientation = mic_menu.addMenu("Orientation · Unknown")
        self.orientation = QActionGroup(orientation)
        for angle in ORIENTATIONS:
            action = orientation.addAction(angle)
            action.setCheckable(True)
            self.orientation.addAction(action)
            action.setChecked(angle == "Unknown")
        self.orientation.triggered.connect(
            lambda action: orientation.setTitle("Orientation · " + action.text())
        )
        self.projects, project_menu = _menu("Project")
        project_menu.addAction("Open project…", lambda: self._open("project"))
        self.save_project = project_menu.addAction("Save project…", lambda: self._save("project"))
        self.guide = project_menu.addAction("Guided EQ…", self._guide)
        self.multi_eq = project_menu.addAction("Multi-position EQ…", self._multi_eq)
        project_menu.addSeparator()
        self.rename = project_menu.addAction("Rename selected response…", self._rename)
        self.remove = project_menu.addAction("Remove selected response", self._remove)
        self.clear = project_menu.addAction("Clear project…", self._clear)
        self.export, menu = _menu("Export")
        self.export_actions = {}
        for kind, name in (
            ("eq", "Generic EQ filters…"),
            ("report", "Printable report…"),
            ("csv", "Analysis CSV…"),
            ("rew", "Selected response for REW…"),
            ("target", "Target curve for REW…"),
        ):
            self.export_actions[kind] = menu.addAction(
                name, lambda checked=False, k=kind: self._save(k)
            )
        self.badge = label("OFFLINE", "pill")
        self.notice = label("", wrap=True)
        self.tip = label("", wrap=True)
        self.tip.setMinimumHeight(32)
        self.after_title = label("After")
        targets = (label("Target"), self.target, self.target_file)
        cuts = (label("Cuts"), self.count, label("Limit"), self.cut)
        self.plan_options = targets + cuts
        self.legend_b = _legend("Predicted", MINT)
        self.legend_t = _legend("Target", LILAC)
        self.plot = ResponsePlot()
        self.metric_value = label("", "value")
        self.summary = label("SUGGESTED FILTERS", "kicker")
        self.details = label("", wrap=True)
        side, stats = card()
        side.setFixedWidth(255)
        stats.addWidget(self.summary)
        stats.addWidget(self.metric_value)
        stats.addWidget(self.details)
        self.fields = []
        table = QGridLayout()
        table.setHorizontalSpacing(15)
        table.setVerticalSpacing(8)
        for i in range(7):
            fields = []
            for j in range(3):
                cell = label("", "hint" if i == 0 else "")
                cell.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.addWidget(cell, i, j)
                fields.append(cell)
            self.fields.append(fields)
        stats.addLayout(table)
        self.single_cut = button(
            "Preview one cut",
            lambda: self.count.setValue(1),
            "chip",
            "Recalculate with at most one filter. Raise Cuts to see more options.",
        )
        stats.addWidget(self.single_cut)
        stats.addStretch()
        self.confidence = label("", wrap=True)
        stats.addWidget(self.confidence)
        self.side_note = label("", wrap=True)
        stats.addWidget(self.side_note)
        chart, content = card()
        content.setContentsMargins(12, 10, 12, 9)
        content.addLayout(
            row(
                label("dB   /   Hz", "kicker"),
                None,
                _legend("Before", GOLD),
                self.legend_t,
                self.legend_b,
            )
        )
        content.addWidget(self.plot, 1)
        content.addWidget(self.tip)
        layout = QVBoxLayout(self)
        layout.setSpacing(9)
        layout.setContentsMargins(0, 8, 0, 0)
        files = row(
            self.import_file,
            self.use_room,
            self.example_button,
            self.mic_file,
            None,
            self.badge,
            self.projects,
            self.export,
        )
        responses = row(
            self.mode, label("Before"), self.source, self.after_title, self.after, *targets
        )
        limits = row(label("Range"), self.low, label("to"), self.high, self.match, None, *cuts)
        self.bars = (files, responses, limits)
        for bar in self.bars:
            layout.addLayout(bar)
        self.stats, self.table = stats, table
        self.compact = False
        graphs = row(chart, side)
        graphs.setStretch(0, 1)
        layout.addLayout(graphs, 1)
        layout.addWidget(self.notice)
        for combo in (self.mode, self.source, self.after, self.target):
            combo.currentIndexChanged.connect(self._changed)
        for field in (self.low, self.high, self.count, self.cut):
            field.valueChanged.connect(self._changed)
        self.match.toggled.connect(self._changed)
        self.example_button.setVisible(self.demo_enabled)
        self._set([], Settings(), None)

    def set_compact(self, compact):
        """Fit the same controls and plot into a short or narrow calibration dialog."""
        self.compact = compact
        self.setStyleSheet(COMPACT_STYLE if compact else "")
        self.layout().setSpacing(4 if compact else 9)
        self.layout().setContentsMargins(0, 4 if compact else 8, 0, 0)
        for bar in self.bars:
            bar.setSpacing(4 if compact else 8)
        self.stats.setSpacing(2 if compact else 10)
        margin = 7 if compact else 14
        self.stats.setContentsMargins(15, margin, 15, margin)
        self.table.setVerticalSpacing(1 if compact else 8)
        self.updateGeometry()

    def room_ready(self):
        self.use_room.setEnabled(bool(self.room.takes))

    def room_ready_to_add(self):
        self.add_curves(
            from_takes(self.room.takes.values(), self.room.source[2], history=self.room.history)
        )

    def plan_take(self, take):
        """Start conservatively, preserving the user's settings in existing projects."""
        if self.job is not None or self.room.takes.get(take.key) is not take:
            return
        try:
            curve = from_takes([take], self.room.source[2], history=self.room.history)[0]
            curve.require_eq_input()
            check_size([*self.curves, curve], self.custom)
        except ValueError as exc:
            self._message(str(exc), True)
            return
        s = self.settings() if self.curves else Settings(max_filters=1, max_cut=3)
        self._append_source(curve, replace(s, mode=PLAN))

    def _append_source(self, curve, settings):
        self.dirty = True
        self._set(
            [*self.curves, curve],
            replace(
                settings,
                source=len(self.curves),
                after=settings.after if settings.mode == COMPARE else settings.source,
            ),
            self.custom,
        )

    def _correct(self, response):
        if self.job is not None or not self.curves:
            return
        s = self.settings()
        original = self.curves[s.source]
        if original.corrected:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select microphone calibration",
            "",
            "Mic files (*.txt *.cal *.csv *.tsv *.dat);;All files (*)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        angle = self.orientation.checkedAction().text()
        try:
            mic = microphone_curve(path, response=response)
            copy = corrected_copy(
                original, mic, sign="subtract" if response else "add", orientation=angle
            )
            check_size([*self.curves, copy], self.custom)
        except (OSError, ValueError) as exc:
            self._message(str(exc), True)
            return
        direction = (
            "Subtract the measured mic response from"
            if response
            else "Add the supplied correction to"
        )
        size = (
            f"{len(copy.hz):,} of {len(original.hz):,} points · {copy.hz[0]:g}–{copy.hz[-1]:g} Hz"
        )
        if (
            QMessageBox.question(
                self,
                "Preview microphone correction",
                f"{direction} the selected Before curve?\n{curve_summary(mic)}\n\n"
                f"Corrected copy keeps {size}. The original stays in the project. "
                f"Orientation · {angle}. Confirm the file sign and mic. "
                "Unknown orientation prevents a shared recommendation.",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self._append_source(copy, replace(s, match=False))

    def example(self):
        if self.demo_enabled:
            self.add_curves(example())

    def _guide(self):
        from .eqworkflowui import GuideDialog

        dialog = GuideDialog(self)
        try:
            if dialog.exec() and dialog.selection:
                self.add_curves(dialog.selection)
        finally:
            dialog.deleteLater()

    def _multi_eq(self):
        from .multiequi import MultiEQDialog

        dialog = MultiEQDialog(self, self.curves, self.settings(), self.custom)
        dialog.exec()
        dialog.deleteLater()

    def settings(self):
        return Settings(
            self.mode.currentText(),
            self.source.currentIndex(),
            self.after.currentIndex(),
            self.target.currentData() or self.target.currentText(),
            int(self.low.value()),
            int(self.high.value()),
            self.cut.value(),
            int(self.count.value()),
            self.match.isChecked(),
        )

    def is_simulated(self):
        s = self.settings()
        return self.curves[s.source].simulated or (
            s.mode == PLAN and s.target == CUSTOM and self.custom.simulated
        )

    def confirm_close(self):
        if not self.dirty or all(c.simulated for c in self.curves):
            return True
        answer = QMessageBox.question(
            self,
            "Save EQ project",
            "Save the response curves and analysis settings before closing?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if answer == QMessageBox.Save:
            self._save("project")
            return not self.dirty
        return answer == QMessageBox.Discard

    def _set(self, curves, settings, custom):
        self.loading = True
        self.curves, self.custom = list(curves), custom
        for combo, index in ((self.source, settings.source), (self.after, settings.after)):
            combo.clear()
            for i, c in enumerate(self.curves, 1):
                marker = "Demo · " if c.simulated else ""
                name = f"{i} · {marker}{c.name}"
                combo.addItem(name)
                combo.setItemData(i - 1, name, Qt.ToolTipRole)
            combo.setCurrentIndex(index if self.curves else -1)
        self.mode.setCurrentText(settings.mode)
        self.target.clear()
        self.target.addItems(TARGETS)
        if custom is not None:
            self.target.addItem("Custom", CUSTOM)
            self.target.setItemData(len(TARGETS), custom.name, Qt.ToolTipRole)
        self.target.setCurrentText(settings.target)
        self.low.setValue(settings.low)
        self.high.setValue(settings.high)
        self.cut.setValue(settings.max_cut)
        self.count.setValue(settings.max_filters)
        self.match.setChecked(settings.match)
        self.loading = False
        self.room_ready()
        self._refresh()

    def add_curves(self, curves):
        if not curves:
            self._message("There are no curves to add.", True)
            return
        items = [*self.curves, *curves]
        try:
            check_size(items, self.custom)
        except ValueError as exc:
            self._message(str(exc), True)
            return
        start = len(self.curves)
        s = self.settings() if self.curves else Settings()
        if start == 1 and len(curves) == 1 and items[0].simulated == items[1].simulated:
            s = replace(s, mode=COMPARE, source=0, after=1)
        elif start:
            s = (
                replace(s, after=start)
                if s.mode == COMPARE
                else replace(s, source=start, after=start + 1 if len(curves) > 1 else s.source)
            )
        else:
            s = replace(s, after=1 if len(curves) > 1 else 0)
        self.dirty = True
        self._set(items, s, self.custom)

    def _changed(self):
        if not self.loading:
            self.dirty = bool(self.curves)
            self._refresh()

    def _message(self, text, warning=False):
        # File operations share the footer with the current analysis. Keep its
        # warnings visible and never copy transient status into the report.
        text = text[:320]
        if self.analysis_warning:
            text = self.analysis_warning + ("   ·   " + text if text else "")
            warning = True
        self.notice.setText(text)
        self.notice.setStyleSheet("color:" + (GOLD if warning else "#a8b5c6"))

    def _refresh(self):
        self.analysis_warning = ""
        self.result = None
        comparing = self.mode.currentText() == COMPARE
        has_data = bool(self.curves)
        for item in (self.after_title, self.after, self.match):
            item.setVisible(comparing)
        for item in self.plan_options:
            item.setVisible(not comparing)
            item.setEnabled(has_data)
        self.legend_t.setVisible(not comparing)
        self.legend_b.setText("●  After" if comparing else "●  Predicted")
        for item in (
            self.mode,
            self.low,
            self.high,
            self.match,
            self.source,
            self.after,
            self.save_project,
            self.rename,
            self.remove,
            self.clear,
            self.export,
        ):
            item.setEnabled(has_data)
        for kind, action in self.export_actions.items():
            action.setEnabled(has_data and kind == "rew")
        self.summary.setText("BEFORE / AFTER" if comparing else "SUGGESTED FILTERS")
        self.details.setMinimumHeight(16 if comparing else 32)
        self.metric_value.setText("—")
        self.details.clear()
        self.confidence.clear()
        self.confidence.setToolTip("")
        self.mic_file.setEnabled(has_data and not self.curves[self.source.currentIndex()].corrected)
        self.side_note.setText("No changes are sent to your speakers.")
        self.tip.setText("The shaded range marks the analysis band.")
        self.plot.render_result(None, comparing, (self.low.value(), self.high.value()))
        if not has_data:
            self._rows([])
            self.badge.setText("OFFLINE")
            if self.demo_enabled:
                self.details.setText("Select Example for a silent walkthrough.")
            self._message(
                "Import REW text or an ADAM Controller room report. Use Project to reopen saved work."
            )
            return
        s = self.settings()
        self.badge.setText("SIMULATION" if self.is_simulated() else "OFFLINE")
        source = self.curves[s.source]
        title, detail = confidence(
            source.simulated, bool(source.warnings), source.corrected, source.clear_takes
        )
        self.confidence.setText(
            f"Before confidence · {title}\nMic correction "
            + ("on" if source.corrected else "unverified")
        )
        self.confidence.setToolTip(detail + "\n" + source.mic_description)
        try:
            result = analyze(self.curves, s, self.custom)
        except (ValueError, ArithmeticError) as exc:
            self._rows([])
            self._message(str(exc), True)
            self.tip.setText("Adjust the selection or frequency range.")
            return
        self.result = result
        band = (s.low, s.high) if comparing else (result.low, result.high)
        self.plot.render_result(result, comparing, band)
        for kind in ("report", "csv"):
            self.export_actions[kind].setEnabled(True)
        if comparing:
            self._show_compare(s, result)
        else:
            self._show_plan(s, result)
        self.report_note = self.notice.text()

    def _rows(self, rows, *, preview=False):
        for i, line in enumerate(self.fields):
            for j, cell in enumerate(line):
                cell.setText(rows[i][j] if i < len(rows) else "")
                cell.setVisible(i < len(rows))
        self.single_cut.setVisible(preview)

    def _advice(self, warnings, fallback):
        self.analysis_warning = " ".join(warnings)
        self._message("" if self.analysis_warning else fallback)

    def _show_plan(self, s, result):
        improvement = result.rms_before - result.rms_after
        small = bool(result.filters) and improvement < 0.1
        digits = 3 if small else 2
        self.metric_value.setText(
            f"{result.rms_before:.{digits}f} → {result.rms_after:.{digits}f} dB"
        )
        self.details.setText("RMS deviation from target\nBefore → predicted")
        rows = [("Hz", "Gain", "Q")] if result.filters else []
        rows.extend((f"{f.frequency:g}", f"{f.gain:+g} dB", f"{f.q:g}") for f in result.filters)
        self._rows(rows, preview=len(result.filters) > 1)
        if rows:
            source = self.curves[s.source]
            if small:
                next_step = "Minimal change. Skip EQ." + (
                    " Simulation only." if self.is_simulated() else " Check placement first."
                )
            elif self.is_simulated():
                next_step = "Simulation only."
            elif source.clear_takes == 1:
                next_step = "Repeat the sweep to confirm the peak first."
            elif not source.corrected:
                next_step = "Verify microphone correction before trying EQ."
            else:
                next_step = "Review in an external 48 kHz DSP, then remeasure."
            self.side_note.setText(
                f"Predicted reduction · {improvement:.{digits}f} dB RMS. {next_step}"
            )
        else:
            self.side_note.setText("No suitable cuts found. No filters to export.")
        self.export_actions["eq"].setEnabled(bool(result.filters))
        self.export_actions["target"].setEnabled(True)
        target = self.custom.name if s.target == CUSTOM else s.target
        self.tip.setText(
            f"{target[:54]}   ·   {result.low:g}–{result.high:g} Hz   ·   Cuts only. Remeasure to verify the prediction."
        )
        self._advice(
            result.warnings,
            "Use a single speaker or its position average. These filters do not map to the four A Series rear controls.",
        )

    def _show_compare(self, s, result):
        a, b = self.curves[s.source], self.curves[s.after]
        self.metric_value.setText(f"{result.rms:.2f} dB RMS")
        self.details.setText("Difference between traces")
        rows = [("Hz", "Mean Δ", "Peak |Δ|")]
        rows.extend(
            (f"{lo:.0f}–{hi:.0f}", f"{mean:+.2f}", f"{peak:.2f}")
            for lo, hi, mean, peak in band_changes(result)
        )
        self._rows(rows)
        self.side_note.setText(
            f"Peak difference   {result.peak:.2f} dB\nAfter offset   {result.offset:+.2f} dB"
        )
        self.tip.setText(
            f"After − before   ·   {result.hz[0]:g}–{result.hz[-1]:g} Hz   ·   "
            + (
                "Level matched for shape comparison."
                if s.match
                else "Raw levels. No matching offset."
            )
        )
        self._advice(
            comparison_warnings(a, b),
            "For a before/after check, keep the same position, microphone, gain and routing.",
        )

    def _confirm_replace(self):
        return (
            not self.dirty
            or QMessageBox.question(
                self,
                "Replace project",
                "Discard unsaved project changes?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        )

    def _clear(self):
        if self._confirm_replace():
            self.dirty = False
            self._set([], Settings(), None)

    def _remove(self):
        if not self.curves:
            return
        s = self.settings()
        items = self.curves.copy()
        items.pop(s.source)
        i = min(s.source, len(items) - 1)
        after = min(max(0, s.after - int(s.after > s.source)), len(items) - 1)
        if after == i and len(items) > 1:
            after = (i + 1) % len(items)
        self._set(
            items,
            replace(s, source=i, after=after) if items else Settings(),
            self.custom if items else None,
        )
        self.dirty = bool(items)

    def _rename(self):
        s = self.settings()
        selected = self.curves[s.source]
        name, ok = QInputDialog.getText(
            self, "Rename response", "Response name", text=selected.name
        )
        if ok:
            try:
                self.curves[s.source] = replace(selected, name=name.strip())
            except ValueError as exc:
                self._message(str(exc), True)
                return
            self.dirty = True
            self._set(self.curves, s, self.custom)

    def _open(self, kind):
        if self.job is not None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            {
                "project": "Open project",
                "target": "Select a target curve",
                "response": "Import responses",
            }[kind],
            "",
            PROJECTS if kind == "project" else FORMATS,
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            self.read(path, kind)

    def read(self, path, kind):
        if kind == "project" and not self._confirm_replace():
            return
        self.job = _Read(Path(path), kind)
        self.job.events.complete.connect(self._loaded, Qt.QueuedConnection)
        self._message("Reading file…")
        self.setEnabled(False)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, object)
    def _loaded(self, job, data):
        if self.job is not job:
            return
        self.job = None
        self.setEnabled(True)
        if isinstance(data, str):
            self._message(data, True)
        elif job.kind == "project":
            self._set(*data)
            self.dirty = False
        elif job.kind == "target":
            if len(data) != 1:
                self._message("Choose one unflagged target curve.", True)
                return
            try:
                data[0].require_eq_input()
                check_target_range(data[0].hz, self.low.value(), self.high.value())
                check_size(self.curves, data[0])
            except ValueError as exc:
                self._message(str(exc), True)
                return
            self.dirty = True
            self._set(self.curves, replace(self.settings(), target=CUSTOM), data[0])
        else:
            self.add_curves(data)

    def _report(self):
        s = self.settings()
        a = self.curves[s.source]
        image = QBuffer()
        image.open(QIODevice.WriteOnly)
        if not self.plot.grab().save(image, "PNG"):
            raise ValueError("Could not render the chart.")
        png = bytes(image.data().toBase64()).decode("ascii")
        lines = [
            a.name,
            self.badge.text(),
            self.tip.text(),
            self.metric_value.text(),
            self.details.text(),
            self.confidence.text(),
            self.confidence.toolTip(),
        ]
        if s.mode == COMPARE:
            lines.insert(1, self.curves[s.after].name)
            lines.append("Gold is before. Green is after.")
            lines.extend(
                f"{lo:.0f}–{hi:.0f} Hz   Mean change {mean:+.2f} dB   Peak magnitude {peak:.2f} dB"
                for lo, hi, mean, peak in band_changes(self.result)
            )
        else:
            lines.append("Gold is before. Violet is the target. Green is predicted.")
            lines.extend(
                f"{f.frequency:g} Hz   {f.gain:+g} dB   Q {f.q:g}" for f in self.result.filters
            )
        lines += [self.side_note.text(), self.report_note, "No speaker settings were changed."]
        start = "".join("<p>" + escape(line) + "</p>" for line in lines[:2])
        end = "".join("<p>" + escape(line) + "</p>" for line in lines[2:])
        return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>ADAM Controller · {s.mode}</title>
<style>body{{max-width:780px;margin:36px auto;font:16px system-ui;color:#182236}}
p{{white-space:pre-line;margin:9px 0}} img{{width:100%}}</style>
<h1>ADAM Controller {__version__} · {s.mode}</h1>{start}
<img alt="Response in dB against frequency in Hz" src="data:image/png;base64,{png}">{end}</html>"""

    def export_text(self, kind):
        s = self.settings()
        a = self.curves[s.source]
        if kind == "project":
            return project_text(self.curves, s, self.custom)
        if kind == "rew":
            return rew_text(a)
        if self.result is None:
            raise ValueError("Resolve the analysis warning before exporting.")
        if kind == "csv":
            return csv_text(self.result, s, self.is_simulated(), self.curves)
        if kind == "report":
            return self._report()
        if kind == "eq" and s.mode == PLAN and self.result.filters:
            return ("# Simulation only\n" if self.is_simulated() else "") + eq_text(self.result)
        if kind == "target" and s.mode == PLAN:
            return rew_text(
                Curve("Target", self.result.hz, self.result.target, simulated=self.is_simulated())
            )
        raise ValueError("No matching analysis to export.")

    def _save(self, kind):
        ext = {"project": "adamproj", "csv": "csv", "report": "html"}.get(kind, "txt")
        if (
            kind == "eq"
            and self.is_simulated()
            and QMessageBox.question(
                self,
                "Simulated EQ",
                "These filters are from a simulation. Export them for testing only?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save " + kind,
            f"{kind}.{ext}",
            f"{ext.upper()} (*.{ext})",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        if not Path(path).suffix:
            path += "." + ext
            if (
                Path(path).exists()
                and QMessageBox.question(
                    self,
                    "Replace file",
                    "The destination already exists. Replace it?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
        try:
            raw = self.export_text(kind).encode("utf-8")
            file = QSaveFile(path)
            if (
                not file.open(QIODevice.WriteOnly)
                or file.write(raw) != len(raw)
                or not file.commit()
            ):
                raise OSError(file.errorString())
        except (OSError, ValueError) as exc:
            self._message(str(exc), True)
            return
        if kind == "project":
            self.dirty = False
        self._message(f"Saved {kind} to {Path(path).name}.")
