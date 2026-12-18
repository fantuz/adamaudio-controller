"""Portable Studio sessions. Every operation except explicit transfer uses a private copy."""

import hashlib
import os
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
)

from .art import db
from .dialogs import button, card, label, row
from .projects import MAX_BYTES, Project, _location
from .reviewui import fit_dialog, summary
from .scenes import Comparison, apply, capture, compare, preview
from .studio import MAX_NAME
from .studiorooms import STYLE, Grid, PairEditor, page, pair_labels
from .timeline import MAX_SECONDS, Cue, Timeline


def _select(title):
    box = QComboBox()
    box.setAccessibleName(title)
    box.setMinimumContentsLength(12)
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.currentTextChanged.connect(box.setToolTip)
    return box


def _fill(box, items, key=None):
    with QSignalBlocker(box):
        box.clear()
        for text, value in items:
            box.addItem(text, value)
        box.setCurrentIndex(max(0, box.findData(key)))
        box.setToolTip(box.currentText())


def _time(seconds):
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def _levels(v):
    return f"{db(v.left)} / {db(v.right)}"


def _flags(v):
    return ("Muted" if v.muted else "Open") + (f" · Dim {v.restore / 2:g}" if v.restore else "")


def _delta(a, b):
    return f"{db(b.left - a.left)} / {db(b.right - a.right)}"


def _describe(scene):
    return ", ".join(dict.fromkeys(m.model for m in scene.members))


def _count(n, unit):
    return f"{n} {unit}" + ("" if n == 1 else "s")


def _signature(path):
    path, exists = _location(path)
    if not exists:
        return None
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("File changed outside Projects. Choose another name.")
    return hashlib.sha256(data).digest()


class ProjectDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Studio projects  ·  ADAM Controller")
        self.setStyleSheet(
            STYLE
            + """
        QScrollArea, QScrollArea > QWidget > QWidget {border:0; background:transparent;}
        QLineEdit#sceneName {min-height:20px;}
        """
        )
        fit_dialog(self, 1020, 665)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        # Studio already holds the writer lock for this local workspace. Never
        # put a recovery draft next to an imported or shared project.
        self.draft_path = owner.path.with_suffix(".project-recovery.json")
        self.draft_hash = None
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.setInterval(350)
        self.draft_timer.timeout.connect(self.autosave)
        self.clock = QElapsedTimer()
        self.run = None
        self.ab = None
        self.rows = []
        self.tabs = QTabWidget()
        self.notice = label("", wrap=True)
        self.notice.setMinimumHeight(32)
        self.file_info = label("", wrap=True)
        self.new = button("From Studio", lambda: self.new_project(False))
        self.example = button("Example", lambda: self.new_project(True))
        self.open = button("Open…", self.open_file)
        self.save = button("Save as…", self.save_file)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(8)
        layout.addLayout(
            row(
                label("Studio projects", "heading"),
                label("DEMO", "pill"),
                None,
                self.new,
                self.example,
                self.open,
                self.save,
            )
        )
        self.banner, recovery = card(True)
        recovery.addWidget(
            label(
                "A local draft is available. Recover it with cues stopped, or start fresh "
                "to replace it on the next edit.",
                wrap=True,
            ),
            1,
        )
        self.fresh = button("Start fresh", self.start_fresh)
        self.recover = button("Recover", self.recover_draft, "primary")
        recovery.addWidget(self.fresh)
        recovery.addWidget(self.recover)
        layout.addWidget(self.banner)
        layout.addWidget(self.file_info)
        for title, widget in (
            ("Scenes", self.build_scenes()),
            ("Timeline", self.build_schedule()),
            ("A/B comparison", self.build_ab()),
            ("Calibration", self.build_calibration()),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(widget)
            self.tabs.addTab(scroll, title)
        layout.addWidget(self.tabs, 1)
        self.keep_draft = button(
            "Keep draft && close",
            self.keep_and_close,
            help_text="Keep local edits for the next session. The timeline will reopen stopped.",
        )
        footer = row(self.notice, self.keep_draft, button("Close", self.reject))
        footer.setStretch(0, 1)
        layout.addLayout(footer)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.reset(Project.from_studio(owner.studio), owner.target.currentData())
        self._offer_draft(self.draft_path.exists())

    def _offer_draft(self, pending):
        self.banner.setVisible(pending)
        for widget in (self.new, self.example, self.save, self.open, self.tabs):
            widget.setEnabled(not pending)

    def start_fresh(self):
        self._offer_draft(False)
        self.notice.setText("Your next edit replaces the earlier recovery draft.")

    def recover_draft(self):
        try:
            signature = _signature(self.draft_path)
            project = Project.load(self.draft_path)
            if not signature or signature != _signature(self.draft_path):
                raise ValueError
        except (OSError, ValueError):
            self.notice.setText("Cannot load this draft. The current project is unchanged.")
            return
        self._offer_draft(False)
        self.reset(project, name="Recovered draft")
        self.dirty = True
        self.draft_hash = signature
        self.file_status()
        self.notice.setText("Recovered with the timeline stopped. Save as… keeps a separate copy.")

    def autosave(self):
        self.draft_timer.stop()
        if not self.dirty:
            return False
        try:
            if self.draft_hash and _signature(self.draft_path) != self.draft_hash:
                raise ValueError
            self.project.save(self.draft_path)
            self.draft_hash = _signature(self.draft_path)
        except (OSError, ValueError):
            self.notice.setText("Could not save the recovery draft. Use Save as… before closing.")
            return False
        return True

    def keep_and_close(self):
        self.stop_run()
        if self.autosave():
            self.ab = None
            super().done(QDialog.Rejected)

    def _clear_draft(self):
        self.draft_timer.stop()
        if self.draft_hash:
            try:
                if _signature(self.draft_path) != self.draft_hash:
                    raise ValueError
                self.draft_path.unlink(missing_ok=True)
            except (OSError, ValueError):
                self.notice.setText("The local recovery draft could not be removed.")
            self.draft_hash = None

    def guarded(self, fn):
        def invoke():
            try:
                fn()
            except ValueError as exc:
                self.notice.setText(str(exc))

        return invoke

    def split_row(self, layout, left, right):
        controls = QBoxLayout(QBoxLayout.LeftToRight)
        controls.setSpacing(8)
        controls.addLayout(left, 1)
        controls.addLayout(right)
        self.rows.append((controls, left, right))
        layout.addLayout(controls)

    def fit_controls(self):
        # Reserve space for dialog margins, the tab frame and a vertical scrollbar.
        available = self.width() - 72
        for controls, left, right in self.rows:
            minimum = left.minimumSize().width() + right.minimumSize().width() + controls.spacing()
            direction = QBoxLayout.TopToBottom if minimum > available else QBoxLayout.LeftToRight
            if controls.direction() != direction:
                controls.setDirection(direction)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "rows"):
            self.fit_controls()

    def build_scenes(self):
        w, layout = page()
        self.target = _select("Project target")
        self.target.currentIndexChanged.connect(self.target_changed)
        self.lower = button("− 0.5 dB", self.control("step", -1))
        self.raise_level = button("+ 0.5 dB", self.control("step", 1))
        self.mute = button("Mute", self.control("mute", True))
        self.unmute = button("Unmute", self.control("mute", False))
        picker = row(label("Target", "kicker"), self.target)
        picker.setStretch(1, 1)
        buttons = row(
            self.lower,
            self.raise_level,
            self.mute,
            self.unmute,
            button("Dim", self.control("dim", True)),
            button("Restore", self.control("dim", False)),
        )
        self.split_row(layout, picker, buttons)
        self.title = QLineEdit()
        self.title.setObjectName("sceneName")
        self.title.setAccessibleName("New scene name")
        self.title.setPlaceholderText("Name the current settings")
        self.title.setMaxLength(MAX_NAME)
        self.capture = button("Capture scene", self.guarded(self.capture_scene), "primary")
        self.saved = _select("Preview scene and select its target")
        self.saved.currentIndexChanged.connect(self.scene_changed)
        self.remove = button("Remove", self.guarded(self.remove_scene))
        fields = row(
            self.title, self.capture, None, label("Preview", "kicker"), self.saved, self.remove
        )
        fields.setStretch(0, 3)
        fields.setStretch(4, 4)
        layout.addLayout(fields)
        self.headline = summary()
        layout.addWidget(self.headline)
        self.grid = Grid(
            "Pair", "Now L / R", "Scene L / R", "Change L / R", "Now", "Scene", "Limit"
        )
        self.grid.currentCellChanged.connect(self.selection)
        self.grid.setMinimumHeight(146)
        layout.addWidget(self.grid, 1)
        self.detail = label("", wrap=True)
        layout.addWidget(self.detail)
        self.edit = button("Pair settings…", self.edit_pair)
        self.undo = button("Undo pair", self.guarded(self.undo_pair))
        self.transfer = button("Copy to Studio…", self.guarded(self.copy_to_studio))
        self.apply = button("Apply to project", self.guarded(self.apply_scene), "primary")
        self.split_row(
            layout, row(self.edit, self.undo, None), row(None, self.transfer, self.apply)
        )
        return w

    def build_schedule(self):
        w, layout = page()
        self.cue_scene = _select("Scheduled scene")
        self.offset = QDoubleSpinBox()
        self.offset.setDecimals(0)
        self.offset.setRange(0, MAX_SECONDS)
        self.offset.setSuffix(" s")
        self.offset.setAccessibleName("Seconds from start")
        self.add = button("Add cue", self.guarded(self.add_cue))
        self.drop = button("Remove cue", self.guarded(self.drop_cue))
        selector = row(label("Scene", "kicker"), self.cue_scene)
        selector.setStretch(1, 1)
        fields = row(
            label("From start"),
            self.offset,
            self.add,
            self.drop,
        )
        self.split_row(layout, selector, fields)
        self.elapsed = summary()
        layout.addWidget(self.elapsed)
        self.cues = Grid("Scene", "Time", "Target", "Pairs", "Status")
        self.cues.setMinimumHeight(130)
        self.cues.currentCellChanged.connect(self.describe_cue)
        layout.addWidget(self.cues, 1)
        self.cue_info = label("", wrap=True)
        layout.addWidget(self.cue_info)
        self.start = button("Start from zero", self.guarded(self.start_run), "primary")
        self.skip = button("Next cue", self.next_cue)
        self.stop = button("Stop", self.stop_run)
        layout.addLayout(
            row(
                label("One run   /   Project only   /   Stop keeps the last settings", wrap=True),
                None,
                self.start,
                self.skip,
                self.stop,
            )
        )
        return w

    def build_ab(self):
        w, layout = page()
        self.a = _select("Scene A")
        self.b = _select("Scene B")
        for field in (self.a, self.b):
            field.currentIndexChanged.connect(self.rebuild_ab)
        fields = row(label("A", "kicker"), self.a, label("B", "kicker"), self.b)
        fields.setStretch(1, 1)
        fields.setStretch(3, 1)
        layout.addLayout(fields)
        self.ab_title = summary()
        layout.addWidget(self.ab_title)
        self.diff = Grid(
            "Pair", "A  L / R", "B  L / R", "B − A", "A state", "B state", "Active L / R"
        )
        self.diff.setMinimumHeight(145)
        layout.addWidget(self.diff, 1)
        layout.addWidget(
            label(
                "Compare the same pairs in dB. Switching uses a temporary copy. Leaving this page discards the comparison without changing project history.",
                wrap=True,
            )
        )
        self.switch_a = button("Switch to A", self.guarded(lambda: self.switch("A")))
        self.switch_b = button("Switch to B", self.guarded(lambda: self.switch("B")))
        self.restore = button("Restore start", self.guarded(lambda: self.switch(None)), "primary")
        layout.addLayout(row(None, self.switch_a, self.switch_b, self.restore))
        return w

    def build_calibration(self):
        w, layout = page()
        self.calibrate = button("Calibrate pair…", self.guarded(self.open_calibration), "primary")
        self.calibration_count = label("Calibration history", "heading")
        layout.addLayout(row(self.calibration_count, None, self.calibrate))
        self.log = Grid("Project pair", "Recorded · UTC", "Event", "Confidence", "Left / Right dB")
        self.log.setAccessibleName("Calibration history, newest first")
        self.log.setMinimumHeight(112)
        self.log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.log.currentCellChanged.connect(self.show_calibration)
        layout.addWidget(self.log, 1)
        self.calibration_summary = summary()
        layout.addWidget(self.calibration_summary)
        self.readings = Grid("Seat", "Band", "Takes", "Before", "Predicted", "Observed")
        self.readings.setAccessibleName("Left minus right per seat and band in dB")
        self.readings.setMinimumHeight(124)
        self.readings.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        layout.addWidget(self.readings, 1)
        self.calibration_detail = label("", wrap=True)
        layout.addWidget(self.calibration_detail)
        return w

    def open_calibration(self):
        from .balanceui import BalanceDialog

        if self.run and self.run.running:
            raise ValueError("Stop the timeline before calibrating.")
        previous = self.project.calibrations
        review = BalanceDialog(self, self.project)
        try:
            review.exec()
        finally:
            review.deleteLater()
        if self.project.calibrations != previous:
            key = self.project.calibrations[-1].pair_id
            with QSignalBlocker(self.target):
                self.target.setCurrentIndex(self.target.findData(key))
            self.changed()
            self.rebuild()
            self.refresh_calibrations()
            self.notice.setText(
                "Calibration recorded in this project. Choose Save as… to keep the history."
            )

    def refresh_calibrations(self):
        records = self.project.calibrations
        self.calibration_count.setText(f"Calibration history   ·   {len(records)}")
        rows = []
        for index in reversed(range(len(records))):
            entry = records[index]
            rows.append(
                (
                    index,
                    self.names[entry.pair_id],
                    entry.when[:-1].replace("T", " "),
                    entry.event.capitalize(),
                    entry.confidence,
                    "—" if entry.blocked else f"{entry.left_db:+.1f} / {entry.right_db:+.1f}",
                )
            )
        with QSignalBlocker(self.log):
            self.log.update_rows(rows, len(records) - 1)
            if rows:
                self.log.selectRow(0)
        self.show_calibration()

    def show_calibration(self):
        key = self.log.key()
        if key is None:
            self.calibration_summary.setText("Start a calibration to compare listening positions.")
            self.readings.update_rows([])
            self.calibration_detail.setText(
                "Only recorded reviews appear here. Viewing them never applies a correction."
            )
            return
        entry = self.project.calibrations[key]

        def level(value):
            return "—" if value is None else f"{value:+.2f}"

        self.calibration_summary.setText(
            f"Worst gap in dB   ·   Before {entry.worst_db:.2f}   /   Predicted {level(entry.predicted_worst_db)}   /   Observed {level(entry.after_worst_db)}"
        )
        rows = []
        for reading in entry.readings:
            for i, name in enumerate(("Bass", "Midrange", "Treble")):
                gap = reading.gaps[i]
                predicted = None if entry.blocked else gap + entry.left_db - entry.right_db
                actual = None if reading.observed is None else reading.observed[i]
                rows.append(
                    (
                        (reading.seat, i),
                        reading.seat,
                        name,
                        str(reading.repeats),
                        level(gap),
                        level(predicted),
                        level(actual),
                    )
                )
        self.readings.update_rows(rows)
        parts = [
            "Simulated" if entry.simulated else "Imported",
            "Mic correction" if entry.corrected else "Uncorrected",
            "Left − Right in dB",
            entry.blocked,
            *entry.warnings,
        ]
        self.calibration_detail.setText("   ·   ".join(filter(None, parts)))

    def confirm_discard(self):
        if self.dirty:
            if (
                QMessageBox.question(
                    self,
                    "Unsaved project",
                    "Discard unsaved changes and their local recovery draft?",
                    QMessageBox.Discard | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Discard
            ):
                return False
            self._clear_draft()
        return True

    def done(self, result):
        self.stop_run()
        if self.confirm_discard():
            self.ab = None
            super().done(result)

    def reset(self, project, target=None, name="Studio copy", example=False):
        self.draft_timer.stop()
        self.source = None
        self.project = project
        self.studio = project.studio
        self.name = name
        self.dirty = example
        self.names = pair_labels(self.studio)
        self.targets = {r.id: "Room · " + r.name for r in self.studio.rooms}
        self.targets.update({g.id: "Group · " + g.name for g in self.studio.groups})
        self.targets.update({k: "Pair · " + v for k, v in self.names.items()})
        self.run = None
        self.ab = None
        self.title.clear()
        self.offset.setValue(0)
        _fill(self.target, [(text, k) for k, text in self.targets.items()], target)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        self.rebuild(example=example)
        self.refresh_calibrations()
        self.notice.setText(
            "Working on a separate copy. The timeline is stopped. Only Copy to Studio can change Studio."
        )
        if example:
            self.draft_timer.start()

    def file_status(self):
        p = self.project
        self.keep_draft.setEnabled(self.dirty)
        self.file_info.setText(
            f"{self.name}   ·   {_count(len(self.studio.rooms), 'room')}   /   {_count(len(self.studio.groups), 'group')}   /   {_count(len(p.scenes), 'scene')}   /   {_count(len(p.cues), 'cue')}"
            + ("   ·   Unsaved changes" if self.dirty else "")
        )

    def changed(self):
        self.dirty = True
        self.file_status()
        if not self.draft_timer.isActive():
            self.draft_timer.start()

    def new_project(self, example):
        if not self.confirm_discard():
            return
        target = self.owner.target.currentData()
        p = Project.from_studio(self.owner.studio)
        if example:
            normal = capture(p.studio, target, "Reference")
            # Leave the working mix untouched while preparing a second scene.
            quiet = Project.from_studio(p.studio).studio
            if min(min(m.levels.left, m.levels.right) for m in normal.members) >= -34:
                for _ in range(6):
                    quiet.apply(target, "step", -1)
            else:
                quiet.apply(target, "mute", not normal.members[0].levels.muted)
            alternate = capture(quiet, target, "Evening")
            p.add(normal)
            p.add(alternate)
            p.set_cues((Cue(0, normal.id), Cue(5, alternate.id), Cue(10, normal.id)))
        self.reset(p, target, "Example" if example else "Studio copy", example)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Studio project", "", "Studio project (*.json)"
        )
        if not path:
            return
        try:
            signature = _signature(path)
            if Path(os.path.abspath(path)) == self.draft_path.absolute():
                raise ValueError("Reopen Projects and choose Recover to resume this draft.")
            p = Project.load(path)
            if not signature or signature != _signature(path):
                raise ValueError("File changed while loading. Try again.")
        except (OSError, RuntimeError, ValueError) as exc:
            self.notice.setText(f"{exc} Current project retained.")
            return
        if self.confirm_discard():
            self.reset(p, p.scenes[0].target_id if p.scenes else None, Path(path).name)
            self.source = Path(os.path.abspath(path)), signature

    def save_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Studio project", "studio-project.json", "Studio project (*.json)"
        )
        if not path:
            return
        try:
            dest, exists = _location(Path(os.path.abspath(path)))
            if dest in (self.owner.path.absolute(), self.draft_path.absolute()):
                raise ValueError("Choose a separate project file.")
            if exists and self.source != (dest, _signature(dest)):
                raise ValueError(
                    "This file is different or changed outside Projects. Choose a new name."
                )
            self.project.save(dest)
            self.source = dest, _signature(dest)
        except (OSError, RuntimeError, ValueError) as exc:
            self.notice.setText(str(exc))
            return
        self.name = Path(path).name
        self.dirty = False
        self.file_status()
        self.notice.setText(
            "Saved locally. Project files contain room names, local IDs, settings, undo and any calibration history."
        )
        self._clear_draft()

    def rebuild(self, example=False):
        self.file_status()
        p = self.project
        items = [(s.name, s.id) for s in p.scenes]
        for box in (self.cue_scene, self.a, self.b):
            _fill(box, items, box.currentData())
        if len(items) > 1 and self.a.currentIndex() == self.b.currentIndex():
            with QSignalBlocker(self.b):
                self.b.setCurrentIndex(1 if self.a.currentIndex() == 0 else 0)
        self.target_changed(p.scenes[-1].id if example else None)
        self.clear_run()
        self.rebuild_ab()

    def target_changed(self, selected=None):
        key = self.target.currentData()
        matching = [s.id for s in self.project.scenes if s.target_id == key]
        keep = selected if isinstance(selected, str) else self.saved.currentData()
        if keep not in matching:
            keep = matching[0] if matching else None
        items = [
            (s.name + "   /   " + self.targets[s.target_id], s.id) for s in self.project.scenes
        ]
        if not matching:
            items.insert(0, ("No scene for this target", None))
        _fill(self.saved, items, keep)
        self.render_preview()

    def scene_changed(self):
        if self.saved.currentData():
            scene = self.project.scene(self.saved.currentData())
            if scene.target_id != self.target.currentData():
                self.target.setCurrentIndex(self.target.findData(scene.target_id))
                self.notice.setText("Target updated to match the selected scene.")
                return
        self.render_preview()

    def render_preview(self):
        self.expected = None
        key = self.target.currentData()
        pairs = self.studio.targets(key)
        scene = self.project.scene(self.saved.currentData()) if self.saved.currentData() else None
        members = {m.pair_id: m.levels for m in scene.members} if scene else {}
        rows = []
        changes = 0
        hazards = set()
        for p in pairs:
            v = p.current
            dest = members.get(p.id)
            if dest:
                changes += int(
                    (v.left, v.right, v.muted, v.restore)
                    != (dest.left, dest.right, dest.muted, dest.restore)
                )
                if max(dest.left - v.left, dest.right - v.right) > 0:
                    hazards.add("Level increase")
                if v.muted and not dest.muted:
                    hazards.add("Unmute")
            rows.append(
                (
                    p.id,
                    self.names[p.id],
                    _levels(v),
                    _levels(dest) if dest else "—",
                    _delta(v, dest) if dest else "—",
                    _flags(v),
                    _flags(dest) if dest else "—",
                    db(v.ceiling),
                )
            )
        self.grid.update_rows(rows)
        self.selection()
        title = "Adjust the target, then capture a named scene. All levels are in dB."
        if scene:
            try:
                self.expected = preview(self.studio, scene)
                title = f"{changes} of {_count(len(pairs), 'pair')} would change   ·   dB"
                if hazards:
                    title += "   ·   " + " / ".join(sorted(hazards))
            except ValueError as exc:
                title = "Blocked   ·   " + str(exc)
        self.headline.setText(title)
        self.remove.setEnabled(bool(scene))
        self.apply.setEnabled(bool(self.expected and changes))
        self.transfer.setEnabled(bool(self.expected))

    def selection(self):
        key = self.grid.key()
        if key:
            pair = self.studio.pair(key)
            self.undo.setEnabled(bool(pair.history))
            self.detail.setText(
                f"{self.names[key]}   ·   ID {key[:8]}   ·   "
                + (pair.history[-1] if pair.history else "No earlier changes")
            )

    def control(self, action, value):
        def change():
            self.studio.apply(self.target.currentData(), action, value)
            self.mutated()

        return self.guarded(change)

    def mutated(self):
        self.changed()
        self.render_preview()
        self.notice.setText("Project copy updated. Studio and physical monitors are unchanged.")

    def edit_pair(self):
        key = self.grid.key()
        editor = PairEditor(self, self.studio, self.studio.pair(key), self.names[key])
        if editor.exec():
            self.mutated()
        editor.deleteLater()

    def undo_pair(self):
        self.studio.undo(self.grid.key())
        self.mutated()

    def capture_scene(self):
        scene = capture(self.studio, self.target.currentData(), self.title.text())
        self.project.add(scene)
        self.title.clear()
        self.changed()
        self.rebuild()
        self.target_changed(scene.id)
        self.notice.setText("Scene captured. Change settings and capture another scene to compare.")

    def remove_scene(self):
        scene = self.project.scene(self.saved.currentData())
        self.project.remove(scene.id)
        self.changed()
        self.rebuild()
        self.notice.setText("Scene removed from this project.")

    def apply_scene(self):
        scene = self.project.scene(self.saved.currentData())
        apply(self.studio, scene, self.expected)
        self.mutated()

    def copy_to_studio(self):
        scene = self.project.scene(self.saved.currentData())
        dest = self.owner.studio
        expected = preview(dest, scene)
        rows = []
        for a, b in zip(expected.members, scene.members):
            rows.append(
                f"{self.owner.names[a.pair_id]}   ·   {a.pair_id[:8]}\n"
                f"{_levels(a.levels)}  {_flags(a.levels)}   →   {_levels(b.levels)}  {_flags(b.levels)}"
            )
        question = QMessageBox(self)
        question.setTextFormat(Qt.PlainText)
        question.setWindowTitle("Review Studio changes")
        question.setText(
            "Apply this scene to the local Demo Studio and save it? Check levels and mute before continuing."
        )
        question.setInformativeText(
            "L / R in dB   ·   "
            + _count(len(rows), "pair")
            + "\n"
            + "\n".join(rows[:3])
            + ("\nSee details for all affected pairs." if len(rows) > 3 else "")
        )
        question.setDetailedText("\n\n".join(rows))
        question.setStandardButtons(QMessageBox.Apply | QMessageBox.Cancel)
        question.setDefaultButton(QMessageBox.Cancel)
        if question.exec() == QMessageBox.Apply:
            changed = apply(dest, scene, expected)
            self.owner.changed()
            self.notice.setText(
                "Studio save failed. Use Retry save in Studio."
                if self.owner.dirty
                else f"Updated {_count(len(changed), 'pair')} in Demo Studio. Each changed pair can be undone."
            )

    def tab_changed(self, index):
        self.fit_controls()
        self.ab = None
        if index == 0:
            self.render_preview()
        elif index == 2:
            self.rebuild_ab()
        elif index == 3:
            self.refresh_calibrations()
        self.notice.setText(
            (
                "Only Copy to Studio changes the local Demo Studio.",
                "Cues run once at the listed times. Start from zero to begin.",
                "Temporary comparison. Project levels and undo history stay unchanged.",
                "History belongs to this project. Predicted gaps are estimates. Only observed gaps use follow-up readings.",
            )[index]
        )

    def add_cue(self):
        cue = Cue(int(self.offset.value()), self.cue_scene.currentData())
        self.project.set_cues(tuple(sorted((*self.project.cues, cue), key=lambda c: c.seconds)))
        self.changed()
        self.clear_run()
        self.cues.selectRow(self.project.cues.index(cue))
        self.offset.setValue(min(MAX_SECONDS, cue.seconds + 5))

    def drop_cue(self):
        key = self.cues.key()
        self.project.set_cues(tuple(c for c in self.project.cues if c.seconds != key))
        self.changed()
        self.clear_run()

    def clear_run(self):
        self.run = None
        self.seconds = 0
        # Scene, time and target columns are immutable for the entire run.
        rows = []
        for cue in self.project.cues:
            s = self.project.scene(cue.scene_id)
            rows.append(
                (
                    cue.seconds,
                    s.name,
                    _time(cue.seconds),
                    self.targets[s.target_id],
                    str(len(s.members)),
                    "Waiting",
                )
            )
        self.cues.update_rows(rows)
        self.describe_cue()
        self.render_clock()
        self.run_controls(False)

    def render_clock(self):
        active = bool(self.run and self.run.running)
        offset = self.run.index if self.run else 0
        total = len(self.project.cues)
        state = "Running" if active else "Complete" if total and offset == total else "Stopped"
        self.elapsed.setText(
            f"{_time(self.seconds)}   ·   {state}   /   {offset} of {_count(total, 'cue')}"
        )

    def cue_status(self, row, status):
        cell = self.cues.item(row, self.cues.columnCount() - 1)
        if cell.text() != status:
            cell.setText(status)
            cell.setToolTip(status)

    def run_controls(self, active):
        total = len(self.project.cues)
        for widget in (self.new, self.example, self.open, self.save, self.offset, self.cue_scene):
            widget.setEnabled(not active)
        for i in (0, 2, 3):
            self.tabs.setTabEnabled(i, not active)
        self.stop.setEnabled(active)
        self.skip.setEnabled(active)
        self.start.setEnabled(bool(total and not active))
        self.drop.setEnabled(bool(total and not active))
        self.add.setEnabled(bool(self.project.scenes and not active))

    def describe_cue(self):
        item = self.cues.currentRow()
        if 0 <= item < len(self.project.cues):
            s = self.project.scene(self.project.cues[item].scene_id)
            self.cue_info.setText(
                f"{s.name}   ·   {_describe(s)}   ·   "
                + "  /  ".join(
                    f"{self.names[m.pair_id]}  {_levels(m.levels)}  {_flags(m.levels)}"
                    for m in s.members
                )
            )
        else:
            self.cue_info.setText(
                "Capture scenes on the Scenes page or choose Example to try a 10-second run."
            )

    def start_run(self):
        previous = self.run.index if self.run else 0
        self.run = Timeline(self.studio, self.project.scenes, self.project.cues)
        for i in range(previous):
            self.cue_status(i, "Waiting")
        self.follow = self.cues.currentRow() == 0
        self.run_controls(True)
        self.cue_status(0, "Next")
        self.seconds = 0
        self.origin = 0
        self.clock.start()
        self.timer.start()
        self.notice.setText("Timeline running in this project. No playback or physical control.")
        self.advance(0)

    def tick(self):
        if self.run and self.run.running:
            now = self.origin + self.clock.elapsed() // 1000
            if now > self.seconds:
                self.advance(now)

    def next_cue(self):
        if self.run and self.run.running:
            self.clock.restart()
            self.origin = self.project.cues[self.run.index].seconds
            self.advance(self.origin)

    def advance(self, seconds):
        self.seconds = seconds
        index = self.run.index
        try:
            self.run.advance(seconds)
        except ValueError as exc:
            self.notice.setText(f"Stopped. {exc}")
        if self.run.index != index:
            self.changed()
            for i in range(index, self.run.index):
                self.cue_status(i, "Applied")
            if self.run.running:
                self.cue_status(self.run.index, "Next")
            # Follow the playhead until the user starts reviewing another cue.
            if self.cues.hasFocus() or self.cues.currentRow() != max(0, index - 1):
                self.follow = False
            if self.follow:
                self.cues.selectRow(self.run.index - 1)
        if not self.run.running:
            self.finish_run()
            if self.run.index == len(self.project.cues):
                self.notice.setText("Run complete. Review the final project levels in Scenes.")
        else:
            self.render_clock()

    def finish_run(self):
        self.timer.stop()
        if self.run.index < len(self.project.cues):
            self.cue_status(self.run.index, "Waiting")
        self.run_controls(False)
        self.render_clock()

    def stop_run(self):
        if self.run and self.run.running:
            self.run.stop()
            self.finish_run()
            self.notice.setText("Stopped. Starting again runs the sequence from zero.")

    def rebuild_ab(self):
        self.ab = None
        try:
            if not self.a.currentData() or self.a.currentData() == self.b.currentData():
                raise ValueError("Choose two different scenes for the same pairs.")
            a, b = (self.project.scene(box.currentData()) for box in (self.a, self.b))
            self.scratch = Project.from_studio(self.studio).studio
            self.ab = Comparison(self.scratch, a, b)
            self.matched = compare(self.scratch, a, b)
        except ValueError as exc:
            self.ab_title.setText(str(exc))
            self.diff.update_rows([])
        self.switch_a.setEnabled(bool(self.ab))
        self.switch_b.setEnabled(bool(self.ab))
        self.render_ab()

    def switch(self, side):
        if side:
            self.ab.switch(side)
        else:
            self.ab.restore()
        self.render_ab()

    def render_ab(self):
        self.restore.setEnabled(bool(self.ab and self.ab.active))
        if not self.ab:
            return
        active = self.ab.active or "Start"
        self.ab_title.setText(
            f"Active   /   {active}    ·    {_count(len(self.matched), 'matched pair')}    ·    B minus A in dB"
        )
        self.diff.update_rows(
            [
                (
                    a.pair_id,
                    self.names[a.pair_id],
                    _levels(a.levels),
                    _levels(b.levels),
                    _delta(a.levels, b.levels),
                    _flags(a.levels),
                    _flags(b.levels),
                    _levels(self.scratch.pair(a.pair_id).current)
                    + "  "
                    + _flags(self.scratch.pair(a.pair_id).current),
                )
                for a, b in self.matched
            ]
        )
