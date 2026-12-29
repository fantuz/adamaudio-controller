"""Qt desktop controller. Each gesture submits at most one outstanding operation."""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import vendor
from .accessibility import FOCUS_LEVEL, KeyboardGuide, ToolsButton, describe, describe_level
from .art import GOLD, MINT, MUTED, Fader, Monitor, brand, db
from .automationui import Automation
from .channelwindow import ChannelWindow
from .dashboard import Dashboard, MonitorLog
from .desktop import DesktopOptions, apply_appearance, load_keys
from .diagnostics import Diagnostics
from .dialogs import Options, Setup, button, card, label, row
from .inventory import FRESH_SECONDS
from .midi import MidiController
from .models import A_SERIES, PROFILES, active_model
from .networkhealth import NetworkHealth
from .platforms import Integrations
from .positions import SIDES, Positions
from .reconnect import ConnectionAttempt, VerifiedLink
from .remotebridge import DesktopBrowser
from .selectorwindow import ChoiceButton
from .session import ControlOptions, Result, Session
from .toolswindow import ToolsWindow

# These reads leave the previous validated state on screen while the worker runs.
BACKGROUND_READS = ("poll", "panel_read")
# Keep navigation available while ordinary monitor commands finish. Panel writes
# and recovery operations have their own modal and safety rules.
NAVIGABLE_WRITES = Session.writes - {"panel_apply", "panel_restore"}

DISCONNECTED = (
    "Connect monitors to read their settings, or enable Demo in Settings to try simulated monitors."
)


def _style(widget, value):
    # Assigning even the same Qt style sheet repolishes the widget.
    if widget.styleSheet() != value:
        widget.setStyleSheet(value)


class MonitorCard:
    def __init__(self, name, identify, open_channel):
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
        self.blink = button("Identify", identify, "monitorAction", "Flash the monitor LED")
        actions = QVBoxLayout()
        actions.setSpacing(9)
        actions.addWidget(self.blink)
        self.more = button("Channel…", open_channel, "monitorAction", "Channel trim, mute and solo")
        actions.addWidget(self.more)
        layout.addLayout(actions)
        self.flash_timer = QTimer(self.frame)
        self.flash_timer.setSingleShot(True)
        self.flash_timer.timeout.connect(self.end_flash)

    def flash(self):
        self.picture.led = "#ffffff"
        self.blink.setStyleSheet("background:white;color:#101318;")
        self.picture.update()
        self.flash_timer.start(185)

    def end_flash(self):
        self.blink.setStyleSheet("")
        self.picture.led = self.base_color
        self.picture.update()

    def paint(self, ch, enabled, light=False):
        self.blink.setEnabled(enabled and ch is not None)
        level = (
            db(ch.level) + " dB" if ch and ch.voicing == "Ext" and ch.level is not None else None
        )
        self.level.setText(level or "—")
        if not ch:
            state, color = "Offline", MUTED
        else:
            state = (
                "Sleeping" if ch.sleep else "Muted" if ch.mute else ch.input + "  ·  " + ch.voicing
            )
            color = GOLD if ch.sleep else "#ff8a97" if ch.mute else MINT
        self.base_color = color
        led = "#ffffff" if self.flash_timer.isActive() else color
        if self.picture.led != led:
            self.picture.led = led
            self.picture.update()
        ink = (
            {MINT: "#08634e", GOLD: "#895206", "#ff8a97": "#ad2540", MUTED: "#45566a"}.get(
                color, color
            )
            if light
            else color
        )
        _style(self.state, f"color:{ink};")
        self.state.setText(state)
        self.frame.setToolTip(f"{ch.model}  ·  {ch.serial}" if ch else "")
        name = self.side.text()
        status = f"{ch.model}, {state}" if ch else state
        if level:
            status += f", {level}"
        describe(self.frame, name, status)
        describe(self.level, f"{name} level, {level or 'unavailable'}")
        describe(self.blink, f"Identify {name} speaker", status)
        describe(self.more, f"{name} channel controls", f"{status}. Trim, mute and solo.")


class Controller(QWidget):
    request = Signal(str, object, int, object)
    check_read_idle = Signal(object)

    def __init__(self, smoke=False, settings=None):
        super().__init__()
        self.setObjectName("main")
        self.setWindowTitle("ADAM Controller  ·  A Series")
        self.setMinimumWidth(685)
        self.resize(720, 630)
        if smoke and settings is None:
            from PySide6.QtCore import QTemporaryDir

            self._temp_settings = QTemporaryDir()
            if not self._temp_settings.isValid():
                raise RuntimeError("Cannot isolate smoke-test settings.")
            settings = QSettings(self._temp_settings.filePath("test.ini"), QSettings.IniFormat)
        self.settings = settings or QSettings("fantuz", "ADAM Controller")
        self.smoke = smoke
        self.busy = ""
        self.pending = None
        self.closing = False
        self.enabled = self.dimmed = self.live = False
        self.recovery = False
        self.pair = self.addresses = self.dialog = None
        self.verified_link = self.connection_attempt = self.connection_progress = None
        self.reconnect_once = None
        self.last_scan = self.last_connection = None
        self.scan_interface = ""
        self.positions = Positions()
        self.sides = SIDES
        self.position_source = ""
        self.subscriptions = ()
        self.last_event = ""
        self.layout_open = False
        self.explorer = None
        self.panel = None
        self.device_info = None
        self.channel_window = None
        self.presets = self.lab = self.dashboard = None
        self.pair_review = None
        self.network_health = NetworkHealth()
        self.recorder_dialog = None
        self.monitor_log = MonitorLog()
        self.compact = self.loopback = False
        # Setup writes a DWORD. INI-backed QSettings can return its text form.
        # A remembered model from an earlier version is not an opt-in.
        self.demo_enabled = str(self.settings.value("demoEnabled", int(smoke))) == "1"
        self.demo_model = active_model(self.settings.value("demoModel", "A7V")) or "A7V"
        self.light_mode = False
        self.ceiling = 0 if smoke else self.settings.value("ceiling", 0, int)
        self.ceiling = max(-40, min(12, self.ceiling))
        self.dim_steps = max(1, min(40, self.settings.value("dim_steps", 24, int)))
        self.blink = self.settings.value("blink", True, bool)
        self.beep = self.settings.value("beep", False, bool)
        self.reference = None
        self.auto = self.keys = self.auto_slept = self.locked = False
        self.integrations = self.tray = None
        self.hide_on_close = False
        first = self.settings.value("first_key", 9, int)
        self.first_key = first if first in (1, 5, 9) else 9
        self.midi = MidiController(self.settings, self)
        self.midi.shortcut.connect(self.midi_shortcut)
        self.automation = Automation(self)
        self.browser = DesktopBrowser(self)
        self.make_layout()
        self.fit_timer = QTimer(self)
        self.fit_timer.setSingleShot(True)
        self.fit_timer.timeout.connect(self.fit_controls)
        self.apply_desktop()
        self.midi.changed.connect(self.midi_status)
        self.worker_thread = QThread(self)
        self.session = Session()
        if not smoke and settings is None:
            self.session.recovery_dir = self.session.history.path.parent / "demo-recovery"
        self.session.moveToThread(self.worker_thread)
        self.request.connect(self.session.run)
        self.read_token = None
        self.read_timer = QTimer(self)
        self.read_timer.setSingleShot(True)
        self.read_timer.setTimerType(Qt.PreciseTimer)
        self.read_timer.setInterval(FRESH_SECONDS * 1000)
        self.read_timer.timeout.connect(self._expire_read)
        self.check_read_idle.connect(self.session.check_inspection_idle)
        self.session.inspection_drained.connect(self._read_drained)
        self.session.finished.connect(self.result)
        self.session.changed.connect(self.monitor_event)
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
        if self.demo_enabled:
            self.connect_pair(None, demo_model=self.demo_model)
        else:
            self.note.setText(DISCONNECTED)

    def make_layout(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 17)
        layout.setSpacing(13)
        logo = QLabel()
        logo.setPixmap(brand(64).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.badge = label("OFFLINE", "pill")
        self.badge.setMinimumWidth(99)
        self.prefs = button("Settings", self.options, "bar")
        self.explore = button(
            "Explorer",
            self.open_explorer,
            "bar",
            "Read A Series and Sub PRO diagnostics and firmware",
        )
        self.rear = button("Rear panel", self.open_panel, "bar", "Live EQ, delay, LEDs and backups")
        self.tools = ToolsButton()
        self.tools.clicked.connect(self.open_tools)
        tools = self.tools
        self.studio_action = tools.addAction("Studio • rooms and groups…", self.open_studio)
        self.library_action = tools.addAction("Project library…", self.open_library)
        self.workbench_action = tools.addAction("Calibration workbench…", self.open_workbench)
        self.survey_action = tools.addAction("Room survey…", self.open_survey)
        self.bass_action = tools.addAction("Bass management…", self.open_bass)
        self.external_dsp_action = tools.addAction(
            "External DSP handoff…", self.open_external_dsp
        )
        self.dashboard_action = tools.addAction("Session dashboard…", self.open_dashboard)
        self.presets_action = tools.addAction("Stereo presets…", self.open_presets)
        self.stereo_health_action = tools.addAction("Stereo health…", self.open_stereo_health)
        self.lab_action = tools.addAction("Virtual speaker lab…", self.open_lab)
        self.discovery_lab = tools.addAction("Discovery lab…", self.open_discovery_lab)
        self.virtual_phone = tools.addAction("Virtual phone…", self.open_virtual_phone)
        self.compare_diagnostics = tools.addAction(
            "Compare diagnostics…", self.open_diagnostic_comparison
        )
        self.rehearsal_action = tools.addAction(
            "Automation rehearsal…", self.open_automation_rehearsal
        )
        self.services_action = tools.addAction("Services && Security…", self.open_services)
        self.record_action = tools.addAction("Record and replay…", self.open_recorder)
        self.desktop_action = tools.addAction("Appearance && keys…", self.desktop_options)
        self.guide_action = tools.addAction("Keyboard guide…", self.open_guide)
        self.guide_action.setShortcut(QKeySequence("F1"))
        self.guide_action.setAutoRepeat(False)
        self.addAction(self.guide_action)
        self.readiness_action = tools.addAction("Checks && recovery…", self.open_readiness)
        self.compact_action = tools.addAction("Compact view", self.toggle_view)
        self.info_action = tools.addAction("Device && firmware info…", self.open_device_info)
        self.layout_action = tools.addAction("Speaker layout && calibration…", self.open_layout)
        self.audit_action = tools.addAction("Profiles and firmware audit…", self.open_audit)
        self.inventory_diff = tools.addAction("Compare firmware reports…", self.compare_firmware)
        self.plan_action = tools.addAction("Verification plan…", self.open_verification_plan)
        self.qualification_action = tools.addAction(
            "Hardware qualification…", self.open_qualification
        )
        self.network_action = tools.addAction("Network health…", self.open_network)
        self.review_action = tools.addAction("Snapshot && recovery…", self.open_pair_review)
        self.connections_action = tools.addAction("Connection checks…", self.open_connections)
        compare = tools.addAction("Compare snapshots…", self.compare)
        analysis = tools.addAction("Analysis && calibration…", self.calibrate)
        self.automation_action = tools.addAction("Local automation…", self.automation.show)
        self.browser_action = tools.addAction("Browser remote…", self.browser.show)
        self.browser.running.connect(
            lambda on: self.browser_action.setText(
                "Browser remote…" + ("  ·  Running" if on else "")
            )
        )
        self.mapping = tools.addAction("MIDI && controllers…", self.midi.configure)
        self.light = tools.addAction("Front LED brightness…", self.read_brightness)
        self.store_ref = tools.addAction("Remember current level", self.save_reference)
        self.recall_ref = tools.addAction("Recall reference", self.restore_reference)
        self.tool_groups = (
            (
                "Studio",
                (
                    self.studio_action,
                    self.library_action,
                    self.dashboard_action,
                    self.presets_action,
                    self.review_action,
                    self.stereo_health_action,
                ),
            ),
            (
                "Calibration",
                (
                    self.survey_action,
                    self.bass_action,
                    self.external_dsp_action,
                    self.workbench_action,
                    analysis,
                    self.layout_action,
                ),
            ),
            (
                "Diagnostics",
                (
                    self.info_action,
                    self.audit_action,
                    self.inventory_diff,
                    self.plan_action,
                    self.qualification_action,
                    self.network_action,
                    self.compare_diagnostics,
                    compare,
                    self.lab_action,
                    self.discovery_lab,
                    self.virtual_phone,
                    self.record_action,
                    self.readiness_action,
                ),
            ),
            (
                "Automation",
                (
                    self.automation_action,
                    self.rehearsal_action,
                    self.services_action,
                    self.browser_action,
                    self.mapping,
                    self.connections_action,
                ),
            ),
            (
                "Controller",
                (
                    self.desktop_action,
                    self.guide_action,
                    self.compact_action,
                    self.light,
                    self.store_ref,
                    self.recall_ref,
                ),
            ),
        )
        self.model_heading = label("A Series", "heading")
        self.full = button("Full view", self.toggle_view, "bar")
        self.full.hide()
        layout.addLayout(
            row(
                logo,
                self.model_heading,
                self.badge,
                None,
                self.full,
                self.rear,
                self.explore,
                self.tools,
                self.prefs,
            )
        )
        self.monitors = [
            MonitorCard(
                side, lambda i=i: self.control("identify", i), lambda i=i: self.open_channel(i)
            )
            for i, side in enumerate(("LEFT", "RIGHT"))
        ]
        for i, m in enumerate(self.monitors):
            m.lower = m.more.addAction(
                "Trim −0.5 dB", lambda checked=False, k=i: self.control("trim_channel", (k, -1))
            )
            m.raise_trim = m.more.addAction(
                "Trim +0.5 dB", lambda checked=False, k=i: self.control("trim_channel", (k, 1))
            )
            m.mute = m.more.addAction(
                "Mute channel", lambda checked=False, k=i: self.toggle_channel(k)
            )
            m.solo = m.more.addAction(
                "Solo (mute other channel)", lambda checked=False, k=i: self.control("solo", k)
            )
        layout.addLayout(row(*(m.frame for m in self.monitors)))
        control, box = card()
        self.max_label = label("")
        self.level_title = label("LINKED LEVEL", "kicker")
        box.addLayout(row(self.level_title, None, self.max_label))
        self.display = label("—", "big")
        self.down = button("−", lambda: self.shortcut("down"), "minus", "Down 0.5 dB")
        self.up = button("+", lambda: self.shortcut("up"), "minus", "Up 0.5 dB")
        for w in (self.up, self.down):
            w.setFixedSize(44, 43)
        units = label("dB", "units")
        box.addLayout(row(self.down, None, self.display, units, None, self.up))
        self.fader = Fader()
        self.fader.step.connect(lambda delta: self.shortcut("up" if delta > 0 else "down"))
        self.fader.commit.connect(lambda level: self.control("set_level", level))
        self.fader.valueChanged.connect(self.preview)
        box.addWidget(self.fader)
        self.focus_level = QShortcut(QKeySequence(FOCUS_LEVEL), self)
        self.focus_level.setAutoRepeat(False)
        self.focus_level.activated.connect(self.focus_fader)
        self.mute = button("Mute", lambda: self.shortcut("mute"), "mute")
        self.dim = button(
            "Dim",
            lambda: self.shortcut("dim"),
            "dim",
            "Lower by the configured amount, then restore. Moving the fader cancels restore.",
        )
        self.sleep = button("Sleep", lambda: self.shortcut("sleep"))
        for b in (self.mute, self.dim, self.sleep):
            b.setCheckable(True)
            b.setMinimumHeight(26)
        box.addLayout(row(self.mute, self.dim, self.sleep))
        layout.addWidget(control)
        panel, modes = card(True)
        self.mode_panel = panel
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
                b.setAccessibleName(f"{name} {choice}")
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
        self.demo_caption = label("Demo model")
        self.demo_caption.setFixedWidth(self.demo_caption.sizeHint().width() + 4)
        self.demo_picker = ChoiceButton(
            "Demo model",
            "Switching models starts a new simulated pair and resets temporary history.",
            "Switch model",
        )
        self.demo_picker.addItems([p.model for p in PROFILES if p.family == A_SERIES])
        self.demo_picker.setCurrentText(self.demo_model)
        self.demo_picker.setMinimumWidth(104)
        self.demo_picker.textActivated.connect(self.switch_demo)
        self.health = button("Dashboard", self.open_dashboard, "bar")
        self.health.setToolTip("Verified readings, timing, timeouts and recent changes")
        layout.addLayout(
            row(self.demo_caption, self.demo_picker, self.open_setup, self.enable, self.health)
        )
        layout.addStretch(1)
        self.shortcuts = []
        # Keep the tab path in visual order as panels appear or disappear.
        order = [
            self.full,
            self.rear,
            self.explore,
            self.tools,
            self.prefs,
            *(button for card in self.monitors for button in (card.blink, card.more)),
            self.down,
            self.up,
            self.fader,
            self.mute,
            self.dim,
            self.sleep,
            *(button for group in self.groups.values() for button in group.values()),
            self.demo_picker,
            self.open_setup,
            self.enable,
            self.health,
        ]
        for current, following in zip(order, order[1:]):
            current.setFocusPolicy(Qt.StrongFocus)
            QWidget.setTabOrder(current, following)
        self.health.setFocusPolicy(Qt.StrongFocus)

    def open_tools(self):
        if not self.closing and not QApplication.activeModalWidget():
            ToolsWindow(self, self.tool_groups).open()

    def open_channel(self, index):
        if (
            self.closing
            or QApplication.activeModalWidget()
            or self.channel_window
            or not self.enabled
            or len(self.pair or ()) != 2
            or self.compact
            or not self.monitors[index].more.isEnabled()
        ):
            return
        window = self.channel_window = ChannelWindow(self, index)
        window.finished.connect(self.channel_closed)
        window.open()

    def channel_closed(self):
        button = self.channel_window.source.more
        self.channel_window = None
        if not self.closing and button.isVisible() and button.isEnabled():
            self.activateWindow()
            button.setFocus(Qt.OtherFocusReason)

    def open_guide(self):
        if not self.closing and not QApplication.activeModalWidget():
            guide = KeyboardGuide(self)
            guide.finished.connect(self.activateWindow)
            guide.open()

    def focus_fader(self):
        if not self.closing and not QApplication.activeModalWidget() and self.fader.isEnabled():
            self.fader.setFocus(Qt.ShortcutFocusReason)

    def switch_demo(self, model):
        if (
            not self.demo_enabled
            or self.live
            or model == self.demo_model
            or not self.connect_pair(None, demo_model=model)
        ):
            self.demo_picker.setCurrentText(self.demo_model)

    def apply_desktop(self):
        apply_appearance(self)
        self.fit_controls()
        # Font and channel alias metrics settle after Qt repolishes the controls.
        # A subsequent change supersedes this pass. Never outlive the native window.
        self.fit_timer.start(0)
        for s in self.shortcuts:
            s.setEnabled(False)
            s.deleteLater()
        self.shortcuts.clear()
        for key, action in load_keys(self.settings):
            s = QShortcut(QKeySequence(key), self)
            self.shortcuts.append(s)
            s.activated.connect(lambda k=action: self.shortcut(k))

    def desktop_options(self):
        dlg = DesktopOptions(self)
        if dlg.exec():
            dlg.save()
            self.apply_desktop()
            self.paint_controls()
        dlg.deleteLater()

    def fit_controls(self):
        self.layout().activate()
        size = self.minimumSizeHint()
        self.setMinimumSize(max(415 if self.compact else 685, size.width()), size.height())

    def toggle_view(self):
        if not self.compact:
            self.full_size = self.size()
        self.compact = not self.compact
        self.full.setVisible(self.compact)
        for widget in (
            self.rear,
            self.prefs,
            self.explore,
            self.mode_panel,
            self.health,
        ):
            widget.setVisible(not self.compact)
        self.compact_action.setText("Full view" if self.compact else "Compact view")
        self.paint_controls()
        self.fit_controls()
        if self.compact:
            self.resize(self.sizeHint())
        else:
            self.resize(self.full_size)

    def open_studio(self):
        from .studiorooms import StudioDialog

        if not self.demo_enabled:
            self.note.setText("Enable Demo in Settings to open Studio.")
            return
        if self.live:
            self.note.setText("Switch to Demo before opening Studio.")
            return
        if self._wait_for_poll(self.open_studio, navigation=True) or self.layout_open:
            return
        # Studio sessions never inherit a connected controller or its pending actions.
        self.pending = None
        self.automation.stop()
        self.browser.reset()
        self.midi.close()
        self.layout_open = True
        try:
            path = Path(self.settings.fileName()).with_name("studio.json") if self.smoke else None
            dialog = StudioDialog(self, path)
            try:
                dialog.exec()
            finally:
                dialog.shutdown()
                dialog.deleteLater()
        except (OSError, ValueError) as error:
            self.note.setText(f"Studio could not open. {error}")
        finally:
            self.layout_open = False

    def open_dashboard(self):
        if self.dashboard is None:
            self.dashboard = Dashboard(self)
        self.dashboard.refresh()
        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def open_stereo_health(self):
        from .healthui import HealthDialog

        dialog = HealthDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def compare_firmware(self):
        from .inventorycompareui import show_comparison

        show_comparison(self)

    def open_verification_plan(self):
        from .verificationplanui import show_plan

        show_plan(self, demo=self.demo_enabled and not self.live)

    def open_qualification(self):
        from .qualificationui import show_qualification

        show_qualification(self)

    def open_network(self):
        from .networkhealthui import show_network

        show_network(self)

    def open_connections(self):
        from .connectionui import show_connections

        show_connections(self)

    def open_pair_review(self):
        from .pairreviewui import PairReviewDialog

        if (
            self._wait_for_poll(self.open_pair_review, navigation=True)
            or self.presets
            or self.pair_review
            or self.explorer
            or self.panel
            or self.device_info
            or not self.pair
        ):
            return
        self.pending = None
        if self.live:
            self.enabled = self.auto_slept = False
            self.paint_controls()
        self.pair_review = PairReviewDialog(self)
        try:
            self.pair_review.start()
            self.pair_review.exec()
        finally:
            self.pair_review.deleteLater()
            self.pair_review = None
            self.paint_controls()
            self.poll()

    def open_audit(self):
        from .auditui import AuditDialog

        AuditDialog(self).exec()

    def open_recorder(self):
        from .replayui import ReplayDialog

        if self.recorder_dialog is None:
            self.recorder_dialog = ReplayDialog(self)
        self.recorder_dialog.show()
        self.recorder_dialog.raise_()
        self.recorder_dialog.activateWindow()

    def open_discovery_lab(self):
        from .discoverylabui import DiscoveryLabDialog

        if self.demo_enabled and not self.live:
            DiscoveryLabDialog(self).exec()

    def open_virtual_phone(self):
        from .virtualphoneui import VirtualPhoneDialog

        if self.demo_enabled and not self.live:
            VirtualPhoneDialog(self).exec()

    def open_diagnostic_comparison(self):
        from .diagnosticdiffui import DiagnosticComparison

        dialog = DiagnosticComparison(self, demo=self.demo_enabled and not self.live)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_automation_rehearsal(self):
        if self.demo_enabled and not self.live:
            from .rehearsalui import RehearsalDialog

            dialog = RehearsalDialog(self)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def open_services(self):
        from .servicetestui import show_services

        show_services(self)

    def open_lab(self):
        from .labui import LabDialog

        if not self.demo_enabled:
            return
        if self.lab is None:
            self.lab = LabDialog(self)
        self.lab.show()
        self.lab.raise_()
        self.lab.activateWindow()

    def open_presets(self):
        from .presetui import PresetDialog

        if (
            self._wait_for_poll(self.open_presets, navigation=True)
            or self.presets
            or self.pair_review
            or self.explorer
            or self.panel
            or self.device_info
            or len(self.pair or ()) != 2
        ):
            return
        self.pending = None
        self.presets = PresetDialog(self)
        try:
            self.presets.start()
            self.presets.exec()
        finally:
            self.presets.deleteLater()
            self.presets = None
            self.paint_controls()
            self.poll()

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

    @Slot(str)
    def midi_status(self, _message):
        self.mapping.setText(
            "MIDI && controllers…  ·  Connected"
            if self.midi.port is not None
            else "MIDI && controllers…"
        )

    @Slot(str)
    def midi_shortcut(self, key):
        if (
            self.enabled
            and not self.recovery
            and not self.locked
            and not self.closing
            and not self.fader.isSliderDown()
            and not self.midi.editing
            and self.busy not in ("lock", "enable")
        ):
            self.shortcut(key)

    def configure(self, keys, auto, hide, first_key=None):
        self.hide_on_close = hide and bool(self.tray)
        bank_changed = first_key in (1, 5, 9) and first_key != self.first_key
        if bank_changed:
            self.first_key = first_key
        if self.integrations is None:
            return
        for feature, value, switch in (
            ("keys", keys, lambda enabled: self.integrations.hotkeys(enabled, self.first_key)),
            ("auto", auto, self.integrations.watch_lock),
        ):
            if value != getattr(self, feature) or (feature == "keys" and value and bank_changed):
                try:
                    switch(value)
                    setattr(self, feature, value)
                except Exception as exc:
                    QMessageBox.warning(self, "Preference unavailable", str(exc))
                    setattr(self, feature, False)
        if not self.auto:
            self.auto_slept = self.locked = False

    def compare(self):
        from .comparison import Comparison

        dlg = Comparison(self)
        dlg.exec()
        dlg.deleteLater()

    def open_readiness(self):
        from .readinessui import Readiness

        if self._wait_for_poll(self.open_readiness, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            dialog = Readiness(self)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.layout_open = False

    def open_survey(self):
        from .surveyui import SurveyDialog

        if self._wait_for_poll(self.open_survey, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            dialog = SurveyDialog(self)
            try:
                dialog.exec()
            finally:
                dialog.player.stop()
                dialog.phone.stop()
                dialog.deleteLater()
        finally:
            self.layout_open = False

    def open_library(self):
        from .libraryui import LibraryDialog

        if self._wait_for_poll(self.open_library, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            dialog = LibraryDialog(self, demo=self.demo_enabled and not self.live)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except (OSError, ValueError):
            QMessageBox.warning(
                self, "Project library", "Cannot open the local library. Check storage and access."
            )
        finally:
            self.layout_open = False

    def open_bass(self):
        from .bassui import BassDialog

        if self._wait_for_poll(self.open_bass, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            dialog = BassDialog(self)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        finally:
            self.layout_open = False

    def open_external_dsp(self):
        from .externaldspui import show_external_dsp

        if self._wait_for_poll(self.open_external_dsp, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            show_external_dsp(self)
        finally:
            self.layout_open = False

    def open_workbench(self):
        from .workbench import Workbench

        if self._wait_for_poll(self.open_workbench, navigation=True) or self.layout_open:
            return
        self.layout_open = True
        try:
            dialog = Workbench(self)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.layout_open = False

    def calibrate(self):
        from .calibration import Calibration

        if self._wait_for_poll(self.calibrate, navigation=True) or self.layout_open:
            return
        dlg = Calibration(self)
        self.layout_open = True
        try:
            dlg.exec()
        finally:
            dlg.audio.stop()
            dlg.deleteLater()
            self.layout_open = False

    def toggle_channel(self, i):
        if self.pair and len(self.pair) == 2:
            self.control("channel_mute", (i, not self.pair[i].mute))

    def _wait_for_poll(self, callback, *, navigation=False):
        """Defer a dialog until the current command succeeds. Never queue a new write here."""
        can_wait = self.busy == "poll" or (navigation and self.busy in NAVIGABLE_WRITES)
        if can_wait and self.pending is None:
            self.pending = ("dialog", callback)
        return bool(self.busy)

    def read_brightness(self):
        if not self._wait_for_poll(self.read_brightness) and self.light.isEnabled():
            self.dispatch("read_brightness")

    def choose_brightness(self, readings):
        levels = " / ".join(str(n) for n in readings)
        value, ok = QInputDialog.getInt(
            self,
            "Front LED brightness",
            f"Current brightness   {levels}\n\nApply to all connected monitors (1–255).\nThis changes the normal status LED brightness.",
            max(1, readings[0]),
            1,
            255,
        )
        if ok and any(n != value for n in readings):
            self.control("set_brightness", value)

    def save_reference(self):
        if (
            self.fader.isEnabled()
            and not self._wait_for_poll(self.save_reference)
            and not self.dimmed
        ):
            self.reference = max(ch.level for ch in self.pair)
            self.note.setText(f"Reference saved for this connection at {db(self.reference)} dB.")
            self.paint_controls()

    def restore_reference(self):
        if (
            self.reference is None
            or self._wait_for_poll(self.restore_reference)
            or not self.fader.isEnabled()
            or self.dimmed
        ):
            return
        if not self.fader.floor <= self.reference <= self.ceiling:
            self.note.setText("Reference is outside the current balance or level limit.")
            return
        if (
            self.live
            and QMessageBox.question(
                self,
                "Recall level?",
                f"Set the level to {db(self.reference)} dB and keep the current channel balance?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        self.control("set_level", self.reference)

    def options(self):
        dlg = Options(self)
        if dlg.exec():
            self.ceiling = round(dlg.ceiling.value() * 2)
            self.dim_steps = round(dlg.dim.value() * 2)
            self.blink = dlg.blink.isChecked()
            self.beep = dlg.beep.isChecked()
            self.configure(
                dlg.keys.isChecked(),
                dlg.auto.isChecked(),
                dlg.hide.isChecked(),
                dlg.key_bank.currentData(),
            )
            for k, v in [
                ("keys", self.keys),
                ("first_key", self.first_key),
                ("auto", self.auto),
                ("hide", self.hide_on_close),
                ("ceiling", self.ceiling),
                ("dim_steps", self.dim_steps),
                ("blink", self.blink),
                ("beep", self.beep),
            ]:
                self.settings.setValue(k, v)
            self.set_demo_enabled(dlg.demo.isChecked())
            self.paint_controls()
        dlg.deleteLater()

    def set_demo_enabled(self, enabled):
        """Change the startup preference without ever attaching to a live target."""
        if enabled == self.demo_enabled:
            return
        if (not self.live or self.loopback) and not self._can_change_target():
            self.note.setText("Finish the current operation before changing Demo in Settings.")
            return
        self.demo_enabled = enabled
        self.settings.setValue("demoEnabled", int(enabled))
        self.settings.sync()
        if not enabled:
            if self.lab:
                self.lab.close()
                self.lab.deleteLater()
                self.lab = None
            if self.recorder_dialog:
                self.recorder_dialog.stop_replay()
        elif self.recorder_dialog:
            self.recorder_dialog.refresh()
        # Changing a startup choice must not interrupt an actual LAN session.
        if self.live and not self.loopback:
            self.paint_controls()
        elif enabled:
            self.connect_pair(None, demo_model=self.demo_model)
        else:
            self._change_target(None, disconnect=True)

    def setup(self):
        if self._wait_for_poll(self.setup, navigation=True):
            return
        self.dialog = Setup(self)
        self.dialog.exec()
        self.dialog.deleteLater()
        self.dialog = None

    def open_layout(self):
        from .layoutui import LayoutDialog

        if (
            self._wait_for_poll(self.open_layout, navigation=True)
            or self.layout_open
            or not self.pair
        ):
            return
        self.pending = None
        self.layout_open = True
        try:
            dialog = LayoutDialog(self)
            dialog.exec()
            preview, reconnect = dialog.preview, dialog.reconnect
            dialog.deleteLater()
        finally:
            self.layout_open = False
        if reconnect:
            self.connect_pair(self.addresses)
        elif preview:
            self.open_panel(preview)
        else:
            self.poll()

    def open_panel(self, preview=None):
        from .panelui import PanelEditor

        if (
            self._wait_for_poll(lambda: self.open_panel(preview), navigation=True)
            or self.panel
            or self.explorer
            or self.device_info
            or not self.pair
        ):
            return
        self.pending = None
        self.panel = PanelEditor(self, preview)
        try:
            self.panel.exec()
        finally:
            self.panel.timer.stop()
            self.panel.deleteLater()
            self.panel = None
            self.paint_controls()
            self.poll()

    def open_device_info(self):
        from .deviceinfo import DeviceInfo

        if (
            self._wait_for_poll(self.open_device_info, navigation=True)
            or self.explorer
            or self.panel
            or self.device_info
            or not self.pair
        ):
            return
        self.pending = None
        self.device_info = DeviceInfo(self)
        try:
            self.device_info.start()
            self.device_info.exec()
        finally:
            self.device_info.cancel.set()
            self.device_info.deleteLater()
            self.device_info = None
            self.paint_controls()
            self.poll()

    def open_explorer(self):
        if (
            self._wait_for_poll(self.open_explorer, navigation=True)
            or self.explorer
            or self.panel
            or self.device_info
        ):
            return
        self.pending = None
        self.explorer = Diagnostics(self)
        try:
            if self.demo_enabled and not self.live and not self.addresses:
                self.explorer.start()
            self.explorer.exec()
        finally:
            self.explorer.deleteLater()
            self.explorer = None
            self.paint_controls()
            self.poll()

    def connect_pair(self, values, use_positions=True, *, demo_model="A7V"):
        if not values and not self.demo_enabled:
            return False
        return self._change_target(values, use_positions, demo_model=demo_model)

    def reconnect_verified(self, link, *, automatic=False):
        """Explicit recovery only. Never resume a gesture or re-enable editing."""
        from .lanui import ReconnectProgress

        if link is not self.verified_link or not link:
            return False
        if not self._change_target(list(link.addresses), previous=link, automatic=automatic):
            return False
        self.connection_progress = ReconnectProgress(self, self.connection_attempt)
        self.connection_progress.open()
        return True

    def _can_change_target(self):
        return not (
            self.busy
            or self.presets
            or self.pair_review
            or self.panel
            or self.device_info
            or self.explorer
            or self.layout_open
        )

    def _change_target(
        self,
        values,
        use_positions=True,
        *,
        demo_model="A7V",
        disconnect=False,
        previous=None,
        automatic=False,
    ):
        if not self._can_change_target():
            return False
        self.loopback = bool(
            values and all(addr.partition(":")[0].strip() == "127.0.0.1" for addr in values)
        )
        if self.loopback:
            use_positions = False
        if not values and not disconnect:
            self.demo_model = active_model(demo_model) or "A7V"
            self.demo_picker.setCurrentText(self.demo_model)
        self.automation.changing_target()
        self.browser.reset()
        self.monitor_log.reset()
        # A mapping tested in Demo must never become active on a new physical target.
        self.midi.close()
        self.reconnect_once = None
        self.addresses = values
        if not previous:
            self.verified_link = None
            self.positions = Positions()
            self.position_source = "Entered order"
        self.sides = ("Monitor",) if values and len(values) == 1 else SIDES
        self.subscriptions = ()
        self.last_event = ""
        if values and use_positions and not previous:
            self.positions = Positions.load(self.settings)
            if self.positions != Positions():
                self.position_source = "Saved positions"
            else:
                try:
                    self.positions = Positions.from_layout(vendor.load())
                    self.position_source = "ADAM Control"
                except (OSError, ValueError):
                    pass
        self.reference = None
        self.recovery = False
        self.pair = self.pending = None
        self.live = bool(values)
        self.enabled = self.dimmed = self.auto_slept = False
        if disconnect:
            self.note.setText(DISCONNECTED)
            self.paint_controls()
            return self.dispatch("disconnect")
        self.note.setText("Reading monitor settings…" if values else "Starting demo…")
        self.paint_controls()
        if not values:
            return self.dispatch("demo", demo_model)
        self.connection_attempt = ConnectionAttempt(previous, automatic=automatic)
        return self.dispatch("connect_single" if len(values) == 1 else "connect", values)

    def toggle_enabled(self):
        if self.enabled:
            if self.busy == "poll" or self.busy in NAVIGABLE_WRITES:
                # Cancel queued edits. Do not turn this into an enable on a failed read.
                self.pending = ("lock", None)
                return
            self.pending = None
            self.dispatch("lock")
        elif self.pair and not self._wait_for_poll(self.toggle_enabled):
            names = "\n".join(
                f"{side}   {ch.model}   {ch.serial}" for side, ch in zip(self.sides, self.pair)
            )
            if any(active_model(ch.model) != "A7V" for ch in self.pair):
                names += (
                    "\n\nExperimental controls for this model have only been tested in simulation. "
                    "The controller checks the device's control metadata before writing."
                )
            if (
                QMessageBox.question(
                    self,
                    "Enable control?",
                    f"{names}\n\nTurn down your audio source first. In Ext mode the rear level knobs are bypassed. "
                    "The limit only applies to level changes made here. Enable control?",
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
                    "Change monitor settings?",
                    f"Turn down your source first. {caution}\n\nSwitch all connected monitors to {value}?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                return
        self.control("set_" + key, value)

    def dispatch(self, action, value=None, *, demo_readback=()):
        if self.closing or self.busy:
            return False
        if not self.demo_enabled and (
            action == "demo" or (action == "inspect" and type(value[0]) is int)
        ):
            return False
        if self.presets and action not in ("preset_read", "preset_apply"):
            return False
        if self.pair_review and action != "pair_review":
            return False
        if self.explorer and action not in ("inspect", "discover"):
            return False
        if self.device_info:
            if action != "device_info":
                return False
            value = (value, self.device_info.cancel)
            if self.live:
                self.enabled = self.auto_slept = False
                self.pending = None
                self.paint_controls()
        if self.panel and action not in ("panel_read", "panel_apply", "panel_restore"):
            return False
        self.busy = action
        if action in ("inspect", "device_info") and isinstance(value, tuple):
            self.read_token = value[1]
            if self.read_token is not None:
                self.read_timer.start()
        self.browser.publish()
        if self.automation.gateway:
            # A local gesture supersedes any unconsumed automation event, even if
            # the worker finishes before the automation timer next runs.
            self.automation.publish()
        self.monitor_log.begin(action, value)
        if action not in BACKGROUND_READS and action not in NAVIGABLE_WRITES:
            self.explore.setEnabled(False)
            self.rear.setEnabled(False)
            self.open_setup.setEnabled(False)
            self.enable.setEnabled(False)
        self.request.emit(
            action,
            value,
            self.ceiling,
            ControlOptions(
                self.blink,
                self.dim_steps,
                self.positions,
                demo_readback,
                self.connection_attempt if action in ("connect", "connect_single") else None,
            ),
        )
        return True

    @Slot(object, object)
    def monitor_event(self, serials, fields):
        if (
            self.closing
            or not self.live
            or not self.pair
            or serials != tuple(ch.serial for ch in self.pair)
        ):
            return
        self.last_event = ", ".join(sorted(fields))
        self.network_health.hint(fields)
        if (
            self.busy
            or self.layout_open
            or self.explorer
            or self.device_info
            or self.presets
            or self.pair_review
        ):
            return
        if self.panel:
            self.panel.poll()
        else:
            self.poll()

    def sync_text(self):
        if not self.live:
            return "Demo" if self.demo_enabled and not self.addresses else "Disconnected"
        if not self.subscriptions or not any(self.subscriptions):
            return "Polling only"
        return f"{sum(self.subscriptions)}/{7 * len(self.subscriptions)} subscriptions + polling"

    def poll(self):
        # Channel trim stays open for repeated adjustments and needs fresh readings.
        modal = QApplication.activeModalWidget()
        if (
            self.live
            and not self.panel
            and not self.device_info
            and not self.presets
            and not self.pair_review
            and not self.busy
            and (modal is None or modal is self.channel_window)
            and not self.fader.isSliderDown()
        ):
            self.dispatch("poll")

    def control(self, action, value):
        if (
            not self.enabled
            or self.pending == ("lock", None)
            or not self.pair
            or self.closing
            or self.explorer
            or self.panel
            or self.device_info
            or self.presets
            or self.pair_review
            or self.layout_open
        ):
            return
        if action in ("step", "set_level", "set_dim") and not self.fader.isEnabled():
            return
        if self.busy and (action, value) == ("set_mute", True):
            self.pending = (action, value)
        elif self.busy in ("poll", "set_level", "step"):
            if action == "step" and self.pending and self.pending[0] == "step":
                value = min(6, max(-6, value + self.pending[1]))
            if self.pending != ("set_mute", True):
                self.pending = (action, value)
        elif not self.busy:
            self.dispatch(action, value)
        self.paint_controls()

    @Slot(str)
    def shortcut(self, key):
        if QApplication.activeModalWidget() or self.panel or self.device_info:
            return
        if self.recovery and key in ("sleep", "mute") and not self.busy:
            name = "Wake" if key == "sleep" else "Mute"
            if (
                QMessageBox.question(
                    self,
                    "Limited control",
                    f"Monitor identity verified, but some settings are unavailable. "
                    f"Turn down your source first. {name} connected monitors once?",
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
        if (
            self.explorer
            or self.panel
            or self.device_info
            or self.layout_open
            or self.presets
            or self.pair_review
            or self.loopback
        ):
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
            describe_level(self, n, "preview ")

    def paint_controls(self):
        pair = self.pair
        models = list(dict.fromkeys(active_model(ch.model) for ch in pair or ()))
        family = " / ".join(m for m in models if m) or "A Series"
        heading = f"{family} Controller" if len(models) == 1 else family
        changed_layout = self.model_heading.text() != heading
        self.model_heading.setText(heading)
        interactive = not self.busy or self.busy in BACKGROUND_READS
        navigating = interactive or self.busy in NAVIGABLE_WRITES
        active = bool(pair and self.enabled)
        ready = bool(pair and all(ch.level is not None and ch.voicing == "Ext" for ch in pair))
        awake = bool(pair and not any(ch.sleep for ch in pair))
        value = max(ch.level for ch in pair) if ready else None
        single = bool(self.addresses and len(self.addresses) == 1)
        self.level_title.setText("MONITOR LEVEL" if single else "LINKED LEVEL")
        for i, m in enumerate(self.monitors):
            ch = pair[i] if pair and i < len(pair) else None
            m.frame.setVisible(not self.compact and (not single or i == 0))
            m.more.setVisible(not single)
            side = self.sides[0].upper() if single else ("LEFT", "RIGHT")[i]
            alias = "" if single else self.channel_names[i]
            m.side.setText(side + (" · " + alias if alias else ""))
            m.paint(ch, active, self.light_mode)
            m.more.setEnabled(active and interactive)
            can_trim = active and awake and ready and not self.dimmed and ch is not None
            m.lower.setEnabled(bool(can_trim and ch.level > -40 and ch.level - 1 <= self.ceiling))
            m.raise_trim.setEnabled(bool(can_trim and ch.level < self.ceiling))
            m.mute.setText("Unmute channel" if ch and ch.mute else "Mute channel")
            m.mute.setEnabled(bool(active and ch))
            m.solo.setEnabled(bool(active and ch and not ch.mute and awake))
        demo = self.demo_enabled and not self.live and not self.addresses
        self.badge.setText(
            "DEMO"
            if demo
            else "OFFLINE"
            if not pair
            else "LAB"
            if self.loopback and active
            else "LAB · READ"
            if self.loopback
            else "LIVE"
            if active
            else "READ ONLY"
        )
        _style(self.badge, "background:#203a35;color:#6be6bc;" if self.live and active else "")
        self.enable.setVisible(self.live)
        for widget in (self.demo_caption, self.demo_picker):
            widget.setVisible(demo and not self.compact)
        self.demo_picker.setEnabled(demo and interactive)
        self.studio_action.setVisible(self.demo_enabled)
        self.browser_action.setVisible(self.demo_enabled)
        self.browser_action.setEnabled(self.browser.available())
        self.lab_action.setVisible(self.demo_enabled)
        for action in (self.discovery_lab, self.virtual_phone, self.rehearsal_action):
            action.setVisible(self.demo_enabled)
            action.setEnabled(not self.live)
        self.open_setup.setVisible(not self.compact)
        self.note.setVisible(not self.compact or self.live or not pair)
        self.presets_action.setEnabled(len(pair or ()) == 2)
        self.review_action.setEnabled(bool(pair))
        self.enable.setEnabled(bool(pair) and (interactive or (active and navigating)))
        self.enable.setText("Lock controls" if active else "Enable control")
        self.open_setup.setText("Connection" if self.live else "Connect monitors")
        self.open_setup.setEnabled(navigating)
        self.explore.setEnabled(navigating)
        self.rear.setEnabled(bool(pair) and navigating)
        self.tools.setEnabled(navigating)
        self.info_action.setEnabled(bool(pair))
        self.layout_action.setEnabled(bool(pair))
        self.badge.setToolTip(self.sync_text())
        describe(self.badge, f"Connection, {self.badge.text()}", self.sync_text())
        self.light.setEnabled(active and awake)
        self.max_label.setText("Limit   " + db(self.ceiling) + " dB")
        if self.channel_window:
            self.channel_window.refresh()
        previous_scale = self.fader.floor, self.fader.limit, self.fader.dimmed
        self.fader.floor = -40 + value - min(c.level for c in pair) if ready else -40
        self.fader.limit = self.ceiling
        movable = active and awake and ready and self.fader.floor <= self.ceiling
        self.fader.setEnabled(movable)
        self.store_ref.setEnabled(movable and not self.dimmed and value <= self.ceiling)
        self.recall_ref.setEnabled(movable and not self.dimmed and self.reference is not None)
        self.recall_ref.setText(
            "Recall reference" if self.reference is None else f"Recall {db(self.reference)} dB"
        )
        self.fader.dimmed = self.dimmed
        awaiting_level = movable and (
            self.busy == "set_level" or (self.pending and self.pending[0] == "set_level")
        )
        if not self.fader.isSliderDown() and not awaiting_level:
            self.display.setText(db(value))
            self.fader.setValue(value if ready else -40)
            describe_level(self, value)
        else:
            describe_level(
                self, self.fader.value(), "preview " if self.fader.isSliderDown() else "pending "
            )
        if previous_scale != (self.fader.floor, self.fader.limit, self.fader.dimmed):
            self.fader.update()
        self.up.setEnabled(movable and value < self.ceiling)
        self.down.setEnabled(movable and value > self.fader.floor)
        self.dim.setEnabled(movable and (self.dimmed or value > self.fader.floor))
        self.dim.setChecked(self.dimmed)
        self.dim.setText("Restore" if self.dimmed else "Dim")
        self.dim.setToolTip(
            "Restore the level saved before Dim. Moving the fader cancels restore."
            if self.dimmed
            else f"Reduce level by up to {self.dim_steps / 2:.1f} dB. Moving the fader cancels restore."
        )
        is_muted = bool(pair and all(ch.mute for ch in pair))
        self.mute.setEnabled(active or self.recovery)
        self.mute.setChecked(is_muted)
        self.mute.setText("Unmute" if is_muted else "Mute")
        self.sleep.setEnabled(active or self.recovery)
        self.sleep.setChecked(bool(pair and not awake))
        self.sleep.setText("Wake" if self.recovery or (pair and not awake) else "Sleep")
        target = "monitor" if single else "both monitors"
        describe(self.mute, f"{self.mute.text()} {target}")
        describe(self.sleep, f"{self.sleep.text()} {target}")
        describe(self.dim, f"{self.dim.text()} level", self.dim.toolTip())
        if changed_layout:
            self.fit_controls()
        for key, group in self.groups.items():
            for name, b in group.items():
                b.setEnabled(active and awake)
                b.setChecked(bool(pair and all(getattr(ch, key) == name for ch in pair)))
        if self.tray:
            level = f"  ·  {db(value)} dB" if value is not None else ""
            self.tray.setToolTip(f"{family}  ·  {self.badge.text()}{level}")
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

    def _expire_read(self):
        token = self.read_token
        if self.closing or token is None:
            return
        token.set()
        if self.live:
            self.enabled = self.auto_slept = False
        if self.busy == "device_info":
            # Expired results bypass _apply_result. Record the failure once without
            # counting this GUI deadline as a transport timeout or releasing busy.
            self.monitor_log.record(
                Result(
                    "device_info",
                    error="Device read timed out.",
                    timeouts=self.monitor_log.timeouts,
                    read_retries=self.monitor_log.retries,
                )
            )
        panel = self.explorer if self.busy == "inspect" else self.device_info
        if panel is not None:
            panel.expire_read(token)
        # Only the serialized worker can confirm that a cancelled read has ended.
        # Keep busy even if the dialog closes while a socket call is still running.
        self.check_read_idle.emit(token)

    @Slot(object)
    def _read_drained(self, token):
        if self.closing or token is not self.read_token or not token.is_set():
            return
        self.read_token = None
        self.busy = ""
        self.note.setText("Device read timed out. Check the connection before trying again.")
        self.paint_controls()
        self.browser.publish()
        if self.automation.gateway:
            self.automation.publish()

    @Slot(object)
    def result(self, result):
        if result.action in ("inspect", "device_info"):
            if result.action != self.busy or result.inspect_token is not self.read_token:
                return
            if self.read_token is not None and not self.read_timer.isActive():
                return  # Expired. The queued worker check owns cleanup.
            self.read_timer.stop()
            self.read_token = None
        resume = None
        if self.reconnect_once and (result.error or result.enabled):
            link, self.reconnect_once = self.reconnect_once, None
            if (
                result.action == "poll"
                and result.poll_timeout
                and self.live
                and self.pair
                and not self.enabled
                and not self.recovery
                and not self.pending
                and not self.locked
                and self.isVisible()
                and not QApplication.activeModalWidget()
            ):
                resume = link
        # A separate queued slot can run a Qt event later, after the UI has
        # already confirmed a command. Publish the same readback before returning.
        self._apply_result(result)
        if not self.closing:
            self.automation.observed(result)
            self.browser.observed(result)
            if resume:
                self.reconnect_verified(resume, automatic=True)

    def _apply_result(self, result):
        self.busy = ""
        if self.closing:
            return
        self.network_health.observe(result)
        self.monitor_log.record(result)
        if result.action in ("connect", "connect_single") and self.connection_attempt:
            self.last_connection = self.connection_attempt.report()
            self.connection_attempt = None
            if self.connection_progress:
                self.connection_progress.accept()
                self.connection_progress.deleteLater()
                self.connection_progress = None
        if result.action == "discover" and result.scan:
            self.last_scan = result.scan
        if result.action == "pair_review":
            if result.channels:
                self.pair, self.dimmed = result.channels, result.dimmed
            elif result.error:
                self.pair = None
                self.dimmed = False
            self.enabled = bool(result.enabled and not self.live and not result.error)
            if self.live or result.error:
                self.auto_slept = False
                self.pending = None
                self.note.setText(
                    "Incomplete review. Control locked. Reconnect to verify both monitors."
                    if result.error
                    else "Read-only after recovery review. No changes sent."
                )
            if self.pair_review:
                self.pair_review.results(result)
            self.paint_controls()
            return
        if result.action in ("preset_read", "preset_apply"):
            if result.channels:
                self.pair, self.dimmed = result.channels, result.dimmed
                self.enabled = result.enabled
            if result.error:
                self.enabled = self.auto_slept = False
                self.note.setText(
                    "Preset operation failed. Reconnect or restart Demo to verify the pair."
                )
            elif self.live:
                self.auto_slept = False
                self.note.setText(
                    "Read-only after preset capture. Re-enable control to make changes."
                )
            elif result.preset is not None:
                from .recovery import DAMAGED_NOTICE, INTERRUPTED_NOTICE

                warning = result.preset.warning
                if result.preset.journal_error:
                    warning = DAMAGED_NOTICE
                elif result.preset.interrupted:
                    warning = INTERRUPTED_NOTICE
                self.note.setStyleSheet(f"color:{GOLD};" if warning else "")
                self.note.setText(warning or "Both Demo channels verified by readback.")
            if self.presets:
                self.presets.results(result)
            self.paint_controls()
            return
        unchanged = (
            result.action in BACKGROUND_READS
            and not result.error
            and self.pair == result.channels
            and self.live == result.live
            and self.enabled == result.enabled
            and self.recovery == result.recovery
            and self.dimmed == result.dimmed
        )
        # A network watch already received this panel sample. The editor, if open,
        # still needs it even when the dashboard's channel state has not changed.
        if unchanged and (result.action == "poll" or not self.panel):
            self._finish_pending()
            return
        if result.action == "device_info":
            if self.live:
                self.enabled = self.auto_slept = False
                self.note.setText("Read-only. Re-enable control to make changes.")
            if self.device_info:
                self.device_info.results(result)
            self.paint_controls()
            return
        if self.panel and result.action in ("panel_read", "panel_apply", "panel_restore"):
            self.enabled = result.enabled
            self.recovery = result.recovery
            self.pair, self.dimmed = result.channels, result.dimmed
            if result.error:
                self.auto_slept = False
                self.note.setText(result.error + "  ·  Control locked.")
            elif result.action in ("panel_apply", "panel_restore"):
                self.note.setText(result.history_warning or "Rear panel changes verified.")
            self.panel.results(result)
            if not unchanged:
                self.paint_controls()
            return
        if result.action == "inspect" or (self.explorer and result.action == "discover"):
            if self.live and result.action == "inspect":
                self.enabled = self.auto_slept = False
                self.note.setText("Read-only. Re-enable control to make changes.")
            if self.explorer:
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
            if (
                result.action not in ("poll", "connect", "connect_single")
                and self.tray
                and self.isHidden()
            ):
                self.tray.showMessage("Monitor control locked", result.error)
        else:
            if result.order:
                self.addresses = [self.addresses[i] for i in result.order]
                serials = tuple(ch.serial for ch in self.pair)
                self.subscriptions = result.subscriptions
                if len(serials) == 1:
                    self.sides = (self.positions.side(serials[0]),)
                if not self.positions.matches(serials):
                    self.position_source = "Entered order" if len(serials) == 2 else "Unassigned"
                if self.live and not self.loopback:
                    self.verified_link = VerifiedLink(
                        tuple(self.addresses),
                        tuple((c.model, c.serial) for c in self.pair),
                        self.sides,
                    )
            if (
                result.action == "demo"
                and self.settings.value("demoModel", "A7V") != self.demo_model
            ):
                self.settings.setValue("demoModel", self.demo_model)
            if self.live and not self.loopback and result.action == "connect":
                for i, addr in enumerate(self.addresses):
                    self.settings.setValue(f"endpoint{i}", addr)
            self.note.setStyleSheet("")
            if result.action == "disconnect":
                message = DISCONNECTED
            elif result.feedback_warning or result.history_warning:
                message = result.feedback_warning or result.history_warning
                self.note.setStyleSheet(f"color:{GOLD};")
            elif self.loopback:
                message = "Virtual speaker lab   ·   127.0.0.1 only   ·   " + (
                    "Simulated controls enabled."
                    if self.enabled
                    else "Read-only. Enable control to try changes on the simulator."
                )
            elif not self.enabled:
                message = (
                    f"{self.position_source}  ·  {self.sync_text()}\n"
                    "Read-only. Check the serial number of each monitor before enabling control."
                )
            elif result.action == "identify":
                message = (
                    "Monitor identification light triggered."
                    if self.live
                    else "Simulated LED flash. No commands sent to hardware."
                )
            elif result.action == "set_brightness":
                message = "Front LED brightness verified."
            elif any(c.sleep for c in self.pair):
                message = "Wake the monitors to adjust level and source."
            elif any(c.voicing != "Ext" for c in self.pair):
                message = (
                    "Volume and Dim require Ext on every monitor. Pure and UNR use the rear knobs."
                )
            elif any(c.level is None for c in self.pair):
                message = "Unsupported level data. Volume and Dim are disabled."
            elif (
                max(c.level for c in self.pair) - min(c.level for c in self.pair)
                > self.ceiling + 40
            ):
                message = "The current balance cannot fit under the chosen limit."
            elif self.dimmed:
                message = "Dimmed. Moving the fader cancels the saved restore level."
            elif result.confirmed:
                message = "Level verified  ·  " + "   /   ".join(
                    f"{db(ch.level)} dB" for ch in self.pair
                )
            elif len(self.pair) == 1:
                message = "Single monitor  ·  Level follows the verified Ext gain."
            elif not self.live:
                message = (
                    "Demo pair  ·  Explore the controls without sending anything to your monitors."
                )
            else:
                message = "Linked  ·  Level follows the louder channel and keeps the stereo offset."
            self.note.setText(message)
        self.paint_controls()
        if result.brightness and self.enabled and not self.pending:
            self.choose_brightness(result.brightness)
        if result.confirmed:
            for i in result.confirmed:
                self.monitors[i].flash()
            if self.beep and not self.loopback and result.action != "identify":
                QApplication.beep()
        self._finish_pending()

    def _finish_pending(self):
        pending, self.pending = self.pending, None
        if pending and pending[0] == "dialog":
            if not QApplication.activeModalWidget():
                pending[1]()
            return
        if pending == ("lock", None):
            if self.enabled:
                self.dispatch("lock")
            return
        if pending and self.enabled:
            action, value = pending
            if action == "step" and not self.fader.isEnabled():
                # A poll can reveal sleep or a voicing change during a gesture.
                # Do not replay the rest of that gesture after a later wake.
                return
            if action == "step" and abs(value) > 1:
                # Keep each distinct tick a separately verified half-step.
                step = 1 if value > 0 else -1
                self.pending = ("step", value - step)
                self.control("step", step)
            elif action != "step" or value:
                self.control(action, value)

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
        if self.connection_attempt:
            self.connection_attempt.cancel.set()
        if self.dialog:
            self.dialog.stop_scan()
        if getattr(self, "connection_checks", None) is not None:
            self.connection_checks.close()
        if getattr(self, "service_checks", None) is not None:
            self.service_checks.close()
        self.read_timer.stop()
        if self.read_token is not None:
            self.read_token.set()
            self.read_token = None
        self.fit_timer.stop()
        self.automation.stop()
        self.browser.reset()
        if self.dashboard:
            self.dashboard.close()
        if self.recorder_dialog:
            self.recorder_dialog.close()
        if self.lab:
            self.lab.stop()
        self.midi.close()
        if self.explorer:
            self.explorer.cancel.set()
        if self.device_info:
            self.device_info.cancel.set()
        if self.panel:
            self.panel.timer.stop()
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
        if getattr(sys, "frozen", False):
            import platform

            if sys.platform != "win32" or platform.machine().lower() not in ("arm64", "aarch64"):
                import rtmidi

                if not rtmidi.get_compiled_api():
                    return 3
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
            elif not getattr(window, "panel_checked", False):
                if not window.panel:
                    from .layoutui import LayoutDialog
                    from .panelui import PanelEditor

                    layout = LayoutDialog(window)
                    layout.stage("Left")
                    if layout.preview is None:
                        app.exit(1)
                        return
                    window.panel = PanelEditor(window, layout.preview)
                    layout.deleteLater()
                    window.panel.show()
                else:
                    if len(window.panel.reported) != 8 or window.panel.changes() != {"delay": 12}:
                        app.exit(1)
                        return
                    window.panel.reset()
                    # Exercise the bundled SQLite driver and UI using only
                    # the temporary Demo store, even on a configured machine.
                    from .historyui import HistoryDialog

                    history = HistoryDialog(window.panel)
                    history.capture()
                    if (
                        len(history.entries) != 1
                        or history.entries[0].values != window.panel.reported
                    ):
                        app.exit(1)
                        return
                    history.deleteLater()
                    window.panel.reject()
                    window.panel.deleteLater()
                    window.panel = None
                    window.panel_checked = True
                QTimer.singleShot(30, check)
            elif not getattr(window, "info_checked", False):
                if window.device_info is None:
                    from .deviceinfo import DeviceInfo

                    window.device_info = DeviceInfo(window)
                    window.device_info.start()
                else:
                    report = window.device_info.report
                    if (
                        report is None
                        or not report.simulated
                        or not report.fields.get("Firmware ID")
                    ):
                        app.exit(1)
                        return
                    window.device_info.deleteLater()
                    window.device_info = None
                    window.info_checked = True
                QTimer.singleShot(30, check)
            elif window.explorer is None:
                from .audioio import audio_api
                from .calibration import Calibration

                # Import the packaged audio backend without probing any devices.
                audio_api()
                lab = Calibration(window)
                # Ensure new packaged views and their offline dependencies are present.
                from cryptography import x509

                from .bassui import BassDialog
                from .diagnosticdiffui import DiagnosticComparison
                from .discoverylabui import DiscoveryLabDialog
                from .labui import LabDialog
                from .phonecert import qr_matrix
                from .presets import execute_preset
                from .presetui import PresetDialog
                from .rehearsalui import RehearsalDialog
                from .servicetestui import ServiceDialog
                from .surveyui import SurveyDialog
                from .virtualphoneui import VirtualPhoneDialog

                discovery = DiscoveryLabDialog(window)
                services = ServiceDialog(window)
                phone = VirtualPhoneDialog(window)
                comparison = DiagnosticComparison(window, demo=True)
                rehearsal = RehearsalDialog(window)
                if comparison.grid.rowCount() or rehearsal.events:
                    app.exit(1)
                    return
                if not discovery.trace.rowCount() or services.job or phone.trace.rowCount():
                    app.exit(1)
                    return
                for dialog in (discovery, services, phone, comparison, rehearsal):
                    dialog.deleteLater()
                bass = BassDialog(window)
                if bass.tabs.count() != 6:
                    raise RuntimeError("Bass Management tabs are missing.")
                bass.deleteLater()
                survey = SurveyDialog(window)
                if (
                    survey.tabs.count() != 6
                    or survey.tabs.widget(4).widget() is not survey.retakes
                    or survey.tabs.widget(5).widget() is not survey.area
                    or survey.phone.server
                    or survey.player.active
                    or not qr_matrix("https://127.0.0.1/")
                    or not x509.CertificateBuilder()
                ):
                    app.exit(1)
                    return
                survey.deleteLater()

                if not (lab.placement.map.plan and LabDialog and PresetDialog and execute_preset):
                    app.exit(1)
                    return
                lab.audio.begin()
                lab.audio.stream._tick()
                lab.tabs.setCurrentIndex(2)
                lab.studio.example()
                if not lab.studio.result or not lab.studio.result.filters:
                    app.exit(1)
                    return
                lab.accept()
                lab.deleteLater()
                window.explorer = Diagnostics(window)
                window.explorer.start()
                QTimer.singleShot(30, check)
            else:
                panel = window.explorer
                ok = panel.report and panel.report.simulated
                if panel.target.currentIndex() == 0 and ok and panel.sensors.rowCount() == 3:
                    panel.target.setCurrentIndex(2)
                    panel.start()
                    QTimer.singleShot(30, check)
                    return
                ok = (
                    ok
                    and panel.target.currentIndex() == 2
                    and panel.metrics[0].text() == "Sub8 PRO"
                    and panel.controls.rowCount() == 9
                    and not panel.report.firmware_check
                )
                app.exit(0 if ok else 1)

        QTimer.singleShot(30, check)
        QTimer.singleShot(15000, lambda: app.exit(2))
    return app.exec()
