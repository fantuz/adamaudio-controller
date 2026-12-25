"""Review saved diagnostics in a detached dialog. No monitor or service references."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHeaderView,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
)

from .diagnosticdiff import (
    HEADERS,
    compare,
    example,
    load_reports,
    observations,
    recovery_advice,
    save,
)
from .diagnostics import STYLE
from .dialogs import button, label, row
from .reviewui import fit_dialog, populate, table


class DiagnosticComparison(QDialog):
    def __init__(self, parent, *, demo=False):
        super().__init__(parent)
        self.setWindowTitle("Compare diagnostics  ·  ADAM Controller")
        self.before = {}
        self.after = {}
        self.simulated = False
        layout = QVBoxLayout(self)
        layout.setSpacing(5)
        self.caption = label("Saved diagnostics", "heading")
        layout.addLayout(row(self.caption, None, label("OFFLINE", "kicker")))
        self.load_before = button("Before…", lambda: self.load("before"))
        self.load_after = button("After…", lambda: self.load("after"))
        self.swap = button("Swap", self.reverse)
        self.demo = button("Example", self.show_example)
        self.demo.setVisible(demo)
        self.history = button("History…", self.show_history)
        layout.addLayout(
            row(self.load_before, self.load_after, self.swap, self.history, None, self.demo)
        )
        self.sources = label("", wrap=True)
        layout.addWidget(self.sources)
        self.changed = QCheckBox("Hide identical rows")
        self.changed.toggled.connect(self.refresh)
        self.summary = label("")
        layout.addLayout(row(self.changed, None, self.summary))
        self.grid = table(HEADERS)
        self.grid.setAccessibleName("Before and after diagnostic observations")
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.grid.horizontalHeader().setStretchLastSection(True)
        self.grid.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.setMinimumHeight(85)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(STYLE)
        self.tabs.setAccessibleName("Diagnostic review")
        self.tabs.addTab(self.grid, "Comparison")
        self.advice = QPlainTextEdit()
        self.advice.setReadOnly(True)
        self.advice.setAccessibleName("Recovery guidance for saved reports")
        self.advice.setTabChangesFocus(True)
        self.tabs.addTab(self.advice, "Next steps")
        layout.addWidget(self.tabs, 3)
        self.context = QPlainTextEdit()
        self.context.setReadOnly(True)
        self.context.setAccessibleName("Interpretation and limitations")
        self.context.setTabChangesFocus(True)
        self.context.setMinimumHeight(58)
        self.context.setStyleSheet("background:#171d26;color:#e7edf8;border:1px solid #475468")
        self.advice.setStyleSheet(self.context.styleSheet())
        self.tabs.addTab(self.context, "Context")
        self.notice = label("", wrap=True)
        self.export = button("Export CSV…", self.save)
        layout.addWidget(self.notice)
        actions = row(button("Clear", self.clear), None, self.export, button("Close", self.reject))
        layout.addLayout(actions)
        fit_dialog(self, 900, 615)
        self.refresh()

    def show_history(self):
        from .networkhistoryui import History

        view = History(self, not self.demo.isHidden())
        view.exec()
        view.deleteLater()

    def clear(self):
        self.before, self.after = {}, {}
        self.tabs.setCurrentIndex(0)
        self.simulated = False
        self.refresh()

    def reverse(self):
        self.before, self.after = self.after, self.before
        self.refresh()

    def show_example(self):
        if self.demo.isHidden():
            return
        self.before, self.after = example()
        self.simulated = True
        self.refresh()

    def load(self, side):
        paths, _ = QFileDialog.getOpenFileNames(self, f"Choose {side} reports", "", "JSON (*.json)")
        if not paths:
            return
        try:
            reports = load_reports(paths)
        except (OSError, ValueError):
            self.notice.setText(
                "Import failed. Select valid files of different types, up to 1 MiB each. Previous selection kept."
            )
            return
        if self.simulated:
            self.clear()
        if side == "before":
            self.before = reports
        else:
            self.after = reports
        self.refresh()

    def refresh(self):
        self.caption.setText("Example diagnostics" if self.simulated else "Saved diagnostics")
        lines = []
        for name, reports in (("Before", self.before), ("After", self.after)):
            names = ", ".join(sorted(reports)) or "No files"
            lines.append(f"{name} · {names}")
        self.sources.setText("\n".join(lines))
        rows = compare(self.before, self.after)
        suggestions = recovery_advice(self.before, self.after)
        self.advice.setPlainText("\n\n".join(suggestions))
        self.tabs.setTabEnabled(1, bool(suggestions))
        self.swap.setEnabled(bool(rows))
        self.export.setEnabled(bool(self.before and self.after))
        shown = [r for r in rows if not self.changed.isChecked() or r[-1] != "Same"]
        populate(self.grid, shown)
        self.summary.setText(f"{len(shown)} of {len(rows)} rows")
        notes = []
        if not rows:
            notes.append(
                "Select LAN details, Network health or Services & Security files together. "
                "Match observation periods and monitor slots yourself. Reports omit identities."
            )
        for side, group in (("Before", self.before), ("After", self.after)):
            notes.extend(f"{side} · {line}" for line in observations(group))
        if any(r[-1] == "Incompatible" for r in rows):
            notes.append("Network modes differ. Changes cannot be calculated across modes.")
        notes.append(
            "Counts depend on session duration. Field detection covers only retained changes. "
            "Search, direct reads and local services are independent. Their results may come from different times or targets."
        )
        self.context.setPlainText("\n".join(notes))
        self.notice.setText(
            "Change is After minus Before. CSV includes unchanged rows."
            if rows
            else "Choose up to three JSON reports per period, one of each type. See Context."
        )

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export all diagnostic observations",
            "diagnostic-comparison.csv",
            "CSV (*.csv)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            save(path, self.before, self.after, simulated=self.simulated)
        except FileExistsError:
            self.notice.setText("File exists. Choose a new name.")
        except (ValueError, OSError):
            self.notice.setText("Cannot write the comparison. Choose another folder.")
        else:
            self.notice.setText("Saved all rows. No filenames or addresses included.")
