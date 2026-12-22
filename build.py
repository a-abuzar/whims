"""PyInstaller build script for Whims Studio standalone Windows executable."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _assert_disk_tcltk() -> None:
    """Abort early if the active Python uses zipfs Tcl/Tk that PyInstaller cannot bundle."""
    probe = (
        "import pathlib, tkinter; "
        "lib = tkinter.Tcl().eval('info library'); "
        "assert not lib.startswith('//zipfs:'), f'Unsupported zipfs Tcl library: {lib}'; "
        "assert pathlib.Path(lib).is_dir(), f'Tcl library directory missing: {lib}'; "
        "print(f'Verified disk Tcl library: {lib}')"
    )
    subprocess.run([sys.executable, "-c", probe], check=True)


def build() -> None:
    root = Path(__file__).resolve().parent
    assets_dir = root / "assets"
    icon_path = assets_dir / "whims.ico"

    if not icon_path.exists():
        subprocess.run([sys.executable, str(assets_dir / "generate_assets.py")], check=True)

    _assert_disk_tcltk()

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "Whims.spec",
    ]

    print("Building Whims.exe with PyInstaller...")
    subprocess.run(command, cwd=root, check=True)
    print(f"Build complete! Executable: {root / 'dist' / 'Whims.exe'}")


if __name__ == "__main__":
    build()
