"""Read-only network diagnostics using the controller's existing socket worker."""

from time import monotonic

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from .dialogs import button, label, row
from .networkhealth import sample_health
from .reviewui import fit_dialog, table

WATCH_LIMIT = 12 * 60 * 60


def _update(grid, rows):
    """Refresh changed cells only. Leave focus and selection with the reader."""
    if grid.rowCount() != len(rows):
        grid.setRowCount(len(rows))
    for i, values in enumerate(rows):
        for j, text in enumerate(values):
            item = grid.item(i, j)
            if item is None:
                item = QTableWidgetItem()
                grid.setItem(i, j, item)
            if item.text() != text:
                item.setText(text)
                item.setToolTip(text)


def _metrics(p):
    hint = p["latest_hint_to_read_ms"]
    return (
        f"{int(p['session_seconds'])} s",
        str(p["replies"]),
        f"{p['failures']}  /  {p['timeouts']}",
        str(p["read_retries"]),
        str(p["samples"]),
        "  /  ".join(
            "—" if p[k] is None else f"{p[k]:.2f}" for k in ("median_ms", "p95_ms", "maximum_ms")
        ),
        str(p["subscriptions"]),
        str(p["notification_batches"]),
        f"{p['after_hint']}  /  {p['polls_without_hint']}",
        "—" if hint is None else f"{hint:.1f} ms",
        ", ".join(p["observed_changes"]) or "—",
    )


_LABELS = (
    "Session age",
    "Successful replies",
    "Failures / of which timeouts",
    "Identity read retries",
    "Recent samples (up to 256)",
    "Median / p95 / max (ms)",
    "Active subscriptions",
    "Notification batches",
    "Reads after hint / other polls",
    "Latest hint to readback",
    "Last change on a read",
)


class NetworkHealthDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.health = owner.network_health
        self.started = None
        self.target = ()
        self.setWindowTitle("Network health  ·  ADAM Controller")
        fit_dialog(self, 775, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.badge = label("", "pill")
        layout.addLayout(row(label("Network health", "heading"), None, self.badge))
        self.summary = label("", wrap=True)
        layout.addWidget(self.summary)
        tabs = QTabWidget()
        tabs.setAccessibleName("Network observations")
        tabs.setStyleSheet("""
        QTabWidget::pane { border:0; }
        QTabBar::tab { padding:7px 14px; background:#202731; color:#cfdbef;
            border-bottom:2px solid #39424f; }
        QTabBar::tab:selected { border-color:#6be6bc; color:#6be6bc; }
        QTabBar:focus::tab:selected { border-color:#a5d9ff; }
        """)
        self.metrics = table(("Measurement", "Slot 1", "Slot 2"))
        self.metrics.setAccessibleName("Connection statistics by slot")
        self.log = table(("Elapsed", "Observation", "Slot", "Fields"))
        self.log.setAccessibleName("Recent network observations, oldest first")
        for widget in (self.metrics, self.log):
            widget.horizontalHeader().setMinimumSectionSize(145)
            widget.verticalHeader().setDefaultSectionSize(28)
        tabs.addTab(self.metrics, "Connections")
        tabs.addTab(self.log, "Timeline")
        layout.addWidget(tabs, 1)
        layout.addWidget(
            label(
                "Request times measure replies. A notification prompts a fresh read. "
                "Changes may originate at the cabinet or another controller.",
                wrap=True,
            )
        )
        self.notice = label("", wrap=True)
        layout.addWidget(self.notice)
        self.watch = button("Start monitoring", self.toggle, "primary")
        self.sample = button("View example", self.example, "primary")
        self.export = button(
            "Export JSON…", self.save, help_text="Save anonymous statistics and timeline"
        )
        layout.addLayout(
            row(self.watch, self.sample, self.export, None, button("Close", self.reject))
        )
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.refresh)
        self.update_timer.start(1000)
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.poll)
        self.refresh()

    def eligible(self):
        w = self.owner
        return bool(
            self.health is w.network_health
            and w.live
            and w.pair
            and not w.enabled
            and not w.closing
            and not w.pending
            and tuple((ch.model, ch.serial) for ch in w.pair) == self.health.identity
        )

    def demo(self):
        w = self.owner
        return not w.live and w.network_health.mode == "Demo" and w.demo_enabled

    def example(self):
        if not self.demo():
            return
        if self.health is self.owner.network_health:
            self.health = sample_health()
        else:
            self.health = self.owner.network_health
        self.refresh()

    def stop(self):
        self.poll_timer.stop()
        if self.started is not None:
            self.health.add("Monitoring stopped")
        self.started = None
        self.target = ()
        self.watch.setText("Start monitoring")

    def toggle(self):
        if self.started is not None:
            self.stop()
        elif self.eligible():
            self.started = monotonic()
            self.target = self.health.identity
            self.health.add("Monitoring started")
            self.watch.setText("Stop monitoring")
            self.poll_timer.start(2200)
            self.poll()
        self.refresh()

    def poll(self):
        if self.started is None:
            return
        if (
            not self.eligible()
            or self.health.identity != self.target
            or self.health.failed
            or monotonic() - self.started >= WATCH_LIMIT
        ):
            self.stop()
            return
        if not self.owner.busy:
            self.owner.dispatch("poll")

    def refresh(self):
        example = self.demo()
        if not example:
            self.health = self.owner.network_health
        self.sample.setVisible(example)
        self.watch.setVisible(not example)
        showing_sample = self.health is not self.owner.network_health
        self.sample.setText("Clear example" if showing_sample else "View example")
        if self.started is not None and (not self.eligible() or self.health.failed):
            self.stop()
        data = self.health.report()
        slots = data["slots"]
        age = data["readback_age_s"]
        flag = "STALE" if data["stale"] else "CURRENT"
        self.badge.setText(
            f"{data['mode']}  ·  {flag}" if slots and not showing_sample else data["mode"]
        )
        self.watch.setEnabled(self.eligible() and not self.health.failed)
        self.export.setEnabled(bool(slots or data["timeline"]))
        if not slots:
            self.summary.setText(
                "No socket measurements. Connect an A Series monitor or a local simulator "
                "to see network timing. Demo uses no sockets."
            )
        else:
            age_text = "No verified readback" if age is None else f"Readback {age:.1f} s ago"
            self.summary.setText(
                f"{age_text}   ·   {data['read_cycles']} reads   ·   "
                f"{data['failed_operations']} failed operations   ·   "
                f"{data['same_target_reconnects']} reconnects"
            )
        if example:
            status = "The example uses generated values. No network request is sent."
        elif self.started is not None:
            status = f"Read-only monitoring for {int(monotonic() - self.started)} s. Stops on loss, close or after 12 h."
        elif self.health.failed:
            status = "An operation failed. Check the connection and verify the monitors again."
        elif not self.eligible():
            status = "Connect and lock the controls to start read-only monitoring."
        else:
            status = "Monitoring paused. Start to read the connected monitors every 2.2 seconds."
        self.notice.setText(status)
        self.metrics.setColumnHidden(2, len(slots) < 2)
        rows = []
        if slots:
            for j, p in enumerate(slots, 1):
                title = f"Slot {p['slot']}"
                if self.metrics.horizontalHeaderItem(j).text() != title:
                    self.metrics.horizontalHeaderItem(j).setText(title)
            rows = list(zip(_LABELS, *(_metrics(p) for p in slots)))
        _update(self.metrics, rows)
        _update(
            self.log,
            [
                (
                    f"{item['elapsed_s']:.2f} s",
                    item["observation"],
                    str(item["slot"] or "—"),
                    ", ".join(item["fields"]) or "—",
                )
                for item in data["timeline"]
            ],
        )

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export anonymous network observations",
            "network-health.json",
            "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            self.health.save(path)
        except FileExistsError:
            self.export.setText("File exists · Retry…")
        except (ValueError, OSError):
            self.export.setText("Save failed · Retry…")
        else:
            self.export.setText("Saved · Export…")

    def done(self, code):
        self.stop()
        self.update_timer.stop()
        super().done(code)


def show_network(owner):
    if owner._wait_for_poll(lambda: show_network(owner), navigation=True):
        return
    dialog = NetworkHealthDialog(owner)
    try:
        dialog.exec()
    finally:
        dialog.stop()
        dialog.deleteLater()
