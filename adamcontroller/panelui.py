"""A Series rear-panel monitoring and explicit, single-channel configuration changes."""

from datetime import datetime
from time import monotonic

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .art import GOLD, MINT
from .backplate import SPECS, validate_mode, validate_values
from .backup import load_backup, save_backup
from .dialogs import button, card, label, row
from .historyui import HistoryDialog
from .networkhealth import STALE_AFTER, differences
from .selectorwindow import ChoiceButton

WRITES = ("panel_apply", "panel_restore")

STYLE = """
QPushButton#choice { padding:4px 5px; min-height:19px; font-size:13px; }
QPushButton#choice:disabled:checked { color:#bfd0de; background:#384553; border-color:#46596b; }
QSlider::groove:horizontal { height:5px; border-radius:2px; background:#404c5c; }
QSlider::sub-page:horizontal { background:#6be6bc; border-radius:2px; }
QSlider::handle:horizontal { width:14px; margin:-5px 0; background:#f5f8fb; border-radius:7px; }
QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled { background:#708196; }
"""


class _Field(QWidget):
    """A raw integer control. Programmatic refreshes never emit an edit."""

    def __init__(self, key, edit):
        super().__init__()
        spec = self.spec = SPECS[key]
        self.slider = None
        self.choices = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        if key in ("brightness", "delay"):
            layout.setSpacing(10)
            self.slider = slider = QSlider(Qt.Horizontal)
            slider.setMinimumHeight(28)
            slider.setRange(spec.minimum, spec.maximum)
            slider.setAccessibleName(spec.label)
            slider.valueChanged.connect(edit)
            self.value = label("", "")
            self.value.setMinimumWidth(65)
            self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for symbol, step in (("−", -1), ("+", 1)):
                btn = button(symbol, lambda n=step: slider.setValue(slider.value() + n), "choice")
                btn.setFixedWidth(36)
                btn.setAccessibleName(f"{spec.label} {symbol}")
                if step == 1:
                    layout.addWidget(slider, 1)
                layout.addWidget(btn)
            layout.addWidget(self.value)
        else:
            for raw in range(spec.minimum, spec.maximum + 1):
                btn = button(spec.display(raw), lambda n=raw: edit(n), "choice")
                btn.setAccessibleName(f"{spec.label} {spec.display(raw)}")
                btn.setCheckable(True)
                self.choices[raw] = btn
                layout.addWidget(btn, 1)

    def refresh(self, raw):
        if self.slider is not None:
            with QSignalBlocker(self.slider):
                self.slider.setValue(self.spec.minimum if raw is None else raw)
            self.value.setText("—" if raw is None else self.spec.display(raw))
        else:
            for n, btn in self.choices.items():
                btn.setChecked(n == raw)


def _allowed(mode, key):
    try:
        validate_mode(mode, {key: SPECS[key].minimum})
        return True
    except ValueError:
        return False


class PanelEditor(QDialog):
    """All wire access runs through the main window's existing serial worker."""

    def __init__(self, owner, delay_preview=None):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("A Series rear panel  ·  ADAM Controller")
        self.setModal(True)
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(650)
        self.resize(755, 585)
        self.targets = getattr(owner, "sides", None) or (
            ("Monitor",) if len(owner.pair) == 1 else ("Left", "Right")
        )
        self.serials = tuple(ch.serial for ch in owner.pair)
        self.models = tuple(ch.model for ch in owner.pair)
        self.delay_preview = delay_preview
        self.enabled = owner.enabled
        self.channel = None
        self.busy = ""
        self._read_target = None
        self._after_read = None
        self.dialog_open = False
        self.reported = {}
        self.draft = {}
        self.conflict = False
        self.conflicts = set()
        self.changed_on_read = ()
        self.verified_at = None
        self.loaded = ""
        self.message = ""
        self.timer = QTimer(self)
        self.timer.setInterval(1250)
        self.timer.timeout.connect(self.poll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(11)
        self.flag = label("", "pill")
        self.target = ChoiceButton(
            "Rear panel monitor",
            "Choose the monitor whose settings you want to review.",
            "View monitor",
        )
        self.target.addItems(
            [f"{name}  ·  {model}" for name, model in zip(self.targets, self.models)]
        )
        self.target.setMinimumWidth(140)
        if delay_preview:
            self.target.setCurrentIndex(self.serials.index(delay_preview.serial))
        self.target.currentIndexChanged.connect(self.select)
        self.updated = label("")
        layout.addLayout(
            row(label("Rear panel", "heading"), self.flag, None, self.updated, self.target)
        )
        self.info = label("Waiting for a monitor reading.", "")
        layout.addWidget(self.info)
        frame, body = card()
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(2, 1)
        self.preview = label("PREVIEW", "kicker")
        grid.addWidget(label("CONTROL", "kicker"), 0, 0)
        grid.addWidget(label("REPORTED", "kicker"), 0, 1)
        grid.addWidget(self.preview, 0, 2)
        self.fields = {}
        self.values = {}
        line = 1
        for key, spec in SPECS.items():
            if key == "brightness":
                rule = QFrame()
                rule.setFixedHeight(1)
                rule.setStyleSheet("background:#374352;")
                grid.addWidget(rule, line, 0, 1, 3)
                line += 1
            self.fields[key] = field = _Field(key, lambda raw, k=key: self.edit(k, raw))
            self.values[key] = value = label("—", "")
            grid.addWidget(label(spec.label, ""), line, 0)
            grid.addWidget(value, line, 1)
            grid.addWidget(field, line, 2)
            line += 1
        body.addLayout(grid)
        self.scope = label("", wrap=True)
        body.addWidget(self.scope)
        layout.addWidget(frame)
        self.notice = label("", wrap=True)
        self.notice.setMinimumHeight(34)
        layout.addWidget(self.notice)
        layout.addStretch(1)
        self.save = button(
            "Back up…", self.backup, help_text="Save reported EQ, delay and LED settings"
        )
        self.load = button(
            "Restore…", self.load_preview, help_text="Preview a backup before applying"
        )
        self.history_button = button(
            "History…",
            self.open_history,
            help_text="Compare or restore this monitor’s saved settings",
        )
        self.revert = button(
            "Revert", self.reset, help_text="Discard the preview and show the latest readings"
        )
        self.apply = button("Apply…", self.confirm, "primary")
        self.done_button = button("Close", self.reject)
        layout.addLayout(
            row(
                self.save,
                self.load,
                self.history_button,
                None,
                self.revert,
                self.apply,
                self.done_button,
            )
        )
        self.render()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        self.poll()

    def select(self):
        self._after_read = None
        self.verified_at = None
        self.changed_on_read = ()
        self.conflicts.clear()
        self.conflict = False
        self.reported = {}
        self.draft = {}
        self.channel = None
        self.message = self.loaded = ""
        self.updated.clear()
        self.render()
        self.poll()

    def poll(self):
        if self.stale() and self.busy == "panel_read":
            self.updated.setText("Stale · waiting for reply")
        if self.busy or self.dialog_open or not self.isVisible() or self.target.dialog:
            return
        self.send("panel_read", self.target.currentIndex())

    def stale(self):
        return (
            self.owner.live and self.verified_at is not None
            and monotonic() - self.verified_at >= STALE_AFTER
        )

    def send(self, action, value):
        self.busy = action
        if not self.owner.dispatch(action, value):
            self.busy = ""
            self.message = "The controller is busy. Try again."
        elif action == "panel_read":
            self._read_target = value
            if self.channel is not None:
                # A periodic read should leave controls and keyboard focus intact.
                return
        self.render()

    def _defer(self, action):
        # Opening a modal dialog while a read is in flight could change the
        # reviewed settings underneath it. Hold one user intent, never a write.
        if self.busy == "panel_read" and self.channel is not None:
            self._after_read = action
            return True
        return False

    def results(self, result):
        action, self.busy = self.busy, ""
        read_target, self._read_target = self._read_target, None
        pending, self._after_read = self._after_read, None
        history_warning = getattr(result, "history_warning", "")
        try:
            if result.error:
                raise ValueError(result.error)
            if (
                tuple(c.serial for c in result.channels) != self.serials
                or tuple(c.model for c in result.channels) != self.models
            ):
                raise ValueError(
                    "Monitor identity changed. Reconnect to verify the selected monitor."
                )
            validate_values(result.panel)
        except (TypeError, ValueError) as exc:
            self.timer.stop()
            self.enabled = False
            self.reported = {}
            self.draft = {}
            self.channel = None
            self.updated.clear()
            self.conflict = False
            self.conflicts.clear()
            self.verified_at = None
            self.changed_on_read = ()
            self.loaded = ""
            self.message = f"{exc} Close the panel and check the connection."
            if history_warning:
                self.message += " " + history_warning
            self.render()
            return
        index = self.target.currentIndex()
        if read_target is not None and read_target != index:
            # The operator switched monitors while a background poll was running.
            self.send("panel_read", index)
            return
        self.verified_at = monotonic()
        source = ""
        if self.owner.live:
            sources = getattr(getattr(self.owner, "network_health", None), "last_source", ())
            if index < len(sources):
                source = " · " + sources[index]
        self.updated.setText("Updated " + datetime.now().strftime("%H:%M:%S") + source)
        self._sync(result, action, history_warning)
        if pending is not None:
            # The action rechecks availability against the fresh reading.
            pending()

    def _sync(self, result, action, history_warning):
        channel = result.channels[self.target.currentIndex()]
        applying = action in WRITES
        if (
            not applying
            and self.channel == channel
            and self.enabled == result.enabled
            and self.reported == result.panel
            and self.delay_preview is None
        ):
            return
        changed = differences(self.channel, channel, self.reported, result.panel)
        if applying or changed:
            self.changed_on_read = () if applying else changed
        if applying or (not self.conflict and self.draft == self.reported):
            if applying:
                verb = "Restored" if action == "panel_restore" else "Applied"
                self.message = f"{verb} settings verified by monitor readback."
                if self.compatible().keys() != self.changes().keys():
                    self.message += (
                        " Load the backup in the other mode to restore skipped settings."
                    )
                if history_warning:
                    self.message += " " + history_warning
            elif changed:
                self.message = "Readback changed at " + datetime.now().strftime("%H:%M:%S")
                self.message += " · " + self.changed_names(changed)
            self.loaded = ""
            self.draft = result.panel.copy()
        elif changed:
            # A changed value can make even a previously safe restore obsolete.
            self.conflict = True
            self.conflicts.update(changed)
        self.reported = result.panel.copy()
        self.channel = channel
        self.enabled = result.enabled
        if self.delay_preview:
            draft, self.delay_preview = self.delay_preview, None
            if not draft.matches(channel):
                self.message = "Speaker model or serial changed. No delay imported."
            elif draft.delay == self.reported["delay"]:
                self.message = f"{draft.title} matches the reported delay. Nothing to apply."
            else:
                self.draft["delay"] = draft.delay
                self.loaded = f"{draft.title}   ·   "
        self.render()

    @staticmethod
    def changed_names(keys):
        return ", ".join(SPECS[k].label if k in SPECS else k.title() for k in sorted(keys))

    def changes(self):
        return {key: raw for key, raw in self.draft.items() if raw != self.reported[key]}

    def compatible(self):
        return {k: v for k, v in self.changes().items() if _allowed(self.channel.voicing, k)}

    def reset(self):
        self._after_read = None
        self.draft = self.reported.copy()
        self.message = self.loaded = ""
        self.conflict = False
        self.conflicts.clear()
        self.changed_on_read = ()
        self.render()

    def edit(self, key, raw):
        if self.fields[key].isEnabled():
            self._after_read = None
            self.draft[key] = raw
            self.message = ""
            self.render()

    def render(self):
        ready = bool(self.channel)
        idle = not self.busy or (self.busy == "panel_read" and ready)
        write = ready and self.enabled and not self.channel.sleep and not self.conflict
        mode = self.channel.voicing if ready else ""
        self.flag.setText("DEMO" if not self.owner.live else "LIVE" if write else "READ ONLY")
        self.flag.setStyleSheet(
            "background:#203a35;color:#6be6bc;" if write and self.owner.live else ""
        )
        changes = self.changes()
        clean = not changes and not self.conflict
        self.target.setEnabled(idle and ready and len(self.targets) > 1 and clean)
        self.save.setEnabled(idle and ready)
        self.load.setEnabled(idle and ready and clean)
        self.history_button.setEnabled(idle and ready and clean)
        self.done_button.setEnabled(idle)
        editing = self.busy not in WRITES
        allowed = self.compatible()
        self.apply.setEnabled(bool(write and idle and allowed))
        self.apply.setText(f"Apply {len(allowed)}…" if allowed else "Apply…")
        self.revert.setEnabled(editing and not clean)
        if ready:
            ch = self.channel
            level = "Rear knob position unavailable"
            if mode == "Ext":
                level = (
                    "Ext trim unavailable"
                    if ch.level is None
                    else f"Ext trim {ch.level / 2:.1f} dB"
                )
            state = "Sleeping" if ch.sleep else "Muted" if ch.mute else "Awake"
            self.info.setText(f"{ch.input}    ·    {mode}    ·    {level}    ·    {state}")
        else:
            self.info.setText("Reading monitor…" if self.busy else "No current reading")
        self.scope.setText(
            "Ext allows delay and LED changes. To apply EQ, load the backup in Pure or UNR."
            if mode == "Ext"
            else "Pure and UNR allow EQ and LED changes. To apply delay, load the backup in Ext."
            if ready
            else "Backups include four EQ settings, delay and three LED controls."
        )
        for key, spec in SPECS.items():
            field = self.fields[key]
            field.setEnabled(bool(write and editing and _allowed(mode, key)))
            field.refresh(self.draft.get(key))
            value = self.values[key]
            value.setText(spec.display(self.reported[key]) if ready else "—")
            changed = key in self.changed_on_read
            value.setToolTip("Changed on the latest differing read" if changed else "")
            value.setStyleSheet(
                f"color:{GOLD if key in changes or changed else MINT};font-weight:600;"
            )
        self.preview.setText(
            "IMPORT PREVIEW"
            if self.loaded.startswith("ADAM Control") and changes
            else "RESTORE PREVIEW"
            if self.loaded and changes
            else "PREVIEW"
        )
        warning = False
        if self.busy == "panel_restore":
            message = "Restoring saved settings and checking the monitor reply…"
        elif self.busy == "panel_apply":
            message = "Applying selected settings and checking the monitor reply…"
        elif self.conflict:
            message = "The monitor changed during editing · " + self.changed_names(self.conflicts)
            message += ". Revert to the latest values before making changes."
            warning = True
        elif changes:
            skipped = [SPECS[k].label for k in changes if k not in allowed]
            message = self.loaded + (
                "1 difference." if len(changes) == 1 else f"{len(changes)} differences."
            )
            if skipped:
                message += " Skipped in this mode — " + ", ".join(skipped) + "."
            if changes.get("brightness") == 0:
                message += " Zero brightness may hide status warnings."
                warning = True
            if not write:
                message += " Read-only preview."
            if self.message:
                message += " " + self.message
        elif self.message:
            message = self.message
            warning = not ready
        elif not ready:
            message = "Waiting for the first reading."
        elif not self.enabled:
            message = "Read only. Enable control in the main window to edit or restore settings."
        elif self.channel.sleep:
            message = "Monitor asleep. Wake it in the main window to edit settings."
        else:
            message = "History saves an automatic backup before each change. Restore opens a file preview."
        self.notice.setText(message)
        self.notice.setStyleSheet(f"color:{GOLD};" if warning else "")

    def open_history(self):
        if not self.history_button.isEnabled() or self._defer(self.open_history):
            return
        self.dialog_open = True
        try:
            dialog = HistoryDialog(self)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.dialog_open = False

    def backup(self):
        if not self.save.isEnabled() or self._defer(self.backup):
            return
        self.dialog_open = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Back up reported settings",
                f"{self.channel.model}-panel.json",
                "JSON (*.json)",
            )
            if path:
                save_backup(
                    path, self.reported, mode=self.channel.voicing, model=self.channel.model
                )
                self.message = "Saved the monitor’s reported EQ, delay and LED settings."
        except (OSError, ValueError) as exc:
            self.message = f"Could not save the backup. {exc}"
        finally:
            self.dialog_open = False
            self.render()

    def load_preview(self):
        if not self.load.isEnabled() or self._defer(self.load_preview):
            return
        self.dialog_open = True
        try:
            path, _ = QFileDialog.getOpenFileName(
                self, "Preview a panel backup", "", "JSON (*.json)"
            )
            if path:
                data = load_backup(path, model=self.channel.model)
                self.draft = dict(data)
                source = getattr(data, "mode", None)
                self.loaded = f"Backup from {source}. " if source else "Backup loaded. "
                self.message = ""
                if not self.changes():
                    self.message = self.loaded + "All settings match."
                    self.loaded = ""
        except (OSError, ValueError) as exc:
            self.message = f"Could not load the backup. {exc}"
        finally:
            self.dialog_open = False
            self.render()

    def confirm(self):
        if not self.apply.isEnabled() or self._defer(self.confirm):
            return
        if self.stale():
            self.message = "The previous reading expired. Review the fresh values and apply again."
            self.render()
            self.poll()
            return
        index = self.target.currentIndex()
        changes = self.compatible()
        lines = [f"{self.targets[index]} {self.channel.model}    ·    {self.channel.voicing}"]
        for key, new in changes.items():
            spec = SPECS[key]
            lines.append(
                f"{spec.label}    {spec.display(self.reported[key])}   →   {spec.display(new)}"
            )
        skipped = [SPECS[k].label for k in self.changes() if k not in changes]
        if skipped:
            lines += ["", "Skipped in this mode — " + ", ".join(skipped)]
        if changes.get("brightness") == 0:
            lines += ["", "Zero brightness may hide status warnings."]
        if self.owner.live:
            lines += ["", "Lower your source level before changing EQ or delay."]
        else:
            lines += ["", "Demo only. No commands go to hardware."]
        self.dialog_open = True
        try:
            answer = QMessageBox.question(
                self,
                "Apply these settings?",
                "\n".join(lines),
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
        finally:
            self.dialog_open = False
        if answer == QMessageBox.Yes:
            self.send("panel_apply", (index, self.reported.copy(), changes))

    def reject(self):
        if self._defer(self.reject) or self.busy:
            return
        if self.changes():
            self.dialog_open = True
            try:
                answer = QMessageBox.question(
                    self,
                    "Discard preview?",
                    "Close without applying the pending settings?",
                    QMessageBox.Discard | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
            finally:
                self.dialog_open = False
            if answer != QMessageBox.Discard:
                return
        self.timer.stop()
        super().reject()
