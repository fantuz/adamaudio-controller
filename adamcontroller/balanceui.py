"""Multi-position comparisons within a private Studio project."""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
)

from . import balance
from .balancecli import correct, read_pairs
from .balanceplot import BalancePlot
from .balancereport import save_report
from .dialogs import button, label, row
from .matchplan import build_balance_plan, validate_plan
from .matchui import _gap, _proposal
from .meter import microphone_curve
from .reviewui import fit_dialog, populate, summary, table
from .selectorwindow import ChoiceButton
from .stereoreview import local
from .studiorooms import STYLE, page, pair_labels
from .workflow import rehearse


class _Signals(QObject):
    finished = Signal(object, str)


class _Read(QRunnable):
    def __init__(self, kind, paths, seat):
        super().__init__()
        self.kind, self.paths, self.seat = kind, paths, seat
        self.signals = _Signals()

    def run(self):
        try:
            if self.kind == "session":
                result = balance.from_session(self.paths[0])
            elif self.kind == "pair":
                result = read_pairs([(self.seat, *self.paths)])
            else:
                result = microphone_curve(local(self.paths[0]), response=self.kind == "mic")
        except ValueError as exc:
            self.signals.finished.emit(None, str(exc))
        except Exception:
            self.signals.finished.emit(None, "Could not read the local measurements.")
        else:
            self.signals.finished.emit(result, "")


def _choices(title, hint, confirm, choices):
    picker = ChoiceButton(title, hint, confirm)
    picker.addItems(choices)
    return picker


class BalanceDialog(QDialog):
    def __init__(self, owner, project):
        super().__init__(owner)
        self.project = project
        self.setWindowTitle("Multi-position calibration  ·  ADAM Controller")
        self.setStyleSheet(
            STYLE
            + """
        QScrollArea, QScrollArea > QWidget > QWidget {border:0; background:transparent;}
        QLabel#metric {font-weight:600; font-size:21px; color:#88f0cc;}
        """
        )
        fit_dialog(self, 960, 680)
        self.job = self.plan = self.report = self.verified = None
        self.pair = ChoiceButton(
            "Project pair",
            "Select one Demo pair. Changing pairs starts a new review.",
            "Select pair",
        )
        for key, name in pair_labels(project.studio).items():
            self.pair.addItem(name, key)
        key = owner.target.currentData()
        if key:
            selected = project.studio.targets(key)[0].id
            self.pair.setCurrentIndex(
                next(i for i, (_, k) in enumerate(self.pair.choices) if k == selected)
            )
        self.pair.setEnabled(len(self.pair.choices) > 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 14)
        layout.setSpacing(8)
        layout.addLayout(
            row(
                label("Stereo calibration", "heading"),
                label("PROJECT  ·  DEMO", "pill"),
                None,
                self.pair,
            )
        )
        self.tabs = QTabWidget()
        for name, view in (
            ("Review", self._review()),
            ("Measurements", self._inputs()),
            ("Rehearse", self._actions()),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(view)
            self.tabs.addTab(scroll, name)
        layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._show_exports)
        self.notice = label("", wrap=True)
        footer = row(
            self.notice, None, *self.exporters, self.simulate, button("Close", self.reject)
        )
        footer.setStretch(0, 1)
        layout.addLayout(footer)
        self.pair.currentIndexChanged.connect(self.use_example)
        self.use_example()

    def _show_exports(self, index):
        for item in (*self.exporters, self.simulate):
            item.setVisible(index == 0)

    def _review(self):
        view, box = page()
        self.filter = ChoiceButton(
            "Listening position",
            "Inspect one position. The recommendation always covers all positions.",
            "Show position",
        )
        self.filter.currentIndexChanged.connect(self.render)
        self.result = label("", "metric", wrap=True)
        self.confidence = label("", "pill")
        sub = row(self.result, None, self.confidence, self.filter)
        sub.setStretch(0, 1)
        box.addLayout(sub)
        self.metrics = label("", wrap=True)
        box.addWidget(self.metrics)
        self.plot = BalancePlot()
        box.addWidget(self.plot, 2)
        self.grid = table(
            ("Position", "Takes", "Bass", "Midrange", "Treble", "Predicted¹", "Follow-up¹")
        )
        self.grid.setAccessibleName("Left minus Right in dB by seat and band")
        self.grid.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.grid.setMinimumHeight(118)
        box.addWidget(self.grid, 1)
        box.addWidget(
            label(
                "Left minus Right in dB   ·   Positive means Left is louder.   ¹ Median of the three bands.",
                wrap=True,
            )
        )
        self.exporters = [
            button(ext.upper() + "…", lambda e=ext: self.export(e))
            for ext in ("html", "csv", "json")
        ]
        self.simulate = button("Rehearse cut", self.rehearse, "primary")
        return view

    def _inputs(self):
        view, box = page()
        self.counts = summary()
        box.addWidget(self.counts)
        box.addWidget(
            label(
                "Import a saved room session, or add separate Left and Right files at each position. Choose the same position again for a repeat. The first import replaces the example.",
                wrap=True,
            )
        )
        self.stage = _choices(
            "Measurement set",
            "A follow-up must cover the same positions as the baseline.",
            "Choose set",
            ["Baseline", "Follow-up"],
        )
        self.seat = _choices(
            "Capture position",
            "Assign a position to the next Left and Right files.",
            "Choose position",
            balance.SEATS,
        )
        box.addLayout(
            row(
                self.stage,
                button("Open session…", lambda: self.read("session")),
                None,
                self.seat,
                button("Add L/R files…", lambda: self.read("pair")),
            )
        )
        self.takes = table(("Set", "Position", "Repeats", "Source", "Mic correction"))
        self.takes.setAccessibleName("Loaded stereo measurements")
        self.takes.setMinimumHeight(110)
        box.addWidget(self.takes, 1)
        self.demo_after = button("Example follow-up", self.follow_example)
        self.clear_after = button("Clear follow-up", self.drop_after)
        self.remove = button("Remove last pair", self.pop)
        box.addLayout(
            row(
                button("Reset example", self.use_example),
                self.demo_after,
                None,
                self.remove,
                self.clear_after,
            )
        )
        self.mic = _choices(
            "Microphone file",
            "A measured response is subtracted. A correction table is added.",
            "Choose type",
            ["Measured response", "Additive correction"],
        )
        self.load_mic = button(
            "Load mic file…",
            lambda: self.read("mic" if self.mic.currentIndex() == 0 else "correction"),
        )
        self.unset_mic = button("Clear file", self.clear_mic)
        box.addLayout(row(label("Microphone"), self.mic, self.load_mic, self.unset_mic, None))
        self.quality = label("", wrap=True)
        box.addWidget(self.quality)
        return view

    def _actions(self):
        view, box = page()
        self.proposal = summary()
        box.addWidget(self.proposal)
        self.normal = button("Rehearse", self.rehearse)
        self.interrupt = button("Test interruption", lambda: self.rehearse(True))
        box.addLayout(row(self.normal, self.interrupt, None))
        self.events = table(("Check", "Outcome"))
        self.events.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.events.setAccessibleName("Rehearsal checks")
        self.events.setMinimumHeight(125)
        box.addWidget(self.events, 1)
        box.addWidget(
            label(
                "Recording adds a history entry. Adding scenes also saves Original and Matched. Applying adds both scenes and changes only this project's Demo pair. Use Save as… in Projects to keep your work.",
                wrap=True,
            )
        )
        self.record = button("Record result", lambda: self.commit("log"))
        self.attach = button("Add scenes", lambda: self.commit("scenes"))
        self.apply = button("Apply in project…", lambda: self.commit("apply"), "primary")
        box.addLayout(row(self.record, self.attach, None, self.apply))
        return view

    def use_example(self):
        self.samples, self.after = balance.example(), ()
        self.generated = True
        self.applied = False
        self.correction = None
        self.stage.setCurrentIndex(0)
        self.refresh()

    def follow_example(self):
        self.after = balance.example_after()
        self.refresh()

    def drop_after(self):
        self.after = ()
        self.refresh()

    def pop(self):
        if self.after:
            self.after = self.after[:-1]
        elif len(self.samples) > 1:
            self.samples = self.samples[:-1]
        self.refresh()

    def clear_mic(self):
        self.correction = None
        self.refresh()

    def read(self, kind):
        if self.job:
            return
        paths = []
        for side in ("Left", "Right") if kind == "pair" else (kind,):
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Open " + side,
                "",
                "Local measurements (*.txt *.csv *.json *.frd *.dat *.cal);;All files (*)",
            )
            if not path:
                return
            paths.append(path)
        if (
            kind in ("pair", "session")
            and QMessageBox.question(
                self,
                "Check measurement setup",
                "Did you keep the same microphone, orientation, voicing, source level and input gain across positions and repeats?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self.job = _Read(kind, paths, self.seat.currentText())
        self.tabs.setEnabled(False)
        self.pair.setEnabled(False)
        self.notice.setText("Reading local measurements…")
        self.job.signals.finished.connect(self.loaded)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, str)
    def loaded(self, value, error):
        kind = self.job.kind
        self.job = None
        self.tabs.setEnabled(True)
        self.pair.setEnabled(len(self.pair.choices) > 1)
        if error:
            self.refresh()
            self.notice.setText(error + " Previous inputs retained.")
            return
        try:
            if kind in ("mic", "correction"):
                balance.analyze(correct(self.samples, value), correct(self.after, value))
                self.correction = value
            else:
                self.add_samples(value, kind == "session", self.stage.currentIndex() == 1)
        except ValueError as exc:
            self.refresh()
            self.notice.setText(str(exc) + " Previous inputs retained.")
            return
        self.refresh()

    def add_samples(self, values, replace_set, follow):
        if follow and self.generated:
            raise ValueError("Import your own baseline first.")
        previous = self.after if follow else self.samples
        rows = values if self.generated or replace_set else previous + values
        corrected = correct(rows, self.correction)
        balance.analyze(corrected)
        if follow:
            if (
                not {s.seat for s in rows} <= {s.seat for s in self.samples}
                or rows[0].setup != self.samples[0].setup
            ):
                raise ValueError("Use the same positions and setup as the baseline.")
            self.after = rows
        else:
            self.samples, self.after = rows, ()
            self.generated = False
            if replace_set:
                self.applied = False

    def refresh(self):
        self.plan = self.verified = self.report = None
        self.events.setRowCount(0)
        self.demo_after.setEnabled(self.generated)
        self.load_mic.setEnabled(not self.generated)
        self.unset_mic.setEnabled(self.correction is not None)
        self.clear_after.setEnabled(bool(self.after))
        self.remove.setEnabled(not self.generated and bool(self.after or len(self.samples) > 1))
        self.counts.setText(
            f"{'Generated example' if self.generated else 'Imported'}   ·   {len(self.samples)} baseline pairs   ·   {len(self.after)} follow-up pairs"
        )
        rows = []
        for name, group in (("Baseline", self.samples), ("Follow-up", self.after)):
            for seat in dict.fromkeys(s.seat for s in group):
                takes = [s for s in group if s.seat == seat]
                rows.append(
                    [
                        name,
                        seat,
                        len(takes),
                        takes[0].pair.source,
                        "Yes"
                        if self.correction is not None or takes[0].pair.left.corrected
                        else "No",
                    ]
                )
        populate(self.takes, rows)
        note = ""
        try:
            samples, after = (
                correct(self.samples, self.correction),
                correct(self.after, self.correction),
            )
            self.report = balance.analyze(samples, after)
            if self.report["blocked"]:
                note = self.report["blocked"]
            elif not self.applied:
                self.plan = build_balance_plan(
                    self.project.studio, self.pair.currentData(), samples, after
                )
        except ValueError as exc:
            note = str(exc)
        seats = [(r["seat"], r["seat"]) for r in self.report["seats"]] if self.report else []
        self.filter.reset_choices([("All positions", None), *seats])
        self.filter.setEnabled(bool(seats))
        self.normal.setEnabled(self.plan is not None)
        self.simulate.setEnabled(self.plan is not None)
        self.interrupt.setEnabled(self.plan is not None)
        self.record.setEnabled(bool(self.report))
        self.attach.setEnabled(False)
        self.apply.setEnabled(False)
        for action in self.exporters:
            action.setEnabled(bool(self.report))
        self.proposal.setText(
            _proposal(self.plan)
            if self.plan
            else note or "Correction already applied in this project."
        )
        self.notice.setText(
            note
            or (
                "Generated data only. Open Measurements to import your own."
                if self.generated
                else "Relative differences only. Review confidence under Measurements."
            )
        )
        self.render()

    def render(self):
        report = self.report
        self.plot.set_report(report, self.filter.currentData())
        if not report:
            for w in (self.confidence, self.metrics, self.quality):
                w.clear()
            self.grid.setRowCount(0)
            self.result.setText("Check the measurements")
            return
        self.confidence.setText(report["confidence"] + " confidence")
        self.result.setText(
            _proposal(self.plan)
            if self.plan
            else "Applied in project"
            if self.applied and not report["blocked"]
            else "Review only"
        )
        worst = report["worst_db"]

        def db(x):
            return "—" if x is None else f"{x:.2f} dB"

        self.metrics.setText(
            f"Worst band gap   {db(worst)}     ·     Predicted   {db(report['predicted_worst_db'])}     ·     Follow-up   {db(report['after_worst_db'])}"
        )
        q = report["quality"]
        details = []
        for key, title, unit in (
            ("min_snr_db", "SNR", "dB"),
            ("peak_dbfs", "Peak", "dBFS"),
            ("max_clock_ppm", "Drift", "ppm"),
            ("repeat_span_db", "Repeat span", "dB"),
        ):
            if q[key] is not None:
                details.append(f"{title} {q[key]:.2f} {unit}")
        self.quality.setText("   ·   ".join(details) + "\n" + " ".join(report["warnings"]))
        populate(
            self.grid,
            [
                [
                    r["seat"],
                    r["repeats"],
                    *[_gap(b["gap_db"]) for b in r["bands"]],
                    _gap(r["predicted_db"]),
                    _gap(r["actual_db"]),
                ]
                for r in report["seats"]
                if self.filter.currentData() in (None, r["seat"])
            ],
        )

    def rehearse(self, interrupt=False):
        if not self.plan:
            return
        try:
            outcome = rehearse(self.project.studio, self.plan, interrupt)
        except ValueError as exc:
            self.refresh()
            self.notice.setText(str(exc))
            return
        self.tabs.setCurrentIndex(2)
        populate(self.events, [(e["stage"], e["detail"]) for e in outcome["cycle"]["events"]])
        self.events.resizeRowsToContents()
        self.verified = None if interrupt else self.plan
        self.attach.setEnabled(not interrupt)
        self.apply.setEnabled(not interrupt and bool(self.plan.left_db or self.plan.right_db))
        self.notice.setText(
            "Interruption recovered. Run a complete rehearsal before applying."
            if interrupt
            else "Rehearsal passed on a copy. The project has not changed."
        )

    def commit(self, mode):
        plan = self.verified
        if not self.report or (mode != "log" and not plan):
            return
        key = self.pair.currentData()
        try:
            if mode == "apply":
                name = self.pair.currentText().replace("<", "‹")
                if (
                    QMessageBox.question(
                        self,
                        "Apply in Demo project?",
                        f"{name}\n{_proposal(plan)}? This changes only the project pair and records both scenes.",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    != QMessageBox.Yes
                ):
                    return
                if self.verified is not plan or key != self.pair.currentData():
                    raise ValueError("Pair or measurements changed. Review again.")
            if plan:
                validate_plan(self.project.studio, plan)
            self.project.record_calibration(
                key, self.report, None if mode == "log" else plan, apply=mode == "apply"
            )
        except ValueError as exc:
            self.refresh()
            self.notice.setText(str(exc))
            return
        self.applied |= mode == "apply"
        self.refresh()
        self.record.setEnabled(False)
        self.notice.setText(
            "Recorded in project history. Choose Save as… in Projects to keep the result."
        )

    def export(self, ext):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export all positions", "balance." + ext, ext.upper() + " (*." + ext + ")"
        )
        if path:
            try:
                save_report(self.report, path)
            except ValueError as exc:
                self.notice.setText(str(exc))
            else:
                self.notice.setText("Report saved for all listening positions.")
