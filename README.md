<div align="center">

<img src="assets/whims_banner.svg" alt="Whims — Offline-first dictionary & curated vocabulary studio for Windows" width="100%" />

<br />

[![Latest Release](https://img.shields.io/github/v/release/a-abuzar/whims?style=flat-square&color=A78BFA&label=release)](https://github.com/a-abuzar/whims/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/a-abuzar/whims/total?style=flat-square&color=38BDF8)](https://github.com/a-abuzar/whims/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/a-abuzar/whims/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/a-abuzar/whims/actions)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20(64--bit)-0EA5E9?style=flat-square&logo=windows&logoColor=white)](https://github.com/a-abuzar/whims/releases/latest)
[![License](https://img.shields.io/github/license/a-abuzar/whims?style=flat-square&color=34D399)](LICENSE)

**Instant, floaty Acrylic definitions anywhere on Windows — paired with a curated desktop vocabulary studio.**

### [⬇ Download Whims Installer for Windows](https://github.com/a-abuzar/whims/releases/latest)
*No Python. No terminal. Just download, install, and press `Ctrl + Shift + D`.*

[Download](#-download--install) · [Features](#-features) · [Whims Studio](#-whims-studio) · [Shortcuts](#-keyboard-shortcuts) · [Privacy](#-privacy--safety) · [For Developers](#-for-developers)

</div>

---

## ⬇ Download & Install

Grab the latest release straight from **[GitHub Releases](https://github.com/a-abuzar/whims/releases/latest)** — no Python, runtime, or admin privileges required:

| Package | Best For | Direct Link |
| :--- | :--- | :--- |
| **`Whims-Setup-v2.0.0.exe`** *(Recommended)* | Standard Windows installer with Start Menu shortcut, optional Desktop icon, optional launch-at-startup, and clean uninstaller | [Download Installer](https://github.com/a-abuzar/whims/releases/download/v2.0.0/Whims-Setup-v2.0.0.exe) |
| **`Whims-v2.0.0-portable-x64.exe`** | Single-file portable app — drop anywhere and double-click to run | [Download Portable EXE](https://github.com/a-abuzar/whims/releases/download/v2.0.0/Whims-v2.0.0-portable-x64.exe) |
| **`Whims-v2.0.0-windows-x64.zip`** | Portable archive including `Whims.exe`, icon, `README.md`, and `LICENSE` | [Download Portable ZIP](https://github.com/a-abuzar/whims/releases/download/v2.0.0/Whims-v2.0.0-windows-x64.zip) |
| **`SHA256SUMS.txt`** | Verify file integrity after download | [View Checksums](https://github.com/a-abuzar/whims/releases/download/v2.0.0/SHA256SUMS.txt) |

> **First launch note (Windows SmartScreen):** Because Whims is an independent open-source release without a paid EV code-signing certificate, Windows may show *"Windows protected your PC."* Click **More info → Run anyway** (and verify checksums against `SHA256SUMS.txt` if desired).

### Getting Started in 10 Seconds
1. Run **`Whims-Setup-v2.0.0.exe`** and click through the quick per-user setup (no administrator prompt needed).
2. Whims opens **Whims Studio** and sits quietly in your system tray (bottom-right near the clock).
3. Highlight any word in Chrome, Word, PDF reader, VS Code, or any app and press **`Ctrl + Shift + D`**.
4. *(Optional)* Press **`Ctrl + Shift + D`** with nothing selected to open the floating Quick Search bar.

---

## ✨ Features

### 🪄 Floaty Quick-Lookup Popup
- **Windows 11 native Acrylic & rounded corners** (`DWMWA_WINDOW_CORNER_PREFERENCE` + `SetWindowCompositionAttribute`) with graceful fallback on Windows 10.
- **Smooth eased entrance & fade animations** with draggable header and pin mode.
- **Smart multi-monitor positioning** via Win32 `MonitorFromPoint` + `GetMonitorInfoW` — never clips behind the taskbar or off secondary/negative-coordinate displays.
- **Rich editorial layout**: Georgia serif headword, IPA phonetics, one-click audio pronunciation, color-coded part-of-speech badges, example quotes, clickable synonym chips with `← Back` navigation, and etymology.
- **Spotlight quick-search mode**: press `Ctrl + Shift + D` with nothing selected for an instant floating command bar with live autocomplete.
- **Optional auto-dismiss progress bar** that pauses automatically on hover or when pinned.

### 📚 Whims Studio
| View | What You Can Do |
| :--- | :--- |
| **Discover** | Daily **Word of the Day** hero card, instant command search, streak & stats row, 6 curated editorial shelves (*Rare & Poetic*, *Precision Writing*, *Tech & Systems*, *Philosophy & Thought*, *Everyday Eloquence*, *Rhetoric & Debate*), and recent lookups. |
| **Dictionary** | Full editorial reader with Back/Forward history, grouped multi-POS senses, clickable synonyms & antonyms, origin/etymology, personal note editor, collection picker, web refresh, and **Copy as Markdown**. |
| **Vault** | Saved words across custom color-coded collections (*Favorites*, *Reading*, *Writing*, plus your own), search/filter/sort, mastery tracking, and export to **Markdown**, **CSV**, **Anki TSV**, or **JSON backup**. |
| **Review** | Distraction-free **SM-2 lite spaced-repetition flashcards** (`Space` to reveal; *Again / Hard / Good / Easy* scheduling). Includes a curated starter deck out of the box. |
| **History** | Local-only timeline grouped by *Today / Yesterday / Earlier* with lookup counts, source app tags, search, and one-click delete/clear with confirmation. |
| **Settings** | Live theme switching (**Obsidian Glass**, **Midnight Iris**, **Paper Light**, **Botanical Sage**), backdrop style, opacity, font scale, auto-dismiss timer, customizable global hotkeys, WordNet repair, ignored apps list, and Windows startup toggle. |

### 🔊 Pronunciation Audio (Online + Offline)
- Caches high-quality pronunciation MP3s from trusted HTTPS hosts (64 MB LRU cap).
- Automatically falls back to **Windows SAPI offline TTS** when offline or when no MP3 is available.

---

## 🧠 Hybrid Dictionary Architecture

Whims returns definitions instantaneously from local data and enriches them silently in the background when online, caching enriched entries permanently in SQLite.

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

- Instant cold-start definitions on launch zero via the built-in curated lexicon.
- WordNet morphological engine handles inflections, UK ↔ US spelling variants, hyphenated phrases, and possessives.
- Fuzzy typo recovery suggests clickable *"Did you mean?"* alternatives.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Shift + D` | Define highlighted word at cursor — or open floating Quick Search if nothing is selected |
| `Ctrl + Shift + W` | Open or focus **Whims Studio** |
| `Space` *(in Review)* | Reveal flashcard definition |
| `Esc` *(in Popup)* | Dismiss quick-lookup card |

*Customize both global shortcuts live in **Settings → Global Shortcuts**.*

---

## 🔒 Privacy & Safety

- **100% local user data**: history, notes, vault, and settings live only in `%LOCALAPPDATA%\whims\whims.db`.
- **Zero telemetry & sanitized logs**: diagnostic logs never record looked-up words or clipboard contents.
- **Non-clobbering clipboard capture**: uses Win32 `GetClipboardSequenceNumber()` so images, files, and rich text are preserved when nothing is selected; releases held `Shift`/`Alt` before simulating `Ctrl + C`.
- **Password-manager ignore list**: skips capture automatically in `1password.exe`, `bitwarden.exe`, `keepass.exe`, `keepassxc.exe`, `dashlane.exe`, and `lastpass.exe` (customizable in Settings).
- **Private Mode**: pause history anytime from the tray menu or sidebar.
- **Clean Uninstall**: uninstall via **Windows Settings → Apps → Whims** (automatically removes shortcuts and startup registration).

---

## 🛠️ For Developers

<details>
<summary><b>Build from source, run tests, and publish releases</b></summary>

<br />

### Prerequisites
- Windows 10/11, Python 3.14+, [`uv`](https://github.com/astral-sh/uv), and (optional) [Inno Setup 6](https://jrsoftware.org/isinfo.php)

### Run & Test
```bash
git clone https://github.com/a-abuzar/whims.git
cd whims
uv sync
uv run whims            # launch app
uv run pytest -v        # 24 unit tests
uv run ruff check src tests assets build.py launch.py
```

### Build Executable & Installer
```bash
uv run python assets/generate_assets.py   # regenerate ICO/PNG brand assets
uv run python build.py                    # builds dist/Whims.exe
iscc /DAppVersion=2.0.0 installer/whims.iss
```

### Automated Releases
Push a semantic tag (e.g. `git tag v2.0.1 && git push origin v2.0.1`) to trigger `.github/workflows/release.yml`, which runs tests & lint, compiles `Whims.exe`, builds the Inno Setup installer, creates the portable ZIP, computes `SHA256SUMS.txt`, and publishes the GitHub Release automatically.

See [docs/BUILD.md](docs/BUILD.md), [docs/INSTALL.md](docs/INSTALL.md), and [CONTRIBUTING.md](CONTRIBUTING.md) for details.

</details>

---

## License

Released under the [MIT License](LICENSE) © 2026 [Abuzar A](https://github.com/a-abuzar). Bug reports and feature ideas are welcome on [GitHub Issues](https://github.com/a-abuzar/whims/issues).
