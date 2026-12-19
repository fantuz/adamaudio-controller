"""Read-only monitor information and optional user-recorded firmware notes."""

import re
import sys
from contextlib import suppress
from datetime import date
from hashlib import sha256
from threading import Event

from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
)

from . import __version__
from .dialogs import button, card, label, row
from .firmware import FIRMWARE_FIELDS
from .inventory import Inventory
from .inventoryui import show_inventory
from .models import active_model
from .updates import CHANGE_LOG, DOWNLOADS

IDENTITY = (
    "Model",
    "Manufacturer",
    "Serial",
    "Endpoint",
    "Model version",
    "Device revision",
    "OCA version",
)
STATE = ("Voicing", "Input", "Power", "Mute", "Ext trim", "Controller build", "ADAM Control app")
COMPONENTS = (*FIRMWARE_FIELDS, "Bootloader #0", "Other components")
MISSING = "Not reported"


def adam_control_version():
    """Read only Windows uninstall metadata. Never start the vendor software."""
    if sys.platform != "win32":
        return "Not checked"
    import winreg

    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    versions = set()
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            access = winreg.KEY_READ | view
            with suppress(OSError), winreg.OpenKey(root, path, 0, access) as apps:
                for index in range(winreg.QueryInfoKey(apps)[0]):
                    with suppress(OSError):
                        key = winreg.EnumKey(apps, index)
                        with winreg.OpenKey(apps, key, 0, access) as app:
                            if winreg.QueryValueEx(app, "DisplayName")[0] != "ADAM Control":
                                continue
                            value = winreg.QueryValueEx(app, "DisplayVersion")[0]
                            if isinstance(value, str) and re.fullmatch(
                                r"\d+(\.\d+){1,3}", value.strip()
                            ):
                                versions.add(value.strip())
    return ", ".join(sorted(versions)) or "Not detected"


def _components(raw):
    # Only AES70 component zero identifies the bootloader. Preserve all other IDs.
    boot, other = [], []
    for item in raw.split(","):
        match = re.fullmatch(r"\s*#(\d+)\s+(\d+\.\d+\.\d+)\s*", item)
        if match:
            number, version = match.groups()
            if number == "0":
                boot.append(version)
            else:
                other.append(f"#{number} {version}")
    return ", ".join(boot) or MISSING, ", ".join(other) or MISSING


def _summary(snapshot):
    """Explicit display fields. Exclude names, addresses, serials, notes and request details."""
    f = snapshot.fields
    boot, other = _components(f.get("Firmware components", ""))
    values = {
        key: f.get(key) or MISSING
        for key in (
            "Model",
            "Manufacturer",
            "Model version",
            "Device revision",
            "OCA version",
            *FIRMWARE_FIELDS,
            "Voicing",
            "Input",
            "Mute",
        )
    }
    values["Power"] = f.get("Sleep") or MISSING
    trim = f.get("Ext trim")
    if trim and f.get("Voicing") in ("Pure", "UNR"):
        trim += " (stored)"
    values["Ext trim"] = trim or MISSING
    values["Controller build"] = __version__
    values["Bootloader #0"] = boot
    values["Other components"] = other
    # Some revision strings can contain additional device-specific text.
    for key in ("Model", "Manufacturer", "Model version", "Device revision"):
        value = " ".join(values[key].split())
        host = None if snapshot.simulated else snapshot.endpoint.partition(":")[0]
        for private in (f.get("Serial"), f.get("Name"), host):
            if private and not (key == "Model" and private == f.get("Model")):
                value = re.sub(re.escape(private), "[hidden]", value, flags=re.I)
        values[key] = value
    return values


def redacted_text(snapshot, vendor_version=None):
    info = _summary(snapshot)
    if vendor_version:
        info["ADAM Control app"] = vendor_version
    title = "Demo monitor" if snapshot.simulated else "LAN monitor"
    lines = [f"{title}  ·  {snapshot.started}"]
    lines.extend(f"{key}  {info[key]}" for key in IDENTITY + STATE + COMPONENTS if key in info)
    if info["Application firmware"] == MISSING:
        lines.append("Installed speaker firmware is unconfirmed.")
    if check := snapshot.firmware_check:
        lines.extend((f"{check['source']}  {check['package']}", check["message"]))
    return "\n".join(lines)


class DeviceInfo(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.cancel = Event()
        self.closed = False
        self.finished.connect(self._cancel)
        self.report = None
        self.reading = False
        self.note_key = ""
        self.live = owner.live
        self.vendor_version = adam_control_version()
        self.serials = tuple(ch.serial.strip() for ch in owner.pair or ())
        self.inventory = Inventory(len(self.serials) or 1)
        self.request = None
        self.setModal(True)
        self.setWindowTitle("Device information  ·  ADAM Controller")
        self.resize(735, 590)
        self.setStyleSheet("""
            QLineEdit { color:#edf2f9; background:#11151c; padding:6px 9px;
                border:1px solid #39424f; border-radius:6px; }
            QLineEdit:focus { border-color:#6be6bc; }
            QLineEdit:read-only { padding:0; border:0; background:transparent; }
            QLineEdit:disabled { color:#9caabe; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        flag = label("LAN  ·  READ ONLY" if self.live else "DEMO", "pill")
        if self.live:
            flag.setStyleSheet("background:#203a35;color:#6be6bc;")
        self.target = QComboBox()
        self.target.setAccessibleName("Select monitor")
        sides = getattr(owner, "sides", None)
        for i in range(len(self.serials)):
            side = "Monitor" if len(self.serials) == 1 else ("Left", "Right")[i]
            self.target.addItem(sides[i] if sides and i < len(sides) else side)
        self.target.currentIndexChanged.connect(self.start)
        self.refresh = button("Refresh", self.start)
        layout.addLayout(
            row(label("Device information", "heading"), flag, None, self.target, self.refresh)
        )
        self.status = label("", wrap=True)
        layout.addWidget(self.status)

        self.fields = {}
        details = QHBoxLayout()
        for title, keys in (("MONITOR", IDENTITY), ("SETTINGS AND SOFTWARE", STATE)):
            frame, box = card()
            box.addWidget(label(title, "kicker"))
            box.addLayout(self._grid(keys))
            details.addWidget(frame, 1)
        layout.addLayout(details)
        self.fields["ADAM Control app"].setToolTip(
            "Vendor software version from the Windows installed apps list. "
            "Detection is only available on Windows."
        )

        frame, box = card()
        self.inventory_button = button(
            "Inventory…", lambda: show_inventory(self, self.inventory, demo=not self.live), "chip"
        )
        self.inventory_button.setEnabled(bool(self.serials))
        box.addLayout(row(label("SPEAKER FIRMWARE", "kicker"), None, self.inventory_button))
        versions = QHBoxLayout()
        versions.setSpacing(20)
        versions.addLayout(self._grid(("Application firmware", "Bootloader #0")), 3)
        versions.addLayout(self._grid(("Firmware ID", "Other components")), 2)
        box.addLayout(versions)
        self.firmware_status = label("", wrap=True)
        box.addWidget(self.firmware_status)
        self.note = label("", "", wrap=True)
        box.addWidget(self.note)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Version shown by ADAM Control")
        self.entry.setAccessibleName("User-recorded speaker firmware version")
        self.entry.setMaxLength(48)
        self.entry.textChanged.connect(self._check_entry)
        self.save = button("Save local note", self._record)
        self.remove = button("Remove", lambda: self._record(clear=True))
        box.addLayout(row(self.entry, self.save, self.remove))
        layout.addWidget(frame)
        warning = label(
            "Mute the source and close this controller. In ADAM Control, check Global Settings "
            "over Ethernet. Keep power and LAN connected. Ext can bypass the rear Level knob. "
            "Check voicing before playback.",
            wrap=True,
        )
        warning.setStyleSheet("color:#ffcb74")
        layout.addWidget(warning)
        self.downloads = button(
            "Get ADAM Control", lambda: self._open(DOWNLOADS), "chip", DOWNLOADS
        )
        self.changes = button(
            "Open ADAM Control change log", lambda: self._open(CHANGE_LOG), "chip", CHANGE_LOG
        )
        layout.addLayout(row(self.downloads, self.changes, None))
        layout.addStretch()
        self.reveal = QCheckBox("Show serial and endpoint")
        self.reveal.toggled.connect(self._identifiers)
        self.copy = button("Copy redacted summary", self._copy)
        layout.addLayout(row(self.reveal, None, self.copy, button("Close", self.reject)))
        self._reset()

    def _grid(self, keys):
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for i, key in enumerate(keys):
            grid.addWidget(label(key), i, 0)
            view = QLineEdit()
            view.setReadOnly(True)
            view.setAccessibleName(key)
            self.fields[key] = view
            grid.addWidget(view, i, 1)
        return grid

    def _reset(self):
        self.report = None
        self.firmware_status.setText("Use ADAM Control to check for firmware updates.")
        self.note_key = ""
        self.entry.clear()
        self.note.setText("A local note requires a verified monitor serial.")
        self.reveal.setChecked(False)
        for field in self.fields.values():
            field.setText("—")
        self.fields["Controller build"].setText(__version__)
        self.fields["ADAM Control app"].setText(self.vendor_version)
        for widget in (self.copy, self.reveal, self.entry, self.save, self.remove):
            widget.setEnabled(False)

    def _working(self, busy):
        self.reading = busy
        self.target.setEnabled(not busy)
        self.refresh.setEnabled(not busy)
        self.inventory_button.setEnabled(not busy and bool(self.serials))

    def _cancel(self):
        self.closed = True
        self.cancel.set()

    def expire_read(self, token):
        if token is not self.cancel or not self.reading or self.closed:
            return
        self.inventory.finish(self.request)
        self._working(False)
        self.status.setText("Device read timed out. Check the connection and select Refresh.")

    def start(self):
        if self.reading or self.closed:
            return
        self._reset()
        index = self.target.currentIndex()
        if index < 0:
            self.status.setText("Connect a monitor or start the demo to see device information.")
            return
        self._working(True)
        self.cancel = Event()
        self.request = self.inventory.begin(index)
        self.status.setText("Reading monitor information…")
        if not self.owner.dispatch("device_info", index):
            self.inventory.finish(self.request)
            self._working(False)
            self.status.setText("Controller busy. Select Refresh to try again.")

    def results(self, result):
        if self.cancel.is_set() or not self.reading or result.inspect_token is not self.cancel:
            return
        self._working(False)
        s = result.snapshot
        if self.owner.live != self.live or self.serials != tuple(
            channel.serial.strip() for channel in self.owner.pair or ()
        ):
            self.inventory = Inventory(len(self.serials) or 1)
            self.status.setText("Connection changed. Reopen Device information.")
            return
        if result.error or not s or not s.fields or s.simulated == self.live:
            self.inventory.finish(self.request)
            self.status.setText("No valid snapshot. Check the connection and select Refresh.")
            return
        selected = self.target.currentIndex()
        serial = s.fields.get("Serial", "").strip()
        if selected != self.request.slot or not serial or serial != self.serials[selected]:
            self.inventory.finish(self.request)
            self.status.setText("Could not verify the monitor identity. Reconnect and try again.")
            return
        if not self.inventory.finish(self.request, s):
            self.status.setText("The reading expired. Select Refresh to try again.")
            return
        self.report = s
        for key, value in _summary(s).items():
            self.fields[key].setText(value)
            self.fields[key].setCursorPosition(0)
        if s.simulated:
            self.firmware_status.setText(
                "Demo uses simulated data. No firmware comparison was made."
            )
        elif check := s.firmware_check:
            self.firmware_status.setText(
                f"{check['source']}  ·  {check['package']}\n{check['message']}"
            )
        elif s.fields.get("Application firmware"):
            self.firmware_status.setText(
                "Build date and ID read over LAN. Use ADAM Control to check for updates."
            )
        else:
            self.firmware_status.setText(
                "Application build unavailable. The bootloader and local notes are separate records."
            )
        self.copy.setEnabled(True)
        self.reveal.setEnabled(True)
        self._identifiers()
        kind = "Synthetic demo" if s.simulated else "LAN snapshot"
        if s.notices:
            kind += "  ·  Partial results"
        timestamp = s.started.replace("T", " ").replace("+00:00", " UTC")
        latency = f"  ·  Median reply {s.latency:.2f} ms" if s.latency is not None else ""
        self.status.setText(f"{kind}  ·  {timestamp}{latency}")
        if s.simulated:
            self.note.setText("Local firmware notes are disabled for demo monitors.")
        else:
            model = active_model(s.fields.get("Model"))
            key = serial.casefold() if model == "A7V" else f"{model}\0{serial.casefold()}"
            digest = sha256(key.encode()).hexdigest()
            self.note_key = f"firmware_notes/{digest}"
            self._load_note()

    def _identifiers(self):
        if not self.report:
            return
        serial = self.report.fields.get("Serial", "").strip()
        endpoint = self.report.endpoint
        if not endpoint and self.live and self.owner.addresses:
            endpoint = self.owner.addresses[self.target.currentIndex()]
        if not self.reveal.isChecked():
            if serial:
                serial = "••••" + (serial[-4:] if len(serial) > 4 else "")
            endpoint = "Simulation" if self.report.simulated else "Hidden"
        self.fields["Serial"].setText(serial or MISSING)
        self.fields["Endpoint"].setText(endpoint)

    def _load_note(self):
        value = self.owner.settings.value(self.note_key, "", str)
        self.note.setText(
            f"User recorded  ·  {value}" if value else "No local record for this monitor."
        )
        self.entry.clear()
        self.entry.setEnabled(True)
        self.remove.setEnabled(bool(value))

    def _check_entry(self):
        self.save.setEnabled(bool(self.note_key and self.entry.text().strip()))

    def _record(self, clear=False):
        version = self.entry.text().strip()
        if not self.note_key or not (clear or version):
            return
        settings = self.owner.settings
        if clear:
            settings.remove(self.note_key)
        else:
            settings.setValue(self.note_key, f"{date.today().isoformat()}  ·  {version}")
        settings.sync()
        if settings.status() != QSettings.NoError:
            self.status.setText(
                "Could not save local firmware notes. Check app settings permissions."
            )
            return
        self._load_note()

    def _copy(self):
        if self.report:
            QApplication.clipboard().setText(redacted_text(self.report, self.vendor_version))
            self.status.setText("Copied without serial, endpoint, monitor name or local notes.")

    def _open(self, url):
        if not QDesktopServices.openUrl(QUrl(url)):
            self.status.setText("Could not open your browser. The link is shown on hover.")
