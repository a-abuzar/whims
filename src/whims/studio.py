"""Whims Studio — clean monochrome black-and-white liquid-glass companion window."""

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
from .curated import CURATED_LIST, get_word_of_the_day
from .dictionary import DictionaryService
from .hotkeys import format_hotkey_display, is_valid_hotkey, normalize_hotkey
from .models import AppSettings, HistoryItem, SavedWord, WordEntry
from .storage import WhimsStore
from .theme import FONT_MONO, FONT_UI, THEMES, ThemePalette, get_palette, pos_abbrev
from .win_platform import apply_window_chrome, get_monitor_work_area

STUDIO_W = 960
STUDIO_H = 660


class WhimsStudio:
    """Minimal, calm black-and-white companion app for Whims."""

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
        self._active_tab = "lookup"

        self._current_entry: WordEntry | None = None
        self._reader_back: list[WordEntry] = []
        self._reader_syncing = False

        self._vault_collection_id: int | None = None
        self._vault_mastered_only = False
        self._vault_query = ""
        self._vault_sort = "recent"

        self._history_query = ""
        self._history_confirm_clear = False

        self._review_deck: list[SavedWord] = []
        self._review_is_starter = False
        self._review_idx = 0
        self._review_revealed = False
        self._review_done_count = 0

        self._logo_img: ctk.CTkImage | None = None
        self._toast_label: ctk.CTkLabel | None = None
        self._toast_job: str | None = None

    def _pal(self) -> ThemePalette:
        return get_palette(self._settings_provider().theme)

    def _ensure_images(self) -> None:
        if self._logo_img is None:
            icon = render_app_icon(64)
            self._logo_img = ctk.CTkImage(light_image=icon, dark_image=icon, size=(28, 28))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def show(self, *, tab: str | None = None, word: str | None = None) -> None:
        tab_alias = {"discover": "lookup", "dictionary": "lookup", "vault": "saved"}
        if tab:
            self._active_tab = tab_alias.get(tab, tab)
        if word:
            self._active_tab = "lookup"
            self._load_word(word, push_history=True, render=False)

        if self.window is None or not self._window_alive():
            self._build_window()
        else:
            self._refresh_nav()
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
            and self._active_tab == "lookup"
            and self._current_entry
            and self._current_entry.word.lower() == entry.word.lower()
        ):
            self._current_entry = entry
            self._reader_syncing = False
            self._render_active_tab()

    # ------------------------------------------------------------------
    # Shell
    # ------------------------------------------------------------------
    def _build_window(self) -> None:
        pal = self._pal()
        ctk.set_appearance_mode("dark" if pal.is_dark else "light")
        self._ensure_images()

        win = ctk.CTkToplevel(self.root)
        win.title("Whims")
        win.minsize(780, 520)
        win.configure(fg_color=pal.bg)
        win.protocol("WM_DELETE_WINDOW", self.hide)
        win.bind("<space>", self._on_space_key)

        ico = get_asset_path("whims.ico")
        if ico:
            with contextlib.suppress(tk.TclError):
                win.after(120, lambda: win.iconbitmap(str(ico)) if self._window_alive() else None)

        work = get_monitor_work_area(400, 300, fallback_w=win.winfo_screenwidth(), fallback_h=win.winfo_screenheight())
        w = min(STUDIO_W, max(780, work.width - 80))
        h = min(STUDIO_H, max(520, work.height - 80))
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
            backdrop="mica" if self._settings_provider().popup_style == "acrylic" else "none",
            tint_hex=pal.glass_tint,
        )

        # Clean narrow monochrome sidebar
        sidebar = ctk.CTkFrame(win, width=188, fg_color=pal.sidebar, corner_radius=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        ctk.CTkFrame(win, width=1, fg_color=pal.border, corner_radius=0).pack(side="left", fill="y")

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 20))
        ctk.CTkLabel(brand, text="", image=self._logo_img).pack(side="left", padx=(0, 9))
        ctk.CTkLabel(brand, text="Whims", font=(FONT_UI, 16, "bold"), text_color=pal.text).pack(side="left")

        self._nav_buttons.clear()
        nav = ctk.CTkFrame(sidebar, fg_color="transparent")
        nav.pack(fill="x", padx=10)
        for key, label in (
            ("lookup", "Lookup"),
            ("saved", "Saved"),
            ("review", "Review"),
            ("history", "History"),
            ("settings", "Settings"),
        ):
            btn = ctk.CTkButton(
                nav,
                text=label,
                anchor="w",
                height=34,
                corner_radius=8,
                font=(FONT_UI, 13),
                command=lambda k=key: self._switch_tab(k),
            )
            btn.pack(fill="x", pady=2)
            self._nav_buttons[key] = btn

        # Subtle bottom shortcut info
        settings = self._settings_provider()
        foot = ctk.CTkFrame(sidebar, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=16, pady=16)
        ctk.CTkLabel(
            foot,
            text=format_hotkey_display(settings.lookup_hotkey),
            font=(FONT_MONO, 10),
            text_color=pal.text_subtle,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            foot,
            text="Private mode" if settings.private_mode else "Local history on",
            font=(FONT_UI, 10),
            text_color=pal.text_subtle,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        # Content column
        main_col = ctk.CTkFrame(win, fg_color=pal.bg, corner_radius=0)
        main_col.pack(side="left", fill="both", expand=True)

        self._toast_label = ctk.CTkLabel(
            main_col,
            text="",
            font=(FONT_UI, 11),
            fg_color=pal.surface_alt,
            text_color=pal.text,
            corner_radius=8,
            padx=12,
            pady=5,
        )
        self._content = ctk.CTkFrame(main_col, fg_color="transparent")
        self._content.pack(fill="both", expand=True)

        self._refresh_nav()
        self._render_active_tab()
        win.lift()
        win.focus_force()

    def _rebuild(self) -> None:
        if not self._window_alive():
            return
        self.destroy()
        self._build_window()

    def _switch_tab(self, tab: str) -> None:
        self._active_tab = tab
        if tab == "review":
            self._prepare_review_deck()
        self._refresh_nav()
        self._render_active_tab()

    def _refresh_nav(self) -> None:
        if not self._window_alive():
            return
        pal = self._pal()
        stats = self.store.get_stats()
        labels = {
            "lookup": "Lookup",
            "saved": f"Saved   {stats.saved_count}" if stats.saved_count else "Saved",
            "review": f"Review   {stats.due_reviews}" if stats.due_reviews else "Review",
            "history": "History",
            "settings": "Settings",
        }
        for key, btn in self._nav_buttons.items():
            active = key == self._active_tab
            with contextlib.suppress(tk.TclError):
                btn.configure(
                    text=labels[key],
                    fg_color=pal.surface_hover if active else "transparent",
                    hover_color=pal.surface_hover,
                    text_color=pal.text if active else pal.text_subtle,
                    font=(FONT_UI, 13, "bold" if active else "normal"),
                )

    def _show_toast(self, message: str) -> None:
        if not self._toast_label or not self._window_alive():
            return
        with contextlib.suppress(tk.TclError):
            self._toast_label.configure(text=message)
            self._toast_label.place(relx=0.5, rely=0.95, anchor="center")
            self._toast_label.lift()
        if self._toast_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(1800, self._hide_toast)

    def _hide_toast(self) -> None:
        self._toast_job = None
        if self._toast_label and self._window_alive():
            with contextlib.suppress(tk.TclError):
                self._toast_label.place_forget()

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
            scrollbar_button_hover_color=pal.text_subtle,
        )
        scroll.pack(fill="both", expand=True)

        renderer = {
            "lookup": self._render_lookup,
            "saved": self._render_saved,
            "review": self._render_review,
            "history": self._render_history,
            "settings": self._render_settings,
        }.get(self._active_tab, self._render_lookup)
        renderer(scroll, pal)

    # ------------------------------------------------------------------
    # Lookup (Home + Reader combined, zero clutter)
    # ------------------------------------------------------------------
    def _load_word(self, word: str, *, push_history: bool = True, render: bool = True) -> None:
        if push_history and self._current_entry and self._current_entry.word.lower() != word.lower():
            self._reader_back.append(self._current_entry)
        entry = self.dictionary.lookup_entry(word)
        self._current_entry = entry
        settings = self._settings_provider()
        if entry.found and not settings.private_mode:
            self.store.record_lookup(entry, source_app="Whims")

        needs_enrich = settings.online_enrichment and not entry.enriched
        self._reader_syncing = needs_enrich
        if needs_enrich:
            self.dictionary.enrich_async(
                entry,
                lambda enr: self.root.after(0, self.notify_entry_enriched, enr),
            )
        if render:
            self._refresh_nav()
            self._render_active_tab()

    def _render_lookup(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=36, pady=28)

        # Clean search bar
        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x", pady=(0, 6))

        if self._reader_back:
            ctk.CTkButton(
                top,
                text="←",
                width=34,
                height=38,
                corner_radius=10,
                fg_color=pal.surface,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.border,
                text_color=pal.text,
                command=self._go_back,
            ).pack(side="left", padx=(0, 8))

        bar = ctk.CTkFrame(
            top,
            fg_color=pal.surface,
            corner_radius=10,
            border_width=1,
            border_color=pal.border_strong,
        )
        bar.pack(side="left", fill="x", expand=True)

        search_entry = ctk.CTkEntry(
            bar,
            placeholder_text="Search any word or phrase…",
            height=36,
            border_width=0,
            fg_color="transparent",
            text_color=pal.text,
            placeholder_text_color=pal.text_subtle,
            font=(FONT_UI, 14),
        )
        search_entry.pack(side="left", fill="x", expand=True, padx=(14, 8), pady=2)

        def _submit(_e: Any = None) -> None:
            q = search_entry.get().strip()
            if q:
                self._load_word(q)

        ctk.CTkButton(
            bar,
            text="Define",
            width=72,
            height=30,
            corner_radius=7,
            fg_color=pal.accent,
            hover_color=pal.accent_hover,
            text_color=pal.accent_text,
            font=(FONT_UI, 12, "bold"),
            command=_submit,
        ).pack(side="right", padx=6, pady=4)

        ac_box = ctk.CTkFrame(wrap, fg_color="transparent")
        ac_box.pack(fill="x", pady=(2, 16))

        def _on_key(ev: tk.Event) -> None:
            if ev.keysym in {"Return", "Escape"}:
                return
            for w in ac_box.winfo_children():
                w.destroy()
            q = search_entry.get().strip()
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
                    height=24,
                    width=max(44, len(m) * 8 + 16),
                    corner_radius=6,
                    fg_color=pal.chip_bg,
                    hover_color=pal.chip_hover,
                    text_color=pal.text_muted,
                    font=(FONT_UI, 11),
                    command=lambda w=m: self._load_word(w),
                ).pack(side="left", padx=(0, 6))

        search_entry.bind("<Return>", _submit)
        search_entry.bind("<KeyRelease>", _on_key)

        entry = self._current_entry or get_word_of_the_day()
        is_wotd = self._current_entry is None

        # Clean glass entry card
        card = ctk.CTkFrame(
            wrap,
            fg_color=pal.surface,
            corner_radius=14,
            border_width=1,
            border_color=pal.border,
        )
        card.pack(fill="x", pady=(0, 22))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=24, pady=22)

        if is_wotd:
            ctk.CTkLabel(
                inner,
                text="Word of the day",
                font=(FONT_UI, 11),
                text_color=pal.text_subtle,
                anchor="w",
            ).pack(anchor="w", pady=(0, 4))

        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")
        ctk.CTkLabel(head, text=entry.word, font=(FONT_UI, 28, "bold"), text_color=pal.text).pack(side="left")

        if entry.phonetic:
            ctk.CTkLabel(
                head,
                text=entry.phonetic,
                font=(FONT_UI, 13),
                text_color=pal.text_subtle,
            ).pack(side="left", padx=(12, 0), pady=(6, 0))

        if entry.found:
            saved = self.store.is_saved(entry.word)
            ctk.CTkButton(
                head,
                text="★ Saved" if saved else "☆ Save",
                height=30,
                width=78,
                corner_radius=8,
                fg_color=pal.surface_alt,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.border,
                text_color=pal.text if saved else pal.text_muted,
                font=(FONT_UI, 11),
                command=lambda e=entry: self._toggle_save(e),
            ).pack(side="right", padx=(6, 0))

            ctk.CTkButton(
                head,
                text="Listen",
                height=30,
                width=64,
                corner_radius=8,
                fg_color=pal.surface_alt,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.border,
                text_color=pal.text_muted,
                font=(FONT_UI, 11),
                command=lambda e=entry: self.audio.pronounce_async(
                    e.word, e.audio_url, cache_audio=self._settings_provider().cache_audio
                ),
            ).pack(side="right", padx=(6, 0))

            ctk.CTkButton(
                head,
                text="Copy",
                height=30,
                width=58,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_subtle,
                font=(FONT_UI, 11),
                command=lambda e=entry: self._copy(e.to_plain_text(), "Copied"),
            ).pack(side="right")

        ctk.CTkFrame(inner, fg_color=pal.border, height=1).pack(fill="x", pady=(14, 12))

        if entry.found:
            if entry.lemma and entry.lemma.lower() != entry.word.lower():
                ctk.CTkLabel(
                    inner,
                    text=f"Base form: {entry.lemma}",
                    font=(FONT_UI, 11, "italic"),
                    text_color=pal.text_subtle,
                    anchor="w",
                ).pack(anchor="w", pady=(0, 6))

            for pos, senses in entry.grouped_senses(max_per_pos=4):
                abbr = pos_abbrev(pos) or pos
                ctk.CTkLabel(
                    inner,
                    text=abbr,
                    font=(FONT_UI, 11, "italic"),
                    text_color=pal.text_subtle,
                    anchor="w",
                ).pack(anchor="w", pady=(6, 2))
                for i, s in enumerate(senses, 1):
                    ctk.CTkLabel(
                        inner,
                        text=f"{i}.  {s.definition}",
                        font=(FONT_UI, 14),
                        text_color=pal.text,
                        justify="left",
                        anchor="w",
                        wraplength=630,
                    ).pack(anchor="w", pady=2)
                    if s.example:
                        ctk.CTkLabel(
                            inner,
                            text=f'      "{s.example}"',
                            font=(FONT_UI, 12, "italic"),
                            text_color=pal.text_subtle,
                            justify="left",
                            anchor="w",
                            wraplength=610,
                        ).pack(anchor="w", pady=(0, 4))

            if entry.all_synonyms:
                ctk.CTkLabel(
                    inner,
                    text="Similar",
                    font=(FONT_UI, 11),
                    text_color=pal.text_subtle,
                    anchor="w",
                ).pack(anchor="w", pady=(12, 4))
                self._chip_row(inner, entry.all_synonyms[:8], pal)

            if entry.etymology:
                ctk.CTkLabel(
                    inner,
                    text=f"Origin — {entry.etymology}",
                    font=(FONT_UI, 11),
                    text_color=pal.text_subtle,
                    justify="left",
                    anchor="w",
                    wraplength=630,
                ).pack(anchor="w", pady=(14, 0))

            # Optional compact note row when already saved or user wants a note
            if not is_wotd:
                saved_obj = self.store.get_saved_word(entry.word)
                note_row = ctk.CTkFrame(inner, fg_color="transparent")
                note_row.pack(fill="x", pady=(16, 0))
                note_input = ctk.CTkEntry(
                    note_row,
                    placeholder_text="Add a personal note…",
                    height=32,
                    corner_radius=8,
                    fg_color=pal.surface_alt,
                    border_width=1,
                    border_color=pal.border,
                    text_color=pal.text,
                    font=(FONT_UI, 12),
                )
                note_input.pack(side="left", fill="x", expand=True, padx=(0, 8))
                if saved_obj and saved_obj.note:
                    note_input.insert(0, saved_obj.note)
                ctk.CTkButton(
                    note_row,
                    text="Save note",
                    height=32,
                    width=84,
                    corner_radius=8,
                    fg_color=pal.surface_alt,
                    hover_color=pal.surface_hover,
                    border_width=1,
                    border_color=pal.border,
                    text_color=pal.text,
                    font=(FONT_UI, 11),
                    command=lambda e=entry, ni=note_input: self._save_note(e, ni.get()),
                ).pack(side="right")
        else:
            ctk.CTkLabel(
                inner,
                text="No definition found.",
                font=(FONT_UI, 14),
                text_color=pal.text_muted,
            ).pack(anchor="w", pady=(4, 8))
            if entry.suggestions:
                self._chip_row(inner, entry.suggestions[:6], pal)

        # Quiet curated word strip below
        ctk.CTkLabel(
            wrap,
            text="Browse",
            font=(FONT_UI, 12, "bold"),
            text_color=pal.text_subtle,
            anchor="w",
        ).pack(anchor="w", pady=(0, 8))
        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="cur")
        for idx, item in enumerate(CURATED_LIST[:9]):
            r, c = divmod(idx, 3)
            cell = ctk.CTkButton(
                grid,
                text=f"{item.word}",
                anchor="w",
                height=36,
                corner_radius=9,
                fg_color=pal.surface,
                hover_color=pal.surface_hover,
                border_width=1,
                border_color=pal.border,
                text_color=pal.text_muted,
                font=(FONT_UI, 12),
                command=lambda w=item.word: self._load_word(w),
            )
            cell.grid(row=r, column=c, sticky="ew", padx=(0 if c == 0 else 4, 0 if c == 2 else 4), pady=4)

    def _chip_row(self, parent: ctk.CTkBaseClass, words: list[str], pal: ThemePalette) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x")
        used = 0
        for w in words:
            est = len(w) * 7 + 20
            if used > 0 and used + est > 620:
                row = ctk.CTkFrame(parent, fg_color="transparent")
                row.pack(fill="x", pady=(4, 0))
                used = 0
            ctk.CTkButton(
                row,
                text=w,
                height=26,
                width=max(44, est - 4),
                corner_radius=6,
                fg_color=pal.chip_bg,
                hover_color=pal.chip_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, 11),
                command=lambda word=w: self._load_word(word),
            ).pack(side="left", padx=(0, 6))
            used += est

    def _go_back(self) -> None:
        if not self._reader_back:
            return
        self._current_entry = self._reader_back.pop()
        self._reader_syncing = False
        self._render_active_tab()

    def _toggle_save(self, entry: WordEntry) -> None:
        if self.store.is_saved(entry.word):
            self.store.remove_saved_word(entry.word)
            self._show_toast("Removed")
        else:
            self.store.save_word(entry)
            self._show_toast("Saved")
        self._refresh_nav()
        self._render_active_tab()

    def _save_note(self, entry: WordEntry, note: str) -> None:
        self.store.save_word(entry, note=note.strip())
        self._refresh_nav()
        self._show_toast("Note saved")

    def _copy(self, text: str, msg: str) -> None:
        with contextlib.suppress(tk.TclError):
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        self._show_toast(msg)

    # ------------------------------------------------------------------
    # Saved words
    # ------------------------------------------------------------------
    def _render_saved(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=36, pady=28)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(head, text="Saved", font=(FONT_UI, 22, "bold"), text_color=pal.text).pack(side="left")

        ctk.CTkButton(
            head,
            text="Export",
            height=30,
            width=72,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border,
            text_color=pal.text,
            font=(FONT_UI, 11),
            command=self._export_dialog,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            head,
            text="+ Folder",
            height=30,
            width=78,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border,
            text_color=pal.text_muted,
            font=(FONT_UI, 11),
            command=self._new_collection,
        ).pack(side="right")

        cols = self.store.list_collections()
        pills = ctk.CTkFrame(wrap, fg_color="transparent")
        pills.pack(fill="x", pady=(0, 12))

        def _pill(label: str, active: bool, cmd: Callable[[], None]) -> None:
            ctk.CTkButton(
                pills,
                text=label,
                height=26,
                corner_radius=6,
                fg_color=pal.surface_hover if active else "transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text if active else pal.text_subtle,
                font=(FONT_UI, 11, "bold" if active else "normal"),
                command=cmd,
            ).pack(side="left", padx=(0, 4))

        _pill("All", self._vault_collection_id is None and not self._vault_mastered_only, lambda: self._set_filter(None, False))
        _pill("Mastered", self._vault_mastered_only, lambda: self._set_filter(None, True))
        for c in cols:
            _pill(c.name, self._vault_collection_id == c.id and not self._vault_mastered_only, lambda cid=c.id: self._set_filter(cid, False))

        ctrl = ctk.CTkFrame(wrap, fg_color="transparent")
        ctrl.pack(fill="x", pady=(0, 14))
        q = ctk.CTkEntry(
            ctrl,
            placeholder_text="Filter saved words…",
            height=32,
            corner_radius=8,
            fg_color=pal.surface,
            border_color=pal.border,
            text_color=pal.text,
            font=(FONT_UI, 12),
        )
        q.pack(side="left", fill="x", expand=True, padx=(0, 8))
        if self._vault_query:
            q.insert(0, self._vault_query)
        q.bind("<Return>", lambda _e: self._apply_vault_query(q.get()))

        sort_map = {"Recent": "recent", "A–Z": "alpha", "Review": "review"}
        rev = {v: k for k, v in sort_map.items()}
        ctk.CTkOptionMenu(
            ctrl,
            values=list(sort_map.keys()),
            variable=tk.StringVar(value=rev.get(self._vault_sort, "Recent")),
            width=100,
            height=32,
            corner_radius=8,
            fg_color=pal.surface,
            button_color=pal.chip_bg,
            text_color=pal.text,
            command=lambda v: self._set_sort(sort_map[v]),
        ).pack(side="right")

        words = self.store.list_saved_words(
            collection_id=self._vault_collection_id,
            mastered_only=self._vault_mastered_only,
            query=self._vault_query,
            sort_by=self._vault_sort,
        )
        if not words:
            ctk.CTkLabel(
                wrap,
                text="No saved words yet. Star any word from the popup or Lookup view.",
                font=(FONT_UI, 13),
                text_color=pal.text_subtle,
            ).pack(anchor="w", pady=16)
            return

        for sw in words:
            row = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=10, border_width=1, border_color=pal.border)
            row.pack(fill="x", pady=4)
            inner = ctk.CTkFrame(row, fg_color="transparent")
            inner.pack(fill="x", padx=16, pady=10)

            ctk.CTkButton(
                inner,
                text=sw.word,
                anchor="w",
                width=120,
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text,
                font=(FONT_UI, 13, "bold"),
                command=lambda w=sw.word: self._open_in_lookup(w),
            ).pack(side="left", padx=(0, 8))

            ctk.CTkLabel(
                inner,
                text=sw.summary[:72] + ("…" if len(sw.summary) > 72 else ""),
                font=(FONT_UI, 12),
                text_color=pal.text_muted,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

            ctk.CTkButton(
                inner,
                text="✓" if sw.mastered else "○",
                width=26,
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text if sw.mastered else pal.text_subtle,
                command=lambda w=sw.word, m=not sw.mastered: self._toggle_mastered(w, m),
            ).pack(side="right", padx=(2, 0))
            ctk.CTkButton(
                inner,
                text="×",
                width=26,
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_subtle,
                command=lambda w=sw.word: self._remove_saved(w),
            ).pack(side="right")

    def _open_in_lookup(self, word: str) -> None:
        self._active_tab = "lookup"
        self._load_word(word, push_history=True, render=True)

    def _set_filter(self, col_id: int | None, mastered: bool) -> None:
        self._vault_collection_id = col_id
        self._vault_mastered_only = mastered
        self._render_active_tab()

    def _apply_vault_query(self, q: str) -> None:
        self._vault_query = q.strip()
        self._render_active_tab()

    def _set_sort(self, sort_by: str) -> None:
        self._vault_sort = sort_by
        self._render_active_tab()

    def _toggle_mastered(self, word: str, mastered: bool) -> None:
        self.store.set_word_mastered(word, mastered)
        self._render_active_tab()

    def _remove_saved(self, word: str) -> None:
        self.store.remove_saved_word(word)
        self._refresh_nav()
        self._render_active_tab()

    def _new_collection(self) -> None:
        dialog = ctk.CTkInputDialog(text="Folder name:", title="New Folder")
        name = dialog.get_input()
        if name and name.strip() and self.store.create_collection(name.strip(), accent="#A1A1AA"):
            self._show_toast("Folder created")
            self._render_active_tab()

    def _export_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.window,
            title="Export Saved Words",
            defaultextension=".md",
            filetypes=[
                ("Markdown", "*.md"),
                ("CSV", "*.csv"),
                ("Anki TSV", "*.tsv"),
                ("JSON", "*.json"),
            ],
        )
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        fmt = {".md": "md", ".csv": "csv", ".tsv": "anki", ".json": "json"}.get(ext, "md")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.store.export_vault(fmt))
            self._show_toast("Exported")
        except OSError:
            self._show_toast("Export failed")

    # ------------------------------------------------------------------
    # Review flashcards (minimal B&W)
    # ------------------------------------------------------------------
    def _prepare_review_deck(self) -> None:
        due = self.store.get_due_reviews(limit=20)
        if due:
            self._review_deck = due
            self._review_is_starter = False
        else:
            self._review_deck = [
                SavedWord(
                    word=e.word,
                    summary=e.primary_definition,
                    part_of_speech=e.primary_pos,
                    phonetic=e.phonetic,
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
        wrap.pack(fill="both", expand=True, padx=48, pady=36)
        if not self._review_deck:
            self._prepare_review_deck()

        total = len(self._review_deck)
        prog = ctk.CTkProgressBar(wrap, height=3, corner_radius=2, fg_color=pal.border, progress_color=pal.text)
        prog.pack(fill="x", pady=(0, 24))
        prog.set(min(1.0, self._review_idx / max(1, total)))

        if self._review_idx >= total:
            done = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=14, border_width=1, border_color=pal.border)
            done.pack(fill="x", pady=16)
            ctk.CTkLabel(done, text="Done.", font=(FONT_UI, 24, "bold"), text_color=pal.text).pack(pady=(36, 4))
            ctk.CTkLabel(done, text=f"{self._review_done_count} reviewed", font=(FONT_UI, 13), text_color=pal.text_subtle).pack(
                pady=(0, 22)
            )
            ctk.CTkButton(
                done,
                text="Again",
                height=34,
                width=96,
                corner_radius=8,
                fg_color=pal.accent,
                hover_color=pal.accent_hover,
                text_color=pal.accent_text,
                font=(FONT_UI, 12, "bold"),
                command=lambda: (self._prepare_review_deck(), self._render_active_tab()),
            ).pack(pady=(0, 36))
            return

        cw = self._review_deck[self._review_idx]
        card = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=14, border_width=1, border_color=pal.border)
        card.pack(fill="x")

        ctk.CTkLabel(card, text=f"{self._review_idx + 1} / {total}", font=(FONT_MONO, 10), text_color=pal.text_subtle).pack(
            pady=(22, 6)
        )
        ctk.CTkLabel(card, text=cw.word, font=(FONT_UI, 32, "bold"), text_color=pal.text).pack(pady=(4, 4))
        if cw.phonetic:
            ctk.CTkLabel(card, text=cw.phonetic, font=(FONT_UI, 12), text_color=pal.text_subtle).pack(pady=(0, 18))

        if not self._review_revealed:
            ctk.CTkButton(
                card,
                text="Reveal  (Space)",
                height=36,
                width=160,
                corner_radius=8,
                fg_color=pal.accent,
                hover_color=pal.accent_hover,
                text_color=pal.accent_text,
                font=(FONT_UI, 12, "bold"),
                command=lambda: (setattr(self, "_review_revealed", True), self._render_active_tab()),
            ).pack(pady=(8, 40))
        else:
            ctk.CTkFrame(card, fg_color=pal.border, height=1).pack(fill="x", padx=40, pady=(0, 16))
            ctk.CTkLabel(
                card,
                text=cw.summary,
                font=(FONT_UI, 15),
                text_color=pal.text,
                justify="center",
                wraplength=540,
            ).pack(padx=32, pady=(0, 22))
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(pady=(0, 28))
            for label, q in (("Again", 1), ("Hard", 2), ("Good", 3), ("Easy", 4)):
                ctk.CTkButton(
                    row,
                    text=label,
                    width=84,
                    height=32,
                    corner_radius=8,
                    fg_color=pal.accent if q == 3 else pal.surface_alt,
                    hover_color=pal.accent_hover if q == 3 else pal.surface_hover,
                    border_width=0 if q == 3 else 1,
                    border_color=pal.border,
                    text_color=pal.accent_text if q == 3 else pal.text,
                    font=(FONT_UI, 12, "bold" if q == 3 else "normal"),
                    command=lambda quality=q, w=cw.word: self._rate(w, quality),
                ).pack(side="left", padx=5)

    def _rate(self, word: str, quality: int) -> None:
        if not self._review_is_starter:
            self.store.record_review(word, quality)
        self._review_done_count += 1
        self._review_idx += 1
        self._review_revealed = False
        self._refresh_nav()
        self._render_active_tab()

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------
    def _render_history(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=36, pady=28)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(head, text="History", font=(FONT_UI, 22, "bold"), text_color=pal.text).pack(side="left")
        ctk.CTkButton(
            head,
            text="Confirm?" if self._history_confirm_clear else "Clear",
            height=30,
            width=76,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border_strong if self._history_confirm_clear else pal.border,
            text_color=pal.text if self._history_confirm_clear else pal.text_muted,
            font=(FONT_UI, 11),
            command=self._clear_history,
        ).pack(side="right")

        q = ctk.CTkEntry(
            wrap,
            placeholder_text="Search history…",
            height=32,
            corner_radius=8,
            fg_color=pal.surface,
            border_color=pal.border,
            text_color=pal.text,
            font=(FONT_UI, 12),
        )
        q.pack(fill="x", pady=(0, 14))
        if self._history_query:
            q.insert(0, self._history_query)
        q.bind("<Return>", lambda _e: self._search_history(q.get()))

        items = self.store.get_history(query=self._history_query, limit=100)
        if not items:
            ctk.CTkLabel(wrap, text="No history yet.", font=(FONT_UI, 13), text_color=pal.text_subtle).pack(
                anchor="w", pady=12
            )
            return

        groups: dict[str, list[HistoryItem]] = {}
        today = date.today()
        for item in items:
            try:
                delta = (today - datetime.fromisoformat(item.looked_up_at).date()).days
                bucket = "Today" if delta == 0 else ("Yesterday" if delta == 1 else "Earlier")
            except ValueError:
                bucket = "Earlier"
            groups.setdefault(bucket, []).append(item)

        for label in ("Today", "Yesterday", "Earlier"):
            bucket = groups.get(label)
            if not bucket:
                continue
            ctk.CTkLabel(wrap, text=label, font=(FONT_UI, 11), text_color=pal.text_subtle).pack(anchor="w", pady=(8, 4))
            for h in bucket:
                row = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=9, border_width=1, border_color=pal.border)
                row.pack(fill="x", pady=3)
                inner = ctk.CTkFrame(row, fg_color="transparent")
                inner.pack(fill="x", padx=14, pady=8)
                ctk.CTkButton(
                    inner,
                    text=h.word,
                    anchor="w",
                    width=120,
                    height=26,
                    corner_radius=6,
                    fg_color="transparent",
                    hover_color=pal.surface_hover,
                    text_color=pal.text,
                    font=(FONT_UI, 13, "bold"),
                    command=lambda w=h.word: self._open_in_lookup(w),
                ).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(
                    inner,
                    text=h.summary[:72] + ("…" if len(h.summary) > 72 else ""),
                    font=(FONT_UI, 12),
                    text_color=pal.text_muted,
                    anchor="w",
                ).pack(side="left", fill="x", expand=True)
                ctk.CTkButton(
                    inner,
                    text="×",
                    width=24,
                    height=24,
                    corner_radius=6,
                    fg_color="transparent",
                    hover_color=pal.surface_hover,
                    text_color=pal.text_subtle,
                    command=lambda w=h.word: self._delete_hist(w),
                ).pack(side="right")

    def _search_history(self, q: str) -> None:
        self._history_query = q.strip()
        self._history_confirm_clear = False
        self._render_active_tab()

    def _clear_history(self) -> None:
        if not self._history_confirm_clear:
            self._history_confirm_clear = True
            self._render_active_tab()
            return
        self.store.clear_history()
        self._history_confirm_clear = False
        self._render_active_tab()
        self._show_toast("History cleared")

    def _delete_hist(self, word: str) -> None:
        self.store.delete_history_item(word)
        self._render_active_tab()

    # ------------------------------------------------------------------
    # Settings (ultra-clean monochrome list)
    # ------------------------------------------------------------------
    def _render_settings(self, parent: ctk.CTkBaseClass, pal: ThemePalette) -> None:
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=36, pady=28)
        settings = self._settings_provider()

        ctk.CTkLabel(wrap, text="Settings", font=(FONT_UI, 22, "bold"), text_color=pal.text, anchor="w").pack(
            anchor="w", pady=(0, 16)
        )

        card = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=12, border_width=1, border_color=pal.border)
        card.pack(fill="x", pady=(0, 14))

        def _row(label: str) -> ctk.CTkFrame:
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=20, pady=9)
            ctk.CTkLabel(r, text=label, font=(FONT_UI, 12), text_color=pal.text_muted, width=160, anchor="w").pack(side="left")
            return r

        # Theme (Dark / Light)
        t_row = _row("Appearance")
        for key, tpal in THEMES.items():
            active = settings.theme == key
            ctk.CTkButton(
                t_row,
                text=tpal.label,
                height=28,
                width=96,
                corner_radius=7,
                fg_color=pal.accent if active else pal.surface_alt,
                hover_color=pal.accent_hover if active else pal.surface_hover,
                border_width=0 if active else 1,
                border_color=pal.border,
                text_color=pal.accent_text if active else pal.text_muted,
                font=(FONT_UI, 11, "bold" if active else "normal"),
                command=lambda k=key: self._update(theme=k, rebuild=True),
            ).pack(side="left", padx=(0, 6))

        # Auto-dismiss
        ad_row = _row("Auto-dismiss popup")
        ad_txt = "Manual" if settings.auto_dismiss_seconds == 0 else f"{settings.auto_dismiss_seconds}s"
        ad_lbl = ctk.CTkLabel(ad_row, text=ad_txt, font=(FONT_MONO, 11), text_color=pal.text_subtle, width=54)
        ad_sl = ctk.CTkSlider(
            ad_row,
            from_=0,
            to=15,
            number_of_steps=15,
            width=180,
            button_color=pal.text,
            button_hover_color=pal.text_muted,
            progress_color=pal.text_muted,
            command=lambda v: (
                ad_lbl.configure(text="Manual" if round(v) == 0 else f"{round(v)}s"),
                self._update(auto_dismiss_seconds=round(v), toast=False),
            ),
        )
        ad_sl.set(min(15, settings.auto_dismiss_seconds))
        ad_sl.pack(side="left", padx=(0, 8))
        ad_lbl.pack(side="left")

        # Opacity
        op_row = _row("Glass opacity")
        op_lbl = ctk.CTkLabel(op_row, text=f"{round(settings.popup_opacity * 100)}%", font=(FONT_MONO, 11), text_color=pal.text_subtle, width=54)
        op_sl = ctk.CTkSlider(
            op_row,
            from_=0.72,
            to=1.0,
            number_of_steps=28,
            width=180,
            button_color=pal.text,
            button_hover_color=pal.text_muted,
            progress_color=pal.text_muted,
            command=lambda v: (
                op_lbl.configure(text=f"{round(v * 100)}%"),
                self._update(popup_opacity=round(float(v), 2), toast=False),
            ),
        )
        op_sl.set(settings.popup_opacity)
        op_sl.pack(side="left", padx=(0, 8))
        op_lbl.pack(side="left")

        # Backdrop style
        st_row = _row("Glass blur")
        gl_sw = ctk.CTkSwitch(
            st_row,
            text="Windows liquid glass (Acrylic)",
            progress_color=pal.text,
            text_color=pal.text_muted,
            font=(FONT_UI, 12),
            command=lambda: self._update(popup_style="acrylic" if gl_sw.get() else "solid", rebuild=True),
        )
        if settings.popup_style == "acrylic":
            gl_sw.select()
        gl_sw.pack(side="left")

        # Hotkeys
        hk_row = _row("Shortcuts")
        lk = ctk.CTkEntry(hk_row, width=124, height=28, corner_radius=7, fg_color=pal.surface_alt, border_color=pal.border, text_color=pal.text, font=(FONT_MONO, 11))
        lk.insert(0, settings.lookup_hotkey)
        lk.pack(side="left", padx=(0, 8))
        st = ctk.CTkEntry(hk_row, width=124, height=28, corner_radius=7, fg_color=pal.surface_alt, border_color=pal.border, text_color=pal.text, font=(FONT_MONO, 11))
        st.insert(0, settings.studio_hotkey)
        st.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            hk_row,
            text="Apply",
            height=28,
            width=64,
            corner_radius=7,
            fg_color=pal.accent,
            hover_color=pal.accent_hover,
            text_color=pal.accent_text,
            font=(FONT_UI, 11, "bold"),
            command=lambda: self._apply_hotkeys(lk.get(), st.get()),
        ).pack(side="left")

        # Toggles card
        tcard = ctk.CTkFrame(wrap, fg_color=pal.surface, corner_radius=12, border_width=1, border_color=pal.border)
        tcard.pack(fill="x", pady=(0, 14))

        def _toggle(label: str, initial: bool, cb: Callable[[bool], None]) -> None:
            sw = ctk.CTkSwitch(
                tcard,
                text=label,
                progress_color=pal.text,
                text_color=pal.text_muted,
                font=(FONT_UI, 12),
                command=lambda: cb(bool(sw.get())),
            )
            if initial:
                sw.select()
            sw.pack(anchor="w", padx=20, pady=7)

        _toggle("Online dictionary enrichment (cached locally)", settings.online_enrichment, lambda v: self._update(online_enrichment=v))
        _toggle("Cache pronunciation audio offline", settings.cache_audio, lambda v: self._update(cache_audio=v))
        _toggle("Private mode (pause local history)", settings.private_mode, lambda v: self._update(private_mode=v, rebuild=True))
        _toggle("Launch minimized on Windows sign-in", self._is_in_startup(), self._handle_startup)
        _toggle("Start minimized to system tray", settings.start_minimized, lambda v: self._update(start_minimized=v))

        # Actions
        acard = ctk.CTkFrame(wrap, fg_color="transparent")
        acard.pack(fill="x", pady=(2, 0))
        ctk.CTkButton(
            acard,
            text="Repair WordNet",
            height=30,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border,
            text_color=pal.text_muted,
            font=(FONT_UI, 11),
            command=self._repair_wordnet,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            acard,
            text="Clear Cache",
            height=30,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border,
            text_color=pal.text_muted,
            font=(FONT_UI, 11),
            command=lambda: (self.store.clear_cache(), self._show_toast("Cache cleared")),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            acard,
            text="Data Folder",
            height=30,
            corner_radius=8,
            fg_color=pal.surface,
            hover_color=pal.surface_hover,
            border_width=1,
            border_color=pal.border,
            text_color=pal.text_muted,
            font=(FONT_UI, 11),
            command=self._open_data_folder,
        ).pack(side="left")

        ctk.CTkLabel(
            acard,
            text=f"Whims v{__version__}",
            font=(FONT_MONO, 10),
            text_color=pal.text_subtle,
        ).pack(side="right", pady=6)

    def _update(self, *, rebuild: bool = False, toast: bool = True, **kwargs: Any) -> None:
        settings = self._settings_provider()
        for k, v in kwargs.items():
            setattr(settings, k, v)
        ok, msg = self._on_settings_changed(settings)
        if rebuild:
            self._rebuild()
        if toast:
            self._show_toast(msg if not ok else "Saved")

    def _apply_hotkeys(self, lookup_raw: str, studio_raw: str) -> None:
        lk = normalize_hotkey(lookup_raw)
        st = normalize_hotkey(studio_raw)
        if not is_valid_hotkey(lk) or not is_valid_hotkey(st) or lk == st:
            self._show_toast("Invalid or duplicate shortcut")
            return
        self._update(lookup_hotkey=lk, studio_hotkey=st, rebuild=True)

    def _repair_wordnet(self) -> None:
        self._show_toast("Checking WordNet…")

        def _work() -> None:
            ok = self.dictionary.repair_wordnet()
            self.root.after(0, lambda: self._show_toast("WordNet ready" if ok else "Download failed"))

        threading.Thread(target=_work, daemon=True).start()

    def _handle_startup(self, enabled: bool) -> None:
        ok = self._on_toggle_startup(enabled)
        self._show_toast("Startup updated" if ok else "Windows only")

    def _open_data_folder(self) -> None:
        with contextlib.suppress(OSError, AttributeError):
            os.startfile(str(get_app_data_dir()))  # type: ignore[attr-defined]
