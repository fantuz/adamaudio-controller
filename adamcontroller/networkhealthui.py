"""Read-only network diagnostics using the controller's existing socket worker."""

from time import monotonic

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .backplate import SPECS
from .dialogs import button, label, row
from .networkhealth import sample_health
from .reviewui import fit_dialog, table

WATCH_LIMIT = 12 * 60 * 60


def _name(key):
    return SPECS[key].label if key in SPECS else key.capitalize()


def _display(key, value):
    if value is None:
        return "Unknown"
    if key in SPECS:
        return SPECS[key].display(value)
    if key == "level":
        return f"{value / 2:g} dB"
    if type(value) is bool:
        return "On" if value else "Off"
    return str(value)


class ActivityStrip(QWidget):
    """Readback times for the selected slot and control. Never infer press times."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(36)
        self.samples = ()

    def plot(self, samples):
        if samples != self.samples:
            self.samples = samples
            self.update()

    def paintEvent(self, event):
        if not self.samples:
            return
        painter = QPainter(self)
        start = self.samples[0].elapsed_s
        span = max(0.001, self.samples[-1].elapsed_s - start)
        painter.fillRect(self.rect(), QColor("#171c24"))
        for y, word, color in ((0, "Hint", "#6be6bc"), (18, "Poll", "#a6caff")):
            painter.setPen(QColor(color))
            painter.drawText(6, y + 14, word)
            for sample in self.samples:
                if (sample.source == "Poll") == (word == "Poll"):
                    x = 58 + round((self.width() - 66) * (sample.elapsed_s - start) / span)
                    painter.fillRect(x, y + 3, 4, 12, QColor(color))
        painter.end()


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
        changes_page = QWidget()
        content = QVBoxLayout(changes_page)
        content.setContentsMargins(0, 6, 0, 0)
        self.changes = table(("Elapsed", "Slot", "Control", "Before", "After", "Source", "Lag ms"))
        self.changes.setAccessibleName("Recent setting changes with local values")
        self.changes.horizontalHeader().setMinimumSectionSize(102)
        self.caption = label("", wrap=True)
        self.strip = ActivityStrip()
        self.visible_changes = ()
        self.changes.currentCellChanged.connect(self.show_control)
        content.addWidget(self.changes, 1)
        content.addWidget(self.caption)
        content.addWidget(self.strip)
        self.counts = table(("Slot", "Control", "Field hint", "Filter hint", "Poll"))
        self.counts.horizontalHeader().setMinimumSectionSize(112)
        self.counts.setAccessibleName("Detection counts for retained changes by slot and control")
        tabs.addTab(changes_page, "Changes")
        tabs.addTab(self.counts, "Counts")
        layout.addWidget(tabs, 1)
        self.panels = QCheckBox("Include rear panels")
        self.panels.setToolTip(
            "Read one panel per poll, alternating on a pair. No changes are sent."
        )
        layout.addWidget(self.panels)
        self.alert = label("", wrap=True)
        self.alert.setStyleSheet("color:#ffd08a")
        self.alert.hide()
        layout.addWidget(self.alert)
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
            and not getattr(w, "recovery", False)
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
            self.watch_session = (self.health.mode, self.health.reconnects)
            self.first_change = self.health.change_count
            self.next_panel = 0
            self.first_panels = tuple(self.health.panel_samples)
            self.include_panels = self.panels.isChecked()
            self.health.add("Monitoring started")
            self.watch.setText("Stop monitoring")
            self.poll_timer.start(2200)
            self.poll()
        self.refresh()

    def poll(self):
        if self.started is None:
            return
        if not self.same_connection() or monotonic() - self.started >= WATCH_LIMIT:
            self.stop()
            return
        if not self.owner.busy:
            if self.include_panels:
                if self.owner.dispatch("panel_read", self.next_panel):
                    self.next_panel = (self.next_panel + 1) % len(self.target)
            else:
                self.owner.dispatch("poll")

    def same_connection(self):
        return (
            self.eligible()
            and not self.health.failed
            and self.health.identity == self.target
            and self.watch_session == (self.health.mode, self.health.reconnects)
        )

    def show_control(self):
        if not self.visible_changes:
            self.caption.setText("No changes on readback. Select a row to see its timing.")
            self.strip.plot(())
            self.strip.hide()
            return
        index = self.changes.currentRow()
        chosen = self.visible_changes[index if 0 <= index < len(self.visible_changes) else -1]
        selected = tuple(
            item
            for item in self.visible_changes
            if (chosen.slot, chosen.field) == (item.slot, item.field)
        )
        caption = (
            f"Slot {chosen.slot} · {_name(chosen.field)} · {len(selected)} changes · "
            f"{selected[0].elapsed_s:.2f} to {selected[-1].elapsed_s:.2f} s"
        )
        self.caption.setText(caption)
        self.strip.setAccessibleName(caption)
        self.strip.plot(selected)
        self.strip.show()

    def refresh(self):
        example = self.demo()
        if not example:
            self.health = self.owner.network_health
        self.sample.setVisible(example)
        self.watch.setVisible(not example)
        self.panels.setVisible(not example)
        self.panels.setEnabled(self.started is None and self.eligible())
        showing_sample = self.health is not self.owner.network_health
        self.sample.setText("Clear example" if showing_sample else "View example")
        if self.started is not None and not self.same_connection():
            self.stop()
        data = self.health.report()
        slots = data["slots"]
        age = data["readback_age_s"]
        flag = "STALE" if data["stale"] else "CURRENT"
        self.badge.setText(
            f"{data['mode']}  ·  {flag}" if slots and not showing_sample else data["mode"]
        )
        self.watch.setEnabled(self.eligible() and not self.health.failed)
        warning = self.started is not None and self.health.change_count > self.first_change
        self.alert.setVisible(warning)
        if warning:
            self.alert.setText(
                "A change was detected on readback. Review Changes before editing."
            )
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
            scope = "Channels only"
            if self.include_panels:
                counts = [
                    str(self.health.panel_samples[i] - self.first_panels[i])
                    for i in range(len(self.target))
                ]
                scope = "Panel reads by slot · " + " / ".join(counts)
            status = f"{scope} · {int(monotonic() - self.started)} s · Stops on loss, close or after 12 h."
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
        history = tuple(self.health.history)
        if history != self.visible_changes or not self.caption.text():
            self.visible_changes = history
            _update(
                self.changes,
                [
                    (
                        f"{item.elapsed_s:.3f} s",
                        str(item.slot),
                        _name(item.field),
                        _display(item.field, item.before),
                        _display(item.field, item.after),
                        item.source,
                        "—" if item.hint_ms is None else f"{item.hint_ms:g}",
                    )
                    for item in history
                ],
            )
            _update(
                self.counts,
                [
                    (
                        str(c["slot"]),
                        _name(c["field"]),
                        str(c["field_hint"]),
                        str(c["filter_hint"]),
                        str(c["poll"]),
                    )
                    for c in data["changes_by_field"]
                ],
            )
            self.show_control()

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
