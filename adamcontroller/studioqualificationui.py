"""Studio review and qualification preparation, entirely offline."""

from copy import deepcopy
from functools import partial

from PySide6.QtWidgets import QDialog, QFileDialog, QHeaderView, QVBoxLayout, QWidget

from .dialogs import button, card, label, row
from .reviewui import fit_dialog, populate, table
from .studioqualification import (
    STAGES,
    build_bundle,
    crosswalk,
    load_progress,
    progress_path,
    recovery_round_trip,
    save_bundle,
    save_progress,
    summarize_evidence,
    workflow_digest,
)


class CrosswalkDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Field and bench crosswalk  ·  ADAM Controller")
        layout = QVBoxLayout(self)
        layout.addWidget(label("Field and bench crosswalk", "heading"))
        layout.addWidget(
            label(
                "A01–A22 field checks and H01–H26 bench cases stay independent. "
                "A shared topic never copies or promotes a result.",
                wrap=True,
            )
        )
        self.grid = table(("Field", "Field check", "Related bench cases", "Result"))
        populate(
            self.grid,
            [
                (row["field"], row["field_check"], ", ".join(row["bench"]), "NOT RUN")
                for row in crosswalk()
            ],
        )
        self.grid.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.grid, 1)
        layout.addLayout(row(label("Hardware and acoustics · NOT RUN", "pill"), None, button("Close", self.accept)))
        fit_dialog(self, 860, 620)


class StudioQualification(QWidget):
    """One stopped dashboard over existing Studio tools and anonymous evidence."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.store = progress_path(owner.path)
        self.progress = None
        self.handoff = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 12, 1, 1)
        layout.setSpacing(10)

        scope, scope_box = card()
        self.summary = label("", "heading", wrap=True)
        self.mode = label("SOFTWARE REVIEW", "pill")
        scope_box.addLayout(row(self.summary, None, self.mode))
        self.source = label("", wrap=True)
        self.source.setAccessibleName("Workflow scope and redacted evidence status")
        scope_box.addWidget(self.source)
        layout.addWidget(scope)

        self.grid = table(("Stage", "Review", "What this establishes"))
        self.grid.setAccessibleName("Studio software review stages")
        self.grid.setTabKeyNavigation(False)
        self.grid.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.grid.currentCellChanged.connect(self.selection)
        layout.addWidget(self.grid, 1)

        self.open = button("Open step", self.open_stage, "primary")
        self.reviewed = button("Reviewed", partial(self.mark, "reviewed"))
        self.attention = button("Needs attention", partial(self.mark, "attention"))
        self.clear = button("Clear mark", partial(self.mark, None))
        layout.addLayout(row(self.open, self.reviewed, self.attention, self.clear, None))

        self.notice = label("", wrap=True)
        self.notice.setMinimumHeight(38)
        layout.addWidget(self.notice)
        self.capture = button("Capture redacted evidence", self.capture_evidence)
        self.verify = button("Verify stopped recovery", self.verify_recovery)
        self.checks = button("Field / bench crosswalk…", self.show_crosswalk)
        self.export_json = button("Export JSON…", partial(self.export, False))
        self.export_html = button("Export printable HTML…", partial(self.export, True))
        layout.addLayout(row(self.capture, self.verify, self.checks, None))
        layout.addLayout(row(self.export_json, self.export_html, None))
        layout.addWidget(
            label(
                "Exports contain anonymous models, counts, review marks and evidence digests. "
                "Names, paths, addresses, serials, notes and tokens are excluded.",
                wrap=True,
            )
        )
        self.reload()

    def target_id(self):
        return self.owner.target.currentData()

    def _attached(self):
        pairs = self.owner.studio.targets(self.target_id())
        keys = [(pair.id, side) for pair in pairs for side in (0, 1)]
        return [self.owner.speakers.snapshots[key] for key in keys if key in self.owner.speakers.snapshots]

    def reload(self):
        if self.target_id() is None:
            return
        self.progress, status = load_progress(self.store, self.owner.studio, self.target_id())
        messages = {
            "new": "No saved review for this target.",
            "resumed": "Resumed the stopped software review.",
            "stale": "Saved progress belongs to a different Studio state or target. Nothing was applied.",
            "corrupt": "Saved progress could not be verified. Nothing was applied.",
        }
        self.notice.setText(messages[status])
        self.refresh()

    def refresh(self):
        if self.progress is None or self.target_id() is None:
            return
        pairs = self.owner.studio.targets(self.target_id())
        models = ", ".join(pair.model for pair in pairs)
        self.summary.setText(
            f"{len(pairs)} anonymous pair" + ("s" if len(pairs) != 1 else "") + f"   ·   {models}"
        )
        rows = []
        for stage in STAGES:
            review = self.progress["reviews"].get(stage.key, "pending")
            rows.append((stage.key, stage.title, review.title(), stage.detail))
        selected = self.grid.currentRow()
        populate(self.grid, [row[1:] for row in rows])
        self.grid.setProperty("stageKeys", [row[0] for row in rows])
        self.grid.selectRow(selected if 0 <= selected < len(rows) else 0)
        recorded = len(self.progress["evidence"])
        attached = len(self._attached())
        recovery = "verified" if self.progress["recovery_verified"] else "not verified"
        self.source.setText(
            f"DEMO / OFFLINE   ·   Recovery {recovery}   ·   "
            f"{recorded} redacted evidence entr{'y' if recorded == 1 else 'ies'} saved   ·   "
            f"{attached} session attachment{'s' if attached != 1 else ''} available"
        )
        complete = self.progress["reviews"] == {stage.key: "reviewed" for stage in STAGES}
        enabled = complete and self.progress["recovery_verified"]
        self.export_json.setEnabled(enabled)
        self.export_html.setEnabled(enabled)
        self.selection()

    def selection(self, *_):
        selected = self.grid.currentRow() >= 0
        for item in (self.open, self.reviewed, self.attention, self.clear):
            item.setEnabled(selected)

    def stage(self):
        index = self.grid.currentRow()
        keys = self.grid.property("stageKeys") or []
        return keys[index] if 0 <= index < len(keys) else None

    def _save(self, candidate):
        try:
            save_progress(self.store, candidate)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return False
        self.progress = candidate
        self.refresh()
        return True

    def mark(self, state):
        key = self.stage()
        if key is None:
            return
        if self.progress["digest"] != workflow_digest(self.owner.studio, self.target_id()):
            self.reload()
            return
        candidate = deepcopy(self.progress)
        if state is None:
            candidate["reviews"].pop(key, None)
        else:
            candidate["reviews"][key] = state
        if self._save(candidate):
            self.notice.setText(
                "Review mark saved separately from the Studio. Hardware remains NOT RUN."
            )

    def open_stage(self):
        key = self.stage()
        if key == "target":
            self.owner.tabs.setCurrentIndex(0)
        elif key == "topology":
            self.owner.tabs.setCurrentIndex(1)
        elif key == "checkpoint":
            self.owner.open_backups()
        elif key == "calibration":
            self.owner.open_balance()
        elif key == "project":
            self.owner.open_projects()
        elif key == "routes":
            self.owner.tabs.setCurrentWidget(self.owner.automation)
        elif key == "qualification":
            self.owner.open_verification_plan()

    def begin_handoff(self, title):
        self.handoff = (title, workflow_digest(self.owner.studio, self.target_id()))
        self.notice.setText(f"Opening {title}. Lab and automation are stopped.")

    def finish_handoff(self):
        if self.handoff is None:
            return
        title, before = self.handoff
        self.handoff = None
        after = workflow_digest(self.owner.studio, self.target_id())
        if before != after:
            self.reload()
            self.notice.setText(f"{title} returned to a changed target. Previous review was not applied.")
        else:
            self.notice.setText(f"Returned from {title} with the same target binding.")
            self.refresh()

    def capture_evidence(self):
        try:
            evidence = summarize_evidence(self._attached())
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        candidate = deepcopy(self.progress)
        candidate["evidence"] = evidence
        if self._save(candidate):
            self.notice.setText(
                "Saved an anonymous evidence ledger. Source attachments remain unchanged."
            )

    def verify_recovery(self):
        self.owner.automation.stop()
        self.owner.lab.stop()
        candidate = deepcopy(self.progress)
        candidate["recovery_verified"] = recovery_round_trip(self.owner.studio)
        if self._save(candidate):
            self.notice.setText(
                "Verified an independent stopped copy. No service, device or audio access was used."
            )

    def show_crosswalk(self):
        dialog = CrosswalkDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def export(self, html):
        suffix = "html" if html else "json"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export a new Studio qualification bundle",
            f"studio-qualification.{suffix}",
            "HTML (*.html)" if html else "JSON (*.json)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path:
            return
        try:
            report = build_bundle(self.owner.studio, self.target_id(), self.progress)
            save_bundle(path, report, html=html)
        except ValueError as exc:
            self.notice.setText(str(exc))
        else:
            self.notice.setText(
                "Saved the redacted software-review bundle. Hardware remains NOT RUN."
            )
