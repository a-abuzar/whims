"""Programmatic vector-quality brand logo and tray icon generator for Whims."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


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


def _lerp_color(
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _create_gradient_bg(size: int) -> Image.Image:
    """Create a rich diagonal obsidian-indigo-teal gradient canvas."""
    small = max(64, size // 4)
    img = Image.new("RGBA", (small, small))
    px = img.load()
    c_tl = (20, 22, 42)
    c_mid = (36, 30, 74)
    c_br = (17, 46, 72)
    for y in range(small):
        ny = y / (small - 1)
        for x in range(small):
            nx = x / (small - 1)
            t = 0.55 * nx + 0.45 * ny
            base = (
                _lerp_color(c_tl, c_mid, t * 2.0)
                if t < 0.5
                else _lerp_color(c_mid, c_br, (t - 0.5) * 2.0)
            )
            # Soft luminous iris aura near upper center
            dx = nx - 0.52
            dy = ny - 0.24
            dist = math.sqrt(dx * dx + dy * dy)
            glow = max(0.0, 1.0 - dist / 0.58) ** 2.2
            r = min(255, int(base[0] + 92 * glow))
            g = min(255, int(base[1] + 66 * glow))
            b = min(255, int(base[2] + 158 * glow))

            # Subtle cyan float highlight lower right
            dx2 = nx - 0.78
            dy2 = ny - 0.78
            dist2 = math.sqrt(dx2 * dx2 + dy2 * dy2)
            glow2 = max(0.0, 1.0 - dist2 / 0.52) ** 2.5
            r = min(255, int(r + 20 * glow2))
            g = min(255, int(g + 92 * glow2))
            b = min(255, int(b + 110 * glow2))
            px[x, y] = (r, g, b, 255)
    return img.resize((size, size), Image.Resampling.BICUBIC)


def _create_mark_gradient(size: int) -> Image.Image:
    """Create a luminous lavender -> iris -> cyan horizontal gradient."""
    small = max(64, size // 4)
    img = Image.new("RGBA", (small, small))
    px = img.load()
    c_left = (255, 255, 255)
    c_mid = (196, 181, 253)  # soft lavender-iris
    c_right = (103, 232, 249)  # luminous sky-cyan
    for y in range(small):
        ny = y / (small - 1)
        for x in range(small):
            nx = x / (small - 1)
            t = 0.75 * nx + 0.25 * ny
            col = (
                _lerp_color(c_left, c_mid, t * 2.0)
                if t < 0.5
                else _lerp_color(c_mid, c_right, (t - 0.5) * 2.0)
            )
            px[x, y] = (*col, 255)
    return img.resize((size, size), Image.Resampling.BICUBIC)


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


def _draw_four_point_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    color: tuple[int, int, int, int],
) -> None:
    """Draw a smooth concave 4-point sparkle star."""
    pts: list[tuple[float, float]] = []
    tips = [
        (cx, cy - outer_r),
        (cx + outer_r, cy),
        (cx, cy + outer_r),
        (cx - outer_r, cy),
    ]
    c_dist = inner_r * 0.42
    controls = [
        (cx + c_dist, cy - c_dist),
        (cx + c_dist, cy + c_dist),
        (cx - c_dist, cy + c_dist),
        (cx - c_dist, cy - c_dist),
    ]
    for i in range(4):
        p0 = tips[i]
        ctrl = controls[i]
        p2 = tips[(i + 1) % 4]
        steps = 16
        for s in range(steps):
            t = s / steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * ctrl[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * ctrl[1] + t * t * p2[1]
            pts.append((x, y))
    draw.polygon(pts, fill=color)


def _w_glyph_paths(canvas: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]], tuple[float, float, float]]:
    """Build the sculpted open-book / flowing-ribbon 'W' glyph in normalized space."""
    s = canvas / 100.0
    left_wing = (
        _cubic_bezier((19.5 * s, 31.5 * s), (23 * s, 47 * s), (28.5 * s, 73 * s), (36 * s, 73.5 * s), 48)
        + _cubic_bezier((36 * s, 73.5 * s), (42.5 * s, 74 * s), (45.2 * s, 53 * s), (50 * s, 44.5 * s), 36)
    )
    right_wing = (
        _cubic_bezier((50 * s, 44.5 * s), (54.8 * s, 53 * s), (57.5 * s, 74 * s), (64 * s, 73.5 * s), 36)
        + _cubic_bezier((64 * s, 73.5 * s), (71.5 * s, 73 * s), (77 * s, 47 * s), (80.5 * s, 31.5 * s), 48)
    )
    spark = (50 * s, 25.0 * s, 8.2 * s)
    return left_wing, right_wing, spark


def render_app_icon(size: int = 256) -> Image.Image:
    """Render the full-color rounded-squircle Whims app icon with 2x supersampling."""
    ss = min(1024, max(256, size * 2))
    margin = int(ss * 0.04)
    radius = int(ss * 0.245)

    # Smooth rounded squircle mask
    mask = Image.new("L", (ss, ss), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((margin, margin, ss - margin, ss - margin), radius=radius, fill=255)

    # Background gradient clipped to squircle
    bg = _create_gradient_bg(ss)
    icon = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    icon.paste(bg, (0, 0), mask)

    # Delicate inner top-lit rim highlight
    rim = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(rim)
    stroke_w = max(2, int(ss * 0.008))
    rdraw.rounded_rectangle(
        (margin + stroke_w, margin + stroke_w, ss - margin - stroke_w, ss - margin - stroke_w),
        radius=max(1, radius - stroke_w),
        outline=(255, 255, 255, 38),
        width=stroke_w,
    )
    icon = Image.alpha_composite(icon, rim)

    # Sculpted 'W' mask + spark
    left_wing, right_wing, (sx, sy, sr) = _w_glyph_paths(float(ss))
    glyph_w = ss * 0.082
    glyph_rgba = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    grdraw = ImageDraw.Draw(glyph_rgba)
    _draw_thick_polyline(grdraw, left_wing, glyph_w, (255, 255, 255, 255))
    _draw_thick_polyline(grdraw, right_wing, glyph_w, (255, 255, 255, 255))
    _draw_four_point_star(grdraw, sx, sy, sr, sr * 0.42, (255, 255, 255, 255))
    alpha_mask = glyph_rgba.split()[3]

    # Ambient bloom behind the W glyph
    glow_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    glow_color = Image.new("RGBA", (ss, ss), (167, 139, 250, 145))
    glow_layer.paste(glow_color, (0, 0), alpha_mask)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=ss * 0.048))
    icon = Image.alpha_composite(icon, glow_layer)

    # Subtle bottom-offset shadow for floating depth
    shadow_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    shadow_fill = Image.new("RGBA", (ss, ss), (6, 8, 18, 128))
    shadow_layer.paste(shadow_fill, (0, int(ss * 0.022)), alpha_mask)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=ss * 0.022))
    icon = Image.alpha_composite(icon, shadow_layer)

    # Gradient-filled crisp W glyph
    mark_grad = _create_mark_gradient(ss)
    icon.paste(mark_grad, (0, 0), alpha_mask)

    # Re-clip cleanly to squircle edges
    final = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    final.paste(icon, (0, 0), mask)

    if final.size != (size, size):
        final = final.resize((size, size), Image.Resampling.LANCZOS)
    return final


@lru_cache(maxsize=8)
def render_tray_icon(size: int = 64, dark_taskbar: bool = True) -> Image.Image:
    """Render a crisp, high-legibility tray icon (badge for dark or light taskbar)."""
    if size >= 24:
        return render_app_icon(size)
    # Ultra-crisp monochrome fallback for tiny 16px slots if requested directly
    ss = 128
    img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fg = (245, 243, 255, 255) if dark_taskbar else (26, 24, 52, 255)
    left_wing, right_wing, (sx, sy, sr) = _w_glyph_paths(float(ss))
    _draw_thick_polyline(draw, left_wing, ss * 0.125, fg)
    _draw_thick_polyline(draw, right_wing, ss * 0.125, fg)
    _draw_four_point_star(draw, sx, sy, sr * 1.15, sr * 0.4, fg)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_monochrome_mark(
    size: int = 64,
    color: tuple[int, int, int, int] = (245, 243, 255, 255),
) -> Image.Image:
    """Render the bare W+sparkle monogram on a transparent canvas."""
    ss = max(128, size * 4)
    img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    left_wing, right_wing, (sx, sy, sr) = _w_glyph_paths(float(ss))
    _draw_thick_polyline(draw, left_wing, ss * 0.11, color)
    _draw_thick_polyline(draw, right_wing, ss * 0.11, color)
    _draw_four_point_star(draw, sx, sy, sr * 1.08, sr * 0.36, color)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def save_icon_bundle(output_dir: Path) -> dict[str, Path]:
    """Export multi-resolution ICO, PNG marks, and tray icons into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    mark_512 = render_app_icon(512)
    mark_path = output_dir / "whims_mark.png"
    mark_512.save(mark_path, format="PNG")

    ico_path = output_dir / "whims.ico"
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    mark_512.save(ico_path, format="ICO", sizes=ico_sizes)

    tray_dark_path = output_dir / "tray_dark.png"
    render_monochrome_mark(64, (245, 243, 255, 255)).save(tray_dark_path, format="PNG")

    tray_light_path = output_dir / "tray_light.png"
    render_monochrome_mark(64, (24, 24, 48, 255)).save(tray_light_path, format="PNG")

    return {
        "mark": mark_path,
        "ico": ico_path,
        "tray_dark": tray_dark_path,
        "tray_light": tray_light_path,
    }
