"""Match A Series monitors to local ADAM Control profiles without using cached endpoints."""

from dataclasses import dataclass

from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QGridLayout, QVBoxLayout

from . import vendor
from .art import GOLD, MINT, MUTED
from .backplate import SPECS, validate_values
from .dialogs import button, card, label, row
from .models import active_model
from .positions import SIDES, Positions, key


@dataclass(frozen=True)
class DelayPreview:
    serial: str
    delay: int
    title: str
    model: str = "A7V"

    def __post_init__(self):
        validate_values({"delay": self.delay}, partial=True)
        model = active_model(self.model)
        if model is None:
            raise ValueError("Choose a supported A Series monitor for the delay preview.")
        object.__setattr__(self, "model", model)

    def matches(self, channel):
        return self.serial == channel.serial and self.model == active_model(channel.model)


def simulated():
    return vendor.Layout(
        "Studio pair",
        "stereo",
        "Flat",
        {
            position: vendor.Device(
                position,
                f"DEMO-{position[0]}",
                "",
                {
                    "Flat": vendor.Profile(12 if i == 0 else 0, -0.5 if i == 0 else 0.0),
                    "Manual": vendor.Profile(8 if i == 0 else 3, -1.0),
                },
            )
            for i, position in enumerate(SIDES)
        },
    )


def masked(serial):
    return "••••" + serial[-4:] if len(serial) > 4 else "••••"


class LayoutDialog(QDialog):
    """Review local positions. Only reconnecting commits a new routing choice."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.live = owner.live
        self.serials = tuple(ch.serial for ch in owner.pair)
        self.models = tuple(active_model(ch.model) for ch in owner.pair)
        self.preview = None
        self.reconnect = False
        self.source = None
        self.setWindowTitle("Speaker layout and calibration  ·  ADAM Controller")
        self.setMinimumWidth(660)
        self.resize(735, 535)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(11)
        self.flag = label("LOCAL" if self.live else "DEMO", "pill")
        self.sync = label(owner.sync_text())
        self.sync.setToolTip("Last event  ·  " + (owner.last_event or "None received"))
        layout.addLayout(row(label("Speaker layout", "heading"), self.flag, None, self.sync))
        self.current = label("", wrap=True)
        self.current.setText(
            "   /   ".join(
                f"{side}   {ch.model}   {masked(ch.serial)}"
                for side, ch in zip(owner.sides, owner.pair)
            )
            + "    ·    "
            + (owner.position_source if self.live else "Simulated pair")
        )
        layout.addWidget(self.current)
        self.system = label("", "", True)
        self.system.setMinimumHeight(30)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Calibration profile")
        self.profile.setMinimumWidth(110)
        self.profile.currentIndexChanged.connect(self.render)
        self.active = button("Active system", self.load, "chip")
        self.open_file = button("Open JSON…", self.browse, "chip")
        for item in (self.active, self.open_file):
            item.setVisible(self.live)
        layout.addLayout(
            row(label("ADAM CONTROL", "kicker"), None, self.active, self.open_file, self.profile)
        )
        layout.addWidget(self.system)
        self.tiles = {}
        tiles = []
        for side in SIDES:
            frame, body = card()
            frame.setMinimumWidth(273)
            state = label("", "kicker")
            body.addLayout(row(label(side, "heading"), None, state))
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(7)
            cells = []
            for i, name in enumerate(("Monitor", "Saved build", "Gain", "Delay")):
                grid.addWidget(label(name), i, 0)
                cell = label("—", "")
                grid.addWidget(cell, i, 1)
                cells.append(cell)
            grid.setColumnStretch(1, 1)
            body.addLayout(grid)
            action = button("Preview delay…", lambda s=side: self.stage(s), "primary")
            body.addWidget(action)
            self.tiles[side] = state, cells, action
            tiles.append(frame)
        layout.addLayout(row(*tiles))
        layout.addWidget(
            label(
                "Only delay opens in the rear-panel preview. Apply requires Ext and confirmation. "
                "Gain is shown for reference. Filters and SoundID profiles stay in ADAM Control.",
                wrap=True,
            )
        )
        self.binding = QComboBox()
        self.binding.setAccessibleName("Remember speaker positions")
        self.commit = button("Save and reconnect", self.save_positions)
        if self.live:
            layout.addWidget(label("POSITIONS ON THIS COMPUTER", "kicker"))
            layout.addLayout(row(self.binding, self.commit))
            self.binding.currentIndexChanged.connect(self.show_choice)
        else:
            self.binding.hide()
            self.commit.hide()
        self.status = label("", wrap=True)
        self.status.setMinimumHeight(33)
        layout.addWidget(self.status)
        layout.addStretch(1)
        layout.addLayout(row(None, button("Close", self.reject)))
        self.load()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open an ADAM Control system", "", "ADAM Control (*.json)"
        )
        if path:
            self.load(path)

    def load(self, path=None):
        self.source = None
        try:
            self.source = vendor.load(path) if self.live else simulated()
        except (OSError, ValueError) as exc:
            self.system.setText(
                str(exc) + " Choose a system JSON file or assign the connected monitors below."
            )
            self.system.setStyleSheet(f"color:{GOLD};")
        self.profile.blockSignals(True)
        self.profile.clear()
        if self.source:
            source = self.source
            origin = (
                ("Selected file" if path else "Active system") if self.live else "Sample system"
            )
            self.system.setText(
                f"{origin}    ·    {source.name[:45]}    ·    {source.layout[:32]}    ·    {source.mode[:22]}"
            )
            self.system.setStyleSheet("")
            choices = [
                name
                for name in ("Flat", "Manual")
                if any(name in d.profiles for d in source.devices.values())
            ]
            self.profile.addItems(choices)
            if source.mode in choices:
                self.profile.setCurrentText(source.mode)
        self.profile.setEnabled(bool(self.profile.count()))
        self.profile.blockSignals(False)
        self.choices()
        self.render()

    def choices(self):
        if not self.live:
            self.status.setText(
                "Demo uses example positions and profiles. Connect a monitor to match ADAM Control or save your own positions."
            )
            return
        self.binding.blockSignals(True)
        self.binding.clear()
        self.binding.addItem("Choose position mapping…", None)
        if self.source:
            self.binding.addItem("Remember positions from this system", "import")
        if len(self.serials) == 2:
            self.binding.addItem("Remember current Left and Right", "pair")
            self.binding.addItem("Reverse and remember Left and Right", "reverse")
        else:
            for side in SIDES:
                self.binding.addItem(f"Remember this monitor as {side}", side)
        self.binding.addItem("Clear saved positions and follow active system", "auto")
        self.binding.blockSignals(False)
        self.show_choice()

    def selection(self):
        how = self.binding.currentData()
        if how == "auto":
            return Positions()
        if how == "import" and self.source:
            return Positions.from_layout(self.source)
        if how in ("pair", "reverse") and len(self.serials) == 2:
            serials = self.serials if how == "pair" else self.serials[::-1]
            return Positions(*(key(s) for s in serials))
        if how in SIDES and len(self.serials) == 1:
            old = Positions.load(self.owner.settings)
            return old.assign(how, self.serials[0])
        return None

    def show_choice(self):
        how = self.binding.currentData()
        self.commit.setEnabled(bool(how))
        if not how:
            message = "Saved positions take priority over ADAM Control. Saving reconnects read-only. No speaker settings are changed."
        elif how == "auto":
            message = "Remove both local assignments and match serial numbers in the active ADAM Control system on reconnect."
        elif how == "import":
            message = "Replace saved positions with the monitors shown above, including offline speakers. Only serial hashes are stored."
        elif how in SIDES:
            message = f"Assign {masked(self.serials[0])} to {how}. This replaces any saved monitor in that position."
        else:
            left, right = self.serials if how == "pair" else self.serials[::-1]
            message = f"Left   {masked(left)}    /    Right   {masked(right)}    ·    Reconnect read-only with this order."
        self.status.setText(message)

    def save_positions(self):
        if not self.live or not self.unchanged():
            return
        try:
            pos = self.selection()
            if pos is None:
                return
            pos.save(self.owner.settings)
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.reconnect = True
        self.accept()

    def unchanged(self):
        pair = self.owner.pair or ()
        return (
            self.live == self.owner.live
            and self.serials == tuple(c.serial for c in pair)
            and self.models == tuple(active_model(c.model) for c in pair)
        )

    def compatible(self, device):
        if not device or not self.unchanged() or device.serial not in self.serials:
            return False
        index = self.serials.index(device.serial)
        return device.model == self.models[index] and self.owner.sides[index] in (
            device.position,
            "Monitor",
        )

    def render(self):
        for side, (status, cells, action) in self.tiles.items():
            device = self.source.devices.get(side) if self.source else None
            profile = device.profiles.get(self.profile.currentText()) if device else None
            linked = self.compatible(device)
            if linked:
                status.setText("MATCHED" if self.live else "SIMULATED")
            elif device and device.serial in self.serials:
                model = self.models[self.serials.index(device.serial)]
                status.setText("MODEL DIFFERS" if device.model != model else "SIDE DIFFERS")
            else:
                status.setText("OFFLINE" if device else "UNASSIGNED")
            status.setStyleSheet(f"color:{MINT if linked else MUTED};")
            cells[0].setText(f"{device.model}   {masked(device.serial)}" if device else "—")
            cells[1].setText(device.firmware[:10] if device and device.firmware else "—")
            cells[1].setToolTip(device.firmware if device else "")
            cells[2].setText(
                f"{profile.gain:+g} dB" if profile and profile.gain is not None else "—"
            )
            cells[3].setText(
                SPECS["delay"].display(profile.delay)
                if profile and profile.delay is not None
                else "—"
            )
            action.setEnabled(bool(linked and profile and profile.delay is not None))

    def stage(self, side):
        device = self.source.devices.get(side) if self.source else None
        name = self.profile.currentText()
        if not self.compatible(device):
            return
        profile = device.profiles.get(name)
        if profile and profile.delay is not None:
            self.preview = DelayPreview(
                device.serial,
                profile.delay,
                f"ADAM Control   ·   {side}   ·   {name}",
                device.model,
            )
            self.accept()
