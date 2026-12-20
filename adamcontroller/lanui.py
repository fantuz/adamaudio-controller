"""Private adapter selection and anonymous, read-only link observations."""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QPlainTextEdit, QVBoxLayout

from .dialogs import button, label, row
from .discovery import adapters, describe_scan
from .selectorwindow import ChoiceButton


def describe_link(report):
    if not report:
        return "No direct connection attempted."
    lines = [f"{report['kind']} · {report['outcome']}"]
    for check in report["checks"]:
        lines.append(
            f"{check['attempt']}   {check['side']} · {check['stage']}  "
            f"{check['status']}   {check['ms']:.3f} ms"
        )
    return "\n".join(lines)


class AdapterChoice(ChoiceButton):
    """Keep long system names out of the fixed-width selection heading."""

    def __init__(self):
        super().__init__(
            "IPv4",
            "Choose a local address for discovery. The system routes direct connections.",
            "Select",
        )
        self.names = {"": "Automatic adapter selection"}
        self.addItem("Automatic", "")

    def caption(self, widget, index):
        if 0 <= index < len(self.choices):
            name = self.names[self.choices[index][1]]
            widget.setToolTip(name)
            widget.setAccessibleName(name)
            widget.setText(widget.fontMetrics().elidedText(name, Qt.ElideMiddle, 330))

    def choose(self):
        super().choose()
        if self.dialog:
            picker = self.dialog
            selected = label("", wrap=True)
            picker.layout().insertWidget(2, selected)
            self.caption(selected, self.currentIndex())
            picker.options.currentRowChanged.connect(lambda i: self.caption(selected, i))
            # The chooser sized its list before the adapter caption was added.
            # Preserve whole rows when that caption changes the available height.
            picker.options.setMinimumHeight(
                picker.options.sizeHintForRow(0) * min(6, picker.options.count())
                + 2 * picker.options.frameWidth()
            )


class LanDetails(QDialog):
    def __init__(self, setup):
        super().__init__(setup)
        controller = setup.owner
        self.setWindowTitle("LAN details")
        self.resize(550, 490)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Search adapter", "heading"))
        self.adapter = AdapterChoice()
        warning = ""
        try:
            for ip, name in adapters():
                self.adapter.names[ip] = name
                self.adapter.addItem(ip, ip)
                if controller.scan_interface == ip:
                    self.adapter.setCurrentIndex(len(self.adapter.choices) - 1)
        except (OSError, ValueError, RuntimeError):
            warning = "Cannot list adapters. "
        if controller.scan_interface and not self.adapter.currentData():
            warning += "Saved selection unavailable. Apply to use Automatic. "
        layout.addWidget(self.adapter)
        self.adapter_name = label("", wrap=True)
        layout.addWidget(self.adapter_name)
        self.adapter.caption(self.adapter_name, self.adapter.currentIndex())
        self.adapter.currentIndexChanged.connect(
            lambda i: self.adapter.caption(self.adapter_name, i)
        )
        layout.addWidget(
            label(
                warning + "Windows profiles and rules are hints for this app. "
                "A missing reply cannot establish a firewall block.",
                wrap=True,
            )
        )
        self.report = {
            "search": controller.last_scan,
            "connection": controller.last_connection,
        }
        summary = QPlainTextEdit()
        summary.setStyleSheet("""
            QPlainTextEdit { background:#171d26; color:#eef4ff; border:1px solid #475468;
                padding:6px; border-radius:6px; selection-background-color:#286d91; }
            QPlainTextEdit:focus { border-color:#a5d9ff; }
        """)
        summary.setReadOnly(True)
        summary.setAccessibleName("Last search and last direct connection")
        summary.setPlainText(
            "LAST SEARCH\n"
            + describe_scan(controller.last_scan)
            + "\n\nLAST DIRECT CONNECTION\n"
            + describe_link(controller.last_connection)
        )
        layout.addWidget(summary, 1)
        self.recover = QCheckBox("Reconnect once")
        self.recover.setEnabled(
            bool(
                controller.verified_link
                and controller.pair
                and not controller.enabled
                and not controller.recovery
                and controller.live
            )
        )
        self.recover.setChecked(bool(controller.reconnect_once) and self.recover.isEnabled())
        self.recover.setToolTip(
            "Current verified connection only. Wait 5 seconds, then 15 seconds if needed. "
            "Changing targets, enabling control or an error disarms the option."
        )
        layout.addWidget(self.recover)
        self.hint = label(
            "Automatic recovery applies to one read-only poll timeout. "
            "Reports omit names, addresses and serials.",
            wrap=True,
        )
        layout.addWidget(self.hint)
        save = button("Save report…", self.save)
        save.setEnabled(any(self.report.values()))
        layout.addLayout(
            row(save, None, button("Cancel", self.reject), button("Apply", self.accept, "primary"))
        )

    def save(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Save LAN report", "lan-report.json", "JSON (*.json)"
        )
        if not name:
            return
        try:
            with Path(name).open("x", encoding="utf-8") as f:
                json.dump(self.report, f, indent=2)
                f.write("\n")
        except FileExistsError:
            self.hint.setText("Choose a new file. Existing reports are protected.")
        except OSError:
            self.hint.setText("Could not save the report. Try another folder.")
        else:
            self.hint.setText("LAN report saved.")


class ReconnectProgress(QDialog):
    def __init__(self, owner, attempt):
        super().__init__(owner)
        self.attempt = attempt
        self.setWindowTitle("Reconnect read-only")
        layout = QVBoxLayout(self)
        self.status = label(attempt.progress, "", wrap=True)
        layout.addWidget(self.status)
        layout.addWidget(
            label(
                "Up to three attempts. Controls stay locked. No changes will be replayed.",
                wrap=True,
            )
        )
        self.stop = button("Cancel", self.reject)
        layout.addLayout(row(None, self.stop))
        self.resize(420, 170)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)

    def refresh(self):
        if self.status.text() != self.attempt.progress:
            self.status.setText(self.attempt.progress)

    def reject(self):
        self.timer.stop()
        self.attempt.cancel.set()
        self.status.setText("Cancelling after the active read…")
        self.stop.setEnabled(False)
