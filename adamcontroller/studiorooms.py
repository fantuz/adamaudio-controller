"""A self-contained multi-room Demo. Only Studio Lab owns loopback speaker endpoints."""

from pathlib import Path

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .art import db
from .audit import load_evidence
from .desktopcontrols import ChoiceBox, ScrollForm, stable_scrollbar
from .dialogs import button, card, label, row
from .firmware import build_time
from .history import _default_path
from .lab import BUILDS
from .presets import _checksum
from .reviewui import fit_dialog
from .studio import MAX_NAME, PAIR_MODELS, SUB_MODELS, Studio
from .studioauto import StudioAutomation
from .studiolab import StudioLab
from .studiorecovery import has_history, protected_save

STYLE = """
QTabWidget::pane { border: 0; }
QTabBar::tab { padding: 10px 14px; color: #b8c6d9; font-weight: 600;
    border-bottom: 2px solid #2b323d; }
QTabBar::tab:selected { color: #70ebc2; border-bottom-color: #70ebc2; }
QTabBar::tab:hover { background: #1b2029; }
QTableWidget, QListWidget, QLineEdit {
    background: #171c24; alternate-background-color: #1b212b;
    border: 1px solid #313b49; border-radius: 6px; selection-background-color: #24544f;
    selection-color: #ffffff; }
QLineEdit { padding: 6px; }
QDoubleSpinBox QLineEdit, QSpinBox QLineEdit { padding: 0; border: none; background: transparent; }
QHeaderView::section { color: #abbace; background: #222b38; border: 0; padding: 7px;
    font-size: 12px; font-weight: 600; }
QTableWidget::item { padding: 3px; }
QListWidget::item { padding: 6px; }
"""


class Grid(QTableWidget):
    """Keep selection, focus and scroll position during telemetry updates."""

    def __init__(self, *columns):
        super().__init__(0, len(columns))
        self.setHorizontalHeaderLabels(columns)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setTabKeyNavigation(False)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(31)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setMinimumSectionSize(58)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.keys = []

    def update_rows(self, rows, select=None):
        previous = self.key()
        self.keys = [k for k, *_ in rows]
        self.setRowCount(len(rows))
        for i, (_, *cells) in enumerate(rows):
            for j, text in enumerate(cells):
                cell = self.item(i, j)
                if cell is None:
                    cell = QTableWidgetItem()
                    self.setItem(i, j, cell)
                if text != cell.text():
                    cell.setText(text)
                    cell.setToolTip(text)
                    if text in (
                        "Muted",
                        "Dim",
                        "At limit",
                        "Offline",
                        "Replaced",
                        "No trim",
                        "Drift",
                        "Check",
                    ):
                        cell.setForeground(QColor("#ffbe7e"))
                    elif text in ("Ready", "Online", "In target", "Match"):
                        cell.setForeground(QColor("#70ebc2"))
                    else:
                        cell.setForeground(QColor("#edf2f9"))
        key = previous if select is None else select
        if self.keys and (key != self.key() or self.currentRow() < 0):
            self.selectRow(self.keys.index(key) if key in self.keys else 0)

    def key(self):
        i = self.currentRow()
        return self.keys[i] if 0 <= i < len(self.keys) else None


def level_box(title, value):
    box = QDoubleSpinBox()
    box.setAccessibleName(title)
    box.setDecimals(1)
    box.setRange(-20, 6)
    box.setSingleStep(0.5)
    box.setSuffix(" dB")
    box.setValue(value / 2)
    return box


class Editor(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.box = QVBoxLayout(self)
        self.box.setSpacing(12)
        self.box.addWidget(label(title, "heading"))
        self.form = QFormLayout()
        self.box.addLayout(self.form)
        self.warn = label("", wrap=True)
        self.warn.hide()
        self.box.addWidget(self.warn)
        self.save = button("Save", self.accept, "primary")
        self.box.addLayout(row(None, button("Cancel", self.reject), self.save))

    def accept(self):
        try:
            self.result_id = self.commit()
        except ValueError as exc:
            self.warn.setText(str(exc))
            self.warn.show()
            return
        super().accept()


class SetupEditor(Editor):
    def __init__(self, parent, studio, mode, room=None):
        super().__init__(parent, mode)
        self.mode, self.studio, self.room = mode, studio, room
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_NAME)
        if room:
            self.name.setText(room.name if mode == "Rename room" else room.name + " copy")
            self.name.selectAll()
        self.form.addRow("Name", self.name)
        if mode == "New room":
            self.pickers = []
            for title, options in (
                ("Stereo pair A", PAIR_MODELS),
                ("Stereo pair B", ("None", *PAIR_MODELS)),
                ("Subwoofer 1", ("None", *SUB_MODELS)),
                ("Subwoofer 2", ("None", *SUB_MODELS)),
            ):
                box = ChoiceBox(title)
                box.addItems(options)
                self.form.addRow(title, box)
                self.pickers.append(box)
            self.pickers[0].setCurrentText("A7V")
            self.form.addRow(label("Subwoofers are read-only and excluded from groups."))
        elif mode == "New group":
            self.members = QListWidget()
            self.members.setAccessibleName("Include stereo pairs")
            for key, text in pair_labels(studio).items():
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, key)
                item.setCheckState(Qt.Unchecked)
                self.members.addItem(item)
            self.form.addRow(label("Include stereo pairs", "kicker"))
            self.form.addRow(self.members)

    def commit(self):
        name = self.name.text()
        if self.mode == "New room":
            models = [w.currentText() for w in self.pickers]
            return self.studio.add_room(
                name, [m for m in models[:2] if m != "None"], [m for m in models[2:] if m != "None"]
            ).id
        if self.mode == "New group":
            items = (self.members.item(i) for i in range(self.members.count()))
            return self.studio.add_group(
                name, [x.data(Qt.UserRole) for x in items if x.checkState() == Qt.Checked]
            ).id
        if self.mode == "Rename room":
            return self.studio.rename(self.room.id, name).id
        return self.studio.duplicate(self.room.id, name).id


class PairEditor(Editor):
    def __init__(self, parent, studio, pair, title):
        super().__init__(parent, "Pair settings")
        self.studio, self.pair = studio, pair
        self.before = pair.current
        self.form.addRow(label(title, wrap=True))
        self.fields = []
        for title, value in (("Left", pair.left), ("Right", pair.right), ("Ceiling", pair.ceiling)):
            box = level_box(title, value)
            self.form.addRow(title, box)
            self.fields.append(box)
        self.form.addRow(label("Use half-dB steps. Saving cancels this pair’s Dim restore point."))
        self.history = QListWidget()
        self.history.addItems(list(reversed(pair.history)) or ["No previous changes"])
        self.form.addRow(label("History   /   newest first", "kicker"))
        self.form.addRow(self.history)

    def commit(self):
        if self.pair.current != self.before:
            raise ValueError("This pair changed. Cancel and review the latest levels.")
        values = [f.value() * 2 for f in self.fields]
        if not all(v.is_integer() for v in values):
            raise ValueError("Use 0.5 dB increments.")
        self.studio.configure(self.pair.id, *map(int, values))
        return self.pair.id


def pair_labels(studio):
    return {
        p.id: f"{r.name}   ·   {chr(65 + i)}   {p.model}"
        for r in studio.rooms
        for i, p in enumerate(r.pairs)
    }


def state(pair):
    return "Muted" if pair.muted else "Dim" if pair.dimmed else "Ready"


def layout_name(room):
    return ("A/B  " if len(room.pairs) == 2 else "") + f"2.{len(room.subs)}"


def page():
    view = QWidget()
    layout = QVBoxLayout(view)
    layout.setContentsMargins(1, 12, 1, 1)
    layout.setSpacing(10)
    return view, layout


class Speakers(QWidget):
    """Per-slot inspection hints and optional, session-only Explorer evidence."""

    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.snapshots = {}
        self.models = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(1, 12, 1, 1)
        self.summary = label("", "heading")
        self.table = Grid(
            "Room", "Slot", "Model", "Target", "Demo dB", "State", "Lab link", "Sync", "Firmware"
        )
        self.table.currentCellChanged.connect(self.details)
        self.info = label("", wrap=True)
        self.info.setMinimumHeight(44)
        self.clear = button("Detach", lambda: self.attach(None), "bar")
        self.profile = button("Capabilities…", self.capabilities)
        box.addLayout(
            row(
                self.summary,
                None,
                self.profile,
                button("Attach Explorer report…", self.browse),
                self.clear,
            )
        )
        box.addWidget(self.table, 1)
        box.addWidget(self.info)
        box.addWidget(
            label(
                "Sync compares Studio trim and mute with the lab copy. Firmware shows the attached file first, then the simulated A7V build."
            )
        )

    def capabilities(self):
        key = self.table.key()
        model = self.models[key]
        report = self.snapshots.get(key)
        dialog = QDialog(self)
        dialog.setWindowTitle("Speaker capabilities")
        dialog.resize(660, 444)
        layout = QVBoxLayout(dialog)
        layout.addLayout(row(label(model, "heading"), label("PROFILE", "pill"), None))
        layout.addWidget(
            label(
                "Studio permissions are fixed. Saved Explorer readings never grant control.",
                wrap=True,
            )
        )
        table = Grid("Capability", "Scope", "Value")
        rows = []

        def add(name, scope, value):
            rows.append((len(rows), name, scope, value))

        sub = model in SUB_MODELS
        add("Group control", "Studio", "Excluded" if sub else "Trim, mute, Dim")
        add("Transport", "Lab", "TCP inspection only" if sub else "UDP readback and control")
        if sub:
            add("Filter inspection", "Explorer", "Frequency, shape, order, enabled")
            add("Acoustic crossover", "Measurement", "Unknown")
        else:
            pair = self.studio.pair(key[0])
            add("Level / ceiling", "Demo", f"−20 to {db(pair.ceiling)} dB in 0.5 dB steps")
            add("State refresh", "Controller", "Events + polling" if model == "A7V" else "Polling")
            add(
                "Application build query",
                "Controller",
                "Available" if model == "A7V" else "Unknown",
            )
        if report:
            for (section, name), value in report.values.items():
                if section != "Reads" or value != "OK":
                    add(name, section, str(value))
        table.update_rows(rows)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        layout.addWidget(table, 1)
        layout.addLayout(
            row(
                label(
                    "Attached report   ·   " + ("synthetic" if report.simulated else "device")
                    if report
                    else "No Explorer report attached"
                ),
                None,
                button("Done", dialog.accept),
            )
        )
        dialog.exec()
        dialog.deleteLater()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Review a saved Explorer report", "", "JSON (*.json)"
        )
        if path:
            try:
                self.attach(load_evidence(path))
            except (ValueError, OSError, KeyError, TypeError, OverflowError) as exc:
                self.info.setText(f"Report rejected. {exc}")

    def attach(self, evidence):
        key = self.table.key()
        if evidence is None:
            self.snapshots.pop(key, None)
        elif evidence.model != self.models[key]:
            raise ValueError("Choose a report matching the selected speaker model.")
        else:
            self.snapshots[key] = evidence
        self.refresh(self.selected, self.links, self.lab)

    def details(self):
        key = self.table.key()
        model = self.models.get(key)
        evidence = self.snapshots.get(key)
        self.clear.setEnabled(bool(evidence))
        if not model:
            self.info.clear()
            return
        if model in SUB_MODELS:
            text = "Read-only TCP inspection   ·   No group writes. Inspect filter ranges and enabled state in Lab."
        elif model == "A7V":
            text = "A7V   ·   Linked trim, mute and Dim   ·   Application build distinct from bootloader."
        else:
            text = "A Series   ·   Linked trim, mute and Dim   ·   Live capability checks remain experimental."
        if evidence:
            source = "Synthetic" if evidence.simulated else "Saved device"
            reads = [v for (area, _), v in evidence.values.items() if area == "Reads"]
            status = "partial" if evidence.partial else "enumerated"
            text += (
                f"\n{source} report   ·   {evidence.captured.date()}   ·   {status}   ·   "
                f"{reads.count('OK')} / {len(reads)} reads OK. Model match only. Identity unverified."
            )
        self.info.setText(text)

    def refresh(self, selected, links, lab):
        self.selected, self.links, self.lab = selected, links, lab
        rows = []
        self.models = {}

        def add(key, room, slot, model, target, level, condition, connection):
            self.models[key] = model
            report = self.snapshots.get(key)
            firmware = "Unknown"
            sync = "—"
            if lab and key[0] in lab.pairs:
                device = lab.pairs[key[0]][key[1]]
                data = device.peer.snapshot()
                values = data["values"]
                pair = self.studio.pair(key[0])
                sync = "Check"
                if connection == "Online":
                    match = db(values["level"]) == level and (values["mute"] == 5) == pair.muted
                    sync = "Match" if match else "Drift"
                    build = BUILDS.get(data["faults"].firmware)
                    if model == "A7V" and build is not None:
                        firmware = f"Lab {build_time(build).date()}"
            if report:
                build = report.values.get(("Firmware", "Application build"))
                firmware = ("Sim " if report.simulated else "File ") + (
                    build[:10] if build else "unknown"
                )
            rows.append(
                (key, room.name, slot, model, target, level, condition, connection, sync, firmware)
            )

        for room in self.studio.rooms:
            for i, pair in enumerate(room.pairs):
                for j, value in enumerate((pair.left, pair.right)):
                    key = (pair.id, j)
                    add(
                        key,
                        room,
                        "AB"[i] + " · " + "LR"[j],
                        pair.model,
                        "In target" if pair.id in selected else "—",
                        db(value),
                        "At limit" if value == pair.ceiling and not pair.muted else state(pair),
                        links.get(pair.id, ("Off", "Off"))[j],
                    )
            for j, model in enumerate(room.subs):
                add(
                    (room.id, j),
                    room,
                    f"Sub {j + 1}",
                    model,
                    "—",
                    "—",
                    "Read only",
                    links.get(room.id, ("Off", "Off"))[j],
                )
        self.snapshots = {k: v for k, v in self.snapshots.items() if k in self.models}
        self.table.update_rows(rows)
        self.details()
        self.summary.setText(f"{len(rows)} devices   ·   {len(self.studio.rooms)} rooms")


class StudioDialog(QDialog):
    def __init__(self, parent=None, path=None, *, recovery_digest=None):
        super().__init__(parent)
        self.recovered = recovery_digest is not None
        self.setWindowTitle(
            "ADAM Controller   ·   Studio" + ("   ·   Recovered copy" if self.recovered else "")
        )
        self.setStyleSheet(STYLE)
        self.path = Path(path) if path else _default_path().with_name("studio.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(self.path) + ".lock")
        if not self.lock.tryLock(0):
            raise ValueError("Studio is already open or the data folder is locked.")
        try:
            self.closed = self.dirty = False
            if not self.path.exists() and not self.recovered and not has_history(self.path):
                self.studio = Studio()
                self.studio.save(self.path)
            else:
                try:
                    self.studio = Studio.load(self.path)
                except ValueError:
                    if self.recovered:
                        raise
                    from .studiorecoveryui import RecoveryPanel

                    self.studio = None
                    self.recovery = RecoveryPanel(self, self.path, None)
                    return
            self.saved_digest = _checksum(self.studio.document())
            if self.recovered and (self.path.is_symlink() or self.saved_digest != recovery_digest):
                raise ValueError("Copy changed. Review it again using Browse.")
            self.build()
        except Exception:
            self.lock.unlock()
            raise

    def build(self):
        fit_dialog(self, 979, 638)
        self.body = ScrollForm(self)
        stable_scrollbar(self.body)
        layout = self.body.form
        layout.setContentsMargins(12, 18, 12, 0)
        layout.setSpacing(10)
        self.target = ChoiceBox("Studio target")
        self.target.setMinimumWidth(264)
        self.target.setMinimumContentsLength(24)
        self.target.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        self.target.currentIndexChanged.connect(self.switch)
        self.tabs = QTabWidget()
        self.message = label("", wrap=True)
        self.message.setMinimumHeight(32)
        self.save = button("Retry save", self.persist)
        self.save.hide()
        self.automation = StudioAutomation(self.studio)
        self.automation.changed.connect(self.changed)
        self.automation.rehearse.connect(self.open_rehearsal)
        self.lab = StudioLab(self.studio)
        self.lab.table.setTabKeyNavigation(False)
        self.speakers = Speakers(self.studio)
        self.lab.status_changed.connect(self.inventory)
        self.projects = button("Studio projects…", self.open_projects)
        self.match = button(
            "Stereo match…",
            self.open_match,
            help_text="Plan and rehearse a stereo trim using the selected Demo pair.",
        )
        self.backups = button("Studio backups…", self.open_backups)
        self.backups.setVisible(not self.recovered)
        layout.addLayout(
            row(
                label("Studio", "heading"),
                label("DEMO COPY" if self.recovered else "DEMO", "pill"),
                self.match,
                self.projects,
                self.backups,
                None,
                label("TARGET", "kicker"),
                self.target,
            )
        )
        layout.addWidget(self.tabs, 1)
        self.tabs.addTab(self.controls(), "Control")
        self.tabs.addTab(self.management(), "Rooms")
        self.tabs.addTab(self.speakers, "Speakers")
        self.tabs.addTab(self.calibration(), "Calibration")
        self.tabs.addTab(self.automation, "Automation")
        self.tabs.addTab(self.lab, "Lab")
        self.done_button = button("Done", self.accept, "primary")
        footer = row(self.message, self.save, self.done_button)
        footer.setContentsMargins(12, 0, 12, 16)
        footer.setStretch(0, 1)
        # Keep save failures, Retry and Done visible while the workspace scrolls.
        self.layout().setSpacing(10)
        self.layout().addLayout(footer)
        self.rebuild(self.studio.rooms[0].id)
        from .studioqualificationui import StudioQualification

        self.workflow = StudioQualification(self)
        self.tabs.addTab(self.workflow, "Review")
        self.tabs.currentChanged.connect(self._tab_changed)
        order = (
            self.workflow.grid,
            self.workflow.open,
            self.workflow.reviewed,
            self.workflow.attention,
            self.workflow.clear,
            self.workflow.capture,
            self.workflow.verify,
            self.workflow.checks,
            self.workflow.export_json,
            self.workflow.export_html,
            self.done_button,
        )
        self.setTabOrder(self.tabs, order[0])
        for before, after in zip(order, order[1:]):
            self.setTabOrder(before, after)

    def _tab_changed(self, index):
        if self.tabs.widget(index) is not self.workflow:
            return
        active = self.automation.gateway is not None or self.lab.lab is not None
        self.automation.stop()
        self.lab.stop()
        self.inventory()
        if active:
            self.workflow.notice.setText(
                "Lab and automation stopped before the offline software review."
            )

    def open_projects(self):
        from .projectui import ProjectDialog

        self._open_tool(ProjectDialog, "Studio projects")

    def open_backups(self):
        from .studiorecoveryui import RecoveryDialog

        self._open_tool(RecoveryDialog, "Studio backups")

    def open_rehearsal(self):
        from .rehearsalui import RehearsalDialog

        self._open_tool(RehearsalDialog, "automation rehearsal")

    def open_match(self):
        from .matchui import MatchDialog

        self._open_tool(MatchDialog, "stereo match")

    def open_balance(self):
        from .projectui import ProjectDialog

        def calibration_project(owner):
            dialog = ProjectDialog(owner)
            dialog.tabs.setCurrentIndex(3)
            return dialog

        self._open_tool(calibration_project, "calibration history")

    def open_verification_plan(self):
        from .verificationplanui import VerificationPlanDialog

        self._open_tool(lambda owner: VerificationPlanDialog(owner, demo=True), "verification plan")

    def _open_tool(self, dialog_type, title="Studio tool"):
        self.automation.stop()
        self.lab.stop()
        if hasattr(self, "workflow"):
            self.workflow.begin_handoff(title)
        dialog = dialog_type(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
            self.refresh()
            if hasattr(self, "workflow"):
                self.workflow.finish_handoff()
            if not self.dirty:
                self.message.setText("Lab and automation stopped. Start them again when needed.")

    def controls(self):
        view, layout = page()
        frame, panel = card()
        self.count = label("", "heading")
        self.headroom = label("")
        self.reduce = button("− 0.5 dB", lambda: self.apply("step", -1))
        self.raise_level = button("+ 0.5 dB", lambda: self.apply("step", 1))
        self.mute = button("Mute", lambda: self.apply("mute", True))
        self.unmute = button("Unmute", lambda: self.apply("mute", False))
        self.dim = button("Dim", lambda: self.apply("dim", True))
        self.restore = button("Restore", lambda: self.apply("dim", False))
        panel.addLayout(row(self.count, None, self.headroom))
        panel.addLayout(
            row(self.reduce, self.raise_level, None, self.mute, self.unmute, self.dim, self.restore)
        )
        layout.addWidget(frame)
        self.pairs = Grid(
            "Target pairs", "Left dB", "Right dB", "Offset R−L", "Ceiling dB", "Mute", "Dim"
        )
        self.pairs.currentCellChanged.connect(self.selection)
        self.pairs.cellDoubleClicked.connect(lambda *_: self.edit_pair())
        layout.addWidget(self.pairs, 1)
        self.latest = label("", wrap=True)
        self.edit = button("Pair settings…", self.edit_pair)
        self.undo = button("Undo for pair", self.rollback)
        actions = row(self.latest, self.edit, self.undo)
        actions.setStretch(0, 1)
        layout.addLayout(actions)
        layout.addWidget(
            label(
                "Top controls affect every pair listed. Pair settings and undo affect only the highlighted row."
            )
        )
        return view

    def management(self):
        view, layout = page()
        self.rooms = Grid("Room", "Layout", "Pair A", "Pair B", "Subwoofers")
        self.groups = Grid("Group", "Pairs", "Members")
        self.groups.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for table in (self.rooms, self.groups):
            table.cellDoubleClicked.connect(lambda *_, t=table: self.choose(t.key()))
        self.groups.setMinimumHeight(80)
        self.rooms.setMinimumHeight(100)
        layout.addLayout(
            row(
                label("Rooms", "heading"),
                None,
                button("New room…", lambda: self.manage("New room"), "primary"),
                button("Duplicate…", lambda: self.manage("Duplicate room")),
                button("Rename…", lambda: self.manage("Rename room")),
                button("Remove", lambda: self.remove(False)),
                button("Use room", lambda: self.choose(self.rooms.key())),
            )
        )
        layout.addWidget(self.rooms, 3)
        self.delete_group = button("Remove", lambda: self.remove(True))
        self.use_group = button("Use group", lambda: self.choose(self.groups.key()))
        layout.addLayout(
            row(
                label("Groups", "heading"),
                None,
                button("New group…", lambda: self.manage("New group")),
                self.delete_group,
                self.use_group,
            )
        )
        layout.addWidget(self.groups, 2)
        layout.addWidget(
            label(
                "Use the target menu for one pair. Editing rooms or groups stops the lab and local services."
            )
        )
        return view

    def calibration(self):
        view, layout = page()
        layout.addLayout(
            row(
                label("Stereo balance preview", "heading"),
                None,
                button("Studio calibration log…", self.open_balance),
            )
        )
        layout.addWidget(
            label(
                "Enter distances to the seat in metres. Delay estimates assume 343 m/s. Trims can only be compared in dB.",
                wrap=True,
            )
        )
        self.distances = {}
        self.cal_pair = ChoiceBox("Calibration pair")
        self.cal_pair.currentIndexChanged.connect(self.load_distances)
        self.metres = []
        for side in ("Left", "Right"):
            field = QDoubleSpinBox()
            field.setAccessibleName(side + " distance")
            field.setRange(0.1, 30)
            field.setSingleStep(0.01)
            field.setSuffix(" m")
            field.valueChanged.connect(self.preview)
            self.metres.append(field)
        layout.addLayout(
            row(self.cal_pair, None, label("Left"), self.metres[0], label("Right"), self.metres[1])
        )
        frame, panel = card()
        self.delay = label("", "heading")
        self.balance = label("", wrap=True)
        panel.addWidget(self.delay)
        panel.addWidget(self.balance)
        layout.addWidget(frame)
        layout.addWidget(
            label(
                "Session preview only. Room reflections, processing delay and actual sound pressure require measurement. No settings are applied.",
                wrap=True,
            )
        )
        layout.addStretch()
        return view

    def load_distances(self):
        key = self.cal_pair.currentData()
        if key:
            for spin, value in zip(self.metres, self.distances.get(key, (1.50, 1.50))):
                spin.blockSignals(True)
                spin.setValue(value)
                spin.blockSignals(False)
            self.preview()

    def preview(self):
        key = self.cal_pair.currentData()
        if not key:
            return
        pair = self.studio.pair(key)
        left, right = self.distances[key] = tuple(w.value() for w in self.metres)
        near = "Left" if left < right else "Right"
        delay = abs(left - right) * 1000 / 343
        self.delay.setText(
            f"Delay {near} by {delay:.2f} ms" if delay else "Equal distances   ·   0.00 ms"
        )
        self.balance.setText(
            f"Left {db(pair.left)} dB   /   Right {db(pair.right)} dB"
            f"     ·     Right minus left {db(pair.right - pair.left)} dB"
        )

    def choose(self, key):
        self.target.setCurrentIndex(self.target.findData(key))
        self.tabs.setCurrentIndex(0)

    def rebuild(self, active):
        self.names = pair_labels(self.studio)
        rooms, groups = [], []
        self.target.blockSignals(True)
        self.target.clear()
        for r in self.studio.rooms:
            self.target.addItem(f"Room   ·   {r.name}", r.id)
            rooms.append(
                (
                    r.id,
                    r.name,
                    layout_name(r),
                    r.pairs[0].model,
                    r.pairs[1].model if len(r.pairs) > 1 else "—",
                    ", ".join(r.subs) or "—",
                )
            )
        for g in self.studio.groups:
            self.target.addItem(f"Group   ·   {g.name}", g.id)
            groups.append(
                (g.id, g.name, str(len(g.members)), "  /  ".join(self.names[k] for k in g.members))
            )
        for k, text in self.names.items():
            self.target.addItem("Pair   ·   " + text, k)
        self.delete_group.setEnabled(bool(groups))
        self.use_group.setEnabled(bool(groups))
        self.rooms.update_rows(rooms, active)
        self.groups.update_rows(groups, active)
        self.target.setCurrentIndex(max(0, self.target.findData(active)))
        self.target.blockSignals(False)
        self.switch()

    def switch(self):
        key, text = self.target.currentData(), self.target.currentText()
        self.target.setToolTip(text)
        for i, room in enumerate(self.studio.rooms):
            if room.id == key or any(p.id == key for p in room.pairs):
                self.rooms.selectRow(i)
        if key in self.groups.keys:
            self.groups.selectRow(self.groups.keys.index(key))
        self.automation.set_target(key, text)
        self.lab.set_target(key, text)
        self.cal_pair.blockSignals(True)
        self.cal_pair.clear()
        for pair in self.studio.targets(key):
            self.cal_pair.addItem(self.names[pair.id], pair.id)
        self.cal_pair.blockSignals(False)
        self.load_distances()
        self.refresh()
        if hasattr(self, "workflow"):
            self.workflow.reload()
        if not self.dirty:
            self.message.setText(
                "Studio saves locally. The main controller and physical speakers stay unchanged."
            )

    def refresh(self):
        pairs = self.studio.targets(self.target.currentData())
        self.count.setText(f"{len(pairs)} stereo pair" + ("s" if len(pairs) > 1 else ""))
        margin = min(p.ceiling - max(p.left, p.right) for p in pairs)
        self.headroom.setText(f"Available increase    {margin / 2:.1f} dB")
        self.pairs.update_rows(
            [
                (
                    p.id,
                    self.names[p.id],
                    db(p.left),
                    db(p.right),
                    db(p.right - p.left),
                    db(p.ceiling),
                    "Muted" if p.muted else "Off",
                    "Dim" if p.dimmed else "Off",
                )
                for p in pairs
            ]
        )
        self.selection()
        self.preview()
        self.inventory()

    def inventory(self):
        selected = {p.id for p in self.studio.targets(self.target.currentData())}
        self.speakers.refresh(selected, self.lab.status(), self.lab.lab)
        if hasattr(self, "workflow"):
            self.workflow.refresh()

    def selection(self):
        key = self.pairs.key()
        if key is None:
            return
        pair = self.studio.pair(key)
        self.latest.setText(
            pair.history[-1] if pair.history else "No previous changes for this pair."
        )
        self.undo.setEnabled(bool(pair.history))

    def apply(self, action, value):
        try:
            self.studio.apply(self.target.currentData(), action, value)
        except ValueError as exc:
            self.message.setText(f"No pair changed. {exc}")
            return
        self.changed()

    def edit_pair(self):
        key = self.pairs.key()
        editor = PairEditor(self, self.studio, self.studio.pair(key), self.names[key])
        if editor.exec():
            self.changed()
        editor.deleteLater()

    def rollback(self):
        key = self.pairs.key()
        if key:
            self.studio.undo(key)
            self.changed()

    def manage(self, mode):
        room = self.studio.room(self.rooms.key()) if not mode.startswith("New") else None
        editor = SetupEditor(self, self.studio, mode, room)
        if editor.exec():
            self.topology_changed(editor.result_id)
        editor.deleteLater()

    def remove(self, group):
        key = (self.groups if group else self.rooms).key()
        name = (self.studio.group if group else self.studio.room)(key).name
        question = (
            "The pairs will remain in their rooms."
            if group
            else "Its pair history will also be removed."
        )
        if (
            QMessageBox.question(
                self,
                "Remove from Studio",
                f"Remove {name}? {question}",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            (self.studio.remove_group if group else self.studio.remove)(key)
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.topology_changed(self.studio.rooms[0].id)

    def topology_changed(self, active):
        self.automation.stop()
        self.lab.blockSignals(True)
        try:
            self.lab.stop()
        finally:
            self.lab.blockSignals(False)
        self.rebuild(active)
        self.persist()

    def changed(self):
        self.refresh()
        self.persist()

    def persist(self):
        try:
            self.saved_digest = protected_save(self.studio, self.path, self.saved_digest)
        except ValueError as exc:
            self.dirty = True
            self.automation.stop()
            self.lab.stop()
            self.message.setText(f"Unsaved changes. {exc}")
        else:
            self.dirty = False
            self.message.setText("Saved locally   ·   Demo only")
        self.save.setVisible(self.dirty)
        if hasattr(self, "workflow"):
            self.workflow.reload()

    def done(self, result):
        if (
            self.dirty
            and QMessageBox.question(
                self,
                "Unsaved changes",
                "Close Studio and discard unsaved changes?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        self.shutdown()
        super().done(result)

    def shutdown(self):
        if not self.closed:
            self.closed = True
            if self.studio is not None:
                self.automation.stop()
                self.lab.stop()
            self.lock.unlock()
