"""Show the active HTTPS identity without exposing or installing private material."""

import hashlib
import ssl
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QVBoxLayout

from .dialogs import button, label, row
from .phonecert import public_issuer


def save_public(path, der):
    """Export a public session certificate only. Do not overwrite another identity."""
    data = (
        ssl.DER_cert_to_PEM_cert(der).encode("ascii")
        if Path(path).suffix.lower() == ".pem"
        else der
    )
    with Path(path).open("xb") as stream:
        stream.write(data)


class TrustDialog(QDialog):
    def __init__(self, owner, context):
        super().__init__(owner)
        from cryptography import x509

        self.der = public_issuer(context)
        self.setWindowTitle("HTTPS trust · ADAM Controller")
        self.resize(470, 320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        layout.addWidget(label("Session certificate", "heading"))
        if self.der:
            root = x509.load_der_x509_certificate(self.der)
            layout.addWidget(
                label(
                    "Each service has its own key. This public issuer covers this desktop session. "
                    "Restarting the app changes it. Prefer trust scoped to one client. "
                    "Never bypass a warning or install a certificate you have not verified.",
                    wrap=True,
                )
            )
            digest = hashlib.sha256(self.der).hexdigest().upper()
            expires = root.not_valid_after_utc.strftime("%Y-%m-%d %H:%M UTC")
            layout.addWidget(label(f"Public issuer SHA-256  ·  Expires {expires}", wrap=True))
            fingerprint = label(" ".join(digest[i : i + 8] for i in range(0, 64, 8)), wrap=True)
            fingerprint.setTextInteractionFlags(
                Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
            )
            layout.addWidget(fingerprint)
        else:
            layout.addWidget(
                label("Custom HTTPS identity. Use your existing trust chain.", wrap=True)
            )
        self.message = label(
            "Compare the fingerprint on the client before trusting it." if self.der else "",
            wrap=True,
        )
        layout.addWidget(self.message)
        layout.addStretch()
        save = button("Save public issuer…", self.export, "bar")
        save.setVisible(bool(self.der))
        layout.addLayout(row(save, None, button("Close", self.accept, "primary")))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save public session issuer",
            "ADAM-session.cer",
            "Certificate (*.cer);;PEM certificate (*.pem)",
        )
        if path and self.der:
            try:
                save_public(path, self.der)
            except OSError:
                self.message.setText("Could not save. Use a new name in a writable folder.")
            else:
                self.message.setText("Public issuer saved. No trust settings changed.")


def trust_button(parent, context):
    def show():
        active = context()
        if active is not None:
            dialog = TrustDialog(parent, active)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    result = button("TLS…", show, "bar")
    result.setAccessibleName("HTTPS trust and public issuer")
    result.setToolTip("Check HTTPS trust or export the public session certificate.")
    return result
