"""Global hotkey manager supporting multiple named shortcuts and live re-binding."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable

import keyboard

from .logger import log


def normalize_hotkey(hotkey_str: str) -> str:
    """Normalize a hotkey specification into keyboard-library lowercase form."""
    parts = [p.strip().lower() for p in hotkey_str.replace(" ", "").split("+") if p.strip()]
    return "+".join(parts)


def is_valid_hotkey(hotkey_str: str) -> bool:
    """Return True if the hotkey contains at least one modifier and one key."""
    norm = normalize_hotkey(hotkey_str)
    if not norm:
        return False
    parts = norm.split("+")
    modifiers = {"ctrl", "control", "shift", "alt", "win", "windows", "cmd"}
    has_mod = any(p in modifiers for p in parts[:-1])
    has_key = parts[-1] not in modifiers and len(parts[-1]) >= 1
    if not (has_mod and has_key):
        return False
    try:
        keyboard.parse_hotkey(norm)
        return True
    except ValueError:
        return False


def format_hotkey_display(hotkey_str: str) -> str:
    """Format a hotkey string nicely for UI chips (e.g. 'Ctrl+Shift+D')."""
    mapping = {
        "ctrl": "Ctrl",
        "control": "Ctrl",
        "shift": "Shift",
        "alt": "Alt",
        "win": "Win",
        "windows": "Win",
    }
    parts = normalize_hotkey(hotkey_str).split("+")
    return " + ".join(mapping.get(p, p.upper() if len(p) == 1 else p.title()) for p in parts if p)


class HotkeyManager:
    """Registers and manages multiple named global hotkeys safely."""

    def __init__(self) -> None:
        self._handles: dict[str, object] = {}
        self._bindings: dict[str, str] = {}
        self._lock = threading.Lock()

    def register(
        self,
        hotkey_str: str,
        callback: Callable[[], None],
        *,
        name: str = "default",
        suppress: bool = False,
    ) -> bool:
        """Register or replace a named global hotkey."""
        norm = normalize_hotkey(hotkey_str)
        if not is_valid_hotkey(norm):
            log.warning(f"Rejected invalid hotkey specification for '{name}'.")
            return False

        def _dispatch() -> None:
            threading.Thread(target=callback, daemon=True).start()

        with self._lock:
            old_handle = self._handles.pop(name, None)
            if old_handle is not None:
                with contextlib.suppress(KeyError, ValueError, RuntimeError):
                    keyboard.remove_hotkey(old_handle)
            try:
                handle = keyboard.add_hotkey(norm, _dispatch, suppress=suppress)
                self._handles[name] = handle
                self._bindings[name] = norm
                log.info(f"Registered hotkey '{name}' -> {norm}")
                return True
            except (ValueError, RuntimeError, OSError) as exc:
                log.error(f"Failed to register hotkey '{name}': {exc}")
                return False

    def get_binding(self, name: str) -> str:
        with self._lock:
            return self._bindings.get(name, "")

    def unregister_all(self) -> None:
        with self._lock:
            handles = list(self._handles.values())
            self._handles.clear()
            self._bindings.clear()
        for handle in handles:
            with contextlib.suppress(KeyError, ValueError, RuntimeError):
                keyboard.remove_hotkey(handle)
        if handles:
            log.info("Unregistered all global hotkeys.")
