"""Offline-first survey workspace. The phone cannot start playback or reach a speaker."""

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QBoxLayout,
    QDialog,
    QFileDialog,
    QGridLayout,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import survey, surveydraft, surveyinsights, surveyio, surveyreadiness
from .desktopcontrols import ChoiceBox
from .dialogs import button, card, label, row
from .phoneui import PhoneTab
from .reviewui import fit_dialog
from .surveyinsightsui import ListeningArea, Retakes
from .surveymap import SurveyMap
from .surveyplayer import SurveyPlayer
from .surveyreadinessui import CalibrationReadiness

_HINTS = {
    "Check": "Keep still for the whole test. Compare the −6 dB reference step and return at the seat. Repeat for each side before recording a stage.",
    "Guided": "Stay still at ear height. Keep Left connected for the two timing chirps, even when measuring Right. Repeat each side before moving 20 cm.",
    "Roaming": "Hold still for the first 5 seconds. During steady noise, move slowly around the selected area with consistent mic orientation. Record through the final marker.",
}


class _Events(QObject):
    finished = Signal(object)


class _Analysis(QRunnable):
    def __init__(self, function, args):
        super().__init__()
        self.events = _Events()
        self.function = function
        self.args = args

    def run(self):
        try:
            result = self.function(*self.args)
        except (ValueError, OSError, RuntimeError) as exc:
            result = str(exc) or "Cannot analyze this take."
        except Exception:
            result = "Analysis failed. Check the recording and repeat."
        finally:
            self.args = ()
        self.events.finished.emit(result)


def _choices(title, options):
    box = ChoiceBox(title)
    box.addItems(options)
    box.setMinimumContentsLength(10)
    box.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
    return box


def _scroll(page):
    view = QScrollArea()
    view.setWidgetResizable(True)
    view.setWidget(page)
    view.viewport().setAutoFillBackground(False)
    page.setAutoFillBackground(False)
    view.setFrameShape(QScrollArea.NoFrame)
    return view


class SurveyDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Room survey  ·  ADAM Controller")
        self.demo_enabled = getattr(owner, "demo_enabled", False)
        self.rows = []
        self.job = None
        self.dirty = False
        self.draft = None
        self.setStyleSheet("""
            QTabWidget::pane { border:0; margin-top:6px; }
            QTabBar::tab { background:#1b2029; color:#bac7d7; padding:9px 9px;
                border-bottom:2px solid #35404f; }
            QTabBar::tab:selected { color:#6be6bc; border-color:#6be6bc; }
            QLineEdit, QSpinBox {background:#1b2029; color:#edf2f9; padding:6px; border:1px solid #39424f;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 16, 19, 15)
        layout.setSpacing(10)
        self.count = label("", "pill")
        self.reset = button("New", self.clear)
        self.load = button("Open…", self.open_file)
        self.save = button("Save as…", self.save_file)
        self.export = button("Export…", self.export_file)
        self.header = QWidget()
        self.header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.top = QBoxLayout(QBoxLayout.TopToBottom, self.header)
        self.top.setContentsMargins(0, 0, 0, 0)
        self.top.addLayout(row(label("Room survey", "heading"), self.count, None))
        self.top.addLayout(row(None, self.reset, self.load, self.save, self.export))
        layout.addWidget(self.header)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Room survey workflow")
        self.condition_warning = label(
            "Monitor settings changed between snapshots. Check Readiness before interpreting differences.",
            wrap=True,
        )
        self.condition_warning.setStyleSheet("color:#ffc57a")
        layout.addWidget(self.condition_warning)
        self.capture = QWidget()
        self.phone = PhoneTab()
        self.review = SurveyMap()
        self.readiness = CalibrationReadiness(self, owner)
        self.conditions_changed = False
        self.retakes = Retakes(self)
        self.area = ListeningArea(self)
        self.readiness.conditions.connect(self._insights)
        self._capture_page()
        for title, page in (
            ("Capture", self.capture),
            ("Phone", self.phone),
            ("Review", self.review),
            ("Readiness", self.readiness),
            ("Retakes", self.retakes),
            ("Listening area", self.area),
        ):
            self.tabs.addTab(_scroll(page), title)
        self.tabs.setTabToolTip(5, "Listening area")
        layout.addWidget(self.tabs, 1)
        self.draft_error = label("", wrap=True)
        self.draft_error.setStyleSheet("color:#ffc57a")
        self.draft_error.hide()
        layout.addWidget(self.draft_error)
        self.status = label(
            "Start with Check. Pair a phone or import a mono recording. No speaker settings are changed.",
            wrap=True,
        )
        self.status.setMinimumHeight(36)
        self.retake_hint = False
        self.tabs.currentChanged.connect(self._clear_retake_hint)
        self.done_button = button("Close", self.reject)
        footer = row(self.status, self.done_button)
        footer.setStretch(0, 1)
        layout.addLayout(footer)
        self.phone.received.connect(self._receive)
        self.phone.changed.connect(self._refresh)
        self.player.changed.connect(self._refresh)
        self.player.message.connect(self.notice)
        self.mode.currentTextChanged.connect(self._mode)
        for box in (self.zone, self.side, self.stage):
            box.currentIndexChanged.connect(self._target)
        self.review.set_rows([])
        self._insights(False)
        self._mode()
        fit_dialog(self, 1000, 723)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Leave enough room for the largest counter and avoid eliding workflow tabs.
        room = self.width() - 38
        needed = sum(self.top.itemAt(i).minimumSize().width() for i in range(2))
        self.top.setDirection(
            QBoxLayout.TopToBottom if room < needed + 56 else QBoxLayout.LeftToRight
        )
        compact = self.tabs.tabBar().fontMetrics().horizontalAdvance("Listening area") > room / 5
        self.tabs.setTabText(5, "Area" if compact else "Listening area")
        style = "QTabBar::tab {font-size:12px; padding:9px 5px;}" if compact else ""
        if self.tabs.tabBar().styleSheet() != style:
            self.tabs.tabBar().setStyleSheet(style)

    def _capture_page(self):
        layout = QVBoxLayout(self.capture)
        layout.setContentsMargins(1, 5, 7, 4)
        layout.setSpacing(10)
        self.target_panel, controls = card()
        self.mode = _choices("Measurement", list(survey.LOCATIONS))
        self.zone = _choices("Position or area", [])
        self.side = _choices("Speaker", ["Left", "Right"])
        self.stage = _choices("Comparison stage", survey.STAGES)
        fields = QGridLayout()
        fields.setHorizontalSpacing(14)
        for i, (name, box) in enumerate(
            (
                ("MEASUREMENT", self.mode),
                ("POSITION OR AREA", self.zone),
                ("SPEAKER", self.side),
                ("STAGE", self.stage),
            )
        ):
            fields.addWidget(label(name, "kicker"), 0, i)
            fields.addWidget(box, 1, i)
            fields.setColumnStretch(i, 3 if i == 1 else 2)
        controls.addLayout(fields)
        self.instructions = label("", "", wrap=True)
        controls.addWidget(self.instructions)
        self.coverage = label("", wrap=True)
        self.next = button("Next missing", self.advance)
        progress = row(self.coverage, self.next)
        progress.setStretch(0, 1)
        controls.addLayout(progress)
        layout.addWidget(self.target_panel)
        self.actions, self.operations = card()
        self.pair = button("Phone setup", lambda: self.tabs.setCurrentIndex(1))
        self.wav = button("Import WAV…", self.import_file, "primary")
        self.signal = button("Save test WAV…", self.write_signal)
        self.example = button("Simulate take", self.simulate)
        self.example.setVisible(self.demo_enabled)
        self.operations.addLayout(row(self.pair, self.wav, self.signal, None, self.example))
        self.operations.addWidget(
            label(
                "For live measurements, prepare playback on the computer. Start the phone recorder first, then confirm playback within 5 s. Keep levels and mic orientation fixed.",
                wrap=True,
            )
        )
        self.player = SurveyPlayer()
        self.operations.addWidget(self.player)
        layout.addWidget(self.actions)
        result, body = card()
        self.last = label("", "", wrap=True)
        self.remove = button("Undo last", self.undo)
        self.show_review = button("Review results", lambda: self.tabs.setCurrentIndex(2))
        body.addLayout(row(label("LATEST TAKE", "kicker"), None, self.remove, self.show_review))
        body.addWidget(self.last)
        self.timing = label("", wrap=True)
        self.timing.setVisible(False)
        body.addWidget(self.timing)
        layout.addWidget(result)
        self.draft_panel, local = card()
        self.keep_draft = button("Keep draft…", self.toggle_draft)
        self.open_draft = button("Recover draft…", self.recover_draft)
        self.draft_label = label("Autosave off", wrap=True)
        local.addLayout(row(self.draft_label, None, self.keep_draft, self.open_draft))
        local.addWidget(
            label(
                "Optional local copy of readings and take history after each edit. "
                "No audio or connection details. Recovery leaves autosave off.",
                wrap=True,
            )
        )
        layout.addWidget(self.draft_panel)
        layout.addStretch(1)

    def task(self):
        return surveyio.target(
            self.mode.currentText(),
            self.side.currentText(),
            self.zone.currentText(),
            self.stage.currentText(),
        )

    def _mode(self):
        with QSignalBlocker(self.zone):
            self.zone.clear()
            self.zone.addItems(survey.LOCATIONS[self.mode.currentText()])
        self.zone.setEnabled(self.zone.count() > 1)
        self._target()

    def _target(self):
        self._clear_retake_hint()
        task = self.task()
        self.phone.configure(task)
        self.player.configure(task)
        mode = task["mode"]
        self.instructions.setText(f"{surveyio.DURATION[mode]} s  ·  " + _HINTS[mode])
        self._refresh()

    def _refresh(self):
        recording = self.player.active
        busy = self.job is not None or recording or self.readiness.stage is not None
        self.readiness.setEnabled(not busy)
        self.retakes.setEnabled(not busy)
        self.retakes.history.setEnabled(bool(self.rows) and not self.phone.server)
        self.retakes.example.setEnabled(not self.phone.server)
        self.area.setEnabled(not busy)
        self.readiness.update_evidence()
        demo = bool(self.rows and self.rows[0]["origin"] == "Demo")
        self.phone.paused = busy
        self.tabs.tabBar().setEnabled(not recording and not self.readiness.stage)
        self.tabs.setTabEnabled(1, not demo and not busy)
        self.target_panel.setEnabled(not busy)
        self.draft_panel.setEnabled(not busy)
        self.reset.setEnabled(not busy)
        self.load.setEnabled(not busy)
        self.save.setEnabled(bool(self.rows) and not busy)
        self.export.setEnabled(self.save.isEnabled())
        self.remove.setEnabled(self.save.isEnabled())
        self.show_review.setEnabled(self.save.isEnabled())
        self.example.setEnabled(
            self.demo_enabled and (not self.rows or demo) and not self.phone.server and not busy
        )
        self.signal.setEnabled(not busy)
        self.wav.setEnabled(not busy and not demo)
        self.pair.setEnabled(not busy and not demo)
        self.player.setEnabled(not demo and not self.job and not self.readiness.stage)
        self.done_button.setEnabled(not self.job and not self.readiness.stage)
        n = len(self.rows)
        prefix = "DEMO" if demo else "SURVEY"
        self.count.setText(f"{prefix} · {n} / {survey.MAX_ROWS}" + (" *" if self.dirty else ""))
        left = surveyio.missing(self.rows, self.mode.currentText(), self.stage.currentText())
        total = 2 * self.zone.count()
        self.coverage.setText(
            f"{self.stage.currentText()}  ·  {total - len(left)} / {total} targets without blocking warnings. "
            + (
                "Use New to switch to recorded data."
                if demo
                else "Repeat at each target for confidence."
            )
        )
        self.next.setEnabled(bool(left))
        if not n:
            self.last.setText(
                "No takes yet. Review will compare matched positions, channels and measurement sources."
            )
        else:
            r = self.rows[-1]
            parts = [
                r["origin"],
                r["stage"],
                r["mode"],
                r["zone"],
                r["side"],
                f"{r['rate'] / 1000:g} kHz",
            ]
            if r["step_error"] is not None:
                parts.append(f"step error {r['step_error']:+z.2f} dB")
            self.last.setText(
                "  ·  ".join(parts)
                + f"\nSNR {r['snr']:.1f} dB     Peak {r['peak']:.1f} dBFS     "
                + f"Marker drift {r['drift']:+z.0f} ppm     Processing {r['processing']}"
            )

    def advance(self):
        mode = self.mode.currentText()
        todo = surveyio.missing(self.rows, mode, self.stage.currentText())
        if todo:
            with QSignalBlocker(self.zone), QSignalBlocker(self.side):
                self.zone.setCurrentText(todo[0]["zone"])
                self.side.setCurrentText(todo[0]["side"])
            self._target()

    def notice(self, message):
        self.retake_hint = False
        self.status.setText(message)

    def _clear_retake_hint(self):
        if self.retake_hint:
            self.notice("")

    def _insights(self, changed):
        if self.draft and self.conditions_changed != changed:
            self._checkpoint(changed)
        self.conditions_changed = changed
        advice, reports = surveyinsights.analyze(self.rows, changed=changed)
        self.retakes.update_rows(advice, bool(self.rows))
        self.area.update_rows(reports)

    def select_retake(self, item):
        if self.job or self.player.active or self.readiness.stage:
            return
        if not item.task:
            self.tabs.setCurrentIndex(3)
            return
        if self.phone.server:
            self.notice("Stop phone sharing before selecting a retake.")
            return
        self._select_task(item.task)
        self.notice(f"Match this setup before repeating · {item.setup}")
        self.retake_hint = True

    def _select_task(self, task):
        with (
            QSignalBlocker(self.mode),
            QSignalBlocker(self.zone),
            QSignalBlocker(self.side),
            QSignalBlocker(self.stage),
        ):
            self.mode.setCurrentText(task["mode"])
            self.zone.clear()
            self.zone.addItems(survey.LOCATIONS[task["mode"]])
            self.zone.setEnabled(self.zone.count() > 1)
            self.zone.setCurrentText(task["zone"])
            self.side.setCurrentText(task["side"])
            self.stage.setCurrentText(task["stage"])
        self._target()
        self.tabs.setCurrentIndex(0)

    def _analyze(self, func, *args):
        if self.job or self.player.active:
            return
        self.job = _Analysis(func, args)
        self.job.events.finished.connect(self._complete, Qt.QueuedConnection)
        self._refresh()
        self.notice(
            "Checking generated samples…"
            if func is surveyreadiness.rehearse
            else "Checking the signal, timing and microphone quality…"
        )
        QThreadPool.globalInstance().start(self.job)

    @Slot(object)
    def _complete(self, result):
        rehearsal = self.job.function is surveyreadiness.rehearse
        self.job = None
        self._refresh()
        if rehearsal:
            self.readiness.synthetic.setText("Demo · " + result)
            self.notice("Silent rehearsal ended. Survey takes and monitor settings unchanged.")
            return
        if isinstance(result, str):
            self.notice(result + " Previous takes retained.")
            return
        try:
            self._replace([*self.rows, result], True)
        except ValueError as exc:
            self.notice(str(exc))
            return
        flags = list(dict.fromkeys(result["warnings"] + survey.blockers(result)))
        self.notice(
            " ".join(flags)
            if flags
            else "Take accepted. Repeat here or select Next missing. Use Review to compare locations."
        )

    def _replace(self, rows, dirty):
        clean = survey.validate(rows)
        self.review.set_rows(clean)
        self.rows = clean
        self.dirty = dirty
        self._insights(self.conditions_changed)
        if self.draft and dirty:
            self._checkpoint(self.conditions_changed)
        self._refresh()

    def _receive(self, packet):
        if packet["task"] != self.task() or self.job or self.player.active:
            self.notice("Target changed. Record the selected target again.")
            return
        self.tabs.setCurrentIndex(0)
        self._timing(packet["timing"])
        self._analyze(
            surveyio.record,
            packet["task"],
            packet["samples"],
            packet["rate"],
            packet["processing"],
            "Phone",
        )

    def _timing(self, text=""):
        self.timing.setText(text)
        self.timing.setVisible(bool(text))

    def simulate(self):
        if self.demo_enabled and self.example.isEnabled():
            self._timing()
            self._analyze(surveyio.example, self.task())

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import mono 16-bit phone recording", "", "WAV (*.wav)"
        )
        if path:
            self._timing()
            self._analyze(surveyio.read_wav, path, self.task())

    def write_signal(self):
        task = self.task()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save 48 kHz stereo test signal",
            f"{task['mode']}-{task['side']}.wav",
            "WAV (*.wav)",
        )
        if path:
            try:
                surveyio.write_signal(path, task)
                self.notice(
                    "Reference saved. No playback started. Use a low interface level, check routing and remove headphones before playing."
                )
            except ValueError as e:
                self.notice(str(e))

    def undo(self):
        if self.rows and not self.job:
            if any(r.get("replaced_by") == len(self.rows) for r in self.rows):
                self.notice(
                    "Undo the replacement in Retakes → Take history before removing this take."
                )
                return
            self._timing()
            autosaving = self.draft is not None
            self._replace(self.rows[:-1], True)
            if self.draft is not None:
                detail = "Recovery draft updated."
            elif autosaving:
                detail = "Recovery draft could not be updated."
            else:
                detail = "Saved files remain unchanged."
            self.notice("Removed the last take. " + detail)

    def discard(self):
        return (
            not self.dirty
            or QMessageBox.question(
                self,
                "Discard changes?",
                "Discard unsaved survey changes?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        )

    def clear(self):
        if self.discard():
            self._detach_draft()
            self.phone.stop()
            self.readiness.reset()
            self._timing()
            self._replace([], False)
            self.tabs.setCurrentIndex(0)
            self.notice("New survey. Start with a stationary microphone check.")

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open a saved survey", "", "Room survey (*.json)"
        )
        if path:
            try:
                rows = survey.load(path)
                if not self.discard():
                    return
                self._detach_draft()
                self.phone.stop()
                self.readiness.reset()
                self._timing()
                self._replace(rows, False)
                self.tabs.setCurrentIndex(2)
                self.notice(
                    "Survey opened for review. Keep the reference setup unchanged for follow-up captures."
                )
            except ValueError as e:
                self.notice(str(e))

    def _detach_draft(self):
        self.draft = None
        self.keep_draft.setText("Keep draft…")
        self.draft_label.setText("Autosave off")
        self.draft_error.hide()

    def _checkpoint(self, changed):
        try:
            self.draft.save(self.rows, self.task(), changed)
        except ValueError as exc:
            self._detach_draft()
            self.draft_error.setText(f"Autosave off. {exc} Current readings remain in this window.")
            self.draft_error.show()
        else:
            self.draft_label.setText(f"Draft saved · {survey.take_count(len(self.rows))}")
            self.keep_draft.setText("Stop autosave")
            self.draft_error.hide()

    def toggle_draft(self):
        if not self.draft_panel.isEnabled():
            return
        if self.draft:
            self._detach_draft()
            self.notice("Autosave stopped. Your last draft stays on disk.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Keep a local recovery draft",
            "survey.adamdraft",
            "Survey draft (*.adamdraft)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if path and self.draft_panel.isEnabled():
            self.notice("")
            self.draft = surveydraft.Draft(path)
            self._checkpoint(self.conditions_changed)

    def recover_draft(self):
        if not self.draft_panel.isEnabled():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Recover a local survey draft", "", "Survey draft (*.adamdraft)"
        )
        if not path:
            return
        try:
            state = surveydraft.recover(path)
        except ValueError as exc:
            self.notice(str(exc))
            return
        if state.rows and state.rows[0]["origin"] == "Demo" and not self.demo_enabled:
            self.notice("Enable Demo before recovering simulated takes.")
            return
        previous = self.rows
        if not self.draft_panel.isEnabled() or not self.discard():
            return
        # The confirmation dialog runs an event loop. Never discard a phone
        # take that arrived while the operator was reviewing that question.
        if self.rows is not previous or not self.draft_panel.isEnabled():
            self.notice("Survey changed during recovery. Review the new take first.")
            return
        self._detach_draft()
        self.phone.stop()
        self.player.reset_route()
        self.readiness.reset()
        self._timing()
        self.conditions_changed = state.changed
        self.condition_warning.setVisible(state.changed)
        self._replace(state.rows, bool(state.rows))
        self._select_task(state.target)
        self.notice(
            "Draft recovered. Phone sharing, playback and autosave are off. "
            "Check the setup before recording. Use Keep draft to start a new copy."
        )

    def save_file(self):
        self._write("Save a new survey", "survey.json", "Survey (*.json)")

    def export_file(self):
        self._write("Export comparison", "survey.html", "HTML (*.html);;CSV (*.csv)")

    def _write(self, title, filename, filters):
        path, kind = QFileDialog.getSaveFileName(self, title, filename, filters)
        if path:
            if kind == "CSV (*.csv)" and path.lower().endswith(".html"):
                path = path[:-5] + ".csv"
            try:
                survey.save(path, self.rows)
                if path.lower().endswith(".json"):
                    self.dirty = False
                    self._refresh()
                self.notice("Saved locally. Survey files exclude recordings and network details.")
            except ValueError as e:
                self.notice(str(e))

    def reject(self):
        if self.player.active:
            self.player.stop()
            return
        if not self.job and not self.readiness.stage and self.discard():
            self._detach_draft()
            self.phone.stop()
            super().reject()
