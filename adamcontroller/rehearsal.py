"""Rehearse stereo presets on disposable Demo pairs, independent of the controller."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QVBoxLayout, QWidget

from . import __version__
from .art import GOLD, MINT
from .backplate import EQ_KEYS, SPECS, demo_defaults
from .desktopcontrols import ChoiceBox
from .dialogs import button, label, row
from .history import History
from .models import A_SERIES, PROFILES
from .presets import LABELS, SIDES, Preset, Recall, display, load_preset
from .reviewui import populate, summary, table
from .session import Session, VirtualSpeaker
from .stereo import MAX_LEVEL, MIN_LEVEL
from .taskprogress import JobTimes, TaskProgress

MODELS = tuple(p.model for p in PROFILES if p.family == A_SERIES)
CASES = {
    "interrupt": "Stop after Left",
    "complete": "Complete recall",
    "stale": "Right changed since preview",
    "drift": "Right drift before restore",
}


def example(model="A7V"):
    baseline = Preset(
        "Example start",
        tuple(
            dict(
                model=model, input="XLR", voicing="UNR", level=level, mute=False, **demo_defaults()
            )
            for level in (-20, -19)
        ),
    )
    target = baseline.copy("Example target")
    target.sides[0].update(voicing="Ext", level=-19, delay=12, brightness=72)
    target.sides[1].update(voicing="Ext", level=-18, bass=-1, mute=True)
    return baseline, target


def preflight(before, target, ceiling):
    """Require a reversible plan, including a baseline within the chosen ceiling."""
    if type(ceiling) is not int or not MIN_LEVEL <= ceiling <= MAX_LEVEL:
        raise ValueError("Choose a valid half-dB ceiling.")
    model = before.sides[0]["model"]
    for preset in (before, target):
        for side in preset.copy().sides:
            if side["model"] != model:
                raise ValueError("Both presets must use the same A Series model on both sides.")
            if side["level"] is None or side["level"] > ceiling:
                raise ValueError("Both presets need known trims at or below the ceiling.")
    if not before.differences(target):
        raise ValueError("Choose two different presets to rehearse a change.")


def risks(before, target):
    notes = []
    for i, key in before.differences(target):
        if key == "level":
            when = "" if before.sides[i][key] < target.sides[i][key] else " on restore"
            notes.append(f"{SIDES[i]} trim rises{when}")
        if key == "mute":
            when = " on restore" if target.sides[i][key] else ""
            notes.append(f"{SIDES[i]} unmutes{when}")
        if key == "input":
            notes.append(f"{SIDES[i]} input changes")
        if key in EQ_KEYS:
            notes.append("EQ uses UNR")
        if key in ("level", "delay") or (
            key == "voicing" and "Ext" in (before.sides[i][key], target.sides[i][key])
        ):
            notes.append("Ext bypasses the rear knob")
    return list(dict.fromkeys(notes))


@dataclass(frozen=True)
class Check:
    stage: str
    expected: Preset
    actual: Preset

    def mismatches(self, side):
        return [LABELS[k] for i, k in self.expected.differences(self.actual) if i == side]

    def row(self):
        return [self.stage, *(", ".join(self.mismatches(i)) or "Match" for i in (0, 1))]


@dataclass(frozen=True)
class Result:
    case: str
    ceiling: int
    before: Preset
    target: Preset
    checks: tuple[Check, ...]
    outcome: str

    def report(self):
        # Project only validated, positional settings. Never include preset names or device IDs.
        def settings(pair):
            return {
                name: {LABELS[key]: display(key, side[key]) for key in LABELS}
                for name, side in zip(SIDES, pair.sides)
            }

        return (
            json.dumps(
                dict(
                    format="adamaudio-controller/recall-rehearsal",
                    schema=1,
                    version=__version__,
                    simulated=True,
                    scenario=self.case,
                    ceiling_db=self.ceiling / 2,
                    baseline=settings(self.before),
                    target=settings(self.target),
                    warnings=risks(self.before, self.target),
                    outcome=self.outcome,
                    checks=[
                        dict(
                            stage=c.stage,
                            expected=settings(c.expected),
                            observed=settings(c.actual),
                            differences={s: c.mismatches(i) for i, s in enumerate(SIDES)},
                        )
                        for c in self.checks
                    ],
                ),
                allow_nan=False,
                indent=2,
            )
            + "\n"
        )


@contextmanager
def _pair(folder, state):
    """Only virtual devices are seeded. A fresh worker reuses the temporary recovery journal."""
    session = Session(History(folder / "isolated.sqlite3"), recovery_dir=folder / "journal")
    try:
        session.execute("demo", state.sides[0]["model"])
        if (
            session.live
            or len(session.clients) != 2
            or any(type(c) is not VirtualSpeaker for c in session.clients)
        ):
            raise RuntimeError("An isolated Demo pair is required.")
        for device, side in zip(session.clients, state.sides):
            device.set_input(side["input"])
            device.set_voicing(side["voicing"])
            device.set_level(side["level"])
            device.set_mute(side["mute"])
            device.panel.update({k: side[k] for k in SPECS})
        yield session
    finally:
        session.close()


def _disturb_right(session, baseline):
    """Inject a one-step change that also works at maximum brightness."""
    expected = baseline.copy()
    level = expected.sides[1]["brightness"]
    level += -1 if level == SPECS["brightness"].maximum else 1
    session.clients[1].set_brightness(level)
    expected.sides[1]["brightness"] = level
    return expected


def rehearse(before, target, case="interrupt", ceiling=0):
    before, target = before.copy("Start"), target.copy("Target")
    preflight(before, target, ceiling)
    if case not in CASES:
        raise ValueError("Choose a rehearsal scenario.")
    checks = []

    def result(message):
        return Result(case, ceiling, before, target, tuple(checks), message)

    def verify(stage, expected, actual):
        checks.append(Check(stage, expected, actual))
        return actual.sides == expected.sides

    interrupted = case in ("interrupt", "drift")
    with TemporaryDirectory() as temp:
        root = Path(temp)
        with _pair(root, before) as session:
            reviewed = session.execute("preset_read", ceiling=ceiling).preset
            if (
                not verify("Start", before, reviewed.current)
                or reviewed.journal_error
                or reviewed.journal
            ):
                return result("Failed · unexpected starting state")
            if case == "stale":
                changed = _disturb_right(session, before)
                try:
                    session.execute("preset_apply", Recall(reviewed, target), ceiling)
                except ValueError as exc:
                    observed = session.execute("preset_read", ceiling=ceiling).preset
                    verify("Stale preview", before, observed.current)
                    if (
                        str(exc).startswith("Pair changed since preview.")
                        and observed.journal is None
                        and not observed.journal_error
                        and observed.current.sides == changed.sides
                    ):
                        return result("Blocked as expected · stale preview, no recall")
                return result("Failed · stale preview was not safely rejected")

            applied = session.execute(
                "preset_apply", Recall(reviewed, target, interrupted), ceiling
            ).preset
            if applied.journal is None or applied.backup is None or applied.journal_error:
                return result("Failed · missing backup or unreadable journal")
            if not verify("Saved backup", before, applied.backup):
                return result("Failed · backup mismatch")
            checkpoint = target.copy()
            if interrupted:
                checkpoint.sides[1].update(before.sides[1])
            observed = session.execute("preset_read", ceiling=ceiling).preset
            if (
                not verify(
                    "After Left" if interrupted else "After both", checkpoint, observed.current
                )
                or observed.journal != applied.journal
                or observed.interrupted != interrupted
                or observed.journal.phase != ("left" if interrupted else "verified")
                or observed.journal.target.sides != target.sides
                or applied.warning
                != ("Demo stopped after the left channel." if interrupted else "")
            ):
                return result("Failed · recall checkpoint mismatch")
            # Preserve the observed virtual devices, independent of the on-disk checkpoint.
            retained = observed.current.copy()

        with _pair(root, retained) as restarted:
            if case == "drift":
                changed = _disturb_right(restarted, checkpoint)
            fresh = restarted.execute("preset_read", ceiling=ceiling).preset
            if (
                fresh.journal_error
                or fresh.journal != observed.journal
                or fresh.backup is None
                or not verify("Reopened backup", before, fresh.backup)
            ):
                return result("Failed · journal changed at restart")
            if not verify("After restart", checkpoint, fresh.current):
                if case == "drift" and fresh.current.sides == changed.sides:
                    return result("Blocked as expected · Right changed, no restore")
                return result("Failed · settings changed, no restore")
            if case == "drift":
                return result("Failed · missing simulated drift")
            restore = restarted.execute("preset_apply", Recall(fresh, fresh.backup), ceiling).preset
            final = restarted.execute("preset_read", ceiling=ceiling).preset
            if (
                not verify("Final readback", before, final.current)
                or restore.warning
                or final.journal_error
                or not final.journal
                or final.journal.pending
                or final.journal.before.sides != checkpoint.sides
                or final.journal.target.sides != before.sides
                or final.journal.recovering != interrupted
            ):
                return result("Failed · restoration unverified")
            return result("Restored · both sides verified after restart")


class _Signals(QObject):
    done = Signal(object)


class _Run(QRunnable):
    def __init__(self, *args):
        super().__init__()
        self.args = args
        self.signals = _Signals()
        self.times = JobTimes()

    def run(self):
        self.times.begin()
        try:
            report = rehearse(*self.args)
        except Exception:
            # Raw errors can include private paths. Never present partial runs as successful.
            report = None
        self.times.end()
        self.signals.done.emit(report)


class Rehearsal(QWidget):
    """A rehearsal has no access to a live pair, the desktop Session or its journals."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = self.result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        self.model = ChoiceBox("Rehearsal pair model")
        self.model.setToolTip("Changing model resets both presets to the example pair.")
        self.model.addItems(MODELS)
        self.model.setCurrentText("A7V")
        self.example = button("Example", self.reset)
        self.open_start = button("Start preset…", lambda: self.open(True))
        self.open_target = button("Target preset…", lambda: self.open(False))
        layout.addLayout(
            row(
                label("Stereo recall", "heading"),
                label("DEMO ONLY", "pill"),
                None,
                self.model,
                self.example,
                self.open_start,
                self.open_target,
            )
        )
        self.sources = label("", wrap=True)
        layout.addWidget(self.sources)
        self.case = ChoiceBox("Rehearsal scenario")
        for key, caption in CASES.items():
            self.case.addItem(caption, key)
        self.ceiling = ChoiceBox("Rehearsal trim ceiling")
        for step in range(MIN_LEVEL, MAX_LEVEL + 1):
            self.ceiling.addItem(display("level", step), step)
        self.ceiling.setCurrentIndex(self.ceiling.findData(0))
        self.view = ChoiceBox("Rehearsal report view")
        self.view.addItems(["Changes", "Verification log"])
        layout.addLayout(row(self.case, label("Ceiling"), self.ceiling, None, self.view))
        self.warning = label("", wrap=True)
        self.warning.setMinimumHeight(31)
        self.warning.setStyleSheet(f"color:{GOLD};")
        layout.addWidget(self.warning)
        self.grid = table(("Side", "Setting", "Start", "Target", "Final"))
        self.grid.setAccessibleName("Recall preview and readback")
        layout.addWidget(self.grid, 1)
        self.outcome = summary()
        self.run_button = button("Run rehearsal", self.start, "primary")
        self.export = button("Export JSON…", self.save)
        buttons = row(self.outcome, self.export, self.run_button)
        buttons.setStretch(0, 1)
        layout.addLayout(buttons)
        self.notice = label("", wrap=True)
        layout.addWidget(self.notice)
        self.progress = TaskProgress("Rehearsal")
        layout.addWidget(self.progress)
        self.controls = (
            self.model,
            self.example,
            self.open_start,
            self.open_target,
            self.case,
            self.ceiling,
            self.run_button,
        )
        self.model.currentIndexChanged.connect(self.reset)
        self.case.currentIndexChanged.connect(self.preview)
        self.ceiling.currentIndexChanged.connect(self.preview)
        self.view.currentIndexChanged.connect(self.render)
        self.reset()

    def reset(self):
        self.before, self.target = example(self.model.currentText())
        self.preview()

    def open(self, start):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a stereo preset", "", "Stereo preset (*.json)"
        )
        if not path:
            return
        try:
            preset = load_preset(path)
            if any(side["model"] != self.model.currentText() for side in preset.sides):
                raise ValueError("Choose the matching model first. Both sides must match.")
            if any(side["level"] is None for side in preset.sides):
                raise ValueError("Both stored trims must be known.")
        except (OSError, ValueError) as exc:
            self.notice.setText(f"Previous selection kept. {exc}")
            return
        if start:
            self.before = preset
        else:
            self.target = preset
        self.preview()

    def preview(self):
        self.result = None
        self.view.setCurrentIndex(0)
        self.view.setEnabled(False)
        self.export.setEnabled(False)
        self.sources.setText(f"Start   {self.before.name}     ·     Target   {self.target.name}")
        self.warning.setText("   ·   ".join(risks(self.before, self.target)))
        self.render()
        self.notice.setText(
            {
                "interrupt": "Stop after Left, restart the temporary Demo pair and verify both sides against the saved backup.",
                "complete": "Recall both sides, restart the temporary Demo pair and verify restoration of the original settings.",
                "stale": "Change Right brightness after preview. The temporary Demo pair should reject recall before either side is written.",
                "drift": "Stop after Left, restart and change Right brightness. The temporary Demo pair should block restoration.",
            }[self.case.currentData()]
        )
        try:
            preflight(self.before, self.target, self.ceiling.currentData())
        except ValueError as exc:
            self.run_button.setEnabled(False)
            self.status(str(exc), GOLD)
            return
        self.run_button.setEnabled(True)
        n = self.grid.rowCount()
        self.status(f"{n} change{'s' if n != 1 else ''}   ·   Review before running")

    def status(self, message, color=MINT):
        self.outcome.setStyleSheet(f"font-size:15px; font-weight:600; color:{color};")
        self.outcome.setText(message)

    def render(self):
        if self.view.currentIndex() == 1 and self.result:
            headers = ("Stage", "Left differences", "Right differences")
            rows = [c.row() for c in self.result.checks]
        else:
            headers = ("Side", "Setting", "Start", "Target", "Last reading")
            last = self.result.checks[-1].actual if self.result else None
            changed = list(self.before.differences(self.target))
            if last:
                changed.extend(x for x in self.before.differences(last) if x not in changed)
            rows = [
                (
                    SIDES[i],
                    LABELS[k],
                    display(k, self.before.sides[i][k]),
                    display(k, self.target.sides[i][k]),
                    display(k, last.sides[i][k]) if last else "—",
                )
                for i, k in changed
            ]
        self.grid.setColumnCount(len(headers))
        self.grid.setHorizontalHeaderLabels(headers)
        populate(self.grid, rows)

    def start(self):
        if self.job is not None or not self.run_button.isEnabled():
            return
        self.preview()
        if not self.run_button.isEnabled():
            return
        for widget in self.controls:
            widget.setEnabled(False)
        self.outcome.setText("Checking temporary pair…")
        self.job = _Run(
            self.before.copy(),
            self.target.copy(),
            self.case.currentData(),
            self.ceiling.currentData(),
        )
        self.job.signals.done.connect(self.finished)
        self.progress.watch(self.job.times)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object)
    def finished(self, result):
        self.progress.finish()
        self.job = None
        for widget in self.controls:
            widget.setEnabled(True)
        self.result = result
        if result is None:
            self.status("Rehearsal failed. Check temporary storage and retry.", "#ff8a97")
            return
        color = MINT if result.outcome.startswith("Restored") else GOLD
        self.status(result.outcome, "#ff8a97" if result.outcome.startswith("Failed") else color)
        self.view.setEnabled(True)
        self.view.setCurrentIndex(1)
        self.export.setEnabled(True)
        self.notice.setText(
            "Match compares each side with the expected stage. See Changes for the last reading. The temporary pair was discarded."
        )

    def save(self):
        if not self.result:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export rehearsal report", "rehearsal.json", "JSON (*.json)"
        )
        if path:
            try:
                with Path(path).open("x", encoding="utf8") as file:
                    file.write(self.result.report())
            except FileExistsError:
                self.notice.setText("Choose a new filename. The existing file was kept.")
            except OSError:
                self.notice.setText("Export failed. Check the destination.")
            else:
                self.notice.setText("Demo verification report saved.")
