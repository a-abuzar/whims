"""Design tokens and curated color palettes for Whims popup and Studio UI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: str
    label: str
    is_dark: bool
    bg: str
    sidebar: str
    surface: str
    surface_alt: str
    surface_hover: str
    border: str
    border_strong: str
    text: str
    text_muted: str
    text_subtle: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_secondary: str
    success: str
    success_soft: str
    warning: str
    danger: str
    danger_soft: str
    glass_tint: str
    chip_bg: str
    chip_hover: str


THEMES: dict[str, ThemePalette] = {
    "obsidian": ThemePalette(
        name="obsidian",
        label="Obsidian Glass",
        is_dark=True,
        bg="#0D0F18",
        sidebar="#0A0C14",
        surface="#151826",
        surface_alt="#1B1F30",
        surface_hover="#23283E",
        border="#272C42",
        border_strong="#3B4263",
        text="#F3F5FC",
        text_muted="#B4BCD4",
        text_subtle="#7C85A3",
        accent="#A78BFA",
        accent_hover="#906EF7",
        accent_soft="#261F42",
        accent_secondary="#67E8F9",
        success="#34D399",
        success_soft="#12302A",
        warning="#FBBF24",
        danger="#FB7185",
        danger_soft="#381A24",
        glass_tint="#121422",
        chip_bg="#1F2438",
        chip_hover="#2C334E",
    ),
    "midnight": ThemePalette(
        name="midnight",
        label="Midnight Iris",
        is_dark=True,
        bg="#0A0F1F",
        sidebar="#070B17",
        surface="#121A31",
        surface_alt="#18223F",
        surface_hover="#202D52",
        border="#23325A",
        border_strong="#364A80",
        text="#F1F5FF",
        text_muted="#B2C0E3",
        text_subtle="#7384B0",
        accent="#818CF8",
        accent_hover="#6774F4",
        accent_soft="#1D234D",
        accent_secondary="#38BDF8",
        success="#2DD4BF",
        success_soft="#102F2E",
        warning="#FCD34D",
        danger="#F87171",
        danger_soft="#371B22",
        glass_tint="#0E1529",
        chip_bg="#1B2746",
        chip_hover="#26365E",
    ),
    "paper": ThemePalette(
        name="paper",
        label="Paper Light",
        is_dark=False,
        bg="#F5F2EC",
        sidebar="#ECE7DE",
        surface="#FFFFFF",
        surface_alt="#F8F5F0",
        surface_hover="#EFEAE1",
        border="#E2DBD0",
        border_strong="#C9BFAF",
        text="#1C1B19",
        text_muted="#4F4B45",
        text_subtle="#7D766D",
        accent="#5B4CE2",
        accent_hover="#4A3BD1",
        accent_soft="#ECE9FD",
        accent_secondary="#0E7490",
        success="#059669",
        success_soft="#E4F6EF",
        warning="#B45309",
        danger="#DC2626",
        danger_soft="#FDECEC",
        glass_tint="#F7F4EE",
        chip_bg="#F1ECE3",
        chip_hover="#E5DDD0",
    ),
    "sage": ThemePalette(
        name="sage",
        label="Botanical Sage",
        is_dark=True,
        bg="#0D1412",
        sidebar="#090E0D",
        surface="#141F1C",
        surface_alt="#1A2824",
        surface_hover="#22342F",
        border="#243832",
        border_strong="#36534A",
        text="#EFF7F4",
        text_muted="#AEC6BE",
        text_subtle="#728E85",
        accent="#34D399",
        accent_hover="#10B981",
        accent_soft="#123026",
        accent_secondary="#E8C98A",
        success="#4ADE80",
        success_soft="#14331F",
        warning="#FBBF24",
        danger="#FB7185",
        danger_soft="#381A24",
        glass_tint="#101A17",
        chip_bg="#1D2D28",
        chip_hover="#293E37",
    ),
}


def get_palette(name: str) -> ThemePalette:
    return THEMES.get(name, THEMES["obsidian"])


def pos_badge_colors(pos: str, palette: ThemePalette) -> tuple[str, str]:
    """Return (bg_hex, fg_hex) for a part-of-speech pill."""
    p = pos.lower().strip()
    if palette.is_dark:
        mapping = {
            "noun": ("#241F44", "#C4B5FD"),
            "verb": ("#102E2C", "#5EEAD4"),
            "adjective": ("#332712", "#FCD34D"),
            "adverb": ("#361B29", "#FDA4AF"),
            "pronoun": ("#172740", "#93C5FD"),
            "preposition": ("#1C2636", "#CBD5E1"),
            "interjection": ("#321E36", "#F0ABFC"),
        }
        return mapping.get(p, (palette.chip_bg, palette.text_muted))
    mapping_light = {
        "noun": ("#ECE9FD", "#4C37C9"),
        "verb": ("#E0F5F2", "#0F766E"),
        "adjective": ("#FEF3DA", "#9A5B06"),
        "adverb": ("#FCE8EE", "#B42352"),
        "pronoun": ("#E6F0FD", "#1D4ED8"),
        "preposition": ("#ECEEF2", "#475569"),
        "interjection": ("#F6E8FB", "#86198F"),
    }
    return mapping_light.get(p, (palette.chip_bg, palette.text_muted))


FONT_DISPLAY = "Georgia"
FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"
