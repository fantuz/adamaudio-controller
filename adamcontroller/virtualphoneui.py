"""Offline phone transport rehearsal. No dependency on a connected controller."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHeaderView,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .reviewui import fit_dialog, populate, summary, table
from .virtualphone import SCENARIOS, simulate


def _choices():
    # Apply list mode directly before Qt creates the popup delegate.
    box = QComboBox()
    box.setStyleSheet("""
        QComboBox { combobox-popup: 0; }
        QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
        QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
    """)
    return box


def _spin(low, high, suffix, help_text):
    field = QSpinBox()
    field.setButtonSymbols(QSpinBox.PlusMinus)
    field.setRange(low, high)
    field.setSuffix(suffix)
    field.setToolTip(help_text)
    field.setAccessibleDescription(help_text)
    return field


class VirtualPhoneDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Virtual phone  ·  ADAM Controller")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet("""
            QSpinBox { background:#262d37; border:1px solid #39424f; border-radius:7px;
                padding:7px 11px; min-height:19px; }
            QSpinBox QLineEdit { background:transparent; border:0; }
            QSpinBox:focus { border-color:#a5d9ff; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(row(label("Virtual phone", "heading"), None, label("SYNTHETIC", "pill")))
        self.area = area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setFocusPolicy(Qt.NoFocus)
        panel = QWidget()
        area.setWidget(panel)
        area.viewport().setAutoFillBackground(False)
        panel.setAutoFillBackground(False)
        layout.addWidget(area, 1)
        body = QVBoxLayout(panel)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(10)
        body.addWidget(
            label(
                "Offline rehearsal only. No network, microphone, playback or monitor access. "
                "All times are simulated.",
                wrap=True,
            )
        )
        frame, settings = card()
        body.addWidget(frame)
        self.fields = fields = QGridLayout()
        fields.setHorizontalSpacing(16)
        fields.setVerticalSpacing(6)
        settings.addLayout(fields)
        self.scenario = _choices()
        self.scenario.setMaxVisibleItems(6)
        for key, option in SCENARIOS.items():
            self.scenario.addItem(option.name, key)
        self.side = _choices()
        self.side.addItems(("Left", "Right"))
        self.delay = _spin(1, 400, " ms", "One-way delay, applied in both directions.")
        self.jitter = _spin(0, 300, " ms", "Maximum extra return delay on a timing probe.")
        self.drift = _spin(-1000, 1000, " ppm", "Positive values speed up the browser clock.")
        self.controls = []
        for title, field, y, x, width in (
            ("Scenario", self.scenario, 0, 0, 2),
            ("Monitor", self.side, 0, 2, 1),
            ("One-way delay", self.delay, 2, 0, 1),
            ("Return variation", self.jitter, 2, 1, 1),
            ("Clock drift", self.drift, 2, 2, 1),
        ):
            caption = label(title)
            caption.setBuddy(field)
            field.setAccessibleName(title)
            self.controls.append((caption, field, y, x, width))
        self._arrange(False)
        self._wide_width = frame.minimumSizeHint().width() + 68
        self.hint = label("", wrap=True)
        settings.addWidget(self.hint)
        self.result = summary()
        self.timing = label("", wrap=True)
        body.addWidget(self.result)
        body.addWidget(self.timing)
        self.trace = table(("Elapsed", "Step", "Observed result"))
        self.trace.setAccessibleName("Simulated phone timeline")
        self.trace.setMinimumHeight(160)
        self.trace.setWordWrap(False)
        header = self.trace.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)
        body.addWidget(self.trace, 1)
        self.run_button = button("Run simulation", self.run, "primary")
        self.run_button.setDefault(True)
        self.reset_button = button("Reset", self.reset)
        layout.addLayout(
            row(self.run_button, self.reset_button, None, button("Close", self.reject))
        )
        for combo in (self.scenario, self.side):
            combo.currentIndexChanged.connect(self.clear)
        for field in (self.delay, self.jitter, self.drift):
            field.valueChanged.connect(self.clear)
        self.reset()
        fit_dialog(self, 750, 710)

    def _arrange(self, narrow):
        self._narrow = narrow
        for i, (caption, field, y, x, span) in enumerate(self.controls):
            if narrow:
                y, x, span = i * 2, 0, 3
            self.fields.addWidget(caption, y, x, 1, span)
            self.fields.addWidget(field, y + 1, x, 1, span)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < self._wide_width
        if narrow != self._narrow:
            self._arrange(narrow)

    def reset(self):
        self.scenario.setCurrentIndex(0)
        self.side.setCurrentIndex(0)
        self.delay.setValue(15)
        self.jitter.setValue(8)
        self.drift.setValue(0)
        self.clear()
        self.area.verticalScrollBar().setValue(0)

    def clear(self):
        choice = SCENARIOS[self.scenario.currentData()]
        self.hint.setText(f"{choice.hint} Expected outcome · {choice.expected}")
        self.result.setText("Ready to simulate")
        self.timing.setText("Timing estimates describe the virtual link only.")
        self.trace.setRowCount(0)

    def run(self):
        self.clear()
        try:
            report = simulate(
                self.scenario.currentData(),
                side=self.side.currentText(),
                delay=self.delay.value(),
                jitter=self.jitter.value(),
                drift=self.drift.value(),
            )
        except (ValueError, RuntimeError, KeyError):
            self.result.setText("Simulation failed")
            self.timing.setText("The recorder response was unexpected. Reset and retry.")
            self.area.ensureWidgetVisible(self.result)
            return
        self.result.setText(
            f"{report.outcome}  ·  Probes {report.probes}/5  ·  "
            f"Upload attempts {report.attempts}  ·  Deliveries {report.deliveries}"
        )
        self.timing.setText(report.timing or "No take delivered. Timing unavailable.")
        populate(
            self.trace,
            [(f"{ms / 1000:.3f} s", stage, detail) for ms, stage, detail in report.events],
        )
        self.trace.scrollToBottom()
        self.area.ensureWidgetVisible(self.result)
