"""Isolated, offline calibration tools. No controller or audio handles are passed in."""

from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .art import GOLD, MINT
from .calibration import STYLE
from .desktopcontrols import ChoiceBox
from .dialogs import button, label, row
from .miclab import MicLab, reference_pair
from .rehearsal import Rehearsal
from .reviewui import fit_dialog, populate, summary, table
from .stereoreview import (
    BANDS,
    Pair,
    assessment,
    file_pair,
    findings,
    html_report,
    local,
    recommendation,
    report_text,
    room_example,
    session_pair,
)
from .studioplot import ResponsePlot
from .subfit import SubFit
from .taskprogress import JobTimes, TaskProgress


class _Signals(QObject):
    done = Signal(object, str)


class _Read(QRunnable):
    def __init__(self, paths, correction):
        super().__init__()
        self.paths = paths
        self.correction = correction
        self.signals = _Signals()
        self.times = JobTimes()

    def run(self):
        self.times.begin()
        error = ""
        try:
            pair = session_pair(*self.paths) if len(self.paths) == 1 else file_pair(*self.paths)
            if self.correction is not None:
                pair = pair.correct(self.correction)
        except ValueError as exc:
            pair, error = None, str(exc)
        except Exception:
            pair, error = None, "Could not read these files. Check their format and location."
        self.times.end()
        self.signals.done.emit(pair, error)


def reference():
    return Pair(*reference_pair(), source="reference")


class StereoReview(QWidget):
    def __init__(self, correction, *, demo_enabled=True):
        super().__init__()
        self.correction = correction
        self.pair = self.report = None
        self.before = self.job = None
        self.applied = self.pinned_correction = None
        self.band = ChoiceBox("Level matching band")
        self.band.addItems([f"{low}–{high} Hz" for low, high in BANDS])
        self.title = label("", "kicker")
        self.trim = summary()
        self.stats = label("", "")
        self.comparison = label("", wrap=True)
        self.notice = label("", wrap=True)
        self.plot = ResponsePlot()
        self.plot.setAccessibleName("Stereo response by frequency, Left and Right")
        self.grid = table(("Side", "Candidate", "Location", "Level"))
        self.grid.setAccessibleName("Stereo response findings")
        self.grid.setMinimumHeight(120)
        self.mic = button(
            "Apply mic",
            self.apply_mic,
            help_text="Correct copies using the selected imported mic profile.",
        )
        self.pin = button("Set Before", self.set_before)
        self.clear = button("Clear Before", self.clear_before)
        self.reference = button("Reference", lambda: self.show_pair(reference()))
        self.room = button("Room example", lambda: self.show_pair(room_example()))
        self.load_pair = button("Open pair…", lambda: self.read(False))
        self.load_session = button("Session…", lambda: self.read(True))
        self.json = button("JSON…", lambda: self.export("json"))
        self.html = button("HTML…", lambda: self.export("html"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addLayout(
            row(
                self.reference,
                self.room,
                self.load_pair,
                self.load_session,
                self.mic,
                None,
                self.band,
            )
        )
        layout.addLayout(row(self.title, None, self.pin, self.clear, self.json, self.html))
        layout.addLayout(row(self.trim, None, self.stats))
        left, right = label("●  Left"), label("●  Right")
        left.setStyleSheet(f"color:{GOLD}")
        right.setStyleSheet(f"color:{MINT}")
        layout.addLayout(row(self.comparison, None, left, right))
        layout.addWidget(self.plot, 3)
        layout.addWidget(self.grid, 2)
        layout.addWidget(self.notice)
        self.progress = TaskProgress("Stereo import")
        layout.addWidget(self.progress)
        if demo_enabled:
            self.show_pair(reference())
        else:
            for widget in (self.reference, self.room):
                widget.hide()
                widget.setEnabled(False)
            self.title.setText("Open a pair of responses or a saved room session.")
            for widget in (self.band, self.mic, self.pin, self.clear, self.json, self.html):
                widget.setEnabled(False)
        self.band.currentIndexChanged.connect(self.change_band)

    def change_band(self, index):
        if self.pair is None:
            return
        if not self.show_pair(self.pair, self.applied):
            self.band.blockSignals(True)
            self.band.setCurrentIndex(BANDS.index(tuple(self.report["current"]["common_band_hz"])))
            self.band.blockSignals(False)

    def set_before(self):
        self.before, self.pinned_correction = self.pair, self.applied
        self.show_pair(self.pair, self.applied)

    def clear_before(self):
        self.before = self.pinned_correction = None
        self.show_pair(self.pair, self.applied)

    def apply_mic(self):
        try:
            correction = self.correction()
            self.show_pair(self.pair.correct(correction), correction)
        except ValueError as exc:
            self.notice.setText(str(exc))

    def read(self, session):
        paths = []
        for kind in ("room session",) if session else ("Left", "Right"):
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Open " + kind,
                "",
                "Room session (*.json)"
                if session
                else "Responses (*.txt *.csv *.json *.frd *.dat);;All files (*)",
            )
            if not path:
                return
            paths.append(path)
        extra = (
            " The pinned microphone correction will also be applied to these raw copies."
            if self.pinned_correction is not None
            else ""
        )
        if (
            QMessageBox.question(
                self,
                "Confirm reference",
                "Do both sides and any baseline share the same position, microphone, source level and gain?"
                + extra,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            self.notice.setText("Import cancelled. Previous review retained.")
            return
        self.notice.setText("Reading measurements…")
        self.setEnabled(False)
        self.job = _Read(paths, self.pinned_correction)
        self.job.signals.done.connect(self.loaded)
        self.progress.watch(self.job.times)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, str)
    def loaded(self, pair, error):
        self.progress.finish()
        self.job = None
        self.setEnabled(True)
        if pair is None:
            self.notice.setText(error + " Previous review retained.")
        else:
            self.show_pair(pair, self.pinned_correction)

    def show_pair(self, pair, applied=None):
        if self.job is not None:
            self.notice.setText("Please wait for the current import.")
            return False
        band = BANDS[self.band.currentIndex()]
        try:
            report = assessment(pair, band, self.before)
        except ValueError as exc:
            self.notice.setText(str(exc) + " Previous review retained.")
            return False
        self.pair, self.report, self.applied = pair, report, applied
        for widget in (self.band, self.pin, self.json, self.html):
            widget.setEnabled(True)
        d = report["current"]
        status = "Simulated" if d["simulated"] else "Imported"
        correction = "correction marked" if d["corrected"] else "no correction marked"
        self.title.setText(f"{status}   /   {pair.source}   /   {correction}")
        self.mic.setEnabled(
            not d["corrected"] and pair.source in ("files", "room session") and not self.before
        )
        self.clear.setEnabled(bool(self.before))
        self.trim.setText(recommendation(d))
        stats = f"Left − Right  {d['left_minus_right_db']:+.2f} dB     ·     Spread  {d['spread_db']:.2f} dB"
        if not d["blocked"]:
            stats += f"     ·     Predicted  {d['predicted_residual_db']:+.2f} dB"
        self.stats.setText(stats)
        if self.before:
            change = report["comparison"]
            text = (
                f"Before  {report['before']['left_minus_right_db']:+.2f} dB     ·     "
                f"Reduction in absolute gap  {change['absolute_gap_reduction_db']:+.2f} dB"
            )
            if change["voicing_changed"]:
                text += "     ·     Voicing tags differ"
        else:
            text = (
                "Set Before to compare the next pair. The shaded band is used for level matching."
            )
        self.comparison.setText(text)
        a, b = pair.left, pair.right
        hz = np.geomspace(max(20, a.hz[0], b.hz[0]), min(20000, a.hz[-1], b.hz[-1]), 1501)
        left, right = (np.interp(np.log2(hz), np.log2(c.hz), c.db) for c in (a, b))
        self.plot.render_result(
            SimpleNamespace(hz=hz, before=left, after=right), True, band, ("Left", "Right")
        )
        populate(self.grid, list(findings(d)))
        self.notice.setText(
            "Relative levels only. Peaks and early arrivals are candidates. Timing requires an impulse. No settings applied."
        )
        return True

    def export(self, kind):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save stereo review", "stereo-review." + kind, f"Report (*.{kind})"
        )
        if path:
            try:
                with local(path).open("x", encoding="utf-8") as out:
                    out.write(
                        html_report(self.report) if kind == "html" else report_text(self.report)
                    )
            except FileExistsError:
                self.notice.setText("Choose a new filename. Existing report kept.")
            except (ValueError, OSError):
                self.notice.setText("Export failed. Check the local destination.")
            else:
                self.notice.setText("Saved review without paths, seat names or raw measurements.")


class Workbench(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.setWindowTitle("Calibration workbench  ·  ADAM Controller")
        self.setStyleSheet(STYLE)
        fit_dialog(self, 1000, 710)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.addLayout(
            row(
                label("Calibration workbench", "heading"),
                None,
                label("OFFLINE   /   No playback or monitor changes", "kicker"),
                button("Close", self.accept),
            )
        )
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Calibration workbench pages")
        self.mic = MicLab(self)
        self.stereo = StereoReview(self.mic.selected_correction, demo_enabled=self.demo_enabled)
        self.sub = SubFit(self)
        self.rehearsal = Rehearsal() if self.demo_enabled else None
        for title, page in (
            ("Microphone", self.mic),
            ("Stereo && room", self.stereo),
            ("Subwoofer", self.sub),
            ("Recall rehearsal", self.rehearsal),
        ):
            if page is None:
                continue
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            index = self.tabs.addTab(scroll, title)
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda i=index: self.tabs.setCurrentIndex(i))
            hint = shortcut.key().toString(QKeySequence.NativeText)
            name = title.replace("&&", "&")
            self.tabs.setTabToolTip(index, f"{name} · {hint}")
            self.tabs.tabBar().setAccessibleTabName(index, f"{name}, {hint}")
        layout.addWidget(self.tabs)
        self.mic.pair_ready.connect(self.trial)

    def done(self, result):
        if (
            self.mic.dirty
            and self.mic.profiles
            and QMessageBox.question(
                self,
                "Unsaved microphone profiles",
                "Close without saving the microphone library?",
                QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Discard
        ):
            return
        super().done(result)

    def trial(self, left, right):
        self.tabs.setCurrentIndex(1)
        self.stereo.show_pair(Pair(left, right, source="mic trial"))
