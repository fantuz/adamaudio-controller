"""User-initiated offline checks, isolated from the active controller and Studio."""

import json
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHeaderView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .dialogs import button, label, row
from .integrity import desktop_folder, verify_installation
from .readiness import self_test
from .reviewui import fit_dialog, populate, table


class _Result(QObject):
    ready = Signal(dict)


class _Job(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.result = _Result()

    def run(self):
        try:
            result = self.operation()
        except Exception:
            result = {}
        self.result.ready.emit(result)


class _Page(QWidget):
    def __init__(self, checks):
        super().__init__()
        self.checks = checks
        self.report = None
        self.busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)
        if checks:
            intro = "Exercise simulated controls, scene recall and stereo matching. Your current session stays unchanged."
            self.run_button = button("Run self-test", lambda: self.start(self_test), "primary")
            actions = row(self.run_button, None, label("DEMO ONLY", "pill"))
            headers = ("Result", "Check", "Observation", "ms")
        else:
            intro = "Compare local Windows or Linux desktop files with installation.json. The check reads files without repairing them."
            self.run_button = button(
                "Check installation", lambda: self.start(verify_installation), "primary"
            )
            self.run_button.setEnabled(desktop_folder() is not None)
            self.choose = button("Choose folder…", self.select)
            actions = row(self.run_button, self.choose, None)
            headers = ("Problem", "Relative file")
        layout.addWidget(label(intro, "", wrap=True))
        layout.addLayout(actions)
        prompt = "Ready to run."
        if not self.run_button.isEnabled():
            prompt = "Select a matching desktop folder. This copy has no built-in inventory."
        self.status = label(prompt, "", wrap=True)
        layout.addWidget(self.status)
        self.grid = table(headers)
        self.grid.setAccessibleName("Self-test results" if checks else "File problems")
        header = self.grid.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2 if checks else 1, QHeaderView.Stretch)
        layout.addWidget(self.grid, 1)
        caution = (
            "Not tested here · Physical devices, room acoustics, external integrations, visible flicker and screen reader output."
            if checks
            else "A local inventory detects damage. Verify the release checksum separately before installing."
        )
        layout.addWidget(label(caution, wrap=True))
        self.export = button("Export JSON…", self.save)
        self.export.setEnabled(False)
        self.notice = label("", wrap=True)
        layout.addLayout(row(self.export, self.notice, None))

    def select(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose desktop folder")
        if folder:
            self.start(lambda: verify_installation(Path(folder)))

    def start(self, operation):
        if self.busy:
            return
        self.busy = True
        self.report = None
        self.notice.clear()
        self.export.setEnabled(False)
        self.run_button.setEnabled(False)
        if not self.checks:
            self.choose.setEnabled(False)
        self.status.setText("Checking…")
        self.grid.setRowCount(0)
        job = _Job(operation)
        job.result.ready.connect(self.finish)
        QThreadPool.globalInstance().start(job)

    @Slot(dict)
    def finish(self, report):
        self.busy = False
        self.run_button.setEnabled(self.checks or desktop_folder() is not None)
        if not self.checks:
            self.choose.setEnabled(True)
        if not report:
            self.status.setText("Check could not finish. Try again or verify your download.")
            return
        self.report = report
        self.export.setEnabled(True)
        if self.checks:
            rows = [
                (r["status"], r["name"], r["detail"], f"{r['elapsed_ms']:.2f}")
                for r in report["results"]
            ]
            passed = sum(r[0] == "PASS" for r in rows)
            self.status.setText(
                f"{passed} of {len(rows)} passed  ·  {report['platform']} {report['architecture']}  ·  v{__version__}"
            )
        else:
            rows = [
                (key.title(), name)
                for key in ("missing", "changed", "unreadable")
                for name in report[key]
            ]
            count = "1 problem" if len(rows) == 1 else f"{len(rows)} problems"
            self.status.setText(
                f"{report['status'].upper()}  ·  {report['checked']} listed files  ·  {count}\n{report['advice']}"
            )
        populate(self.grid, rows, {"PASS": "#6be6bc", "FAIL": "#ff8a97"})
        self.grid.resizeRowsToContents()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.grid.rowCount():
            self.grid.resizeRowsToContents()

    def save(self):
        if not self.report:
            return
        name = "self-test" if self.checks else "installation-check"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save a new report", f"adam-{name}.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with Path(path).open("x", encoding="utf-8") as output:
                json.dump(self.report, output, indent=2)
        except FileExistsError:
            self.notice.setText("Choose a new filename.")
        except OSError:
            self.notice.setText("Cannot save. Check folder permissions.")
        else:
            self.notice.setText("Report saved.")


class Readiness(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Checks & recovery")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        layout.addLayout(
            row(label("Offline checks", "heading"), None, label(f"v{__version__}", "kicker"))
        )
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {border:1px solid #455166; border-radius:6px;}
            QTabBar::tab {background:#26313e; color:#c1ccdb; padding:8px 15px; border:2px solid transparent;}
            QTabBar::tab:selected {color:#101318; background:#6be6bc;}
            QTabBar:focus::tab:selected {border-color:#fff;}
        """)
        self.install = _Page(False)
        self.checks = _Page(True) if getattr(parent, "demo_enabled", True) else None
        if self.checks:
            self.tabs.addTab(self.checks, "Self-test")
        self.tabs.addTab(self.install, "Installation")
        layout.addWidget(self.tabs, 1)
        layout.addLayout(row(None, button("Close", self.reject)))
        fit_dialog(self, 790, 734)
        self.tabs.currentWidget().run_button.setFocus()
