"""A modeless bench notebook. Only listen to the controller's existing result signal."""

from time import monotonic

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .qualification import BY_CODE, CASES, MAX_NOTE, OBSERVATIONS, PHASES, RESULTS, Qualification
from .reviewui import fit_dialog

FRESH_SECONDS = 15


class _Choice(QComboBox):
    def __init__(self, name, values):
        super().__init__()
        # Fusion's menu scrollers cover part of a row. Choose a list before
        # Qt creates the delegate and allow all ten reversible checks.
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.addItems(values)
        self.setAccessibleName(name)
        self.setMaxVisibleItems(10)
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)

    def showPopup(self):
        # Compact the rows only on short displays. Let long case titles use
        # more width than the collapsed selector between Back and Next.
        space = self.screen().availableGeometry()
        above = self.mapToGlobal(self.rect().topLeft()).y() - space.top()
        below = space.height() - above - self.height()
        available = max(above, below) - 4  # leave room for the popup frame
        height = max(20, min(28, available // max(1, self.count())))
        view = self.view()
        style = (
            f"QAbstractItemView::item {{ min-height: {height}px; padding: 0 8px; }}"
            "QAbstractItemView::item:selected { background: #334c53; color: #edf2f9; }"
        )
        if view.styleSheet() != style:
            view.setStyleSheet(style)
        view.setMinimumWidth(min(view.sizeHintForColumn(0) + 2, space.width() - 4))
        super().showPopup()


class QualificationDialog(QDialog):
    def __init__(self, parent, *, live: bool, channels: tuple):
        super().__init__(parent)
        self.owner = parent
        self._live = live
        self._channels = channels
        self.book = None
        self.dirty = False
        self._sample = None
        self._panels = None
        self._expires = 0
        self.setWindowTitle("Hardware qualification  ·  ADAM Controller")
        self.setStyleSheet("""
        QScrollArea, QWidget#qualificationPage { background:#101318; border:0; }
        QScrollBar:vertical { background:#171b22; width:12px; }
        QScrollBar::handle:vertical { background:#57667a; min-height:26px; border-radius:6px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
        QProgressBar { background:#303946; border:0; border-radius:3px; }
        QProgressBar::chunk { background:#6be6bc; border-radius:3px; }
        QLineEdit#operatorNote, QPlainTextEdit#attemptLog {
            background:#171d26; color:#eef4ff; border:1px solid #475468;
            padding:6px; border-radius:6px; selection-background-color:#286d91;
        }
        QLineEdit#operatorNote:focus, QPlainTextEdit#attemptLog:focus { border-color:#a5d9ff; }
        """)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        self.mode = label("", "pill", wrap=True)
        layout.addLayout(
            row(label("Hardware qualification", "heading", wrap=True), None, self.mode)
        )
        self.progress = label("", wrap=True)
        layout.addWidget(self.progress)
        self.bar = QProgressBar()
        self.bar.setAccessibleName("Cases passed on all connected monitors")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setRange(0, len(CASES))
        layout.addWidget(self.bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("qualificationPage")
        page.setAttribute(Qt.WA_StyledBackground)
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 8, 0)
        self.phase = _Choice("Test phase", PHASES)
        self.side = _Choice("Monitor for this entry", ())
        self.step = _Choice("Qualification case", ())
        self.step.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.step.setMinimumContentsLength(8)
        self.prev = button("Back", lambda: self.move(-1))
        self.next = button("Next", lambda: self.move(1))
        body.addLayout(row(self.phase, None, self.side))
        navigation = row(self.prev, self.step, self.next)
        navigation.setStretch(1, 1)
        body.addLayout(navigation)

        guide, box = card()
        self.criterion = label("", "", wrap=True)
        self.warning = label("", wrap=True)
        self.reading = label("", "", wrap=True)
        self.reading.setStyleSheet("color:#6be6bc")
        self.current = label("", wrap=True)
        for item in (self.criterion, self.warning, self.reading, self.current):
            box.addWidget(item)
        body.addWidget(guide)
        self.outcome = _Choice("Operator result", ("Result…", *RESULTS))
        self.observed = _Choice("Operator observation", ("Evidence…", *OBSERVATIONS))
        self.evidence = row(self.outcome, self.observed)
        body.addLayout(self.evidence)
        self.note = QLineEdit()
        self.note.setObjectName("operatorNote")
        self.note.setAccessibleName("Private operator note")
        self.note.setPlaceholderText("Optional private note · excluded from reports")
        self.note.setMaxLength(MAX_NOTE)
        body.addWidget(self.note)
        self.confirm = QCheckBox("Target and setup verified")
        self.confirm.setAccessibleName("I checked the target and prerequisites")
        body.addWidget(self.confirm)
        self.record = button("Record result", self.record_attempt, "primary")
        self.log_toggle = button("History", self.toggle_log)
        body.addLayout(row(self.record, self.log_toggle, None))
        self.log = QPlainTextEdit()
        self.log.setObjectName("attemptLog")
        self.log.setReadOnly(True)
        self.log.setAccessibleName("Attempts on this monitor including private notes")
        self.log.setFixedHeight(115)
        self.log.hide()
        body.addWidget(self.log)
        body.addStretch()
        self.scroll.setWidget(page)
        layout.addWidget(self.scroll, 1)

        self.message = label("", wrap=True)
        layout.addWidget(self.message)
        self.new = button("New", self.begin, "chip")
        self.resume = button("Resume…", self.load, "chip")
        self.save = button("Save private…", self.save_copy, "chip")
        self.close_button = button("Hide", self.hide, "chip")
        layout.addLayout(row(self.new, self.resume, self.save, None, self.close_button))
        self.format = _Choice("Report format", ("HTML", "CSV", "JSON"))
        self.export = button("Export report…", self.export_copy)
        layout.addLayout(row(label("Redacted report", wrap=True), self.format, self.export, None))
        self.phase.currentIndexChanged.connect(self.change_phase)
        self.step.currentIndexChanged.connect(self.change_case)
        self.side.currentIndexChanged.connect(self.change_case)
        self.change_phase()
        self.begin()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.expire)
        self.panel_timer = QTimer(self)
        self.panel_timer.setSingleShot(True)
        self.panel_timer.setTimerType(Qt.PreciseTimer)
        self.panel_timer.timeout.connect(self.expire_panel)
        session = getattr(parent, "session", None)
        if session is not None:
            session.finished.connect(self.sample)
            session.changed.connect(self.changed)
        fit_dialog(self, 650, 664)
        self.phase.setFocus()

    def connection(self):
        channels = tuple(getattr(self.owner, "pair", self._channels) or ())
        live = getattr(self.owner, "live", self._live)
        if not channels:
            return (), "Disconnected"
        if not live:
            return channels, "Demo"
        return channels, "Lab" if getattr(self.owner, "loopback", False) else "LAN"

    def begin(self):
        if self.dirty:
            self.message.setText("Save your private session before starting another.")
            return
        channels, source = self.connection()
        try:
            self.book = Qualification(channels, source) if channels else None
        except ValueError:
            self.message.setText("Check the model and identity of each monitor.")
            return
        self.reset()
        self.message.setText(
            "Log only. Use the controller separately. Save before quitting."
            if self.book
            else "Browse only. Connect or enter Demo, then choose New."
        )

    def reset(self):
        self._sample = None
        self._panels = None
        self.dirty = False
        self.side.clear()
        self.side.addItems(self.book.sides if self.book else ("Monitor",))
        self.side.setEnabled(bool(self.book and len(self.book.sides) == 2))
        self.mode.setText(
            (
                self.book.source
                if self.book.source == "LAN"
                else f"{self.book.source} · Hardware NOT RUN"
            )
            if self.book
            else "Offline"
        )
        self.mode.setAccessibleName(self.mode.text())
        self.phase.setCurrentIndex(0)
        self.step.setCurrentIndex(0)
        self.change_case()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Wide fallback fonts can require more than 500 px for the two selectors.
        available = self.contentsRect().width() - self.layout().contentsMargins().left() * 2 - 30
        needed = self.outcome.sizeHint().width() + self.observed.sizeHint().width() + 8
        self.evidence.setDirection(
            QBoxLayout.TopToBottom if needed > available else QBoxLayout.LeftToRight
        )
        self.explain_step()

    def explain_step(self):
        case = BY_CODE[self.code]
        title = self.step.currentText()
        truncated = self.step.fontMetrics().horizontalAdvance(title) + 48 > self.step.width()
        self.criterion.setText(f"{case.title}\n{case.criterion}" if truncated else case.criterion)

    def expire(self):
        self._sample = None
        self._panels = None
        self.confirm.setChecked(False)
        self.refresh()

    def expire_panel(self):
        self._panels = None
        if self.code in ("H03", "H26"):
            self.confirm.setChecked(False)
            self.refresh()

    @Slot(object, object)
    def changed(self, targets, fields):
        self.expire_panel()
        self.expire()

    @property
    def code(self):
        return self.step.currentData()

    def change_phase(self):
        self.step.blockSignals(True)
        self.step.clear()
        for case in CASES:
            if case.phase == self.phase.currentText():
                self.step.addItem(f"{case.code}  ·  {case.title}", case.code)
        self.step.blockSignals(False)
        self.change_case()

    def move(self, offset):
        case = CASES[CASES.index(BY_CODE[self.code]) + offset]
        self.phase.setCurrentText(case.phase)
        self.step.setCurrentIndex(self.step.findData(case.code))

    def change_case(self):
        case = BY_CODE[self.code]
        self.prev.setEnabled(case != CASES[0])
        self.next.setEnabled(case != CASES[-1])
        self.step.setToolTip(self.step.currentText())
        self.explain_step()
        self.warning.setText(
            "Use read-only access. Compare physical labels privately."
            if case.phase == PHASES[0]
            else "Confirm authorization, backups and upstream mute or disconnection. "
            "Stop on unexpected changes. Never interrupt a pending write."
        )
        self.outcome.setCurrentIndex(0)
        self.observed.setCurrentIndex(0)
        self.note.clear()
        self.confirm.setChecked(False)
        self.log.hide()
        self.log_toggle.setText("History")
        self.refresh()

    @Slot(object)
    def sample(self, result):
        # No initial cache or failed, cross-session or old status may attest a live pass.
        if (
            result.error
            or result.action != "poll"
            or (self._panels and self._panels[0] != result.channels)
        ):
            self._panels = None
        if result.error or result.action == "disconnect":
            self._sample = None
            self.confirm.setChecked(False)
        elif result.channels:
            sample = (tuple(result.channels), self.connection()[1]) if result.live else None
            if sample != self._sample:
                self.confirm.setChecked(False)
            self._sample = sample
            self._expires = monotonic() + FRESH_SECONDS
            if sample:
                self.timer.start(FRESH_SECONDS * 1000)
            else:
                self.timer.stop()
            if result.action == "pair_review" and result.review:
                self._panels = (tuple(result.channels), result.review.readings, monotonic() + 60)
                self._panel_used = None
                self.panel_timer.start(60000)
        if self.isVisible():
            self.refresh()

    def current_reading(self):
        channels, source = self.connection()
        if not self.book or not channels or getattr(self.owner, "recovery", False):
            return None
        if source != "Demo" and (
            self._sample != (channels, source) or monotonic() >= self._expires
        ):
            return None
        try:
            panels = None
            if self.code in ("H03", "H26") and self._panels:
                original, rows, expiry = self._panels
                if (
                    channels == original
                    and monotonic() < expiry
                    and self._panel_used in (None, self.code)
                ):
                    panels = rows
            values = self.book.readings(channels, source, panels)
            return values[self.side.currentIndex()]
        except (IndexError, ValueError):
            return None

    def refresh(self):
        known = self.book is not None and self.side.currentIndex() >= 0
        for widget in (
            self.outcome,
            self.observed,
            self.note,
            self.confirm,
            self.record,
            self.save,
            self.export,
            self.log_toggle,
        ):
            widget.setEnabled(known)
        if not known:
            self.progress.setText("26 checks · No hardware results")
            self.bar.setValue(0)
            self.reading.clear()
            self.current.clear()
            return
        side = self.side.currentText()
        complete = sum(
            all(self.book.status(case.code, s) == "PASS" for s in self.book.sides) for case in CASES
        )
        self.bar.setValue(complete)
        name = " / ".join(self.book.models)
        dirty = " · Unsaved" if self.dirty else ""
        entries = "1 entry" if self.book.count == 1 else f"{self.book.count} entries"
        self.progress.setText(
            f"{name}   ·   {complete}/{len(CASES)} checks passed   ·   {entries}{dirty}"
        )
        reading = self.current_reading()
        self.reading.setText(
            f"{side} · {reading.describe()}"
            if reading
            else "Channel unavailable. Wait for a fresh reading from the original target."
        )
        blocker = self.book.prerequisite(self.code, side, reading)
        if (
            not blocker
            and self.book.source == "LAN"
            and getattr(self.owner, "enabled", False)
            and (self.code <= "H08" or self.code >= "H19")
        ):
            blocker = "Lock controls before recording a pass."
        status = self.book.status(self.code, side)
        self.current.setText(f"{side} · {status}" + (f"   ·   {blocker}" if blocker else ""))
        return blocker

    def record_attempt(self):
        blocker = self.refresh()
        if not self.book or not self.outcome.currentIndex() or not self.observed.currentIndex():
            self.message.setText("Select a result and an observation for this monitor.")
            return
        result = self.outcome.currentText()
        if result == "PASS" and (blocker or not self.confirm.isChecked()):
            self.message.setText(blocker or "Confirm the prerequisites for this observation.")
            return
        side = self.side.currentText()
        try:
            self.book.record(
                self.code,
                side,
                result,
                self.observed.currentText(),
                self.current_reading(),
                self.note.text().strip(),
            )
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.dirty = True
        if self.code in ("H03", "H26") and self._panels:
            self._panel_used = self.code
        self.change_case()
        self.message.setText(f"Recorded {self.code} for {side}. Save a private copy to resume.")

    def toggle_log(self):
        show = self.log.isHidden()
        if show:
            items = self.book.history(self.code, self.side.currentText())
            self.log.setPlainText(
                "\n\n".join(
                    f"{a.recorded_utc} · {a.result} · {a.observation}\n"
                    f"{a.reading.describe() if a.reading else 'No reading'}\n{a.note}"
                    for a in reversed(items)
                )
                or "No previous attempts on this side."
            )
        self.log.setVisible(show)
        self.log_toggle.setText("Hide history" if show else "History")
        if show:
            self.scroll.ensureWidgetVisible(self.log)

    def load(self):
        if self.dirty:
            self.message.setText("Save the current session before resuming another.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Resume private session", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.book = Qualification.resume(path, *self.connection())
        except (ValueError, OSError):
            self.message.setText(
                "Choose a valid private session for this version and ordered targets."
            )
            return
        self.reset()
        self.message.setText("Resumed recorded attempts. Check current readings before continuing.")

    def save_copy(self):
        self.write("json", private=True)

    def export_copy(self):
        self.write(self.format.currentText().lower(), private=False)

    def write(self, kind, private):
        if not self.book:
            return
        title = "Save private notes and identity hashes" if private else "Export redacted report"
        name = "private-session" if private else "qualification-report"
        path, _ = QFileDialog.getSaveFileName(
            self,
            title,
            f"{name}.{kind}",
            f"{kind.upper()} (*.{kind})",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            if private:
                self.book.save(path)
                self.dirty = False
                self.refresh()
            else:
                self.book.export(path, kind)
        except FileExistsError:
            self.message.setText("Choose a new filename. Existing files are protected.")
        except (ValueError, OSError):
            self.message.setText("Could not write this file. Choose another location.")
        else:
            self.message.setText(
                "Saved private session. Keep the file local."
                if private
                else "Report saved without notes or identifiers. Save a private copy to resume."
            )


def show_qualification(owner):
    dialog = getattr(owner, "qualification_dialog", None)
    if dialog is None:
        dialog = QualificationDialog(owner, live=owner.live, channels=tuple(owner.pair or ()))
        owner.qualification_dialog = dialog
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
