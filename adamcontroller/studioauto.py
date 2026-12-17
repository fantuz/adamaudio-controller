"""Automation for one pinned Studio Demo target, independent of the desktop pair."""

from time import monotonic
from types import SimpleNamespace

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QVBoxLayout, QWidget

from .automation import Gateway, HttpServer
from .automationui import port_box
from .dialogs import button, card, label, row
from .homeassistant import home_assistant_yaml
from .midi import ACTIONS, DIALS, Bindings, _describe
from .midiprofiles import MappingEditor, example
from .osc import OscServer
from .reviewui import save_text


def studio_snapshot(target, pairs):
    """Per-side levels are defined only when all selected pairs agree."""
    models = {p.model for p in pairs}
    left = {p.left for p in pairs}
    right = {p.right for p in pairs}
    return dict(
        target_id=target,
        pair_count=len(pairs),
        mode="demo",
        connected=True,
        model=models.pop() if len(models) == 1 else "mixed",
        muted=all(p.muted for p in pairs),
        dimmed=all(p.dimmed for p in pairs),
        left_db=left.pop() / 2 if len(left) == 1 else None,
        right_db=right.pop() / 2 if len(right) == 1 else None,
    )


class StudioAutomation(QWidget):
    """Background servers only see snapshots. All edits run on the GUI thread."""

    changed = Signal()

    def __init__(self, studio, parent=None):
        super().__init__(parent)
        self.studio = studio
        self.target = self.binding = None
        self.profiles = {}
        self.gateway = self.http = self.osc = None
        self.timer = QTimer(self)
        self.timer.setInterval(75)
        self.timer.timeout.connect(self.tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        frame, box = card()
        self.badge = label("STOPPED", "pill")
        self.caption = label("Choose a target", "", wrap=True)
        box.addLayout(row(label("LOCAL ACCESS", "kicker"), self.caption, None, self.badge))
        self.port = port_box(8766)
        self.port.setAccessibleName("Studio HTTP port")
        self.enable_osc = QCheckBox("OSC")
        self.osc_port = port_box(9001)
        self.osc_port.setAccessibleName("Studio OSC port")
        self.enable_osc.toggled.connect(self.refresh)
        self.allow = QCheckBox("Allow Demo commands")
        self.toggle = button("Start", self.toggle_server, "primary")
        box.addLayout(
            row(
                label("HTTP"),
                self.port,
                self.enable_osc,
                self.osc_port,
                None,
                self.allow,
                self.toggle,
            )
        )
        self.address = label("", wrap=True)
        self.address.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.address)
        self.copy = button("Copy token", self.copy_token, "bar")
        self.export = button("Export Home Assistant…", self.export_yaml, "bar")
        box.addLayout(row(self.copy, self.export, None))
        layout.addWidget(frame)

        frame, box = card()
        self.mapping = button("Edit mappings…", self.edit_profile, "bar")
        self.message = QComboBox()
        self.message.setAccessibleName("Simulated MIDI message")
        self.message.currentIndexChanged.connect(self.refresh)
        self.audition = button("Apply in Demo", self.play_message)
        box.addLayout(row(label("SIMULATED MIDI", "kicker"), None, self.mapping))
        box.addLayout(row(self.message, self.audition))
        box.addWidget(
            label("Mappings stay with this target for this session. No MIDI input is opened.")
        )
        layout.addWidget(frame)
        self.notice = label("", "", wrap=True)
        self.notice.setMinimumHeight(34)
        layout.addWidget(self.notice)
        layout.addStretch()
        self.refresh()

    def _members(self, target):
        return tuple((p.id, p.model) for p in self.studio.targets(target))

    def set_target(self, target_id, label):
        try:
            members = self._members(target_id) if target_id else ()
        except ValueError:
            members = ()
        binding = (target_id, members) if members else None
        self.caption.setText(label if binding else "Choose a target")
        if binding == self.binding:
            return
        self.stop()
        self.target = target_id if binding else None
        self.binding = binding
        self.reload_messages()
        self.notice.setText("Select Start to share only this target." if binding else "")
        self.refresh()

    def _current(self):
        try:
            return self.binding and self.binding == (self.target, self._members(self.target))
        except ValueError:
            return False

    def refresh(self):
        running = self.gateway is not None
        self.port.setEnabled(not running)
        self.enable_osc.setEnabled(not running)
        self.osc_port.setEnabled(not running and self.enable_osc.isChecked())
        self.allow.setEnabled(not running)
        self.toggle.setEnabled(bool(self.target))
        self.toggle.setText("Stop" if running else "Start")
        self.copy.setEnabled(running)
        self.export.setEnabled(running)
        self.mapping.setEnabled(bool(self.target))
        self.message.setEnabled(bool(self.target))
        self.audition.setEnabled(bool(self.target and self.message.currentData()))
        self.badge.setText(
            "STOPPED" if not running else "DEMO CONTROL" if self.gateway.controls else "READ ONLY"
        )
        if running:
            address = f"http://127.0.0.1:{self.http.port}{self.gateway.http_base}/status"
            if self.osc:
                address += f"\nOSC   127.0.0.1:{self.osc.port}   {self.gateway.osc_base}/status"
        else:
            address = (
                "Loopback only. Switching targets stops both services and cancels queued actions."
            )
        self.address.setText(address)

    def toggle_server(self):
        if self.gateway:
            self.stop()
            return
        try:
            self.start(
                self.port.value(),
                self.osc_port.value() if self.enable_osc.isChecked() else None,
                self.allow.isChecked(),
            )
        except OSError:
            self.notice.setText("Could not open these ports. Choose unused ports and try again.")
        except (ValueError, RuntimeError) as exc:
            self.notice.setText(str(exc))

    def start(self, port, osc_port=None, controls=False):
        if self.gateway or not self._current():
            raise ValueError("Stop sharing and choose an available target.")
        gateway = Gateway(controls, target=self.target, members=self.binding[1])
        http = HttpServer(gateway, port).start()
        try:
            osc = OscServer(gateway, osc_port).start() if osc_port is not None else None
        except Exception:
            gateway.close()
            http.close()
            raise
        self.gateway, self.http, self.osc = gateway, http, osc
        self.tick()
        self.timer.start()
        self.refresh()
        self.notice.setText("Use this target’s token. Different trims on a side are unavailable.")

    def stop(self):
        self.timer.stop()
        if self.gateway:
            self.gateway.close()
            if self.osc:
                self.osc.close()
            self.http.close()
            self.gateway = self.http = self.osc = None
        self.allow.setChecked(False)
        self.notice.setText("Local access stopped.")
        self.refresh()

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)

    def tick(self):
        gateway = self.gateway
        if not gateway:
            return
        if not self._current():
            self.set_target(None, "")
            return
        modal = QApplication.activeModalWidget()
        ready = modal is None or modal is self.window()
        command = gateway.take()
        if command and ready:
            self.apply(*command)
        if self.gateway is gateway:
            data = studio_snapshot(self.target, self.studio.targets(self.target))
            gateway.publish(data, monotonic(), ready)

    def apply(self, action, value):
        try:
            self.studio.apply(self.target, action, value)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.notice.setText(f"Applied {action} to the selected Demo target.")
        self.changed.emit()

    def copy_token(self):
        if self.gateway:
            QApplication.clipboard().setText(self.gateway.token)
            self.notice.setText("Token copied. Clear the clipboard after configuring your client.")

    def export_yaml(self):
        if self.gateway:
            text = home_assistant_yaml(self.http.port, self.gateway.controls, target=self.target)
            save_text(self, f"adam_studio_{self.target}.yaml", text, self.notice)

    def edit_profile(self):
        binding = self.binding
        if not self._current():
            return
        # Reuse the offline editor, without a physical controller or persistent preferences.
        draft = SimpleNamespace(port=None, name="", offline_draft=self.profiles[binding])
        editor = MappingEditor(draft, self)
        if editor.exec() and binding == self.binding and self._current():
            self.profiles[binding] = draft.offline_draft
            self.reload_messages()
            self.notice.setText("Mappings updated for this Demo target.")
        editor.deleteLater()

    def reload_messages(self):
        self.message.clear()
        self.message.addItem("Choose a message…")
        if not self.binding:
            return
        keys = Bindings(self.profiles.setdefault(self.binding, example().save()))
        for action, key in keys.commands.items():
            if action == "sleep":
                continue  # Studio only supports trim, mute and Dim.
            values = DIALS[keys.dial] if action == "dial" else (127,)
            for value in values:
                message = (*key, value)
                result = Bindings(keys.save()).receive(message)
                title = f"{_describe(key)}   ·   {value}   →   {ACTIONS[result]}"
                self.message.addItem(title, message)
        self.refresh()

    def play_message(self):
        if not self._current() or not self.message.currentData():
            return
        result = Bindings(self.profiles[self.binding]).receive(self.message.currentData())
        pairs = self.studio.targets(self.target)
        if result in ("up", "down"):
            self.apply("step", 1 if result == "up" else -1)
        elif result == "mute":
            self.apply("mute", not all(p.muted for p in pairs))
        elif result == "dim":
            self.apply("dim", not all(p.dimmed for p in pairs))
