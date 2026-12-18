"""Local project library. Index and file operations run in a bounded worker queue."""

import csv
import io
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPointF,
    QRunnable,
    QSignalBlocker,
    Qt,
    QThreadPool,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import libraryarchive, librarydata
from .art import GOLD, INK, MINT
from .dialogs import button, card, label, row
from .library import MAX_LINKS, MAX_VERSIONS, Library
from .reviewui import fit_dialog, summary
from .surveyio import write_new

_STYLE = """
QTabWidget::pane { border:0; margin-top:5px; }
QTabBar::tab { background:#1b2029; color:#bac7d7; padding:9px 14px;
               border-bottom:2px solid #35404f; }
QTabBar::tab:selected { color:#6be6bc; border-color:#6be6bc; }
QTabBar::tab:disabled { color:#778295; }
QComboBox { combobox-popup:0; }
QComboBox QAbstractItemView::item { min-height:28px; padding:0 8px; }
QComboBox QAbstractItemView::item:selected { background:#334c53; color:#edf2f9; }
QLineEdit, QSpinBox, QPlainTextEdit { border:2px solid #39424f; border-radius:6px;
    background:#171c24; color:#edf2f9; padding:6px 8px; selection-background-color:#33546a; }
QSpinBox QLineEdit { border:0; padding:0; }
QTableView { background:#171c24; alternate-background-color:#1d242e;
    color:#edf2f9; border:2px solid #29303c; font-size:13px; }
QHeaderView::section { background:#26313e; color:#c1ccdb; padding:5px; border:0; font-size:12px; }
QTableView::item { padding:4px; }
QTableView::item:selected { background:#2d514e; color:white; }
QTableView:focus, QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus { border-color:#a5d9ff; }
"""
_FIELDS = ("Section", "Setting", "A", "B")
_JSON = "ADAM Controller files (*.json)"
_ARCHIVE = "Studio archive (*.adamproject)"


class _Rows(QAbstractTableModel):
    """One immutable row per result. Only visible cells need Qt objects."""

    def __init__(self, parent, headers):
        super().__init__(parent)
        self.headers = headers
        self.rows = []

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, i, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[i]

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and role == Qt.ToolTipRole:
            return "<qt>" + escape(self.rows[index.row()][index.column()]) + "</qt>"
        if index.isValid() and role in (Qt.DisplayRole, Qt.AccessibleTextRole):
            return self.rows[index.row()][index.column()]


class _List(QTableView):
    def __init__(self, name, *headers):
        super().__init__()
        self.setAccessibleName(name)
        self.items = _Rows(self, headers)
        self.setModel(self.items)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(34)
        self.setTabKeyNavigation(False)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setMinimumHeight(100)

    def fill(self, rows, selected=0):
        with QSignalBlocker(self.selectionModel()):
            self.items.replace(rows)
            if rows:
                self.setCurrentIndex(self.items.index(selected, 0))

    def selected(self, records):
        i = self.currentIndex().row()
        return records[i] if 0 <= i < len(records) else None


class _Preview(QWidget):
    """Shared y scale for both traces. Never infer a gain correction from the overview."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Relative response preview")
        self.setMinimumHeight(80)
        self.setMaximumHeight(165)
        self.traces = ()

    def display(self, *traces):
        self.traces = traces if all(len(values) >= 2 for values in traces) else ()
        self.setVisible(bool(self.traces))
        if self.traces:
            values = [v for trace in traces for v in trace]
            self.bounds = min(values), max(values)
            self.setAccessibleDescription(
                f"Relative preview from {self.bounds[0]:.1f} to {self.bounds[1]:.1f} dB"
            )
            self.update()

    def paintEvent(self, event):
        if not self.traces:
            return
        low, high = self.bounds
        width = self.width() - 24
        bottom = self.height() - 12
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor(INK))
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor("#2a3544"))
            for i in range(5):
                y = int(12 + i * (bottom - 12) / 4)
                p.drawLine(12, y, width + 12, y)
            for trace, color in zip(self.traces, (MINT, GOLD)):
                path = QPainterPath()
                for i, v in enumerate(trace):
                    x = 12 + i * width / (len(trace) - 1)
                    y = (
                        bottom - (v - low) * (bottom - 12) / (high - low)
                        if high > low
                        else self.height() / 2
                    )
                    (path.lineTo if i else path.moveTo)(QPointF(x, y))
                p.setPen(QPen(QColor(color), 2.1, Qt.SolidLine if color == MINT else Qt.DashLine))
                p.drawPath(path)


def _edit(name, length=120):
    w = QLineEdit()
    w.setMaxLength(length)
    w.setPlaceholderText(name)
    w.setAccessibleName(name)
    return w


def _choice(title, values=()):
    choice = QComboBox()
    choice.setAccessibleName(title)
    choice.setMaxVisibleItems(8)
    choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    choice.setMinimumContentsLength(9)
    choice.addItems(values)
    return choice


def _when(stamp):
    return stamp[:16].replace("T", " ")


def _catalog_rows(entries):
    return [(("★  " if e.favorite else "") + e.title, e.kind, _when(e.created)) for e in entries]


def _wrap(text):
    """Give long, unbroken names soft breaks without altering the stored text."""
    return " ".join(
        "\u200b".join(token[i : i + 24] for i in range(0, len(token), 24))
        for token in text.split(" ")
    )


def _report(path, rows):
    def safe(value):
        # Even after trimming spaces, spreadsheet formulas should stay plain text.
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value

    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(_FIELDS)
    writer.writerows(tuple(safe(cell) for cell in record) for record in rows)
    write_new(path, ".csv", out.getvalue().encode("utf-8-sig"))


def _comparison(before, after):
    changes = librarydata.compare(before, after)
    rows = [(d.section, d.field, d.before, d.after) for d in changes]
    return rows, *librarydata.overlay(before, after)


def _review(lib, entry):
    records = []
    for uid in (entry.uid, *entry.links):
        item = lib.get(uid)
        versions = lib.versions(uid)[: 2 if uid == entry.uid else 1]
        for version in reversed(versions):
            records.append((version.created, item, version.rev))
    records.sort(key=lambda item: item[0])
    paths = [lib.path(item.uid, rev) for _, item, rev in records]
    observations = librarydata.calibration(paths)
    sources = {
        f"{i} · {item.kind}": f"{i} · {item.kind} · V{rev} · {item.title}"
        for i, (_, item, rev) in enumerate(records, 1)
    }
    return [(sources.get(o.source, o.source), o.stage, o.detail, o.warning) for o in observations]


class _Events(QObject):
    finished = Signal(object, str)


class _Job(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.events = _Events()

    def run(self):
        try:
            value = self.operation()
        except (OSError, ValueError) as exc:
            self.events.finished.emit(None, str(exc) or "Unable to read a local file.")
        except Exception:
            self.events.finished.emit(None, "The library could not complete this operation.")
        else:
            self.events.finished.emit(value, "")


class LibraryDialog(QDialog):
    def __init__(self, parent=None, *, root=None, demo=False):
        super().__init__(parent)
        self.setWindowTitle("Project library  ·  ADAM Controller")
        self.setStyleSheet(_STYLE)
        self.library = Library(root)
        self.demo_enabled = demo
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.job = self._next = None
        self.blocked = False
        self.focus = None
        self.entries = self.visible_entries = self.history = self.related = []
        self.selected = None
        self.pending_archive = None
        self.content = QWidget()
        body = QVBoxLayout(self.content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        self.example = button("Example", self.load_example)
        self.example.setVisible(demo)
        self.refresh = button("Refresh", self.reload)
        self.add = button("Add file…", self.add_file, "primary")
        self.badge = label("OFFLINE", "pill")
        body.addLayout(
            row(
                label("Project library", "heading"),
                self.badge,
                None,
                self.example,
                self.refresh,
                self.add,
            )
        )
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Project library tools")
        body.addWidget(self.tabs, 1)
        for name, build in (
            ("Library", self._catalog),
            ("Versions", self._versions),
            ("Compare", self._compare),
            ("Calibration", self._calibration),
            ("Archive", self._archive),
        ):
            page = QWidget()
            panel = QVBoxLayout(page)
            panel.setContentsMargins(0, 6, 6, 2)
            panel.setSpacing(10)
            build(panel)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            scroll.viewport().setAutoFillBackground(False)
            page.setAutoFillBackground(False)
            self.tabs.addTab(scroll, name)
        self.tabs.currentChanged.connect(self._tab_changed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(17, 15, 17, 14)
        outer.addWidget(self.content, 1)
        self.status = label("", wrap=True)
        self.status.setMinimumHeight(36)
        self.status.setAccessibleName("Library status")
        self.close_button = button("Close", self.reject)
        footer = row(self.status, self.close_button)
        footer.setStretch(0, 1)
        outer.addLayout(footer)
        QShortcut(QKeySequence.Find, self, activated=self._find)
        fit_dialog(self, 1060, 735)
        self._select()
        self.search.setFocus()
        self.reload()

    def _catalog(self, body):
        self.search = _edit("Search titles, tags or models")
        self.search.setAccessibleDescription(
            "Press Enter to browse matches. Use Find to return here."
        )
        self.search.setClearButtonEnabled(True)
        self.kind = _choice(
            "File type", ["All types", "Studio", "EQ", "Bass", "Survey", "Preset", "Backup"]
        )
        self.model = _choice("Monitor model", ["All models"])
        self.favorites = QCheckBox("Favourites")
        self.reset = button("Reset", self._clear)
        body.addLayout(row(self.search, self.kind, self.model, self.favorites, self.reset))
        columns = QHBoxLayout()
        columns.setSpacing(12)
        body.addLayout(columns, 1)
        self.listing = _List("Library items", "Title", "Type", "Created · UTC")
        self.listing.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.listing.setColumnWidth(1, 85)
        self.listing.selectionModel().currentRowChanged.connect(self._select)
        columns.addWidget(self.listing, 3)
        self.inspector, panel = card()
        columns.addWidget(self.inspector, 2)
        self.caption = summary()
        panel.addWidget(self.caption)
        self.details = label("", "", wrap=True)
        panel.addWidget(self.details)
        self.thumb = _Preview()
        panel.addWidget(self.thumb)
        self.tags = label("", wrap=True)
        panel.addWidget(self.tags)
        panel.addStretch()
        self.source = QLineEdit()
        self.source.setReadOnly(True)
        self.source.setAccessibleName("Linked source file")
        panel.addWidget(self.source)
        self.state = label("", "", wrap=True)
        panel.addWidget(self.state)
        self.edit = button("Edit details…", self.edit_entry)
        self.relink = button("Relink…", self.relink_entry)
        panel.addLayout(row(self.edit, self.relink, None))
        self.count = label("")
        self.rebuild = button("Rebuild index…", self.rebuild_index)
        body.addLayout(row(self.count, None, self.rebuild))
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.listing.setFocus)
        self.kind.currentIndexChanged.connect(self._filter)
        self.model.currentIndexChanged.connect(self._filter)
        self.favorites.toggled.connect(self._filter)

    def _versions(self, body):
        self.version_title = summary()
        body.addWidget(self.version_title)
        self.revisions = _List("Stored versions", "Version", "Label", "Saved · UTC", "SHA-256")
        self.revisions.selectionModel().currentRowChanged.connect(self._version_details)
        body.addWidget(self.revisions, 1)
        self.digest = label("", wrap=True)
        self.digest.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        body.addWidget(self.digest)
        self.name = _edit("Checkpoint name")
        self.checkpoint = button("Checkpoint", lambda: self.add_version(False), "primary")
        self.import_version = button("From file…", lambda: self.add_version(True))
        body.addLayout(row(self.name, self.checkpoint, self.import_version))
        body.addWidget(
            label(
                "Checkpoint reads the linked source or the latest detached copy. From file adds a revision and links that file as the new source.",
                wrap=True,
            )
        )
        self.copy = button("Restore as copy…", self.restore)
        self.duplicate = button("Duplicate", self.duplicate_version)
        self.keep = QSpinBox()
        self.keep.setAccessibleName("Number of newest versions to keep")
        self.keep.setRange(1, MAX_VERSIONS)
        self.prune = button("Prune older…", self.prune_versions)
        body.addLayout(
            row(self.copy, self.duplicate, None, label("Keep newest"), self.keep, self.prune)
        )

    def _compare(self, body):
        self.before = _choice("A · earlier version")
        self.after = _choice("B · later version")
        self.compare = button("Compare", self.compare_versions, "primary")
        self.export_csv = button("Save CSV…", self.save_diff)
        body.addLayout(
            row(label("A"), self.before, label("B"), self.after, self.compare, self.export_csv)
        )
        self.changed = label("", "", wrap=True)
        body.addWidget(self.changed)
        self.diff = _List("Changed settings", *_FIELDS)
        self.diff.selectionModel().currentRowChanged.connect(self._show_diff)
        body.addWidget(self.diff, 2)
        self.diff_note = label("", wrap=True)
        body.addWidget(self.diff_note)
        self.plot = _Preview()
        body.addWidget(self.plot, 1)
        self.legend = label(
            "Relative preview   ·   A solid, B dashed   ·   Check that the sources and positions match.",
            wrap=True,
        )
        body.addWidget(self.legend)
        self.before.currentIndexChanged.connect(self._reset_diff)
        self.after.currentIndexChanged.connect(self._reset_diff)

    def _calibration(self, body):
        self.cal_title = summary()
        body.addWidget(self.cal_title)
        self.linked = _List("Linked items", "Title", "Type", "Created · UTC")
        self.linked.selectionModel().currentRowChanged.connect(self._enable_unlink)
        body.addWidget(self.linked, 1)
        self.link = button("Link item…", self.link_item)
        self.unlink = button("Unlink", self.unlink_item)
        self.review = button("Review history", self.review_history, "primary")
        body.addLayout(row(self.link, self.unlink, None, self.review))
        body.addWidget(
            label(
                "Review the latest two versions of this item and the latest version of each link, in save order. "
                "Links do not change the original files.",
                wrap=True,
            )
        )
        self.observations = _List(
            "Calibration history", "Source", "Evidence", "Observation", "Review"
        )
        self.observations.selectionModel().currentRowChanged.connect(self._show_observation)
        body.addWidget(self.observations, 2)
        self.warning = label("", "", wrap=True)
        body.addWidget(self.warning)

    def _archive(self, body):
        frame, panel = card()
        body.addWidget(frame)
        self.archive_title = summary()
        panel.addWidget(self.archive_title)
        self.full = QCheckBox("Include restorable files")
        self.full.toggled.connect(self._privacy_note)
        self.export_button = button("Export archive…", self.export_archive)
        panel.addLayout(row(self.full, None, self.export_button))
        self.privacy = label("", wrap=True)
        panel.addWidget(self.privacy)
        self._privacy_note()
        self.open_archive = button("Inspect archive…", self.preview)
        self.import_button = button("Import copies", self.import_selected, "primary")
        self.import_button.setEnabled(False)
        body.addLayout(row(self.open_archive, None, self.import_button))
        self.manifest = QPlainTextEdit()
        self.manifest.setReadOnly(True)
        self.manifest.setAccessibleName("Verified archive contents")
        self.manifest.setPlaceholderText(
            "Select an .adamproject archive to check its contents before importing."
        )
        body.addWidget(self.manifest, 1)

    def _run(self, operation, finished, *, background=False):
        """Serialise writes, coalesce rapid changes of selection, keep the event loop free."""
        if self.blocked:
            return
        task = operation, finished, self.selected if background else None
        if not background:
            self.focus = self.focusWidget()
            self.content.setEnabled(False)
            self.blocked = True
            self.status.setText("Checking local files…")
        if self.job:
            self._next = task
        else:
            self._start(*task)

    def _start(self, operation, finished, selection):
        self._after = finished
        self._checking = selection
        self.job = _Job(operation)
        self.job.events.finished.connect(self._finish, Qt.QueuedConnection)
        self.pool.start(self.job)

    @Slot(object, str)
    def _finish(self, value, error):
        self.job = None
        finished, self._after = self._after, None
        if self._checking is not None:
            if self._checking is self.selected:
                if error:
                    self.state.setText("Check unavailable. Try Refresh.")
                    self.status.setText(_wrap(error[:250]))
                else:
                    finished(value)
            if self._next:
                task, self._next = self._next, None
                self._start(*task)
            return
        if self.blocked:
            self.blocked = False
            self.content.setEnabled(True)
            if self.focus and self.focus.isVisible() and self.focus.isEnabled():
                self.focus.setFocus()
            self.status.clear()
        if error:
            self.status.setText(_wrap(error[:250]))
            if not self.entries and "index" in error.casefold():
                self.caption.setText("Library unavailable")
                self.details.setText("Check local storage or try Rebuild index.")
        else:
            finished(value)

    def done(self, result):
        if self.blocked:
            self.status.setText("Please wait for the file operation to finish.")
            return
        self._next = None
        self.pool.waitForDone()
        super().done(result)

    def _find(self):
        self.tabs.setCurrentIndex(0)
        self.search.setFocus()
        self.search.selectAll()

    def _tab_changed(self, index):
        if index == 4:
            self.full.setChecked(False)

    def _clear(self, *, preferred=None):
        with (
            QSignalBlocker(self.search),
            QSignalBlocker(self.kind),
            QSignalBlocker(self.model),
            QSignalBlocker(self.favorites),
        ):
            self.search.clear()
            self.kind.setCurrentIndex(0)
            self.model.setCurrentIndex(0)
            self.favorites.setChecked(False)
        self._filter(preferred=preferred)

    def reload(self, *, select=None, message=""):
        preferred = select or (self.selected.uid if self.selected else None)

        def loaded(entries):
            self.entries = entries
            self.index = {e.uid: e for e in entries}
            self.searchable = {
                e.uid: " ".join((e.title, e.summary, e.kind, *e.tags, *e.models)).casefold()
                for e in entries
            }
            models = sorted({m for e in entries for m in e.models})
            model = self.model.currentText()
            with QSignalBlocker(self.model):
                self.model.clear()
                self.model.addItems(["All models", *models])
                if model in models:
                    self.model.setCurrentText(model)
            self.selected = None
            self._filter(preferred=preferred)
            if select and (not self.selected or self.selected.uid != select):
                self._clear(preferred=select)
            self.status.setText(
                message or "Local copies only. Original files and monitors stay unchanged."
            )

        self._run(self.library.entries, loaded)

    def _filter(self, *_, preferred=None):
        query = self.search.text().strip().casefold()
        kind = self.kind.currentText() if self.kind.currentIndex() > 0 else ""
        model = self.model.currentText() if self.model.currentIndex() > 0 else ""
        favorites = self.favorites.isChecked()
        self.visible_entries = [
            e
            for e in self.entries
            if (not favorites or e.favorite)
            and (not kind or e.kind == kind)
            and (not model or model in e.models)
            and query in self.searchable[e.uid]
        ]
        items = self.visible_entries
        wanted = preferred or (self.selected.uid if self.selected else None)
        current = next((i for i, e in enumerate(items) if e.uid == wanted), 0)
        self.listing.fill(_catalog_rows(items), current)
        self.count.setText(f"{len(items):,} of {len(self.entries):,} items")
        self._select()

    def _select(self, *_):
        entry = self.listing.selected(self.visible_entries)
        if entry is not None and self.selected == entry:
            return
        self.selected = entry
        self.history = []
        self.revisions.fill([])
        self.related = (
            [self.index[uid] for uid in entry.links if uid in self.index] if entry else []
        )
        self.linked.fill(_catalog_rows(self.related))
        self.link.setEnabled(
            len(self.entries) > len(self.related) + 1 and len(self.related) < MAX_LINKS
        )
        self._enable_unlink()
        self.observations.fill([])
        self.warning.clear()
        self.name.clear()
        self.digest.clear()
        self.full.setChecked(False)
        self.source.setVisible(bool(entry))
        with QSignalBlocker(self.before), QSignalBlocker(self.after):
            self.before.clear()
            self.after.clear()
        self._reset_diff()
        for i in (1, 2):
            self.tabs.setTabEnabled(i, bool(entry))
            self.tabs.widget(i).widget().setEnabled(False)
        self.tabs.setTabEnabled(3, bool(entry))
        self.export_button.setEnabled(bool(entry))
        self.edit.setEnabled(bool(entry))
        self.relink.setEnabled(bool(entry))
        self.thumb.display(entry.thumbnail if entry else ())
        if not entry:
            self._next = None
            self.badge.setText("OFFLINE")
            self.caption.setText("No matches" if self.entries else "Start your library")
            self.details.setText(
                "Reset filters or try a different search."
                if self.entries
                else "Add a saved Studio project, bass layout, EQ project, survey, preset or backup. "
                "Inspect an .adamproject file on Archive."
            )
            self.archive_title.setText("Select a library item to export.")
            self.tags.clear()
            self.source.clear()
            self.state.clear()
            return
        self.badge.setText(f"OFFLINE   ·   {entry.kind}   ·   V{entry.revision}")
        self.caption.setText(_wrap(entry.title))
        self.details.setText(entry.summary)
        self.tags.setText(
            _wrap(
                "\n".join(
                    filter(
                        None,
                        ("   ·   ".join(entry.models), "   ".join("#" + tag for tag in entry.tags)),
                    )
                )
            )
        )
        self.source.setText(entry.source or "No linked source file")
        self.state.setText("Checking…")
        self.version_title.setText(_wrap(entry.title))
        self.cal_title.setText(f"{_wrap(entry.title)}   ·   {len(entry.links)} linked")
        self.archive_title.setText(
            f"{_wrap(entry.title)}   ·   Latest version + {len(entry.links)} linked"
        )
        lib, uid = self.library, entry.uid
        self._run(lambda: (lib.versions(uid), lib.status(uid)), self._inspected, background=True)

    def _inspected(self, result):
        if self.selected is None:
            return
        self.history, state = result
        self.state.setText(
            {
                "Current": "Current · Source matches the latest copy.",
                "Detached": "Detached · Use Relink to match a file.",
                "Changed": "Changed · Add a checkpoint to keep the new source.",
                "Missing": "Missing source · Relink a matching file or restore a copy.",
                "Unavailable": "Unavailable source · Check file permissions.",
                "Damaged": "Damaged copy · Check earlier versions before proceeding.",
            }.get(state, state)
        )
        self.version_title.setText(f"{_wrap(self.selected.title)}   ·   {state}")
        for i in (1, 2):
            self.tabs.widget(i).widget().setEnabled(bool(self.history))
        self.keep.setMaximum(max(1, len(self.history)))
        self.keep.setValue(min(len(self.history), 10))
        self.prune.setEnabled(len(self.history) > 1)
        self.revisions.fill(
            [(f"V{v.rev}", v.label, _when(v.created), v.sha256) for v in self.history]
        )
        self._version_details()
        with QSignalBlocker(self.before), QSignalBlocker(self.after):
            for v in self.history:
                for box in (self.before, self.after):
                    box.addItem(f"V{v.rev}   ·   {v.label}", v.rev)
            self.before.setCurrentIndex(min(1, len(self.history) - 1))
        self._reset_diff()

    def _version_details(self, *_):
        version = self.revisions.selected(self.history)
        self.digest.setText(f"{_wrap(version.label)}\nSHA-256  {version.sha256}" if version else "")
        self.copy.setEnabled(bool(version))
        self.duplicate.setEnabled(bool(version))

    def _new(self, item):
        self.tabs.setCurrentIndex(0)
        self.reload(select=item.uid, message="Added a new local copy.")

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add a saved file", "", _JSON)
        if path:
            self._run(lambda: self.library.add(Path(path)), self._new)

    def load_example(self):
        if self.demo_enabled:
            self._run(
                lambda: libraryarchive.load_example(self.library), lambda items: self._new(items[0])
            )

    def edit_entry(self):
        entry = self.selected
        editor = QDialog(self)
        editor.setWindowTitle("Edit library details")
        form = QFormLayout(editor)
        title = _edit("Library title")
        title.setText(entry.title)
        form.addRow("Title", title)
        tags = _edit("Comma-separated tags", 16 * 34)
        tags.setText(", ".join(entry.tags))
        form.addRow("Tags", tags)
        favorite = QCheckBox("Favourite")
        favorite.setChecked(entry.favorite)
        form.addRow(favorite)
        form.addRow(
            row(None, button("Cancel", editor.reject), button("Save", editor.accept, "primary"))
        )
        fit_dialog(editor, 435, 190)
        if editor.exec() == QDialog.Accepted:
            changes = dict(
                title=title.text().strip(),
                tags=tuple(t.strip() for t in tags.text().split(",") if t.strip()),
                favorite=favorite.isChecked(),
            )
            self._run(
                lambda: self.library.update(entry.uid, **changes),
                lambda e: self.reload(select=e.uid, message="Updated library details."),
            )
        editor.deleteLater()

    def relink_entry(self):
        uid = self.selected.uid
        path, _ = QFileDialog.getOpenFileName(self, "Relink to a matching file", "", _JSON)
        if path:
            self._run(
                lambda: self.library.relink(uid, Path(path)),
                lambda e: self.reload(select=e.uid, message="Matched the source file."),
            )

    def rebuild_index(self):
        if (
            QMessageBox.question(
                self,
                "Rebuild library index?",
                "Scan stored copies to reconstruct the catalogue? Source files stay untouched.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self._run(
                self.library.rebuild, lambda n: self.reload(message=f"Rebuilt index · {n} items.")
            )

    def add_version(self, choose):
        name = self.name.text().strip()
        if not name:
            self.status.setText("Enter a name for this checkpoint.")
            self.name.setFocus()
            return
        uid = self.selected.uid
        path = None
        if choose:
            file, _ = QFileDialog.getOpenFileName(self, "New revision and source file", "", _JSON)
            if not file:
                return
            path = Path(file)
        self._run(
            lambda: self.library.checkpoint(uid, name, path=path),
            lambda v: self.reload(select=uid, message=f"Saved version {v.rev}."),
        )

    def restore(self):
        uid = self.selected.uid
        rev = self.revisions.selected(self.history).rev
        path, _ = QFileDialog.getSaveFileName(
            self, "Restore as a new file", f"restored-v{rev}.json", _JSON
        )
        if path:
            self._run(
                lambda: self.library.restore(uid, rev, Path(path)),
                lambda _: self.status.setText(f"Restored version {rev} to a separate file."),
            )

    def duplicate_version(self):
        uid = self.selected.uid
        rev = self.revisions.selected(self.history).rev
        self._run(lambda: self.library.duplicate(uid, rev), self._new)

    def prune_versions(self):
        entry = self.selected
        keep = self.keep.value()
        count = len(self.history) - keep
        if count < 1:
            self.status.setText("Choose how many recent versions to keep.")
            return
        if (
            QMessageBox.question(
                self,
                "Remove older copies?",
                f"Permanently remove the {count} oldest versions and keep {keep}? "
                "Restore a copy of any older versions you still need before continuing.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return

        def prune():
            return self.library.prune(entry.uid, keep, expected=entry.revision)

        self._run(prune, lambda n: self.reload(message=f"Removed {n} older versions."))

    def _reset_diff(self, *_):
        self.diff.fill([])
        self.plot.hide()
        self.legend.hide()
        self.export_csv.setEnabled(False)
        self.diff_note.clear()
        can_compare = self.before.currentData() != self.after.currentData()
        self.compare.setEnabled(can_compare)
        self.changed.setText(
            f"{_wrap(self.selected.title)}   ·   Changes only"
            if can_compare
            else "Select two different versions. Add a checkpoint in Versions if needed."
        )

    def compare_versions(self):
        uid = self.selected.uid
        first, second = self.before.currentData(), self.after.currentData()
        lib = self.library
        self._reset_diff()
        self._run(lambda: _comparison(lib.path(uid, first), lib.path(uid, second)), self._compared)

    def _compared(self, comparison):
        rows, a, b = comparison
        self.diff.fill(rows)
        self.export_csv.setEnabled(bool(rows))
        self.changed.setText(f"{_wrap(self.selected.title)}   ·   {len(rows)} differences")
        self._show_diff()
        self.plot.display(a, b)
        self.legend.setVisible(bool(self.plot.traces))
        if not self.plot.traces and self.selected.kind in ("Survey", "EQ"):
            self.status.setText(
                "Overlay unavailable. Check trace coverage, positions and warnings."
            )

    def _show_diff(self, *_):
        values = self.diff.selected(self.diff.items.rows)
        self.diff_note.setText(_wrap("   ·   ".join(values)) if values else "")

    def save_diff(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save changes", "comparison.csv", "CSV (*.csv)")
        if path:
            rows = self.diff.items.rows
            self._run(
                lambda: _report(path, rows), lambda _: self.status.setText("Saved the comparison.")
            )

    def link_item(self):
        entry = self.selected
        picker = QDialog(self)
        picker.setWindowTitle("Link a library item")
        panel = QVBoxLayout(picker)
        query = _edit("Search available items")
        panel.addWidget(query)
        choices = _List("Available items", "Title", "Type", "Created · UTC")
        panel.addWidget(choices)
        detail = label("", wrap=True)
        panel.addWidget(detail)
        add = button("Link", picker.accept, "primary")
        panel.addLayout(row(None, button("Cancel", picker.reject), add))
        items = []

        def describe():
            item = choices.selected(items)
            detail.setText(
                _wrap(f"{item.title}   ·   {item.source or item.uid}") if item else "No matches."
            )
            add.setEnabled(bool(item))

        def filter_items():
            text = query.text().strip().casefold()
            items[:] = [
                e
                for e in self.entries
                if e.uid != entry.uid
                and e.uid not in entry.links
                and text in self.searchable[e.uid]
            ]
            choices.fill(_catalog_rows(items))
            describe()

        choices.selectionModel().currentRowChanged.connect(describe)
        query.textChanged.connect(filter_items)
        filter_items()
        fit_dialog(picker, 610, 455)
        if picker.exec() == QDialog.Accepted and (other := choices.selected(items)):
            self._run(
                lambda: self.library.link(entry.uid, other.uid),
                lambda _: self.reload(message="Linked the selected library item."),
            )
        picker.deleteLater()

    def _enable_unlink(self, *_):
        self.unlink.setEnabled(bool(self.linked.selected(self.related)))

    def unlink_item(self):
        uid = self.selected.uid
        linked = self.linked.selected(self.related)
        if linked:
            self._run(
                lambda: self.library.unlink(uid, linked.uid),
                lambda _: self.reload(message="Link removed. Both items remain in the library."),
            )

    def review_history(self):
        self.observations.fill([])
        self.warning.clear()
        item = self.selected
        self._run(lambda: _review(self.library, item), self._reviewed)

    def _reviewed(self, rows):
        self.observations.fill(rows)
        self._show_observation()
        self.status.setText(f"{len(rows)} observations. Check each row for review notes.")

    def _show_observation(self, *_):
        values = self.observations.selected(self.observations.items.rows)
        self.warning.setText(
            _wrap("   ·   ".join(filter(None, values))) if values else "No calibration records."
        )

    def _privacy_note(self):
        self.privacy.setText(
            "Full archive. Files can contain private names and measurements. Review the linked items in Calibration."
            if self.full.isChecked()
            else "Report only. Export a redacted summary without the original files. This archive cannot restore a project."
        )

    def export_archive(self):
        uid = self.selected.uid
        private = not self.full.isChecked()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export a new archive", "studio.adamproject", _ARCHIVE
        )
        if path:
            self._run(
                lambda: libraryarchive.export_archive(
                    self.library, uid, Path(path), private=private
                ),
                lambda _: self.status.setText(
                    "Saved the report." if private else "Saved the full archive."
                ),
            )

    def preview(self):
        path, _ = QFileDialog.getOpenFileName(self, "Inspect archive", "", _ARCHIVE)
        if path:
            self.manifest.clear()
            self.pending_archive = None
            self.import_button.setEnabled(False)
            self._run(
                lambda: libraryarchive.preview_archive(Path(path)),
                lambda lines: self._previewed(Path(path), lines),
            )

    def _previewed(self, path, lines):
        self.manifest.setPlainText("\n".join(lines))
        if lines[0].startswith("Restorable"):
            self.pending_archive = path, lines[1]
            self.import_button.setEnabled(True)
        self.status.setText("Verified the archive. No changes made.")

    def import_selected(self):
        if self.pending_archive:
            path, digest = self.pending_archive
            self.pending_archive = None
            self.import_button.setEnabled(False)
            self._run(
                lambda: libraryarchive.import_archive(self.library, path, expected=digest),
                lambda items: self._new(items[0]),
            )
