"""Review an offline preparation checklist without acquiring a live device or microphone."""

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .dialogs import button, card, label, row
from .inventoryfile import load_report
from .verificationplan import build_plan, demo_reports, save_plan

_TABS = """
QTabWidget::pane { border: 0; margin-top: 4px; }
QTabBar::tab {
  color: #bac7d7; background: #1b2029; padding: 7px 12px;
  border: 2px solid transparent; border-bottom-color: #39424f;
}
QTabBar::tab:hover { background: #262d37; }
QTabBar::tab:selected { color: #6be6bc; border-bottom-color: #6be6bc; }
QTabBar:focus::tab:selected { border-color: #a5d9ff; }
QScrollArea, QWidget#planPage { background: #101318; border: 0; }
QLabel#stepTitle { color: #edf2f9; font-weight: 600; }
QPushButton[review="pending"]:checked { background: #bac7d7; border-color: #bac7d7; }
QPushButton[review="attention"]:checked { background: #ffcb74; border-color: #ffcb74; }
QPushButton:checked:focus { border-color: #283775; }
"""


class VerificationPlanDialog(QDialog):
    def __init__(self, owner, *, demo=False):
        super().__init__(owner)
        self.demo = demo
        self.before = self.after = self.plan = None
        self.choices = {}
        self.reviews = {}
        self.setWindowTitle("Verification plan  ·  ADAM Controller")
        self.resize(720, 610)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        self.hardware = label("Hardware NOT RUN", "pill")
        self.hardware.setAccessibleName(self.hardware.text())
        layout.addLayout(row(label("Verification plan", "heading"), None, self.hardware))
        layout.addWidget(
            label(
                "Offline review only. Check slot order before you start. "
                "Changing reports clears your reviews.",
                wrap=True,
            )
        )
        self.baseline = button("Open baseline…", partial(self.choose, True))
        self.followup = button("Add follow-up…", partial(self.choose, False))
        self.remove_followup = button(
            "Remove", self.remove, "chip", "Remove the follow-up inventory"
        )
        self.remove_followup.setAccessibleName("Remove follow-up inventory")
        self.sample = button("Demo pair", self.example, "chip")
        self.sample.setVisible(demo)
        self.sample.setEnabled(demo)
        layout.addLayout(row(self.baseline, self.followup, self.remove_followup, None, self.sample))
        self.followup.setEnabled(False)
        self.remove_followup.setEnabled(False)
        self.progress = label("Open a baseline inventory to begin.", wrap=True)
        layout.addWidget(self.progress)
        self.empty, box = card()
        box.addStretch()
        box.addWidget(label("SAVED INVENTORIES", "kicker"))
        box.addWidget(
            label(
                "Choose an anonymous inventory JSON file exported from Device information "
                "or Explorer. You can add a later inventory to see what changed.",
                "",
                wrap=True,
            )
        )
        box.addWidget(
            label(
                "Review each slot separately. Export your plan before closing. "
                "These marks record your preparation only.",
                wrap=True,
            )
        )
        box.addStretch()
        layout.addWidget(self.empty, 1)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(_TABS)
        self.tabs.setAccessibleName("Verification steps by inventory slot")
        self.tabs.hide()
        layout.addWidget(self.tabs, 1)
        self.notice = label("", wrap=True)
        layout.addWidget(self.notice)
        self.export_text = button("Export text…", partial(self.save, True))
        self.export_json = button("Export JSON…", partial(self.save, False), "primary")
        self.export_text.setEnabled(False)
        self.export_json.setEnabled(False)
        self.close_button = button("Close", self.reject)
        layout.addLayout(row(self.export_text, self.export_json, None, self.close_button))
        self.baseline.setFocus()

    def choose(self, baseline):
        kind = "baseline" if baseline else "follow-up"
        path, _ = QFileDialog.getOpenFileName(self, f"Open {kind} inventory", "", "JSON (*.json)")
        if not path:
            return
        try:
            doc = load_report(path)
            if baseline:
                self.replace(doc)
            else:
                self.replace(self.before, doc)
        except (OSError, ValueError):
            self.notice.setText(
                "Choose a valid inventory JSON file up to 64 KiB. Your plan is unchanged."
            )

    def example(self):
        if self.demo:
            self.replace(*demo_reports())

    def remove(self):
        if self.after is not None:
            self.replace(self.before)
            self.followup.setFocus()

    def replace(self, before, after=None):
        plan = build_plan(before, after)
        self.before, self.after, self.plan = before, after, plan
        self.reviews.clear()
        self.choices.clear()
        while self.tabs.count():
            page = self.tabs.widget(0)
            self.tabs.removeTab(0)
            page.deleteLater()
        for slot in plan["slots"]:
            self.add_slot(slot)
        self.empty.hide()
        self.tabs.show()
        self.followup.setEnabled(True)
        self.followup.setText("Follow-up…" if after else "Add follow-up…")
        self.remove_followup.setEnabled(after is not None)
        self.export_json.setEnabled(True)
        self.export_text.setEnabled(True)
        self.notice.setText("Review the preparation steps. No monitor commands will be sent.")
        self.update_progress()

    def add_slot(self, slot):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("planPage")
        page.setAttribute(Qt.WA_StyledBackground)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 8, 4)
        layout.setSpacing(10)
        position = f"Slot {slot['slot']}"
        model = slot["model"] or "Unknown"
        layout.addWidget(label(slot["status"], "", wrap=True))
        for index, step in enumerate(slot["steps"], 1):
            frame, box = card()
            box.setContentsMargins(12, 10, 12, 10)
            box.setSpacing(6)
            box.addWidget(label(f"{index}. {step['title']}", "stepTitle", wrap=True))
            box.addWidget(label(step["detail"], wrap=True))
            group = QButtonGroup(frame)
            controls = self.choices[step["id"]] = {}
            for state in ("pending", "reviewed", "attention"):
                action = partial(self.review, step["id"], state)
                choice = button(state.title(), action, "chip")
                choice.setProperty("review", state)
                choice.setAccessibleName(f"{position}, {step['title']}, {state}")
                choice.setCheckable(True)
                choice.setChecked(step["review"] == state)
                group.addButton(choice)
                controls[state] = choice
            box.addLayout(row(*controls.values(), None))
            layout.addWidget(frame)
        layout.addStretch()
        scroll.setWidget(page)
        self.tabs.addTab(scroll, f"{position}  ·  {model}")

    def review(self, key, state):
        if state == "pending":
            self.reviews.pop(key, None)
        else:
            self.reviews[key] = state
        # Keep the same widgets so neither the scroll position nor focus moves.
        self.plan = build_plan(self.before, self.after, reviews=self.reviews)
        self.update_progress()
        self.notice.setText("Review updated. Export to keep your plan before closing.")

    def update_progress(self):
        total = len(self.choices)
        attention = sum(value == "attention" for value in self.reviews.values())
        count = len(self.reviews)
        scope = "Baseline + follow-up" if self.after else "Baseline only"
        self.progress.setText(
            f"{scope}   ·   {total - count} pending   ·   "
            f"{count - attention} reviewed   ·   {attention} attention"
        )

    def save(self, text):
        if self.plan is None:
            return
        suffix = "txt" if text else "json"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export a new verification plan",
            f"verification-plan.{suffix}",
            "Text (*.txt)" if text else "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            save_plan(path, self.plan, text=text)
        except FileExistsError:
            self.notice.setText("Choose a new file name. Existing files are protected.")
        except (OSError, ValueError):
            self.notice.setText("Could not save the plan. Choose another location.")
        else:
            self.notice.setText("Saved the offline plan. Hardware remains untested.")


def show_plan(owner, *, demo=False):
    dialog = VerificationPlanDialog(owner, demo=demo)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
