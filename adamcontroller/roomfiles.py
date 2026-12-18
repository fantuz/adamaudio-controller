"""Room session file actions and local recovery. No audio interfaces."""

from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QSettings, QStandardPaths
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QMessageBox,
    QTextBrowser,
    QVBoxLayout,
)

from .dialogs import button, row
from .roominsights import html_report
from .roomsession import pack_take, read_session, session_bytes


def write_file(path, payload):
    file = QSaveFile(str(path))
    if (
        not file.open(QIODevice.WriteOnly)
        or file.write(payload) != len(payload)
        or not file.commit()
    ):
        raise OSError(file.errorString())


def _directory():
    # Headless tests and smoke runs must leave the operator's recovery files alone.
    if QApplication.platformName() in ("offscreen", "minimal"):
        return None
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base) / "room-recovery" if Path(base).is_absolute() else None


class RoomFiles(QMenu):
    def __init__(self, room):
        super().__init__(room)
        self.room = room
        self.root = _directory()
        self.cache = []
        self.addAction("Open session or room JSON…", self.choose)
        self.save = self.addAction("Save full session…", self.save_session)
        self.report = self.addAction("Save printable report…", self.save_report)
        self.addSeparator()
        self.mic = self.addMenu("Microphone file")
        self.mic.menuAction().setVisible(False)
        self.addSeparator()
        self.recoveries = [
            self.addAction("Recover last mic session", lambda: self.open(self._path(False))),
            self.addAction("Recover last simulation", lambda: self.open(self._path(True))),
        ]
        self.recoveries[1].setVisible(room.demo_enabled)
        self.auto = self.addAction("Keep local recovery copies")
        self.auto.setCheckable(True)
        self.auto.setEnabled(self.root is not None)
        self.settings = QSettings("fantuz", "ADAM Controller")
        self.auto.setChecked(
            self.root is not None and self.settings.value("room/recovery", True, bool)
        )
        self.auto.triggered.connect(
            lambda checked: self.settings.setValue("room/recovery", checked)
        )
        self.erase = self.addAction("Delete recovery copies…", self._erase)
        self.addSeparator()
        self.clear = self.addAction("Start a new session…", self._new)
        self.aboutToShow.connect(self._update)

    def _path(self, simulated):
        return self.root / ("simulation.adamroom" if simulated else "mic.adamroom")

    def _update(self):
        w = self.room
        for action in (self.save, self.report):
            action.setEnabled(bool(w.history))
        self.clear.setEnabled(bool(w.history) and not w.reviewing)
        self.mic.setEnabled(not w.reviewing and bool(w.source[1]) and not w.source[2])
        for simulated, action in enumerate(self.recoveries):
            action.setEnabled(self.root is not None and self._path(simulated).is_file())
        self.erase.setEnabled(any(a.isEnabled() for a in self.recoveries))

    def remember(self):
        """Only new captures update recovery. Opening files never overwrites it."""
        w = self.room
        if w.reviewing or self.root is None or not self.auto.isChecked():
            return
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            for take in w.history[len(self.cache) :]:
                self.cache.append(pack_take(take))
            data = session_bytes(self.cache, w.source[2], len(self.cache) - 1)
            write_file(self._path(w.source[2]), data)
        except (OSError, ValueError, TypeError) as exc:
            w.set_error(f"Recovery unavailable. Save the session manually. {exc}")

    def _erase(self):
        if (
            self.root is None
            or QMessageBox.question(
                self.room,
                "Delete recovery copies?",
                "Remove the last automatic mic and simulation copies? Your open session and saved files stay intact.",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            for simulated in (False, True):
                self._path(simulated).unlink(missing_ok=True)
        except OSError as exc:
            self.room.set_error(f"Could not remove recovery copy. {exc}")
        else:
            self.room._status("Recovery copies deleted.")

    def _new(self):
        if (
            self.room.reviewing
            or QMessageBox.question(
                self.room,
                "Start a new session?",
                "Save any results you want to keep first. The next take replaces this source's recovery copy.",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        self.room.clear_session()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self.room,
            "Review a saved room session",
            "",
            "Room sessions and JSON (*.adamroom *.json)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self.open(path)

    def open(self, path):
        if self.room.busy or self.room.job is not None:
            return
        try:
            session = read_session(path)
        except (ValueError, OSError) as exc:
            self.room.set_error(f"Could not open session. {exc}")
            return
        self.room.review(session)

    def _save(self, ext, title, payload):
        path, _ = QFileDialog.getSaveFileName(
            self.room,
            title,
            f"room.{ext}",
            f"{title} (*.{ext})",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not path:
            return
        try:
            write_file(path, payload())
        except (OSError, ValueError, TypeError) as exc:
            self.room.set_error(f"Save failed. {exc}")
        else:
            self.room._status("Saved " + Path(path).name)

    def save_session(self):
        w = self.room
        self._save(
            "adamroom",
            "Room session",
            lambda: session_bytes([pack_take(t) for t in w.history], w.source[2], w.selection()),
        )

    def save_report(self):
        w = self.room
        self._save(
            "html", "Printable room report", lambda: html_report(w.history, w.source[2]).encode()
        )

    def insights(self):
        w = self.room
        dialog = QDialog(w)
        dialog.setWindowTitle("Room analysis")
        dialog.resize(min(w.width(), 950), min(w.height() + 160, 710))
        layout = QVBoxLayout(dialog)
        view = QTextBrowser()
        view.setOpenExternalLinks(False)
        view.setStyleSheet("QTextBrowser { background:white; color:#1b3142; padding:14px }")
        view.setHtml(html_report(w.history, w.source[2], charts=False))
        layout.addWidget(view, 1)
        layout.addLayout(
            row(
                button("Save printable HTML…", self.save_report, "primary"),
                None,
                button("Close", dialog.accept),
            )
        )
        dialog.exec()
