"""Local automation lifecycle. Only the GUI thread can consume simulated commands."""

from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QSpinBox,
    QVBoxLayout,
)

from .automation import Gateway, HttpServer, snapshot
from .autorulesui import RuleDialog
from .dialogs import button, card, label, row
from .homeassistant import home_assistant_dashboard, home_assistant_yaml
from .listenerror import listen_error
from .osc import OscServer
from .trustui import trust_button


class ListenerError(OSError):
    """Preserve the startup stage without exposing a raw OS error to the user."""

    def __init__(self, port, osc, cause):
        self.osc = osc
        self.message = listen_error("OSC" if osc else "HTTPS", port, cause)
        if osc:
            self.message += " HTTPS is off."
        super().__init__(cause.errno, self.message)


def start_listeners(gateway, port, osc_port):
    """Use exactly the requested ports. Either all selected services start or none do."""
    http = None
    try:
        http = HttpServer(gateway, port).start()
        osc = OscServer(gateway, osc_port).start() if osc_port is not None else None
        return http, osc
    except Exception as exc:
        gateway.close()
        if http is not None:
            http.close()
        if isinstance(exc, OSError):
            failed_osc = http is not None
            raise ListenerError(osc_port if failed_osc else port, failed_osc, exc) from exc
        raise


class ListenerStatus:
    """Keep the failed endpoint next to Start until an edit, a retry or a stop."""

    def __init__(self, panel, idle):
        self.badge, self.address = panel.badge, panel.address
        self.port, self.osc_port = panel.port, panel.osc_port
        self.idle = idle
        self.failure = ""
        self.port.valueChanged.connect(self.clear)
        self.osc_port.valueChanged.connect(self.clear)
        panel.enable_osc.toggled.connect(self.clear)

    def clear(self):
        if self.failure:
            self.failure = ""
            self.refresh()

    def failed(self, error):
        self.failure = error.message
        self.refresh()
        field = self.osc_port if error.osc else self.port
        field.setFocus()
        field.selectAll()

    def refresh(self, gateway=None, http=None, osc=None):
        if gateway:
            self.failure = ""
            badge = "DEMO CONTROL" if gateway.controls else "READ ONLY"
            address = f"https://127.0.0.1:{http.port}{gateway.http_base}/status"
            if osc:
                address += f"\nOSC   127.0.0.1:{osc.port}   {gateway.osc_base}/status"
        else:
            badge = "NOT STARTED" if self.failure else "STOPPED"
            address = self.failure or self.idle
        self.badge.setText(badge)
        self.address.setText(address)
        style = "color:#ff97a1;" if self.failure else ""
        for widget in (self.badge, self.address):
            if widget.styleSheet() != style:
                widget.setStyleSheet(style)


class Automation(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.dialog = self.http = self.osc = self.gateway = self.rules = None
        self.read_at = None
        self.timer = QTimer(self)
        self.timer.setInterval(75)
        self.timer.timeout.connect(self.tick)

    def show(self):
        if not self.dialog:
            self.dialog = AutomationDialog(self)
        self.dialog.refresh()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def start(self, port, osc_port=None, controls=False):
        if self.gateway:
            raise RuntimeError("Stop the current service first.")
        if controls and (self.window.live or not self.window.pair):
            raise ValueError("Commands require a Demo pair.")
        if self.rules:
            self.rules.close()
        gateway = Gateway(controls)
        http, osc = start_listeners(gateway, port, osc_port)
        self.gateway, self.http, self.osc = gateway, http, osc
        self.window.automation_action.setText("Local automation…  ·  Running")
        self.publish()
        self.timer.start()
        if self.dialog:
            self.dialog.refresh()

    def stop(self):
        self.timer.stop()
        if self.rules:
            self.rules.close()
        if self.gateway:
            self.gateway.close()
            if self.osc:
                self.osc.close()
            self.http.close()
            self.gateway = self.http = self.osc = None
            self.window.automation_action.setText("Local automation…")
        if self.dialog:
            self.dialog.status.clear()
            self.dialog.allow.setChecked(False)
            self.dialog.refresh()

    def changing_target(self):
        self.stop()
        self.read_at = None
        if self.dialog:
            self.dialog.close()

    def observed(self, result):
        if result.channels and not result.error:
            self.read_at = monotonic()
        elif result.error and result.action not in ("inspect", "discover"):
            self.read_at = None
        if self.gateway:
            self.publish()
        if self.rules and self.rules.isVisible():
            self.rules.observed(result)

    def show_rules(self):
        if not self.rules:
            self.rules = RuleDialog(self)
        self.rules.refresh()
        self.rules.show()
        self.rules.raise_()
        self.rules.activateWindow()

    def ready(self):
        return bool(self.gateway and self.gateway.controls and self.demo_ready())

    def demo_ready(self):
        w = self.window
        return bool(
            w.demo_enabled
            and not w.live
            and not w.addresses
            and not w.loopback
            and w.enabled
            and not w.busy
            and not w.pending
            and not w.closing
            and not w.locked
            and not w.recovery
            and not w.monitor_log.stale
            and not (w.panel or w.explorer or w.presets or w.device_info or w.layout_open)
            and not QApplication.activeModalWidget()
            and not w.fader.isSliderDown()
            and w.pair
            and len(w.pair) == 2
            and not any(ch.sleep for ch in w.pair)
        )

    def publish(self):
        w = self.window
        if self.read_at is None or w.monitor_log.stale or not w.pair or w.closing:
            self.gateway.publish(None, 0)
            return
        data = snapshot(w.pair, w.live, w.dimmed, w.sides)
        # A simulated pair lives in this process. A real pair ages from the latest
        # worker result even while a dialog prevents polling.
        self.gateway.publish(data, self.read_at if w.live else monotonic(), self.ready())

    def tick(self):
        if not self.gateway:
            return
        # Take before refreshing freshness. A suspended GUI must drop queued events.
        command = self.gateway.take()
        if command and self.ready():
            w = self.window
            action, value = command
            if action == "step":
                if (w.up if value > 0 else w.down).isEnabled():
                    w.control("step", value)
            elif action == "mute" and w.mute.isEnabled():
                w.control("set_mute", value)
            elif action == "dim" and value != w.dimmed and w.dim.isEnabled():
                w.control("set_dim", value)
        self.publish()


def port_box(value):
    box = QSpinBox()
    box.setRange(1024, 65535)
    box.setValue(value)
    box.setMinimumWidth(100)
    box.setStyleSheet(
        "QSpinBox {background:#262d37; color:#edf2f9; padding:6px; "
        "border:1px solid #39424f; border-radius:5px;}"
        "QSpinBox:focus {border-color:#6be6bc;}"
        "QSpinBox QLineEdit {background:transparent;}"
    )
    return box


class AutomationDialog(QDialog):
    def __init__(self, service):
        super().__init__(service.window)
        self.service = service
        self.setWindowTitle("Local automation")
        self.resize(590, 510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.badge = label("STOPPED", "pill")
        layout.addLayout(row(label("Local automation", "heading"), None, self.badge))
        layout.addWidget(
            label(
                "The /v1/status HTTPS API requires a bearer token. For web controls in Demo, "
                "choose Tools → Browser remote.",
                wrap=True,
            )
        )
        frame, box = card()
        self.port = port_box(8765)
        self.port.setAccessibleName("HTTPS port")
        self.enable_osc = QCheckBox("Enable OSC")
        self.osc_port = port_box(9000)
        self.osc_port.setAccessibleName("OSC port")
        self.enable_osc.toggled.connect(self.refresh)
        box.addLayout(row(label("HTTPS port", ""), self.port, None, self.enable_osc, self.osc_port))
        self.allow = QCheckBox("Allow Demo commands")
        self.start = button("Start", self.toggle, "primary")
        box.addLayout(row(self.allow, None, self.start))
        self.address = label("", wrap=True)
        self.status = ListenerStatus(self, "On this computer only  ·  127.0.0.1")
        box.addWidget(self.address)
        layout.addWidget(frame)
        frame, box = card()
        box.addWidget(label("CLIENT ACCESS", "kicker"))
        self.copy = button("Copy token", self.copy_token, "bar")
        self.export = button("Export Home Assistant…", self.export_yaml, "bar")
        self.dashboard = button("Export dashboard…", self.export_dashboard, "bar")
        self.dashboard.setToolTip("Read-only Home Assistant dashboard for the desktop package")
        self.trust = trust_button(self, lambda: service.http.context)
        box.addLayout(row(self.copy, self.trust, self.export, self.dashboard, None))
        box.addWidget(
            label(
                "Keep the token private. Store it in Home Assistant’s secrets.yaml. "
                "Each start generates a new token by default.",
                wrap=True,
            )
        )
        layout.addWidget(frame)
        self.rules = button("Demo rules…", service.show_rules, "bar")
        layout.addLayout(
            row(self.rules, label("Try local level thresholds without starting a server."), None)
        )
        self.message = label("", wrap=True)
        self.message.setMinimumHeight(34)
        layout.addWidget(self.message)
        layout.addLayout(
            row(
                label("Use Stop to end access. Done closes this window."),
                None,
                button("Done", self.close),
            )
        )
        self.refresh()

    def refresh(self):
        s = self.service
        running = s.gateway is not None
        self.start.setText("Stop" if running else "Start")
        self.port.setEnabled(not running)
        self.enable_osc.setEnabled(not running)
        self.osc_port.setEnabled(not running and self.enable_osc.isChecked())
        self.allow.setEnabled(not running and not s.window.live and bool(s.window.pair))
        self.trust.setEnabled(running)
        self.copy.setEnabled(running)
        self.export.setEnabled(running)
        self.dashboard.setEnabled(running)
        self.rules.setEnabled(
            bool(
                s.window.demo_enabled
                and not s.window.live
                and not s.window.addresses
                and s.window.pair
            )
        )
        self.status.refresh(s.gateway, s.http, s.osc)
        self.message.setText(
            "Commands are limited to linked half-steps, mute and Dim in Demo."
            if running and s.gateway.controls
            else "Read the current state with a bearer token."
            if running
            else "Live status is read-only. Changing monitors stops both services."
        )

    def toggle(self):
        if self.service.gateway:
            self.service.stop()
            return
        self.status.clear()
        try:
            self.service.start(
                self.port.value(),
                self.osc_port.value() if self.enable_osc.isChecked() else None,
                self.allow.isChecked(),
            )
        except ListenerError as exc:
            self.status.failed(exc)
        except (ValueError, RuntimeError) as exc:
            self.message.setText(str(exc))

    def copy_token(self):
        if self.service.gateway:
            QApplication.clipboard().setText(self.service.gateway.token)
            self.message.setText("Token copied. Clear the clipboard after configuring your client.")

    def export_yaml(self):
        s = self.service
        if not s.gateway:
            return
        self._save_yaml(
            "package",
            "adam_controller.yaml",
            home_assistant_yaml(s.http.port, s.gateway.controls),
            "Package saved. Set adam_controller_authorization in secrets.yaml.",
        )

    def export_dashboard(self):
        if self.service.gateway:
            self._save_yaml(
                "dashboard",
                "adam_dashboard.yaml",
                home_assistant_dashboard(),
                "Read-only dashboard saved. Check entity IDs against your desktop package.",
            )

    def _save_yaml(self, kind, filename, text, message):
        gateway = self.service.gateway
        path, _ = QFileDialog.getSaveFileName(
            self,
            f"Export Home Assistant {kind}",
            filename,
            "YAML (*.yaml)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        if self.service.gateway is not gateway:
            self.message.setText("Session changed. Start a fresh export.")
            return
        try:
            with Path(path).open("x", encoding="utf-8") as output:
                output.write(text)
            self.message.setText(message)
        except FileExistsError:
            self.message.setText("File already exists. Choose a new name.")
        except OSError:
            self.message.setText(f"Could not save the {kind}. Choose a writable folder.")
