"""Monochrome black-and-white logo and tray icon renderer for Whims."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 48,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _draw_thick_polyline(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    width: float,
    color: tuple[int, int, int, int],
) -> None:
    r = width / 2.0
    if len(pts) >= 2:
        draw.line(pts, fill=color, width=max(1, int(round(width))), joint="curve")
    for x, y in pts:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _w_glyph_paths(canvas: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Minimal geometric 'W' monogram strokes in normalized canvas space."""
    s = canvas / 100.0
    left = _cubic_bezier((20 * s, 30 * s), (24 * s, 50 * s), (29 * s, 72 * s), (35.5 * s, 72 * s), 44) + _cubic_bezier(
        (35.5 * s, 72 * s), (41.5 * s, 72 * s), (45 * s, 50 * s), (50 * s, 40 * s), 36
    )
    right = _cubic_bezier((50 * s, 40 * s), (55 * s, 50 * s), (58.5 * s, 72 * s), (64.5 * s, 72 * s), 36) + _cubic_bezier(
        (64.5 * s, 72 * s), (71 * s, 72 * s), (76 * s, 50 * s), (80 * s, 30 * s), 44
    )
    return left, right


def render_app_icon(size: int = 256) -> Image.Image:
    """Render a minimal monochrome black-and-white glass squircle Whims icon."""
    ss = min(1024, max(256, size * 2))
    margin = int(ss * 0.04)
    radius = int(ss * 0.24)

    icon = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)

    # Clean flat matte obsidian rounded square with hairline frosted border
    draw.rounded_rectangle(
        (margin, margin, ss - margin, ss - margin),
        radius=radius,
        fill=(15, 15, 17, 255),
        outline=(255, 255, 255, 42),
        width=max(2, int(ss * 0.012)),
    )

    # Pure crisp white W monogram — zero gradients, zero sparkles
    left, right = _w_glyph_paths(float(ss))
    stroke_w = ss * 0.095
    fg = (248, 248, 250, 255)
    _draw_thick_polyline(draw, left, stroke_w, fg)
    _draw_thick_polyline(draw, right, stroke_w, fg)

    if icon.size != (size, size):
        icon = icon.resize((size, size), Image.Resampling.LANCZOS)
    return icon


@lru_cache(maxsize=8)
def render_tray_icon(size: int = 64, dark_taskbar: bool = True) -> Image.Image:
    """Render a crisp monochrome W tray icon matched to the Windows taskbar theme."""
    fg = (248, 248, 250, 255) if dark_taskbar else (18, 18, 20, 255)
    return render_monochrome_mark(size=size, color=fg)


def render_monochrome_mark(
    size: int = 64,
    color: tuple[int, int, int, int] = (248, 248, 250, 255),
) -> Image.Image:
    """Render the bare geometric W monogram on a transparent canvas."""
    ss = max(128, size * 4)
    img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    left, right = _w_glyph_paths(float(ss))
    _draw_thick_polyline(draw, left, ss * 0.12, color)
    _draw_thick_polyline(draw, right, ss * 0.12, color)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def save_icon_bundle(output_dir: Path) -> dict[str, Path]:
    """Export multi-resolution ICO, PNG mark, and tray icons into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    mark_512 = render_app_icon(512)
    mark_path = output_dir / "whims_mark.png"
    mark_512.save(mark_path, format="PNG")

    ico_path = output_dir / "whims.ico"
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    mark_512.save(ico_path, format="ICO", sizes=ico_sizes)

    tray_dark_path = output_dir / "tray_dark.png"
    render_monochrome_mark(64, (248, 248, 250, 255)).save(tray_dark_path, format="PNG")

    tray_light_path = output_dir / "tray_light.png"
    render_monochrome_mark(64, (18, 18, 20, 255)).save(tray_light_path, format="PNG")

    return {
        "mark": mark_path,
        "ico": ico_path,
        "tray_dark": tray_dark_path,
        "tray_light": tray_light_path,
    }
