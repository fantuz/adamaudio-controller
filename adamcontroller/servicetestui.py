"""One-click service rehearsal without using the controller's live sessions."""

from queue import Empty, SimpleQueue
from threading import Event

from PySide6.QtCore import QRunnable, Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QGridLayout,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .automationui import port_box
from .desktopcontrols import stable_scrollbar
from .dialogs import button, card, label, row
from .reviewui import fit_dialog
from .servicetest import (
    DEFAULT_PORTS,
    Port,
    Result,
    Service,
    check_package,
    check_services,
    export_report,
)


class _Job(QRunnable):
    def __init__(self, ports=None, path=None):
        super().__init__()
        self.ports = ports
        self.path = path
        self.stop = Event()
        # Results may outlive a closed dialog. The worker never touches its QObjects.
        self.events = SimpleQueue()

    def run(self):
        try:
            package = None
            if self.path is not None:
                package = check_package(self.path, self.ports)
            else:
                check_services(self.ports, self.stop, lambda *args: self.events.put(args))
        except Exception:
            self.events.put((False, None))
        else:
            self.events.put((True, package))


class ServiceDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Services & Security  ·  ADAM Controller")
        self.job = self.package = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.checks = {}
        self.ports, self.availability, self.results = {}, {}, {}
        self.selection = QButtonGroup(self)
        self.selected = Service.LOCAL
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(
            row(label("Services & Security", "heading"), None, label("LOOPBACK ONLY", "pill"))
        )
        area = QScrollArea()
        stable_scrollbar(area)
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.viewport().setAutoFillBackground(False)
        content = QWidget()
        area.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(area, 1)
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(12)
        body.addWidget(
            label(
                "Check proposed TCP ports on this PC. Each HTTPS test uses separate automatic "
                "ports and new keys. Running services, trust settings and devices stay unchanged.",
                wrap=True,
            )
        )
        panel, box = card()
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 3)
        for col, title in enumerate(("SERVICE", "PORT", "AVAILABILITY", "TEMPORARY HTTPS")):
            grid.addWidget(label(title, "kicker"), 0, col)
        for index, service in enumerate(Service, start=1):
            select = button(service.value, lambda s=service: self.inspect(s), "chip")
            select.setCheckable(True)
            select.setChecked(service is self.selected)
            select.setToolTip(f"Inspect {service.value} test certificate")
            self.selection.addButton(select)
            port = port_box(DEFAULT_PORTS[service])
            port.setButtonSymbols(QSpinBox.PlusMinus)
            if service is Service.BROWSER:
                port.setMinimum(0)
                port.setSpecialValueText("Auto")
                port.setValue(0)
            port.setAccessibleName(f"{service.value} test port")
            port.valueChanged.connect(self.change_port)
            self.ports[service] = port
            self.availability[service] = label("—", wrap=True)
            self.results[service] = label("Not run", wrap=True)
            for col, item in enumerate(
                (select, port, self.availability[service], self.results[service])
            ):
                grid.addWidget(item, index, col)
        box.addLayout(grid)
        box.addWidget(
            label(
                "Each test checks rejection, authenticated access and a restart. "
                "Select a service to inspect its second certificate.",
                wrap=True,
            )
        )
        self.details = label("", "", wrap=True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.details.setAccessibleName("Test certificate")
        self.details.setMinimumHeight(58)
        box.addWidget(self.details)
        body.addWidget(panel)
        panel, box = card()
        self.open_button = button("Check YAML…", self.choose_file)
        box.addLayout(row(label("Home Assistant", ""), None, self.open_button))
        self.package_note = label(
            "Compare a package or dashboard with this version’s export. "
            "Check the package port against the selection above.",
            wrap=True,
        )
        box.addWidget(self.package_note)
        body.addWidget(panel)
        body.addStretch()
        self.note = label("", wrap=True)
        layout.addWidget(self.note)
        self.run_button = button("Run all services", self.start, "primary")
        self.save_button = button("Save report…", self.save)
        layout.addLayout(row(self.run_button, self.save_button, None, button("Close", self.reject)))
        self.finished.connect(self.cancel)
        self.reset()
        fit_dialog(self, 810, 635)

    def controls(self):
        idle = self.job is None
        for port in self.ports.values():
            port.setEnabled(idle)
        self.run_button.setEnabled(idle)
        self.open_button.setEnabled(idle)
        self.save_button.setEnabled(idle and (bool(self.checks) or self.package is not None))

    def reset(self):
        self.checks.clear()
        for service in Service:
            self.availability[service].setText("—")
            self.results[service].setText("Not run")
        self.inspect(self.selected)
        self.note.setText("Run all services to check ports and HTTPS. No audio or hardware access.")
        self.controls()

    def change_port(self):
        if self.package is not None:
            self.package = None
            self.package_note.setText("Port selection changed. Check the YAML file again.")
        self.reset()

    def inspect(self, service):
        self.selected = service
        check = self.checks.get(service)
        if check and check.certificate:
            cert = check.certificate
            pin = " ".join(cert.fingerprint[i : i + 8] for i in range(0, 64, 8))
            text = (
                f"{service.value} · {cert.protocol} · valid at test · expires {cert.expires}\n"
                f"SHA-256  {pin}"
            )
        else:
            text = f"{service.value} · No verified test certificate."
        self.details.setText(text)

    def start(self):
        if self.job is None:
            self.reset()
            self.note.setText("Starting disposable HTTPS services…")
            self.launch()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Home Assistant package or dashboard", "", "YAML (*.yaml *.yml)"
        )
        if path and self.job is None:
            self.package = None
            self.package_note.setText("Checking package…")
            self.note.setText("Comparing with this version’s export…")
            self.launch(path)

    def launch(self, path=None):
        self.job = _Job(ports={s: p.value() for s, p in self.ports.items()}, path=path)
        self.controls()
        self.timer.start(50)
        QThreadPool.globalInstance().start(self.job)

    def poll(self):
        while self.job:
            try:
                key, data = self.job.events.get_nowait()
            except Empty:
                return
            if isinstance(key, Service):
                self.update_check(key, data)
            else:
                self.complete(key, data)

    def update_check(self, service, check):
        self.checks[service] = check
        self.availability[service].setText(check.port.value)
        self.results[service].setText(check.result.value)
        self.note.setText(f"Checked {len(self.checks)} of {len(Service)} services…")
        if service is self.selected:
            self.inspect(service)

    def complete(self, ok, package):
        self.timer.stop()
        self.job = None
        if not ok:
            if self.package is None:
                self.package_note.setText("Choose a package or dashboard to check.")
            self.note.setText("Check interrupted. Retry before relying on results.")
        elif package is not None:
            self.package = package
            self.package_note.setText(package.value)
            self.note.setText("Template comparison only. Verify deployment in Home Assistant.")
        else:
            count = sum(check.result is Result.PASSED for check in self.checks.values())
            note = f"{count} of {len(Service)} HTTPS checks passed."
            if any(check.port not in (Port.FREE, Port.AUTO) for check in self.checks.values()):
                note += " Choose free, distinct ports before starting your own services."
            self.note.setText(note)
        self.controls()

    def cancel(self):
        self.timer.stop()
        if self.job:
            self.job.stop.set()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "New service report", "service-checks.json", "JSON (*.json)"
        )
        if path:
            try:
                export_report(path, self.checks, self.package)
            except (ValueError, OSError):
                self.note.setText("Choose a new file in a writable folder.")
            else:
                self.note.setText("Saved results without addresses, ports, keys or fingerprints.")


def show_services(owner):
    dialog = getattr(owner, "service_checks", None)
    if dialog is None:
        dialog = ServiceDialog(owner)
        owner.service_checks = dialog
        dialog.finished.connect(lambda: setattr(owner, "service_checks", None))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
