<div align="center">

<img src="assets/whims_banner.svg" alt="Whims — Minimal offline-first dictionary for Windows" width="100%" />

<br />

[![Latest Release](https://img.shields.io/github/v/release/a-abuzar/whims?style=flat-square&color=18181B&label=release)](https://github.com/a-abuzar/whims/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/a-abuzar/whims/total?style=flat-square&color=27272A)](https://github.com/a-abuzar/whims/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/a-abuzar/whims/ci.yml?branch=main&style=flat-square&color=27272A&label=CI)](https://github.com/a-abuzar/whims/actions)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20(64--bit)-18181B?style=flat-square&logo=windows&logoColor=white)](https://github.com/a-abuzar/whims/releases/latest)
[![License](https://img.shields.io/github/license/a-abuzar/whims?style=flat-square&color=27272A)](LICENSE)

**A compact, black-and-white liquid-glass dictionary for Windows.**

### [⬇ Download Whims for Windows (v2.1.0)](https://github.com/a-abuzar/whims/releases/latest)
*No Python. No terminal. Just install, highlight any word, and press `Ctrl + Shift + D`.*

[Download](#-download--install) · [What It Does](#-what-it-does) · [Shortcuts](#-shortcuts) · [Privacy](#-privacy) · [For Developers](#-for-developers)

</div>

---

## ⬇ Download & Install

Get the latest release from **[GitHub Releases](https://github.com/a-abuzar/whims/releases/latest)** — no Python, runtime, or admin rights needed:

| Package | Best For | Link |
| :--- | :--- | :--- |
| **`Whims-Setup-v2.1.0.exe`** *(Recommended)* | Per-user Windows installer with Start Menu shortcut, optional Desktop icon, optional launch-at-startup, and clean uninstaller | [Download Installer](https://github.com/a-abuzar/whims/releases/download/v2.1.0/Whims-Setup-v2.1.0.exe) |
| **`Whims-v2.1.0-portable-x64.exe`** | Single-file portable app — place anywhere and double-click | [Download Portable EXE](https://github.com/a-abuzar/whims/releases/download/v2.1.0/Whims-v2.1.0-portable-x64.exe) |
| **`Whims-v2.1.0-windows-x64.zip`** | Portable archive with `Whims.exe`, icon, `README.md`, and `LICENSE` | [Download Portable ZIP](https://github.com/a-abuzar/whims/releases/download/v2.1.0/Whims-v2.1.0-windows-x64.zip) |
| **`SHA256SUMS.txt`** | SHA-256 verification checksums | [View Checksums](https://github.com/a-abuzar/whims/releases/download/v2.1.0/SHA256SUMS.txt) |

> **First launch note:** Because Whims is an unsigned open-source release, Windows SmartScreen may show *"Windows protected your PC."* Click **More info → Run anyway** (and verify hashes with `SHA256SUMS.txt` if desired).

---

## ✨ What It Does

- **Tiny, non-interruptive popup:** Highlight a word anywhere (Chrome, PDF, Word, VS Code) and press **`Ctrl + Shift + D`**. A small monochrome frosted-glass card appears right next to your cursor **without stealing keyboard focus**, shows the word, IPA, and 1–2 crisp definitions, and **fades away automatically after 5 seconds** (hovering pauses the timer; clicking dismisses instantly).
- **Minimal black & white liquid glass:** Windows 11 native Acrylic blur and rounded corners with clean **Dark Glass** and **Light Glass** themes — no cluttered chrome, no rainbow badges, no distracting gradients.
- **Offline-first hybrid dictionary:** Instant lookups from local SQLite cache, built-in curated words, and offline WordNet/Webster. Silently enriches definitions with IPA, pronunciation audio, examples, synonyms, and etymology when online, caching them permanently for offline reuse.
- **Clean companion window (`Ctrl + Shift + W`):** Simple 5-tab app — **Lookup** (search, Word of the Day, full entry, notes), **Saved** (folders + Markdown/CSV/Anki/JSON export), **Review** (SM-2 flashcards), **History**, and **Settings**.
- **Audio pronunciation:** Plays cached pronunciation MP3s or falls back to offline Windows SAPI speech synthesis.
- **Quick Search pill:** Press **`Ctrl + Shift + D`** with nothing selected to open a compact search bar with live autocomplete.

---

## ⌨ Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Shift + D` | Define highlighted word (or open compact Quick Search if nothing is selected) |
| `Ctrl + Shift + W` | Open **Whims** |
| `Space` *(in Review)* | Reveal flashcard definition |
| `Esc` *(in Quick Search)* | Close search pill |

*Shortcuts, auto-dismiss timing, glass blur, opacity, and Dark/Light theme can all be changed in **Settings**.*

---

## 🔒 Privacy

- **100% local data:** saved words, history, notes, and settings stay in `%LOCALAPPDATA%\whims\whims.db`.
- **Zero telemetry:** diagnostic logs never record looked-up words or clipboard contents.
- **Safe clipboard capture:** uses Win32 sequence numbers so images and rich clipboards aren't wiped when nothing is selected, and releases held `Shift`/`Alt` before simulating `Ctrl + C`.
- **Password-manager ignore list:** skips capture in `1password.exe`, `bitwarden.exe`, `keepass.exe`, `keepassxc.exe`, `dashlane.exe`, and `lastpass.exe`.
- **Private Mode:** pause history anytime in Settings.
- **Clean uninstall:** remove cleanly via **Windows Settings → Apps → Whims**.

---

## 🛠 For Developers

<details>
<summary><b>Build from source, run tests, and cut releases</b></summary>

<br />

```bash
git clone https://github.com/a-abuzar/whims.git
cd whims
uv sync
uv run whims            # run from source
uv run pytest -v        # 24 unit tests
uv run ruff check src tests assets build.py launch.py

# Build standalone executable & Windows installer
uv run python assets/generate_assets.py
uv run python build.py
iscc /DAppVersion=2.1.0 installer/whims.iss
```

Pushing a tag (`git tag v2.1.1 && git push origin v2.1.1`) triggers `.github/workflows/release.yml` to build and publish all release packages automatically.

See [docs/BUILD.md](docs/BUILD.md), [docs/INSTALL.md](docs/INSTALL.md), and [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## License

[MIT License](LICENSE) © 2026 [Abuzar A](https://github.com/a-abuzar)
