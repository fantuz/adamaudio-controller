"""Read-only review of repeatable relative step measurements."""

from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QVBoxLayout

from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, save_text, summary, table
from .stepcheck import PROFILES, assess, csv_text, load_cycles, simulate


class StepReview(QDialog):
    def __init__(self, parent=None, recorded=None, target=-0.5):
        super().__init__(parent)
        self.demo_enabled = getattr(parent, "demo_enabled", True)
        self.series = None
        self.setWindowTitle("Repeated step check  ·  ADAM Controller")
        fit_dialog(self, 740, 595)
        layout = QVBoxLayout(self)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Synthetic microphone profile")
        if self.demo_enabled:
            self.profile.addItems(PROFILES)
        self.target = target
        self.source = label("", "pill")
        self.title = summary()
        self.advice = label("", wrap=True)
        self.grid = table(["Cycle", "A · dB", "B · dB", "Return A", "Step · dB", "Drift · dB"])
        self.note = label("", wrap=True)
        self.open_file = button("Open CSV…", self.load)
        self.save = button(
            "Save CSV…", lambda: save_text(self, "step-check.csv", csv_text(self.series), self.note)
        )
        self.example = button("Simulate", self.demo, "primary")
        layout.addLayout(row(label("A–B–A checks", "heading"), None, self.source))
        layout.addLayout(row(self.profile, self.example, None, self.open_file, self.save))
        layout.addWidget(self.title)
        layout.addWidget(self.advice)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            label(
                "Step = B minus the mean of both A readings. Spread and drift are full ranges. This checks relative level only. No speaker commands or playback.",
                wrap=True,
            )
        )
        layout.addLayout(row(self.note, None, button("Close", self.accept)))
        if not self.demo_enabled:
            self.profile.hide()
            self.example.hide()
        if recorded:
            self.show_series(recorded)
        elif self.demo_enabled:
            self.demo()
        else:
            self.source.setText("LOCAL FILES")
            self.title.setText("Open a CSV or record complete cycles in the meter.")
            self.save.setEnabled(False)

    def demo(self):
        if self.demo_enabled:
            self.show_series(simulate(self.profile.currentText(), self.target))

    def show_series(self, series, opened=False):
        result = assess(series)
        self.series = series
        self.save.setEnabled(True)
        color = "#6be6bc" if result.status == "Consistent" else "#ffcb74"
        self.title.setStyleSheet(f"font-size:15px; font-weight:600; color:{color};")
        self.source.setText(
            ("CSV · " if opened else "") + series.source.upper() + f"   {series.target:+.1f} dB"
        )
        self.title.setText(
            f"{result.status}    ·    Median {result.median_db:+.2f} dB    ·    Error {result.error_db:+.2f} dB"
        )
        self.advice.setText(
            f"Repeatability confidence   {result.confidence}    ·    Spread {result.spread_db:.2f} dB    ·    Baseline drift {result.drift_db:.2f} dB\n"
            + " ".join(
                result.reasons or ("Repeatability and step size meet the screening limits.",)
            )
        )
        self.note.clear()
        populate(
            self.grid,
            [
                (
                    f"{i} · clip" if c.clipped else i,
                    f"{c.a:.2f}",
                    f"{c.b:.2f}",
                    f"{c.end:.2f}",
                    f"{c.step:+.2f}",
                    f"{c.drift:+.2f}",
                )
                for i, c in enumerate(series.cycles, 1)
            ],
        )

    def load(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open A–B–A readings", "", "Step readings (*.csv)"
        )
        if path:
            try:
                self.show_series(load_cycles(path), True)
            except (ValueError, OSError) as exc:
                self.note.setText(str(exc))
