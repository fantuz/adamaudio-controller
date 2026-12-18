"""Local, preview-only REW traces and survey offsets for the bass planner."""

from collections import Counter
from html import escape
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QVBoxLayout, QWidget

from . import bass, survey
from .alignment import BAND
from .dialogs import button, label, row
from .response import alignment_pressure, load_curves


class _Signals(QObject):
    done = Signal(object, object, str)


class _ReadTrace(QRunnable):
    """Parse the bounded REW text off the UI thread, including validation."""

    def __init__(self, path, index):
        super().__init__()
        self.signals = _Signals()
        self.path = path
        self.index = index

    def run(self):
        try:
            if str(self.path).replace("\\", "/").startswith("//") or ":" in Path(self.path).name:
                raise ValueError("Choose a local REW file.")
            curves = load_curves(self.path)
            if len(curves) != 1:
                raise ValueError("Choose a single unfiltered response for each source.")
            alignment_pressure(curves[0])
        except (ValueError, OSError) as error:
            self.signals.done.emit(self, None, str(error))
        except Exception:
            self.signals.done.emit(self, None, "Could not read this REW response.")
        else:
            self.signals.done.emit(self, curves[0], "")


class ReferenceBar(QWidget):
    """Keep geometry unavailable during a partial or rejected REW preview."""

    def __init__(self, parent, changed):
        super().__init__(parent)
        self.changed = changed
        self.count = 0
        self.job = self.traces = None
        self.curves = [None] * 3
        self.using_rew = False
        self.problem = ""
        self.buttons = [
            button(name, lambda i=i: self._browse(i), "chip")
            for i, name in enumerate(("Main REW…", "Sub A…", "Sub B…"))
        ]
        self.clear_button = button("Clear REW", self.clear, "chip")
        self.check = QCheckBox("Unfiltered · same timing, gain and mic position")
        reference = (
            "Confirm that all traces are unfiltered and share a timing reference, "
            "gain setting and microphone position."
        )
        self.check.setToolTip(reference)
        self.check.setAccessibleDescription(reference)
        self.check.toggled.connect(self._confirm)
        self.info = label("", wrap=True)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        controls = row(*self.buttons, self.clear_button, self.info)
        controls.setStretch(4, 1)
        box.addLayout(controls)
        box.addWidget(self.check)
        self._sync()

    def refresh(self, layout):
        count = len(layout.subs)
        if count != self.count and self.using_rew:
            self._reset()
            self.using_rew = True
            self.problem = "Layout changed. Reload matching traces or clear REW."
        self.count = count
        self._sync()

    def _reset(self):
        self.job = self.traces = None
        self.curves = [None] * 3
        self.using_rew = False
        self.problem = ""
        with QSignalBlocker(self.check):
            self.check.setChecked(False)

    def clear(self):
        self._reset()
        self._sync()
        self.changed()

    def _sync(self):
        for i, btn in enumerate(self.buttons):
            c = self.curves[i]
            btn.setEnabled(bool(self.count) and i <= self.count and self.job is None)
            btn.setToolTip(
                f"<p>{escape(c.name)}</p>"
                if c
                else "Choose a separate unfiltered REW text response."
            )
        self.clear_button.setEnabled(self.using_rew)
        active = self.curves[: 1 + self.count]
        self.check.setEnabled(self.job is None and self.count > 0 and all(active))
        if self.job:
            status = "Reading REW…"
        elif self.traces is not None:
            source = "Simulated" if active[0].simulated else "Imported"
            correction = "mic corrected" if active[0].corrected else "uncorrected"
            status = f"{source} · {correction} · 30–160 Hz"
        elif self.using_rew:
            labels = ("Main", "A", "B")
            ready = ", ".join(labels[i] for i, curve in enumerate(active) if curve)
            status = "Loaded · " + ready if ready else "REW preview pending"
        elif self.count:
            status = "Room model · import optional"
        else:
            status = "Choose 2.1 or 2.2 to import REW."
        self.info.setText(status)

    def _browse(self, i):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open one unfiltered response", "", "REW text (*.txt *.frd *.dat *.csv *.tsv)"
        )
        if not path:
            return
        self.curves[i] = self.traces = None
        self.using_rew = True
        self.problem = ""
        with QSignalBlocker(self.check):
            self.check.setChecked(False)
        self.job = _ReadTrace(path, i)
        self.job.signals.done.connect(self._loaded, Qt.QueuedConnection)
        self._sync()
        self.changed()
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, object, str)
    def _loaded(self, job, curve, error):
        if job is not self.job:
            return
        self.job = None
        self.curves[job.index] = curve
        self.problem = f"Import rejected. {error}" if error else ""
        self._sync()
        self.changed()

    def _confirm(self, checked):
        self.traces = None
        self.problem = ""
        if checked:
            try:
                self.traces = bass.referenced(self.curves[: 1 + self.count], shared_reference=True)
            except ValueError as error:
                self.problem = str(error)
                with QSignalBlocker(self.check):
                    self.check.setChecked(False)
        self._sync()
        self.changed()

    def get_response(self, layout):
        if not self.using_rew:
            return bass.response(layout)
        if self.problem:
            raise ValueError(self.problem)
        if not self.traces:
            raise ValueError("Load each response and confirm the shared reference, or clear REW.")
        return bass.response(layout, hz=BAND, traces=self.traces)


class SurveyBar(QWidget):
    """Expose matched offsets only, keeping every survey profile and stage separate."""

    def __init__(self, parent, changed):
        super().__init__(parent)
        self.changed = changed
        self.hz = 80
        self.groups = {}
        self.values = {}
        self.problem = ""
        self.open_button = button("Guided JSON…", self._browse, "chip")
        self.profile = QComboBox()
        self.profile.setAccessibleName("Guided side, source, rate and voice processing")
        self.stage = QComboBox()
        self.stage.setAccessibleName("Guided survey stage")
        self.stage.addItems(survey.STAGES)
        self.clear_button = button("Clear", self.clear, "chip")
        self.clear_button.setAccessibleName("Clear Guided readings")
        self.info = label("", wrap=True)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        controls = row(self.open_button, self.profile, self.stage, self.clear_button)
        controls.setStretch(1, 1)
        box.addLayout(controls)
        box.addWidget(self.info)
        self.profile.currentIndexChanged.connect(self._select)
        self.stage.currentIndexChanged.connect(self._select)
        self.refresh(self.hz)

    def _select(self):
        self.refresh(self.hz)
        self.changed()

    def clear(self):
        self._replace({}, "")

    def _replace(self, groups, error):
        self.groups = groups
        self.problem = error
        with QSignalBlocker(self.profile), QSignalBlocker(self.stage):
            self.profile.clear()
            for _, side, source, processing, rate in groups:
                self.profile.addItem(
                    f"{side} · {source} · {rate / 1000:g} kHz · processing {processing}"
                )
            self.stage.setCurrentIndex(0)
        self._select()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Guided survey", "", "Survey (*.json)")
        if not path:
            return
        try:
            report = survey.summary(survey.load(path))
            groups = {}
            for item in report["locations"]:
                if item["mode"] == "Guided":
                    groups.setdefault(survey.profile(item), {})[item["zone"]] = item["bands"]
            if not groups:
                raise ValueError("Choose a survey with Guided observations.")
        except (OSError, ValueError) as error:
            self._replace({}, f"Import rejected. {error}")
            return
        self._replace(groups, "")

    def refresh(self, hz):
        self.hz = hz
        self.values = {}
        self.profile.setEnabled(bool(self.groups))
        self.stage.setEnabled(bool(self.groups))
        self.clear_button.setEnabled(bool(self.groups or self.problem))
        if not self.groups:
            self.info.setText(
                self.problem or "Optional · compare Guided offsets from a saved survey."
            )
            return
        if not survey.BANDS[0] <= hz <= 300:
            self.info.setText("Guided offsets unavailable here. Choose 50–300 Hz.")
            return
        index = min(range(len(survey.BANDS)), key=lambda i: abs(survey.BANDS[i] - hz))
        stage = self.stage.currentText().lower()
        places = list(self.groups.values())[self.profile.currentIndex()]
        counts = Counter()
        for i, name in enumerate(survey.GUIDED):
            band = places[name][index] if name in places else None
            reading = band[stage] if band else None
            if reading is None:
                counts["Missing"] += 1
                continue
            if i == 0:
                value, confidence = 0.0, band["confidence"]
            else:
                value = reading.get("offset_db")
                confidence = reading.get("offset_confidence", "Missing reference")
            counts[confidence] += 1
            if value is not None and confidence in ("Repeatable", "Indicative"):
                self.values[i] = value
        summary = " · ".join(f"{n} {status}" for status, n in counts.items())
        self.info.setText(f"Guided · {survey.BANDS[index]} Hz · {summary}")
