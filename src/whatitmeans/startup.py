import os
import sys
from pathlib import Path
from .logger import log

def get_startup_folder() -> Path:
    return Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))

def get_shortcut_path() -> Path:
    return get_startup_folder() / "WhatItMeans.url"

def add_to_startup() -> None:
    """Adds a basic shortcut (.url file) to the startup folder."""
    if not sys.platform.startswith("win"):
        return
        
    exe_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(sys.argv[0])
    shortcut = get_shortcut_path()
    
    try:
        # A simple .url shortcut works to launch an executable on Windows
        with open(shortcut, "w") as f:
            f.write("[InternetShortcut]\n")
            f.write(f"URL=file:///{exe_path}\n")
        log.info(f"Added to startup: {shortcut}")
    except Exception as e:
        log.error(f"Failed to add to startup: {e}")

def remove_from_startup() -> None:
    shortcut = get_shortcut_path()
    if shortcut.exists():
        try:
            os.remove(shortcut)
            log.info("Removed from startup.")
        except Exception as e:
            log.error(f"Failed to remove from startup: {e}")

def is_in_startup() -> bool:
    return get_shortcut_path().exists()
