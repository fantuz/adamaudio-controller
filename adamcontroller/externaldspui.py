"""Desktop preview for non-applying external-DSP interchange files."""

from functools import partial

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QFileDialog, QPlainTextEdit, QVBoxLayout

from .desktopcontrols import ChoiceBox
from .dialogs import button, label, row
from .externaldsp import TOPOLOGIES, build_plan, describe
from .externaldspio import load, save


class ExternalDspDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("External DSP handoff  ·  ADAM Controller")
        self.resize(760, 620)
        self.plan = build_plan()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.badge = label("OFFLINE · APPLY UNAVAILABLE", "pill")
        self.badge.setAccessibleName(self.badge.text())
        layout.addLayout(row(label("External DSP handoff", "heading"), None, self.badge))
        layout.addWidget(
            label(
                "Semantic interchange only. ADAM LAN and third-party DSP management use "
                "unrelated protocols. This preview opens neither one.",
                wrap=True,
            )
        )
        self.topology = ChoiceBox("Signal-chain topology")
        self.topology.addItem("Transparent front-end · DSP before Sub8", TOPOLOGIES[0])
        self.topology.addItem("Active 2×4 rehearsal · conflict review", TOPOLOGIES[1])
        self.topology.currentIndexChanged.connect(self.rebuild)
        self.open_button = button("Open interchange…", self.open)
        layout.addLayout(row(label("Topology"), self.topology, None, self.open_button))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("External DSP interchange preview")
        self.preview.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        layout.addWidget(self.preview, 1)
        self.notice = label("No LAN, USB, microphone or playback session opened.", wrap=True)
        layout.addWidget(self.notice)
        self.export_text = button("Export text…", partial(self.export, True))
        self.export_json = button("Export JSON…", partial(self.export, False), "primary")
        self.close_button = button("Close", self.reject)
        layout.addLayout(row(self.export_text, self.export_json, None, self.close_button))
        self.render()

    def rebuild(self):
        topology = self.topology.currentData()
        if topology in TOPOLOGIES:
            self.plan = build_plan(topology)
            self.notice.setText("Rehearsal updated. Apply remains unavailable.")
            self.render()

    def render(self):
        self.preview.setPlainText(describe(self.plan))
        self.preview.moveCursor(QTextCursor.Start)

    def open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open external-DSP interchange", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            plan = load(path)
        except (OSError, ValueError):
            self.notice.setText("Choose a valid interchange JSON file up to 128 KiB.")
            return
        self.plan = plan
        index = self.topology.findData(plan["topology"])
        self.topology.blockSignals(True)
        self.topology.setCurrentIndex(index)
        self.topology.blockSignals(False)
        self.render()
        self.notice.setText("Validated offline. Apply remains unavailable.")

    def export(self, text):
        suffix = "txt" if text else "json"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export a new external-DSP preview",
            f"external-dsp-handoff.{suffix}",
            "Text (*.txt)" if text else "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            save(path, self.plan, text=text)
        except FileExistsError:
            self.notice.setText("Choose a new file name. Existing files are protected.")
        except (OSError, ValueError):
            self.notice.setText("Could not save the preview. Choose another location.")
        else:
            self.notice.setText("Saved the offline interchange preview. Hardware remains NOT RUN.")


def show_external_dsp(owner):
    dialog = ExternalDspDialog(owner)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
