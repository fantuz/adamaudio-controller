"""Two file-only comparisons. No controller session, persistent preferences or device calls."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import audit, backup, vendor
from .art import GOLD, MINT
from .diagnostics import STYLE, fill, table
from .dialogs import button, label, row
from .presets import SIDES


class ComparisonPage(QWidget):
    def __init__(self, firmware=False, *, demo_enabled=True):
        super().__init__()
        self.firmware = firmware
        self.demo_enabled = demo_enabled
        self.example_mode = False
        self.sources = [None, None]
        self.report = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)
        if firmware:
            self.keys = ("Before", "After")
            intro = "Compare two AES70 Explorer JSON exports of the same monitor before and after an update. Redacted exports work."
            groups = ("Firmware", "Settings", "Capabilities", "Reads")
        else:
            self.keys = ("ADAM Control", "Controller")
            intro = "Compare an ADAM Control system JSON with an ADAM Controller stereo preset or single panel backup."
            groups = SIDES
        layout.addWidget(label(intro, wrap=True))
        self.badge = label("", "pill")
        self.example = button("Load example", self.demo, "chip")
        self.first = button(f"Open {self.keys[0]}…", lambda: self.browse(0))
        self.second = button(f"Open {self.keys[1]}…", lambda: self.browse(1))
        layout.addLayout(row(self.first, self.second, None, self.example, self.badge))
        self.inputs = label("", wrap=True)
        layout.addWidget(self.inputs)
        self.summary = label("", "metric", wrap=True)
        layout.addWidget(self.summary)
        self.group = QComboBox()
        self.group.setAccessibleName("Audit category")
        self.group.addItems(("All rows", *groups))
        self.group.currentIndexChanged.connect(self.render_table)
        self.differences = QCheckBox("Differences only")
        self.differences.setChecked(firmware)
        self.differences.toggled.connect(self.render_table)
        controls = row(self.group, self.differences, None)
        if firmware:
            self.reverse = button("Swap files", self.swap, "chip")
            controls.addWidget(self.reverse)
        else:
            self.profile = QComboBox()
            self.profile.addItems(("Flat", "Manual"))
            self.profile.setAccessibleName("ADAM Control profile")
            self.profile.currentIndexChanged.connect(self.render)
            self.side = QComboBox()
            self.side.addItems(("Backup position…", *SIDES))
            self.side.setAccessibleName("Backup position")
            self.side.currentIndexChanged.connect(self.render)
            controls.addWidget(self.profile)
            controls.addWidget(self.side)
        layout.addLayout(controls)
        self.grid = table(["Category", "Field", *self.keys, "Result"], [112, 167, 0, 0, 132])
        self.grid.setAccessibleName("Comparison results")
        layout.addWidget(self.grid, 1)
        self.context = label("", wrap=True)
        layout.addWidget(self.context)
        self.notice = label("", wrap=True)
        self.save = button("Export report…", self.export, "primary")
        self.save.setToolTip("Save every row, excluding names, paths, addresses and serials.")
        bottom = row(self.notice, self.save, button("Close", self.close_dialog))
        bottom.setStretch(0, 1)
        layout.addLayout(bottom)
        self.example.setVisible(self.demo_enabled)
        if self.demo_enabled:
            self.demo()
        else:
            self.render()

    def close_dialog(self):
        self.window().close()

    def reset_filters(self):
        self.group.setCurrentIndex(0)
        self.differences.setChecked(self.firmware)

    def demo(self):
        if not self.demo_enabled:
            return
        self.example_mode = True
        self.sources = list(audit.firmware_example() if self.firmware else audit.profile_example())
        self.reset_filters()
        if not self.firmware:
            self.profile.setCurrentIndex(0)
            self.side.setCurrentIndex(0)
        self.render()

    def browse(self, index):
        path, _ = QFileDialog.getOpenFileName(
            self, f"Open {self.keys[index]} JSON", "", "JSON (*.json)"
        )
        if not path:
            return
        loader = (
            audit.load_evidence if self.firmware else (vendor.load, audit.load_controller)[index]
        )
        try:
            source = loader(path)
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "File unavailable."
            self.notice.setText(
                f"Could not open {self.keys[index]}. {reason} Previous view retained."
            )
            return
        if self.example_mode:
            self.sources = [None, None]
            self.example_mode = False
        self.sources[index] = source
        self.reset_filters()
        if not self.firmware:
            if index == 1:
                self.side.setCurrentIndex(0)
            elif source.mode in ("Flat", "Manual"):
                self.profile.setCurrentText(source.mode)
        self.render()

    def swap(self):
        self.sources.reverse()
        self.render()

    def caption(self, value):
        if value is None:
            return "Choose a file"
        if self.firmware:
            source = "Demo" if value.simulated else value.transport.upper()
            return f"{source} {value.model}  {value.captured.isoformat(' ', timespec='minutes')}"
        if isinstance(value, vendor.Layout):
            mode = value.mode if value.mode in ("Flat", "Manual") else "Other"
            count = len(value.devices)
            positions = "position" if count == 1 else "positions"
            return f"{count} {positions} · saved mode {mode}"
        if isinstance(value, backup.Profile):
            return f"{value.model} panel backup"
        return "Stereo preset"

    def render(self):
        self.report = None
        self.notice.setText("Export includes all rows. Names, addresses and serials are excluded.")
        self.context.clear()
        self.badge.setText("DEMO EXAMPLE" if self.example_mode else "LOCAL FILES")
        self.badge.setToolTip(
            "Examples use invented settings. Opening a file replaces the example."
            if self.example_mode
            else "Choose local files for comparison."
        )
        self.inputs.setText(
            "    /    ".join(
                f"{key}  ·  {self.caption(source)}" for key, source in zip(self.keys, self.sources)
            )
        )
        single = isinstance(self.sources[1], backup.Profile)
        if self.firmware:
            self.reverse.setEnabled(all(self.sources))
        else:
            self.side.setVisible(single)
        if None in self.sources:
            self.summary.setText(f"Open {self.keys[self.sources.index(None)]} to compare.")
        elif single and not self.side.currentIndex():
            self.summary.setText("Choose Left or Right for this single panel backup.")
        else:
            try:
                if self.firmware:
                    self.report = audit.compare_firmware(*self.sources)
                else:
                    self.report = audit.compare_profiles(
                        *self.sources,
                        self.profile.currentText(),
                        self.side.currentText() if single else "Left",
                        simulated=self.example_mode,
                    )
            except ValueError as exc:
                self.summary.setText(str(exc))
            if self.report:
                self.summary.setText(self.report.summary)
                self.context.setText(self.report.context)
        for widget in (self.save, self.group, self.differences):
            widget.setEnabled(bool(self.report))
        self.render_table()

    def render_table(self):
        rows = self.report.rows if self.report else ()
        if self.group.currentIndex():
            rows = [r for r in rows if r.group == self.group.currentText()]
        if self.differences.isChecked():
            rows = [
                r
                for r in rows
                if r.result not in ("Same", "Controller", "ADAM Control", "Reference only")
            ]
        fill(self.grid, [(r.group, r.item, r.before, r.after, r.result) for r in rows])
        for i, item in enumerate(rows):
            if item.result in ("Same", "Controller", "ADAM Control", "Reference only"):
                color = MINT if item.result == "Same" else None
            else:
                color = GOLD
            if color:
                self.grid.item(i, 4).setForeground(QColor(color))
        if self.report and not rows:
            fill(self.grid, [("No rows", "Check filters", None, None, None)])

    def export(self):
        if not self.report:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save a new redacted report",
            f"{self.report.kind}-audit.json",
            "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            self.report.save(path)
        except FileExistsError:
            self.notice.setText("Choose a new file name. Existing files are protected.")
        except OSError:
            self.notice.setText("Could not save the report. Choose another location.")
        else:
            self.notice.setText("Saved all rows in a redacted JSON report.")


class AuditDialog(QDialog):
    def __init__(self, owner=None):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Profiles and firmware audit  ·  ADAM Controller")
        self.setModal(True)
        self.resize(925, 680)
        self.setMinimumSize(750, 545)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        layout.addLayout(
            row(
                label("Profiles and firmware audit", "heading"),
                None,
                label("OFFLINE  ·  READ ONLY", "pill"),
            )
        )
        self.tabs = QTabWidget()
        demo_enabled = getattr(owner, "demo_enabled", True)
        self.profiles = ComparisonPage(demo_enabled=demo_enabled)
        self.firmware = ComparisonPage(True, demo_enabled=demo_enabled)
        self.tabs.addTab(self.profiles, "ADAM Control profiles")
        self.tabs.addTab(self.firmware, "Firmware before / after")
        layout.addWidget(self.tabs, 1)
