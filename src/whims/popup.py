"""Floaty Acrylic/Glass quick-lookup popup and Spotlight search bar for Whims."""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from .audio import AudioService
from .models import AppSettings, WordEntry
from .theme import FONT_DISPLAY, FONT_UI, ThemePalette, get_palette, pos_badge_colors
from .win_platform import apply_window_chrome, compute_popup_position, get_monitor_work_area

POPUP_WIDTH = 412
POPUP_MAX_BODY_H = 330


def _ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


class DefinitionPopup:
    """Floating, animated, Acrylic-styled quick-lookup card and mini command bar."""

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
        self._pinned = False
        self._nav_stack: list[WordEntry] = []

        self._drag_offset = (0, 0)
        self._anim_job: str | None = None
        self._dismiss_job: str | None = None
        self._focus_check_job: str | None = None
        self._status_reset_job: str | None = None
        self._hovered = False
        self._dismiss_start_ms = 0
        self._dismiss_bar: ctk.CTkProgressBar | None = None
        self._save_btn: ctk.CTkButton | None = None
        self._copy_btn: ctk.CTkButton | None = None
        self._pin_btn: ctk.CTkButton | None = None
        self._speak_btn: ctk.CTkButton | None = None
        self._search_entry: ctk.CTkEntry | None = None
        self._search_results_frame: ctk.CTkFrame | None = None
        self._search_suggestions: list[str] = []
        self._is_closing = False

    def _palette(self) -> ThemePalette:
        return get_palette(self._settings_provider().theme)

    def _scale(self, px: float) -> int:
        scale = self._settings_provider().font_scale
        return max(9, round(px * scale))

    # ------------------------------------------------------------------
    # Public API (must be called on the Tk main thread)
    # ------------------------------------------------------------------
    def show_entry(
        self,
        entry: WordEntry,
        x: int,
        y: int,
        *,
        push_history: bool = True,
        syncing: bool = False,
    ) -> None:
        """Display a rich floating definition card near (x, y)."""
        if push_history and self._current_entry and self._current_entry.word.lower() != entry.word.lower():
            self._nav_stack.append(self._current_entry)
            if len(self._nav_stack) > 12:
                self._nav_stack.pop(0)
        elif not self.window:
            self._nav_stack.clear()

        self._mode = "entry"
        self._current_entry = entry
        reuse_pos = self.window is not None and self._pinned
        if not reuse_pos:
            self._anchor_x, self._anchor_y = x, y

        self._build_entry_window(entry, syncing=syncing, animate=not reuse_pos)

    def update_entry_if_matching(self, enriched: WordEntry) -> None:
        """Upgrade the currently open popup in-place when background enrichment finishes."""
        if not self.window or self._mode != "entry" or not self._current_entry:
            return
        if self._current_entry.word.lower() != enriched.word.lower():
            return
        # Rebuild in-place keeping current position & pin state
        try:
            cur_x = self.window.winfo_x()
            cur_y = self.window.winfo_y()
        except tk.TclError:
            return
        self._current_entry = enriched
        self._build_entry_window(
            enriched,
            syncing=False,
            animate=False,
            explicit_pos=(cur_x, cur_y),
        )

    def show_quick_search(self, x: int, y: int) -> None:
        """Display a floating Spotlight-style mini search bar near (x, y)."""
        self._mode = "search"
        self._current_entry = None
        self._nav_stack.clear()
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
                self._anim_job = self.root.after(16, _step, i + 1)

            _step(0)
            return
        self._destroy_window()

    def _destroy_window(self) -> None:
        self._cancel_timers()
        self._is_closing = False
        win = self.window
        self.window = None
        self._dismiss_bar = None
        self._save_btn = None
        self._copy_btn = None
        self._pin_btn = None
        self._speak_btn = None
        self._search_entry = None
        self._search_results_frame = None
        if win is not None:
            with contextlib.suppress(tk.TclError):
                win.destroy()

    def _cancel_timers(self) -> None:
        for attr in ("_anim_job", "_dismiss_job", "_focus_check_job", "_status_reset_job"):
            job = getattr(self, attr)
            if job is not None:
                with contextlib.suppress(tk.TclError):
                    self.root.after_cancel(job)
                setattr(self, attr, None)

    # ------------------------------------------------------------------
    # Window chrome helper
    # ------------------------------------------------------------------
    def _create_shell(self, pal: ThemePalette) -> tuple[ctk.CTkToplevel, ctk.CTkFrame]:
        self._destroy_window()
        win = ctk.CTkToplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(fg_color=pal.surface)
        with contextlib.suppress(tk.TclError):
            win.attributes("-alpha", 0.0)

        self.window = win
        # Card surface aligned with Windows 11 native DWM rounded corners & border tint
        card = ctk.CTkFrame(
            win,
            fg_color=pal.surface,
            corner_radius=10,
            border_width=1,
            border_color=pal.border_strong,
        )
        card.pack(fill="both", expand=True)

        # Delicate top accent bar for high-craft floating presence
        accent_bar = ctk.CTkFrame(card, fg_color=pal.accent, height=3, corner_radius=2)
        accent_bar.pack(fill="x", padx=22, pady=(0, 0))

        # Bind hover tracking for auto-dismiss pause
        win.bind("<Enter>", lambda _e: self._set_hover(True))
        win.bind("<Leave>", lambda _e: self._set_hover(False))
        win.bind("<Escape>", lambda _e: self.hide(animate=True))
        win.bind("<FocusOut>", self._on_focus_out)
        return win, card

    def _finalize_and_place(
        self,
        win: ctk.CTkToplevel,
        pal: ThemePalette,
        *,
        animate: bool,
        explicit_pos: tuple[int, int] | None = None,
    ) -> None:
        settings = self._settings_provider()
        win.update_idletasks()
        w = max(win.winfo_reqwidth(), POPUP_WIDTH)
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
            final_x, final_y = compute_popup_position(self._anchor_x, self._anchor_y, w, h, work)

        start_y = final_y + (12 if animate else 0)
        win.geometry(f"{w}x{h}+{final_x}+{start_y}")

        # Native Windows 11 rounded corners + frosted acrylic blur
        backdrop = "acrylic" if settings.popup_style == "acrylic" else "none"
        tint_alpha = 0xD8 if settings.popup_style == "acrylic" else 0xF0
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
                win.attributes("-alpha", target_alpha)
                win.geometry(f"{w}x{h}+{final_x}+{final_y}")
            win.lift()
            return

        win.lift()
        win.focus_force()
        steps = 9

        def _animate(step: int) -> None:
            if not self.window or self.window is not win:
                return
            t = _ease_out_cubic(step / steps)
            cur_y = round(final_y + (1.0 - t) * 12)
            cur_a = target_alpha * t
            with contextlib.suppress(tk.TclError):
                win.geometry(f"{w}x{h}+{final_x}+{cur_y}")
                win.attributes("-alpha", cur_a)
            if step < steps:
                self._anim_job = self.root.after(15, _animate, step + 1)

        _animate(1)

    # ------------------------------------------------------------------
    # Entry card builder
    # ------------------------------------------------------------------
    def _build_entry_window(
        self,
        entry: WordEntry,
        *,
        syncing: bool,
        animate: bool,
        explicit_pos: tuple[int, int] | None = None,
    ) -> None:
        settings = self._settings_provider()
        pal = self._palette()
        ctk.set_appearance_mode("dark" if pal.is_dark else "light")
        win, card = self._create_shell(pal)

        # ---- Header (draggable) ----
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 2))
        self._bind_drag(header)

        title_col = ctk.CTkFrame(header, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        self._bind_drag(title_col)

        word_lbl = ctk.CTkLabel(
            title_col,
            text=entry.word,
            font=(FONT_DISPLAY, self._scale(21), "bold"),
            text_color=pal.text,
            anchor="w",
            justify="left",
        )
        word_lbl.pack(anchor="w")
        self._bind_drag(word_lbl)

        # Phonetic + speak + lemma row
        meta_row = ctk.CTkFrame(card, fg_color="transparent")
        meta_row.pack(fill="x", padx=18, pady=(0, 8))

        if entry.found:
            self._speak_btn = ctk.CTkButton(
                meta_row,
                text="🔊  " + (entry.phonetic if entry.phonetic else "Listen"),
                height=24,
                width=24,
                corner_radius=12,
                fg_color=pal.chip_bg,
                hover_color=pal.chip_hover,
                text_color=pal.accent_secondary if entry.phonetic else pal.text_muted,
                font=(FONT_UI, self._scale(11)),
                command=lambda e=entry: self._pronounce(e),
            )
            self._speak_btn.pack(side="left", padx=(0, 8))

        # Source badge pill
        badge_text = "Syncing…" if syncing else entry.source_label
        badge_bg = pal.accent_soft if (entry.enriched or syncing) else pal.chip_bg
        badge_fg = pal.accent if (entry.enriched or syncing) else pal.text_subtle
        src_badge = ctk.CTkLabel(
            meta_row,
            text=badge_text,
            font=(FONT_UI, self._scale(10), "bold"),
            fg_color=badge_bg,
            text_color=badge_fg,
            corner_radius=10,
            padx=8,
            pady=2,
        )
        src_badge.pack(side="left", padx=(0, 6))

        if entry.lemma and entry.lemma.lower() != entry.word.lower():
            ctk.CTkLabel(
                meta_row,
                text=f"from {entry.lemma}",
                font=(FONT_UI, self._scale(10), "italic"),
                text_color=pal.text_subtle,
            ).pack(side="left")

        # Top-right compact action buttons
        actions = ctk.CTkFrame(header, fg_color="transparent")
        actions.pack(side="right", anchor="ne")

        saved_now = entry.found and self._is_saved(entry.word)
        if entry.found:
            self._save_btn = self._icon_btn(
                actions,
                "★" if saved_now else "☆",
                pal,
                fg_override=pal.warning if saved_now else None,
                command=lambda e=entry: self._handle_save(e),
            )
            self._save_btn.pack(side="left", padx=2)

            self._copy_btn = self._icon_btn(
                actions,
                "⧉",
                pal,
                command=lambda e=entry: self._handle_copy(e),
            )
            self._copy_btn.pack(side="left", padx=2)

        self._pin_btn = self._icon_btn(
            actions,
            "◈" if self._pinned else "◇",
            pal,
            fg_override=pal.accent if self._pinned else None,
            command=self._toggle_pin,
        )
        self._pin_btn.pack(side="left", padx=2)

        close_btn = self._icon_btn(
            actions,
            "×",
            pal,
            command=lambda: self.hide(animate=True),
        )
        close_btn.pack(side="left", padx=(2, 0))

        # Divider
        ctk.CTkFrame(card, fg_color=pal.border, height=1).pack(fill="x", padx=18, pady=(0, 6))

        # ---- Body (scrollable only when needed) ----
        body_parent: ctk.CTkBaseClass
        if entry.found and len(entry.senses) >= 3:
            scroll = ctk.CTkScrollableFrame(
                card,
                fg_color="transparent",
                width=POPUP_WIDTH - 36,
                height=min(POPUP_MAX_BODY_H, 92 * min(len(entry.senses), 4)),
                scrollbar_button_color=pal.border_strong,
                scrollbar_button_hover_color=pal.accent,
            )
            scroll.pack(fill="both", expand=True, padx=12, pady=(2, 6))
            body_parent = scroll
        else:
            body = ctk.CTkFrame(card, fg_color="transparent")
            body.pack(fill="x", padx=18, pady=(4, 8))
            body_parent = body

        if entry.found:
            for pos, senses in entry.grouped_senses(max_per_pos=3):
                bg_c, fg_c = pos_badge_colors(pos, pal)
                pos_pill = ctk.CTkLabel(
                    body_parent,
                    text=pos,
                    font=(FONT_UI, self._scale(10), "bold"),
                    fg_color=bg_c,
                    text_color=fg_c,
                    corner_radius=8,
                    padx=8,
                    pady=2,
                )
                pos_pill.pack(anchor="w", pady=(6, 4))

                for idx, sense in enumerate(senses, 1):
                    row = ctk.CTkFrame(body_parent, fg_color="transparent")
                    row.pack(fill="x", pady=(1, 4))

                    num_lbl = ctk.CTkLabel(
                        row,
                        text=f"{idx}.",
                        font=(FONT_UI, self._scale(11), "bold"),
                        text_color=pal.text_subtle,
                        width=18,
                        anchor="nw",
                    )
                    num_lbl.pack(side="left", anchor="n", padx=(2, 2))

                    text_col = ctk.CTkFrame(row, fg_color="transparent")
                    text_col.pack(side="left", fill="x", expand=True)

                    ctk.CTkLabel(
                        text_col,
                        text=sense.definition,
                        font=(FONT_UI, self._scale(12)),
                        text_color=pal.text,
                        justify="left",
                        anchor="w",
                        wraplength=POPUP_WIDTH - 86,
                    ).pack(anchor="w")

                    if sense.example:
                        ex_wrap = ctk.CTkFrame(text_col, fg_color="transparent")
                        ex_wrap.pack(fill="x", pady=(3, 0))
                        ctk.CTkFrame(
                            ex_wrap,
                            fg_color=pal.accent_secondary,
                            width=2,
                            corner_radius=2,
                        ).pack(side="left", fill="y", padx=(0, 7))
                        ctk.CTkLabel(
                            ex_wrap,
                            text=f'"{sense.example}"',
                            font=(FONT_UI, self._scale(11), "italic"),
                            text_color=pal.text_muted,
                            justify="left",
                            anchor="w",
                            wraplength=POPUP_WIDTH - 102,
                        ).pack(side="left", anchor="w")

            # Clickable synonym chips
            syns = entry.all_synonyms[:6]
            if syns:
                syn_head = ctk.CTkLabel(
                    body_parent,
                    text="SIMILAR",
                    font=(FONT_UI, self._scale(9), "bold"),
                    text_color=pal.text_subtle,
                )
                syn_head.pack(anchor="w", pady=(8, 4))
                self._pack_chip_wrap(body_parent, syns, pal)

            # Subtle origin/etymology line
            if entry.etymology and settings.show_etymology_in_popup:
                origin_box = ctk.CTkFrame(
                    body_parent,
                    fg_color=pal.surface_alt,
                    corner_radius=10,
                )
                origin_box.pack(fill="x", pady=(10, 2))
                ctk.CTkLabel(
                    origin_box,
                    text=f"Origin · {entry.etymology}",
                    font=(FONT_UI, self._scale(10)),
                    text_color=pal.text_muted,
                    justify="left",
                    anchor="w",
                    wraplength=POPUP_WIDTH - 76,
                ).pack(anchor="w", padx=10, pady=7)
        else:
            ctk.CTkLabel(
                body_parent,
                text="No exact definition found locally.",
                font=(FONT_UI, self._scale(12)),
                text_color=pal.text_muted,
                anchor="w",
            ).pack(anchor="w", pady=(2, 6))
            if entry.suggestions:
                ctk.CTkLabel(
                    body_parent,
                    text="DID YOU MEAN",
                    font=(FONT_UI, self._scale(9), "bold"),
                    text_color=pal.text_subtle,
                ).pack(anchor="w", pady=(4, 4))
                self._pack_chip_wrap(body_parent, entry.suggestions[:6], pal)

        # ---- Footer ----
        ctk.CTkFrame(card, fg_color=pal.border, height=1).pack(fill="x", padx=18, pady=(2, 0))
        footer = ctk.CTkFrame(card, fg_color="transparent")
        footer.pack(fill="x", padx=16, pady=(6, 8))

        if self._nav_stack:
            ctk.CTkButton(
                footer,
                text="← Back",
                height=24,
                width=60,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, self._scale(10), "bold"),
                command=self._go_back,
            ).pack(side="left")
        else:
            ctk.CTkLabel(
                footer,
                text="Esc close  ·  Drag header to move",
                font=(FONT_UI, self._scale(9)),
                text_color=pal.text_subtle,
            ).pack(side="left", padx=4)

        ctk.CTkButton(
            footer,
            text="Open Studio ↗",
            height=24,
            width=96,
            corner_radius=8,
            fg_color=pal.accent_soft,
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, self._scale(10), "bold"),
            command=lambda w=entry.word: self._open_in_studio(w),
        ).pack(side="right")

        # Auto-dismiss progress bar
        if settings.auto_dismiss_seconds > 0 and not self._pinned:
            bar = ctk.CTkProgressBar(
                card,
                height=2,
                corner_radius=0,
                progress_color=pal.accent,
                fg_color="transparent",
            )
            bar.set(1.0)
            bar.pack(fill="x", padx=16, pady=(0, 4))
            self._dismiss_bar = bar
            self._start_auto_dismiss(settings.auto_dismiss_seconds)

        self._finalize_and_place(win, pal, animate=animate, explicit_pos=explicit_pos)

    # ------------------------------------------------------------------
    # Mini Spotlight search mode
    # ------------------------------------------------------------------
    def _build_search_window(self) -> None:
        pal = self._palette()
        ctk.set_appearance_mode("dark" if pal.is_dark else "light")
        win, card = self._create_shell(pal)

        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(14, 12))
        self._bind_drag(bar)

        ctk.CTkLabel(
            bar,
            text="✦",
            font=(FONT_UI, self._scale(15), "bold"),
            text_color=pal.accent,
            width=22,
        ).pack(side="left", padx=(2, 6))

        entry = ctk.CTkEntry(
            bar,
            placeholder_text="Define any word or phrase…",
            height=34,
            border_width=0,
            fg_color=pal.surface_alt,
            text_color=pal.text,
            placeholder_text_color=pal.text_subtle,
            corner_radius=10,
            font=(FONT_UI, self._scale(13)),
        )
        entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        entry.bind("<KeyRelease>", self._on_search_key)
        entry.bind("<Return>", self._on_search_submit)
        entry.bind("<Escape>", lambda _e: self.hide(animate=True))
        self._search_entry = entry

        ctk.CTkButton(
            bar,
            text="Studio",
            height=32,
            width=62,
            corner_radius=10,
            fg_color=pal.accent_soft,
            hover_color=pal.surface_hover,
            text_color=pal.accent,
            font=(FONT_UI, self._scale(11), "bold"),
            command=lambda: self._open_in_studio(None),
        ).pack(side="right")

        results = ctk.CTkFrame(card, fg_color="transparent")
        results.pack(fill="x", padx=14, pady=(0, 10))
        self._search_results_frame = results

        self._finalize_and_place(win, pal, animate=True)
        self.root.after(40, lambda: entry.focus_set() if self._search_entry is entry else None)

    def _on_search_key(self, event: tk.Event) -> None:
        if event.keysym in {"Return", "Escape", "Up", "Down"}:
            return
        if not self._search_entry or not self._search_results_frame:
            return
        q = self._search_entry.get().strip()
        for child in self._search_results_frame.winfo_children():
            child.destroy()
        if not q:
            self._search_suggestions = []
            self._resize_current_window()
            return
        pal = self._palette()
        matches = self._on_autocomplete(q)[:5]
        self._search_suggestions = matches
        for word in matches:
            ctk.CTkButton(
                self._search_results_frame,
                text=word,
                anchor="w",
                height=30,
                corner_radius=8,
                fg_color="transparent",
                hover_color=pal.surface_hover,
                text_color=pal.text,
                font=(FONT_UI, self._scale(12)),
                command=lambda w=word: self._on_lookup_word(w),
            ).pack(fill="x", pady=1)
        self._resize_current_window()

    def _on_search_submit(self, _event: tk.Event) -> None:
        if not self._search_entry:
            return
        word = self._search_entry.get().strip()
        if word:
            self._on_lookup_word(word)

    def _resize_current_window(self) -> None:
        if not self.window:
            return
        with contextlib.suppress(tk.TclError):
            self.window.update_idletasks()
            w = max(self.window.winfo_reqwidth(), POPUP_WIDTH)
            h = self.window.winfo_reqheight()
            self.window.geometry(f"{w}x{h}+{self.window.winfo_x()}+{self.window.winfo_y()}")

    # ------------------------------------------------------------------
    # Interactive helpers
    # ------------------------------------------------------------------
    def _icon_btn(
        self,
        parent: ctk.CTkBaseClass,
        text: str,
        pal: ThemePalette,
        *,
        command: Callable[[], None],
        fg_override: str | None = None,
    ) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            width=26,
            height=26,
            corner_radius=8,
            fg_color="transparent",
            hover_color=pal.surface_hover,
            text_color=fg_override or pal.text_muted,
            font=(FONT_UI, self._scale(13)),
            command=command,
        )

    def _pack_chip_wrap(self, parent: ctk.CTkBaseClass, words: list[str], pal: ThemePalette) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(0, 2))
        row_width = 0
        max_w = POPUP_WIDTH - 68
        for word in words:
            est_w = len(word) * 7 + 22
            if row_width > 0 and row_width + est_w > max_w:
                row = ctk.CTkFrame(parent, fg_color="transparent")
                row.pack(fill="x", pady=(2, 2))
                row_width = 0
            ctk.CTkButton(
                row,
                text=word,
                height=24,
                width=max(46, est_w - 4),
                corner_radius=12,
                fg_color=pal.chip_bg,
                hover_color=pal.chip_hover,
                text_color=pal.text_muted,
                font=(FONT_UI, self._scale(10)),
                command=lambda w=word: self._on_lookup_word(w),
            ).pack(side="left", padx=(0, 5))
            row_width += est_w

    def _pronounce(self, entry: WordEntry) -> None:
        if self._speak_btn:
            with contextlib.suppress(tk.TclError):
                self._speak_btn.configure(text="♪  Playing…")

        def _reset() -> None:
            def _apply() -> None:
                if self._speak_btn and self._current_entry and self._current_entry.word == entry.word:
                    with contextlib.suppress(tk.TclError):
                        label = "🔊  " + (entry.phonetic if entry.phonetic else "Listen")
                        self._speak_btn.configure(text=label)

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
                    text_color=pal.warning if saved else pal.text_muted,
                )

    def _handle_copy(self, entry: WordEntry) -> None:
        with contextlib.suppress(tk.TclError):
            self.root.clipboard_clear()
            self.root.clipboard_append(entry.to_plain_text())
        if self._copy_btn:
            btn = self._copy_btn
            pal = self._palette()
            with contextlib.suppress(tk.TclError):
                btn.configure(text="✓", text_color=pal.success)
            if self._status_reset_job:
                with contextlib.suppress(tk.TclError):
                    self.root.after_cancel(self._status_reset_job)

            def _restore_copy() -> None:
                if btn is self._copy_btn:
                    with contextlib.suppress(tk.TclError):
                        btn.configure(text="⧉", text_color=pal.text_muted)

            self._status_reset_job = self.root.after(1100, _restore_copy)

    def _toggle_pin(self) -> None:
        self._pinned = not self._pinned
        pal = self._palette()
        if self._pin_btn:
            with contextlib.suppress(tk.TclError):
                self._pin_btn.configure(
                    text="◈" if self._pinned else "◇",
                    text_color=pal.accent if self._pinned else pal.text_muted,
                )
        if self._pinned and self._dismiss_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._dismiss_job)
            self._dismiss_job = None
            if self._dismiss_bar:
                with contextlib.suppress(tk.TclError):
                    self._dismiss_bar.set(0.0)

    def _go_back(self) -> None:
        if not self._nav_stack:
            return
        prev = self._nav_stack.pop()
        self.show_entry(prev, self._anchor_x, self._anchor_y, push_history=False)

    def _open_in_studio(self, word: str | None) -> None:
        self.hide(animate=False)
        self._on_open_studio(word)

    def _bind_drag(self, widget: tk.Misc) -> None:
        widget.bind("<ButtonPress-1>", self._start_drag)
        widget.bind("<B1-Motion>", self._on_drag)

    def _start_drag(self, event: tk.Event) -> None:
        if not self.window:
            return
        self._drag_offset = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _on_drag(self, event: tk.Event) -> None:
        if not self.window:
            return
        dx, dy = self._drag_offset
        nx = event.x_root - dx
        ny = event.y_root - dy
        with contextlib.suppress(tk.TclError):
            self.window.geometry(f"+{nx}+{ny}")
        self._anchor_x, self._anchor_y = nx, ny

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered

    def _start_auto_dismiss(self, seconds: int) -> None:
        total_ms = seconds * 1000
        remaining = total_ms

        def _tick() -> None:
            nonlocal remaining
            if not self.window or self._pinned:
                return
            if not self._hovered:
                remaining -= 100
                if self._dismiss_bar:
                    with contextlib.suppress(tk.TclError):
                        self._dismiss_bar.set(max(0.0, remaining / total_ms))
            if remaining <= 0:
                self.hide(animate=True)
                return
            self._dismiss_job = self.root.after(100, _tick)

        self._dismiss_job = self.root.after(100, _tick)

    def _on_focus_out(self, _event: tk.Event) -> None:
        if self._pinned or not self.window:
            return
        if self._focus_check_job:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._focus_check_job)

        def _verify() -> None:
            if not self.window or self._pinned:
                return
            try:
                focused = self.window.focus_get()
                if focused is not None and str(focused).startswith(str(self.window)):
                    return
            except (tk.TclError, KeyError):
                pass
            self.hide(animate=True)

        self._focus_check_job = self.root.after(90, _verify)
