"""Windows Run-on-Startup management using HKCU Run registry key (migrates legacy .url)."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

from .logger import log

_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "Whims"


def get_startup_folder() -> Path:
    return Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))


def get_legacy_shortcut_path() -> Path:
    return get_startup_folder() / "whims.url"


def _build_launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --minimized'
    python_exe = Path(sys.executable)
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else python_exe
    return f'"{launcher}" -m whims.main --minimized'


def add_to_startup() -> bool:
    """Register Whims to start automatically on Windows sign-in."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg

        cmd = _build_launch_command()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, cmd)
        # Clean up legacy .url shortcut if present
        legacy = get_legacy_shortcut_path()
        if legacy.exists():
            with contextlib.suppress(OSError):
                legacy.unlink()
        log.info("Enabled Run on Startup via HKCU Run registry key.")
        return True
    except OSError as exc:
        log.error(f"Failed to add to startup: {exc}")
        return False


def remove_from_startup() -> bool:
    """Remove Whims from Windows startup registry key and delete legacy .url if present."""
    removed = False
    if sys.platform.startswith("win"):
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, _VALUE_NAME)
                removed = True
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.error(f"Failed to remove startup registry entry: {exc}")

    legacy = get_legacy_shortcut_path()
    if legacy.exists():
        try:
            legacy.unlink()
            removed = True
        except OSError as exc:
            log.error(f"Failed to remove legacy startup shortcut: {exc}")

    if removed:
        log.info("Removed Whims from startup.")
    return removed


def is_in_startup() -> bool:
    """Return True if Whims is currently configured to launch at Windows sign-in."""
    if sys.platform.startswith("win"):
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, _VALUE_NAME)
                if val:
                    return True
        except OSError:
            pass
    return get_legacy_shortcut_path().exists()
