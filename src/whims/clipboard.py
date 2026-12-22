"""Safe selected-text capture that avoids clobbering images or firing Ctrl+Shift+C."""

from __future__ import annotations

import threading
import time

import keyboard
import pyperclip

from .logger import log
from .win_platform import get_clipboard_sequence_number, release_modifier_keys

_CLIPBOARD_LOCK = threading.Lock()


def get_selected_text(timeout_s: float = 0.28) -> str:
    """Copy currently selected text safely and restore the previous clipboard text.

    On Windows, uses GetClipboardSequenceNumber() to detect whether Ctrl+C actually
    updated the clipboard — preventing non-text clipboard contents (images, files)
    from being erased when nothing is selected.
    """
    with _CLIPBOARD_LOCK:
        original_clipboard: str | None = None
        try:
            original_clipboard = pyperclip.paste()
        except (pyperclip.PyperclipException, OSError) as exc:
            log.warning(f"Failed to read original clipboard: {exc}")

        seq_before = get_clipboard_sequence_number()
        use_seq = seq_before is not None

        if not use_seq:
            try:
                pyperclip.copy("")
            except (pyperclip.PyperclipException, OSError) as exc:
                log.warning(f"Failed to clear clipboard: {exc}")

        # Release Shift/Alt before dispatching Ctrl+C so browsers don't open DevTools (Ctrl+Shift+C)
        release_modifier_keys()
        time.sleep(0.025)
        try:
            keyboard.send("ctrl+c")
        except (OSError, ValueError, RuntimeError) as exc:
            log.warning(f"Failed to send copy shortcut: {exc}")
            return ""

        selected_text = ""
        if use_seq:
            deadline = time.monotonic() + timeout_s
            changed = False
            while time.monotonic() < deadline:
                time.sleep(0.015)
                seq_now = get_clipboard_sequence_number()
                if seq_now is not None and seq_now != seq_before:
                    changed = True
                    break
            if not changed:
                return ""
            try:
                selected_text = pyperclip.paste() or ""
            except (pyperclip.PyperclipException, OSError) as exc:
                log.warning(f"Failed to read new clipboard text: {exc}")
                return ""
            # Restore original text only if we actually mutated the clipboard
            if original_clipboard is not None:
                try:
                    pyperclip.copy(original_clipboard)
                except (pyperclip.PyperclipException, OSError) as exc:
                    log.warning(f"Failed to restore original clipboard: {exc}")
        else:
            time.sleep(0.05)
            try:
                selected_text = pyperclip.paste() or ""
            except (pyperclip.PyperclipException, OSError) as exc:
                log.warning(f"Failed to read new clipboard text: {exc}")
            if original_clipboard is not None:
                try:
                    pyperclip.copy(original_clipboard)
                except (pyperclip.PyperclipException, OSError) as exc:
                    log.warning(f"Failed to restore original clipboard: {exc}")

        return selected_text.strip()
