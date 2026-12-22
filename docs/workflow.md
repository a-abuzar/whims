# Engineering Workflow

## Principles
- Surgical, modular architecture with strict separation between platform (`win_platform`, `clipboard`, `hotkeys`), data (`models`, `storage`, `curated`, `dictionary`, `audio`), and presentation (`theme`, `brand`, `popup`, `studio`).
- Never call Tk/CustomTkinter methods from background threads; always dispatch via `root.after(0, ...)`.
- Security & privacy first: parameterized SQLite queries, HTTPS audio host allowlist, response byte limits, sanitized logs, ignored password-manager apps, and zero `eval`/`exec`/`pickle`.

## Checks Before Commit
```bash
uv run ruff check src tests assets build.py
uv run pytest -v
```

## Release Steps
1. Ensure tests and linter pass cleanly.
2. Regenerate assets if brand geometry changed (`uv run python assets/generate_assets.py`).
3. Build standalone executable (`uv run python build.py`).
4. Verify `dist/Whims.exe` launches, displays the tray icon and Studio, handles `Ctrl + Shift + D`, and exits cleanly.
5. Attach `dist/Whims.exe` to a GitHub Release rather than committing binaries to git.
