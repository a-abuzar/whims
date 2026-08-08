import keyboard
import threading
from typing import Callable
from .logger import log

class HotkeyManager:
    def __init__(self) -> None:
        self._callback: Callable[[], None] | None = None
        self._registered = False
        
    def register(self, hotkey_str: str, callback: Callable[[], None]) -> None:
        """Registers a global hotkey exactly once."""
        if self._registered:
            return
            
        self._callback = callback
        try:
            keyboard.add_hotkey(hotkey_str, self._on_hotkey, suppress=True)
            self._registered = True
            log.info(f"Successfully registered hotkey: {hotkey_str}")
        except Exception as e:
            log.error(f"Failed to register hotkey {hotkey_str}: {e}")
            
    def _on_hotkey(self) -> None:
        # Run callback in a new thread to avoid blocking the keyboard hook
        if self._callback:
            threading.Thread(target=self._callback, daemon=True).start()
            
    def unregister_all(self) -> None:
        if self._registered:
            try:
                keyboard.unhook_all()
                self._registered = False
                log.info("Unregistered all hotkeys.")
            except Exception as e:
                log.error(f"Failed to unregister hotkeys: {e}")
