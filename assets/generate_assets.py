"""Generate Whims brand PNG/ICO assets from the programmatic logo renderer."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from whims.brand import save_icon_bundle  # noqa: E402


def main() -> None:
    out = ROOT / "assets"
    paths = save_icon_bundle(out)
    for name, path in paths.items():
        print(f"Generated {name}: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
