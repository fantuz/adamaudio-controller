"""Select and run repeatable failure checks without attaching to a controller session."""

from threading import Event

from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QSpinBox, QVBoxLayout

from .art import GOLD, MINT, MUTED
from .diagnostics import STYLE, fill, table
from .dialogs import button, label, row
from .scenarios import CASES, MODELS, Plan, load_plan, run_plan, save_json

_FILES = "Scenario JSON (*.json)"


class _Events(QObject):
    result = Signal(object)
    complete = Signal(object)


class _Run(QRunnable):
    def __init__(self, plan):
        super().__init__()
        self.plan = plan
        self.cancel = Event()
        self.events = _Events()

    def run(self):
        try:
            report = run_plan(self.plan, cancel=self.cancel, on_result=self.events.result.emit)
        except Exception:
            report = None
        self.events.complete.emit(report)


class Scenarios(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = self.report = None
        self.setWindowTitle("Fault scenarios  ·  ADAM Controller")
        self.setStyleSheet(
            STYLE
            + """
            QSpinBox { background:#262d37; border:1px solid #39424f; padding:6px; border-radius:6px; }
            QSpinBox QLineEdit { border:0; padding:0; background:transparent; }
            QSpinBox:disabled { color:#aab8cb; }
        """
        )
        self.resize(745, 530)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(7)
        layout.addLayout(
            row(label("Fault scenarios", "heading"), None, label("LOOPBACK ONLY", "pill"))
        )
        layout.addWidget(
            label(
                "Each check uses a fresh simulated pair. A pass means the expected fault was handled.",
                wrap=True,
            )
        )
        self.model = QComboBox()
        self.model.setAccessibleName("Scenario model")
        self.model.addItems(MODELS)
        self.latency = QSpinBox()
        self.latency.setAccessibleName("Latency check delay in milliseconds")
        self.latency.setRange(5, 100)
        self.latency.setSuffix(" ms")
        self.latency.setToolTip("Right reply delay for the changing latency check.")
        self.open_button = button("Open…", self.open_file, "chip")
        self.save_button = button("Save plan…", self.save_file, "chip")
        self.all_button = button("Select all", self.select_all, "chip")
        layout.addLayout(
            row(
                label("Pair"),
                self.model,
                label("Latency"),
                self.latency,
                None,
                self.all_button,
                self.open_button,
                self.save_button,
            )
        )
        self.table = table(
            ("Run check", "Result", "Total", "Writes L / R", "Dropped"),
            (0, 95, 98, 105, 87),
        )
        self.table.setAccessibleName("Scenarios and results")
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.setMinimumHeight(136)
        layout.addWidget(self.table, 1)
        self.expected = label("", wrap=True)
        self.detail = label("", "", wrap=True)
        self.detail.setMinimumHeight(38)
        self.note = label("", wrap=True)
        for text in (self.expected, self.detail, self.note):
            layout.addWidget(text)
        self.run_button = button("Run selected", self.start, "primary")
        self.cancel_button = button("Cancel", self.cancel)
        self.export_button = button("Export results…", lambda: self.save_file(results=True))
        layout.addLayout(
            row(
                self.run_button,
                self.cancel_button,
                self.export_button,
                None,
                button("Close", self.reject),
            )
        )
        self.table.currentCellChanged.connect(self.describe)
        self.table.itemChanged.connect(self.reset_results)
        self.model.currentIndexChanged.connect(self.reset_results)
        self.latency.valueChanged.connect(self.reset_results)
        self.finished.connect(self.cancel)
        self.set_plan(Plan())

    def set_plan(self, plan):
        self.order = (*plan.cases, *(key for key in CASES if key not in plan.cases))
        with QSignalBlocker(self.table), QSignalBlocker(self.model), QSignalBlocker(self.latency):
            self.model.setCurrentText(plan.model)
            self.latency.setValue(plan.latency_ms)
            fill(self.table, [(CASES[k][0], None, None, None, None) for k in self.order])
            for index, key in enumerate(self.order):
                self.table.item(index, 0).setCheckState(
                    Qt.Checked if key in plan.cases else Qt.Unchecked
                )
            self.table.setCurrentCell(0, 0)
        self.reset_results()

    def select_all(self):
        with QSignalBlocker(self.table):
            for i in range(len(self.order)):
                self.table.item(i, 0).setCheckState(Qt.Checked)
        self.reset_results()

    def selected(self):
        return tuple(
            k for i, k in enumerate(self.order) if self.table.item(i, 0).checkState() == Qt.Checked
        )

    def plan(self):
        return Plan(self.model.currentText(), self.selected(), self.latency.value())

    def controls(self):
        ready = self.job is None
        self.model.setEnabled(ready)
        self.open_button.setEnabled(ready)
        self.all_button.setEnabled(ready)
        self.cancel_button.setEnabled(not ready)
        self.export_button.setEnabled(bool(self.report))
        self.latency.setEnabled(ready and "latency" in self.selected())
        self.save_button.setEnabled(ready and bool(self.selected()))
        self.run_button.setEnabled(ready and bool(self.selected()))
        with QSignalBlocker(self.table):
            for i in range(len(self.order)):
                cell = self.table.item(i, 0)
                flag = Qt.ItemIsUserCheckable
                cell.setFlags(cell.flags() | flag if ready else cell.flags() & ~flag)

    def reset_results(self):
        if self.job:
            return
        self.report = None
        self.observed = {}
        with QSignalBlocker(self.table):
            for i in range(len(self.order)):
                for j in range(1, 5):
                    self._cell(i, j, "—")
        self.note.setText(
            f"{len(self.selected())} checks selected. Total time includes setup and shutdown."
        )
        self.controls()
        self.describe()

    def _cell(self, i, j, value, colour=MUTED):
        cell = self.table.item(i, j)
        cell.setText(value)
        cell.setToolTip(value)
        cell.setForeground(QColor(colour))

    def describe(self):
        i = self.table.currentRow()
        if i < 0:
            return
        key = self.order[i]
        self.expected.setText("Expected   ·   " + CASES[key][1])
        self.detail.setText(
            self.observed.get(key, "Select a row to review its result after the check.")
        )

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open scenario plan", "", _FILES)
        if path:
            try:
                self.set_plan(load_plan(path))
            except (ValueError, OSError):
                self.note.setText(
                    "Could not open this plan. Choose a valid local scenario JSON file."
                )

    def save_file(self, results=False):
        name = "scenario-results.json" if results else "scenarios.json"
        path, _ = QFileDialog.getSaveFileName(self, "Choose a new file", name, _FILES)
        if path:
            try:
                save_json(path, self.report if results else self.plan().export())
            except FileExistsError:
                self.note.setText("That file already exists. Choose a new name.")
            except (ValueError, OSError):
                self.note.setText("Could not save. Choose a writable local file.")
            else:
                self.note.setText("Results exported." if results else "Scenario plan saved.")

    def start(self):
        if self.job or not self.selected():
            return
        self.reset_results()
        self.job = _Run(self.plan())
        self.job.events.result.connect(self.receive, Qt.QueuedConnection)
        self.job.events.complete.connect(self.complete, Qt.QueuedConnection)
        self.controls()
        self.next_check()
        QThreadPool.globalInstance().start(self.job)

    def next_check(self):
        done = len(self.observed)
        cases = self.job.plan.cases
        if done < len(cases):
            i = self.order.index(cases[done])
            self.table.setCurrentCell(i, 0)
            self._cell(i, 1, "Running", MINT)
            self.note.setText(
                f"Running check {done + 1} of {len(cases)} on a simulated {self.job.plan.model} pair."
            )

    def cancel(self):
        if self.job:
            self.job.cancel.set()
            self.cancel_button.setEnabled(False)
            self.note.setText("Stopping after the current check…")

    @Slot(object)
    def receive(self, line):
        key = line["case"]
        i = self.order.index(key)
        self.observed[key] = line["detail"]
        passed = line["passed"]
        self._cell(i, 1, "Pass" if passed else "Fail", MINT if passed else GOLD)
        self._cell(i, 2, f"{line['elapsed_ms']:.1f} ms")
        if line["writes"] is not None:
            self._cell(i, 3, " / ".join(map(str, line["writes"])))
            self._cell(i, 4, str(line["dropped"]))
        self.describe()
        if not self.job.cancel.is_set():
            self.next_check()

    @Slot(object)
    def complete(self, report):
        self.job = None
        self.report = report
        with QSignalBlocker(self.table):
            for i, key in enumerate(self.order):
                if key not in self.observed:
                    self._cell(i, 1, "—")
        self.controls()
        if report is None:
            self.note.setText("The scenario runner stopped unexpectedly. No report is available.")
            return
        results = report["results"]
        failed = [r for r in results if not r["passed"]]
        count = len(results)
        self.note.setText(
            f"{report['status'].title()}   ·   {count} completed   ·   {count - len(failed)} passed   ·   {len(failed)} failed."
        )
        if results:
            selected = failed[0] if failed else results[-1]
            self.table.setCurrentCell(self.order.index(selected["case"]), 0)
        self.describe()
