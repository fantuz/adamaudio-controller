"""Offline snapshot viewer."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
)

from .art import GOLD, MINT
from .desktopcontrols import ChoiceBox
from .diagnostics import STYLE, fill, table
from .dialogs import button, card, label, row
from .reports import CATEGORIES, compare_reports, identity_match, load_snapshot


class Comparison(QDialog):
    """View two reports locally. Never contacts a monitor or restores a setting."""

    def __init__(self, parent, current=None):
        super().__init__(parent)
        self.setWindowTitle("Compare snapshots  ·  ADAM Controller")
        self.setModal(True)
        self.setStyleSheet(
            STYLE
            + """
            QTableWidget QScrollBar:vertical { background:#181d25; width:10px; }
            QTableWidget QScrollBar::handle:vertical { background:#485466; border-radius:4px; min-height:24px; }
            QTableWidget QScrollBar::add-line:vertical, QTableWidget QScrollBar::sub-line:vertical { height:0; }
            QTableWidget QScrollBar::add-page:vertical, QTableWidget QScrollBar::sub-page:vertical { background:none; }
        """
        )
        self.setMinimumSize(735, 480)
        self.resize(950, 665)
        self.reports = [None, current.export(private=True) if current is not None else None]
        self.current = self.reports[1]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        flag = label("OFFLINE", "pill")
        flag.setStyleSheet("background:#203a35;color:#6be6bc;")
        self.swap = button("Swap A / B", self.reverse)
        layout.addLayout(row(label("Compare snapshots", "heading"), flag, None, self.swap))
        choices = QHBoxLayout()
        self.captions = []
        for i, title in enumerate(("A   /   BASELINE OR LEFT", "B   /   COMPARISON OR RIGHT")):
            frame, box = card()
            caption = label("")
            self.captions.append(caption)
            box.addLayout(
                row(label(title, "kicker"), None, button("Open JSON…", lambda i=i: self.choose(i)))
            )
            box.addWidget(caption)
            choices.addWidget(frame, 1)
        layout.addLayout(choices)
        self.summary = label("", "", wrap=True)
        self.summary.setMinimumHeight(33)
        layout.addWidget(self.summary)
        self.category = ChoiceBox("Settings category")
        self.category.addItems(["All categories", *CATEGORIES])
        self.search = QLineEdit()
        self.search.setObjectName("filter")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search settings, readings or object numbers")
        self.changed = QCheckBox("Differences only")
        self.changed.setChecked(True)
        layout.addLayout(row(self.category, self.search, self.changed))
        self.table = table(["Category", "Item", "A", "B", "Result"], [102, 0, 0, 0, 115])
        layout.addWidget(self.table, 1)
        self.visible_count = label("")
        self.use_current = button("Use current for B", self.restore_current)
        layout.addLayout(
            row(self.visible_count, None, self.use_current, button("Close", self.reject))
        )
        self.category.currentIndexChanged.connect(self.apply_filter)
        self.search.textChanged.connect(self.apply_filter)
        self.changed.toggled.connect(self.apply_filter)
        self.refresh()

    def choose(self, i):
        path, _ = QFileDialog.getOpenFileName(self, "Open snapshot " + "AB"[i], "", "JSON (*.json)")
        if not path:
            return
        try:
            report = load_snapshot(path)
        except (OSError, ValueError):
            self.summary.setText(
                f"Could not open {'AB'[i]}. Select an explorer JSON file up to 8 MiB. The previous selection is unchanged."
            )
            return
        self.reports[i] = report
        self.refresh()

    def reverse(self):
        self.reports.reverse()
        self.refresh()

    def restore_current(self):
        self.reports[1] = self.current
        self.refresh()

    def refresh(self):
        first, second = self.reports
        ready = all(self.reports)
        loaded = first or second
        for i, report in enumerate(self.reports):
            caption = "Choose an exported snapshot"
            if report is not None:
                origin = "Current" if report is self.current else "File"
                kind = "Demo" if report["simulated"] else "LAN"
                time = report["started"][:19].replace("T", " ")
                status = f"{len(report['objects'])} objects"
                if report.get("notices") or report["enumeration"] in ("Unavailable", "Partial"):
                    status = "Partial read"
                caption = f"{origin}  ·  {kind}  ·  {time} UTC  ·  {status}"
            self.captions[i].setText(caption)
        self.use_current.setVisible(
            self.current is not None and all(r is not self.current for r in self.reports)
        )
        self.category.setEnabled(bool(loaded))
        self.search.setEnabled(bool(loaded))
        self.changed.setEnabled(ready)
        self.swap.setEnabled(any(self.reports))
        self.rows = []
        differences = False
        if ready:
            self.rows = compare_reports(first, second)
            identity = {
                True: "Same serial",
                False: "Different serials",
                None: "Serial match unknown",
            }[identity_match(first, second)]
            changed = sum(item["status"] == "Changed" for item in self.rows)
            same = sum(item["status"] == "Same" for item in self.rows)
            missing = len(self.rows) - changed - same
            self.summary.setText(
                f"{changed} changed   ·   {missing} missing   ·   {same} unchanged   ·   {identity}"
            )
            differences = bool(changed + missing)
        elif loaded:
            # One report can also be viewed offline without suggesting that the
            # user has removed settings from the missing side.
            self.rows = compare_reports(loaded, loaded)
            for item in self.rows:
                item["before" if not first else "after"] = None
                item["status"] = "Preview"
            self.summary.setText(
                "Open snapshot B to compare it with A."
                if first
                else "Open snapshot A to compare it with B."
            )
        else:
            self.summary.setText(
                "Compare settings across time or between monitors. Names, serial numbers, roles and addresses stay hidden."
            )
        fill(
            self.table,
            [(r["category"], r["field"], r["before"], r["after"], r["status"]) for r in self.rows],
        )
        for i, item in enumerate(self.rows):
            if ready:
                self.table.item(i, 4).setForeground(
                    QColor(MINT if item["status"] == "Same" else GOLD)
                )
        self.changed.setChecked(differences)
        self.apply_filter()

    def apply_filter(self):
        term = self.search.text().strip().casefold()
        visible = 0
        for i, item in enumerate(self.rows):
            hide = (
                (self.changed.isChecked() and item["status"] == "Same")
                or (
                    self.category.currentIndex() > 0
                    and self.category.currentText() != item["category"]
                )
                or (bool(term) and not any(term in (v or "").casefold() for v in item.values()))
            )
            self.table.setRowHidden(i, hide)
            visible += not hide
        if not self.rows:
            self.visible_count.setText("Both private and redacted reports are supported.")
        elif visible:
            count = "1 row" if visible == 1 else f"{visible} rows"
            self.visible_count.setText(
                f"{count} shown   ·   Missing values may reflect incomplete reads. Limits use raw units."
            )
        else:
            self.visible_count.setText("No matching rows. Clear search or change the filters.")
