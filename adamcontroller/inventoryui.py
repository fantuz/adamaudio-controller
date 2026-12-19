"""A read-only view over observations already received by Device information or Explorer."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QGridLayout, QMessageBox, QVBoxLayout

from .dialogs import button, card, label, row
from .inventory import FRESH_SECONDS, replay
from .updates import CAUTION, HOW_TO

_FIELDS = (
    ("model", "Model"),
    ("profile", "Profile"),
    ("support", "Profile scope"),
    ("source", "Source"),
    ("age_seconds", "Last observation"),
    ("status", "Build status"),
    ("application", "Application build"),
    ("build_id", "Firmware ID"),
    ("bootloader", "Bootloader #0"),
    ("comparison", "Package check"),
)


class InventoryDialog(QDialog):
    def __init__(self, owner, readings, *, demo):
        super().__init__(owner)
        self.readings = self.current = readings
        self.demo = demo
        self.events = None
        self.setWindowTitle("Firmware inventory  ·  ADAM Controller")
        self.resize(680, 500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.badge = label("READ ONLY", "pill")
        self.compare = button("Compare…", self.show_comparison, "chip")
        self.guide = button("Update guide", self.show_guide, "chip")
        layout.addLayout(
            row(label("Firmware inventory", "heading"), None, self.compare, self.guide, self.badge)
        )
        self.context = label("", wrap=True)
        layout.addWidget(self.context)
        frame, box = card()
        grid = QGridLayout()
        self.grid = grid
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        for r, (_, title) in enumerate(_FIELDS, 1):
            grid.addWidget(label(title), r, 0)
        self.columns = []
        for index in (1, 2):
            title = f"Slot {index}"
            cells = {"slot": label(title.upper(), "kicker")}
            grid.addWidget(cells["slot"], 0, index)
            grid.setColumnStretch(index, 1)
            for r, (key, field) in enumerate(_FIELDS, 1):
                cell = label("", "", wrap=True)
                cell.setAccessibleName(f"{title} {field}")
                cells[key] = cell
                grid.addWidget(cell, r, index)
            self.columns.append(cells)
        box.addLayout(grid)
        layout.addWidget(frame, 1)
        layout.addWidget(
            label(
                f"Readings expire after {FRESH_SECONDS} seconds. A bootloader cannot identify the "
                "application build. Only ADAM Control can confirm an update.",
                wrap=True,
            )
        )
        self.notice = label("Exports omit identifiers, addresses and raw responses.", wrap=True)
        layout.addWidget(self.notice)
        self.example = button("Replay faults", self.toggle_replay, "chip")
        self.example.setVisible(demo)
        self.advance = button("Next event", self.next_event, "chip")
        self.export = button("Export JSON…", self.save)
        layout.addLayout(
            row(self.example, self.advance, None, self.export, button("Close", self.reject))
        )
        self.advance.hide()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.render)
        self.finished.connect(self.timer.stop)
        self.timer.start(1000)
        self.session_view()

    def show_comparison(self):
        from .inventorycompareui import show_comparison

        show_comparison(self, self.current)

    def show_guide(self):
        QMessageBox.information(
            self,
            "Check with ADAM Control",
            "This offline comparison uses the local package or a dated reference. "
            "A match cannot confirm the latest firmware.\n\n" + HOW_TO + "\n\n" + CAUTION,
        )

    def session_view(self):
        self.current = self.readings
        self.events = None
        self.example.setText("Replay faults")
        self.advance.hide()
        self.badge.setText("READ ONLY")
        self.context.setText(
            "Latest observations from this window, in monitor selector order. "
            "Return to the previous window to read a monitor."
        )
        self.render()

    def render(self):
        observations = self.current.rows()
        if self.grid.columnStretch(2) != len(observations) - 1:
            self.grid.setColumnStretch(2, len(observations) - 1)
        for index, column in enumerate(self.columns):
            exists = index < len(observations)
            for key, cell in column.items():
                if cell.isHidden() == exists:
                    cell.setVisible(exists)
                if not exists or key == "slot":
                    continue
                value = observations[index][key]
                if key == "age_seconds" and value is not None:
                    value = f"{value} s ago"
                elif key == "comparison" and value:
                    relation = {"older": "Older than", "match": "Matches", "newer": "Newer than"}[
                        value
                    ]
                    reference = (
                        "local package"
                        if observations[index]["reference"] == "local"
                        else "dated reference"
                    )
                    value = f"{relation} {reference}"
                text = value or "Unknown"
                if text != cell.text():
                    cell.setText(text)
        self.export.setEnabled(any(entry["source"] for entry in observations))

    def toggle_replay(self):
        if not self.demo:
            return
        self.notice.clear()
        if self.events is not None:
            self.session_view()
            return
        self.badge.setText("DEMO REPLAY")
        self.example.setText("Back to readings")
        self.advance.show()
        self.events = replay()
        self.next_event()

    def next_event(self):
        if self.events is None:
            return
        self.notice.clear()
        item = next(self.events, None)
        if item is None:
            self.session_view()
            return
        self.current, description = item
        self.context.setText(description)
        self.render()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save a new anonymous report",
            "firmware-inventory.json",
            "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        self.render()
        try:
            self.current.save(path)
        except FileExistsError:
            self.notice.setText("Choose a new file name. Existing files are protected.")
        except OSError:
            self.notice.setText("Could not save the report. Choose another location.")
        else:
            self.notice.setText("Saved an anonymous inventory report.")


def show_inventory(owner, readings, *, demo):
    dialog = InventoryDialog(owner, readings, demo=demo)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
