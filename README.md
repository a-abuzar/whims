# Whims (What It Means)

Whims is a Python application that acts as a quick-access dictionary. It allows users to quickly look up the meanings of words using a hotkey combination, featuring a system tray icon, clipboard monitoring, and a modern GUI built with CustomTkinter.

## Project Structure

```
whims/
├── docs/                 # Documentation (product, tech stack, workflows)
├── src/
│   └── whims/            # Main application source code
│       ├── main.py       # Application entry point
│       ├── config.py     # Application configuration
│       ├── dictionary.py # Dictionary API integration
│       ├── popup.py      # CustomTkinter GUI popup
│       ├── hotkeys.py    # Global hotkey listener
│       └── ...
├── tests/                # Unit tests
├── dist/                 # Compiled executable output directory
├── pyproject.toml        # Project metadata and dependencies
└── build.py              # Script to build the executable using PyInstaller
```

## Setup Instructions

This project uses `uv` for dependency management.

1. **Install uv**: If you haven't already, install [uv](https://github.com/astral-sh/uv).
2. **Install dependencies**:
   ```bash
   uv sync
   ```
3. **Run the application**:
   ```bash
   uv run whims
   ```
   *(Or run it directly from the source: `uv run python src/whims/main.py`)*

## How to Build the Executable (.exe)

To build a standalone Windows executable, we use PyInstaller via the provided `build.py` script.

1. Ensure all dependencies (including `pyinstaller` from the `dev` group) are installed:
   ```bash
   uv sync
   ```
2. Run the build script:
   ```bash
   uv run python build.py
   ```
3. Once the build completes, the executable will be available in the **`dist/`** directory. You can run `dist/Whims.exe` without needing a Python environment.

## Tests

To run the unit tests, use `pytest`:

```bash
uv run pytest
```
