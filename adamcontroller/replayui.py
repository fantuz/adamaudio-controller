"""Record verified activity or play it on disposable, read-only loopback peers."""

from contextlib import ExitStack

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QSlider,
    QVBoxLayout,
)

from .backplate import SPECS
from .dialogs import button, card, label, row
from .lab import LabServer, display
from .replay import load_recording, save_recording, validate
from .selectorwindow import ChoiceButton


def describe(values):
    items = [display("voicing", values["voicing"]), display("input", values["input"])]
    if "level" in values:
        items.append(display("level", values["level"]))
    items.extend(
        ("Muted" if values["mute"] == 5 else "Unmuted", "Asleep" if values["sleep"] else "Awake")
    )
    panel = [f"{s.label} {s.display(values[k])}" for k, s in SPECS.items() if k in values]
    return "   ·   ".join(items) + ("\n" + "   ·   ".join(panel) if panel else "")


class ReplayDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.log = owner.monitor_log
        self.rec = self.log.recorder
        self.stack = ExitStack()
        self.peers = []
        self.dirty = False
        self.index = 0
        self.setWindowTitle("Record and replay")
        self.resize(745, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.badge = label("IDLE", "pill")
        layout.addLayout(row(label("Record and replay", "heading"), None, self.badge))
        layout.addWidget(
            label(
                "Record verified settings and action names. Recordings omit addresses, serial numbers, audio and raw replies. A new connection stops recording.",
                wrap=True,
            )
        )
        self.record = button("Start recording", self.toggle_record, "primary")
        self.save = button("Save…", self.save_file)
        self.load = button("Open…", self.open_file)
        self.count = label("")
        layout.addLayout(row(self.record, self.save, self.load, None, self.count))
        panel, box = card()
        self.title = label("", "heading")
        box.addWidget(self.title)
        self.timeline = QSlider(Qt.Horizontal)
        self.timeline.setMinimumHeight(30)
        self.timeline.setAccessibleName("Recorded frame")
        self.timeline.valueChanged.connect(self.seek)
        box.addWidget(self.timeline)
        self.readouts = []
        for _ in range(2):
            text = label("", "", wrap=True)
            text.setMinimumHeight(36)
            self.readouts.append(text)
            box.addWidget(text)
        layout.addWidget(panel, 1)
        self.speed = ChoiceButton(
            "Playback speed",
            "Choose how quickly the virtual monitors replay the recorded steps.",
            "Set speed",
        )
        self.speed.setMinimumWidth(78)
        for speed in (0.5, 1, 2, 4):
            self.speed.addItem(f"{speed}×", speed)
        self.speed.setCurrentIndex(1)
        self.back = button("Previous", lambda: self.seek(self.index - 1))
        self.next = button("Next", lambda: self.seek(self.index + 1))
        self.play = button("Play in lab", self.toggle_play, "primary")
        self.stop = button("Stop lab replay", self.stop_replay)
        playback = row(
            self.back, self.next, None, label("Speed", ""), self.speed, None, self.play, self.stop
        )
        playback.setSpacing(12)
        layout.addLayout(playback)
        self.addresses = QLineEdit()
        self.addresses.setReadOnly(True)
        self.addresses.setAccessibleName("Read-only replay peers")
        self.addresses.setStyleSheet("background:#1b2029; padding:6px; border:0;")
        layout.addWidget(self.addresses)
        layout.addWidget(
            label(
                "Play starts separate read-only monitors on 127.0.0.1. Pause to inspect an address in Explorer. Failures hold the previous state. No commands are sent to your speakers.",
                wrap=True,
            )
        )
        self.note = label("", wrap=True)
        layout.addLayout(row(self.note, None, button("Close", self.reject)))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(250)
        self.refresh_timer.timeout.connect(self.tick)
        self.observed = None
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_timer.start()
        self.refresh()

    def hideEvent(self, event):
        self.refresh_timer.stop()
        self.rec.stop()
        self.stop_replay()
        super().hideEvent(event)

    def tick(self):
        if self.rec.active:
            self.rec.check_time()
        if (self.rec.active, self.length) != self.observed:
            self.refresh()

    @property
    def length(self):
        return len(self.rec.data["frames"]) if self.rec.data else 0

    def discard_ok(self):
        return (
            not self.dirty
            or QMessageBox.question(
                self,
                "Replace recording?",
                "Replace this unsaved recording?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        )

    def toggle_record(self):
        if self.rec.active:
            self.rec.stop()
        elif self.discard_ok():
            try:
                self.rec.start(self.log)
            except (ValueError, KeyError):
                self.note.setText("Wait for verified monitor readings before recording.")
                return
            self.dirty = True
            self.index = 0
            self.note.clear()
        self.refresh()

    def save_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save recording", "recording.json", "Recording (*.json)"
        )
        if path:
            try:
                save_recording(path, self.rec.data)
                self.dirty = False
                self.note.setText("Recording saved.")
            except (OSError, ValueError):
                self.note.setText("Could not save recording. Check the destination.")

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open recording", "", "Recording (*.json)")
        if not path:
            return
        try:
            data = load_recording(path)
        except (OSError, ValueError):
            self.note.setText("Cannot read this recording. The current take is unchanged.")
            return
        if self.discard_ok():
            self.rec.data = data
            self.rec.reason = ""
            self.index = 0
            self.dirty = False
            self.note.setText("Preview only. Choose Play in lab to start virtual monitors.")
            self.refresh()

    def toggle_play(self):
        if not getattr(self.parent(), "demo_enabled", True):
            self.note.setText("Enable Demo in Settings to play recordings in the lab.")
            return
        if self.timer.isActive():
            self.timer.stop()
        else:
            if not self.peers:
                try:
                    data = validate(self.rec.data)
                    states = data["frames"][self.index]["values"]
                    for model, values in zip(data["models"], states):
                        self.peers.append(
                            self.stack.enter_context(LabServer(model, replay_values=values))
                        )
                except (OSError, ValueError):
                    self.stop_replay()
                    self.note.setText("Could not start read-only lab monitors.")
                    return
                self.addresses.setText("     ".join(p.address for p in self.peers))
            if self.index == self.length - 1:
                self.index = 0
            self.note.setText("Lab only. Stop replay to release the ports.")
            self.schedule()
        self.refresh()

    def stop_replay(self):
        self.timer.stop()
        self.stack.close()
        self.peers.clear()
        self.addresses.clear()
        self.note.clear()
        self.refresh()

    def seek(self, index):
        self.timer.stop()
        self.index = max(0, min(index, self.length - 1))
        self.refresh()

    def schedule(self):
        if self.index + 1 < self.length:
            frames = self.rec.data["frames"]
            gap = frames[self.index + 1]["ms"] - frames[self.index]["ms"]
            self.timer.start(max(1, round(gap / self.speed.currentData())))

    def advance(self):
        self.index += 1
        self.schedule()
        self.refresh()

    def refresh(self):
        active, n = self.rec.active, self.length
        playing = self.timer.isActive()
        if active or (self.observed and self.observed[0]):
            self.index = max(0, n - 1)
            if not active:
                self.note.setText(self.rec.reason)
        self.observed = (active, n)
        self.record.setEnabled(not self.peers)
        self.record.setText("Stop recording" if active else "Start recording")
        self.save.setEnabled(bool(n and not active and not self.peers))
        self.load.setEnabled(not active and not self.peers)
        demo = getattr(self.parent(), "demo_enabled", True)
        self.play.setEnabled(bool(demo and n and not active))
        self.play.setToolTip("" if demo else "Enable Demo in Settings for lab playback.")
        self.play.setText(
            "Pause"
            if playing
            else "Play again"
            if self.peers and self.index == n - 1
            else "Resume"
            if self.peers
            else "Play in lab"
        )
        self.stop.setEnabled(bool(self.peers))
        self.speed.setEnabled(demo and not playing and not active)
        self.back.setEnabled(not active and self.index > 0)
        self.next.setEnabled(not active and self.index + 1 < n)
        self.addresses.setVisible(bool(self.peers))
        self.badge.setText(
            "RECORDING"
            if active
            else "LAB PLAYING"
            if playing
            else "LAB READY"
            if self.peers
            else "PREVIEW"
            if n
            else "IDLE"
        )
        self.timeline.setEnabled(not active and n > 1)
        with QSignalBlocker(self.timeline):
            self.timeline.setRange(0, max(0, n - 1))
            self.timeline.setValue(self.index)
        self.count.setText(f"{self.index + 1} / {n} frames" if n else "Up to 600 frames or 30 min")
        if not n:
            self.title.setText("No recording yet")
            self.readouts[0].setText("Start recording, try a few controls, then stop recording.")
            self.readouts[1].setText("You can also open a saved recording to preview it here.")
            return
        frame = self.rec.data["frames"][self.index]
        status = "    ·    Failed, holding last state" if frame["failed"] else ""
        self.title.setText(
            f"{frame['ms'] / 1000:.3f} s    ·    {frame['action'].replace('_', ' ').capitalize()}{status}"
        )
        models = self.rec.data["models"]
        self.readouts[1].setVisible(len(models) == 2)
        for i, (model, values) in enumerate(zip(models, frame["values"])):
            if self.peers:
                self.peers[i].load_frame(values)
            side = ("Left", "Right")[i] if len(models) == 2 else "Monitor"
            self.readouts[i].setText(f"{side}   {model}    ·    " + describe(values))
