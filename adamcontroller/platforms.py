"""Opt-in shortcuts and Windows session notifications. No input recording."""

import os
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtWidgets import QApplication

ACTIONS = ("down", "up", "mute", "dim")
KEY_BANKS = (1, 5, 9)


class Events(QObject):
    shortcut = Signal(str)
    locked = Signal(bool)


class Integrations(QAbstractNativeEventFilter):
    def __init__(self, window):
        super().__init__()
        self.events = Events()
        self.listener = None
        self.registered = []
        self.hwnd = None
        self.watches_lock = False
        if sys.platform == "win32":
            import ctypes

            self.hwnd = ctypes.c_void_p(int(window.winId()))
            self.user = ctypes.windll.user32
            self.wts = ctypes.windll.wtsapi32
            QApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if self.hwnd is not None and bytes(event_type).startswith(b"windows"):
            from ctypes.wintypes import MSG

            event = MSG.from_address(int(message))
            if event.message == 0x312 and event.wParam in self.registered:
                self.events.shortcut.emit(ACTIONS[event.wParam - 0x57A0])
                return True, 0
            if event.message == 0x2B1 and self.watches_lock and event.wParam in (7, 8):
                self.events.locked.emit(event.wParam == 7)
        return False, 0

    def watch_lock(self, enabled):
        if self.hwnd is None or enabled == self.watches_lock:
            return
        if enabled:
            if not self.wts.WTSRegisterSessionNotification(self.hwnd, 0):
                raise RuntimeError("Windows session notifications are unavailable.")
        else:
            self.wts.WTSUnRegisterSessionNotification(self.hwnd)
        self.watches_lock = enabled

    def hotkeys(self, enabled, first=9):
        self.stop_keys()
        if not enabled:
            return
        if type(first) is not int or first not in KEY_BANKS:
            raise ValueError("Shortcut groups must start with F1, F5 or F9.")
        if self.hwnd is not None:
            for i in range(len(ACTIONS)):
                ident = 0x57A0 + i
                # MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, VK_F1 starts at 0x70.
                if not self.user.RegisterHotKey(self.hwnd, ident, 0x4006, 0x70 + first - 1 + i):
                    self.stop_keys()
                    raise RuntimeError(f"Ctrl+Shift+F{first + i} is already in use.")
                self.registered.append(ident)
        else:
            if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
                raise RuntimeError("Wayland restricts global shortcuts. Use the in-app keys.")
            from pynput.keyboard import GlobalHotKeys

            listener = GlobalHotKeys(
                {
                    f"<ctrl>+<shift>+<f{first + i}>": lambda key=key: self.events.shortcut.emit(key)
                    for i, key in enumerate(ACTIONS)
                }
            )
            if not getattr(listener, "IS_TRUSTED", True):
                raise RuntimeError("Allow Accessibility access in macOS for global shortcuts.")
            listener.start()
            self.listener = listener

    def stop_keys(self):
        for ident in self.registered:
            self.user.UnregisterHotKey(self.hwnd, ident)
        self.registered.clear()
        if self.listener:
            self.listener.stop()
            self.listener = None

    def close(self):
        self.stop_keys()
        self.watch_lock(False)
        if self.hwnd is not None:
            QApplication.instance().removeNativeEventFilter(self)
