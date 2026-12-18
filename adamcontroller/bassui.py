"""A silent planning dialog. No monitor, audio, transport or session dependency."""

from dataclasses import replace
from functools import lru_cache
from math import dist
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import bass, bassio, bassopt
from .art import GOLD, MINT
from .basscompare import CompareTab
from .bassimports import ReferenceBar, SurveyBar
from .bassplots import PALETTE, FrequencyPlot, RoomView
from .basssearch import SearchTab
from .dialogs import button, card, label, row
from .placement import LIMITS, SPEED
from .reviewui import fit_dialog, populate, summary, table

_STYLE = """
QTabWidget::pane { border: 0; margin-top: 5px; }
QTabBar::tab {background:#1b2029; color:#bac7d7; padding:9px 14px;
              border-bottom:2px solid #35404f;}
QTabBar::tab:selected { color:#6be6bc; border-color:#6be6bc; }
QTabBar::tab:disabled { color:#778295; }
QComboBox { combobox-popup: 0; }
QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
QLineEdit#planName {background:#1b2029; color:#edf2f9; padding:6px; border:1px solid #39424f;}
QSlider::groove:horizontal { height:5px; border-radius:2px; background:#3f4a59; }
QSlider::sub-page:horizontal { background:#6be6bc; border-radius:2px; }
QSlider::handle:horizontal {background:#e6f3ff; width:16px; margin:-6px 0; border-radius:8px;}
QSlider::handle:horizontal:focus {border:2px solid #58ccff;}
"""

_LAYOUTS = ("2.0   Stereo", "2.1   One sub", "2.2   Two subs")
_FILTERS = {
    "LR4": "LR4  ·  24 dB/oct",
    "LR2": "LR2  ·  12 dB/oct",
    "BW4": "BW4  ·  24 dB/oct",
    "BW2": "BW2  ·  12 dB/oct",
    "BW1": "BW1  ·  6 dB/oct",
    "Off": "Off  ·  Bypass",
}


def _choice(name, values):
    box = QComboBox()
    box.setAccessibleName(name)
    box.addItems(values)
    return box


def _number(name, limits, step=0.05, suffix=" m", digits=2):
    field = QDoubleSpinBox()
    field.setAccessibleName(name)
    field.setDecimals(digits)
    field.setRange(*limits)
    field.setSingleStep(step)
    field.setKeyboardTracking(False)
    field.setSuffix(suffix)
    field.setMinimumWidth(94)
    return field


def _page():
    panel = QWidget()
    body = QVBoxLayout(panel)
    body.setContentsMargins(1, 5, 7, 4)
    body.setSpacing(9)
    return panel, body


def _field(grid, r, c, title, widget, span=1):
    grid.addWidget(label(title), r * 2, c, 1, span)
    grid.addWidget(widget, r * 2 + 1, c, 1, span)


def _write(widget, value):
    with QSignalBlocker(widget):
        if isinstance(widget, QDoubleSpinBox):
            widget.setValue(value)
        elif isinstance(widget, QComboBox):
            widget.setCurrentIndex(value)
        else:
            widget.setChecked(value)


def _db(v):
    return f"{v:+.1f}" if v is not None and np.isfinite(v) else "—"


def _paths(response):
    return list(zip(("Main pair", "Sub A", "Sub B"), (response.main, *response.subs), PALETTE))


def _levels(data):
    return [(name, bass.db(values), color) for name, values, color in _paths(data)] + [
        ("Sum", data.db, MINT)
    ]


@lru_cache(maxsize=10)
def _response(layout):
    return bass.response(layout)


@lru_cache(maxsize=12)
def _heat(layout, hz):
    return bassopt.heatmap(layout, hz)


class BassDialog(QDialog):
    """Keep one immutable plan behind all six views. Changes only touch this workspace."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bass management  ·  ADAM Controller")
        self.setStyleSheet(_STYLE)
        self.workspace = bassio.Workspace()
        self.dirty = False
        self.ready = False
        self.demo_enabled = getattr(parent, "demo_enabled", False)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._autosave)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(17, 15, 17, 14)
        outer.setSpacing(10)
        self.badge = label("", "pill")
        self.undo = button("Undo", lambda: self._history(False))
        self.redo = button("Redo", lambda: self._history(True))
        self.open_button = button("Open…", self.open_file)
        self.save = button("Save as…", self.save_file)
        self.open_button.setToolTip("Open a bass workspace or a Room planner layout")
        self.actions = (self.undo, self.redo, self.open_button, self.save)
        outer.addLayout(row(label("Bass management", "heading"), self.badge, None, *self.actions))
        self.banner, recover = card(True)
        self.recover = button("Recover", self._recover, "primary")
        self.fresh = button("Start fresh", self._fresh)
        recover.addWidget(
            label(
                "An earlier draft is available. Starting fresh replaces it on your next edit.",
                "",
                wrap=True,
            ),
            1,
        )
        recover.addWidget(self.fresh)
        recover.addWidget(self.recover)
        outer.addWidget(self.banner)
        self.pending = bassio.has_recovery()
        self.banner.setVisible(self.pending)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Bass management tools")
        outer.addWidget(self.tabs, 1)
        self.status = label("Silent simulation only. No sound or device changes.", wrap=True)
        self.status.setMinimumHeight(36)
        self.close_button = button("Close", self.reject)
        footer = row(self.status, self.close_button)
        footer.setStretch(0, 1)
        outer.addLayout(footer)
        self.search = SearchTab(self._change, self._busy, self.notice)
        self.compare = CompareTab(self, lambda: self.workspace, self.changed)
        for name, page in (
            ("Layout", self._layout_page()),
            ("Crossover", self._filter_page()),
            ("Phase && timing", self._phase_page()),
            ("Optimisation", self.search),
            ("Room map", self._map_page()),
            ("Compare && export", self.compare),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            scroll.viewport().setAutoFillBackground(False)
            page.setAutoFillBackground(False)
            self.tabs.addTab(scroll, name)
        self.tabs.currentChanged.connect(self._page_changed)
        self.ready = True
        self._sync()
        fit_dialog(self, 1100, 758)

    @property
    def plan(self):
        return self.workspace.current

    def notice(self, text):
        self.status.setText(text)

    def _layout_page(self):
        panel, body = _page()
        self.topology = _choice("Speaker layout", _LAYOUTS)
        self.topology.currentIndexChanged.connect(self._resize_system)
        self.shared = QCheckBox("Shared sub output")
        self.shared.setToolTip(
            "Sub B uses A’s gain, delay and polarity. Positions stay independent."
        )
        self.shared.toggled.connect(self._share)
        self.examples = _choice("Load example layout", ["Example…", *bassio.EXAMPLES])
        if not self.demo_enabled:
            self.examples.hide()
        self.examples.activated.connect(self._example)
        body.addLayout(
            row(label("SYSTEM", "kicker"), self.topology, self.shared, None, self.examples)
        )
        panels = QHBoxLayout()
        panels.setSpacing(12)
        body.addLayout(panels, 1)
        form, controls = card()
        controls.setSpacing(8)
        controls.addWidget(label("ROOM & LISTENER", "kicker"))
        self.dimensions = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(5)
        grid.setHorizontalSpacing(10)
        controls.addLayout(grid)
        for i, (key, title) in enumerate(
            (
                ("width", "Width"),
                ("length", "Length"),
                ("height", "Height"),
                ("reflection", "Reflection"),
                ("left", "Left wall gap"),
                ("right", "Right wall gap"),
                ("front", "Front gap"),
                ("tweeter", "Tweeter height"),
                ("seat_x", "Seat X"),
                ("seat_y", "Seat Y"),
                ("ear", "Ear height"),
            )
        ):
            widget = _number(title, LIMITS[key], suffix="" if key == "reflection" else " m")
            self.dimensions[key] = widget
            widget.valueChanged.connect(lambda value, k=key: self._geometry(k, value))
            _field(grid, i // 4, i % 4, title, widget)
        self.sub_panel = QWidget()
        controls.addWidget(self.sub_panel)
        sub_controls = QVBoxLayout(self.sub_panel)
        sub_controls.setContentsMargins(0, 6, 0, 0)
        self.sub_pick = _choice("Subwoofer to edit", ["Sub A", "Sub B"])
        self.sub_pick.currentIndexChanged.connect(self._show_sub)
        self.sub_model = _choice("Subwoofer label", bass.MODELS)
        self.sub_model.currentTextChanged.connect(lambda v: self._sub_edit("model", v))
        self.polarity = QCheckBox("Invert")
        self.polarity.setAccessibleName("Invert selected sub polarity")
        self.polarity.toggled.connect(lambda v: self._sub_edit("invert", v))
        sub_controls.addLayout(row(self.sub_pick, self.sub_model, None, self.polarity))
        self.sub_fields = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(5)
        sub_controls.addLayout(grid)
        for i, (key, name, limits) in enumerate(
            (
                ("x", "Sub X", "sub_x"),
                ("y", "Sub Y", "sub_y"),
                ("z", "Height", "sub_z"),
                ("gain", "Gain", "sub_gain"),
                ("delay", "Delay", "delay"),
            )
        ):
            suffix = {"gain": " dB", "delay": " ms"}.get(key, " m")
            step = {"gain": 0.5, "delay": 0.25}.get(key, 0.05)
            widget = _number("Selected sub " + name, LIMITS[limits], step, suffix)
            self.sub_fields[key] = widget
            widget.valueChanged.connect(lambda v, k=key: self._sub_edit(k, v))
            _field(grid, 0, i, name, widget)
        self.help = label("", wrap=True)
        controls.addWidget(self.help)
        controls.addStretch(1)
        panels.addWidget(form, 6)
        sketch, view = card()
        self.room = RoomView()
        view.addWidget(self.room, 1)
        self.sketch_title = summary()
        view.addWidget(self.sketch_title)
        view.addWidget(
            label(
                "Top view   ·   Grid every 0.5 m   ·   White dot marks the seat. X and Y start at the front left. Height starts at the floor.",
                wrap=True,
            )
        )
        panels.addWidget(sketch, 5)
        return panel

    def _filter_page(self):
        panel, body = _page()
        self.branches = {}
        self.filters, controls = card()
        body.addWidget(self.filters)
        grid = QGridLayout()
        for column, (key, title) in enumerate((("hp", "Main high-pass"), ("lp", "Sub low-pass"))):
            choice = _choice(title + " filter", [_FILTERS.get(v, v) for v in bass.FILTERS])
            choice.currentIndexChanged.connect(
                lambda i, k=key: self._layout_edit(**{k: bass.FILTERS[i]})
            )
            freq = _number(title + " frequency", LIMITS["crossover"], 1, " Hz")
            freq.valueChanged.connect(lambda v, k=key: self._layout_edit(**{k + "_hz": v}))
            self.branches[key] = (choice, freq)
            _field(grid, 0, column * 2, title, choice)
            _field(grid, 0, column * 2 + 1, "Frequency", freq)
        controls.addLayout(grid)
        controls.addWidget(
            label(
                "LR = Linkwitz–Riley   ·   BW = Butterworth. Check polarity with LR2. Filters are ideal. The layout sets each sub’s level and delay.",
                wrap=True,
            )
        )
        self.filter_summary = summary()
        body.addWidget(self.filter_summary)
        self.filter_plot = FrequencyPlot(
            "Crossover contributions at the reference seat in relative dB"
        )
        body.addWidget(self.filter_plot, 1)
        self.filter_note = label("", wrap=True)
        body.addWidget(self.filter_note)
        return panel

    def _phase_page(self):
        panel, body = _page()
        self.reference = ReferenceBar(self, self._phase)
        body.addWidget(self.reference)
        self.plot_mode = _choice(
            "Timing display", ["Phase", "Group delay", "Cancellation", "Summation"]
        )
        self.plot_mode.currentIndexChanged.connect(self._phase)
        self.inspect_hz = _number("Inspect near frequency", (20, 300), 1, " Hz", 0)
        self.inspect_hz.setValue(80)
        self.inspect_hz.valueChanged.connect(self._phase)
        self.inspector = summary()
        body.addLayout(row(self.plot_mode, label("Near"), self.inspect_hz, None, self.inspector))
        self.phase_plot = FrequencyPlot("Phase and timing at the main seat")
        body.addWidget(self.phase_plot, 1)
        self.details = table(
            [
                "Signal",
                "Level · dB",
                "Phase · °",
                "Path · m",
                "Flight · ms",
                "Added · ms",
                "Equivalent · m",
            ]
        )
        self.details.setAccessibleName("Levels, phase, direct path and additional time alignment")
        self.details.setMinimumHeight(116)
        self.details.setMaximumHeight(160)
        body.addWidget(self.details)
        self.phase_note = label("", wrap=True)
        body.addWidget(self.phase_note)
        return panel

    def _map_page(self):
        panel, body = _page()
        self.frequency = QSlider(Qt.Horizontal)
        self.frequency.setAccessibleName("Room map frequency in Hz")
        self.frequency.setRange(20, 300)
        self.frequency.setValue(80)
        self.frequency.setPageStep(10)
        self.map_hz = _number("Room map frequency", (20, 300), 1, " Hz", 0)
        self.map_hz.setValue(80)
        self.frequency.valueChanged.connect(self.map_hz.setValue)
        self.map_hz.valueChanged.connect(self._move_frequency)
        controls = row(label("20 Hz"), self.frequency, label("300 Hz"), self.map_hz)
        controls.setStretch(1, 1)
        body.addLayout(controls)
        self.survey = SurveyBar(self, self._map)
        body.addWidget(self.survey)
        columns = QHBoxLayout()
        self.map_view = RoomView()
        columns.addWidget(self.map_view, 1)
        frame, right = card()
        self.map_info = summary()
        right.addWidget(self.map_info)
        self.map_table = table(["Point", "Model · dB", "Guided · Δ dB"])
        self.map_table.setAccessibleName("Predicted relative levels and independent survey offsets")
        self.map_table.setMinimumSize(336, 164)
        self.map_table.setMaximumHeight(200)
        right.addWidget(self.map_table)
        self.map_note = label("", wrap=True)
        right.addWidget(self.map_note)
        right.addWidget(
            label(
                "Model and map show dB vs the direct pair. Guided shows offsets from the survey seat only. No measured phase is inferred. Dark gaps are excluded near sources.",
                wrap=True,
            )
        )
        right.addStretch(1)
        columns.addWidget(frame, 1)
        body.addLayout(columns, 1)
        return panel

    def _geometry(self, key, value):
        try:
            room = replace(self.plan.room, **{key: value})
        except ValueError as error:
            self._invalid(error)
            return
        self._layout_edit(room=room)

    def _layout_edit(self, **kwargs):
        try:
            new = replace(self.plan, **kwargs)
        except ValueError as error:
            self._invalid(error)
            return
        self._change(new)

    def _invalid(self, error):
        self._sync()
        self.notice(f"{error} Kept the previous value.")

    def _resize_system(self, n):
        subs = list(self.plan.subs[:n])
        room = self.plan.room
        while len(subs) < n:
            x = room.width * (0.75 if subs else 0.25)
            y = min(0.45, room.length * 0.1)
            if dist(room.seat, (x, y, 0.3)) < 0.1:
                y = room.length * 0.9
            subs.append(bass.Sub(x=round(x, 2), y=round(y, 2)))
        self._layout_edit(subs=tuple(subs), shared=False)

    def _share(self, checked):
        if len(self.plan.subs) != 2:
            _write(self.shared, False)
            return
        if checked:
            a, b = self.plan.subs
            self._layout_edit(
                subs=(a, replace(b, gain=a.gain, delay=a.delay, invert=a.invert)), shared=True
            )
        else:
            self._layout_edit(shared=False)

    def _sub_edit(self, key, value):
        index = self.sub_pick.currentIndex()
        both = self.plan.shared and key in ("gain", "delay", "invert")
        try:
            subs = tuple(
                replace(s, **{key: value}) if both or i == index else s
                for i, s in enumerate(self.plan.subs)
            )
        except ValueError as error:
            self._invalid(error)
            return
        self._layout_edit(subs=subs)

    def _show_sub(self):
        if not self.plan.subs:
            return
        sub = self.plan.subs[self.sub_pick.currentIndex()]
        _write(self.sub_model, bass.MODELS.index(sub.model))
        _write(self.polarity, sub.invert)
        for key, field in self.sub_fields.items():
            _write(field, getattr(sub, key))

    def _sync(self):
        plan = self.plan
        count = len(plan.subs)
        self.badge.setText(f"OFFLINE  ·  2.{count}" + ("  *" if self.dirty else ""))
        _write(self.topology, count)
        _write(self.shared, plan.shared)
        self.shared.setEnabled(count == 2)
        self.sub_panel.setVisible(count > 0)
        self.sub_pick.setEnabled(count == 2)
        if count < 2:
            _write(self.sub_pick, 0)
        for name, field in self.dimensions.items():
            _write(field, getattr(plan.room, name))
        self._show_sub()
        self.room.display(plan.room, plan.sources)
        self.sketch_title.setText(
            "L + R   ·   Stereo pair"
            + ("   ·   Sub A" if count else "")
            + (" + B" if count == 2 else "")
        )
        self.help.setText(
            (
                "Sub labels are illustrative. "
                + (
                    "Both outputs follow A’s gain, delay and polarity."
                    if plan.shared
                    else "Gain and delay refer to each sub."
                )
            )
            if count
            else "Use Room map and Optimisation with this stereo pair, or select 2.1 or 2.2 to explore subwoofers."
        )
        self.filters.setEnabled(bool(count))
        for key, (combo, hz) in self.branches.items():
            kind = getattr(plan, key)
            _write(combo, bass.FILTERS.index(kind))
            _write(hz, getattr(plan, key + "_hz"))
            hz.setEnabled(kind != "Off")
        self.search.configure(plan)
        self.reference.refresh(plan)
        self.compare.refresh()
        self._busy(False)
        self._render()

    def _page_changed(self):
        if self.ready and not self.pending:
            self.notice(
                "Simulation only. Imports are local previews and stay separate from saved layouts."
            )
        if self.tabs.currentIndex() == 5:
            self.compare.refresh()
        self._render()

    def _render(self):
        index = self.tabs.currentIndex()
        if index == 1:
            self._crossover()
        elif index == 2:
            self._phase()
        elif index == 4:
            self._map()

    def _crossover(self):
        result = _response(self.plan)
        self.filter_plot.display(result.hz, _levels(result), bounds=(-36, 24))
        self.filter_summary.setText(
            f"Relative headroom   ·   {result.headroom:.1f} dB above reference   /   "
            f"Deepest dip   ·   {result.db.min():+.1f} dB at {result.hz[result.db.argmin()]:.1f} Hz"
        )
        self.filter_note.setText(
            (
                "A stereo pair bypasses both filters. Choose 2.1 or 2.2 under Layout to enable them. "
                if not self.plan.subs
                else ""
            )
            + "Level at seat vs direct pair. Headroom is the peak excess in this prediction only. Actual playback limits are unknown."
        )

    def _phase(self):
        if not self.ready or self.tabs.currentIndex() != 2:
            return
        try:
            result = self.reference.get_response(self.plan)
        except ValueError as error:
            self.phase_plot.traces = []
            self.phase_plot.update()
            self.details.setRowCount(0)
            self.inspector.clear()
            self.phase_note.setText(str(error))
            return
        measured = self.reference.using_rew
        hz = result.hz
        with QSignalBlocker(self.inspect_hz):
            self.inspect_hz.setRange(float(hz[0]), float(hz[-1]))
        i = int(np.argmin(abs(hz - self.inspect_hz.value())))
        f = hz[i]
        self.inspector.setText(
            f"{f:.1f} Hz   ·   {result.db[i]:+.1f} dB   ·   {result.loss[i]:.1f} dB loss"
        )
        mode = self.plot_mode.currentIndex()
        paths = _paths(result) + [("Sum", result.total, MINT)]
        if mode == 0:
            traces = [(k, np.asarray(bass.phase(v)), c) for k, v, c in paths]
            self.phase_plot.display(hz, traces, "°", (-180, 180), f)
        elif mode == 1:
            traces = [(k, np.asarray(bass.group_delay(v, hz)), c) for k, v, c in paths]
            self.phase_plot.display(hz, traces, "ms", cursor=f)
        elif mode == 2:
            self.phase_plot.display(hz, [("Loss vs aligned branches", result.loss, GOLD)], cursor=f)
        else:
            self.phase_plot.display(hz, _levels(result), bounds=(-36, 24), cursor=f)
        rows = []
        for j, (key, v, _) in enumerate(paths):
            added = self.plan.subs[j - 1].delay if 0 < j <= len(self.plan.subs) else None
            path = None
            if not measured and key != "Sum":
                sources = self.plan.room.sources if j == 0 else (self.plan.subs[j - 1].xyz,)
                path = [dist(self.plan.room.seat, s) for s in sources]
            rows.append(
                (
                    key,
                    _db(bass.db(v[i])),
                    _db(np.asarray(bass.phase(v))[i]),
                    " / ".join(f"{m:.2f}" for m in path) if path else "—",
                    " / ".join(f"{m * 1000 / SPEED:.2f}" for m in path) if path else "—",
                    f"{added:.2f}" if added is not None else "—",
                    f"{added * SPEED / 1000:.2f}" if added is not None else "—",
                )
            )
        populate(self.details, rows)
        self.phase_note.setText(
            (
                "REW preview only. Level relative to median main magnitude. "
                if measured
                else "Simulated direct paths and flight times in L / R order. "
            )
            + "Loss compares the main pair and sub branches against perfect alignment. Gaps mark undefined or ambiguous values."
        )

    def _move_frequency(self, value):
        self.frequency.setValue(int(value))
        self._map()

    def _map(self):
        if not self.ready or self.tabs.currentIndex() != 4:
            return
        hz = int(self.map_hz.value())
        self.survey.refresh(hz)
        model = self.plan
        levels = _heat(model, hz)
        self.map_view.display(model.room, model.sources, levels)
        try:
            points = bassopt.points(model)
            message = (
                "First axial modes   ·   "
                + " / ".join(f"{SPEED / (2 * v):.1f}" for v in model.room.dimensions)
                + " Hz (width / length / height)"
            )
        except ValueError as error:
            points = [model.room.seat]
            message = str(error)
        predicted = bass.db(bass.summed(model, [hz], points))[:, 0]
        rows = [
            (name, _db(predicted[j]) if j < len(points) else "—", _db(self.survey.values.get(j)))
            for j, name in enumerate(bassopt.SEATS)
        ]
        populate(self.map_table, rows)
        self.map_info.setText(f"{hz} Hz   ·   Seat {predicted[0]:+.1f} dB")
        self.map_note.setText(message)

    def _busy(self, active):
        editable = not self.pending and not active
        self.tabs.setEnabled(not self.pending)
        self.tabs.tabBar().setEnabled(not active)
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).widget() is not self.search:
                self.tabs.setTabEnabled(i, not active)
        self.open_button.setEnabled(editable)
        self.save.setEnabled(editable)
        self.redo.setEnabled(editable and self.workspace.can_redo)
        self.undo.setEnabled(editable and self.workspace.can_undo)
        self.close_button.setEnabled(not active)

    def _change(self, new):
        if self.pending or self.search.job or new == self.plan:
            return
        self.workspace.change(new)
        self.changed()

    def changed(self):
        self.dirty = True
        self.timer.start(500)
        self._sync()
        self.notice("Draft changed. Use Save as… to keep a copy. No equipment is controlled.")

    def _history(self, forward):
        if forward:
            self.workspace.redo()
        else:
            self.workspace.undo()
        self.changed()

    def _autosave(self):
        self.timer.stop()
        if not self.dirty or self.pending:
            return True
        try:
            bassio.autosave(self.workspace)
        except (ValueError, OSError) as error:
            self.notice(f"Could not store recovery. {error} Save a copy before closing.")
            return False
        return True

    def _fresh(self):
        self.pending = False
        self.banner.hide()
        self._busy(False)
        self.notice("Your next edit replaces the previous recovery draft.")

    def _recover(self):
        try:
            workspace = bassio.recover()
            if workspace is None:
                raise ValueError("The recovery was removed.")
        except (ValueError, OSError) as error:
            self.notice(str(error))
            return
        self._fresh()
        self.workspace = workspace
        self.dirty = True
        self._sync()
        self.notice("Recovered local layouts. Use Save as… to keep a separate copy.")

    def _example(self, index):
        _write(self.examples, 0)
        if self.demo_enabled and index > 0:
            self._clear_imports()
            self._change(tuple(bassio.EXAMPLES.values())[index - 1])

    def _clear_imports(self):
        self.ready = False
        try:
            self.reference.clear()
            self.survey.clear()
        finally:
            self.ready = True

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open bass workspace or Room planner layout", "", "Plans (*.json)"
        )
        if not path:
            return
        try:
            workspace = bassio.load(path)
            if Path(path).resolve() == bassio._draft().resolve():
                raise ValueError("Use Recover on opening Bass management to resume this draft.")
        except (ValueError, OSError, RuntimeError) as error:
            self.notice(str(error))
            return
        if (
            self.dirty
            and QMessageBox.question(
                self,
                "Open workspace?",
                "Replace the current draft and its recovery with the opened workspace?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        discard_draft = self.dirty
        self._clear_imports()
        self.timer.stop()
        self.workspace = workspace
        self.dirty = False
        self._sync()
        try:
            if discard_draft:
                bassio.clear_recovery()
        except (ValueError, OSError):
            self.notice("Opened the workspace. The old recovery could not be cleared.")
            return
        self.notice("Opened a local plan. Use Save as… to save changes to a new file.")

    def save_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save bass workspace", "bass.json", "Workspace (*.json)"
        )
        if not path:
            return
        try:
            bassio.save(path, self.workspace)
        except (ValueError, OSError) as error:
            self.notice(str(error))
            return
        discard_draft = self.dirty
        self.timer.stop()
        self.dirty = False
        self._sync()
        try:
            if discard_draft:
                bassio.clear_recovery()
        except (OSError, ValueError):
            self.notice("Saved the layouts. The recovery could not be cleared.")
            return
        self.notice("Saved layouts and comparisons. Imported measurement files stay separate.")

    def reject(self):
        if self.search.job:
            self.search.cancel()
            return
        if not self._autosave():
            if (
                QMessageBox.question(
                    self,
                    "Close without recovery?",
                    "Unsaved changes will be lost. Close anyway?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
        super().reject()
