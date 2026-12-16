"""One bounded retry after a new Windows app rule. Never wait on a system dialog."""

import sys
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Signal, Slot


class SearchRetry(QObject):
    probe = Signal(object)

    def __init__(self, dialog, scan, label):
        super().__init__(dialog)
        self.scan = scan
        self.label = label
        self.token = None
        self.deadline = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.check)
        self.probe.connect(dialog.owner.session.check_discovery_access)
        dialog.owner.session.access_checked.connect(self.checked)
        dialog.finished.connect(self.cancel)

    def begin(self, retry=False):
        self.cancel()
        if retry:
            self.label.setText("Windows access rule detected. Searching again…")
        elif sys.platform == "win32":
            self.token = object()
            self.label.setText(
                "Searching… Windows may ask about network access. "
                "Only allow access on a network you trust."
            )
        else:
            self.label.setText("Looking for OCA monitors on the local network…")

    def cancel(self):
        self.timer.stop()
        self.token = None

    def edited(self):
        if self.token is not None:
            self.cancel()
            self.label.setText("Automatic retry cancelled. Search again or use the entered address.")

    def finish(self, result, empty):
        if result.found or result.error:
            self.cancel()
            if result.error:
                self.label.setText(result.error)
            return
        if self.token is not None and result.firewall_hint == "missing":
            self.label.setText(
                "No replies yet. If Windows asks, choose access for your trusted network. "
                "A new allow rule triggers one retry within 30 seconds. You can search again now."
            )
            self.deadline = monotonic() + 30
            self.timer.start(250)
            return
        self.cancel()
        if result.firewall_hint == "blocked":
            self.blocked()
        else:
            self.label.setText(empty)

    def check(self):
        if self.token is None:
            return
        if not self.parent().isVisible() or monotonic() >= self.deadline:
            self.stop_waiting()
            return
        self.probe.emit(self.token)

    def blocked(self):
        self.label.setText(
            "No replies. Windows reports a matching block rule. "
            "Review access for this copy of the app or enter an IPv4 address."
        )

    def stop_waiting(self):
        self.cancel()
        self.label.setText("No replies. Check the LAN, search again or enter an IPv4 address.")

    @Slot(object, str)
    def checked(self, token, status):
        if token is not self.token or self.token is None:
            return
        if not self.parent().isVisible() or monotonic() >= self.deadline:
            self.stop_waiting()
        elif status == "missing":
            self.timer.start(1500)
        elif status == "allow" and self.parent().owner.busy:
            # A status read can start while the worker checks the rule. Dispatch
            # would refuse the scan, so keep the same token and original deadline.
            self.timer.start(250)
        elif status == "allow":
            self.stop_waiting()
            self.scan(retry=True)
        elif status == "blocked":
            self.cancel()
            self.blocked()
        else:
            self.stop_waiting()
