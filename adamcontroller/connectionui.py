"""Local, read-only integration diagnostics. Never expose a link or credential in reports."""

import json
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .automation import snapshot
from .dialogs import button, label, row
from .phoneui import PhoneTab
from .reviewui import fit_dialog
from .servicetestui import show_services

_STYLE = """
QTabWidget::pane { border:0; margin-top:6px; }
QTabBar::tab { background:#1b2029; color:#bac7d7; padding:9px 14px;
    border-bottom:2px solid #35404f; }
QTabBar::tab:selected { color:#6be6bc; border-color:#6be6bc; }
QTabBar::tab:focus { color:#ffffff; }
PhoneTab > QSpinBox, QWidget#connectionFiles > QLineEdit {
    background:#1b2029; color:#edf2f9; border:1px solid #536677;
    border-radius:5px; padding:5px 7px;
}
PhoneTab > QSpinBox:focus, QWidget#connectionFiles > QLineEdit:focus { border-color:#a5d9ff; }
PhoneTab > QSpinBox, PhoneTab > QComboBox, QWidget#connectionFiles > QLineEdit {
    placeholder-text-color:#afbed1; selection-color:#ffffff; selection-background-color:#286d91;
}
PhoneTab > QSpinBox QLineEdit { background:transparent; }
PhoneTab > QPushButton:disabled, QWidget#connectionFiles > QPushButton:disabled { color:#a8b5c6; }
"""


def connection_status(owner, server=None):
    """Inspect the in-process status shared by HTTPS/OSC. Do not start or probe services."""
    auto = owner.automation
    gateway = auto.gateway
    remote = owner.browser.remote
    browser = "Stopped · Demo only"
    if remote and not remote.closed:
        clients = remote.clients()
        browser = " · ".join(
            f"{sum(c['permission'] == permission for c in clients)} {name}"
            for permission, name in (
                ("pending", "pending"),
                ("view", "viewing"),
                ("control", "controlling"),
            )
        )
    status = "Stopped"
    if gateway:
        code, data = gateway.feedback_status(gateway.token)
        if code != 200 or owner.monitor_log.stale or not owner.pair:
            status = "No current reading · wait for a successful refresh"
        else:
            current = snapshot(owner.pair, owner.live, owner.dimmed, owner.sides)
            if owner.live and (gateway.controls or data.get("controls")):
                status = "Unexpected permissions · stop automation"
            elif any(data.get(k) != v or k not in data for k, v in current.items()):
                status = "Readings differ · refresh before relying on them"
            else:
                mode = "Live" if owner.live else "Demo"
                status = f"{mode} matches · " + (
                    "Demo controls enabled" if data["controls"] else "read only"
                )
    steps = server.connection_steps() if server else {}
    progress = "Stopped"
    if server:
        complete = [
            name
            for path, name in (("/", "Page"), ("/pair", "Pair"), ("/task", "Selection"))
            if path in steps
        ]
        progress = " → ".join(complete) or "Listening · no completed requests yet"
        if "/task" in steps:
            if "/display" in steps:
                ms = max(0, steps["/display"] - steps["/task"]) * 1000
                state = (
                    "Previous display (over 1 min ago)"
                    if monotonic() >= steps["/display"] + 60
                    else "Display confirmed"
                )
                progress += f" → {state} ({ms:.0f} ms including rendering)"
            else:
                progress += " → Display unconfirmed"
        if all(key in steps for key in ("/", "/pair", "/task")):
            end = steps.get("/display", steps["/task"])
            progress += f" · {max(0, end - steps['/']):.1f} s including user interaction"
    return {
        "Controller status": status,
        "HTTPS on this PC": "Listening" if auto.http else "Stopped",
        "OSC on this PC": "Listening" if auto.osc else "Stopped",
        "Home Assistant": "Local status available · deployment unverified"
        if auto.http and " matches" in status
        else "Needs a fresh HTTPS status",
        "MIDI input": "Attached · mapping unverified"
        if owner.midi.port is not None
        else "Disconnected",
        "Browser remote": browser,
        "Phone check": progress,
    }


def export_status(path, status):
    """Create only. Never save the full widget state, address, QR or server object."""
    payload = dict(
        format="adamcontroller-connections",
        schema=1,
        version=__version__,
        utc=datetime.now(timezone.utc).isoformat(),
        checks=status,
    )
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


class ConnectionDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Connection checks  ·  ADAM Controller")
        self.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Connection checks", "heading"))
        layout.addWidget(
            label(
                "Only the Phone tab can start a listener here. Closing this window stops that test.",
                wrap=True,
            )
        )
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        status = QWidget()
        grid = QFormLayout(status)
        grid.setRowWrapPolicy(QFormLayout.WrapLongRows)
        grid.setVerticalSpacing(16)
        self.values = {}
        self.phone = PhoneTab(self, check_only=True)
        self.phone.files.setObjectName("connectionFiles")
        self.tabs.setStyleSheet(_STYLE)
        for title in connection_status(owner):
            value = label("", wrap=True)
            value.setAccessibleName(title)
            self.values[title] = value
            grid.addRow(label(title), value)
        grid.addRow(
            label(
                "Status compares the controller with the reading shared by HTTPS and OSC. Test external clients separately. Manage listeners, browser permissions and MIDI in Tools → Automation.",
                wrap=True,
            )
        )
        grid.addRow(button("Services && Security…", lambda: show_services(self.owner), "bar"))
        for name, widget in (("Services", status), ("Phone · no audio", self.phone)):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(widget)
            # setWidget enables the system background, obscuring the dark dialog.
            area.setFrameShape(QScrollArea.NoFrame)
            area.viewport().setAutoFillBackground(False)
            widget.setAutoFillBackground(False)
            self.tabs.addTab(area, name)
        self.feedback = label("", wrap=True)
        layout.addLayout(
            row(
                button("Save report…", self.save), self.feedback, None, button("Close", self.reject)
            )
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(800)
        self.finished.connect(self.stop)
        self.refresh()
        fit_dialog(self, 840, 640)

    def stop(self):
        self.timer.stop()
        self.phone.stop()

    def refresh(self):
        data = connection_status(self.owner, self.phone.server)
        for title, value in data.items():
            if self.values[title].text() != value:
                self.values[title].setText(value)
        return data

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "New connection report", "connections.json", "JSON (*.json)"
        )
        if path:
            try:
                export_status(path, self.refresh())
            except (ValueError, OSError):
                self.feedback.setText("Choose a new file in a writable folder.")
            else:
                self.feedback.setText("Saved without identifiers or private links.")


def show_connections(owner):
    dialog = getattr(owner, "connection_checks", None)
    if dialog is None:
        dialog = ConnectionDialog(owner)
        owner.connection_checks = dialog
        dialog.finished.connect(lambda: setattr(owner, "connection_checks", None))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
