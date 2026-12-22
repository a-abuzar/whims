# Build Guide — Whims v2.0

## Prerequisites
- Windows 10 or Windows 11
- Python 3.14+
- [`uv`](https://github.com/astral-sh/uv)

## Steps
1. Install dependencies (including PyInstaller from the dev group):
   ```bash
   uv sync
   ```
2. *(Optional)* Regenerate brand icons if you edited `src/whims/brand.py`:
   ```bash
   uv run python assets/generate_assets.py
   ```
3. Build the standalone Windows executable:
   ```bash
   uv run python build.py
   ```
4. Find the compiled executable at `dist/Whims.exe`.

## Notes
- Builds use `--windowed` (no flashing console), `--icon assets/whims.ico`, and bundle `assets/` plus `customtkinter` data files.
- `build/` and `dist/` are intentionally gitignored so repository clones stay fast and lightweight.
