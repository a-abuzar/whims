<div align="center">

<img src="assets/whims_banner.svg" alt="Whims — Offline-first dictionary & curated vocabulary studio for Windows" width="100%" />

<br />

[![Version](https://img.shields.io/badge/version-2.0.0-A78BFA?style=flat-square)](https://github.com/a-abuzar/whims)
[![Python](https://img.shields.io/badge/python-3.14%2B-38BDF8?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0EA5E9?style=flat-square&logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Architecture](https://img.shields.io/badge/architecture-offline--first%20hybrid-34D399?style=flat-square)](#hybrid-dictionary-architecture)
[![Lint](https://img.shields.io/badge/lint-ruff-FBBF24?style=flat-square)](pyproject.toml)

**Instant, floaty Acrylic definitions anywhere on Windows — paired with a curated desktop vocabulary studio.**

[Features](#-features) · [Architecture](#-hybrid-dictionary-architecture) · [Quick Start](#-quick-start) · [Whims Studio](#-whims-studio) · [Shortcuts](#-keyboard-shortcuts) · [Build .exe](#-building-the-executable)

</div>

---

## Why Whims?

Most lookup tools force a trade-off: switch to a heavy browser tab and break your flow, or settle for a bare plain-text tray tooltip with outdated definitions.

**Whims v2.0** bridges both worlds:
- Press **`Ctrl + Shift + D`** over any highlighted word in any Windows app to summon a **floaty, frosted-glass definition card** right at your cursor in milliseconds — offline first.
- Press **`Ctrl + Shift + W`** (or click the tray icon) to open **Whims Studio**, a serene, highly curated desktop companion for discovering words, organizing collections, writing notes, and retaining vocabulary with spaced-repetition flashcards.

---

## ✨ Features

### 🪄 Floaty Quick-Lookup Popup
- **Windows 11 native Acrylic & rounded corners** (`DWMWA_WINDOW_CORNER_PREFERENCE` + `SetWindowCompositionAttribute`) with graceful fallback on Windows 10.
- **Smooth cubic ease-out entrance & fade animations** with drag-to-move header and pin mode.
- **Smart multi-monitor positioning** via Win32 `MonitorFromPoint` + `GetMonitorInfoW` — never clips behind the taskbar or off secondary/negative-coordinate displays.
- **Rich editorial layout**: Georgia serif headword, IPA phonetics, one-click audio pronunciation, color-coded part-of-speech badges, example quotes, clickable synonym chips with `← Back` navigation, and etymology.
- **Spotlight quick-search mode**: press `Ctrl + Shift + D` with nothing selected to open a floating command bar with live autocomplete.
- **Optional auto-dismiss progress bar** that automatically pauses on hover or when pinned.

### 📚 Whims Studio (6 Curated Views)
| View | Purpose |
| :--- | :--- |
| **Discover** | Daily **Word of the Day** hero card, instant command search, streak & stats row, 6 curated editorial shelves (*Rare & Poetic*, *Precision Writing*, *Tech & Systems*, *Philosophy & Thought*, *Everyday Eloquence*, *Rhetoric & Debate*), and recent lookups. |
| **Dictionary** | Full editorial reader with Back/Forward history, grouped multi-POS senses, clickable synonyms & antonyms, origin/etymology, personal note editor, collection assignment, web refresh, and one-click **Copy as Markdown**. |
| **Vault** | Saved words organized across custom color-coded collections (*Favorites*, *Reading*, *Writing*, and your own), filter/sort controls, mastery tracking, and export to **Markdown**, **CSV**, **Anki TSV**, or **JSON backup**. |
| **Review** | Distraction-free **SM-2 lite spaced-repetition flashcards** (`Space` to reveal; *Again / Hard / Good / Easy* scheduling). Includes a curated starter deck so you can practice immediately. |
| **History** | Local-only lookup timeline grouped by *Today / Yesterday / Earlier* with lookup counts, source app tags, search, and one-click delete/clear with confirmation. |
| **Settings** | Live theme switching (**Obsidian Glass**, **Midnight Iris**, **Paper Light**, **Botanical Sage**), backdrop style, opacity, font scale, auto-dismiss timer, customizable global hotkeys, WordNet repair, ignored apps list, and Windows startup toggle. |

### 🔊 Pronunciation Audio (Online + Offline)
- Fetches high-quality pronunciations from trusted HTTPS hosts (allowlisted & capped at 2 MB) and caches them locally (64 MB LRU cap).
- Automatically falls back to **Windows SAPI offline TTS** (`System.Speech`) when offline or when no MP3 is available — every word speaks cleanly.

---

## 🧠 Hybrid Dictionary Architecture

Whims returns definitions immediately from local data and enriches them silently in the background when online, caching enriched entries permanently in SQLite.

```mermaid
flowchart LR
    A["Highlight word<br/>(Ctrl + Shift + D)"] --> B["Safe clipboard capture<br/>(sequence check + modifier release)"]
    B --> C["Normalize & lemmatize<br/>(UK↔US, phrases, possessives)"]
    C --> D{"Local Lookup<br/>(&lt;15 ms)"}
    D -->|1. Hit| E["SQLite Enriched Cache"]
    D -->|2. Hit| F["Curated Lexicon (59 words)"]
    D -->|3. Hit| G["Offline WordNet + Webster"]
    E --> H["Floaty Acrylic Popup"]
    F --> H
    G --> H
    G -. "Async if online enabled" .-> I["Free Dictionary API + Datamuse"]
    I -. "Merge, cache in SQLite &amp;<br/>upgrade open card live" .-> H
```

- **Curated offline lexicon**: instant cold-start definitions with IPA, etymology, examples, synonyms, and antonyms on launch zero — even before WordNet finishes downloading.
- **WordNet morphological engine**: handles inflections (*running → run*, *serendipities → serendipity*), UK ↔ US spelling variants (*colour → color*), hyphenated phrases, and possessives.
- **Typo recovery**: local `difflib` fuzzy matching (plus Datamuse when online) renders clickable *"Did you mean?"* chips.

---

## 🔒 Privacy & Safety Guarantees

Whims is built with strict local-first guardrails:
- **Zero telemetry, zero cloud sync**: history, notes, vault, and settings live solely in `%LOCALAPPDATA%\whims\whims.db`.
- **Sanitized logging**: diagnostic logs strictly exclude looked-up words and clipboard contents.
- **Non-clobbering clipboard capture**: uses Win32 `GetClipboardSequenceNumber()` so images, files, and rich text are never wiped when nothing is selected; releases held `Shift`/`Alt` before simulating `Ctrl + C` so browsers never accidentally trigger DevTools.
- **Password-manager ignore list**: skips lookup capture automatically in `1password.exe`, `bitwarden.exe`, `keepass.exe`, `keepassxc.exe`, `dashlane.exe`, and `lastpass.exe` (customizable in Settings).
- **Private Mode**: pause local history recording anytime from the tray menu or sidebar.
- **Safe networking**: strict HTTPS audio host allowlist, response size caps, atomic writes, parameterized SQLite queries, and zero `eval` / `exec` / `pickle`.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Shift + D` | Define highlighted word at cursor — or open floating Quick Search if nothing is selected |
| `Ctrl + Shift + W` | Open or focus **Whims Studio** |
| `Space` *(in Review)* | Reveal flashcard definition |
| `Esc` *(in Popup)* | Dismiss quick-lookup card |

*Both global hotkeys can be customized live in **Settings → Global Shortcuts**.*

---

## 🚀 Quick Start

### Prerequisites
- Windows 10 or Windows 11
- Python **3.14+**
- [`uv`](https://github.com/astral-sh/uv) package manager

### Run from Source
```bash
git clone https://github.com/a-abuzar/whims.git
cd whims
uv sync
uv run whims
```

To launch minimized directly into the system tray:
```bash
uv run whims --minimized
```

### Brand Assets
Regenerate the multi-resolution Windows icon (`assets/whims.ico`), PNG logo mark, and monochrome tray icons at any time:
```bash
uv run python assets/generate_assets.py
```

---

## 📦 Building the Executable

Build a standalone, windowed `dist/Whims.exe` bundled with the new icon, brand assets, and CustomTkinter data files:

```bash
uv sync
uv run python build.py
```

See [docs/BUILD.md](docs/BUILD.md) and [docs/INSTALL.md](docs/INSTALL.md) for installation, startup configuration, and clean uninstallation instructions.

---

## 🛠️ Project Structure

```text
whims/
├── assets/
│   ├── generate_assets.py   # Generates PNG/ICO brand assets from brand.py
│   ├── whims_banner.svg     # README hero banner
│   ├── whims_logo.svg       # Vector app icon
│   ├── whims_mark.png       # 512×512 app icon mark
│   ├── whims.ico            # Multi-size Windows icon (16–256px)
│   ├── tray_dark.png        # High-contrast tray glyph (dark taskbar)
│   └── tray_light.png       # High-contrast tray glyph (light taskbar)
├── docs/                    # Product, tech stack, workflow, build & install guides
├── src/whims/
│   ├── main.py              # Single-instance app coordinator & system tray
│   ├── studio.py            # Whims Studio 6-view desktop companion
│   ├── popup.py             # Floaty Acrylic quick-lookup card & Spotlight search
│   ├── theme.py             # 4 curated palettes & semantic POS tokens
│   ├── brand.py             # Supersampled vector-quality logo renderer
│   ├── dictionary.py        # Hybrid offline-first dictionary & enrichment engine
│   ├── curated.py           # 59 curated words, 6 shelves & Word of the Day
│   ├── storage.py           # Thread-safe SQLite store (WAL, SM-2, exports)
│   ├── models.py            # Typed dataclasses & settings clamping
│   ├── audio.py             # Cached MP3 playback & Windows SAPI TTS fallback
│   ├── win_platform.py      # Win64 DWM glass, multi-monitor geometry & mutex
│   ├── clipboard.py         # Non-clobbering clipboard capture
│   ├── hotkeys.py           # Multi-hotkey manager with live re-binding
│   ├── startup.py           # HKCU Run registry startup manager
│   ├── config.py            # Paths, limits & trusted audio host allowlist
│   └── logger.py            # Sanitized rotating file logger
├── tests/                   # 24 unit tests covering core, storage, UI logic & safety
├── build.py                 # PyInstaller standalone .exe builder
├── Whims.spec               # PyInstaller spec
└── pyproject.toml           # Metadata, dependencies, pytest & ruff config
```

---

## 🧪 Development & Testing

```bash
# Run linting
uv run ruff check src tests assets build.py

# Run full test suite
uv run pytest -v
```

---

## License

Built by [Abuzar A](https://github.com/a-abuzar). Feel free to open an issue or pull request for ideas, word shelves, or platform improvements.
