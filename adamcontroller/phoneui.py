"""User-started phone recorder, independent of controller automation."""

import ipaddress

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, label, row
from .listenerror import listen_error
from .phone import PhoneServer
from .phonecert import make_context, qr_matrix
from .surveyio import write_page
from .trustui import trust_button


def _qr(url):
    matrix = qr_matrix(url)
    cell = max(1, 240 // len(matrix))
    size = len(matrix) * cell
    pix = QPixmap(size, size)
    pix.fill(Qt.white)
    painter = QPainter(pix)
    try:
        for y, line in enumerate(matrix):
            for x, dark in enumerate(line):
                if dark:
                    painter.fillRect(x * cell, y * cell, cell, cell, Qt.black)
    finally:
        painter.end()
    return pix


class PhoneTab(QWidget):
    received = Signal(object)
    changed = Signal()

    def __init__(self, parent=None, *, check_only=False):
        super().__init__(parent)
        self.check_only = check_only
        self.server = None
        self.task = None
        self.paused = False
        self.tick = QTimer(self)
        self.tick.setInterval(400)
        self.tick.timeout.connect(self.update_session)
        layout = QHBoxLayout(self)
        layout.setSpacing(24)
        form = QVBoxLayout()
        form.setSpacing(10)
        layout.addLayout(form, 1)
        form.addWidget(label("Pair one phone", "heading"))
        form.addWidget(
            label(
                "Test the HTTPS connection on trusted Wi-Fi. Match Before · Check · Desk · Left on the phone. No microphone or uploads."
                if check_only
                else "Choose the computer’s private IPv4 address on trusted Wi-Fi. The phone can send recordings for the selected take only. Closing this survey stops pairing.",
                wrap=True,
            )
        )
        self.host = QComboBox()
        self.host.setEditable(True)
        self.host.setAccessibleName("Private IPv4 address on this computer")
        self.host.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.host.setMinimumContentsLength(15)
        self.host.lineEdit().setPlaceholderText("Private IPv4 address")
        self.host.lineEdit().setMaxLength(15)
        self.find = button("List local IPs", self.interfaces)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(8767)
        self.port.setAccessibleName("HTTPS port")
        form.addLayout(row(self.host, self.find, label("Port"), self.port))
        self.cert = QLineEdit()
        self.key = QLineEdit()
        grid = QFormLayout()
        for edit, name in ((self.cert, "Certificate chain"), (self.key, "Private key")):
            edit.setAccessibleName(name)
            edit.setReadOnly(True)
            edit.setPlaceholderText("Optional PEM")
            grid.addRow(name, row(edit, button("Browse…", lambda _=False, e=edit: self._browse(e))))
        self.files = QWidget()
        grid.setContentsMargins(0, 0, 0, 0)
        self.files.setLayout(grid)
        form.addWidget(self.files)
        self.clear = button("Clear PEM selection", self._clear)
        self.start = button("Start pairing", self.begin, "primary")
        self.stop_button = button("Stop", self.stop)
        self.stop_button.setEnabled(False)
        self.trust = trust_button(self, lambda: self.server._context if self.server else None)
        self.trust.setEnabled(False)
        form.addLayout(row(self.clear, self.trust, None, self.start, self.stop_button))
        form.addWidget(
            label(
                "HTTPS is automatic. Use TLS… after starting to check trust. Leave both PEM fields empty unless you have a trusted identity. Stop at any warning.",
                wrap=True,
            )
        )
        form.addStretch()
        self.static = button("Save recorder…", self._page)
        if not check_only:
            form.addLayout(
                row(
                    self.static,
                    label(
                        "Host this standalone page on trusted HTTPS to save WAV files without pairing.",
                        wrap=True,
                    ),
                )
            )
        else:
            self.static.hide()
            self.configure(dict(stage="Before", mode="Check", zone="Desk", side="Left"))
        self.note = label("No server is running.", wrap=True)
        form.addWidget(self.note)
        info = QVBoxLayout()
        info.setAlignment(Qt.AlignCenter)
        layout.addLayout(info)
        self.code = QLabel("No active invitation")
        self.code.setAccessibleName("Private pairing QR code")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setFixedSize(256, 256)
        self.code.setStyleSheet("background:#1b2029; border-radius:10px;")
        info.addWidget(self.code)
        self.fingerprint = label("", wrap=True)
        self.fingerprint.setFixedWidth(260)
        self.fingerprint.setMinimumHeight(75)
        self.fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.addWidget(self.fingerprint)
        self.state = label("OFF", "pill")
        info.addWidget(self.state)
        self.progress = label("", wrap=True)
        self.progress.setAccessibleName("Phone connection progress")
        self.progress.setFixedWidth(260)
        self.progress.hide()
        info.addWidget(self.progress)
        self.previous_url = ""

    def interfaces(self):
        from PySide6.QtNetwork import QNetworkInterface

        addresses = set()
        for entry in QNetworkInterface.allAddresses():
            if entry.toIPv4Address():
                ip = ipaddress.IPv4Address(entry.toIPv4Address())
                if any(
                    ip in ipaddress.ip_network(s)
                    for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
                ):
                    addresses.add(str(ip))
        self.host.clear()
        self.host.addItems(sorted(addresses))
        self.host.setCurrentIndex(-1)
        self.note.setText(
            "Choose the address shared with your phone."
            if addresses
            else "No private IPv4 address found. Use Save recorder for file transfer."
        )

    def _browse(self, field):
        path, _ = QFileDialog.getOpenFileName(
            self, field.accessibleName(), "", "PEM files (*.pem *.crt *.key);;All files (*)"
        )
        if path:
            field.setText(path)

    def _clear(self):
        self.cert.clear()
        self.key.clear()

    def _page(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export phone recorder", "recorder.html", "HTML (*.html)"
        )
        if path:
            try:
                write_page(path)
                self.note.setText(
                    "Saved a standalone recorder. Serve it over trusted HTTPS. No credentials included."
                )
            except ValueError as e:
                self.note.setText(str(e))

    def configure(self, task):
        if self.task != task:
            self.task = task.copy()
            if self.server:
                self.server.configure(task)

    def _toggle(self, running):
        for w in (self.host, self.port, self.files, self.find, self.start, self.clear):
            w.setEnabled(not running)
        self.trust.setEnabled(running)
        self.stop_button.setEnabled(running)
        self.changed.emit()

    def begin(self):
        if self.server or not self.task:
            return
        candidate = None
        try:
            host = self.host.currentText().strip()
            context, pin = make_context(host, self.cert.text(), self.key.text())
            candidate = (
                PhoneServer(host, self.port.value(), context, check_only=True)
                if self.check_only
                else PhoneServer(host, self.port.value(), context)
            )
            candidate.configure(self.task)
            self.server = candidate.start()
            self.update_session()
        except (ValueError, OSError, RuntimeError, ImportError) as exc:
            bind_error = candidate is not None and self.server is None and isinstance(exc, OSError)
            self.stop()
            self.state.setText("NOT STARTED")
            if bind_error:
                self.note.setText(listen_error("Phone HTTPS", self.port.value(), exc))
                self.port.setFocus()
                return
            self.note.setText(
                str(exc)
                if isinstance(exc, ValueError) and not isinstance(exc, ipaddress.AddressValueError)
                else "Cannot start pairing. Check the address, free port and matching PEM files."
            )
            return
        self.fingerprint.setText(
            "Certificate SHA-256\n" + " ".join(pin[i : i + 8] for i in range(0, 64, 8))
        )
        self._toggle(True)
        self.note.setText(
            "Open the QR link on your phone and tap Pair with desktop. Check again after reconnecting."
            if self.check_only
            else "Scan privately in a trusted browser. Tap Pair with desktop before enabling the mic."
        )
        self.tick.start()

    def update_session(self):
        server = self.server
        if server is None:
            return
        status = server.status()
        if status == "Session ended":
            self.stop()
            self.note.setText("Session expired. Start a new session to pair again.")
            return
        if self.state.text() != status:
            self.state.setText(status)
        progress = server.progress()
        if progress != self.progress.text():
            self.progress.setText(progress)
            self.progress.setVisible(bool(progress))
        url = server.url
        if self.previous_url != url:
            self.previous_url = url
            if url:
                self.code.setPixmap(_qr(url))
            else:
                self.code.setText("Phone paired")
        if (
            not self.check_only
            and not self.paused
            and QApplication.activeModalWidget() in (None, self.window())
        ):
            capture = server.poll()
            if capture:
                self.received.emit(capture)

    def stop(self):
        self.tick.stop()
        if self.server:
            self.server.stop()
            self.server = None
        self.previous_url = ""
        self.code.setText("No active invitation")
        self.fingerprint.clear()
        self.progress.clear()
        self.progress.hide()
        self.state.setText("OFF")
        self.note.setText("No server is running.")
        self._toggle(False)
