"""Safe pronunciation audio playback with local MP3 cache and offline Windows TTS fallback."""

from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

import requests

from .config import ALLOWED_AUDIO_HOSTS, MAX_AUDIO_BYTES, MAX_AUDIO_CACHE_BYTES, get_audio_cache_dir
from .logger import log


def is_safe_audio_url(url: str) -> bool:
    """Allow only HTTPS audio URLs from explicitly trusted dictionary hosts."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_AUDIO_HOSTS:
        return False
    return parsed.path.lower().endswith((".mp3", ".wav", ".ogg"))


class AudioService:
    """Plays cached pronunciation audio or synthesizes speech offline via Windows SAPI."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self.cache_dir = cache_dir or get_audio_cache_dir()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._alias_counter = 0

    def _cache_path_for(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        ext = Path(urlparse(url).path).suffix.lower()
        if ext not in {".mp3", ".wav", ".ogg"}:
            ext = ".mp3"
        return self.cache_dir / f"{digest}{ext}"

    def _prune_cache(self) -> None:
        try:
            files = sorted(
                (p for p in self.cache_dir.iterdir() if p.is_file()),
                key=lambda p: p.stat().st_atime,
            )
            total = sum(p.stat().st_size for p in files)
            for p in files:
                if total <= MAX_AUDIO_CACHE_BYTES:
                    break
                size = p.stat().st_size
                p.unlink(missing_ok=True)
                total -= size
        except OSError as exc:
            log.warning(f"Audio cache prune failed: {exc}")

    def _download_audio(self, url: str) -> Path | None:
        if not is_safe_audio_url(url):
            return None
        dest = self._cache_path_for(url)
        if dest.exists() and dest.stat().st_size > 0:
            return dest
        try:
            with requests.get(url, stream=True, timeout=6) as resp:
                resp.raise_for_status()
                buf = bytearray()
                for chunk in resp.iter_content(chunk_size=16384):
                    buf.extend(chunk)
                    if len(buf) > MAX_AUDIO_BYTES:
                        log.warning("Audio download exceeded size cap; aborting.")
                        return None
            if not buf:
                return None
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(buf)
            tmp.replace(dest)
            self._prune_cache()
            return dest
        except (requests.RequestException, OSError) as exc:
            log.info(f"Audio download unavailable: {exc}")
            return None

    def _play_file_windows(self, path: Path) -> bool:
        if sys.platform != "win32":
            return False
        try:
            winmm = ctypes.windll.winmm
            with self._lock:
                self._alias_counter += 1
                alias = f"whims_audio_{self._alias_counter}"
            # Close any previous alias cleanly, open and play synchronously
            cmd_open = f'open "{path}" type mpegvideo alias {alias}'
            if winmm.mciSendStringW(cmd_open, None, 0, None) != 0:
                return False
            try:
                winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
            finally:
                winmm.mciSendStringW(f"close {alias}", None, 0, None)
            return True
        except (OSError, AttributeError) as exc:
            log.warning(f"MCI audio playback failed: {exc}")
            return False

    def _speak_offline_tts(self, word: str) -> bool:
        if sys.platform != "win32":
            return False
        clean = "".join(ch for ch in word if ch.isalpha() or ch in " -'")[:60].strip()
        if not clean:
            return False
        pwsh = shutil.which("powershell") or shutil.which("pwsh")
        if not pwsh:
            return False
        # Safe: pass word through an environment variable so there is zero shell injection.
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = -1; "
            "$s.Speak($env:WHIMS_SPEAK_WORD)"
        )
        try:
            full_env = {**os.environ, "WHIMS_SPEAK_WORD": clean}
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-Command", script],
                env=full_env,
                timeout=12,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            log.info(f"Offline TTS unavailable: {exc}")
            return False

    def pronounce_async(
        self,
        word: str,
        audio_url: str = "",
        cache_audio: bool = True,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        """Pronounce a word on a daemon thread using cached MP3 or offline TTS."""

        def _worker() -> None:
            played = False
            try:
                if audio_url and cache_audio and is_safe_audio_url(audio_url):
                    path = self._download_audio(audio_url)
                    if path:
                        played = self._play_file_windows(path)
                if not played:
                    self._speak_offline_tts(word)
            finally:
                if on_done:
                    on_done()

        threading.Thread(target=_worker, daemon=True).start()
