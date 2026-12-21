"""Non-modal, session-only Demo rule editor."""

from time import monotonic, perf_counter_ns

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QSpinBox,
    QVBoxLayout,
)

from .autorules import ACTIONS, MAX_RULES, SOURCES, Reading, Rule, Rules, preview
from .desktopcontrols import ChoiceBox
from .dialogs import button, card, label, row
from .stereo import MAX_LEVEL, MIN_LEVEL


class RuleDialog(QDialog):
    def __init__(self, service):
        super().__init__(service.window)
        self.service = service
        self.engine = Rules()
        self.setWindowTitle("Demo rules")
        self.resize(590, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addLayout(row(label("Demo rules", "heading"), None, label("SIMULATED", "pill")))
        layout.addWidget(
            label(
                "Watch Ext trim. Trigger once when the chosen level rises from below the threshold. "
                "Either follows the louder channel. Actions affect both simulated monitors.",
                wrap=True,
            )
        )
        self.editor, box = card()
        layout.addWidget(self.editor)
        grid = QGridLayout()
        grid.setSpacing(10)
        box.addLayout(grid)
        for col, caption in enumerate(("Use", "Watch", "Rises to", "Action")):
            grid.addWidget(label(caption), 0, col)
        self.rows = []
        for i in range(1, MAX_RULES + 1):
            enabled = QCheckBox(str(i))
            enabled.setChecked(i == 1)
            source = ChoiceBox(f"Rule {i} channel")
            action = ChoiceBox(f"Rule {i} action")
            source.addItems(SOURCES)
            action.addItems(ACTIONS)
            threshold = QDoubleSpinBox()
            threshold.setDecimals(1)
            threshold.setRange((MIN_LEVEL + 1) / 2, MAX_LEVEL / 2)
            threshold.setSingleStep(0.5)
            threshold.setSuffix(" dB")
            threshold.setValue(-9 + i)
            fields = enabled, source, threshold, action
            self.rows.append(fields)
            for col, (field, name) in enumerate(
                zip(fields, ("use", "channel", "threshold", "action"))
            ):
                field.setAccessibleName(f"Rule {i} {name}")
                grid.addWidget(field, i, col)
            for field in fields[1:]:
                field.setEnabled(enabled.isChecked())
                enabled.toggled.connect(field.setEnabled)
            enabled.toggled.connect(self.refresh)
            source.currentIndexChanged.connect(self.refresh)
            action.currentIndexChanged.connect(self.refresh)
            threshold.valueChanged.connect(self.refresh)
        self.cooldown = QSpinBox()
        self.cooldown.setAccessibleName("Shared cooldown in seconds")
        self.cooldown.setStyleSheet(
            "QSpinBox {background:#262d37; color:#edf2f9; padding:5px; min-width:70px;}"
            "QSpinBox QLineEdit {background:transparent;}"
        )
        self.cooldown.setRange(1, 60)
        self.cooldown.setValue(3)
        self.cooldown.setSuffix(" s")
        self.cooldown.valueChanged.connect(self.refresh)
        box.addLayout(
            row(label("Shared cooldown"), self.cooldown, None, label("Priority   Mute › Dim › Cut"))
        )
        self.preview = label("", wrap=True)
        self.preview.setMinimumHeight(44)
        layout.addWidget(self.preview)
        self.status = label("", "")
        layout.addWidget(self.status)
        layout.addStretch()
        self.toggle = button("Arm rules", self.arm_or_disarm, "primary")
        layout.addLayout(
            row(label("Closing disarms all rules."), None, self.toggle, button("Close", self.close))
        )

    def reading(self, at):
        w = self.service.window
        if self.service.read_at is None or w.monitor_log.stale:
            raise ValueError("Waiting for a fresh Demo reading.")
        if w.locked or w.recovery or w.closing or not w.enabled:
            raise ValueError("Demo controls unavailable.")
        demo = w.demo_enabled and not (w.live or w.addresses or w.loopback)
        return Reading(w.pair or (), w.ceiling, w.dimmed, demo, at)

    def selected(self):
        for enabled, source, threshold, action in self.rows:
            if enabled.isChecked():
                units = threshold.value() * 2
                if not units.is_integer():
                    raise ValueError("Use 0.5 dB increments.")
                yield Rule(source.currentText(), int(units), action.currentText())

    def refresh(self):
        valid = False
        try:
            # As in status publishing, the simulated state is local and does not age at idle.
            now = monotonic()
            state = self.reading(now)
            rules = tuple(self.selected())
            above = preview(rules, self.cooldown.value(), state, now)
            left, right = state.pair
            summary = "   ·   ".join(
                f"{r.source} {r.threshold / 2:g} → {r.action} ({'met' if met else 'below'})"
                for r, met in zip(rules, above)
            )
            text = f"Left {left.level / 2:.1f} dB   ·   Right {right.level / 2:.1f} dB\n{summary}"
            valid = True
        except ValueError as exc:
            text = str(exc)
            if self.engine.armed:
                self.engine.disarm("Disarmed · Check settings")
        self.preview.setText(text)
        self.status.setText(self.engine.status)
        self.editor.setEnabled(not self.engine.armed)
        self.toggle.setText("Disarm" if self.engine.armed else "Arm rules")
        self.toggle.setEnabled(valid)

    def arm_or_disarm(self):
        if self.engine.armed:
            self.engine.disarm()
        elif self.service.demo_ready():
            try:
                now = monotonic()
                self.engine.arm(self.selected(), self.cooldown.value(), self.reading(now), now)
            except ValueError as exc:
                self.engine.disarm(str(exc))
        else:
            self.engine.disarm("Disarmed · Wait for available Demo controls")
        self.refresh()

    def observed(self, result):
        if result.error:
            self.engine.disarm("Disarmed · Readback failed")
        elif self.engine.armed and result.channels:
            service = self.service
            w = service.window
            try:
                if result.live or result.channels != w.pair:
                    raise ValueError("Pair changed.")
                # A result that waited in the Qt queue must not trigger a delayed command.
                elapsed = perf_counter_ns() - w.monitor_log.begin_ns
                if not 0 <= elapsed < 500_000_000:
                    raise ValueError("Demo readback expired.")
                state = self.reading(service.read_at)
            except ValueError as exc:
                self.engine.disarm(f"Disarmed · {exc}")
            else:
                action = self.engine.observe(state, monotonic(), service.demo_ready())
                if action:
                    control, name, value = {
                        "Mute": (w.mute, "set_mute", True),
                        "Dim": (w.dim, "set_dim", True),
                        "Cut 0.5 dB": (w.down, "step", -1),
                    }[action]
                    if control.isEnabled() and (action == "Mute" or w.fader.isEnabled()):
                        w.control(name, value)
                    else:
                        self.engine.disarm("Disarmed · Control unavailable")
        self.refresh()

    def showEvent(self, event):
        self.refresh()
        super().showEvent(event)

    def hideEvent(self, event):
        self.engine.disarm()
        super().hideEvent(event)
