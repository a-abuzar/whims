"""Monochrome black-and-white liquid-glass design tokens for Whims."""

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
    accent_text: str
    glass_tint: str
    chip_bg: str
    chip_hover: str


THEMES: dict[str, ThemePalette] = {
    "dark": ThemePalette(
        name="dark",
        label="Dark Glass",
        is_dark=True,
        bg="#0A0A0B",
        sidebar="#0E0E10",
        surface="#141416",
        surface_alt="#1B1B1E",
        surface_hover="#242428",
        border="#242428",
        border_strong="#36363C",
        text="#F5F5F7",
        text_muted="#B4B4BC",
        text_subtle="#71717A",
        accent="#F5F5F7",
        accent_hover="#DFDFE4",
        accent_text="#0A0A0B",
        glass_tint="#101012",
        chip_bg="#1E1E22",
        chip_hover="#2C2C32",
    ),
    "light": ThemePalette(
        name="light",
        label="Light Glass",
        is_dark=False,
        bg="#F4F4F6",
        sidebar="#ECECEF",
        surface="#FFFFFF",
        surface_alt="#F6F6F8",
        surface_hover="#ECECF0",
        border="#E4E4E8",
        border_strong="#CFCFD6",
        text="#111113",
        text_muted="#4B4B52",
        text_subtle="#7A7A84",
        accent="#111113",
        accent_hover="#2A2A2E",
        accent_text="#FFFFFF",
        glass_tint="#F7F7F9",
        chip_bg="#EFEFF2",
        chip_hover="#E2E2E7",
    ),
}

# Map legacy v2.0 theme keys cleanly to monochrome Dark/Light
_LEGACY_MAP = {
    "obsidian": "dark",
    "midnight": "dark",
    "sage": "dark",
    "paper": "light",
}


def normalize_theme(name: str) -> str:
    low = name.strip().lower()
    if low in THEMES:
        return low
    return _LEGACY_MAP.get(low, "dark")


def get_palette(name: str) -> ThemePalette:
    return THEMES[normalize_theme(name)]


def pos_abbrev(pos: str) -> str:
    """Compact typographic abbreviation for part of speech."""
    return {
        "noun": "n.",
        "verb": "v.",
        "adjective": "adj.",
        "adverb": "adv.",
        "pronoun": "pron.",
        "preposition": "prep.",
        "interjection": "interj.",
        "conjunction": "conj.",
    }.get(pos.lower().strip(), "")


FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"
