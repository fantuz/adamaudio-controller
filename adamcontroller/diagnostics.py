"""Modal dashboard for a single explicit, read-only OCA snapshot."""

import html
import json
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
from .desktopcontrols import ChoiceBox
from .dialogs import button, card, label, row
from .explorer import EXTRA_CONTROLS, ROOT
from .firmware import FIRMWARE_FIELDS
from .inventory import Inventory
from .inventoryui import show_inventory
from .oca import format_byte_count
from .searchretry import SearchRetry
from .tcpreader import inspection_endpoint
from .updates import CAUTION, CHANGE_LOG, DOWNLOADS, HOW_TO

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
        self.target = ChoiceBox("Monitor address")
        self.target.setEditable(True)
        self.target.setInsertPolicy(ChoiceBox.NoInsert)
        self.target.lineEdit().setPlaceholderText("IPv4[:port] or tcp://IPv4:port")
        self.target.setMinimumWidth(230)
        self.target.setSizeAdjustPolicy(ChoiceBox.AdjustToMinimumContentsLengthWithIcon)
        if owner.addresses:
            sides = getattr(owner, "sides", None)
            for i, addr in enumerate(owner.addresses):
                side = "Monitor" if len(owner.addresses) == 1 else ("Left", "Right")[i]
                self.add_target(addr, sides[i] if sides and i < len(sides) else side)
        if getattr(owner, "demo_enabled", True):
            for i, name in enumerate(
                ("Left monitor", "Right monitor", "Sub8 PRO example", "Sub10 PRO example")
            ):
                text = f"Demo  ·  {name}"
                self.targets[text] = i
                self.target.addItem(text)
        self.find = button("Find devices", self.search)
        self.read = button("Read device", self.start, "primary")
        self.stop = button("Cancel", lambda: self.cancel.set())
        self.stop.hide()
        select = QHBoxLayout()
        select.addWidget(self.target, 1)
        for b in (self.find, self.read, self.stop):
            select.addWidget(b)
        layout.addLayout(select)
        self.notice = label("", wrap=True)
        self.notice.setMinimumHeight(32)
        layout.addWidget(self.notice)
        self.metrics = []
        stats = QHBoxLayout()
        for key in ("EXT TRIM", "OBJECTS", "DECODED REPLIES", "MEDIAN RTT"):
            frame, box = card()
            box.setContentsMargins(13, 10, 13, 10)
            box.setSpacing(5)
            caption = label(key, "kicker")
            if not self.metrics:
                self.metric_title = caption
            box.addWidget(caption)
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
        firmware = QWidget()
        guide = QVBoxLayout(firmware)
        self.package = label("", "kicker", wrap=True)
        self.comparison = label("", "metric", wrap=True)
        self.reported = label("", wrap=True)
        guide.addWidget(self.package)
        guide.addWidget(self.comparison)
        guide.addWidget(self.reported)
        guide.addSpacing(7)
        guide.addWidget(label("HOW TO CHECK FOR UPDATES", "kicker"))
        guide.addWidget(label(HOW_TO, wrap=True))
        warning = label(CAUTION, wrap=True)
        warning.setStyleSheet("color:#ffcb74")
        guide.addWidget(warning)
        self.downloads = button(
            "Get ADAM Control", lambda: self.open_link(DOWNLOADS), "chip", DOWNLOADS
        )
        self.changes = button(
            "Official change log", lambda: self.open_link(CHANGE_LOG), "chip", CHANGE_LOG
        )
        self.inventory_button = button(
            "Inventory…",
            lambda: show_inventory(self, self.inventory, demo=self.inventory_demo),
            "chip",
        )
        guide.addLayout(row(self.downloads, self.changes, None, self.inventory_button))
        guide.addStretch()
        self.tabs.addTab(firmware, "Firmware")
        self.bass = table(
            ["Object", "Property", "Role", "Reported value", "Result", "Getter"],
            [104, 120, 152, 0, 116, 64],
        )
        self.bass_tab = self.tabs.addTab(self.bass, "Bass management")
        self.filter = QLineEdit()
        self.filter.setObjectName("filter")
        self.filter.setClearButtonEnabled(True)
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

    def open_link(self, url):
        if not QDesktopServices.openUrl(QUrl(url)):
            self.notice.setText("Could not open your browser. The link is shown on hover.")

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
        if self.running == "inspect":
            self.cancel.set()
            self.working("")
        self.inspect_ticket = None
        self.inventory = None
        self.inventory_demo = False
        self._clear_report()

    def _clear_report(self):
        self.report = None
        self.inventory_button.setEnabled(False)
        self.save.setEnabled(False)
        self.compare.setEnabled(False)
        self.detail.clear()
        self.full.setChecked(False)
        self.mode.setText("")
        self.metric_title.setText("MODEL")
        self.package.setText("OFFICIAL FIRMWARE UPDATES")
        self.comparison.setText("Read a device to check its reported firmware.")
        self.reported.clear()
        self.tabs.setTabText(4, "Firmware")
        if self.tabs.currentIndex() == self.bass_tab:
            self.tabs.setCurrentIndex(0)
        self.tabs.setTabVisible(self.bass_tab, False)
        self.bass_hint = ""
        for w in self.metrics:
            w.setText("—")
        for view in (self.info, self.controls, self.objects, self.sensors, self.log, self.bass):
            fill(view, [])
        for i, name in enumerate(("Objects", "Sensors", "Requests"), 1):
            self.tabs.setTabText(i, name)
        self.filter.clear()
        self.notice.setText(
            "Find A Series or Sub PRO devices, or enter IPv4[:port] for UDP or tcp://IPv4:port "
            "for TCP. A live snapshot locks active controls."
        )
        self.tab_changed()

    def request_detail(self, row, *_):
        self.detail.clear()
        if self.report and 0 <= row < len(self.report.requests):
            q = self.report.requests[row]
            text = f"{q.ono}  ·  {q.getter}  ·  {q.detail}"
            if q.bytes_received is not None:
                text += "  ·  " + format_byte_count(q.bytes_received)
            if q.response_hex:
                text += "  ·  " + q.response_hex
            self.detail.setText(text)
            self.detail.setCursorPosition(0)

    def tab_changed(self):
        index = self.tabs.currentIndex()
        self.filter.setVisible(index in (1, 2, 3, self.bass_tab))
        self.filter.setPlaceholderText(
            "Filter by property, role, object number, value, result or getter"
            if index == self.bass_tab
            else "Filter by role, class, object number or result"
        )
        self.detail.setVisible(index == 3)
        self.hint.setText(
            (
                "Ext trim only applies in Ext voicing. Listening level needs a calibrated microphone."
                if self.report and self.report.a7v_controls
                else "Explorer reads advertised AES70 objects. Raw values have no assumed scale.",
                "The list comes from the root block. Unknown classes keep their numeric ID. Parent 100 is the root.",
                "Only advertised sensors appear here. A dB reading has no assumed reference. An empty list cannot rule out internal sensors.",
                "Each row is one getter. RTT is the reply time. Select a row for details. Missing values are never treated as zero.",
                "This check is offline. Only ADAM Control can confirm an available update.",
                self.bass_hint,
            )[index]
        )
        self.filter.clear()
        self.apply_filter()

    def apply_filter(self):
        view = self.tabs.currentWidget()
        if view not in (self.objects, self.sensors, self.log, self.bass):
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
        if self.owner.dispatch("discover", "explorer_retry" if retry else "explorer"):
            self.reset()
            self.working("discover")
            self.retry.begin(retry)

    def start(self):
        if self.running:
            return
        self.retry.cancel()
        text = self.target.currentText().strip()
        value = self.targets.get(text, text)
        if isinstance(value, str):
            try:
                inspection_endpoint(value)
            except ValueError:
                self.notice.setText(
                    "Choose a device or enter IPv4[:port] for UDP or tcp://IPv4:port for TCP."
                )
                return
        # Changing the target calls reset(). A refresh keeps the prior observation's
        # age but hides its version fields before the worker starts.
        self._clear_report()
        # The worker echoes this unique cancellation event on both success and error.
        self.cancel = Event()
        if self.inventory is None:
            self.inventory = Inventory(1)
        self.inventory_demo = type(value) is int
        self.inspect_ticket = self.inventory.begin(0)
        self.working("inspect")
        self.notice.setText("Reading device settings, object membership and available sensors…")
        if not self.owner.dispatch("inspect", (value, self.cancel)):
            self.inventory.finish(self.inspect_ticket)
            self.inspect_ticket = None
            self.working("")
            self.inventory_button.setEnabled(True)
            self.notice.setText("Controller busy. Select Read device to try again.")

    def expire_read(self, token):
        if token is not self.cancel or self.inspect_ticket is None:
            return
        self.inventory.finish(self.inspect_ticket)
        self.inspect_ticket = None
        self.working("")
        self.inventory_button.setEnabled(True)
        self.notice.setText("Device read timed out. Check the connection and select Read device.")

    def results(self, result):
        if result.action == "inspect":
            if self.inspect_ticket is None or result.inspect_token is not self.cancel:
                return
            ticket, self.inspect_ticket = self.inspect_ticket, None
            self.working("")
            self.inventory_button.setEnabled(True)
            snapshot = result.snapshot
            if result.error or not snapshot or snapshot.simulated != self.inventory_demo:
                self.inventory.finish(ticket)
                self.notice.setText(
                    result.error or "No matching reply. Select Read device to retry."
                )
                return
            if self.cancel.is_set() or not snapshot.fields:
                # A failed scan can still carry a useful log of timed-out requests.
                self.inventory.finish(ticket)
            elif not self.inventory.finish(ticket, snapshot):
                self.notice.setText("The reading expired. Select Read device to try again.")
                return
            self.show_snapshot(snapshot)
            return
        self.working("")
        if result.action == "discover":
            self.retry.finish(
                result, "No OCA devices found. Check the LAN or type an IPv4 address."
            )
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
                    f"Found {len(result.found)} OCA endpoint(s). Choose one and select Read device."
                )

    def show_snapshot(self, s):
        self.report = s
        self.save.setEnabled(True)
        self.compare.setEnabled(True)
        f = s.fields
        profile = s.profile
        a7v = s.a7v_controls
        self.metric_title.setText("EXT TRIM" if a7v else "MODEL")
        valid = sum(r.result == "OK" for r in s.requests)
        self.mode.setText(
            "DEMO   /   SYNTHETIC DATA"
            if s.simulated
            else f"LAN   /   {s.transport.upper()}   /   {s.endpoint}"
        )
        notes = list(s.notices)
        self.reported.clear()
        self.package.setText("OFFICIAL FIRMWARE UPDATES")
        self.tabs.setTabText(4, "Firmware")
        if s.simulated:
            notes.insert(0, "These example values are simulated. No device was contacted.")
            self.comparison.setText("Demo uses synthetic data. No firmware comparison was made.")
        elif check := s.firmware_check:
            self.package.setText(f"{check['source']}  ·  {check['package']}")
            self.comparison.setText(check["message"])
            build = f.get("Application firmware", "Unavailable")
            if f.get("Firmware ID"):
                build += f"  ·  {f['Firmware ID']}"
            parts = f.get("Firmware components", "Unavailable")
            self.reported.setText(
                f"{profile.model} application over LAN  ·  {build}\n"
                f"Reported components  ·  {parts[:120]}"
            )
            if check["comparison"] == "older":
                self.tabs.setTabText(4, "Firmware •")
                notes.insert(0, "An older build was reported. See Firmware for update guidance.")
            elif not a7v:
                notes.insert(0, f"{profile.model}  ·  {s.support}. See Firmware for updates.")
        else:
            self.comparison.setText("No verified model for a firmware comparison.")
        if not notes:
            notes.append("Snapshot taken at " + s.started + ". Select Read device to refresh.")
        self.notice.setText(" ".join(notes))
        values = [
            f.get("Ext trim", "—") if a7v else (profile.model if profile else "—"),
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
        if not a7v:
            controls = [
                (n.role or n.kind, n.setting)
                for n in s.objects
                if n.class_id.startswith("1.1.1.") and n.ono > ROOT
            ]
            if not controls:
                controls = [("Settings", "None reported")]
        self.controls.horizontalHeaderItem(0).setText("Monitor setting" if a7v else "AES70 control")
        fill(self.info, info)
        fill(self.controls, controls)

        def number(n):
            return f"0x{n:08X}"

        sub = s.subwoofer
        self.tabs.setTabVisible(self.bass_tab, bool(sub))
        if sub:
            roles = {n.ono: n.role or n.kind for n in s.objects}
            rows = sub["rows"]
            fill(
                self.bass,
                [
                    (
                        number(r["ono"]),
                        r["property"],
                        roles[r["ono"]],
                        r["value"],
                        r["result"],
                        r["method"],
                    )
                    for r in rows
                ],
            )
            self.bass_hint = (
                f"{sub['decoded']} of {len(rows)} entries decoded · "
                f"{sub['classical_filters']} classical filters. "
                "Routing and crossover pairing are unverified. Raw indices have no assigned units."
                if rows
                else "No actuator data in this snapshot. This does not rule out filters inside the subwoofer."
            )
            self.notice.setText(
                self.notice.text() + " See Bass management for the read-only inventory."
            )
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
        self.tab_changed()

    def export(self):
        if not self.report:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save diagnostics", "adam-diagnostics.json", "JSON (*.json)"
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
