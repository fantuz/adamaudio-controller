"""Desktop approval and diagnostics for a single Demo browser session."""

import json
from html import escape

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .listenerror import listen_error
from .phone import _private
from .phoneui import _qr
from .remote import MAX_CLIENTS
from .reviewui import fit_dialog
from .surveyio import write_new
from .trustui import trust_button

_STYLE = """
QTabWidget::pane { border:0; margin-top:6px; }
QTabBar::tab { background:#1b2029; color:#bac7d7; padding:9px 14px;
               border-bottom:2px solid #35404f; }
QTabBar::tab:selected { color:#6be6bc; border-color:#6be6bc; }
QTabBar::tab:disabled { color:#778295; }
QLineEdit, QSpinBox, QPlainTextEdit { border:2px solid #39424f; border-radius:6px;
    background:#171c24; color:#edf2f9; padding:6px 8px; selection-background-color:#33546a; }
QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus { border-color:#a5d9ff; }
QSpinBox QLineEdit { border:0; padding:0; background:transparent; }
QScrollBar:vertical { background:#101318; width:12px; }
QScrollBar::handle:vertical { background:#536677; border-radius:5px; min-height:24px; }
QScrollBar::handle:vertical:hover { background:#a5d9ff; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
"""


def _page(tabs, title):
    page = QWidget()
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 6, 6, 2)
    box.setSpacing(9)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setWidget(page)
    scroll.viewport().setAutoFillBackground(False)
    page.setAutoFillBackground(False)
    tabs.addTab(scroll, title)
    return box


class _Client(QWidget):
    """Buttons always refer to the same session and ID, even as other clients leave."""

    def __init__(self, session, number, apply):
        super().__init__()
        name = f"Browser {number}"
        self.status = label("", wrap=True)
        self.view = button("View only", lambda: apply(session, number, "view"), "bar")
        self.control = button("Control", lambda: apply(session, number, "control"), "bar")
        self.revoke = button("Revoke", lambda: apply(session, number, "revoke"), "bar")
        for action in (self.view, self.control, self.revoke):
            action.setAccessibleName(f"{action.text()} · {name}")
        description = QVBoxLayout()
        description.setSpacing(2)
        description.addWidget(label(name, ""))
        description.addWidget(self.status)
        layout = row()
        layout.addLayout(description, 1)
        self.buttons = row(self.view, self.control, self.revoke)
        layout.addLayout(self.buttons)
        layout.setContentsMargins(0, 4, 0, 4)
        self.setLayout(layout)

    def reflow(self, width):
        buttons = (self.view, self.control, self.revoke)
        needed = sum(max(b.minimumWidth(), b.sizeHint().width()) for b in buttons)
        needed += 2 * self.buttons.spacing()
        description = self.layout().itemAt(0).minimumSize().width()
        self.buttons.setDirection(
            QBoxLayout.TopToBottom if width < needed else QBoxLayout.LeftToRight
        )
        self.layout().setDirection(
            QBoxLayout.TopToBottom if width < needed + description + 8 else QBoxLayout.LeftToRight
        )

    def refresh(self, info):
        access = info["permission"]
        title = {"pending": "Pending", "view": "View only", "control": "Control"}[access]
        seconds = int(info["age_ms"] / 1000)
        age = "now" if seconds < 2 else f"{seconds} s ago"
        self.status.setText(f"{title}  ·  {age}")
        self.view.setEnabled(access != "view")
        self.control.setEnabled(access != "control")


class RemoteDialog(QDialog):
    """Closing the manager only hides it. The bridge owns the session lifetime."""

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Browser remote  ·  ADAM Controller")
        self.setStyleSheet(_STYLE)
        self.bridge = bridge
        self._session = None
        self._running = None
        self._direction = QBoxLayout.LeftToRight
        self._link = ""
        self.rows = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.badge = label("STOPPED", "pill")
        layout.addLayout(row(label("Browser remote", "heading"), None, self.badge))
        self.target = label("")
        self.target.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.target)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Demo browser session")
        layout.addWidget(self.tabs, 1)
        self._pairing(_page(self.tabs, "Pairing"))
        self._browsers(_page(self.tabs, "Browsers (0)"))
        self._activity(_page(self.tabs, "Activity"))
        self.note = label("", wrap=True)
        self.note.setAccessibleName("Remote status")
        self.note.setMinimumHeight(34)
        layout.addWidget(self.note)
        self.stop = button("Stop all", self._stop, "bar")
        self.done_button = button("Done", self.close, "bar")
        self.hint = label("", wrap=True)
        footer = row(self.hint, self.stop, self.done_button)
        footer.setStretch(0, 1)
        layout.addLayout(footer)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)
        self.tabs.currentChanged.connect(self._tab_changed)
        fit_dialog(self, 640, 584)
        self.refresh()

    def _pairing(self, page):
        self.setup, form = card()
        form.setContentsMargins(15, 10, 15, 10)
        form.setSpacing(8)
        form.addWidget(label("CONNECTION", "kicker"))
        local = label("Start with a browser on this computer.", "", wrap=True)
        form.addWidget(local)
        self.port = QSpinBox()
        self.port.setRange(0, 65535)
        self.port.setSpecialValueText("Automatic")
        self.port.setMinimumWidth(116)
        self.port.setAccessibleName("Browser port, zero for automatic")
        self.port.setToolTip("Choose 0 for a free port, or enter 1024–65535.")
        self.lan = QCheckBox("Allow a phone or tablet")
        self.lan.toggled.connect(local.setHidden)
        self.connection = row(self.lan)
        self.connection.setStretch(0, 1)
        self.connection.addLayout(row(label("Port"), self.port))
        form.addLayout(self.connection)
        self.files = QWidget()
        fields = QFormLayout(self.files)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        fields.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.host = QLineEdit()
        self.host.setAccessibleName("Computer’s private IPv4 address")
        self.host.setMaxLength(15)
        self.host.setPlaceholderText("Private IPv4 address on this computer")
        fields.addRow("Address", self.host)
        self.cert, self.key = QLineEdit(), QLineEdit()
        for field, title in ((self.cert, "Certificate chain"), (self.key, "Private key")):
            field.setAccessibleName(title)
            field.setReadOnly(True)
            field.setPlaceholderText("Optional PEM")
            browse = button("Browse…", lambda edit=field: self._browse(edit), "bar")
            browse.setAccessibleName(f"Browse for {title.lower()}")
            fields.addRow(title, row(field, browse))
        fields.addRow(button("Use automatic HTTPS", self._automatic, "bar"))
        fields.addRow(
            label(
                "HTTPS is automatic. Leave both files blank or choose a trusted pair. "
                "Keep the key on this computer. Never bypass a certificate warning.",
                wrap=True,
            )
        )
        self.files.hide()
        self.lan.toggled.connect(self.files.setVisible)
        form.addWidget(self.files)
        self.start = button("Start", self._start, "primary")
        approval = row(label("Each browser needs your approval.", wrap=True), self.start)
        approval.setStretch(0, 1)
        form.addLayout(approval)
        page.addWidget(self.setup)

        self.pairing, box = card()
        box.setContentsMargins(15, 9, 15, 9)
        box.setSpacing(6)
        self.address = label("", "")
        self.invite = button("New invitation", self._invite, "bar")
        self.trust = trust_button(self, lambda: self.bridge.server._context if self.bridge.server else None)
        self.destination = row(self.address, self.trust, self.invite)
        self.destination.setStretch(0, 1)
        box.addLayout(self.destination)
        self.code = label("")
        self.code.setAccessibleName("Private browser invitation QR code")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.open_browser = button("Open browser", self._open, "primary")
        self.copy = button("Copy link", self._copy, "bar")
        self.instructions = label("", wrap=True)
        actions = QVBoxLayout()
        actions.addWidget(label("SINGLE USE", "kicker"))
        actions.addWidget(self.instructions)
        actions.addStretch()
        actions.addWidget(self.open_browser)
        actions.addWidget(self.copy)
        self.invitation = row(self.code)
        self.invitation.addLayout(actions, 1)
        box.addLayout(self.invitation)
        page.addWidget(self.pairing)
        page.addStretch()

    def _browsers(self, page):
        page.addWidget(
            label(
                "Match the number on the browser. View only shares status. Control also allows "
                "linked 0.5 dB steps, Mute and Dim on the selected Demo target.",
                wrap=True,
            )
        )
        frame, self.listing = card()
        self.empty = label("No browsers yet. Use Pairing to invite one.", wrap=True)
        self.listing.addWidget(self.empty)
        page.addWidget(frame)
        page.addWidget(label("Access ends after five idle minutes or one hour.", wrap=True))
        page.addStretch()

    def _activity(self, page):
        page.addWidget(
            label(
                "Recent activity in this session. Reports omit private addresses, invitations, "
                "credentials and project names.",
                wrap=True,
            )
        )
        self.log = QPlainTextEdit()
        self.log.setAccessibleName("Recent browser events")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(130)
        self.log.setPlaceholderText("No activity yet")
        page.addWidget(self.log, 1)
        self.save = button("Export report…", self._save, "bar")
        export = row(label("Elapsed time from start", wrap=True), self.save)
        export.setStretch(0, 1)
        page.addLayout(export)

    def _automatic(self):
        self.cert.clear()
        self.key.clear()

    def _browse(self, field):
        path, _ = QFileDialog.getOpenFileName(
            self, field.accessibleName(), "", "PEM files (*.pem *.crt *.key);;All files (*)"
        )
        if path:
            field.setText(path)

    def _start(self):
        if self.bridge.remote or not self.bridge.available():
            self.refresh()
            return
        port = self.port.value()
        if 0 < port < 1024:
            self.badge.setText("NOT STARTED")
            self.note.setText("Choose 0 for an automatic port, or enter 1024–65535.")
            return
        host, cert, key = "127.0.0.1", "", ""
        if self.lan.isChecked():
            host, cert, key = self.host.text().strip(), self.cert.text(), self.key.text()
            if not _private(host) or bool(cert) != bool(key) or host.startswith("127."):
                self.badge.setText("NOT STARTED")
                self.note.setText("Choose a private address. Supply both PEM files or leave both blank.")
                return
        try:
            self.bridge.start(host, port, cert, key)
        except (OSError, ValueError, RuntimeError, ImportError) as exc:
            self.badge.setText("NOT STARTED")
            if isinstance(exc, OSError) and exc.errno is not None:
                self.note.setText(listen_error("Browser", port, exc))
                self.port.setFocus()
                return
            self.note.setText(
                "Could not start. Check the Demo target, port and network settings. "
                "For HTTPS, check the certificate and matching private key."
            )
            return
        self.refresh()
        self._invite()

    def _stop(self):
        self.bridge.stop()
        self.refresh()
        self.note.setText("Stopped. All invitations and browser access have ended.")
        self.start.setFocus()

    def _invite(self):
        session = self.bridge.remote
        if not session or session.closed:
            return
        try:
            self._link = self.bridge.server.url + "/#" + session.invite()
        except RuntimeError:
            self._link = ""
            self.note.setText("Cannot invite now. Check the current session and browser limit.")
        else:
            self.note.setText("Open the private link once. A new invitation replaces it.")
            if not self._link.startswith("https://127.0.0.1:"):
                self.code.clear()
                try:
                    self.code.setPixmap(_qr(self._link))
                except (RuntimeError, ImportError, ValueError):
                    self.code.setText("QR unavailable")
                    self.note.setText(
                        "QR unavailable. Use Copy link to share the invitation privately."
                    )
        self.refresh()

    def _usable(self):
        self.refresh()
        return bool(self._link and self._session and self._session.invitation_active)

    def _copy(self):
        if self._usable():
            QApplication.clipboard().setText(self._link)
            self.note.setText("Private invitation copied. Clear the clipboard after use.")

    def _open(self):
        if self._usable() and self._link.startswith("https://127.0.0.1:"):
            if not QDesktopServices.openUrl(QUrl(self._link)):
                self.note.setText("Cannot open a browser. Use Copy link to open it yourself.")

    def _permission(self, session, number, action):
        if session is not self.bridge.remote or session.closed:
            self.refresh()
            return
        ok = session.revoke(number) if action == "revoke" else session.permit(number, action)
        result = {"view": "View only", "control": "Control", "revoke": "Revoked"}[action]
        self.note.setText(f"Browser {number}  ·  {result}" if ok else "This request has expired.")
        self.refresh()

    def _save(self):
        session = self.bridge.remote
        if not session or session.closed:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export browser diagnostics",
            "browser-report.json",
            "JSON (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        if session is not self.bridge.remote or session.closed:
            self.note.setText("Session changed. Start a fresh export.")
            return
        try:
            write_new(path, ".json", json.dumps(session.report(), indent=2).encode("utf-8"))
            self.note.setText("Saved the session report.")
        except ValueError as exc:
            self.note.setText(str(exc))

    def _tab_changed(self):
        if self.tabs.currentIndex() == 2:
            self._events()

    def _events(self):
        if not self._session:
            return
        recent = self._session.report()["events"]
        lines = []
        for evt in reversed(recent):
            who = f"Browser {evt['id']}" if evt["id"] else "Session"
            lines.append(f"{evt['at_ms'] / 1000:,.1f} s   ·   {who}   ·   {evt['event']}")
        value = "\n".join(lines)
        if self.log.toPlainText() != value and not self.log.textCursor().hasSelection():
            self.log.setPlainText(value)

    def _update_rows(self, clients):
        for number in self.rows.keys() - {item["id"] for item in clients}:
            item = self.rows.pop(number)
            self.listing.removeWidget(item)
            item.hide()
            item.deleteLater()
        self.empty.setVisible(not clients)
        for info in clients:
            number = info["id"]
            if number not in self.rows:
                self.rows[number] = _Client(self._session, number, self._permission)
                self.listing.addWidget(self.rows[number])
            self.rows[number].refresh(info)
            self.rows[number].reflow(self._content_width())
        title = f"Browsers ({len(clients)})"
        if self.tabs.tabText(1) != title:
            self.tabs.setTabText(1, title)

    def _set_running(self, running):
        self._running = running
        self.badge.setText("DEMO  ·  RUNNING" if running else "STOPPED")
        self.setup.setVisible(not running)
        self.pairing.setVisible(running)
        self.stop.setVisible(running)
        self.save.setEnabled(running)
        self.tabs.setTabEnabled(1, running)
        self.tabs.setTabEnabled(2, running)
        self.hint.setText(
            "Done keeps the remote running. Stop all ends access."
            if running
            else "Only available for simulated monitors."
        )
        if not running:
            self.lan.setChecked(False)
            self.address.clear()
            self.invite.setEnabled(False)
            self.copy.setEnabled(False)
            self.open_browser.setEnabled(False)

    def refresh(self):
        session = self.bridge.remote
        if session and session.closed:
            session = None
        if self._session is not session:
            self._session = session
            self._link = ""
            self.code.clear()
            self.log.clear()
            self.note.clear()
            self._update_rows([])
            self.tabs.setCurrentIndex(0)
        running = session is not None
        if running != self._running:
            self._set_running(running)
        target = self.bridge.label()
        self.target.setText(
            self.target.fontMetrics().elidedText(target, Qt.ElideMiddle, self.target.width())
        )
        self.target.setToolTip(f"<qt>{escape(target)}</qt>")
        self.start.setEnabled(not running and self.bridge.available())
        if not running:
            return
        clients = session.clients()
        self._update_rows(clients)
        self.address.setText(self.bridge.server.url)
        if self._link and not session.invitation_active:
            self._link = ""
            self.code.clear()
            self.note.setText(
                "Match the browser number on Browsers to approve a request."
                if any(item["permission"] == "pending" for item in clients)
                else "Invitation ended. Choose New invitation to pair another browser."
            )
        local = self.address.text().startswith("https://127.0.0.1:")
        self.code.setVisible(bool(self._link) and not local)
        self.open_browser.setVisible(local)
        self.open_browser.setEnabled(local and bool(self._link))
        self.copy.setEnabled(bool(self._link))
        self.invite.setEnabled(len(clients) < MAX_CLIENTS)
        if len(clients) >= MAX_CLIENTS:
            help_text = "Browser limit reached. Revoke one before inviting another."
        elif not self._link:
            help_text = "Choose New invitation to connect another browser."
        elif local:
            help_text = (
                "Verify trust via TLS… first. Open locally within two minutes. Never bypass warnings."
            )
        else:
            help_text = (
                "Scan privately within two minutes. Match the number on Browsers. "
                "Only pair if your browser trusts the certificate."
            )
        self.instructions.setText(help_text)
        if self.tabs.currentIndex() == 2:
            self._events()

    def showEvent(self, event):
        super().showEvent(event)
        self._reflow()
        self.refresh()
        self.timer.start()

    def _content_width(self):
        # Reserve the outer margins, scroll bar, page inset and card padding.
        margins = self.layout().contentsMargins()
        scroll = self.tabs.widget(0)
        return (
            self.width()
            - margins.left()
            - margins.right()
            - scroll.verticalScrollBar().sizeHint().width()
            - 6
            - 32
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self):
        # The Windows fallback font can make the same URL twice as wide.
        # Size against a full private endpoint even before the server starts.
        width = self._content_width()
        endpoint = self.address.fontMetrics().horizontalAdvance("https://192.168.100.100:65535")
        invitation = max(self.invite.minimumWidth(), self.invite.sizeHint().width())
        trust = max(self.trust.minimumWidth(), self.trust.sizeHint().width())
        minimum = max(392, endpoint + trust + invitation + 2 * self.destination.spacing())
        direction = QBoxLayout.TopToBottom if width < minimum else QBoxLayout.LeftToRight
        if direction != self._direction:
            self._direction = direction
            for layout in (self.connection, self.destination, self.invitation):
                layout.setDirection(direction)
        for client in self.rows.values():
            client.reflow(width)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
