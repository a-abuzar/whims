# Installation Guide — Whims v2.0

## Option 1: Standalone Executable (`Whims.exe`)
1. Download `Whims.exe` from GitHub Releases (or build it via [BUILD.md](BUILD.md)).
2. Move it to a permanent location such as `%LOCALAPPDATA%\Programs\Whims\`.
3. Double-click `Whims.exe` — **Whims Studio** opens and the **W** icon appears in your system tray.
4. *(Optional)* Toggle **Run on Startup** in the tray menu or **Settings → System & About** to launch minimized automatically on Windows sign-in.

## Option 2: Run from Source with `uv`
```bash
uv sync
uv run whims
```

## Uninstallation
1. Right-click the Whims tray icon and click **Exit Whims**.
2. Disable **Run on Startup** (or remove the `Whims` value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` and any legacy `whims.url` in `shell:startup`).
3. Delete `Whims.exe`.
4. Delete local data (database, cached audio, WordNet corpus, and logs) at `%LOCALAPPDATA%\whims\`.
