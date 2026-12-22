"""Whims Studio — the curated companion desktop app for discovery, reading, vault, and review."""

from __future__ import annotations

import contextlib
import os
import threading
import tkinter as tk
from collections.abc import Callable
from datetime import date, datetime
from tkinter import filedialog
from typing import Any

import customtkinter as ctk

from . import __version__
from .audio import AudioService
from .brand import render_app_icon
from .config import get_app_data_dir, get_asset_path
from .curated import CURATED_LIST, SHELVES, get_shelf_entries, get_word_of_the_day
from .dictionary import DictionaryService
from .hotkeys import format_hotkey_display, is_valid_hotkey, normalize_hotkey
from .models import AppSettings, HistoryItem, SavedWord, WordEntry
from .storage import WhimsStore
from .theme import (
    FONT_DISPLAY,
    FONT_MONO,
    FONT_UI,
    THEMES,
    ThemePalette,
    get_palette,
    pos_badge_colors,
)
from .win_platform import apply_window_chrome, get_monitor_work_area

STUDIO_W = 1120
STUDIO_H = 740


class WhimsStudio:
    """Full curated desktop companion window for Whims."""

    def __init__(
        self,
        *,
        root: ctk.CTk,
        store: WhimsStore,
        dictionary: DictionaryService,
        audio: AudioService,
        settings_provider: Callable[[], AppSettings],
        on_settings_changed: Callable[[AppSettings], tuple[bool, str]],
        on_toggle_startup: Callable[[bool], bool],
        is_in_startup: Callable[[], bool],
        on_quick_popup: Callable[[str], None],
    ) -> None:
        self.root = root
        self.store = store
        self.dictionary = dictionary
        self.audio = audio
        self._settings_provider = settings_provider
        self._on_settings_changed = on_settings_changed
        self._on_toggle_startup = on_toggle_startup
        self._is_in_startup = is_in_startup
        self._on_quick_popup = on_quick_popup

        self.window: ctk.CTkToplevel | None = None
        self._content: ctk.CTkFrame | None = None
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._active_tab = "discover"
        self._selected_shelf = SHELVES[0]["id"]

        # Dictionary reader state
        self._current_entry: WordEntry | None = None
        self._reader_back: list[WordEntry] = []
        self._reader_fwd: list[WordEntry] = []
        self._reader_syncing = False

        # Vault filter state
        self._vault_collection_id: int | None = None
        self._vault_mastered_only = False
        self._vault_query = ""
        self._vault_sort = "recent"

        # History filter state
        self._history_query = ""
        self._history_confirm_clear = False

        # Review session state
        self._review_deck: list[SavedWord] = []
        self._review_is_starter = False
        self._review_idx = 0
        self._review_revealed = False
        self._review_done_count = 0

        # Reusable images
        self._logo_img: ctk.CTkImage | None = None
        self._hero_logo_img: ctk.CTkImage | None = None
        self._toast_label: ctk.CTkLabel | None = None
        self._toast_job: str | None = None

    def _pal(self) -> ThemePalette:
        return get_palette(self._settings_provider().theme)

    def _ensure_images(self) -> None:
        if self._logo_img is None:
            icon = render_app_icon(96)
            self._logo_img = ctk.CTkImage(light_image=icon, dark_image=icon, size=(38, 38))
            self._hero_logo_img = ctk.CTkImage(light_image=icon, dark_image=icon, size=(56, 56))

    # ------------------------------------------------------------------
    # Public lifecycle
    # ------------------------------------------------------------------
    def show(self, *, tab: str | None = None, word: str | None = None) -> None:
        if tab:
            self._active_tab = tab
        if word:
            self._active_tab = "dictionary"
            self._load_word_in_reader(word, push_history=True, render=False)

        if self.window is None or not self._window_alive():
            self._build_window()
        else:
            self._refresh_sidebar_badges()
            self._render_active_tab()
            with contextlib.suppress(tk.TclError):
                self.window.deiconify()
                self.window.lift()
                self.window.focus_force()

    def _window_alive(self) -> bool:
        try:
            return self.window is not None and bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def hide(self) -> None:
        if self._window_alive():
            with contextlib.suppress(tk.TclError):
                self.window.withdraw()

    def destroy(self) -> None:
        if self._toast_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._toast_job)
            self._toast_job = None
        if self.window is not None:
            with contextlib.suppress(tk.TclError):
                self.window.destroy()
            self.window = None

    def notify_entry_enriched(self, entry: WordEntry) -> None:
        if (
            self._window_alive()
            and self._active_tab == "dictionary"
            and self._current_entry
            and self._current_entry.word.lower() == entry.word.lower()
        ):
            self._current_entry = entry
            self._reader_syncing = False
            self._render_active_tab()

    # ------------------------------------------------------------------
    # Window shell & sidebar
    # ------------------------------------------------------------------
    def _build_window(self) -> None:
        pal = self._pal()
        ctk.set_appearance_mode("dark" if pal.is_dark else "light")
        self._ensure_images()

        win = ctk.CTkToplevel(self.root)
        win.title("Whims Studio")
        win.minsize(900, 600)
        win.configure(fg_color=pal.bg)
        win.protocol("WM_DELETE_WINDOW", self.hide)
        win.bind("<space>", self._on_space_key)

        ico = get_asset_path("whims.ico")
        if ico:
            with contextlib.suppress(tk.TclError):
                win.after(120, lambda: win.iconbitmap(str(ico)) if self._window_alive() else None)

        work = get_monitor_work_area(400, 300, fallback_w=win.winfo_screenwidth(), fallback_h=win.winfo_screenheight())
        w = min(STUDIO_W, max(900, work.width - 80))
        h = min(STUDIO_H, max(600, work.height - 80))
        x = work.left + (work.width - w) // 2
        y = work.top + (work.height - h) // 2
        win.geometry(f"{w}x{h}+{x}+{y}")

        self.window = win
        win.update_idletasks()
        apply_window_chrome(
            win,
            dark=pal.is_dark,
            border_hex=pal.border,
            rounded=True,
            backdrop="mica" if pal.is_dark else "none",
            tint_hex=pal.bg,
        )

        # Layout: Sidebar + Content
        sidebar = ctk.CTkFrame(
            win,
            width=232,
            fg_color=pal.sidebar,
            corner_radius=0,
        )
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # Subtle vertical hairline divider
        ctk.CTkFrame(win, width=1, fg_color=pal.border, corner_radius=0).pack(side="left", fill="y")

        # Brand header
        brand_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_row.pack(fill="x", padx=18, pady=(20, 18))
        ctk.CTkLabel(brand_row, text="", image=self._logo_img).pack(side="left", padx=(0, 10))
        brand_text = ctk.CTkFrame(brand_row, fg_color="transparent")
        brand_text.pack(side="left", fill="x")
        ctk.CTkLabel(
            brand_text,
            text="Whims",
            font=(FONT_UI, 18, "bold"),
            text_color=pal.text,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_text,
            text="LEXICON STUDIO",
            font=(FONT_UI, 9, "bold"),
            text_color=pal.accent,
            anchor="w",
        ).pack(anchor="w")

        # Navigation items
        self._nav_buttons.clear()
        nav_wrap = ctk.CTkFrame(sidebar, fg_color="transparent")
        nav_wrap.pack(fill="x", padx=12, pady=(4, 0))
        nav_specs = [
            ("discover", "✦   Discover"),
            ("dictionary", "⌕   Dictionary"),
            ("vault", "★   Vault"),
            ("review", "⟳   Review"),
            ("history", "◷   History"),
            ("settings", "⚙   Settings"),
        ]
        for key, label in nav_specs:
            btn = ctk.CTkButton(
                nav_wrap,
                text=label,
                anchor="w",
                height=38,
                corner_radius=10,
                font=(FONT_UI, 13, "bold" if key == self._active_tab else "normal"),
                command=lambda k=key: self._switch_tab(k),
            )
            btn.pack(fill="x", pady=2)
            self._nav_buttons[key] = btn

        # Bottom status card
        status_card = ctk.CTkFrame(
            sidebar,
            fg_color=pal.surface,
            corner_radius=14,
            border_width=1,
            border_color=pal.border,
        )
        status_card.pack(side="bottom", fill="x", padx=14, pady=16)

        settings = self._settings_provider()
        hotkey_lbl = format_hotkey_display(settings.lookup_hotkey)
        ctk.CTkLabel(
            status_card,
            text="GLOBAL LOOKUP",
            font=(FONT_UI, 9, "bold"),
            text_color=pal.text_subtle,
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(10, 2))
        ctk.CTkLabel(
            status_card,
            text=hotkey_lbl,
            font=(FONT_MONO, 11, "bold"),
            text_color=pal.accent_secondary,
            fg_color=pal.surface_alt,
            corner_radius=8,
            padx=8,
            pady=4,
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        mode_text = "●  Private Mode" if settings.private_mode else "●  History Active"
        mode_color = pal.warning if settings.private_mode else pal.success
        ctk.CTkButton(
            status_card,
            text=mode_text,
            anchor="w",
            height=26,
            corner_radius=8,
            fg_color="transparent",
            hover_color=pal.surface_hover,
            text_color=mode_color,
            font=(FONT_UI, 11, "bold"),
            command=self._toggle_private_mode,
        ).pack(fill="x", padx=8, pady=(0, 4))

        corpus_text = "WordNet + Live Cache" if self.dictionary.is_wordnet_ready else "Curated + Live Cache"
        ctk.CTkLabel(
            status_card,
            text=corpus_text,
            font=(FONT_UI, 10),
            text_color=pal.text_subtle,
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 10))

        # Main content region
        main_col = ctk.CTkFrame(win, fg_color=pal.bg, corner_radius=0)
        main_col.pack(side="left", fill="both", expand=True)

        self._toast_label = ctk.CTkLabel(
            main_col,
            text="",
            font=(FONT_UI, 11, "bold"),
            fg_color=pal.accent_soft,
            text_color=pal.accent,
            corner_radius=10,
            padx=14,
            pady=6,
        )

        self._content = ctk.CTkFrame(main_col, fg_color="transparent")
        self._content.pack(fill="both", expand=True)

        self._refresh_sidebar_badges()
        self._render_active_tab()
        win.lift()
        win.focus_force()

    def _rebuild_window_preserving_state(self) -> None:
        if not self._window_alive():
            return
        self.destroy()
        self._build_window()

    def _switch_tab(self, tab: str) -> None:
        self._active_tab = tab
        if tab == "review":
            self._prepare_review_deck()
        self._refresh_sidebar_badges()
        self._render_active_tab()

    def _refresh_sidebar_badges(self) -> None:
        if not self._window_alive():
            return
        pal = self._pal()
        stats = self.store.get_stats()
        labels = {
            "discover": "✦   Discover",
            "dictionary": "⌕   Dictionary",
            "vault": f"★   Vault  ({stats.saved_count})" if stats.saved_count else "★   Vault",
            "review": f"⟳   Review  ({stats.due_reviews})" if stats.due_reviews else "⟳   Review",
            "history": "◷   History",
            "settings": "⚙   Settings",
        }
        for key, btn in self._nav_buttons.items():
            active = key == self._active_tab
            with contextlib.suppress(tk.TclError):
                btn.configure(
                    text=labels[key],
                    fg_color=pal.accent_soft if active else "transparent",
                    hover_color=pal.accent_soft if active else pal.surface_hover,
                    text_color=pal.accent if active else pal.text_muted,
                    font=(FONT_UI, 13, "bold" if active else "normal"),
                )

    def _show_toast(self, message: str, *, kind: str = "accent") -> None:
        if not self._toast_label or not self._window_alive():
            return
        pal = self._pal()
        bg = {
            "success": pal.success_soft,
            "danger": pal.danger_soft,
            "accent": pal.accent_soft,
        }.get(kind, pal.accent_soft)
        fg = {
            "success": pal.success,
            "danger": pal.danger,
            "accent": pal.accent,
        }.get(kind, pal.accent)
        with contextlib.suppress(tk.TclError):
            self._toast_label.configure(text=message, fg_color=bg, text_color=fg)
            self._toast_label.place(relx=0.5, rely=0.955, anchor="center")
            self._toast_label.lift()
        if self._toast_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(2200, self._hide_toast)

    def _hide_toast(self) -> None:
        self._toast_job = None
        if self._toast_label and self._window_alive():
            with contextlib.suppress(tk.TclError):
                self._toast_label.place_forget()

    def _toggle_private_mode(self) -> None:
        cur = self._settings_provider()
        cur.private_mode = not cur.private_mode
        self._on_settings_changed(cur)
        self._rebuild_window_preserving_state()
        self._show_toast("Private Mode enabled — history paused" if cur.private_mode else "History recording resumed")

    def _render_active_tab(self) -> None:
        if not self._content or not self._window_alive():
            return
        for child in self._content.winfo_children():
            child.destroy()

        pal = self._pal()
        scroll = ctk.CTkScrollableFrame(
            self._content,
            fg_color="transparent",
            scrollbar_button_color=pal.border_strong,
            scrollbar_button_hover_color=pal.accent,
        )
        scroll.pack(fill="both", expand=True, padx=0, pady=0)

        renderer = {
            "discover": self._render_discover,
            "dictionary": self._render_dictionary,
            "vault": self._render_vault,
            "review": self._render_review,
            "history": self._render_history,
            "settings": self._render_settings,
        }.get(self._active_tab, self._render_discover)
        renderer(scroll, pal)

    # ------------------------------------------------------------------
    # Helper: shared search bar with autocomplete
    # ------------------------------------------------------------------
    def _build_search_bar(
        self,
        parent: ctk.CTkBaseClass,
        pal: ThemePalette,
        *,
        initial: str = "",
        placeholder: str = "Search any English word or phrase…",
        inline: bool = False,
    ) -> ctk.CTkEntry:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        if inline:
            wrap.pack(side="left", fill="x", expand=True)
        else:
            wrap.pack(fill="x")

        bar = ctk.CTkFrame(
            wrap,
            fg_color=pal.surface,
            corner_radius=14,
            border_width=1,
            border_color=pal.border_strong,
        )
        bar.pack(fill="x")

        ctk.CTkLabel(
            bar,
            text="⌕",
            font=(FONT_UI, 17),
            text_color=pal.accent,
            width=30,
        ).pack(side="left", padx=(12, 2), pady=9)

        entry = ctk.CTkEntry(
            bar,
            placeholder_text=placeholder,
            border_width=0,
            fg_color="transparent",
            text_color=pal.text,
            placeholder_text_color=pal.text_subtle,
            font=(FONT_UI, 14),
            height=36,
        )
        entry.pack(side="left", fill="x", expand=True, padx=(2, 8))
        if initial:
            entry.insert(0, initial)

        def _submit(_e: Any = None) -> None:
            q = entry.get().strip()
            if q:
                self._open_word(q)

        ctk.CTkButton(
            bar,
            text="Define",
            width=82,
            height=32,
            corner_radius=10,
            fg_color=pal.accent,
            hover_color=pal.accent_hover,
            text_color="#FFFFFF" if not pal.is_dark or pal.name == "paper" else "#0C0E18",
            font=(FONT_UI, 12, "bold"),
            command=_submit,
        ).pack(side="right", padx=8, pady=6)

        ac_box = ctk.CTkFrame(wrap, fg_color="transparent")
        ac_box.pack(fill="x", pady=(4, 0))

        def _on_key(ev: tk.Event) -> None:
            if ev.keysym in {"Return", "Escape"}:
                return
            for w in ac_box.winfo_children():
                w.destroy()
            q = entry.get().strip()
            if len(q) < 2:
                return
            matches = self.dictionary.autocomplete(q, limit=6)
            if not matches:
                return
            row = ctk.CTkFrame(ac_box, fg_color="transparent")
            row.pack(fill="x")
            for m in matches:
                ctk.CTkButton(
                    row,
                    text=m,
                    height=26,
                    width=max(56, len(m) * 8 + 20),
                    corner_radius=13,
                    fg_color=pal.chip_bg,
                    hover_color=pal.chip_hover,
                    text_color=pal.text_muted,
                    font=(FONT_UI, 11),
                    command=lambda word=m: self._open_word(word),
                ).pack(side="left", padx=(0, 6), pady=2)

        entry.bind("<Return>", _submit)
        entry.bind("<KeyRelease>", _on_key)
        return entry

    def _open_word(self, word: str) -> None:
        self._active_tab = "dictionary"
        self._load_word_in_reader(word, push_history=True, render=True)
        self._refresh_sidebar_badges()

    def _load_word_in_reader(self, word: str, *, push_history: bool = True, render: bool = True) -> None:
        if push_history and self._current_entry and self._current_entry.word.lower() != word.lower():
            self._reader_back.append(self._current_entry)
            self._reader_fwd.clear()
        entry = self.dictionary.lookup_entry(word)
        self._current_entry = entry
        settings = self._settings_provider()
        if entry.found and not settings.private_mode:
            self.store.record_lookup(entry, source_app="Whims Studio")

        needs_enrich = settings.online_enrichment and not entry.enriched
        self._reader_syncing = needs_enrich
        if needs_enrich:
            def _on_done(enriched: WordEntry) -> None:
                self.root.after(0, self.notify_entry_enriched, enriched)

            self.dictionary.enrich_async(entry, _on_done)

        if render:
            self._render_active_tab()

    # ------------------------------------------------------------------
    # View 1: Discover (Curated Home)
    # ------------------------------------------------------------------
    def _render_discover(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=24)

        # Header greeting
        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        left_h = ctk.CTkFrame(head, fg_color="transparent")
        left_h.pack(side="left")
        ctk.CTkLabel(
            left_h,
            text="Discover",
            font=(FONT_DISPLAY, 28, "bold"),
            text_color=pal.text,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            left_h,
            text="A curated desk for luminous words, effortless lookups, and daily recall.",
            font=(FONT_UI, 13),
            text_color=pal.text_muted,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkButton(
            head,
            text="Quick Float  ↗",
            height=34,
            corner_radius=10,
            fg_color=pal.accent_soft,
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, 12, "bold"),
            command=lambda: self._on_quick_popup(get_word_of_the_day().word),
        ).pack(side="right", pady=6)

        # Search bar
        self._build_search_bar(wrap, pal)

        # Word of the Day Hero Card
        wotd = get_word_of_the_day()
        stats = self.store.get_stats()
        hero = ctk.CTkFrame(
            wrap,
            fg_color=pal.surface,
            corner_radius=18,
            border_width=1,
            border_color=pal.border_strong,
        )
        hero.pack(fill="x", pady=(18, 16))
        ctk.CTkFrame(hero, fg_color=pal.accent, height=3, corner_radius=2).pack(fill="x", padx=28)

        h_inner = ctk.CTkFrame(hero, fg_color="transparent")
        h_inner.pack(fill="x", padx=26, pady=20)

        top_meta = ctk.CTkFrame(h_inner, fg_color="transparent")
        top_meta.pack(fill="x")
        ctk.CTkLabel(
            top_meta,
            text="WORD OF THE DAY",
            font=(FONT_UI, 10, "bold"),
            fg_color=pal.accent_soft,
            text_color=pal.accent,
            corner_radius=8,
            padx=10,
            pady=3,
        ).pack(side="left")
        ctk.CTkLabel(
            top_meta,
            text=wotd.shelf,
            font=(FONT_UI, 10, "bold"),
            text_color=pal.text_subtle,
        ).pack(side="left", padx=12)
        if stats.streak_days > 0:
            ctk.CTkLabel(
                top_meta,
                text=f"✦ {stats.streak_days}-day streak",
                font=(FONT_UI, 11, "bold"),
                text_color=pal.warning,
            ).pack(side="right")

        w_row = ctk.CTkFrame(h_inner, fg_color="transparent")
        w_row.pack(fill="x", pady=(10, 4))
        ctk.CTkLabel(
            w_row,
            text=wotd.word,
            font=(FONT_DISPLAY, 34, "bold"),
            text_color=pal.text,
        ).pack(side="left")
        ctk.CTkButton(
            w_row,
            text=f"🔊  {wotd.phonetic}",
            height=28,
            width=40,
            corner_radius=14,
            fg_color=pal.chip_bg,
            hover_color=pal.chip_hover,
            text_color=pal.accent_secondary,
            font=(FONT_UI, 12),
            command=lambda e=wotd: self.audio.pronounce_async(e.word, e.audio_url, cache_audio=self._settings_provider().cache_audio),
        ).pack(side="left", padx=14, pady=6)
        pos_bg, pos_fg = pos_badge_colors(wotd.primary_pos, pal)
        ctk.CTkLabel(
            w_row,
            text=wotd.primary_pos,
            font=(FONT_UI, 11, "bold"),
            fg_color=pos_bg,
            text_color=pos_fg,
            corner_radius=8,
            padx=9,
            pady=3,
        ).pack(side="left", pady=6)

        ctk.CTkLabel(
            h_inner,
            text=wotd.primary_definition,
            font=(FONT_UI, 15),
            text_color=pal.text,
            justify="left",
            anchor="w",
            wraplength=760,
        ).pack(anchor="w", pady=(4, 8))

        if wotd.senses and wotd.senses[0].example:
            ex_row = ctk.CTkFrame(h_inner, fg_color="transparent")
            ex_row.pack(fill="x", pady=(0, 12))
            ctk.CTkFrame(ex_row, fg_color=pal.accent_secondary, width=3, corner_radius=2).pack(
                side="left", fill="y", padx=(0, 10)
            )
            ctk.CTkLabel(
                ex_row,
                text=f'"{wotd.senses[0].example}"',
                font=(FONT_UI, 13, "italic"),
                text_color=pal.text_muted,
                justify="left",
                anchor="w",
                wraplength=720,
            ).pack(side="left", anchor="w")

        btn_row = ctk.CTkFrame(h_inner, fg_color="transparent")
        btn_row.pack(fill="x")
        ctk.CTkButton(
            btn_row,
            text="Explore Full Entry  →",
            height=34,
            corner_radius=10,
            fg_color=pal.accent,
            hover_color=pal.accent_hover,
            text_color="#FFFFFF" if pal.name == "paper" else "#0C0E18",
            font=(FONT_UI, 12, "bold"),
            command=lambda w=wotd.word: self._open_word(w),
        ).pack(side="left", padx=(0, 10))

        is_wotd_saved = self.store.is_saved(wotd.word)
        ctk.CTkButton(
            btn_row,
            text="★  Saved in Vault" if is_wotd_saved else "☆  Save to Vault",
            height=34,
            corner_radius=10,
            fg_color=pal.surface_alt,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border_strong,
            text_color=pal.warning if is_wotd_saved else pal.text,
            font=(FONT_UI, 12, "bold"),
            command=lambda e=wotd: self._toggle_save_and_refresh(e),
        ).pack(side="left")

        # 4-Column Stats Row
        stats_row = ctk.CTkFrame(wrap, fg_color="transparent")
        stats_row.pack(fill="x", pady=(0, 20))
        stats_row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="stats")
        stat_cards = [
            ("TODAY", str(stats.lookups_today), "lookups recorded", pal.accent_secondary),
            ("VAULT", str(stats.saved_count), f"{stats.mastered_count} mastered", pal.accent),
            ("STREAK", f"{stats.streak_days}d", "active days", pal.warning),
            ("DUE REVIEW", str(stats.due_reviews), "flashcards ready", pal.success),
        ]
        for idx, (label, big, sub, color) in enumerate(stat_cards):
            card = ctk.CTkFrame(
                stats_row,
                fg_color=pal.surface,
                corner_radius=14,
                border_width=1,
                border_color=pal.border,
            )
            card.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))
            ctk.CTkLabel(card, text=label, font=(FONT_UI, 9, "bold"), text_color=pal.text_subtle).pack(
                anchor="w", padx=16, pady=(12, 2)
            )
            ctk.CTkLabel(card, text=big, font=(FONT_DISPLAY, 24, "bold"), text_color=color).pack(
                anchor="w", padx=16
            )
            ctk.CTkLabel(card, text=sub, font=(FONT_UI, 11), text_color=pal.text_muted).pack(
                anchor="w", padx=16, pady=(0, 12)
            )

        # Curated Shelves Header
        ctk.CTkLabel(
            wrap,
            text="Curated Shelves",
            font=(FONT_DISPLAY, 19, "bold"),
            text_color=pal.text,
            anchor="w",
        ).pack(anchor="w", pady=(2, 8))

        shelf_bar = ctk.CTkFrame(wrap, fg_color="transparent")
        shelf_bar.pack(fill="x", pady=(0, 12))
        for shelf in SHELVES:
            active = shelf["id"] == self._selected_shelf
            ctk.CTkButton(
                shelf_bar,
                text=shelf["id"],
                height=30,
                corner_radius=15,
                fg_color=pal.accent_soft if active else pal.surface,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.accent if active else pal.border,
                text_color=pal.accent if active else pal.text_muted,
                font=(FONT_UI, 11, "bold" if active else "normal"),
                command=lambda sid=shelf["id"]: self._select_shelf(sid),
            ).pack(side="left", padx=(0, 7))

        # 2-Column floating shelf cards
        entries = get_shelf_entries(self._selected_shelf)[:8]
        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x", pady=(0, 18))
        grid.grid_columnconfigure((0, 1), weight=1, uniform="shelf")
        for idx, item in enumerate(entries):
            r, c = divmod(idx, 2)
            self._build_word_preview_card(grid, item, pal).grid(
                row=r,
                column=c,
                sticky="nsew",
                padx=(0 if c == 0 else 7, 0 if c == 1 else 7),
                pady=6,
            )

        # Recent lookups strip
        recents = self.store.get_history(limit=6)
        if recents:
            ctk.CTkLabel(
                wrap,
                text="Recently Looked Up",
                font=(FONT_DISPLAY, 17, "bold"),
                text_color=pal.text,
                anchor="w",
            ).pack(anchor="w", pady=(4, 8))
            rec_row = ctk.CTkFrame(wrap, fg_color="transparent")
            rec_row.pack(fill="x", pady=(0, 12))
            for h in recents:
                ctk.CTkButton(
                    rec_row,
                    text=h.word,
                    height=30,
                    corner_radius=15,
                    fg_color=pal.surface,
                    hover_color=pal.surface_hover,
                    border_width=1,
                    border_color=pal.border,
                    text_color=pal.text,
                    font=(FONT_UI, 12),
                    command=lambda w=h.word: self._open_word(w),
                ).pack(side="left", padx=(0, 8))

    def _build_word_preview_card(self, parent: ctk.CTkBaseClass, entry: WordEntry, pal: ThemePalette) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=pal.surface,
            corner_radius=14,
            border_width=1,
            border_color=pal.border,
        )
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            top,
            text=entry.word,
            font=(FONT_DISPLAY, 16, "bold"),
            text_color=pal.text,
        ).pack(side="left")
        pos_bg, pos_fg = pos_badge_colors(entry.primary_pos, pal)
        ctk.CTkLabel(
            top,
            text=entry.primary_pos,
            font=(FONT_UI, 9, "bold"),
            fg_color=pos_bg,
            text_color=pos_fg,
            corner_radius=7,
            padx=7,
            pady=2,
        ).pack(side="right")

        if entry.phonetic:
            ctk.CTkLabel(
                card,
                text=entry.phonetic,
                font=(FONT_UI, 11),
                text_color=pal.accent_secondary,
                anchor="w",
            ).pack(anchor="w", padx=16)

        ctk.CTkLabel(
            card,
            text=entry.primary_definition,
            font=(FONT_UI, 12),
            text_color=pal.text_muted,
            justify="left",
            anchor="w",
            wraplength=340,
        ).pack(anchor="w", padx=16, pady=(6, 10))

        foot = ctk.CTkFrame(card, fg_color="transparent")
        foot.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkButton(
            foot,
            text="Open Entry →",
            height=26,
            width=96,
            corner_radius=8,
            fg_color="transparent",
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, 11, "bold"),
            command=lambda w=entry.word: self._open_word(w),
        ).pack(side="left")

        saved = self.store.is_saved(entry.word)
        ctk.CTkButton(
            foot,
            text="★" if saved else "☆",
            width=28,
            height=26,
            corner_radius=8,
            fg_color="transparent",
            hover_color=pal.surface_hover,
            text_color=pal.warning if saved else pal.text_subtle,
            font=(FONT_UI, 14),
            command=lambda e=entry: self._toggle_save_and_refresh(e),
        ).pack(side="right")
        return card

    def _select_shelf(self, shelf_id: str) -> None:
        self._selected_shelf = shelf_id
        self._render_active_tab()

    def _toggle_save_and_refresh(self, entry: WordEntry) -> None:
        if self.store.is_saved(entry.word):
            self.store.remove_saved_word(entry.word)
            self._show_toast(f"Removed '{entry.word}' from Vault")
        else:
            self.store.save_word(entry)
            self._show_toast(f"Saved '{entry.word}' to Vault", kind="success")
        self._refresh_sidebar_badges()
        self._render_active_tab()

    # ------------------------------------------------------------------
    # View 2: Dictionary Reader
    # ------------------------------------------------------------------
    def _render_dictionary(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=24)

        nav = ctk.CTkFrame(wrap, fg_color="transparent")
        nav.pack(fill="x", pady=(0, 12))
        ctk.CTkButton(
            nav,
            text="←",
            width=36,
            height=34,
            corner_radius=10,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            state="normal" if self._reader_back else "disabled",
            text_color=pal.text if self._reader_back else pal.text_subtle,
            command=self._reader_go_back,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            nav,
            text="→",
            width=36,
            height=34,
            corner_radius=10,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            state="normal" if self._reader_fwd else "disabled",
            text_color=pal.text if self._reader_fwd else pal.text_subtle,
            command=self._reader_go_forward,
        ).pack(side="left", padx=(0, 12))

        entry = self._current_entry or get_word_of_the_day()
        self._current_entry = entry
        self._build_search_bar(nav, pal, initial=entry.word, inline=True)

        # Main editorial card
        card = ctk.CTkFrame(
            wrap,
            fg_color=pal.surface,
            corner_radius=18,
            border_width=1,
            border_color=pal.border_strong,
        )
        card.pack(fill="x", pady=(14, 16))
        ctk.CTkFrame(card, fg_color=pal.accent, height=3, corner_radius=2).pack(fill="x", padx=28)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=28, pady=22)

        # Header
        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")
        title_box = ctk.CTkFrame(head, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_box,
            text=entry.word,
            font=(FONT_DISPLAY, 36, "bold"),
            text_color=pal.text,
            anchor="w",
        ).pack(anchor="w")

        meta = ctk.CTkFrame(title_box, fg_color="transparent")
        meta.pack(anchor="w", pady=(4, 0))
        if entry.found:
            ctk.CTkButton(
                meta,
                text="🔊  " + (entry.phonetic or "Listen"),
                height=28,
                width=40,
                corner_radius=14,
                fg_color=pal.chip_bg,
                hover_color=pal.chip_hover,
                text_color=pal.accent_secondary if entry.phonetic else pal.text_muted,
                font=(FONT_UI, 12),
                command=lambda e=entry: self.audio.pronounce_async(e.word, e.audio_url, cache_audio=self._settings_provider().cache_audio),
            ).pack(side="left", padx=(0, 8))

        src_label = "Syncing web entry…" if self._reader_syncing else entry.source_label
        ctk.CTkLabel(
            meta,
            text=src_label,
            font=(FONT_UI, 10, "bold"),
            fg_color=pal.accent_soft if (entry.enriched or self._reader_syncing) else pal.chip_bg,
            text_color=pal.accent if (entry.enriched or self._reader_syncing) else pal.text_subtle,
            corner_radius=9,
            padx=9,
            pady=3,
        ).pack(side="left", padx=(0, 8))

        if entry.lemma and entry.lemma.lower() != entry.word.lower():
            ctk.CTkLabel(
                meta,
                text=f"base form: {entry.lemma}",
                font=(FONT_UI, 11, "italic"),
                text_color=pal.text_subtle,
            ).pack(side="left")

        # Action toolbar
        if entry.found:
            toolbar = ctk.CTkFrame(head, fg_color="transparent")
            toolbar.pack(side="right", anchor="ne")

            saved = self.store.is_saved(entry.word)
            ctk.CTkButton(
                toolbar,
                text="★ Saved" if saved else "☆ Save",
                height=32,
                width=92,
                corner_radius=10,
                fg_color=pal.accent_soft if saved else pal.surface_alt,
                hover_color=pal.surface_hover,
                text_color=pal.warning if saved else pal.text,
                font=(FONT_UI, 12, "bold"),
                command=lambda e=entry: self._toggle_save_and_refresh(e),
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                toolbar,
                text="Copy MD",
                height=32,
                width=78,
                corner_radius=10,
                fg_color=pal.surface_alt,
                hover_color=pal.surface_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, 11, "bold"),
                command=lambda e=entry: self._copy_text(e.to_markdown(), "Copied Markdown"),
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                toolbar,
                text="↻ Refresh",
                height=32,
                width=82,
                corner_radius=10,
                fg_color=pal.surface_alt,
                hover_color=pal.surface_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, 11, "bold"),
                command=lambda e=entry: self._force_refresh_entry(e),
            ).pack(side="left", padx=3)

        ctk.CTkFrame(inner, fg_color=pal.border, height=1).pack(fill="x", pady=(16, 12))

        if entry.found:
            for pos, senses in entry.grouped_senses(max_per_pos=5):
                bg_c, fg_c = pos_badge_colors(pos, pal)
                ctk.CTkLabel(
                    inner,
                    text=pos,
                    font=(FONT_UI, 11, "bold"),
                    fg_color=bg_c,
                    text_color=fg_c,
                    corner_radius=8,
                    padx=10,
                    pady=3,
                ).pack(anchor="w", pady=(8, 6))

                for idx, sense in enumerate(senses, 1):
                    row = ctk.CTkFrame(inner, fg_color="transparent")
                    row.pack(fill="x", pady=4)
                    ctk.CTkLabel(
                        row,
                        text=f"{idx}.",
                        font=(FONT_UI, 13, "bold"),
                        text_color=pal.text_subtle,
                        width=22,
                        anchor="nw",
                    ).pack(side="left", anchor="n")
                    col = ctk.CTkFrame(row, fg_color="transparent")
                    col.pack(side="left", fill="x", expand=True)
                    ctk.CTkLabel(
                        col,
                        text=sense.definition,
                        font=(FONT_UI, 14),
                        text_color=pal.text,
                        justify="left",
                        anchor="w",
                        wraplength=730,
                    ).pack(anchor="w")
                    if sense.example:
                        ex = ctk.CTkFrame(col, fg_color="transparent")
                        ex.pack(fill="x", pady=(4, 2))
                        ctk.CTkFrame(ex, fg_color=pal.accent_secondary, width=3, corner_radius=2).pack(
                            side="left", fill="y", padx=(0, 10)
                        )
                        ctk.CTkLabel(
                            ex,
                            text=f'"{sense.example}"',
                            font=(FONT_UI, 12, "italic"),
                            text_color=pal.text_muted,
                            justify="left",
                            anchor="w",
                            wraplength=700,
                        ).pack(side="left", anchor="w")

            # Synonyms & Antonyms
            syns = entry.all_synonyms
            ants = entry.all_antonyms
            if syns:
                ctk.CTkLabel(inner, text="SYNONYMS", font=(FONT_UI, 10, "bold"), text_color=pal.text_subtle).pack(
                    anchor="w", pady=(14, 6)
                )
                self._chip_flow(inner, syns[:12], pal)
            if ants:
                ctk.CTkLabel(inner, text="ANTONYMS", font=(FONT_UI, 10, "bold"), text_color=pal.text_subtle).pack(
                    anchor="w", pady=(12, 6)
                )
                self._chip_flow(inner, ants[:10], pal)

            # Etymology
            if entry.etymology:
                et_box = ctk.CTkFrame(inner, fg_color=pal.surface_alt, corner_radius=12)
                et_box.pack(fill="x", pady=(16, 4))
                ctk.CTkLabel(
                    et_box,
                    text="ORIGIN & ETYMOLOGY",
                    font=(FONT_UI, 9, "bold"),
                    text_color=pal.accent,
                ).pack(anchor="w", padx=14, pady=(10, 2))
                ctk.CTkLabel(
                    et_box,
                    text=entry.etymology,
                    font=(FONT_UI, 12),
                    text_color=pal.text_muted,
                    justify="left",
                    anchor="w",
                    wraplength=720,
                ).pack(anchor="w", padx=14, pady=(0, 12))

            # Collection & Personal Note Card
            note_card = ctk.CTkFrame(
                wrap,
                fg_color=pal.surface,
                corner_radius=16,
                border_width=1,
                border_color=pal.border,
            )
            note_card.pack(fill="x", pady=(0, 14))
            n_head = ctk.CTkFrame(note_card, fg_color="transparent")
            n_head.pack(fill="x", padx=20, pady=(14, 8))
            ctk.CTkLabel(
                n_head,
                text="Personal Note & Collection",
                font=(FONT_UI, 13, "bold"),
                text_color=pal.text,
            ).pack(side="left")

            saved_obj = self.store.get_saved_word(entry.word)
            cols = self.store.list_collections()
            col_map = {c.name: c.id for c in cols}
            cur_col_name = saved_obj.collection_name if saved_obj and saved_obj.collection_name in col_map else (cols[0].name if cols else "Favorites")
            col_var = tk.StringVar(value=cur_col_name)

            if cols:
                ctk.CTkOptionMenu(
                    n_head,
                    variable=col_var,
                    values=[c.name for c in cols],
                    width=140,
                    height=28,
                    corner_radius=8,
                    fg_color=pal.surface_alt,
                    button_color=pal.chip_bg,
                    button_hover_color=pal.chip_hover,
                    text_color=pal.text,
                    command=lambda name, e=entry: self._assign_collection(e, col_map.get(name)),
                ).pack(side="right")

            note_box = ctk.CTkTextbox(
                note_card,
                height=78,
                corner_radius=10,
                fg_color=pal.surface_alt,
                border_width=1,
                border_color=pal.border,
                text_color=pal.text,
                font=(FONT_UI, 12),
            )
            note_box.pack(fill="x", padx=20, pady=(0, 10))
            if saved_obj and saved_obj.note:
                note_box.insert("1.0", saved_obj.note)

            ctk.CTkButton(
                note_card,
                text="Save Note to Vault",
                height=30,
                corner_radius=9,
                fg_color=pal.accent_soft,
                hover_color=pal.surface_hover,
                text_color=pal.accent,
                font=(FONT_UI, 11, "bold"),
                command=lambda e=entry, tb=note_box, cv=col_var: self._save_note(e, tb.get("1.0", "end"), col_map.get(cv.get())),
            ).pack(anchor="e", padx=20, pady=(0, 14))
        else:
            ctk.CTkLabel(
                inner,
                text="We couldn't find an exact entry for that term.",
                font=(FONT_UI, 14),
                text_color=pal.text_muted,
            ).pack(anchor="w", pady=(4, 10))
            if entry.suggestions:
                ctk.CTkLabel(inner, text="DID YOU MEAN", font=(FONT_UI, 10, "bold"), text_color=pal.text_subtle).pack(
                    anchor="w", pady=(4, 6)
                )
                self._chip_flow(inner, entry.suggestions, pal)

    def _chip_flow(self, parent: ctk.CTkBaseClass, words: list[str], pal: ThemePalette) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(0, 4))
        used = 0
        for w in words:
            est = len(w) * 8 + 26
            if used > 0 and used + est > 720:
                row = ctk.CTkFrame(parent, fg_color="transparent")
                row.pack(fill="x", pady=2)
                used = 0
            ctk.CTkButton(
                row,
                text=w,
                height=28,
                width=max(56, est - 6),
                corner_radius=14,
                fg_color=pal.chip_bg,
                hover_color=pal.chip_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, 11),
                command=lambda target=w: self._open_word(target),
            ).pack(side="left", padx=(0, 6))
            used += est

    def _reader_go_back(self) -> None:
        if not self._reader_back:
            return
        if self._current_entry:
            self._reader_fwd.append(self._current_entry)
        self._current_entry = self._reader_back.pop()
        self._reader_syncing = False
        self._render_active_tab()

    def _reader_go_forward(self) -> None:
        if not self._reader_fwd:
            return
        if self._current_entry:
            self._reader_back.append(self._current_entry)
        self._current_entry = self._reader_fwd.pop()
        self._reader_syncing = False
        self._render_active_tab()

    def _force_refresh_entry(self, entry: WordEntry) -> None:
        self._reader_syncing = True
        self._render_active_tab()

        def _work() -> None:
            fresh = self.dictionary.force_enrich(entry)
            if fresh and fresh.found:
                self.root.after(0, self.notify_entry_enriched, fresh)
                self.root.after(0, lambda: self._show_toast("Updated from web dictionary", kind="success"))
            else:
                def _reset() -> None:
                    self._reader_syncing = False
                    self._render_active_tab()
                    self._show_toast("Could not reach online dictionary — using local data", kind="danger")
                self.root.after(0, _reset)

        threading.Thread(target=_work, daemon=True).start()

    def _assign_collection(self, entry: WordEntry, col_id: int | None) -> None:
        if not self.store.is_saved(entry.word):
            self.store.save_word(entry, collection_id=col_id)
        else:
            self.store.set_word_collection(entry.word, col_id)
        self._refresh_sidebar_badges()
        self._show_toast("Collection updated", kind="success")

    def _save_note(self, entry: WordEntry, note_text: str, col_id: int | None) -> None:
        self.store.save_word(entry, collection_id=col_id, note=note_text.strip())
        self._refresh_sidebar_badges()
        self._show_toast("Note saved to Vault", kind="success")

    def _copy_text(self, text: str, msg: str) -> None:
        with contextlib.suppress(tk.TclError):
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        self._show_toast(msg, kind="success")

    # ------------------------------------------------------------------
    # View 3: Vault (Saved Words & Collections)
    # ------------------------------------------------------------------
    def _render_vault(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=24)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 12))
        left = ctk.CTkFrame(head, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text="Vault", font=(FONT_DISPLAY, 28, "bold"), text_color=pal.text).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text="Your curated collection of words, notes, and reading discoveries.",
            font=(FONT_UI, 13),
            text_color=pal.text_muted,
        ).pack(anchor="w")

        ctk.CTkButton(
            head,
            text="Export ▾",
            height=34,
            width=96,
            corner_radius=10,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border_strong,
            text_color=pal.text,
            font=(FONT_UI, 12, "bold"),
            command=self._export_vault_dialog,
        ).pack(side="right", padx=(6, 0), pady=8)

        ctk.CTkButton(
            head,
            text="+ Collection",
            height=34,
            width=112,
            corner_radius=10,
            fg_color=pal.accent_soft,
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, 12, "bold"),
            command=self._new_collection_dialog,
        ).pack(side="right", pady=8)

        # Collection filter pills
        cols = self.store.list_collections()
        pills = ctk.CTkFrame(wrap, fg_color="transparent")
        pills.pack(fill="x", pady=(0, 12))

        def _pill(label: str, active: bool, cmd: Callable[[], None]) -> None:
            ctk.CTkButton(
                pills,
                text=label,
                height=30,
                corner_radius=15,
                fg_color=pal.accent_soft if active else pal.surface,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.accent if active else pal.border,
                text_color=pal.accent if active else pal.text_muted,
                font=(FONT_UI, 11, "bold" if active else "normal"),
                command=cmd,
            ).pack(side="left", padx=(0, 6))

        _pill("All", self._vault_collection_id is None and not self._vault_mastered_only, lambda: self._set_vault_filter(None, False))
        _pill("Mastered", self._vault_mastered_only, lambda: self._set_vault_filter(None, True))
        for c in cols:
            _pill(f"{c.name} ({c.word_count})", self._vault_collection_id == c.id and not self._vault_mastered_only, lambda cid=c.id: self._set_vault_filter(cid, False))

        # Search + Sort row
        ctrl = ctk.CTkFrame(wrap, fg_color="transparent")
        ctrl.pack(fill="x", pady=(0, 14))
        q_entry = ctk.CTkEntry(
            ctrl,
            placeholder_text="Filter saved words or notes…",
            height=34,
            corner_radius=10,
            fg_color=pal.surface,
            border_color=pal.border,
            text_color=pal.text,
            font=(FONT_UI, 12),
        )
        q_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        if self._vault_query:
            q_entry.insert(0, self._vault_query)
        q_entry.bind("<Return>", lambda _e: self._apply_vault_search(q_entry.get()))

        ctk.CTkButton(
            ctrl,
            text="Filter",
            width=66,
            height=34,
            corner_radius=10,
            fg_color=pal.surface_alt,
            hover_color=pal.surface_hover,
            text_color=pal.text,
            command=lambda: self._apply_vault_search(q_entry.get()),
        ).pack(side="left", padx=(0, 10))

        sort_map = {"Recent": "recent", "A – Z": "alpha", "Due Review": "review"}
        rev_sort = {v: k for k, v in sort_map.items()}
        ctk.CTkOptionMenu(
            ctrl,
            values=list(sort_map.keys()),
            variable=tk.StringVar(value=rev_sort.get(self._vault_sort, "Recent")),
            width=126,
            height=34,
            corner_radius=10,
            fg_color=pal.surface,
            button_color=pal.chip_bg,
            text_color=pal.text,
            command=lambda v: self._set_vault_sort(sort_map.get(v, "recent")),
        ).pack(side="right")

        words = self.store.list_saved_words(
            collection_id=self._vault_collection_id,
            mastered_only=self._vault_mastered_only,
            query=self._vault_query,
            sort_by=self._vault_sort,
        )
        if not words:
            empty = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=16, border_width=1, border_color=pal.border)
            empty.pack(fill="x", pady=12)
            ctk.CTkLabel(empty, text="☆", font=(FONT_UI, 34), text_color=pal.text_subtle).pack(pady=(28, 6))
            ctk.CTkLabel(empty, text="No words here yet", font=(FONT_DISPLAY, 18, "bold"), text_color=pal.text).pack()
            ctk.CTkLabel(
                empty,
                text="Press Ctrl+Shift+D over any word or star entries in Discover to grow your vault.",
                font=(FONT_UI, 12),
                text_color=pal.text_muted,
            ).pack(pady=(4, 28))
            return

        for sw in words:
            card = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=14, border_width=1, border_color=pal.border)
            card.pack(fill="x", pady=5)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=18, pady=(12, 4))
            ctk.CTkLabel(top, text=sw.word, font=(FONT_DISPLAY, 17, "bold"), text_color=pal.text).pack(side="left")
            if sw.phonetic:
                ctk.CTkLabel(top, text=sw.phonetic, font=(FONT_UI, 11), text_color=pal.accent_secondary).pack(
                    side="left", padx=10
                )
            if sw.part_of_speech:
                bg_c, fg_c = pos_badge_colors(sw.part_of_speech, pal)
                ctk.CTkLabel(
                    top, text=sw.part_of_speech, font=(FONT_UI, 9, "bold"), fg_color=bg_c, text_color=fg_c, corner_radius=7, padx=7, pady=2
                ).pack(side="left", padx=4)
            ctk.CTkLabel(
                top,
                text=sw.collection_name,
                font=(FONT_UI, 10),
                fg_color=pal.chip_bg,
                text_color=pal.text_subtle,
                corner_radius=8,
                padx=8,
                pady=2,
            ).pack(side="right")

            ctk.CTkLabel(
                card,
                text=sw.summary,
                font=(FONT_UI, 12),
                text_color=pal.text_muted,
                justify="left",
                anchor="w",
                wraplength=760,
            ).pack(anchor="w", padx=18, pady=(0, 6))

            if sw.note:
                ctk.CTkLabel(
                    card,
                    text=f"Note: {sw.note}",
                    font=(FONT_UI, 11, "italic"),
                    text_color=pal.accent,
                    anchor="w",
                    wraplength=760,
                ).pack(anchor="w", padx=18, pady=(0, 6))

            acts = ctk.CTkFrame(card, fg_color="transparent")
            acts.pack(fill="x", padx=14, pady=(0, 10))
            ctk.CTkButton(
                acts,
                text="Open",
                height=26,
                width=60,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.accent,
                font=(FONT_UI, 11, "bold"),
                command=lambda w=sw.word: self._open_word(w),
            ).pack(side="left")
            ctk.CTkButton(
                acts,
                text="🔊 Listen",
                height=26,
                width=74,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, 11),
                command=lambda w=sw.word: self.audio.pronounce_async(w, cache_audio=self._settings_provider().cache_audio),
            ).pack(side="left", padx=4)
            ctk.CTkButton(
                acts,
                text="✓ Mastered" if sw.mastered else "Mark Mastered",
                height=26,
                width=102,
                corner_radius=8,
                fg_color=pal.success_soft if sw.mastered else "transparent",
                hover_color=pal.surface_hover,
                text_color=pal.success if sw.mastered else pal.text_muted,
                font=(FONT_UI, 11, "bold" if sw.mastered else "normal"),
                command=lambda w=sw.word, m=not sw.mastered: self._toggle_mastered(w, m),
            ).pack(side="left", padx=4)
            ctk.CTkButton(
                acts,
                text="Remove",
                height=26,
                width=68,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.danger_soft,
                text_color=pal.danger,
                font=(FONT_UI, 11),
                command=lambda w=sw.word: self._delete_saved(w),
            ).pack(side="right")

    def _set_vault_filter(self, col_id: int | None, mastered: bool) -> None:
        self._vault_collection_id = col_id
        self._vault_mastered_only = mastered
        self._render_active_tab()

    def _apply_vault_search(self, q: str) -> None:
        self._vault_query = q.strip()
        self._render_active_tab()

    def _set_vault_sort(self, sort_by: str) -> None:
        self._vault_sort = sort_by
        self._render_active_tab()

    def _toggle_mastered(self, word: str, mastered: bool) -> None:
        self.store.set_word_mastered(word, mastered)
        self._refresh_sidebar_badges()
        self._render_active_tab()

    def _delete_saved(self, word: str) -> None:
        self.store.remove_saved_word(word)
        self._refresh_sidebar_badges()
        self._render_active_tab()
        self._show_toast(f"Removed '{word}' from Vault")

    def _new_collection_dialog(self) -> None:
        dialog = ctk.CTkInputDialog(text="Collection name:", title="New Collection")
        name = dialog.get_input()
        if not name or not name.strip():
            return
        accents = ["#A78BFA", "#38BDF8", "#34D399", "#FBBF24", "#FB7185", "#818CF8"]
        idx = len(self.store.list_collections()) % len(accents)
        created = self.store.create_collection(name.strip(), accent=accents[idx])
        if created:
            self._show_toast(f"Created '{created.name}'", kind="success")
            self._render_active_tab()
        else:
            self._show_toast("Collection already exists or name is invalid", kind="danger")

    def _export_vault_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.window,
            title="Export Whims Vault",
            defaultextension=".md",
            filetypes=[
                ("Markdown Notes", "*.md"),
                ("CSV Spreadsheet", "*.csv"),
                ("Anki Flashcards (TSV)", "*.tsv"),
                ("JSON Backup", "*.json"),
            ],
        )
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        fmt = {".md": "md", ".csv": "csv", ".tsv": "anki", ".json": "json"}.get(ext, "md")
        content = self.store.export_vault(fmt)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            self._show_toast(f"Exported to {os.path.basename(path)}", kind="success")
        except OSError as exc:
            self._show_toast(f"Export failed: {exc}", kind="danger")

    # ------------------------------------------------------------------
    # View 4: Review (SM-2 Flashcard Studio)
    # ------------------------------------------------------------------
    def _prepare_review_deck(self) -> None:
        due = self.store.get_due_reviews(limit=25)
        if due:
            self._review_deck = due
            self._review_is_starter = False
        else:
            # Offer a delightful starter deck from our curated lexicon
            self._review_deck = [
                SavedWord(
                    word=e.word,
                    summary=e.primary_definition,
                    part_of_speech=e.primary_pos,
                    phonetic=e.phonetic,
                    note=e.senses[0].example if e.senses else "",
                )
                for e in CURATED_LIST[:8]
            ]
            self._review_is_starter = True
        self._review_idx = 0
        self._review_revealed = False
        self._review_done_count = 0

    def _on_space_key(self, event: tk.Event) -> None:
        if self._active_tab != "review" or self._review_revealed:
            return
        if isinstance(event.widget, (tk.Entry, tk.Text)):
            return
        self._review_revealed = True
        self._render_active_tab()

    def _render_review(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=44, pady=28)

        if not self._review_deck:
            self._prepare_review_deck()

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(head, text="Flashcard Review", font=(FONT_DISPLAY, 28, "bold"), text_color=pal.text).pack(
            side="left"
        )
        deck_tag = "Curated Starter Deck" if self._review_is_starter else "Vault Due Reviews"
        ctk.CTkLabel(
            head,
            text=deck_tag,
            font=(FONT_UI, 10, "bold"),
            fg_color=pal.accent_soft,
            text_color=pal.accent,
            corner_radius=9,
            padx=10,
            pady=4,
        ).pack(side="right", pady=8)

        total = len(self._review_deck)
        prog = ctk.CTkProgressBar(wrap, height=6, corner_radius=3, fg_color=pal.surface_alt, progress_color=pal.accent)
        prog.pack(fill="x", pady=(0, 18))
        prog.set(min(1.0, self._review_idx / max(1, total)))

        if self._review_idx >= total:
            done_card = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=20, border_width=1, border_color=pal.border_strong)
            done_card.pack(fill="x", pady=24)
            ctk.CTkLabel(done_card, text="✦", font=(FONT_UI, 42), text_color=pal.accent).pack(pady=(36, 8))
            ctk.CTkLabel(done_card, text="Session complete", font=(FONT_DISPLAY, 26, "bold"), text_color=pal.text).pack()
            ctk.CTkLabel(
                done_card,
                text=f"You reviewed {self._review_done_count} words. Nice rhythm.",
                font=(FONT_UI, 14),
                text_color=pal.text_muted,
            ).pack(pady=(6, 22))
            ctk.CTkButton(
                done_card,
                text="Start Another Session",
                height=38,
                corner_radius=12,
                fg_color=pal.accent,
                hover_color=pal.accent_hover,
                text_color="#FFFFFF" if pal.name == "paper" else "#0C0E18",
                font=(FONT_UI, 13, "bold"),
                command=lambda: (self._prepare_review_deck(), self._render_active_tab()),
            ).pack(pady=(0, 36))
            return

        card_word = self._review_deck[self._review_idx]
        ctk.CTkLabel(
            wrap,
            text=f"Card {self._review_idx + 1} of {total}",
            font=(FONT_UI, 11),
            text_color=pal.text_subtle,
        ).pack(pady=(0, 8))

        flash = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=22, border_width=1, border_color=pal.border_strong)
        flash.pack(fill="x", pady=(4, 18))
        ctk.CTkFrame(flash, fg_color=pal.accent, height=3, corner_radius=2).pack(fill="x", padx=48)

        if card_word.part_of_speech:
            bg_c, fg_c = pos_badge_colors(card_word.part_of_speech, pal)
            ctk.CTkLabel(
                flash,
                text=card_word.part_of_speech,
                font=(FONT_UI, 11, "bold"),
                fg_color=bg_c,
                text_color=fg_c,
                corner_radius=8,
                padx=10,
                pady=3,
            ).pack(pady=(34, 10))

        ctk.CTkLabel(flash, text=card_word.word, font=(FONT_DISPLAY, 40, "bold"), text_color=pal.text).pack(
            pady=(4, 6)
        )
        ctk.CTkButton(
            flash,
            text="🔊  " + (card_word.phonetic or "Listen"),
            height=30,
            width=48,
            corner_radius=15,
            fg_color=pal.chip_bg,
            hover_color=pal.chip_hover,
            text_color=pal.accent_secondary,
            font=(FONT_UI, 12),
            command=lambda w=card_word.word: self.audio.pronounce_async(w, cache_audio=self._settings_provider().cache_audio),
        ).pack(pady=(2, 22))

        if not self._review_revealed:
            ctk.CTkButton(
                flash,
                text="Reveal Definition  (Space)",
                height=42,
                width=240,
                corner_radius=12,
                fg_color=pal.accent,
                hover_color=pal.accent_hover,
                text_color="#FFFFFF" if pal.name == "paper" else "#0C0E18",
                font=(FONT_UI, 13, "bold"),
                command=self._reveal_flashcard,
            ).pack(pady=(6, 40))
        else:
            ctk.CTkFrame(flash, fg_color=pal.border, height=1).pack(fill="x", padx=48, pady=(0, 18))
            ctk.CTkLabel(
                flash,
                text=card_word.summary,
                font=(FONT_UI, 16),
                text_color=pal.text,
                justify="center",
                wraplength=640,
            ).pack(padx=36, pady=(0, 10))
            if card_word.note:
                ctk.CTkLabel(
                    flash,
                    text=f'"{card_word.note}"',
                    font=(FONT_UI, 12, "italic"),
                    text_color=pal.text_muted,
                    justify="center",
                    wraplength=620,
                ).pack(padx=36, pady=(0, 18))

            rate_row = ctk.CTkFrame(flash, fg_color="transparent")
            rate_row.pack(pady=(8, 30))
            ratings = [
                ("Again", 1, pal.danger_soft, pal.danger),
                ("Hard", 2, pal.surface_alt, pal.warning),
                ("Good", 3, pal.accent_soft, pal.accent),
                ("Easy", 4, pal.success_soft, pal.success),
            ]
            for label, q, bg_c, fg_c in ratings:
                ctk.CTkButton(
                    rate_row,
                    text=label,
                    width=112,
                    height=38,
                    corner_radius=11,
                    fg_color=bg_c,
                    hover_color=pal.surface_hover,
                    text_color=fg_c,
                    border_width=1,
                    border_color=fg_c,
                    font=(FONT_UI, 12, "bold"),
                    command=lambda quality=q, w=card_word.word: self._rate_flashcard(w, quality),
                ).pack(side="left", padx=6)

    def _reveal_flashcard(self) -> None:
        self._review_revealed = True
        self._render_active_tab()

    def _rate_flashcard(self, word: str, quality: int) -> None:
        if not self._review_is_starter:
            self.store.record_review(word, quality)
        self._review_done_count += 1
        self._review_idx += 1
        self._review_revealed = False
        self._refresh_sidebar_badges()
        self._render_active_tab()

    # ------------------------------------------------------------------
    # View 5: History Timeline
    # ------------------------------------------------------------------
    def _render_history(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=24)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 12))
        left = ctk.CTkFrame(head, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text="History", font=(FONT_DISPLAY, 28, "bold"), text_color=pal.text).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text="Stored 100% locally on your device. Never logged or shared.",
            font=(FONT_UI, 13),
            text_color=pal.text_muted,
        ).pack(anchor="w")

        clear_text = "Confirm Clear All?" if self._history_confirm_clear else "Clear History"
        ctk.CTkButton(
            head,
            text=clear_text,
            height=34,
            corner_radius=10,
            fg_color=pal.danger_soft if self._history_confirm_clear else pal.surface,
            hover_color=pal.danger_soft,
            text_color=pal.danger,
            border_width=1,
            border_color=pal.danger if self._history_confirm_clear else pal.border,
            font=(FONT_UI, 12, "bold"),
            command=self._handle_clear_history,
        ).pack(side="right", pady=8)

        ctrl = ctk.CTkFrame(wrap, fg_color="transparent")
        ctrl.pack(fill="x", pady=(0, 14))
        q_entry = ctk.CTkEntry(
            ctrl,
            placeholder_text="Search lookup history…",
            height=34,
            corner_radius=10,
            fg_color=pal.surface,
            border_color=pal.border,
            text_color=pal.text,
        )
        q_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        if self._history_query:
            q_entry.insert(0, self._history_query)
        q_entry.bind("<Return>", lambda _e: self._apply_history_search(q_entry.get()))
        ctk.CTkButton(
            ctrl,
            text="Search",
            width=76,
            height=34,
            corner_radius=10,
            fg_color=pal.surface_alt,
            hover_color=pal.surface_hover,
            text_color=pal.text,
            command=lambda: self._apply_history_search(q_entry.get()),
        ).pack(side="right")

        items = self.store.get_history(query=self._history_query, limit=120)
        if not items:
            empty = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=16, border_width=1, border_color=pal.border)
            empty.pack(fill="x", pady=12)
            ctk.CTkLabel(empty, text="◷", font=(FONT_UI, 34), text_color=pal.text_subtle).pack(pady=(28, 6))
            ctk.CTkLabel(empty, text="No lookups recorded yet", font=(FONT_DISPLAY, 18, "bold"), text_color=pal.text).pack()
            ctk.CTkLabel(
                empty,
                text="Highlight any word and press Ctrl+Shift+D to start building your timeline.",
                font=(FONT_UI, 12),
                text_color=pal.text_muted,
            ).pack(pady=(4, 28))
            return

        groups: dict[str, list[HistoryItem]] = {}
        today = date.today()
        for item in items:
            try:
                day = datetime.fromisoformat(item.looked_up_at).date()
                delta = (today - day).days
                bucket = "Today" if delta == 0 else ("Yesterday" if delta == 1 else "Earlier")
            except ValueError:
                bucket = "Earlier"
            groups.setdefault(bucket, []).append(item)

        for label in ("Today", "Yesterday", "Earlier"):
            bucket_items = groups.get(label)
            if not bucket_items:
                continue
            ctk.CTkLabel(wrap, text=label.upper(), font=(FONT_UI, 10, "bold"), text_color=pal.text_subtle).pack(
                anchor="w", pady=(10, 4)
            )
            for h in bucket_items:
                row = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=12, border_width=1, border_color=pal.border)
                row.pack(fill="x", pady=3)
                inner = ctk.CTkFrame(row, fg_color="transparent")
                inner.pack(fill="x", padx=16, pady=10)

                ctk.CTkButton(
                    inner,
                    text=h.word,
                    anchor="w",
                    width=130,
                    height=28,
                    corner_radius=8,
                    fg_color="transparent",
                    hover_color=pal.surface_hover,
                    text_color=pal.text,
                    font=(FONT_DISPLAY, 15, "bold"),
                    command=lambda w=h.word: self._open_word(w),
                ).pack(side="left", padx=(0, 8))

                ctk.CTkLabel(
                    inner,
                    text=h.summary[:82] + ("…" if len(h.summary) > 82 else ""),
                    font=(FONT_UI, 12),
                    text_color=pal.text_muted,
                    anchor="w",
                ).pack(side="left", fill="x", expand=True)

                if h.lookup_count > 1:
                    ctk.CTkLabel(
                        inner,
                        text=f"×{h.lookup_count}",
                        font=(FONT_MONO, 10, "bold"),
                        fg_color=pal.chip_bg,
                        text_color=pal.text_subtle,
                        corner_radius=7,
                        padx=6,
                        pady=2,
                    ).pack(side="left", padx=6)

                if h.source_app:
                    ctk.CTkLabel(
                        inner,
                        text=h.source_app,
                        font=(FONT_UI, 10),
                        text_color=pal.text_subtle,
                    ).pack(side="left", padx=6)

                ctk.CTkButton(
                    inner,
                    text="×",
                    width=26,
                    height=26,
                    corner_radius=8,
                    fg_color="transparent",
                    hover_color=pal.danger_soft,
                    text_color=pal.text_subtle,
                    command=lambda w=h.word: self._delete_history(w),
                ).pack(side="right")

    def _apply_history_search(self, q: str) -> None:
        self._history_query = q.strip()
        self._history_confirm_clear = False
        self._render_active_tab()

    def _handle_clear_history(self) -> None:
        if not self._history_confirm_clear:
            self._history_confirm_clear = True
            self._render_active_tab()
            return
        self.store.clear_history()
        self._history_confirm_clear = False
        self._render_active_tab()
        self._show_toast("History cleared", kind="success")

    def _delete_history(self, word: str) -> None:
        self.store.delete_history_item(word)
        self._render_active_tab()

    # ------------------------------------------------------------------
    # View 6: Settings
    # ------------------------------------------------------------------
    def _render_settings(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=32, pady=24)
        settings = self._settings_provider()

        ctk.CTkLabel(wrap, text="Settings", font=(FONT_DISPLAY, 28, "bold"), text_color=pal.text, anchor="w").pack(
            anchor="w"
        )
        ctk.CTkLabel(
            wrap,
            text="Tune the floating glass popup, dictionary engine, privacy guardrails, and shortcuts.",
            font=(FONT_UI, 13),
            text_color=pal.text_muted,
            anchor="w",
        ).pack(anchor="w", pady=(0, 16))

        def _section(title: str) -> ctk.CTkFrame:
            card = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=16, border_width=1, border_color=pal.border)
            card.pack(fill="x", pady=(0, 14))
            ctk.CTkLabel(card, text=title, font=(FONT_UI, 14, "bold"), text_color=pal.text).pack(
                anchor="w", padx=20, pady=(16, 8)
            )
            return card

        # --- Appearance ---
        sec_ui = _section("Appearance & Floaty Popup")
        t_row = ctk.CTkFrame(sec_ui, fg_color="transparent")
        t_row.pack(fill="x", padx=20, pady=(2, 10))
        ctk.CTkLabel(t_row, text="Theme Preset", font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
        for tkey, tpal in THEMES.items():
            active = settings.theme == tkey
            ctk.CTkButton(
                t_row,
                text=tpal.label,
                height=30,
                corner_radius=10,
                fg_color=pal.accent_soft if active else pal.surface_alt,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.accent if active else pal.border,
                text_color=pal.accent if active else pal.text_muted,
                font=(FONT_UI, 11, "bold" if active else "normal"),
                command=lambda k=tkey: self._update_setting(theme=k, rebuild=True),
            ).pack(side="left", padx=(0, 6))

        style_row = ctk.CTkFrame(sec_ui, fg_color="transparent")
        style_row.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(style_row, text="Popup Backdrop", font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
        style_map = {"Acrylic Glass": "acrylic", "Soft Translucent": "translucent", "Solid Card": "solid"}
        rev_style = {v: k for k, v in style_map.items()}
        ctk.CTkOptionMenu(
            style_row,
            values=list(style_map.keys()),
            variable=tk.StringVar(value=rev_style.get(settings.popup_style, "Acrylic Glass")),
            width=180,
            fg_color=pal.surface_alt,
            button_color=pal.chip_bg,
            text_color=pal.text,
            command=lambda label: self._update_setting(popup_style=style_map[label]),
        ).pack(side="left")

        op_row = ctk.CTkFrame(sec_ui, fg_color="transparent")
        op_row.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(op_row, text="Popup Opacity", font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
        op_val = ctk.CTkLabel(op_row, text=f"{round(settings.popup_opacity * 100)}%", font=(FONT_MONO, 11), text_color=pal.accent_secondary, width=48)
        op_slider = ctk.CTkSlider(
            op_row,
            from_=0.75,
            to=1.0,
            number_of_steps=25,
            width=210,
            progress_color=pal.accent,
            command=lambda v: (op_val.configure(text=f"{round(v * 100)}%"), self._update_setting(popup_opacity=round(float(v), 2), toast=False)),
        )
        op_slider.set(settings.popup_opacity)
        op_slider.pack(side="left", padx=(0, 10))
        op_val.pack(side="left")

        fs_row = ctk.CTkFrame(sec_ui, fg_color="transparent")
        fs_row.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(fs_row, text="Popup Font Scale", font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
        fs_val = ctk.CTkLabel(fs_row, text=f"{settings.font_scale:.2f}×", font=(FONT_MONO, 11), text_color=pal.accent_secondary, width=48)
        fs_slider = ctk.CTkSlider(
            fs_row,
            from_=0.85,
            to=1.30,
            number_of_steps=9,
            width=210,
            progress_color=pal.accent,
            command=lambda v: (fs_val.configure(text=f"{float(v):.2f}×"), self._update_setting(font_scale=round(float(v), 2), toast=False)),
        )
        fs_slider.set(settings.font_scale)
        fs_slider.pack(side="left", padx=(0, 10))
        fs_val.pack(side="left")

        ad_row = ctk.CTkFrame(sec_ui, fg_color="transparent")
        ad_row.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(ad_row, text="Auto-Dismiss Timer", font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
        ad_lbl_txt = "Off" if settings.auto_dismiss_seconds == 0 else f"{settings.auto_dismiss_seconds}s"
        ad_val = ctk.CTkLabel(ad_row, text=ad_lbl_txt, font=(FONT_MONO, 11), text_color=pal.accent_secondary, width=48)
        ad_slider = ctk.CTkSlider(
            ad_row,
            from_=0,
            to=30,
            number_of_steps=30,
            width=210,
            progress_color=pal.accent,
            command=lambda v: (
                ad_val.configure(text="Off" if round(v) == 0 else f"{round(v)}s"),
                self._update_setting(auto_dismiss_seconds=round(v), toast=False),
            ),
        )
        ad_slider.set(settings.auto_dismiss_seconds)
        ad_slider.pack(side="left", padx=(0, 10))
        ad_val.pack(side="left")

        ety_sw = ctk.CTkSwitch(
            sec_ui,
            text="Show origin & etymology inside quick popup",
            progress_color=pal.accent,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update_setting(show_etymology_in_popup=bool(ety_sw.get())),
        )
        if settings.show_etymology_in_popup:
            ety_sw.select()
        ety_sw.pack(anchor="w", padx=20, pady=(6, 16))

        # --- Hotkeys ---
        sec_hk = _section("Global Shortcuts")
        hk_grid = ctk.CTkFrame(sec_hk, fg_color="transparent")
        hk_grid.pack(fill="x", padx=20, pady=(2, 16))
        ctk.CTkLabel(hk_grid, text="Quick Lookup", font=(FONT_UI, 12), text_color=pal.text_muted, width=120, anchor="w").pack(side="left")
        lk_entry = ctk.CTkEntry(hk_grid, width=155, fg_color=pal.surface_alt, border_color=pal.border, text_color=pal.text, font=(FONT_MONO, 12))
        lk_entry.insert(0, settings.lookup_hotkey)
        lk_entry.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(hk_grid, text="Open Studio", font=(FONT_UI, 12), text_color=pal.text_muted, width=100, anchor="w").pack(side="left")
        st_entry = ctk.CTkEntry(hk_grid, width=155, fg_color=pal.surface_alt, border_color=pal.border, text_color=pal.text, font=(FONT_MONO, 12))
        st_entry.insert(0, settings.studio_hotkey)
        st_entry.pack(side="left", padx=(0, 14))

        ctk.CTkButton(
            hk_grid,
            text="Apply",
            width=80,
            height=30,
            corner_radius=9,
            fg_color=pal.accent,
            hover_color=pal.accent_hover,
            text_color="#FFFFFF" if pal.name == "paper" else "#0C0E18",
            font=(FONT_UI, 12, "bold"),
            command=lambda: self._apply_hotkeys(lk_entry.get(), st_entry.get()),
        ).pack(side="left")

        # --- Dictionary & Privacy ---
        sec_dict = _section("Dictionary Engine & Privacy")
        on_sw = ctk.CTkSwitch(
            sec_dict,
            text="Online enrichment (Free Dictionary API + Datamuse, cached permanently)",
            progress_color=pal.accent,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update_setting(online_enrichment=bool(on_sw.get())),
        )
        if settings.online_enrichment:
            on_sw.select()
        on_sw.pack(anchor="w", padx=20, pady=4)

        au_sw = ctk.CTkSwitch(
            sec_dict,
            text="Cache pronunciation audio offline (MP3, capped at 64 MB)",
            progress_color=pal.accent,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update_setting(cache_audio=bool(au_sw.get())),
        )
        if settings.cache_audio:
            au_sw.select()
        au_sw.pack(anchor="w", padx=20, pady=4)

        pv_sw = ctk.CTkSwitch(
            sec_dict,
            text="Private mode (pause local lookup history)",
            progress_color=pal.warning,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update_setting(private_mode=bool(pv_sw.get()), rebuild=True),
        )
        if settings.private_mode:
            pv_sw.select()
        pv_sw.pack(anchor="w", padx=20, pady=(4, 10))

        ctk.CTkLabel(
            sec_dict,
            text="Ignored Apps (comma-separated .exe names protected from lookup capture)",
            font=(FONT_UI, 11),
            text_color=pal.text_subtle,
        ).pack(anchor="w", padx=20, pady=(4, 4))
        ign_row = ctk.CTkFrame(sec_dict, fg_color="transparent")
        ign_row.pack(fill="x", padx=20, pady=(0, 12))
        ign_entry = ctk.CTkEntry(ign_row, fg_color=pal.surface_alt, border_color=pal.border, text_color=pal.text, font=(FONT_MONO, 11))
        ign_entry.insert(0, ", ".join(settings.ignored_apps))
        ign_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            ign_row,
            text="Save List",
            width=84,
            height=30,
            corner_radius=9,
            fg_color=pal.surface_alt,
            hover_color=pal.surface_hover,
            text_color=pal.text,
            command=lambda: self._update_setting(
                ignored_apps=[x.strip().lower() for x in ign_entry.get().split(",") if x.strip()]
            ),
        ).pack(side="right")

        util_row = ctk.CTkFrame(sec_dict, fg_color="transparent")
        util_row.pack(fill="x", padx=20, pady=(2, 16))
        status_lbl = ctk.CTkLabel(util_row, text="", font=(FONT_UI, 11), text_color=pal.accent_secondary)

        ctk.CTkButton(
            util_row,
            text="Download / Repair WordNet",
            height=30,
            corner_radius=9,
            fg_color=pal.accent_soft,
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, 11, "bold"),
            command=lambda lbl=status_lbl: self._repair_wordnet(lbl),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            util_row,
            text="Clear Entry Cache",
            height=30,
            corner_radius=9,
            fg_color=pal.surface_alt,
            hover_color=pal.danger_soft,
            text_color=pal.text_muted,
            font=(FONT_UI, 11),
            command=self._clear_cache,
        ).pack(side="left", padx=(0, 12))
        status_lbl.pack(side="left")

        # --- System & About ---
        sec_sys = _section("System & About")
        st_sw = ctk.CTkSwitch(
            sec_sys,
            text="Launch Whims automatically on Windows sign-in",
            progress_color=pal.accent,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._handle_startup_toggle(bool(st_sw.get())),
        )
        if self._is_in_startup():
            st_sw.select()
        st_sw.pack(anchor="w", padx=20, pady=4)

        min_sw = ctk.CTkSwitch(
            sec_sys,
            text="Start minimized to system tray",
            progress_color=pal.accent,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update_setting(start_minimized=bool(min_sw.get())),
        )
        if settings.start_minimized:
            min_sw.select()
        min_sw.pack(anchor="w", padx=20, pady=(4, 12))

        about_row = ctk.CTkFrame(sec_sys, fg_color=pal.surface_alt, corner_radius=12)
        about_row.pack(fill="x", padx=20, pady=(4, 16))
        ctk.CTkLabel(about_row, text="", image=self._hero_logo_img).pack(side="left", padx=16, pady=14)
        ab_txt = ctk.CTkFrame(about_row, fg_color="transparent")
        ab_txt.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(ab_txt, text=f"Whims Studio  v{__version__}", font=(FONT_DISPLAY, 16, "bold"), text_color=pal.text).pack(anchor="w")
        ctk.CTkLabel(
            ab_txt,
            text="Offline-first hybrid dictionary · WordNet + Free Dictionary API + SQLite Vault",
            font=(FONT_UI, 11),
            text_color=pal.text_muted,
        ).pack(anchor="w")
        ctk.CTkButton(
            about_row,
            text="Test Voice",
            width=86,
            height=30,
            corner_radius=9,
            fg_color=pal.chip_bg,
            hover_color=pal.chip_hover,
            text_color=pal.text,
            command=lambda: self.audio.pronounce_async("serendipity", cache_audio=settings.cache_audio),
        ).pack(side="right", padx=(6, 10))
        ctk.CTkButton(
            about_row,
            text="Data Folder",
            width=92,
            height=30,
            corner_radius=9,
            fg_color=pal.chip_bg,
            hover_color=pal.chip_hover,
            text_color=pal.text,
            command=self._open_data_folder,
        ).pack(side="right", padx=6)

    def _update_setting(self, *, rebuild: bool = False, toast: bool = True, **kwargs: Any) -> None:
        settings = self._settings_provider()
        for key, value in kwargs.items():
            setattr(settings, key, value)
        ok, msg = self._on_settings_changed(settings)
        if rebuild:
            self._rebuild_window_preserving_state()
        if toast:
            self._show_toast(msg if msg else "Preferences saved", kind="success" if ok else "danger")

    def _apply_hotkeys(self, lookup_raw: str, studio_raw: str) -> None:
        lk = normalize_hotkey(lookup_raw)
        st = normalize_hotkey(studio_raw)
        if not is_valid_hotkey(lk) or not is_valid_hotkey(st):
            self._show_toast("Use modifier + key format, e.g. ctrl+shift+d", kind="danger")
            return
        if lk == st:
            self._show_toast("Lookup and Studio shortcuts must differ", kind="danger")
            return
        self._update_setting(lookup_hotkey=lk, studio_hotkey=st, rebuild=True)

    def _repair_wordnet(self, status_lbl: ctk.CTkLabel) -> None:
        with contextlib.suppress(tk.TclError):
            status_lbl.configure(text="Downloading WordNet…")

        def _worker() -> None:
            ok = self.dictionary.repair_wordnet(
                on_progress=lambda m: self.root.after(0, lambda msg=m: status_lbl.configure(text=msg) if self._window_alive() else None)
            )
            self.root.after(
                0,
                lambda: (
                    self._show_toast("WordNet corpus is ready!" if ok else "WordNet download failed — check network", kind="success" if ok else "danger"),
                    self._rebuild_window_preserving_state() if ok else None,
                ),
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _clear_cache(self) -> None:
        removed = self.store.clear_cache()
        self._show_toast(f"Cleared {removed} cached web entries", kind="success")

    def _handle_startup_toggle(self, enabled: bool) -> None:
        ok = self._on_toggle_startup(enabled)
        if ok:
            self._show_toast("Run on Startup enabled" if enabled else "Run on Startup disabled", kind="success")
        else:
            self._show_toast("Startup setting is only supported on Windows", kind="danger")

    def _open_data_folder(self) -> None:
        path = str(get_app_data_dir())
        with contextlib.suppress(OSError, AttributeError):
            os.startfile(path)  # type: ignore[attr-defined]
