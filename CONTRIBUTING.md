# Contributing to Whims

Thanks for helping make Whims faster, prettier, and more useful!

## Reporting Issues or Requesting Features
- Use the **Bug Report** or **Feature Request** templates on [GitHub Issues](https://github.com/a-abuzar/whims/issues).
- For regular users, download pre-built installers from [GitHub Releases](https://github.com/a-abuzar/whims/releases) — no Python setup needed.

## Developer Setup
```bash
git clone https://github.com/a-abuzar/whims.git
cd whims
uv sync
uv run whims
```

## Checks Before Opening a PR
```bash
uv run ruff check src tests assets build.py launch.py
uv run pytest -v
```

## Releases
Releases are automated via GitHub Actions (`.github/workflows/release.yml`). Pushing a version tag (e.g. `git tag v2.0.1 && git push origin v2.0.1`) builds and publishes:
- `Whims-Setup-vX.Y.Z.exe` (Windows Installer via Inno Setup)
- `Whims-vX.Y.Z-portable-x64.exe` (standalone portable executable)
- `Whims-vX.Y.Z-windows-x64.zip` (portable ZIP archive)
- `SHA256SUMS.txt`
