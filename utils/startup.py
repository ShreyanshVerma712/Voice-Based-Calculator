"""Windows 'Launch at Startup' registry helper (per-user HKCU, no admin required)."""

from __future__ import annotations

import sys
from pathlib import Path

from config import APP_NAME
from utils.logger import get_logger

log = get_logger("startup")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _build_launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'

    python_exe = Path(sys.executable).resolve()
    # Prefer pythonw.exe so no console window flashes on startup
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else python_exe
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{launcher}" "{main_script}"'


def is_startup_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except Exception as exc:
        log.debug("Could not read startup registry key: %s", exc)
        return False


def set_startup_enabled(enabled: bool) -> bool:
    if sys.platform != "win32":
        log.info("Startup registration is only supported on Windows.")
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                cmd = _build_launch_command()
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
                log.info("Enabled launch at Windows startup: %s", cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
                log.info("Disabled launch at Windows startup.")
        return True
    except Exception as exc:
        log.error("Failed to update Windows startup setting: %s", exc)
        return False
