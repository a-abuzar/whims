"""Compact, non-interruptive monochrome liquid-glass lookup popup for Whims."""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from .audio import AudioService
from .models import AppSettings, WordEntry
from .theme import FONT_UI, ThemePalette, get_palette, pos_abbrev
from .win_platform import (
    apply_window_chrome,
    compute_popup_position,
    get_monitor_work_area,
    set_no_activate,
)

POPUP_WIDTH = 316
POPUP_MAX_WIDTH = 340


def _ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


class DefinitionPopup:
    """Small, frosted black-and-white popup that fades in without stealing focus."""

    def __init__(
        self,
        *,
        settings_provider: Callable[[], AppSettings],
        audio: AudioService,
        on_lookup_word: Callable[[str], None],
        on_toggle_save: Callable[[WordEntry], bool],
        is_saved: Callable[[str], bool],
        on_open_studio: Callable[[str | None], None],
        on_autocomplete: Callable[[str], list[str]],
    ) -> None:
        self._settings_provider = settings_provider
        self._audio = audio
        self._on_lookup_word = on_lookup_word
        self._on_toggle_save = on_toggle_save
        self._is_saved = is_saved
        self._on_open_studio = on_open_studio
        self._on_autocomplete = on_autocomplete

        self.root = ctk.CTk()
        self.root.withdraw()
        self.root.title("Whims")

        self.window: ctk.CTkToplevel | None = None
        self._current_entry: WordEntry | None = None
        self._mode: str = "entry"  # entry | search
        self._anchor_x = 400
        self._anchor_y = 300

        self._anim_job: str | None = None
        self._dismiss_job: str | None = None
        self._focus_check_job: str | None = None
        self._hovered = False
        self._is_closing = False
        self._save_btn: ctk.CTkButton | None = None
        self._speak_btn: ctk.CTkButton | None = None
        self._search_entry: ctk.CTkEntry | None = None
        self._search_results_frame: ctk.CTkFrame | None = None

    def _palette(self) -> ThemePalette:
        return get_palette(self._settings_provider().theme)

    def _scale(self, px: float) -> int:
        return max(9, round(px * self._settings_provider().font_scale))

    # ------------------------------------------------------------------
    # Public API (main Tk thread)
    # ------------------------------------------------------------------
    def show_entry(
        self,
        entry: WordEntry,
        x: int,
        y: int,
        *,
        push_history: bool = True,  # kept for API compatibility
        syncing: bool = False,
    ) -> None:
        del push_history, syncing
        self._mode = "entry"
        self._current_entry = entry
        self._anchor_x, self._anchor_y = x, y
        self._build_entry_window(entry, animate=True)

    def update_entry_if_matching(self, enriched: WordEntry) -> None:
        """Silently refresh the visible compact card if background enrichment completes."""
        if not self.window or self._mode != "entry" or not self._current_entry:
            return
        if self._current_entry.word.lower() != enriched.word.lower():
            return
        try:
            pos = (self.window.winfo_x(), self.window.winfo_y())
        except tk.TclError:
            return
        self._current_entry = enriched
        self._build_entry_window(enriched, animate=False, explicit_pos=pos)

    def show_quick_search(self, x: int, y: int) -> None:
        """Show a minimal frosted search pill near the cursor."""
        self._mode = "search"
        self._current_entry = None
        self._anchor_x, self._anchor_y = x, y
        self._build_search_window()

    def hide(self, *, animate: bool = False) -> None:
        self._cancel_timers()
        if not self.window:
            return
        if animate and not self._is_closing:
            self._is_closing = True
            win = self.window
            start_alpha = self._settings_provider().popup_opacity

            def _step(i: int) -> None:
                if not self.window or self.window is not win:
                    return
                if i >= 6:
                    self._destroy_window()
                    return
                alpha = start_alpha * (1.0 - (i + 1) / 6.0)
                with contextlib.suppress(tk.TclError):
                    win.attributes("-alpha", max(0.0, alpha))
                self._anim_job = self.root.after(18, _step, i + 1)

            _step(0)
            return
        self._destroy_window()

    def _destroy_window(self) -> None:
        self._cancel_timers()
        self._is_closing = False
        self._hovered = False
        win = self.window
        self.window = None
        self._save_btn = None
        self._speak_btn = None
        self._search_entry = None
        self._search_results_frame = None
        if win is not None:
            with contextlib.suppress(tk.TclError):
                win.destroy()

    def _cancel_timers(self) -> None:
        for attr in ("_anim_job", "_dismiss_job", "_focus_check_job"):
            job = getattr(self, attr)
            if job is not None:
                with contextlib.suppress(tk.TclError):
                    self.root.after_cancel(job)
                setattr(self, attr, None)

    # ------------------------------------------------------------------
    # Liquid-glass shell
    # ------------------------------------------------------------------
    def _create_shell(
        self,
        pal: ThemePalette,
        *,
        steal_focus: bool,
    ) -> tuple[ctk.CTkToplevel, ctk.CTkFrame]:
        self._destroy_window()
        ctk.set_appearance_mode("dark" if pal.is_dark else "light")

        win = ctk.CTkToplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(fg_color=pal.surface)
        with contextlib.suppress(tk.TclError):
            win.attributes("-alpha", 0.0)

        self.window = win
        card = ctk.CTkFrame(
            win,
            fg_color=pal.surface,
            corner_radius=10,
            border_width=1,
            border_color=pal.border_strong,
        )
        card.pack(fill="both", expand=True)

        win.bind("<Enter>", lambda _e: self._set_hover(True))
        win.bind("<Leave>", lambda _e: self._set_hover(False))
        win.bind("<Escape>", lambda _e: self.hide(animate=True))
        if steal_focus:
            win.bind("<FocusOut>", self._on_focus_out)
        return win, card

    def _place_and_animate(
        self,
        win: ctk.CTkToplevel,
        pal: ThemePalette,
        *,
        animate: bool,
        steal_focus: bool,
        explicit_pos: tuple[int, int] | None = None,
    ) -> None:
        settings = self._settings_provider()
        win.update_idletasks()
        w = min(POPUP_MAX_WIDTH, max(POPUP_WIDTH, win.winfo_reqwidth()))
        h = win.winfo_reqheight()

        if explicit_pos is not None:
            final_x, final_y = explicit_pos
        else:
            work = get_monitor_work_area(
                self._anchor_x,
                self._anchor_y,
                fallback_w=win.winfo_screenwidth(),
                fallback_h=win.winfo_screenheight(),
            )
            final_x, final_y = compute_popup_position(self._anchor_x, self._anchor_y, w, h, work, offset=12, margin=10)

        start_y = final_y + (6 if animate else 0)
        win.geometry(f"{w}x{h}+{final_x}+{start_y}")

        # Apply Windows 11 rounded corners + frosted liquid-glass Acrylic blur
        if not steal_focus:
            set_no_activate(win)
        backdrop = "acrylic" if settings.popup_style == "acrylic" else "none"
        tint_alpha = 0xB8 if pal.is_dark else 0xD2
        apply_window_chrome(
            win,
            dark=pal.is_dark,
            border_hex=pal.border_strong,
            rounded=True,
            backdrop=backdrop,
            tint_hex=pal.glass_tint,
            tint_alpha=tint_alpha,
        )

        target_alpha = 1.0 if settings.popup_style == "solid" else settings.popup_opacity
        if not animate:
            with contextlib.suppress(tk.TclError):
                win.geometry(f"{w}x{h}+{final_x}+{final_y}")
                win.attributes("-alpha", target_alpha)
            return

        if steal_focus:
            win.lift()
            win.focus_force()

        steps = 7

        def _animate(step: int) -> None:
            if not self.window or self.window is not win:
                return
            t = _ease_out_cubic(step / steps)
            cur_y = round(final_y + (1.0 - t) * 6)
            with contextlib.suppress(tk.TclError):
                win.geometry(f"{w}x{h}+{final_x}+{cur_y}")
                win.attributes("-alpha", target_alpha * t)
            if step < steps:
                self._anim_job = self.root.after(14, _animate, step + 1)

        _animate(1)

    # ------------------------------------------------------------------
    # Compact definition card (zero chrome, zero focus steal)
    # ------------------------------------------------------------------
    def _build_entry_window(
        self,
        entry: WordEntry,
        *,
        animate: bool,
        explicit_pos: tuple[int, int] | None = None,
    ) -> None:
        settings = self._settings_provider()
        pal = self._palette()
        win, card = self._create_shell(pal, steal_focus=False)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=11)

        # Single crisp header line: word + ipa + tiny ghost icons
        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x", pady=(0, 4))

        word_lbl = ctk.CTkLabel(
            head,
            text=entry.word,
            font=(FONT_UI, self._scale(14), "bold"),
            text_color=pal.text,
            anchor="w",
        )
        word_lbl.pack(side="left")

        if entry.phonetic:
            ph_lbl = ctk.CTkLabel(
                head,
                text=entry.phonetic,
                font=(FONT_UI, self._scale(10)),
                text_color=pal.text_subtle,
            )
            ph_lbl.pack(side="left", padx=(7, 0), pady=(2, 0))
            ph_lbl.bind("<Button-1>", lambda _e: self.hide(animate=True))

        if entry.found:
            saved_now = self._is_saved(entry.word)
            self._save_btn = ctk.CTkButton(
                head,
                text="★" if saved_now else "☆",
                width=22,
                height=22,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text if saved_now else pal.text_subtle,
                font=(FONT_UI, self._scale(11)),
                command=lambda e=entry: self._handle_save(e),
            )
            self._save_btn.pack(side="right", padx=(2, 0))

            self._speak_btn = ctk.CTkButton(
                head,
                text="♪",
                width=22,
                height=22,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_subtle,
                font=(FONT_UI, self._scale(11)),
                command=lambda e=entry: self._pronounce(e),
            )
            self._speak_btn.pack(side="right")

        # Definitions — concise, max 2 lines/senses, inline muted POS
        if entry.found:
            if entry.lemma and entry.lemma.lower() != entry.word.lower():
                lem = ctk.CTkLabel(
                    inner,
                    text=f"→ {entry.lemma}",
                    font=(FONT_UI, self._scale(10), "italic"),
                    text_color=pal.text_subtle,
                    anchor="w",
                )
                lem.pack(anchor="w", pady=(0, 2))
                lem.bind("<Button-1>", lambda _e: self.hide(animate=True))

            for sense in entry.senses[:2]:
                abbr = pos_abbrev(sense.part_of_speech)
                prefix = f"{abbr}  " if abbr else ""
                row = ctk.CTkLabel(
                    inner,
                    text=f"{prefix}{sense.definition}",
                    font=(FONT_UI, self._scale(12)),
                    text_color=pal.text_muted,
                    justify="left",
                    anchor="w",
                    wraplength=POPUP_WIDTH - 32,
                )
                row.pack(anchor="w", pady=(2, 1))
                row.bind("<Button-1>", lambda _e: self.hide(animate=True))

            if settings.show_etymology_in_popup and entry.etymology:
                et = ctk.CTkLabel(
                    inner,
                    text=entry.etymology,
                    font=(FONT_UI, self._scale(10), "italic"),
                    text_color=pal.text_subtle,
                    justify="left",
                    anchor="w",
                    wraplength=POPUP_WIDTH - 32,
                )
                et.pack(anchor="w", pady=(5, 0))
                et.bind("<Button-1>", lambda _e: self.hide(animate=True))
        else:
            miss = ctk.CTkLabel(
                inner,
                text="Not found.",
                font=(FONT_UI, self._scale(12)),
                text_color=pal.text_muted,
                anchor="w",
            )
            miss.pack(anchor="w", pady=(1, 2))
            miss.bind("<Button-1>", lambda _e: self.hide(animate=True))

            if entry.suggestions:
                sug_row = ctk.CTkFrame(inner, fg_color="transparent")
                sug_row.pack(fill="x", pady=(2, 0))
                ctk.CTkLabel(
                    sug_row,
                    text="Try:",
                    font=(FONT_UI, self._scale(10)),
                    text_color=pal.text_subtle,
                ).pack(side="left", padx=(0, 4))
                for word in entry.suggestions[:3]:
                    ctk.CTkButton(
                        sug_row,
                        text=word,
                        height=20,
                        width=max(32, len(word) * 7 + 8),
                        corner_radius=5,
                        fg_color=pal.chip_bg,
                        hover_color=pal.chip_hover,
                        text_color=pal.text,
                        font=(FONT_UI, self._scale(10)),
                        command=lambda w=word: self._on_lookup_word(w),
                    ).pack(side="left", padx=(0, 4))

        # Clicking anywhere on background/word closes immediately if user wants
        for w in (card, inner, head, word_lbl):
            w.bind("<Button-1>", lambda _e: self.hide(animate=True))

        self._place_and_animate(win, pal, animate=animate, steal_focus=False, explicit_pos=explicit_pos)

        # Auto-dismiss smoothly so reading continuity is never interrupted
        if settings.auto_dismiss_seconds > 0:
            self._schedule_auto_dismiss(settings.auto_dismiss_seconds)

    # ------------------------------------------------------------------
    # Minimal Quick Search pill (only when nothing is highlighted)
    # ------------------------------------------------------------------
    def _build_search_window(self) -> None:
        pal = self._palette()
        win, card = self._create_shell(pal, steal_focus=True)

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=9)

        entry = ctk.CTkEntry(
            bar,
            placeholder_text="Define a word…",
            height=30,
            border_width=0,
            fg_color="transparent",
            text_color=pal.text,
            placeholder_text_color=pal.text_subtle,
            font=(FONT_UI, self._scale(13)),
        )
        entry.pack(side="left", fill="x", expand=True, padx=(4, 4))
        entry.bind("<KeyRelease>", self._on_search_key)
        entry.bind("<Return>", self._on_search_submit)
        entry.bind("<Escape>", lambda _e: self.hide(animate=True))
        self._search_entry = entry

        results = ctk.CTkFrame(card, fg_color="transparent")
        results.pack(fill="x", padx=8, pady=(0, 6))
        self._search_results_frame = results

        self._place_and_animate(win, pal, animate=True, steal_focus=True)
        self.root.after(30, lambda: entry.focus_set() if self._search_entry is entry else None)

    def _on_search_key(self, event: tk.Event) -> None:
        if event.keysym in {"Return", "Escape", "Up", "Down"}:
            return
        if not self._search_entry or not self._search_results_frame:
            return
        q = self._search_entry.get().strip()
        for child in self._search_results_frame.winfo_children():
            child.destroy()
        if not q:
            self._resize_current_window()
            return
        pal = self._palette()
        for word in self._on_autocomplete(q)[:4]:
            ctk.CTkButton(
                self._search_results_frame,
                text=word,
                anchor="w",
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, self._scale(11)),
                command=lambda w=word: self._on_lookup_word(w),
            ).pack(fill="x", pady=1)
        self._resize_current_window()

    def _on_search_submit(self, _event: tk.Event) -> None:
        if self._search_entry and self._search_entry.get().strip():
            self._on_lookup_word(self._search_entry.get().strip())

    def _resize_current_window(self) -> None:
        if not self.window:
            return
        with contextlib.suppress(tk.TclError):
            self.window.update_idletasks()
            w = min(POPUP_MAX_WIDTH, max(POPUP_WIDTH, self.window.winfo_reqwidth()))
            h = self.window.winfo_reqheight()
            self.window.geometry(f"{w}x{h}+{self.window.winfo_x()}+{self.window.winfo_y()}")

    # ------------------------------------------------------------------
    # Actions & auto-dismiss
    # ------------------------------------------------------------------
    def _pronounce(self, entry: WordEntry) -> None:
        if self._speak_btn:
            with contextlib.suppress(tk.TclError):
                self._speak_btn.configure(text="…")

        def _reset() -> None:
            def _apply() -> None:
                if self._speak_btn and self._current_entry and self._current_entry.word == entry.word:
                    with contextlib.suppress(tk.TclError):
                        self._speak_btn.configure(text="♪")

            with contextlib.suppress(tk.TclError):
                self.root.after(0, _apply)

        self._audio.pronounce_async(
            entry.word,
            entry.audio_url,
            cache_audio=self._settings_provider().cache_audio,
            on_done=_reset,
        )

    def _handle_save(self, entry: WordEntry) -> None:
        saved = self._on_toggle_save(entry)
        pal = self._palette()
        if self._save_btn:
            with contextlib.suppress(tk.TclError):
                self._save_btn.configure(
                    text="★" if saved else "☆",
                    text_color=pal.text if saved else pal.text_subtle,
                )

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered

    def _schedule_auto_dismiss(self, seconds: int) -> None:
        remaining_ms = seconds * 1000

        def _tick() -> None:
            nonlocal remaining_ms
            if not self.window or self._mode != "entry":
                return
            if not self._hovered:
                remaining_ms -= 150
            if remaining_ms <= 0:
                self.hide(animate=True)
                return
            self._dismiss_job = self.root.after(150, _tick)

        self._dismiss_job = self.root.after(150, _tick)

    def _on_focus_out(self, _event: tk.Event) -> None:
        if not self.window or self._mode != "search":
            return
        if self._focus_check_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._focus_check_job)

        def _verify() -> None:
            if not self.window or self._mode != "search":
                return
            try:
                focused = self.window.focus_get()
                if focused is not None and str(focused).startswith(str(self.window)):
                    return
            except (tk.TclError, KeyError):
                pass
            self.hide(animate=True)

        self._focus_check_job = self.root.after(90, _verify)
