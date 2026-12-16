"""Qt desktop controller. Each gesture submits at most one outstanding operation."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .art import GOLD, MINT, MUTED, Fader, Monitor, brand, db
from .diagnostics import Diagnostics
from .dialogs import Options, Setup, button, card, label, row
from .platforms import Integrations
from .session import Session


class MonitorCard:
    def __init__(self, name, identify):
        self.frame, layout = card(True)
        self.picture = Monitor()
        layout.addWidget(self.picture)
        column = QVBoxLayout()
        column.setSpacing(3)
        self.side = label(name, "kicker")
        self.level = label("—", "heading")
        self.state = label("Offline")
        column.addWidget(self.side)
        column.addWidget(self.level)
        column.addWidget(self.state)
        layout.addLayout(column, 1)
        self.blink = button("ID", identify, "chip", "Flash the monitor LED")
        self.blink.setAccessibleName(f"Identify {name.lower()} speaker")
        layout.addWidget(self.blink, 0, Qt.AlignTop)

    def paint(self, ch, enabled):
        self.blink.setEnabled(enabled and ch is not None)
        self.level.setText(
            db(ch.level) + " dB" if ch and ch.voicing == "Ext" and ch.level is not None else "—"
        )
        if not ch:
            state, color = "Offline", MUTED
        else:
            state = (
                "Sleeping" if ch.sleep else "Muted" if ch.mute else ch.input + "  ·  " + ch.voicing
            )
            color = GOLD if ch.sleep else "#ff8a97" if ch.mute else MINT
        self.picture.led = color
        self.picture.update()
        self.state.setStyleSheet(f"color:{color};")
        self.state.setText(state)
        self.frame.setToolTip(f"{ch.model}  ·  {ch.serial}" if ch else "")


class Controller(QWidget):
    request = Signal(str, object, int)

    def __init__(self, smoke=False, settings=None):
        super().__init__()
        self.setObjectName("main")
        self.setWindowTitle("ADAM Controller  ·  A7V")
        self.setMinimumWidth(480)
        self.setMaximumWidth(720)
        self.settings = settings or QSettings("fantuz", "ADAM Controller")
        self.smoke = smoke
        self.busy = ""
        self.pending = None
        self.closing = False
        self.enabled = self.dimmed = self.live = False
        self.recovery = False
        self.pair = self.addresses = self.dialog = None
        self.explorer = None
        self.ceiling = 0 if smoke else self.settings.value("ceiling", 0, int)
        self.ceiling = max(-40, min(12, self.ceiling))
        self.auto = self.keys = self.auto_slept = self.locked = False
        self.integrations = self.tray = None
        self.hide_on_close = False
        self.make_layout()
        self.worker_thread = QThread(self)
        self.session = Session()
        self.session.moveToThread(self.worker_thread)
        self.request.connect(self.session.run)
        self.session.finished.connect(self.result)
        self.worker_thread.finished.connect(self.session.close)
        self.worker_thread.finished.connect(self.session.deleteLater)
        self.worker_thread.start()
        if not smoke:
            self.integrations = Integrations(self)
            self.integrations.events.shortcut.connect(self.shortcut, Qt.QueuedConnection)
            self.integrations.events.locked.connect(self.on_lock, Qt.QueuedConnection)
            self.make_tray()
            self.configure(
                self.settings.value("keys", False, bool),
                self.settings.value("auto", False, bool),
                self.settings.value("hide", False, bool),
            )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2200)
        self.paint_controls()
        self.connect_pair(None)

    def make_layout(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 17)
        layout.setSpacing(13)
        logo = QLabel()
        logo.setPixmap(brand(64).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.badge = label("DEMO", "pill")
        self.prefs = button("Settings", self.options, "bar")
        self.explore = button("Explorer", self.open_explorer, "bar", "Read-only AES70 diagnostics")
        layout.addLayout(
            row(
                logo, label("A7V Controller", "heading"), self.badge, None, self.explore, self.prefs
            )
        )
        self.monitors = [
            MonitorCard(side, lambda i=i: self.control("identify", i))
            for i, side in enumerate(("LEFT", "RIGHT"))
        ]
        layout.addLayout(row(*(m.frame for m in self.monitors)))
        control, box = card()
        self.max_label = label("")
        box.addLayout(row(label("LINKED LEVEL", "kicker"), None, self.max_label))
        self.display = label("—", "big")
        self.down = button("−", lambda: self.shortcut("down"), "minus", "Down 0.5 dB")
        self.up = button("+", lambda: self.shortcut("up"), "minus", "Up 0.5 dB")
        for w in (self.up, self.down):
            w.setFixedSize(44, 43)
        units = label("dB", "heading")
        units.setStyleSheet("color:#a4b1c3;")
        box.addLayout(row(self.down, None, self.display, units, None, self.up))
        self.fader = Fader()
        self.fader.step.connect(lambda delta: self.control("step", delta))
        self.fader.commit.connect(lambda level: self.control("set_level", level))
        self.fader.valueChanged.connect(self.preview)
        box.addWidget(self.fader)
        self.mute = button("Mute", lambda: self.shortcut("mute"), "mute")
        self.dim = button(
            "Dim",
            lambda: self.shortcut("dim"),
            "dim",
            "Lower up to 12 dB, then restore. Moving the fader cancels restore.",
        )
        self.sleep = button("Sleep", lambda: self.shortcut("sleep"))
        for b in (self.mute, self.dim, self.sleep):
            b.setCheckable(True)
            b.setMinimumHeight(26)
        box.addLayout(row(self.mute, self.dim, self.sleep))
        layout.addWidget(control)
        panel, modes = card(True)
        self.groups = {}
        for name, choices in [("Input", ["XLR", "RCA"]), ("Voicing", ["Pure", "UNR", "Ext"])]:
            col = QVBoxLayout()
            col.setSpacing(7)
            col.addWidget(label(name.upper(), "kicker"))
            items = QHBoxLayout()
            items.setSpacing(4)
            key = name.lower()
            group = self.groups[key] = {}
            for choice in choices:
                b = button(choice, lambda k=key, v=choice: self.mode(k, v), "bar")
                b.setCheckable(True)
                group[choice] = b
                items.addWidget(b)
            col.addLayout(items)
            modes.addLayout(col, len(choices))
        layout.addWidget(panel)
        self.note = label("Starting…", wrap=True)
        self.note.setMinimumHeight(37)
        layout.addWidget(self.note)
        self.open_setup = button("Connect monitors", self.setup, "primary")
        self.enable = button("Enable control", self.toggle_enabled, "primary")
        self.enable.hide()
        layout.addLayout(row(self.open_setup, self.enable))
        layout.addStretch(1)
        for key, action in [("-", "down"), ("+", "up"), ("=", "up"), ("M", "mute"), ("D", "dim")]:
            s = QShortcut(QKeySequence(key), self)
            s.activated.connect(lambda k=action: self.shortcut(k))

    def make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.menu = QMenu(self)
        self.menu.addAction("Open controller", self.reveal)
        self.menu.addSeparator()
        self.tray_actions = {}
        for title, key in (
            ("Level +0.5 dB", "up"),
            ("Level −0.5 dB", "down"),
            ("Mute", "mute"),
            ("Dim", "dim"),
            ("Sleep", "sleep"),
        ):
            self.tray_actions[key] = self.menu.addAction(
                title, lambda checked=False, k=key: self.shortcut(k)
            )
        self.menu.addSeparator()
        self.menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda reason: (
                self.reveal()
                if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
                else None
            )
        )
        self.tray.show()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def configure(self, keys, auto, hide):
        self.hide_on_close = hide and bool(self.tray)
        if self.integrations is None:
            return
        for feature, value, switch in (
            ("keys", keys, self.integrations.hotkeys),
            ("auto", auto, self.integrations.watch_lock),
        ):
            if value != getattr(self, feature):
                try:
                    switch(value)
                    setattr(self, feature, value)
                except Exception as exc:
                    QMessageBox.warning(self, "Preference unavailable", str(exc))
                    setattr(self, feature, False)
        if not self.auto:
            self.auto_slept = self.locked = False

    def options(self):
        dlg = Options(self)
        if dlg.exec():
            self.ceiling = round(dlg.ceiling.value() * 2)
            self.configure(dlg.keys.isChecked(), dlg.auto.isChecked(), dlg.hide.isChecked())
            for k, v in [
                ("keys", self.keys),
                ("auto", self.auto),
                ("hide", self.hide_on_close),
                ("ceiling", self.ceiling),
            ]:
                self.settings.setValue(k, v)
            self.paint_controls()

    def setup(self):
        if self.busy:
            return
        self.dialog = Setup(self)
        self.dialog.exec()
        self.dialog = None

    def open_explorer(self):
        if self.busy or self.explorer:
            return
        self.pending = None
        self.explorer = Diagnostics(self)
        try:
            if not self.live:
                self.explorer.start()
            self.explorer.exec()
        finally:
            self.explorer.deleteLater()
            self.explorer = None
            self.paint_controls()
            self.poll()

    def connect_pair(self, values):
        if self.busy:
            return False
        self.addresses = values
        self.recovery = False
        self.pair = self.pending = None
        self.live = bool(values)
        self.enabled = self.dimmed = self.auto_slept = False
        self.note.setText("Reading both monitors…" if values else "Starting demo…")
        self.paint_controls()
        return self.dispatch("connect" if values else "demo")

    def toggle_enabled(self):
        if self.enabled:
            self.pending = None
            self.dispatch("lock")
        elif self.pair:
            names = "\n".join(
                f"{side}   {ch.model}   {ch.serial}" for side, ch in zip(("L", "R"), self.pair)
            )
            if (
                QMessageBox.question(
                    self,
                    "Enable control?",
                    f"{names}\n\nTurn down your audio source first. In Ext mode the rear level knobs are bypassed. "
                    "The limit only applies to level changes made here. Enable control of this pair?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                == QMessageBox.Yes
            ):
                self.dispatch("enable")

    def mode(self, key, value):
        self.paint_controls()
        if not self.pair or all(getattr(ch, key) == value for ch in self.pair):
            return
        if self.live:
            caution = (
                "Ext bypasses the rear level knobs. Pure and UNR use the rear knobs."
                if key == "voicing"
                else "Check the level of the new audio source."
            )
            if (
                QMessageBox.question(
                    self,
                    "Change both monitors?",
                    f"Turn down your source first. {caution}\n\nSwitch both monitors to {value}?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
        self.control("set_" + key, value)

    def dispatch(self, action, value=None):
        if self.closing or self.busy:
            return False
        if self.explorer and action not in ("inspect", "discover"):
            return False
        self.busy = action
        self.explore.setEnabled(False)
        self.open_setup.setEnabled(False)
        self.enable.setEnabled(False)
        self.request.emit(action, value, self.ceiling)
        return True

    def poll(self):
        if (
            self.live
            and not self.busy
            and not QApplication.activeModalWidget()
            and not self.fader.isSliderDown()
        ):
            self.dispatch("poll")

    def control(self, action, value):
        if not self.enabled or not self.pair or self.closing or self.explorer:
            return
        if action in ("step", "set_level", "set_dim") and not self.fader.isEnabled():
            return
        if self.busy in ("poll", "set_level", "step"):
            if action == "step" and self.pending and self.pending[0] == "step":
                value = min(6, max(-6, value + self.pending[1]))
            if self.pending != ("set_mute", True):
                self.pending = (action, value)
        elif not self.busy:
            self.dispatch(action, value)
        self.paint_controls()

    @Slot(str)
    def shortcut(self, key):
        if QApplication.activeModalWidget():
            return
        if self.recovery and key in ("sleep", "mute") and not self.busy:
            name = "Wake" if key == "sleep" else "Mute"
            if (
                QMessageBox.question(
                    self,
                    "Limited control",
                    f"Both A7V identities are verified, but some settings are unavailable. "
                    f"Turn down your source first. {name} this pair once?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                == QMessageBox.Yes
            ):
                self.dispatch(name.lower() + "_verified")
            self.paint_controls()
            return
        if not self.pair or not self.enabled:
            return
        if key in ("up", "down"):
            if (self.up if key == "up" else self.down).isEnabled():
                self.control("step", 1 if key == "up" else -1)
        elif key == "mute":
            self.control("set_mute", not all(ch.mute for ch in self.pair))
        elif key == "dim":
            self.control("set_dim", not self.dimmed)
        elif key == "sleep":
            self.auto_slept = False
            self.control("set_sleep", not any(ch.sleep for ch in self.pair))

    @Slot(bool)
    def on_lock(self, locked):
        if self.explorer:
            return
        self.locked = locked
        if not (self.auto and self.live and self.enabled and self.pair):
            return
        if locked and not any(c.sleep for c in self.pair):
            self.auto_slept = True
            self.control("set_sleep", True)
        elif not locked and self.auto_slept and all(c.sleep for c in self.pair):
            self.auto_slept = False
            self.control("set_sleep", False)

    def preview(self, n):
        if self.fader.isSliderDown():
            self.display.setText(db(n))

    def paint_controls(self):
        pair = self.pair
        active = bool(pair and self.enabled)
        ready = bool(pair and all(ch.level is not None and ch.voicing == "Ext" for ch in pair))
        awake = bool(pair and not any(ch.sleep for ch in pair))
        value = max(ch.level for ch in pair) if ready else None
        for i, m in enumerate(self.monitors):
            m.paint(pair[i] if pair else None, active)
        self.badge.setText(
            "DEMO"
            if not self.live
            else "OFFLINE"
            if not pair
            else "LIVE"
            if active
            else "READ ONLY"
        )
        self.badge.setStyleSheet(
            "background:#203a35;color:#6be6bc;" if self.live and active else ""
        )
        self.enable.setVisible(self.live)
        self.enable.setEnabled(bool(pair) and not self.busy)
        self.enable.setText("Lock controls" if active else "Enable control")
        self.open_setup.setText("Monitor pair" if self.live else "Connect monitors")
        self.open_setup.setEnabled(not self.busy)
        self.explore.setEnabled(not self.busy)
        self.max_label.setText("Limit   " + db(self.ceiling) + " dB")
        self.fader.floor = -40 + abs(pair[0].level - pair[1].level) if ready else -40
        self.fader.limit = self.ceiling
        movable = active and awake and ready and self.fader.floor <= self.ceiling
        self.fader.setEnabled(movable)
        self.fader.dimmed = self.dimmed
        if not self.fader.isSliderDown():
            self.display.setText(db(value))
            self.fader.setValue(value if ready else -40)
        self.fader.update()
        self.up.setEnabled(movable and value < self.ceiling)
        self.down.setEnabled(movable and value > self.fader.floor)
        self.dim.setEnabled(movable and (self.dimmed or value > self.fader.floor))
        self.dim.setChecked(self.dimmed)
        self.dim.setText("Restore" if self.dimmed else "Dim")
        is_muted = bool(pair and all(ch.mute for ch in pair))
        self.mute.setEnabled(active or self.recovery)
        self.mute.setChecked(is_muted)
        self.mute.setText("Unmute" if is_muted else "Mute")
        self.sleep.setEnabled(active or self.recovery)
        self.sleep.setChecked(bool(pair and not awake))
        self.sleep.setText("Wake" if self.recovery or (pair and not awake) else "Sleep")
        for key, group in self.groups.items():
            for name, b in group.items():
                b.setEnabled(active and awake)
                b.setChecked(bool(pair and all(getattr(ch, key) == name for ch in pair)))
        if self.tray:
            self.tray.setToolTip(f"A7V  ·  {self.badge.text()}  ·  {db(value)} dB")
            for name, btn in [
                ("mute", self.mute),
                ("dim", self.dim),
                ("sleep", self.sleep),
                ("up", self.up),
                ("down", self.down),
            ]:
                item = self.tray_actions[name]
                item.setEnabled(btn.isEnabled())
                if name not in ("down", "up"):
                    item.setText(btn.text())

    @Slot(object)
    def result(self, result):
        self.busy = ""
        if self.closing:
            return
        if self.explorer and result.action in ("inspect", "discover"):
            if self.live and result.action == "inspect":
                self.enabled = self.auto_slept = False
                self.note.setText("Read-only. Re-enable control to make changes.")
            self.explorer.results(result)
            self.paint_controls()
            return
        if result.action == "discover":
            if self.dialog:
                self.dialog.results(result)
            self.paint_controls()
            return
        self.live, self.enabled = result.live, result.enabled
        self.recovery = result.recovery
        self.pair, self.dimmed = result.channels, result.dimmed
        if result.error:
            self.pending = None
            self.auto_slept = False
            self.note.setText(
                result.error
                + (
                    "  ·  Only Wake and Mute available."
                    if self.recovery
                    else "  ·  Controls locked."
                )
            )
            self.note.setStyleSheet("color:#ff97a1;")
            if result.action not in ("poll", "connect") and self.tray and self.isHidden():
                self.tray.showMessage("A7V control locked", result.error)
        else:
            if self.live and result.action == "connect":
                for i, addr in enumerate(self.addresses):
                    self.settings.setValue(f"endpoint{i}", addr)
            self.note.setStyleSheet("")
            if not self.enabled:
                message = "Read-only. Check both serial numbers before enabling control."
            elif any(c.sleep for c in self.pair):
                message = "Wake the monitors to adjust level and source."
            elif any(c.voicing != "Ext" for c in self.pair):
                message = (
                    "Volume and Dim require Ext on both monitors. Pure and UNR use the rear knobs."
                )
            elif any(c.level is None for c in self.pair):
                message = "Unsupported level data. Volume and Dim are disabled."
            elif abs(self.pair[0].level - self.pair[1].level) > self.ceiling + 40:
                message = "The current balance cannot fit under the chosen limit."
            elif self.dimmed:
                message = "Dimmed. Moving the fader cancels the saved restore level."
            elif result.action == "identify":
                message = (
                    "Monitor identification light triggered."
                    if self.live
                    else "Simulated LED flash. No commands sent to hardware."
                )
            elif not self.live:
                message = (
                    "Demo pair  ·  Explore the controls without sending anything to your monitors."
                )
            else:
                message = "Linked  ·  Level follows the louder channel and keeps the stereo offset."
            self.note.setText(message)
        self.paint_controls()
        pending, self.pending = self.pending, None
        if pending and self.enabled:
            self.control(*pending)

    def closeEvent(self, event):
        if self.hide_on_close and self.tray and not self.closing:
            event.ignore()
            self.hide()
            return
        self.shutdown()
        super().closeEvent(event)

    def shutdown(self):
        if self.closing:
            return
        self.closing = True
        if self.explorer:
            self.explorer.cancel.set()
        self.timer.stop()
        if self.tray:
            self.tray.hide()
        if self.integrations:
            self.integrations.close()
        self.worker_thread.quit()
        self.worker_thread.wait()


def main():
    import os

    smoke = "--smoke-test" in sys.argv
    if smoke:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv)
    app.setApplicationName("ADAM Controller")
    app.setStyle("Fusion")
    from .theme import STYLE

    app.setStyleSheet(STYLE)
    path = (
        Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        / "assets"
        / "icon.png"
    )
    app.setWindowIcon(QIcon(str(path)) if path.exists() else QIcon(brand()))
    window = Controller(smoke)
    app.aboutToQuit.connect(window.shutdown)
    window.show()
    if smoke:

        def check():
            if window.busy:
                QTimer.singleShot(30, check)
            elif not window.pair or window.live or not window.fader.isEnabled():
                app.exit(1)
            elif window.explorer is None:
                window.explorer = Diagnostics(window)
                window.explorer.start()
                QTimer.singleShot(30, check)
            else:
                panel = window.explorer
                ok = panel.report and panel.report.simulated and panel.sensors.rowCount() == 3
                app.exit(0 if ok else 1)

        QTimer.singleShot(30, check)
        QTimer.singleShot(8000, lambda: app.exit(2))
    return app.exec()
