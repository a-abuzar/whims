"""Application paths, constants, and environment helpers."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "whims"
DISPLAY_NAME = "Whims"

# Safe HTTPS hosts permitted for audio pronunciation caching
ALLOWED_AUDIO_HOSTS = frozenset(
    {
        "api.dictionaryapi.dev",
        "ssl.gstatic.com",
        "upload.wikimedia.org",
        "media.merriam-webster.com",
    }
)

MAX_JSON_BYTES = 512 * 1024  # 512 KB
MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_AUDIO_CACHE_BYTES = 64 * 1024 * 1024  # 64 MB


def get_app_data_dir() -> Path:
    """Return the per-user application data directory, creating it if needed."""
    if sys.platform == "win32":
        app_data = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
        path = Path(app_data) / APP_NAME
    else:
        path = Path.home() / f".{APP_NAME}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_dictionary_path() -> Path:
    """Return the path to the optional local fallback dictionary JSON file."""
    return get_app_data_dir() / "dictionary.json"


def get_database_path() -> Path:
    """Return the path to the SQLite database storing cache, vault, and settings."""
    return get_app_data_dir() / "whims.db"


def get_audio_cache_dir() -> Path:
    """Return the directory used to cache pronunciation audio files."""
    audio_dir = get_app_data_dir() / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    return audio_dir


def get_nltk_data_dir() -> Path:
    """Return the directory storing the offline WordNet corpus."""
    nltk_dir = get_app_data_dir() / "nltk_data"
    nltk_dir.mkdir(parents=True, exist_ok=True)
    return nltk_dir


def get_log_dir() -> Path:
    """Return the directory for rotating diagnostic logs."""
    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def get_asset_path(filename: str) -> Path | None:
    """Locate a bundled asset both in source checkout and PyInstaller frozen mode."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent.parent / "assets" / filename)
    for path in candidates:
        if path.exists():
            return path
    return None
