"""Bounded, redacted view of completed controller actions. Does no network I/O."""

import json
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QPlainTextEdit, QVBoxLayout

from . import __version__
from .backplate import SPECS
from .dialogs import button, card, label, row
from .models import active_model
from .replay import ACTIONS, Recorder
from .timing import Sample, breakdown


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def duration_text(ms):
    if ms is None:
        return "—"
    return "<0.1 ms" if 0 < ms < 0.1 else f"{ms:.1f} ms"


class MonitorLog:
    def __init__(self):
        self.recorder = Recorder()
        self.threshold_ms = 250
        self.reset()

    def reset(self):
        self.recorder.stop("Connection changed. The last recording is still available.")
        self.started = stamp()
        self.start_ns = self.begin_ns = perf_counter_ns()
        self.recent = deque(maxlen=120)
        self.changes = deque(maxlen=100)
        self.completed = self.errors = self.timeouts = self.retries = 0
        self.last_read = None
        self.channels = []
        self.firmware = {}
        self.panel = {}
        self.target = None
        self.serials = ()
        self.stale = False

    def begin(self, action, value):
        self.begin_ns = perf_counter_ns()
        self.target = None
        if action.startswith("panel_"):
            self.target = value[0] if isinstance(value, tuple) and value else value

    def record(self, r):
        # Stop before formatting the wall clock. A Windows clock tick can span
        # several actions, so keep high-resolution samples until reporting.
        duration_ns = perf_counter_ns() - self.begin_ns
        # Never retain endpoint strings, exception text, user labels or raw device replies.
        self.retries = r.read_retries
        self.timeouts = r.timeouts
        if r.action in ("discover", "inspect"):
            return
        when = stamp()
        self.completed += 1
        action = r.action if r.action in ACTIONS else "other"
        self.recent.append(Sample(action, duration_ns, bool(r.error)))
        if r.error:
            self.errors += 1
            self.stale = True
            self.changes.append((when, action, "Failed · check connection"))
            self.recorder.capture(self, action, failed=True)
            if r.action == "device_info":
                self.firmware.clear()
            return
        if r.action == "device_info" and r.snapshot:
            report = r.snapshot
            if report.fields.get("Serial") in self.serials:
                i = self.serials.index(report.fields["Serial"])
                # Only include the decoded standard-length application ID and known states.
                code = report.fields.get("Firmware ID", "")
                match = report.firmware_check.get("comparison", "unknown")
                self.firmware[i] = {
                    "build": code
                    if isinstance(code, str) and re.fullmatch(r"0x[0-9a-fA-F]{8}", code)
                    else "Unavailable",
                    "package": match if match in ("match", "older", "newer") else "unknown",
                    "read": when,
                    "readable_controls": sum(
                        o.setting not in ("", "Unavailable", "Invalid setting")
                        for o in report.objects
                    ),
                    "readable_sensors": sum(
                        o.reading not in ("", "Unavailable", "Invalid reading")
                        for o in report.objects
                    ),
                    "temperatures": [
                        o.reading.partition(" (range ")[0]
                        for o in report.objects
                        if o.class_id == "1.1.2.5"
                        and re.fullmatch(r"[-+0-9.eE]+ °C", o.reading.partition(" (range ")[0])
                    ][:4],
                }
        if not r.channels:
            return
        self.stale = False
        self.last_read = when
        serials = tuple(c.serial for c in r.channels)
        if self.serials != serials:
            self.recorder.stop("Monitor identity changed.")
            self.firmware.clear()
            self.panel.clear()
            self.channels = []
        self.serials = serials
        for i, c in enumerate(r.channels):
            side = ("Left", "Right")[i] if len(r.channels) == 2 else "Monitor"
            model = active_model(c.model) or "Unknown"
            state = dict(
                side=side,
                model=model,
                voicing=c.voicing,
                input=c.input,
                trim_db=c.level / 2 if c.level is not None and c.voicing == "Ext" else None,
                mute=c.mute,
                sleep=c.sleep,
            )
            if i >= len(self.channels):
                self.channels.append(state)
                self.changes.append((when, action, side + " · " + model))
            else:
                diff = []
                for key, value in state.items():
                    if self.channels[i].get(key) == value:
                        continue
                    if key == "trim_db":
                        diff.append(
                            f"Trim {value:+.1f} dB" if value is not None else "Trim unavailable"
                        )
                    else:
                        display = ("on" if value else "off") if type(value) is bool else value
                        diff.append(f"{key.title()} {display}")
                if diff:
                    self.changes.append((when, action, side + " · " + ", ".join(diff)))
                self.channels[i] = state
            panel = r.panel if self.target == i else None
            if r.panels:
                panel = r.panels[i]
            if r.preset and action in ("preset_apply", "preset_read"):
                panel = r.preset.current.sides[i]
            if panel:
                values = {k: panel[k] for k in SPECS if k in panel}
                old = self.panel.get(i, {}).get("values", {})
                diff = [f"{k} {v}" for k, v in values.items() if v != old.get(k)]
                self.panel[i] = {"read": when, "values": values}
                if diff:
                    self.changes.append(
                        (when, action, side + " · " + (", ".join(diff) if old else "Panel read"))
                    )
        self.recorder.capture(self, action)

    def report(self, mode, sync):
        timing = breakdown(self.recent, self.threshold_ms)
        return dict(
            version=__version__,
            mode=mode,
            started=self.started,
            elapsed_s=(perf_counter_ns() - self.start_ns) // 1_000_000_000,
            last_verified=self.last_read,
            stale=self.stale,
            updates=sync,
            completed=self.completed,
            failed=self.errors,
            udp_timeouts=self.timeouts,
            identity_retries=self.retries,
            last_ms=timing["overall"]["last_ms"],
            median_ms=timing["overall"]["median_ms"],
            timing=timing,
            channels=[
                dict(c, firmware=self.firmware.get(i), panel=self.panel.get(i))
                for i, c in enumerate(self.channels)
            ],
            changes=list(self.changes),
        )


class Dashboard(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Session dashboard")
        self.resize(735, 585)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        self.mode = label("", "pill")
        self.timing_dialog = None
        self.timing_button = button("Timing…", self.open_timing, "chip")
        self.recorder_button = button("Record…", owner.open_recorder, "chip")
        layout.addLayout(
            row(
                label("Session dashboard", "heading"),
                self.mode,
                None,
                self.timing_button,
                self.recorder_button,
                button("Export JSON…", self.export, "primary"),
                button("Close", self.close),
            )
        )
        self.status = label("", wrap=True)
        layout.addWidget(self.status)
        self.tiles = []
        metrics = row()
        for title in ("ACTIONS", "MEDIAN", "FAILED", "TIMEOUTS", "RETRIES"):
            panel, box = card()
            box.addWidget(label(title, "kicker"))
            tile = label("—", "heading")
            self.tiles.append(tile)
            box.addWidget(tile)
            metrics.addWidget(panel, 1)
        layout.addLayout(metrics)
        self.readings = label("", "", wrap=True)
        layout.addWidget(self.readings)
        layout.addWidget(label("Recent changes   ·   newest first", "kicker"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet("background:#191f28; border:0; padding:8px;")
        layout.addWidget(self.log, 1)
        self.warning = label("", wrap=True)
        layout.addWidget(self.warning)
        self.notice = label(
            "Open Device & firmware info or Rear panel to populate optional readings. Exports exclude addresses and serials.",
            wrap=True,
        )
        layout.addWidget(self.notice)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)

    def open_timing(self):
        from .timingui import TimingDialog

        if self.timing_dialog is None:
            self.timing_dialog = TimingDialog(self)
        self.timing_dialog.show()
        self.timing_dialog.raise_()
        self.timing_dialog.activateWindow()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        if self.timing_dialog:
            self.timing_dialog.close()
        super().hideEvent(event)

    def snapshot(self):
        return self.owner.monitor_log.report(self.owner.badge.text(), self.owner.sync_text())

    def refresh(self):
        info = self.snapshot()
        timing = info["timing"]
        slow = timing["overall"]["slow"]
        self.recorder_button.setText(
            "Recording…" if self.owner.monitor_log.recorder.active else "Record…"
        )
        self.warning.setText(
            f"{slow} slow actions at or above {timing['threshold_ms']} ms. Open Timing for details."
            if slow
            else "Timing includes worker and verification time for up to 120 recent actions. No extra polling."
        )
        style = "color:#f6bf5d" if slow else ""
        if self.warning.styleSheet() != style:
            self.warning.setStyleSheet(style)
        self.mode.setText(info["mode"])
        when = info["last_verified"]
        warning = "STALE  ·  " if info["stale"] else ""
        self.status.setText(
            f"{warning}{info['updates']}   ·   {info['elapsed_s']} s elapsed   ·   Last verified: {when or 'Waiting'}"
        )
        for tile, k in zip(
            self.tiles, ("completed", "median_ms", "failed", "udp_timeouts", "identity_retries")
        ):
            value = info[k]
            tile.setText(duration_text(value) if k == "median_ms" else str(value))
        lines = []
        for c in info["channels"]:
            gain = c["trim_db"]
            state = "Sleep" if c["sleep"] else "Muted" if c["mute"] else "Awake"
            level = f"{gain:+.1f} dB" if gain is not None else "No Ext trim"
            mode = "A7V profile" if c["model"] == "A7V" else "Experimental profile"
            lines.append(
                f"{c['side']}   {c['model']}    ·    {state}    ·    {c['input']} / {c['voicing']}    ·    {level}    ·    {mode}"
            )
            fw = c["firmware"]
            if fw:
                lines.append(
                    f"Firmware   {fw['build']}   ·   Package {fw['package']}   ·   "
                    f"{fw['readable_controls']} control and {fw['readable_sensors']} sensor readings   ·   {fw['read'][11:19]}"
                )
                if fw["temperatures"]:
                    lines.append("Temperature readings   " + " / ".join(fw["temperatures"]))
                if fw["package"] == "older":
                    lines.append("Older than the reference. Check for an update in ADAM Control.")
            if c["panel"]:
                panel = c["panel"]
                lines.append(
                    "Panel "
                    + panel["read"][11:19]
                    + "   ·   "
                    + "    ".join(f"{k} {SPECS[k].display(v)}" for k, v in panel["values"].items())
                )
        self.readings.setText("\n".join(lines) or "No verified channels yet.")
        text = "\n".join(
            f"{ts[11:19]}    {action.replace('_', ' ')}    ·    {change}"
            for ts, action, change in reversed(info["changes"])
        )
        if self.log.toPlainText() != text:
            self.log.setPlainText(text)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export redacted session", "session.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(self.snapshot(), indent=2, ensure_ascii=False), encoding="utf-8"
                )
                self.notice.setText("Redacted session exported.")
            except OSError as e:
                self.notice.setText(str(e))
