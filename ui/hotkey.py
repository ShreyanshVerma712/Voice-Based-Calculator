"""Zero-CPU native Windows global hotkey listener using RegisterHotKey + Qt nativeEventFilter."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable, Optional, Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

from utils.logger import get_logger

log = get_logger("hotkey")

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_SPECIAL_KEYS = {
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pgdn": 0x22,
}


def parse_hotkey(combo: str) -> Optional[Tuple[int, int]]:
    """Parse a human-readable hotkey like 'Ctrl+Alt+C' or 'Ctrl+Shift+Space' into (mods, vk)."""
    if not combo:
        return None
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        return None

    mods = MOD_NOREPEAT
    vk: Optional[int] = None
    for part in parts:
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in ("win", "super", "meta"):
            mods |= MOD_WIN
        elif part in _SPECIAL_KEYS:
            vk = _SPECIAL_KEYS[part]
        elif part.startswith("f") and part[1:].isdigit():
            fn = int(part[1:])
            if 1 <= fn <= 12:
                vk = 0x70 + (fn - 1)
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            return None

    if vk is None or mods == MOD_NOREPEAT:
        return None
    return mods, vk


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback: Callable[[], None]) -> None:
        super().__init__()
        self.hotkey_id = hotkey_id
        self.callback = callback

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if sys.platform == "win32" and event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = _MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self.hotkey_id:
                    self.callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """Registers and cleanly updates a system-wide shortcut on Windows."""

    triggered = Signal()
    _HOTKEY_ID = 0x5643  # "VC"

    def __init__(self, app, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._app = app
        self._registered = False
        self._current_combo = ""
        self._filter = _WinHotkeyFilter(self._HOTKEY_ID, self.triggered.emit)
        if sys.platform == "win32":
            self._app.installNativeEventFilter(self._filter)

    @property
    def current_combo(self) -> str:
        return self._current_combo

    def register(self, combo: str) -> bool:
        if sys.platform != "win32":
            return False
        self.unregister()
        parsed = parse_hotkey(combo)
        if not parsed:
            log.warning("Invalid hotkey syntax: %s", combo)
            return False
        mods, vk = parsed
        try:
            ok = bool(ctypes.windll.user32.RegisterHotKey(None, self._HOTKEY_ID, mods, vk))
            if ok:
                self._registered = True
                self._current_combo = combo
                log.info("Registered global hotkey: %s", combo)
            else:
                log.warning("Could not register global hotkey '%s' (may be in use).", combo)
            return ok
        except Exception as exc:
            log.warning("RegisterHotKey failed: %s", exc)
            return False

    def unregister(self) -> None:
        if sys.platform == "win32" and self._registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, self._HOTKEY_ID)
            except Exception:
                pass
            self._registered = False
            self._current_combo = ""

    def cleanup(self) -> None:
        self.unregister()
        if sys.platform == "win32":
            try:
                self._app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
