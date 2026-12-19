"""GUI-thread adapters for one approved, pinned, in-memory Demo target."""

from dataclasses import replace

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .automation import snapshot, studio_snapshot
from .remote import Remote, RemoteServer
from .remoteui import RemoteDialog
from .stereo import MIN_LEVEL
from .studio import _DIM


class BrowserBridge(QObject):
    running = Signal(bool)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.tick)
        self.remote = self.server = self.dialog = None
        self.pin = self.state = self.waiting = None

    def show(self):
        if not self.dialog:
            self.dialog = RemoteDialog(self, self.owner.window())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def available(self):
        return bool(self.binding())

    def start(self, host="127.0.0.1", port=0, cert="", key=""):
        pin = self.binding()
        if self.remote or not pin:
            raise ValueError("Choose a Demo target and stop any existing browser remote.")
        session = Remote()
        self.server = RemoteServer(session, host, port, cert, key).start()
        self.pin, self.remote = pin, session
        self.publish()
        self.timer.start()
        self.running.emit(True)

    def stop(self):
        self.timer.stop()
        if self.server:
            self.server.close()
            self.server = self.remote = None
            self.pin = self.state = self.waiting = None
            self.running.emit(False)
        if self.dialog:
            self.dialog.refresh()

    def reset(self):
        self.stop()
        if self.dialog:
            self.dialog.close()

    def publish(self):
        if not self.remote:
            return
        if self.remote.closed or self.binding() != self.pin:
            self.reset()
            return
        data, ready, state = self.read()
        # Mixed Studio trims may change without changing the visible aggregate.
        self.remote.publish(data, ready, changed=state != self.state)
        self.state = state

    def tick(self):
        self.publish()
        command = self.remote.take() if self.remote else None
        if command:
            self.apply(*command)

    def finish(self, confirmed):
        self.waiting = None
        self.publish()
        if self.remote:
            self.remote.finish(confirmed)


class DesktopBrowser(BrowserBridge):
    def binding(self):
        w = self.owner
        if (
            w.demo_enabled
            and not w.live
            and not w.addresses
            and not w.loopback
            and not w.closing
            and not w.layout_open
            and w.pair
            and tuple(ch.serial for ch in w.pair) == ("DEMO-L", "DEMO-R")
        ):
            return tuple(w.sides), tuple(ch.model for ch in w.pair)
        return None

    def label(self):
        return "Desktop pair" + (f"  ·  {self.owner.pair[0].model}" if self.available() else "")

    def read(self):
        w = self.owner
        if w.automation.read_at is None or w.monitor_log.stale or w.recovery:
            return None, False, None
        data = snapshot(w.pair, False, w.dimmed, w.sides)
        within_limit = all(ch.level is not None and ch.level <= w.ceiling for ch in w.pair)
        data.update(
            target="Desktop pair",
            pair_count=1,
            limit_db=w.ceiling / 2,
            can_up=within_limit and w.up.isEnabled(),
            can_down=within_limit and w.down.isEnabled(),
            can_mute=w.mute.isEnabled(),
            can_dim=within_limit and w.dim.isEnabled(),
        )
        return data, w.automation.demo_ready(), (tuple(w.pair), w.dimmed, w.dim_steps, w.ceiling)

    def apply(self, action, value):
        w = self.owner
        command = {"step": "step", "mute": "set_mute", "dim": "set_dim"}[action]
        self.waiting = command, value, tuple(w.pair), w.dimmed, w.dim_steps
        if not w.dispatch(command, value, demo_readback=(tuple(w.pair), w.dimmed)):
            self.finish(False)
        else:
            w.paint_controls()

    def observed(self, result):
        if not self.waiting:
            self.publish()
            return
        command, value, before, dimmed, amount = self.waiting
        if (
            result.error
            or result.live
            or result.action != command
            or not result.channels
            or len(result.channels) != 2
        ):
            self.finish(False)
            return
        if command == "set_mute":
            expected = tuple(replace(ch, mute=value) for ch in before)
        elif any(ch.level is None for ch in result.channels):
            self.finish(False)
            return
        else:
            if command == "step":
                delta, dimmed = value, False
            elif value == dimmed:
                delta = 0
            elif value:
                delta = -min(amount, min(ch.level for ch in before) - MIN_LEVEL)
                dimmed = True
            else:
                # The worker has checked both saved levels against its restore point.
                # Also require an actual linked increase with unchanged balance here.
                delta = result.channels[0].level - before[0].level
                if delta <= 0:
                    self.finish(False)
                    return
                dimmed = False
            expected = tuple(replace(ch, level=ch.level + delta) for ch in before)
        self.finish(tuple(result.channels) == expected and result.dimmed == dimmed)


class StudioBrowser(BrowserBridge):
    def binding(self):
        a = self.owner
        if a._current():
            return a.binding, tuple(id(p) for p in a.studio.targets(a.target))
        return None

    def kind(self):
        a = self.owner
        if any(g.id == a.target for g in a.studio.groups):
            return "Studio group"
        if any(r.id == a.target for r in a.studio.rooms):
            return "Studio room"
        return "Studio pair"

    def label(self):
        return self.owner.caption.text()

    def read(self):
        a = self.owner
        pairs = a.studio.targets(a.target)
        data = studio_snapshot(a.target, pairs)
        del data["target_id"]
        data.update(
            target=self.kind(),
            limit_db=min(p.ceiling for p in pairs) / 2,
            can_up=all(max(p.left, p.right) < p.ceiling for p in pairs),
            can_down=all(min(p.left, p.right) > MIN_LEVEL for p in pairs),
            can_dim=all(p.dimmed or min(p.left, p.right) > MIN_LEVEL for p in pairs),
            can_mute=True,
        )
        modal = QApplication.activeModalWidget()
        return data, modal is None or modal is a.window(), tuple(p.current for p in pairs)

    def apply(self, action, value):
        a = self.owner
        try:
            expected = tuple(self.expected(action, value))
            if a.gateway:
                a.gateway.publish(None, 0)
            a.studio.apply(a.target, action, value)
            actual = tuple(p.current for p in a.studio.targets(a.target))
        except ValueError:
            self.finish(False)
            return
        self.finish(expected == actual)
        a.changed.emit()

    def expected(self, action, value):
        amount = min(
            [_DIM] + [min(s.left, s.right) - MIN_LEVEL for s in self.state if not s.restore]
        )
        for s in self.state:
            if action == "step":
                yield s.shift(value)
            elif action == "mute":
                yield replace(s, muted=value)
            elif bool(s.restore) == value:
                yield s
            else:
                yield s.shift(-amount, dim=True) if value else s.shift(s.restore)
