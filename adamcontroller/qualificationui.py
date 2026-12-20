"""A modeless bench notebook. Only listen to the controller's existing result signal."""

from math import ceil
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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .qualification import (
    BY_CODE,
    CASES,
    DISCOVERY,
    LED_CASES,
    MAX_NOTE,
    OBSERVATIONS,
    PHASES,
    READBACK,
    RESULTS,
    SNAPSHOT_CASES,
    Qualification,
)
from .reviewui import fit_dialog, populate, table

FRESH_SECONDS = 15
COUNTDOWN = 5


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
        view = self.view()
        # Keep all rows visible at 200% on a short screen without cropping text.
        minimum = max(18, view.fontMetrics().height() + 1)
        height = max(minimum, min(28, available // max(1, self.count())))
        style = (
            f"QAbstractItemView::item {{ min-height: {height}px; padding: 0 8px; }}"
            "QAbstractItemView::item:selected { background: #334c53; color: #edf2f9; }"
        )
        if view.styleSheet() != style:
            view.setStyleSheet(style)
        view.setMinimumWidth(min(view.sizeHintForColumn(0) + 2, space.width() - 4))
        super().showPopup()
        # On a short Windows desktop Qt can clip the list to the space on one
        # side of the button even though all rows fit on the screen. Let the
        # popup overlap the button by the deficit, keeping the text full size.
        popup = view.window()
        if view.isVisible() and popup is not self.window():
            content = sum(view.sizeHintForRow(i) for i in range(self.count()))
            extra = content - view.viewport().height()
            if extra > 0 and popup.height() + extra <= space.height():
                rect = popup.geometry()
                bottom = rect.bottom()
                rect.setHeight(rect.height() + extra)
                if rect.top() < self.mapToGlobal(self.rect().topLeft()).y():
                    rect.moveBottom(bottom)
                rect.moveTop(max(space.top(), min(rect.top(), space.bottom() - rect.height() + 1)))
                popup.setGeometry(rect)
                view.doItemsLayout()
                view.scrollToTop()


class OutstandingDialog(QDialog):
    """List the latest unpassed checks by slot without changing the private log."""

    def __init__(self, wizard):
        super().__init__(wizard)
        self.setWindowTitle("Outstanding checks  ·  ADAM Controller")
        self.book = wizard.book
        layout = QVBoxLayout(self)
        discovery = []
        for side in self.book.sides:
            entries = self.book.history("H01", side)
            discovery.append(f"{side} · {entries[-1].discovery if entries else DISCOVERY[0]}")
        layout.addWidget(label("Automatic search    " + "    /    ".join(discovery), wrap=True))
        layout.addWidget(label("H01 tracks cabinet identity separately from search.", wrap=True))
        self.retests = QCheckBox("Only previously attempted")
        layout.addWidget(self.retests)
        self.grid = table(("Monitor", "Check", "Latest result"))
        self.grid.setAccessibleName("Outstanding checks by monitor")
        self.grid.horizontalHeader().setMinimumSectionSize(120)
        self.grid.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.grid, 1)
        self.select = button("Open check", self.accept, "primary")
        self.status = label("", wrap=True)
        layout.addLayout(row(self.status, None, self.select, button("Cancel", self.reject)))
        self.grid.cellActivated.connect(self.accept)
        self.retests.toggled.connect(self.refresh)
        self.refresh()
        fit_dialog(self, 755, 510)

    def refresh(self):
        self.rows = self.book.outstanding(attempted_only=self.retests.isChecked())
        populate(self.grid, [(s, f"{c.code} · {c.title}", r) for c, s, r in self.rows])
        self.status.setText(f"{len(self.rows)} remaining" if self.rows else "No matches")
        self.select.setEnabled(bool(self.rows))
        if self.rows:
            self.grid.setCurrentCell(0, 0)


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
        QSpinBox { background:#252c36; color:#edf2f9; padding:5px 8px;
            border:1px solid #475468; border-radius:5px; }
        QSpinBox:focus { border-color:#6be6bc; }
        QSpinBox QLineEdit { background:transparent; color:#edf2f9; }
        QLineEdit#operatorNote, QPlainTextEdit#attemptLog {
            background:#171d26; color:#eef4ff; border:1px solid #475468;
            padding:6px; border-radius:6px; selection-background-color:#286d91;
        }
        QLineEdit#operatorNote:focus, QPlainTextEdit#attemptLog:focus { border-color:#a5d9ff; }
        """)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        self.mode = label("", "pill", wrap=True)
        title = row(label("Hardware qualification", "heading", wrap=True), self.mode)
        title.setStretch(0, 3)
        title.setStretch(1, 2)
        layout.addLayout(title)
        self.progress = label("", wrap=True)
        self.todo = button("Outstanding…", self.outstanding, "chip")
        summary = row(self.progress, self.todo)
        summary.setStretch(0, 1)
        layout.addLayout(summary)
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
        self.discovery_label = label("Automatic search")
        self.discovery = _Choice("Automatic search result for this monitor", DISCOVERY)
        body.addLayout(row(self.discovery_label, self.discovery, None))
        self.visual, visual = card()
        self.readback = _Choice("Intermediate electronic readback", READBACK)
        self.interval = QSpinBox()
        self.interval.setAccessibleName("Observation interval in seconds")
        self.interval.setRange(5, 120)
        self.interval.setSuffix(" s")
        self.interval.setValue(15)
        self.interval.setMinimumWidth(104)
        self.ready = button("Ready to observe", self.toggle_cue)
        self.cue = label("", wrap=True)
        self.cue.setStyleSheet("color:#a5d9ff; font-weight:600")
        visual.addWidget(self.cue)
        visual.addLayout(row(self.ready, self.interval, None))
        visual.addLayout(row(label("Intermediate readback", wrap=True), self.readback, None))
        body.addWidget(self.visual)
        self.cue_timer = QTimer(self)
        self.cue_timer.timeout.connect(self.tick)
        self.cue_timer.setInterval(200)
        self.cue_end = None
        self.comparison = label("", wrap=True)
        body.addWidget(self.comparison)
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

    def hideEvent(self, event):
        if self.cue_timer.isActive():
            self.stop_cue("Timer stopped. Check recovery before continuing.")
        super().hideEvent(event)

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
        if self.code in SNAPSHOT_CASES:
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

    def outstanding(self):
        dialog = OutstandingDialog(self)
        try:
            if dialog.exec() and dialog.grid.currentRow() >= 0:
                case, side, _ = dialog.rows[dialog.grid.currentRow()]
                self.phase.setCurrentText(case.phase)
                self.step.setCurrentIndex(self.step.findData(case.code))
                self.side.setCurrentText(side)
                self.scroll.verticalScrollBar().setValue(0)
                self.step.setFocus()
        finally:
            dialog.deleteLater()

    def toggle_cue(self):
        if self.cue_timer.isActive():
            self.stop_cue("Timer stopped. Restore and verify each side before continuing.")
            return
        self._panels = None
        self.observed.setCurrentIndex(0)
        self.outcome.setCurrentIndex(0)
        self.readback.setCurrentIndex(0)
        self.confirm.setChecked(False)
        self.ready.setText("Stop timer")
        self.interval.setEnabled(False)
        self.cue_end = monotonic() + COUNTDOWN + self.interval.value()
        self.cue_timer.start()
        self.tick()
        self.refresh()
        self.scroll.ensureWidgetVisible(self.cue)

    def tick(self):
        if self.cue_end is None:
            return
        remaining = ceil(self.cue_end - monotonic())
        length = self.interval.value()
        if remaining <= 0:
            self.stop_cue("Time up. Restore both originals and refresh Snapshot & recovery.")
        elif remaining > length:
            self.cue.setText(f"Ready in {remaining - length} s · Timer only. No commands sent.")
        else:
            self.cue.setText(f"Observe now · {remaining} s left · Use controls separately.")

    def stop_cue(self, message):
        self.cue_timer.stop()
        self.cue_end = None
        self.ready.setText("Ready to observe")
        self.interval.setEnabled(True)
        self.cue.setText(message)
        self.expire_panel()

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
        self.discovery_label.setVisible(self.code == "H01")
        self.discovery.setVisible(self.code == "H01")
        self.discovery.setCurrentIndex(0)
        self.visual.setVisible(self.code in LED_CASES)
        self.readback.setCurrentIndex(0)
        if self.cue_timer.isActive():
            self.stop_cue("Timer stopped.")
        self.cue.setText("Optional 5 s countdown. Timer only. Verify and restore before recording.")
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
        if self.cue_timer.isActive() and (
            result.error or result.action in ("disconnect", "connect", "connect_single", "demo")
        ):
            self.stop_cue("Connection changed. Recheck both targets and recovery.")
        if self.isVisible():
            self.refresh()

    def current_reading(self):
        readings = self.current_readings()
        index = self.side.currentIndex()
        return readings[index] if 0 <= index < len(readings) else None

    def current_readings(self):
        channels, source = self.connection()
        unavailable = (None,) * len(self.book.sides) if self.book else ()
        if not self.book or not channels or getattr(self.owner, "recovery", False):
            return unavailable
        if source != "Demo" and (
            self._sample != (channels, source) or monotonic() >= self._expires
        ):
            return unavailable
        try:
            panels = None
            if self.code in SNAPSHOT_CASES and self._panels:
                original, rows, expiry = self._panels
                if (
                    channels == original
                    and monotonic() < expiry
                    and self._panel_used in (None, self.code)
                ):
                    panels = rows
            return self.book.readings(channels, source, panels)
        except (IndexError, ValueError):
            return unavailable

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
            self.todo,
            self.ready,
            self.discovery,
            self.readback,
        ):
            widget.setEnabled(known)
        self.record.setEnabled(known and not self.cue_timer.isActive())
        self.comparison.setVisible(known and (self.code in LED_CASES or self.code == "H26"))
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
        if self.code in LED_CASES or self.code == "H26":
            self.comparison.setText(
                "H03 comparison\n"
                + "\n".join(
                    f"{target} · {self.book.compare_baseline(target, sample) or 'Match'}"
                    if sample and sample.panel
                    else f"{target} · Snapshot required"
                    for target, sample in zip(self.book.sides, self.current_readings())
                )
            )
        if (
            not blocker
            and self.book.source == "LAN"
            and getattr(self.owner, "enabled", False)
            and (self.code <= "H08" or self.code >= "H19" or self.code in LED_CASES)
        ):
            blocker = "Lock controls before recording a pass."
        status = self.book.status(self.code, side)
        self.current.setText(f"{side} · {status}" + (f"   ·   {blocker}" if blocker else ""))
        return blocker

    def record_attempt(self):
        if self.cue_timer.isActive():
            return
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
                discovery=self.discovery.currentText(),
                readback=self.readback.currentText(),
            )
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.dirty = True
        if self.code in SNAPSHOT_CASES and self._panels:
            self._panel_used = self.code
        self.change_case()
        self.message.setText(f"Recorded {self.code} for {side}. Save a private copy to resume.")

    def toggle_log(self):
        show = self.log.isHidden()
        if show:
            items = self.book.history(self.code, self.side.currentText())
            self.log.setPlainText(
                "\n\n".join(
                    f"{a.recorded_utc} · {a.result} · {a.observation}"
                    + (f" · Search {a.discovery}" if a.case == "H01" else "")
                    + (f" · Readback {a.readback}" if a.case in LED_CASES else "")
                    + f"\n{a.reading.describe() if a.reading else 'No reading'}\n{a.note}"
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
