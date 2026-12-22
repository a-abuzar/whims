"""PyInstaller build script for Whims Studio standalone Windows executable."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def build() -> None:
    root = Path(__file__).resolve().parent
    assets_dir = root / "assets"
    icon_path = assets_dir / "whims.ico"

    # Regenerate brand assets if missing
    if not icon_path.exists():
        subprocess.run([sys.executable, str(assets_dir / "generate_assets.py")], check=True)

    add_data_sep = ";" if sys.platform == "win32" else ":"
    command = [
        "uv",
        "run",
        "python",
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--clean",
        "--name",
        "Whims",
        "--paths",
        "src",
        "--icon",
        str(icon_path),
        "--add-data",
        f"{assets_dir}{add_data_sep}assets",
        "--collect-data",
        "customtkinter",
        "--hidden-import",
        "pystray._win32",
        "src/whims/main.py",
    ]

    print("Building Whims.exe with PyInstaller...")
    subprocess.run(command, cwd=root, check=True)
    print(f"Build complete! Executable: {root / 'dist' / 'Whims.exe'}")


if __name__ == "__main__":
    build()
