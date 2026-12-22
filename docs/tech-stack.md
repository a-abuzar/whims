# Tech Stack — Whims v2.0

## Runtime & Tooling
- **Python**: 3.14+ (typed dataclasses and modern union annotations).
- **uv**: Fast dependency management and packaging (`uv_build`).

## Core Dependencies
- `customtkinter` (`6.0+`): Modern rounded UI framework for **Whims Studio** and the floaty lookup popup.
- `nltk`: Offline WordNet corpus and morphological lemmatization.
- `requests`: Bounded HTTPS enrichment (Free Dictionary API, Datamuse, optional audio cache).
- `pystray` + `Pillow`: System tray icon, dynamic menu, and supersampled logo rendering.
- `keyboard` + `pyperclip`: Global hotkey registration and safe clipboard interaction.
- Built-in `sqlite3`: WAL-mode local database for cache, history, collections, Vault, SM-2 scheduling, and settings.
- Windows `ctypes` (`dwmapi`, `user32`, `kernel32`, `winmm`): Per-Monitor V2 DPI, Acrylic/Mica chrome, rounded corners, multi-monitor work-area clamping, clipboard sequence detection, single-instance mutex, and MP3/SAPI audio.

## Quality & Packaging
- `pytest`: Automated unit tests covering dictionary, storage, clipboard, platform geometry, and audio allowlist.
- `ruff`: Linting and import hygiene (`E`, `F`, `I`, `UP`, `B`, `SIM`).
- `pyinstaller`: Standalone windowed `dist/Whims.exe` with bundled icon and assets.
