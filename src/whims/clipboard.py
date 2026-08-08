import time
import keyboard
import pyperclip
from .logger import log

def get_selected_text() -> str:
    """
    Saves the current clipboard, simulates Ctrl+C, reads the new clipboard,
    restores the original clipboard, and returns the newly copied text.
    Returns an empty string if no text was copied.
    """
    original_clipboard = ""
    try:
        original_clipboard = pyperclip.paste()
    except Exception as e:
        log.warning(f"Failed to read original clipboard: {e}")

    # Clear clipboard momentarily to detect if new text was copied
    try:
        pyperclip.copy("")
    except Exception as e:
        log.warning(f"Failed to clear clipboard: {e}")

    # Simulate Ctrl+C
    keyboard.send("ctrl+c")
    
    # Wait for the clipboard to update
    time.sleep(0.05)
    
    selected_text = ""
    try:
        selected_text = pyperclip.paste()
    except Exception as e:
        log.warning(f"Failed to read new clipboard text: {e}")
        
    # Restore original clipboard
    try:
        pyperclip.copy(original_clipboard)
    except Exception as e:
        log.warning(f"Failed to restore original clipboard: {e}")
        
    return selected_text.strip()
