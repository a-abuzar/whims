import sys
import threading
import ctypes
import platform
from PIL import Image, ImageDraw
import pystray
from pystray import MenuItem as item

from .logger import log
from .dictionary import DictionaryService
from .clipboard import get_selected_text
from .popup import DefinitionPopup
from .hotkeys import HotkeyManager
from . import startup

# Fix High DPI blurriness on Windows
if platform.system() == "Windows":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception as e:
        log.warning(f"Could not set DPI awareness: {e}")

class App:
    def __init__(self) -> None:
        self.dict_service = DictionaryService()
        self.popup = DefinitionPopup()
        self.hotkeys = HotkeyManager()
        self.icon = None
        
    def _generate_icon(self) -> Image.Image:
        """Generates a simple W icon for the tray."""
        image = Image.new('RGB', (64, 64), color=(30, 30, 30))
        draw = ImageDraw.Draw(image)
        points = [(15, 15), (25, 50), (32, 35), (39, 50), (49, 15)]
        draw.line(points, fill=(255, 255, 255), width=4, joint="curve")
        return image
        
    def _on_hotkey(self) -> None:
        """Callback when Ctrl+Shift+D is pressed. Runs in a background thread."""
        try:
            word = get_selected_text()
            if not word:
                return
                
            definition = self.dict_service.lookup(word)
            
            # Find mouse coordinates
            x = self.popup.root.winfo_pointerx()
            y = self.popup.root.winfo_pointery()
            
            # Delegate UI updates to the main thread
            self.popup.root.after(0, self.popup.show, word, definition, x, y)
        except Exception as e:
            log.error(f"Error handling hotkey: {e}")
            
    def _toggle_startup(self, icon, item) -> None:
        if startup.is_in_startup():
            startup.remove_from_startup()
        else:
            startup.add_to_startup()
            
    def _create_menu(self) -> pystray.Menu:
        return pystray.Menu(
            item('Whims', lambda: None, enabled=False),
            pystray.Menu.SEPARATOR,
            item(
                'Run on Startup', 
                self._toggle_startup, 
                checked=lambda item: startup.is_in_startup()
            ),
            item('Exit', self.exit_app)
        )
        
    def start(self) -> None:
        log.info("Starting Whims...")
        
        try:
            self.dict_service.ensure_ready()
        except Exception as e:
            log.critical(f"Failed to initialize dictionary: {e}")
            sys.exit(1)
            
        self.hotkeys.register("ctrl+shift+d", self._on_hotkey)
        
        self.icon = pystray.Icon("whims", self._generate_icon(), "Whims", self._create_menu())
        
        # Run pystray in a background thread
        threading.Thread(target=self.icon.run, daemon=True).start()
        
        log.info("Application is running. Main loop starting.")
        # Block the main thread with Tkinter mainloop
        self.popup.root.mainloop()
        
    def exit_app(self, icon=None, item=None) -> None:
        log.info("Exiting Whims...")
        self.hotkeys.unregister_all()
        if self.icon:
            self.icon.stop()
        # Ensure Tkinter loop exits
        self.popup.root.quit()

def main() -> None:
    app = App()
    try:
        app.start()
    except KeyboardInterrupt:
        app.exit_app()

if __name__ == "__main__":
    main()
