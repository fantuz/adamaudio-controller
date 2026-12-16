"""Modal dashboard for a single explicit, read-only OCA snapshot."""

import html
import json
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .art import GOLD, MINT, MUTED
from .dialogs import button, card, label, row
from .explorer import EXTRA_CONTROLS
from .firmware import FIRMWARE_FIELDS
from .searchretry import SearchRetry
from .session import endpoint

STYLE = """
QLineEdit#filter { color:#edf2f9; background:#1b2029; border:1px solid #39424f;
  border-radius:6px; padding:7px 10px; }
QLineEdit#filter:focus { border-color:#6be6bc; }
QTableWidget { background:#181d25; alternate-background-color:#1d232c;
  border:0; selection-background-color:#295247; selection-color:#edf2f9; font-size:13px; }
QHeaderView::section { background:#282f3a; color:#bcc9d8; border:0; padding:6px; font-size:12px; }
QTabWidget::pane { border: 0; margin-top:8px; }
QTabBar::tab { color:#aab8cb; background:#1b2029; padding:8px 13px;
  border-bottom:2px solid #35404f; }
QTabBar::tab:selected { color:#6be6bc; border-bottom:2px solid #6be6bc; }
QTabBar::tab:hover { background:#262e38; }
QLabel#metric { font-size:17px; font-weight:600; }
QTableWidget::item { padding-left:4px; }
"""


def table(headers, widths):
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.SingleSelection)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.verticalHeader().hide()
    view.verticalHeader().setMinimumSectionSize(25)
    view.verticalHeader().setDefaultSectionSize(27)
    header = view.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for i, width in enumerate(widths):
        if width:
            view.setColumnWidth(i, width)
        else:
            header.setSectionResizeMode(i, QHeaderView.Stretch)
    return view


def fill(view, rows):
    view.clearContents()
    view.setRowCount(len(rows))
    for i, cells in enumerate(rows):
        for j, value in enumerate(cells):
            text = str(value) if value is not None and value != "" else "—"
            item = QTableWidgetItem(text)
            item.setToolTip("<span>" + html.escape(text[:1024]) + "</span>")
            if text in ("Matched", "OK", "Valid"):
                item.setForeground(QColor(MINT))
            elif text in (
                "Undecoded",
                "Unsupported",
                "Rejected",
                "Invalid",
                "Error",
                "Timeout",
                "Mismatch",
                "Network error",
                "Unconfirmed",
                "Invalid reading",
                "Unavailable",
            ):
                item.setForeground(QColor(GOLD))
            elif text == "—":
                item.setForeground(QColor(MUTED))
            view.setItem(i, j, item)
    view.scrollToTop()


class Diagnostics(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("AES70 explorer  ·  ADAM Controller")
        self.owner = owner
        self.setModal(True)
        self.setStyleSheet(STYLE)
        self.resize(910, 680)
        self.setMinimumSize(730, 535)
        self.cancel = Event()
        self.report = None
        self.running = ""
        self.targets = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(11)
        self.flag = label("READ ONLY", "pill")
        self.flag.setStyleSheet("background:#203a35;color:#6be6bc;")
        self.mode = label("", "kicker")
        layout.addLayout(row(label("AES70 explorer", "heading"), self.flag, None, self.mode))
        self.target = QComboBox()
        self.target.setEditable(True)
        self.target.setInsertPolicy(QComboBox.NoInsert)
        self.target.lineEdit().setPlaceholderText("Select a monitor or enter IPv4[:port]")
        self.target.setMinimumWidth(230)
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        if owner.addresses:
            sides = getattr(owner, "sides", None)
            for i, addr in enumerate(owner.addresses):
                side = "Monitor" if len(owner.addresses) == 1 else ("Left", "Right")[i]
                self.add_target(addr, sides[i] if sides and i < len(sides) else side)
        for i, side in enumerate(("Left", "Right")):
            text = f"Demo  ·  {side} monitor"
            self.targets[text] = i
            self.target.addItem(text)
        self.find = button("Find monitors", self.search)
        self.read = button("Read monitor", self.start, "primary")
        self.stop = button("Cancel", self.cancel.set)
        self.stop.hide()
        select = QHBoxLayout()
        select.addWidget(self.target, 1)
        for b in (self.find, self.read, self.stop):
            select.addWidget(b)
        layout.addLayout(select)
        self.notice = label(
            "Find a monitor or enter an address. Reading a live monitor leaves the controller locked.",
            wrap=True,
        )
        self.notice.setMinimumHeight(32)
        layout.addWidget(self.notice)
        self.metrics = []
        stats = QHBoxLayout()
        for key in ("EXT TRIM", "OBJECTS", "DECODED REPLIES", "MEDIAN RTT"):
            frame, box = card()
            box.setContentsMargins(13, 10, 13, 10)
            box.setSpacing(5)
            box.addWidget(label(key, "kicker"))
            field = label("—", "metric")
            box.addWidget(field)
            self.metrics.append(field)
            stats.addWidget(frame, 1)
        layout.addLayout(stats)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        summary = QWidget()
        status = QHBoxLayout(summary)
        status.setContentsMargins(0, 0, 0, 0)
        self.info = table(["Device", "Reported value"], [158, 0])
        self.controls = table(["Monitor setting", "Reported value"], [157, 0])
        status.addWidget(self.info)
        status.addWidget(self.controls)
        self.tabs.addTab(summary, "Overview")
        self.objects = table(
            ["Object", "Parent", "Role", "Class", "Class ID", "Ver."], [104, 100, 0, 197, 130, 52]
        )
        self.sensors = table(
            ["Object", "Role", "State", "Law", "Sensor reading"], [103, 180, 110, 99, 0]
        )
        self.log = table(
            ["Object", "ID", "Getter", "Result", "RTT", "Response"], [105, 50, 156, 113, 81, 0]
        )
        for w, title in (
            (self.objects, "Objects"),
            (self.sensors, "Sensors"),
            (self.log, "Requests"),
        ):
            self.tabs.addTab(w, title)
        self.filter = QLineEdit()
        self.filter.setObjectName("filter")
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText("Filter by role, class, object number or result")
        self.filter.textChanged.connect(self.apply_filter)
        layout.addWidget(self.filter)
        self.detail = QLineEdit()
        self.detail.setObjectName("filter")
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select a request to inspect the reply bytes.")
        self.log.currentCellChanged.connect(self.request_detail)
        layout.addWidget(self.detail)
        self.hint = label("", wrap=True)
        self.hint.setMinimumHeight(29)
        layout.addWidget(self.hint)
        self.full = QCheckBox("Include identifying data and reply bytes")
        self.full.setToolTip(
            "Off by default. Full exports can include the IP, serial number, names, roles and response bytes."
        )
        self.save = button("Export JSON…", self.export)
        self.done_button = button("Close", self.reject)
        self.compare = button("Compare…", self.compare_snapshot)
        layout.addLayout(row(self.full, None, self.compare, self.save, self.done_button))
        self.tabs.currentChanged.connect(self.tab_changed)
        self.retry = SearchRetry(self, self.search, self.notice)
        self.target.currentTextChanged.connect(self.retry.cancel)
        self.target.currentTextChanged.connect(self.reset)
        self.reset()
        self.tab_changed()

    def compare_snapshot(self):
        from .comparison import Comparison

        dialog = Comparison(self, self.report)
        dialog.exec()
        dialog.deleteLater()

    def add_target(self, addr, name):
        text = f"{addr}  ·  {name}"
        if text not in self.targets:
            self.targets[text] = addr
            self.target.addItem(text)
        return text

    def reset(self):
        self.report = None
        self.save.setEnabled(False)
        self.compare.setEnabled(False)
        self.detail.clear()
        self.full.setChecked(False)
        self.mode.setText("")
        for w in self.metrics:
            w.setText("—")
        for view in (self.info, self.controls, self.objects, self.sensors, self.log):
            fill(view, [])
        for i, name in enumerate(("Objects", "Sensors", "Requests"), 1):
            self.tabs.setTabText(i, name)
        self.filter.clear()
        self.notice.setText(
            "Select one monitor or type its IP address. Taking a snapshot locks any active stereo controls."
        )

    def request_detail(self, row, *_):
        self.detail.clear()
        if self.report and 0 <= row < len(self.report.requests):
            q = self.report.requests[row]
            length = "" if q.bytes_received is None else f"  ·  {q.bytes_received} bytes"
            text = f"{q.ono}  ·  {q.getter}  ·  {q.detail}{length}"
            if q.response_hex:
                text += "  ·  " + q.response_hex
            self.detail.setText(text)
            self.detail.setCursorPosition(0)

    def tab_changed(self):
        index = self.tabs.currentIndex()
        self.filter.setVisible(index != 0)
        self.detail.setVisible(index == 3)
        self.hint.setText(
            (
                "Ext trim is a gain setting. It only applies in Ext voicing. Actual listening level needs a calibrated microphone.",
                "The list comes from the root block. Unknown classes keep their numeric ID. Parent 100 is the root.",
                "Only advertised sensors appear here. A dB reading has no assumed reference. An empty list cannot rule out internal sensors.",
                "Each row is one getter. RTT is the reply time. Select a row for details. Missing values are never treated as zero.",
            )[index]
        )
        self.filter.clear()
        self.apply_filter()

    def apply_filter(self):
        view = self.tabs.currentWidget()
        if view not in (self.objects, self.sensors, self.log):
            return
        search = self.filter.text().strip().casefold()
        for i in range(view.rowCount()):
            view.setRowHidden(
                i,
                bool(search)
                and not any(
                    search in view.item(i, j).text().casefold() for j in range(view.columnCount())
                ),
            )

    def working(self, action):
        self.running = action
        for b in (self.target, self.find, self.read, self.done_button):
            b.setEnabled(not action)
        self.stop.setVisible(action == "inspect")
        self.save.setEnabled(not action and self.report is not None)
        self.compare.setEnabled(not action and self.report is not None)

    def search(self, retry=False):
        if self.owner.dispatch("discover", "retry" if retry else "first"):
            self.reset()
            self.working("discover")
            self.retry.begin(retry)

    def start(self):
        self.retry.cancel()
        text = self.target.currentText().strip()
        value = self.targets.get(text, text)
        if isinstance(value, str):
            try:
                endpoint(value)
            except ValueError:
                self.notice.setText(
                    "Choose a monitor or enter one IPv4 address with an optional UDP port."
                )
                return
        self.cancel.clear()
        if self.owner.dispatch("inspect", (value, self.cancel)):
            self.reset()
            self.working("inspect")
            self.notice.setText("Reading device settings, object membership and available sensors…")

    def results(self, result):
        self.working("")
        if result.action == "discover":
            self.retry.finish(result, "No OCA monitors found. Check the LAN or type an IPv4 address.")
        if result.error:
            self.notice.setText(result.error)
        elif result.action == "discover":
            first = None
            for name, ip, port in result.found:
                text = self.add_target(f"{ip}:{port}", name)
                if first is None:
                    first = text
            if first:
                self.target.setCurrentText(first)
                self.notice.setText(
                    f"Found {len(result.found)} OCA endpoint(s). Choose a monitor and select Read monitor."
                )
        elif result.snapshot:
            self.show_snapshot(result.snapshot)

    def show_snapshot(self, s):
        self.report = s
        self.save.setEnabled(True)
        self.compare.setEnabled(True)
        f = s.fields
        valid = sum(r.result == "OK" for r in s.requests)
        self.mode.setText(
            ("DEMO   /   SYNTHETIC DATA" if s.simulated else "LAN   /   " + s.endpoint)
        )
        notes = list(s.notices)
        if s.simulated:
            notes.insert(
                0, "These sample sensors illustrate the display. No monitor was contacted."
            )
        if not notes:
            notes.append("Snapshot taken at " + s.started + ". Select Read monitor to refresh.")
        self.notice.setText(" ".join(notes))
        values = [
            f.get("Ext trim", "—"),
            str(len(s.objects)) if s.enumeration != "Unavailable" else "—",
            f"{valid} / {len(s.requests)}",
            f"{s.latency:.2f} ms" if s.latency is not None else "—",
        ]
        for w, v in zip(self.metrics, values):
            w.setText(v)
        info = [
            (k, f.get(k))
            for k in (
                "Name",
                "Manufacturer",
                "Model",
                "Serial",
                "Model version",
                "Device revision",
                *FIRMWARE_FIELDS,
                "Firmware components",
                "OCA version",
            )
        ]
        info += [("Membership", s.enumeration), ("Snapshot (UTC)", s.started[11:19])]
        controls = [
            (k, f.get(k))
            for k in (
                "Input",
                "Voicing",
                "Ext trim",
                "Mute",
                "Sleep",
                "Bass",
                "Desk",
                "Presence",
                "Treble",
            )
        ]
        if s.last_trim:
            last = s.last_trim
            actual = last["readback_db"]
            controls += [
                ("Last request", f"{last['requested_db']:.1f} dB"),
                ("Readback at write", None if actual is None else f"{actual:.1f} dB"),
                ("Verification", last["status"]),
                ("Write (UTC)", last["time"][11:19]),
            ]
        else:
            controls.append(("Last trim request", "None in this session"))
        controls.extend((k, f[k]) for _, _, k in EXTRA_CONTROLS.values() if k in f)
        fill(self.info, info)
        fill(self.controls, controls)

        def number(n):
            return f"0x{n:08X}"

        fill(
            self.objects,
            [
                (number(n.ono), number(n.parent), n.role, n.kind, n.class_id, n.version)
                for n in s.objects
            ],
        )
        sensors = [n for n in s.objects if n.class_id == "1.1.2" or n.class_id.startswith("1.1.2.")]
        fill(
            self.sensors,
            [
                (number(n.ono), n.role or n.kind, n.status, n.law, n.reading or "Not decoded")
                for n in sensors
            ],
        )
        fill(
            self.log,
            [
                (
                    number(q.ono),
                    q.method,
                    q.getter,
                    q.result,
                    None if q.ms is None else f"{q.ms:.2f} ms",
                    q.detail,
                )
                for q in s.requests
            ],
        )
        for i, (title, view) in enumerate(
            (("Objects", self.objects), ("Sensors", self.sensors), ("Requests", self.log)), 1
        ):
            self.tabs.setTabText(i, f"{title}   {view.rowCount()}")
        self.apply_filter()

    def export(self):
        if not self.report:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save diagnostics", "a7v-diagnostics.json", "JSON (*.json)"
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(
                        self.report.export(self.full.isChecked()), indent=2, ensure_ascii=False
                    )
                    + "\n",
                    encoding="utf-8",
                )
            except OSError as error:
                QMessageBox.warning(self, "Unable to save diagnostics", str(error))

    def reject(self):
        if self.running:
            self.cancel.set()
            return
        super().reject()
