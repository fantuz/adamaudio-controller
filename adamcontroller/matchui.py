"""From stereo measurements to one rehearsed change in the local Demo Studio."""

from PySide6.QtCore import QThreadPool, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
)

from .art import db
from .dialogs import button, card, label, row
from .matchplan import apply_plan, build_plan, reference, validate_plan
from .reviewui import fit_dialog, populate, table
from .stereoreview import BANDS
from .studiorooms import STYLE, page
from .workbench import _Read
from .workflow import rehearse, save_project, save_report


def _gap(value):
    if value is None:
        return "—"
    return (f"{value:+.2f} dB" if value else "0.00 dB").replace("-", "−")


def _proposal(plan):
    if plan.left_db < 0:
        return f"Reduce Left by {-plan.left_db:.1f} dB"
    if plan.right_db < 0:
        return f"Reduce Right by {-plan.right_db:.1f} dB"
    return "No half-step needed"


class MatchDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.studio = owner.studio
        self.target = owner.target.currentData()
        self.plan = self.report = self.job = None
        self.setWindowTitle("Stereo match  ·  ADAM Controller")
        self.setStyleSheet(
            STYLE
            + """
            QScrollArea, QScrollArea > QWidget > QWidget {border:0; background:transparent;}
            QLabel#gap {font-size:23px; font-weight:600;}
            QLabel#predicted {font-size:23px; font-weight:600; color:#6be6bc;}
            """
        )
        fit_dialog(self, 900, 662)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(8)
        self.pair = QComboBox()
        self.pair.setAccessibleName("Stereo pair to match")
        self.pair.setMinimumContentsLength(14)
        self.pair.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for pair in self.studio.targets(self.target):
            self.pair.addItem(owner.names[pair.id], pair.id)
        self.pair.setCurrentIndex(max(0, self.pair.findData(owner.pairs.key())))
        header = row(
            label("Stereo match", "heading"),
            label("DEMO", "pill"),
            label("PAIR", "kicker"),
            self.pair,
        )
        header.setStretch(3, 1)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        for title, view in (
            ("1   Measurement", self._measurements()),
            ("2   Rehearsal", self._rehearsal()),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(view)
            self.tabs.addTab(scroll, title)
        layout.addWidget(self.tabs, 1)
        self.notice = label("", wrap=True)
        footer = row(self.notice, button("Close", self.reject))
        footer.setStretch(0, 1)
        layout.addLayout(footer)
        self.pair.currentIndexChanged.connect(self.use_reference)
        self.band.currentIndexChanged.connect(self.review)
        self.use_reference()

    def _measurements(self):
        view, layout = page()
        self.example = button("Reference", self.use_reference)
        self.open_pair = button("Open pair…", lambda: self.read(False, False))
        self.session = button("Session…", lambda: self.read(True, False))
        self.band = QComboBox()
        self.band.setAccessibleName("Matching band")
        self.band.addItems([f"{low}–{high} Hz" for low, high in BANDS])
        self.after_pair = button("After pair…", lambda: self.read(False, True))
        self.after_session = button("After session…", lambda: self.read(True, True))
        self.clear_after = button("Clear after", self.remove_after)
        layout.addLayout(row(self.example, self.open_pair, self.session, None, self.band))
        self.source = label("", wrap=True)
        follow_up = row(self.after_pair, self.after_session, self.clear_after, self.source)
        follow_up.setStretch(3, 1)
        layout.addLayout(follow_up)

        layout.addWidget(label("Left minus Right", "heading"))
        cards = row()
        self.readings = []
        for i, title in enumerate(("BEFORE", "PREDICTED", "AFTER  ·  OPTIONAL")):
            frame, panel = card()
            panel.addWidget(label(title, "kicker", wrap=True))
            value = label("—", "predicted" if i == 1 else "gap")
            panel.addWidget(value)
            cards.addWidget(frame, 1)
            self.readings.append(value)
        layout.addLayout(cards)

        self.proposal = label("", "heading", wrap=True)
        layout.addWidget(self.proposal)
        self.trims = table(("Channel", "Current dB", "Change dB", "Planned dB"))
        self.trims.setAccessibleName("Current and planned Studio trims")
        self.trims.setFixedHeight(108)
        layout.addWidget(self.trims)
        self.limits = label("", wrap=True)
        layout.addWidget(self.limits)
        layout.addStretch()
        self.interrupt = button("Test interruption", lambda: self.simulate(True))
        self.run = button("Rehearse", lambda: self.simulate(False), "primary")
        layout.addLayout(row(None, self.interrupt, self.run))
        return view

    def _rehearsal(self):
        view, layout = page()
        self.result = label("", "heading", wrap=True)
        self.recap = label("", "", wrap=True)
        layout.addWidget(self.result)
        layout.addWidget(self.recap)
        self.events = table(("Stage", "Observation on the Demo copy"))
        self.events.setAccessibleName("Automation and recovery events")
        self.events.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.events.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.events.setMinimumHeight(226)
        layout.addWidget(self.events, 1)
        layout.addWidget(
            label(
                "The JSON report omits names and paths. The project includes all Studio rooms, "
                "names and histories, plus Original and Matched scenes for this pair.",
                wrap=True,
            )
        )
        self.export = button("Export JSON…", lambda: self.write(False))
        self.save = button("Save project…", lambda: self.write(True))
        self.apply = button("Apply to Studio…", self.transfer, "primary")
        layout.addLayout(row(self.export, self.save, None))
        layout.addLayout(
            row(button("Back to review", lambda: self.tabs.setCurrentIndex(0)), None, self.apply)
        )
        return view

    def invalidate(self):
        self.report = None
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabEnabled(1, False)
        self.events.setRowCount(0)
        for widget in (self.export, self.save, self.apply):
            widget.setEnabled(False)

    def use_reference(self):
        self.pair.setToolTip(self.pair.currentText())
        self.measurement = reference()
        self.remove_after()

    def remove_after(self):
        self.after = None
        self.review()

    def read(self, session, after):
        paths = []
        stage = "after" if after else "before"
        for kind in ("room session",) if session else ("Left", "Right"):
            path, _ = QFileDialog.getOpenFileName(
                self,
                f"Open {stage} · {kind}",
                "",
                "Room session (*.json)"
                if session
                else "Responses (*.txt *.csv *.json *.frd *.dat);;All files (*)",
            )
            if not path:
                return
            paths.append(path)
        if (
            QMessageBox.question(
                self,
                "Confirm measurement setup",
                "Do the measurements for this pair share the same seat, microphone, orientation, "
                "source level and input gain?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self.invalidate()
        self.pair.setEnabled(False)
        self.tabs.setEnabled(False)
        self.notice.setText("Reading measurements…")
        self.loading_after = after
        self.job = _Read(paths, None)
        self.job.signals.done.connect(self.loaded)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, str)
    def loaded(self, pair, error):
        self.job = None
        self.pair.setEnabled(True)
        self.tabs.setEnabled(True)
        if pair is None:
            self.notice.setText(f"{error} Previous measurements retained. Rehearse again.")
            return
        if self.loading_after:
            self.after = pair
        else:
            self.measurement, self.after = pair, None
        self.review()

    def check_target(self):
        key = self.pair.currentData()
        if (
            self.owner.closed
            or self.owner.studio is not self.studio
            or self.owner.target.currentData() != self.target
            or key not in {p.id for p in self.studio.targets(self.target)}
            or (self.plan and key != self.plan.before.target_id)
        ):
            raise ValueError("The Studio target changed. Close and reopen Match.")

    def review(self):
        self.invalidate()
        self.plan = None
        self.clear_after.setEnabled(self.after is not None)
        item = self.measurement
        origin = "Simulated" if item.left.simulated else "Imported"
        correction = "correction marked" if item.left.corrected else "no correction marked"
        after = f"   ·   After from {self.after.source}" if self.after else ""
        self.source.setText(f"{origin} {item.source}   ·   {correction}{after}")
        for field in (self.after_pair, self.after_session):
            field.setEnabled(item.source != "reference")
            field.setToolTip("Open a pair or session first." if item.source == "reference" else "")
        try:
            self.check_target()
            plan = build_plan(
                self.studio,
                self.pair.currentData(),
                item,
                BANDS[self.band.currentIndex()],
                self.after,
            )
        except ValueError as exc:
            self.proposal.setText("Review the pair or measurements")
            self.limits.clear()
            self.trims.setRowCount(0)
            self.run.setEnabled(False)
            self.interrupt.setEnabled(False)
            for field in self.readings:
                field.setText("—")
            self.notice.setText(str(exc))
            return
        self.plan = plan
        for field, value in zip(self.readings, (plan.gap_db, plan.predicted_db, plan.actual_db)):
            field.setText(_gap(value))
        self.proposal.setText(_proposal(plan))
        start = plan.before.members[0].levels
        end = plan.matched.members[0].levels
        populate(
            self.trims,
            [
                ("Left", db(start.left), db(end.left - start.left), db(end.left)),
                ("Right", db(start.right), db(end.right - start.right), db(end.right)),
            ],
        )
        self.trims.resizeRowsToContents()
        hint = (
            "Import a pair or session to compare follow-up measurements."
            if item.source == "reference"
            else "The prediction assumes only these trims change."
        )
        self.limits.setText(
            f"Ceiling {db(start.ceiling)} dB   ·   Mute stays {'on' if start.muted else 'off'}   ·   "
            + hint
        )
        self.run.setEnabled(True)
        self.interrupt.setEnabled(True)
        self.notice.setText(
            "Rehearse automation and recovery on a private copy. No audio or speaker commands."
        )

    def simulate(self, interrupt):
        self.invalidate()
        try:
            self.check_target()
            report = rehearse(self.studio, self.plan, interrupt=interrupt)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.report = report
        self.result.setText("Interruption recovered" if interrupt else "Recovery verified")
        self.recap.setText(
            f"{_proposal(self.plan)}   ·   Stale command blocked   ·   Other pairs unchanged"
        )
        populate(self.events, [(e["stage"], e["detail"]) for e in report["cycle"]["events"]])
        self.export.setEnabled(True)
        self.save.setEnabled(not interrupt)
        self.apply.setEnabled(not interrupt and (self.plan.left_db < 0 or self.plan.right_db < 0))
        self.notice.setText(
            "Run a complete rehearsal before saving a project or applying changes."
            if interrupt
            else "Studio is unchanged. Only Apply to Studio can update this Demo pair."
        )
        self.tabs.setTabEnabled(1, True)
        self.tabs.setCurrentIndex(1)
        self.events.setFocus()

    def write(self, project):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save a new file",
            "match-project.json" if project else "match-report.json",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            if project:
                self.check_target()
                save_project(self.studio, self.plan, path)
            else:
                save_report(self.report, path)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.notice.setText(
            "Project saved. Open it in Studio → Projects." if project else "Report saved."
        )

    def transfer(self):
        plan, report = self.plan, self.report
        if not report or report["cycle"]["interrupted"] or not plan:
            return
        try:
            self.check_target()
            validate_plan(self.studio, plan)
            # QMessageBox auto-detects HTML. A room name is always plain text.
            name = self.pair.currentText().replace("<", "‹").replace(">", "›")
            if (
                QMessageBox.question(
                    self,
                    "Apply to the Demo pair?",
                    f"{name}\n{_proposal(plan)} in the saved Studio? "
                    "Use Undo for pair to reverse this change.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            self.check_target()
            if self.plan is not plan or self.report is not report:
                raise ValueError("The review changed. Rehearse again.")
            apply_plan(self.studio, plan)
        except ValueError as exc:
            self.invalidate()
            self.notice.setText(str(exc))
            return
        self.owner.changed()
        self.owner.tabs.setCurrentIndex(0)
        self.owner.pairs.selectRow(self.owner.pairs.keys.index(plan.before.target_id))
        self.accept()
