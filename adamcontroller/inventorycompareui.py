"""Side-by-side historical evidence. This window never requests a device read."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .inventorydiff import (
    NOTICE,
    compare_reports,
    describe_reading,
    save_comparison,
    version_text,
)
from .inventoryfile import load_report

_TABS = """
QTabWidget::pane { border: 0; margin-top: 4px; }
QTabBar::tab {
  color: #bac7d7; background: #1b2029; padding: 7px 16px;
  border: 2px solid transparent; border-bottom-color: #39424f;
}
QTabBar::tab:hover { background: #262d37; }
QTabBar::tab:selected { color: #6be6bc; border-bottom-color: #6be6bc; }
QTabBar:focus::tab:selected { border-color: #a5d9ff; }
QScrollArea, QWidget#comparisonSlot { background: #101318; border: 0; }
QLabel#comparisonSummary { color: #edf2f9; font-weight: 600; }
"""


class _Slot(QWidget):
    def __init__(self, number):
        super().__init__()
        self.setObjectName("comparisonSlot")
        self.setAttribute(Qt.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 7, 0, 4)
        self.summary = label("", "comparisonSummary", wrap=True)
        layout.addWidget(self.summary)
        frame, box = card()
        box.setContentsMargins(12, 10, 12, 10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.cells = {}
        for col, name in enumerate(("Before", "After"), 1):
            grid.setColumnStretch(col, 1)
            grid.addWidget(label(name.upper(), "kicker"), 0, col)
            for index, field in enumerate(("Observation", "Application", "Bootloader #0"), 1):
                if col == 1:
                    grid.addWidget(label(field), index, 0)
                cell = label("", "", wrap=True)
                cell.setAccessibleName(f"Slot {number} {name} {field}")
                self.cells[name.lower(), index] = cell
                grid.addWidget(cell, index, col)
        box.addLayout(grid)
        layout.addWidget(frame)
        self.reason = label("", wrap=True)
        layout.addWidget(self.reason)
        layout.addStretch()

    def display(self, index, before, after, result):
        for key, source in (("before", before), ("after", after)):
            item = source["slots"][index] if source and index < len(source["slots"]) else None
            values = (
                describe_reading(item, source["replay"]) if source else "Choose a report",
                version_text(item, "application"),
                version_text(item, "bootloader"),
            )
            for pos, value in enumerate(values, 1):
                cell = self.cells[key, pos]
                if cell.text() != value:
                    cell.setText(value)
        if result:
            text = (
                f"Application · {result['application'].title()}      "
                f"Bootloader · {result['bootloader'].title()}"
            )
            reason = result["reason"]
            if "unknown" in (result["application"], result["bootloader"]):
                reason += ". A comparison needs a valid value on both sides."
        else:
            text = "Choose both readings to compare"
            reason = "Use anonymous inventory JSON files exported from v2.7.0 or later."
        if text != self.summary.text():
            self.summary.setText(text)
        if reason != self.reason.text():
            self.reason.setText(reason)


class ComparisonDialog(QDialog):
    def __init__(self, owner, current=None):
        super().__init__(owner)
        self.setWindowTitle("Compare firmware reports  ·  ADAM Controller")
        self.resize(720, 490)
        self.current = current
        self.baseline = self.saved_after = self.report = None
        self.follow = current is not None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addLayout(
            row(label("Compare firmware", "heading"), None, label("READ ONLY", "pill"))
        )
        layout.addWidget(label(NOTICE, wrap=True))
        self.before = button("Open before…", lambda: self.choose(True))
        self.after = button("Open after…", lambda: self.choose(False))
        self.use_current = button("Use current", self.resume)
        self.use_current.setVisible(self.follow)
        layout.addLayout(row(self.before, self.after, self.use_current, None))
        self.mode = label("", wrap=True)
        layout.addWidget(self.mode)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(_TABS)
        self.tabs.setAccessibleName("Compared firmware slots")
        self.pages = []
        for number in (1, 2):
            page = _Slot(number)
            self.pages.append(page)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.tabs.addTab(scroll, f"Slot {number}")
        layout.addWidget(self.tabs, 1)
        self.notice = label("", wrap=True)
        layout.addWidget(self.notice)
        self.export = button("Export comparison…", self.save, "primary")
        self.close_button = button("Close", self.reject)
        layout.addLayout(row(None, self.export, self.close_button))
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.render)
        self.finished.connect(self.timer.stop)
        self.render()
        self.before.setFocus()

    def choose(self, before):
        side = "before" if before else "after"
        path, _ = QFileDialog.getOpenFileName(self, f"Open {side} inventory", "", "JSON (*.json)")
        if not path:
            return
        try:
            doc = load_report(path)
        except (OSError, ValueError) as exc:
            self.notice.setText(f"{exc} Selection unchanged.")
            return
        if before:
            self.baseline = doc
        else:
            self.saved_after = doc
            self.follow = False
        self.notice.clear()
        self.render()

    def resume(self):
        if self.current is not None:
            self.follow = True
            self.saved_after = None
            self.notice.clear()
            self.render()

    def render(self):
        before = self.baseline
        after = self.current.report() if self.follow else self.saved_after
        self.use_current.setEnabled(not self.follow)
        if self.follow and not self.timer.isActive():
            self.timer.start()
        elif not self.follow:
            self.timer.stop()
        source = "Current inventory" if self.follow else "Saved report" if after else "Choose file"
        mode = "Saved report" if before else "Choose file"
        info = f"Before · {mode}     After · {source}     Saved ages are fixed at export."
        if self.mode.text() != info:
            self.mode.setText(info)
        self.report = compare_reports(before, after) if before and after else None
        count = max(len(doc["slots"]) if doc else 1 for doc in (before, after))
        if self.tabs.isTabVisible(1) != (count == 2):
            self.tabs.setTabVisible(1, count == 2)
        for index in range(count):
            result = self.report["slots"][index] if self.report else None
            self.pages[index].display(index, before, after, result)
        self.export.setEnabled(self.report is not None)

    def save(self):
        if not self.report:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save a new anonymous comparison",
            "firmware-comparison.json",
            "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        self.render()  # A current reading can expire in the file chooser.
        try:
            save_comparison(path, self.report)
        except FileExistsError:
            self.notice.setText("Choose a new file name. Existing files are protected.")
        except OSError:
            self.notice.setText("Could not save the comparison. Choose another location.")
        else:
            self.notice.setText("Saved a comparison of the readings shown at export.")


def show_comparison(owner, current=None):
    dialog = ComparisonDialog(owner, current)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
