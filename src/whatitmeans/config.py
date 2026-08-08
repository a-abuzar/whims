import os
import sys
from pathlib import Path

APP_NAME = "WhatItMeans"

def get_app_data_dir() -> Path:
    """Returns the path to the application data directory."""
    if sys.platform == "win32":
        app_data = os.getenv("LOCALAPPDATA")
        if not app_data:
            app_data = os.path.expanduser("~")
        path = Path(app_data) / APP_NAME
    else:
        # Fallback for testing on non-Windows platforms
        path = Path.home() / f".{APP_NAME.lower()}"
    
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_dictionary_path() -> Path:
    """Returns the path to the local dictionary JSON file."""
    return get_app_data_dir() / "dictionary.json"

def get_log_dir() -> Path:
    """Returns the path to the logging directory."""
    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir
