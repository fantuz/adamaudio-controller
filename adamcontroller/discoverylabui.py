"""Keyboard-accessible simulation of discovery and read-only recovery."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHeaderView,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .desktopcontrols import stable_scrollbar
from .dialogs import button, label, row
from .discovery import describe_scan
from .discoverylab import ADAPTERS, SCENARIOS, rehearse
from .reviewui import fit_dialog, populate, table


class DiscoveryLabDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Discovery lab  ·  ADAM Controller")
        self.setStyleSheet("""
            QSpinBox { background:#262d37; color:#edf2f9; border:1px solid #39424f;
                border-radius:6px; padding:4px; }
            QSpinBox QLineEdit { background:transparent; color:#edf2f9; border:0; }
            QSpinBox:focus { border-color:#a5d9ff; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(
            row(label("Discovery lab", "heading"), None, label("DEMO  ·  OFFLINE", "kicker"))
        )
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFocusPolicy(Qt.NoFocus)
        self.area.setFrameShape(QScrollArea.NoFrame)
        stable_scrollbar(self.area)
        panel = QWidget()
        self.area.setWidget(panel)
        self.area.viewport().setAutoFillBackground(False)
        panel.setAutoFillBackground(False)
        layout.addWidget(self.area, 1)
        body = QVBoxLayout(panel)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(8)
        body.addWidget(
            label(
                "Compare a simulated search with a direct read of a saved pair. "
                "No network, firewall or speaker access.",
                wrap=True,
            )
        )
        options = QGridLayout()
        self.scenario = QComboBox()
        for key, title in SCENARIOS.items():
            self.scenario.addItem(title, key)
        self.adapter = QComboBox()
        self.adapter.addItems(ADAPTERS)
        for line, title, box in (
            (0, "Scenario", self.scenario),
            (1, "Adapter", self.adapter),
        ):
            box.setAccessibleName(title)
            box.setStyleSheet("""
                QComboBox { combobox-popup: 0; }
                QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
                QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
            """)
            box.setMaxVisibleItems(6)
            options.addWidget(label(title), line, 0)
            options.addWidget(box, line, 1, 1, 3)
        self.inputs = {}
        for col, (name, title, suffix, limit, start) in enumerate(
            (
                ("loss", "Loss", " %", 100, 0),
                ("latency", "Delay", " ms", 4000, 35),
                ("jitter", "Jitter ±", " ms", 2000, 10),
                ("seed", "Seed", "", 9999, 1),
            )
        ):
            spin = QSpinBox()
            spin.setRange(0, limit)
            spin.setMinimumHeight(30)
            spin.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            spin.setMinimumWidth(90)
            spin.setButtonSymbols(QSpinBox.PlusMinus)
            spin.setSuffix(suffix)
            spin.setValue(start)
            spin.setAccessibleName(title)
            spin.setKeyboardTracking(False)
            self.inputs[name] = spin
            options.addWidget(label(title), 2, col)
            options.addWidget(spin, 3, col)
            options.setColumnStretch(col, 1)
        body.addLayout(options)
        self.search = label("", wrap=True)
        self.status = label("", "", wrap=True)
        self.status.setStyleSheet("font-weight:600; color:#edf2f9;")
        self.advice = label("", wrap=True)
        body.addWidget(self.search)
        body.addWidget(self.status)
        body.addWidget(self.advice)
        self.trace = table(["Time (ms)", "Stage", "Event"])
        self._timeline = None
        self.trace.setMinimumHeight(155)
        self.trace.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.trace.setAccessibleName("Simulation timeline")
        for column in (0, 1):
            self.trace.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        body.addWidget(self.trace, 1)
        self.reset = button("Reset", self.defaults)
        self.replay = button("Replay", self.run, "primary")
        self.replay.setDefault(True)
        layout.addLayout(row(self.reset, None, self.replay, button("Close", self.reject)))
        for control in self.inputs.values():
            control.valueChanged.connect(self.run)
        for selector in (self.adapter, self.scenario):
            selector.currentIndexChanged.connect(self.run)
        self.run()
        self.scenario.setFocus(Qt.TabFocusReason)
        fit_dialog(self, 730, 665)

    def defaults(self):
        self.adapter.setCurrentIndex(0)
        self.scenario.setCurrentIndex(0)
        for name, value in (("loss", 0), ("latency", 35), ("jitter", 10), ("seed", 1)):
            self.inputs[name].setValue(value)
        self.scenario.setFocus()

    def run(self):
        result = rehearse(
            self.scenario.currentData(),
            self.adapter.currentText(),
            **{name: spin.value() for name, spin in self.inputs.items()},
        )
        report = result.connection
        self.search.setText(describe_scan(result.scans[-1]))
        self.status.setText(
            f"Direct read   ·   {report['outcome']}   ·   Attempts {report['attempts']}"
        )
        self.advice.setText(result.advice)
        # Rehearse every time, but avoid queuing a second ResizeToContents
        # layout of the same cells when only the window size has changed.
        if self._timeline != result.timeline:
            populate(self.trace, result.timeline)
            self._timeline = result.timeline
        self.trace.scrollToTop()
