"""Compare a private baseline and review interrupted actions without replaying them."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, label, row
from .pairreview import FIELDS, difference
from .presets import display
from .reviewui import fit_dialog, populate, table

STYLE = """
QTabWidget::pane { background:#171c24; border:1px solid #39424f; }
QTabBar::tab { background:#202731; color:#c1ccdb; padding:8px 14px; }
QTabBar::tab:selected { background:#253d3d; color:#6be6bc; border-bottom:2px solid #6be6bc; }
QTabBar::tab:focus { color:#ffffff; }
QLineEdit#levelPosition { color:#edf2f9; background:#11151c; padding:6px 8px;
    border:1px solid #39424f; border-radius:6px; }
QLineEdit#levelPosition:focus { border-color:#6be6bc; }
"""


def _value(key, value):
    if value is None:
        return "Unknown"
    if key == "sleep":
        return "Asleep" if value else "Awake"
    return display(key, value) or "—"


class PairReviewDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.live = owner.live
        self.slots = tuple(owner.sides[: len(owner.pair)])
        self.busy = False
        self.reading = self.reference = self.external = None
        self.actions = []
        self.journal_error = False
        self.setWindowTitle("Snapshot & recovery  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        self.refresh = button("Refresh", self.start, "primary")
        outer.addLayout(
            row(
                label("Snapshot & recovery", "heading", wrap=True),
                None,
                self.refresh,
                button("Close", self.reject),
            )
        )
        self.status = label("Reading monitor settings…", wrap=True)
        outer.addWidget(self.status)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        page = QWidget()
        self.tabs.addTab(page, "Compare settings")
        layout = QVBoxLayout(page)
        self.targets = QButtonGroup(self)
        self.knobs = []
        selector = QHBoxLayout()
        for index, slot in enumerate(self.slots):
            target = button(slot, self.render)
            target.setCheckable(True)
            self.targets.addButton(target, index)
            target.setChecked(index == 0)
            selector.addWidget(target)
            knob = QLineEdit()
            knob.setObjectName("levelPosition")
            knob.setAccessibleName(f"{slot} physical LEVEL position")
            knob.setMaxLength(32)
            knob.setPlaceholderText("Optional position")
            knob.setMaximumWidth(165)
            knob.textChanged.connect(self.render)
            self.knobs.append(knob)
        self.changed = QCheckBox("Hide matches")
        self.changed.toggled.connect(self.render)
        selector.addWidget(self.changed)
        selector.addStretch()
        selector.addWidget(label("Rear LEVEL"))
        for knob in self.knobs:
            selector.addWidget(knob)
        layout.addLayout(selector)
        self.grid = table(("Setting", "Readback", "Baseline", "Review"))
        self.grid.setAccessibleName("Read-only recovery preview")
        layout.addWidget(self.grid, 1)
        self.caption = label("", wrap=True)
        layout.addWidget(self.caption)
        self.adopt = button("Set baseline", self.use_current)
        self.save = button("Save copy…", self.save_copy)
        self.open_file = button("Compare file…", self.compare)
        self.reset = button("Local baseline", self.use_local)
        # Leave room for platform fonts without squeezing or clipping the actions.
        actions = QGridLayout()
        for i, control in enumerate((self.adopt, self.save, self.open_file, self.reset)):
            actions.addWidget(control, i // 2, i % 2)
        layout.addLayout(actions)
        journal = QWidget()
        self.tabs.addTab(journal, "Operation history")
        box = QVBoxLayout(journal)
        box.addWidget(
            label(
                "Last stage recorded for each side. Check fresh readings before deciding "
                "whether to correct anything. No command will be repeated.",
                wrap=True,
            )
        )
        self.log = table(("State", "UTC", "Operation", *self.slots))
        self.log.setAccessibleName("Recent control operations")
        header = self.log.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        # Match the sections beyond the last column without shrinking long status values.
        header.setStyleSheet("QHeaderView { background: #26313e; }")
        self.log.itemSelectionChanged.connect(self.update_review)
        box.addWidget(self.log, 1)
        self.review = button("Mark reviewed", self.mark_reviewed)
        box.addLayout(
            row(
                label("Reviewing an interruption does not certify restoration.", wrap=True),
                None,
                self.review,
            )
        )
        self.message = label(
            "Live controls lock during this read. Recovery is a preview only.", wrap=True
        )
        outer.addWidget(self.message)
        self.render()
        fit_dialog(self, 830, 620)

    def start(self):
        if self.busy:
            return
        self.busy = True
        self.reading = None
        for knob in self.knobs:
            knob.clear()
        self.status.setText("Checking each monitor independently…")
        self.message.setText("Reading only. Live controls will remain locked.")
        self.render()
        if not self.owner.dispatch("pair_review"):
            self.busy = False
            self.status.setText("Controller busy. Refresh to try again.")
            self.render()

    def results(self, result):
        if not self.busy or result.action != "pair_review":
            return
        self.busy = False
        self.reading = result.review
        if (
            not self.reading
            or result.live != self.live
            or self.reading.store.binding.slots != self.slots
        ):
            self.reading = None
            self.status.setText(result.error or "Assignment changed. Reconnect before continuing.")
            self.render()
            return
        self.message.setText(
            result.error
            or "Read-only preview. No settings changed. "
            "The rear LEVEL position requires a visual check."
        )
        if self.external is not None:
            try:
                self.reading.store.binding.validate(self.external)
            except ValueError:
                self.external = None
        self.load_actions()
        if self.external is not None:
            self.reference = self.external
            self.render()
        else:
            self.use_local()

    def load_actions(self):
        try:
            self.actions = self.reading.store.actions()
            self.journal_error = False
        except (ValueError, OSError) as exc:
            self.actions = []
            self.journal_error = True
            self.message.setText(str(exc))
        rows = [
            (
                "Complete" if a["finished"] else "Reviewed" if a["reviewed"] else "Check",
                a["created"][:19].replace("T", " "),
                a["action"].replace("_", " "),
                *a["sides"],
            )
            for a in self.actions
        ]
        populate(self.log, rows, {"Check": "#f8c76f", "Complete": "#6be6bc"})
        count = sum(row[0] == "Check" for row in rows)
        self.tabs.setTabText(1, f"History · {count} to check" if count else "Operation history")
        if rows:
            self.log.selectRow(0)

    def update_review(self):
        index = self.log.currentRow()
        entry = self.actions[index] if 0 <= index < len(self.actions) else None
        self.review.setEnabled(
            bool(
                self.reading
                and not self.reading.errors
                and entry
                and not entry["finished"]
                and not entry["reviewed"]
            )
        )

    def mark_reviewed(self):
        if not self.review.isEnabled():
            return
        item = self.actions[self.log.currentRow()]
        if (
            QMessageBox.question(
                self,
                "Mark this interruption reviewed?",
                "Keep the record and clear this reminder? Neither monitor will be changed.",
            )
            != QMessageBox.Yes
        ):
            return
        try:
            self.reading.store.mark_reviewed(item)
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc))
            return
        self.load_actions()
        self.render()
        self.message.setText("Marked reviewed. No command sent.")

    def snapshot(self):
        return self.reading.store.binding.snapshot(
            self.reading.readings, self.reading.created, [k.text() for k in self.knobs]
        )

    def use_current(self):
        try:
            doc = self.snapshot()
            if (
                QMessageBox.question(
                    self,
                    "Use the displayed readings?",
                    "Replace the local baseline for this assignment using the displayed readings? "
                    "This saves settings, firmware and your manual notes privately.",
                )
                != QMessageBox.Yes
            ):
                return
            self.reading.store.set_baseline(doc)
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc))
            return
        self.use_local()
        self.message.setText("Saved the local baseline. No settings changed.")

    def use_local(self):
        self.external = self.reference = None
        try:
            self.reference = self.reading.store.baseline()
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc))
        self.render()

    def compare(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Compare private snapshot", "", "Private JSON (*.json)"
        )
        if path:
            try:
                self.external = self.reading.store.binding.load(path)
            except (OSError, ValueError) as exc:
                self.message.setText(str(exc))
                return
            self.reference = self.external
            self.render()
            self.message.setText("Showing a file comparison. Your local baseline is unchanged.")

    def save_copy(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save current private snapshot",
            "private-monitor-snapshot.json",
            "Private JSON (*.json)",
        )
        if path:
            try:
                self.reading.store.binding.export(path, self.snapshot())
            except (OSError, ValueError) as exc:
                self.message.setText(str(exc))
                return
            self.message.setText(
                "Saved private settings, identity fingerprints and manual notes. "
                "Keep this file private."
            )

    def rows(self, index):
        now = self.reading.readings[index]
        baseline = self.reference["readings"][index] if self.reference else {}
        for key, title in FIELDS.items():
            actual = now[key] if now else None
            if key == "knob" and now:
                actual = self.knobs[index].text().strip()
            saved = baseline.get(key)
            verdict = difference(key, actual, saved) if baseline else "—"
            yield title, _value(key, actual), _value(key, saved) if baseline else "—", verdict

    def render(self):
        selected = self.targets.checkedId()
        for i, knob in enumerate(self.knobs):
            knob.setVisible(i == selected)
            knob.setEnabled(bool(self.reading and self.reading.readings[i]))
        self.refresh.setEnabled(not self.busy)
        complete = bool(self.reading and not self.reading.errors)
        self.save.setEnabled(complete)
        pending = any(not a["finished"] and not a["reviewed"] for a in self.actions)
        self.adopt.setEnabled(complete and not pending and not self.journal_error)
        self.adopt.setToolTip(
            "Check the operation history first." if pending or self.journal_error else ""
        )
        self.open_file.setEnabled(bool(self.reading))
        self.reset.setEnabled(bool(self.reading and self.external))
        self.update_review()
        if not self.reading:
            self.grid.setRowCount(0)
            self.log.setRowCount(0)
            self.caption.setText("")
            return
        rowset = [list(self.rows(i)) for i in range(len(self.slots))]
        summaries = []
        for i, rows in enumerate(rowset):
            status = [r[-1] for r in rows]
            if not self.reading.readings[i]:
                detail = "Unavailable"
            elif not self.reference:
                detail = "Read"
            else:
                detail = f"{status.count('Changed')} changed · {status.count('Unknown')} unknown"
            summaries.append(f"{self.slots[i]}  {detail}")
        self.status.setText(
            self.reading.store.binding.scope + "   /   " + "   /   ".join(summaries)
        )
        populate(
            self.grid,
            [r for r in rowset[selected] if not self.changed.isChecked() or r[-1] != "Matched"],
        )
        for i in range(self.grid.rowCount()):
            item = self.grid.item(i, 3)
            if item.text() == "Changed":
                item.setForeground(Qt.yellow)
        stamp = self.reading.created[:19].replace("T", " ")
        if self.reference:
            source = "File" if self.external else "Local"
            info = f"{source} baseline {self.reference['created'][:19].replace('T', ' ')} UTC"
        else:
            info = "No baseline yet. Set one or compare a private snapshot."
        self.caption.setText(f"Read {stamp} UTC  ·  {info}")
