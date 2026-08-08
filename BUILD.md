# Build Guide

This project is built using Python 3.12+ and `uv` for dependency management.

## Prerequisites
- Windows 10/11
- Python 3.12+
- `pip install uv`

## Build Steps
1. Open a terminal in the project root directory.
2. Ensure dependencies are installed:
   ```bash
   uv sync
   ```
3. Run the automated build script:
   ```bash
   python build.py
   ```
4. The standalone executable will be created at `dist/WhatItMeans.exe`.

## Technical & Security Notes
- The PyInstaller command uses `--windowed` to ensure no console flashes when launching.
- The build process requires no admin privileges.
- We strictly avoid the use of `eval`, `exec`, and standard Python `pickle` modules within the application code to minimize remote execution surfaces.
