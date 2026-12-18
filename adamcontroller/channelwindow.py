"""Independent channel adjustments, using only the controller's verified pair."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout

from .art import db
from .dialogs import button, card, label, row
from .stereo import MIN_LEVEL


class ChannelWindow(QDialog):
    """Keep the selected side visible while making successive half-step changes."""

    def __init__(self, owner, index):
        super().__init__(owner)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.owner = owner
        self.source = owner.monitors[index]
        self.index = index
        self.identity = self._identity()
        side = ("Left", "Right")[index]
        self.other = ("Right", "Left")[index]
        self.setWindowTitle(f"{side} channel  ·  ADAM Controller")
        self.setStyleSheet("""
            QLabel#reading { font-size: 32px; font-weight: 600; color: #90f3cf; }
            QPushButton { min-height: 26px; }
            QPushButton#trim { font-size: 16px; }
            QLabel#state { color: #c2cedd; }
        """)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(14)
        mode = label(owner.badge.text(), "pill")
        box.addLayout(row(label(f"{side} channel", "heading"), None, mode))
        self.name = label(self.source.side.text() + "  ·  " + owner.pair[index].model, "kicker")
        frame, body = card()
        self.state = label("", "state")
        body.addLayout(row(self.name, None, self.state))
        self.level = label("", "reading")
        self.level.setAlignment(Qt.AlignCenter)
        body.addWidget(self.level)
        self.down = button("−0.5 dB", lambda: self._run(self.source.lower), "trim")
        self.up = button("+0.5 dB", lambda: self._run(self.source.raise_trim), "trim")
        self.down.setAccessibleName(f"Decrease {side} trim by 0.5 dB")
        self.up.setAccessibleName(f"Increase {side} trim by 0.5 dB")
        body.addLayout(row(self.down, self.up))
        self.limit = label("", "state", wrap=True)
        body.addWidget(self.limit)
        box.addWidget(frame)
        self.mute = button("", lambda: self._run(self.source.mute))
        self.solo = button(f"Solo {side}", lambda: self._run(self.source.solo))
        box.addLayout(row(self.mute, self.solo))
        self.solo.setAccessibleDescription(f"Mutes {self.other} only. Unmute separately.")
        box.addWidget(
            label(
                f"Solo mutes {self.other} only. Open the {self.other} channel to unmute it.",
                "state",
                wrap=True,
            )
        )
        self.partner = label("", "state")
        self.done_button = button("Done", self.accept, "primary")
        box.addLayout(row(self.partner, None, self.done_button))
        self.refresh()
        self.resize(420, self.sizeHint().height())
        self.done_button.setFocus()

    def _identity(self):
        return (
            self.owner.live,
            tuple(self.owner.addresses or ()),
            tuple((ch.model, ch.serial) for ch in self.owner.pair or ()),
        )

    def refresh(self):
        w = self.owner
        if not w.enabled or w.closing or w.compact or self._identity() != self.identity:
            self.reject()
            return
        ch = w.pair[self.index]
        peer = w.pair[1 - self.index]
        self.state.setText(self.source.state.text())
        self.level.setText(
            f"{db(ch.level)} dB" if ch.voicing == "Ext" and ch.level is not None else "—"
        )
        self.partner.setText(f"{self.other}  ·  {w.monitors[1 - self.index].state.text()}")
        if w.dimmed:
            detail = "Restore Dim before adjusting the balance."
        elif any(c.sleep for c in w.pair):
            detail = "Wake both monitors to adjust the balance."
        elif any(c.voicing != "Ext" or c.level is None for c in w.pair):
            detail = "Trim needs Ext and a level reading on both monitors."
        else:
            detail = f"Trim range   {db(MIN_LEVEL)} to {db(w.ceiling)} dB"
        self.limit.setText(detail)
        self.down.setEnabled(self.source.lower.isEnabled())
        self.up.setEnabled(self.source.raise_trim.isEnabled())
        self.mute.setText(self.source.mute.text())
        self.mute.setEnabled(self.source.mute.isEnabled())
        self.solo.setEnabled(self.source.solo.isEnabled() and not peer.mute)

    def _run(self, action):
        # Never retarget a window after a reconnect or enqueue a second gesture
        # behind an in-flight write. Ordinary polling shares the controller queue.
        w = self.owner
        if self.isVisible() and w.channel_window is self:
            self.refresh()
            if (
                self.isVisible()
                and self.source.more.isEnabled()
                and action.isEnabled()
                and w.busy in ("", "poll")
                and w.pending is None
            ):
                action.trigger()
