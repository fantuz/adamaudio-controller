"""Review stereo snapshots without a connection or any control writes."""

from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QHeaderView, QMenu, QVBoxLayout

from .audit import firmware_example, load_evidence, profile_example
from .dialogs import button, label, row
from .health import ALLOW, inspect_pair
from .presets import LABELS, load_preset
from .reviewui import fit_dialog, populate, save_text, summary, table


class HealthDialog(QDialog):
    def __init__(self, parent=None, pair=None, reference=None, *, demo=False):
        super().__init__(parent)
        self.demo_enabled = getattr(getattr(parent, "owner", parent), "demo_enabled", True)
        self.pair = self.report = None
        self.rows = []
        self.setWindowTitle("Stereo health  ·  ADAM Controller")
        fit_dialog(self, 860, 580)
        layout = QVBoxLayout(self)
        self.badge = label("", "pill")
        self.grid = table(["Result", "Setting", "Left", "Right", "Reference L / R"])
        self.grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.grid.currentCellChanged.connect(self.select)
        self.heading = summary()
        self.advice = label("", "", wrap=True)
        self.advice.setMinimumHeight(39)
        self.note = label("", wrap=True)
        self.status = label("", wrap=True)
        self.example = button("Example", self.demo)
        self.open_pair = button("Open pair…", lambda: self.read("pair"))
        self.compare = button("Reference…", lambda: self.read("reference"))
        self.reset = button("Clear reference", self.clear)
        self.attach = button("Explorer files", lambda: None)
        menu = QMenu(self.attach)
        for i, name in enumerate(("Left", "Right")):
            menu.addAction(f"Attach {name}…", lambda checked=False, n=i: self.read(n))
        menu.addAction("Clear both", self.detach)
        self.attach.setMenu(menu)
        self.ignore = button("Intentional differences", lambda: None)
        options = QMenu(self.ignore)
        self.allowed = {}
        for key in LABELS:
            if key in ALLOW:
                action = options.addAction(LABELS[key])
                action.setCheckable(True)
                action.triggered.connect(self.render)
                self.allowed[key] = action
        self.ignore.setMenu(options)
        self.only = QCheckBox("Needs review")
        self.only.toggled.connect(self.render)
        self.save = button("Export", lambda: None, "primary")
        exports = QMenu(self.save)
        for kind in ("html", "json"):
            exports.addAction(kind.upper() + "…", lambda checked=False, k=kind: self.export(k))
        self.save.setMenu(exports)
        layout.addLayout(
            row(label("Stereo health", "heading"), self.badge, None, self.example, self.save)
        )
        layout.addLayout(row(self.open_pair, self.compare, self.reset, None, self.attach))
        layout.addWidget(self.heading)
        layout.addLayout(row(self.only, None, self.ignore))
        layout.addWidget(self.grid, 1)
        layout.addWidget(self.advice)
        layout.addWidget(self.note)
        layout.addLayout(row(self.status, None, button("Close", self.accept)))
        self.example.setVisible(self.demo_enabled)
        if pair:
            self.set_pair(pair, "Demo pair" if demo else "Pair snapshot", reference)
        elif self.demo_enabled:
            self.demo()
        else:
            self.render()

    def demo(self):
        if not self.demo_enabled:
            return
        _, ref = profile_example()
        pair = ref.copy()
        pair.sides[1].update(input="RCA", presence=1)
        self.set_pair(pair, "Example", ref, firmware_example())

    def set_pair(self, pair, source, reference=None, snapshots=(None, None)):
        inspect_pair(pair, reference, snapshots)
        self.pair = pair.copy()
        self.source = source
        self.reference = reference.copy() if reference else None
        self.snapshots = snapshots
        for action in self.allowed.values():
            action.setChecked(False)
        self.render()

    def clear(self):
        self.reference = None
        self.render()

    def detach(self):
        self.snapshots = (None, None)
        self.render()

    def read(self, which):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open stereo preset" if isinstance(which, str) else "Open Explorer export",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            if which == "pair":
                self.set_pair(load_preset(path), "Preset")
                return
            if which == "reference":
                ref = load_preset(path)
                inspect_pair(self.pair, ref, self.snapshots)
                self.reference = ref
            else:
                snapshots = list(self.snapshots)
                snapshots[which] = load_evidence(path)
                inspect_pair(self.pair, self.reference, snapshots)
                self.snapshots = tuple(snapshots)
            self.render()
        except (OSError, ValueError) as exc:
            self.status.setText("Previous review retained. " + str(exc))

    def render(self):
        for widget in (self.compare, self.reset, self.attach, self.ignore, self.only, self.save):
            widget.setEnabled(self.pair is not None)
        if self.pair is None:
            self.badge.setText("LOCAL FILES")
            self.heading.setText("Open a stereo preset to check the pair.")
            return
        self.badge.setText(self.source.upper())
        checked = {k for k, a in self.allowed.items() if a.isChecked()}
        self.report = inspect_pair(
            self.pair, self.reference, self.snapshots, checked, source=self.source
        )
        self.heading.setText(self.report.summary)
        self.note.setText(self.report.note)
        self.reset.setEnabled(self.reference is not None)
        self.ignore.setEnabled(self.reference is None)
        self.ignore.setToolTip(
            "Clear the reference to allow individual offsets."
            if self.reference
            else "A saved reference always takes precedence."
        )
        self.attach.setText(
            "Explorer files · "
            + (" + ".join(n for n, s in zip(("Left", "Right"), self.snapshots) if s) or "None")
        )
        self.rows = [
            r
            for r in self.report.findings
            if not self.only.isChecked() or r.status not in ("Expected", "Match")
        ]
        self.grid.clearSelection()
        populate(
            self.grid,
            [(r.status, r.setting, r.left, r.right, r.reference) for r in self.rows],
            {"Match": "#6be6bc", "Expected": "#a8b5c6", "Drift": "#ff9ca6", "Check": "#ffcb74"},
        )
        if self.rows:
            self.grid.setCurrentCell(0, 0)
        self.select()
        self.status.clear()

    def select(self):
        i = self.grid.currentRow()
        self.advice.setText(
            self.rows[i].advice if 0 <= i < len(self.rows) else "No items need review."
        )

    def export(self, kind):
        if self.report is not None:
            save_text(self, "stereo-health." + kind, self.report.export(kind), self.status)
