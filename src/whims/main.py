"""Whims application entrypoint, tray orchestrator, and thread-safe UI coordinator."""

from __future__ import annotations

import argparse
import contextlib
import sys
import threading
import tkinter as tk

import pystray
from pystray import MenuItem as Item

from . import startup
from .audio import AudioService
from .brand import render_tray_icon
from .clipboard import get_selected_text
from .curated import get_word_of_the_day
from .dictionary import DictionaryService, normalize_query
from .hotkeys import HotkeyManager, format_hotkey_display
from .logger import log
from .models import AppSettings, WordEntry
from .popup import DefinitionPopup
from .storage import WhimsStore
from .studio import WhimsStudio
from .win_platform import (
    SingleInstanceGuard,
    enable_high_dpi,
    get_cursor_pos,
    get_foreground_process_name,
    is_dark_taskbar,
)


class WhimsApp:
    """Coordinates global hotkeys, hybrid dictionary, floaty popup, Studio, and system tray."""

    def __init__(self, *, start_minimized_flag: bool = False) -> None:
        self._start_minimized_flag = start_minimized_flag
        self._exiting = False
        self.store = WhimsStore()
        self.settings: AppSettings = self.store.load_settings()
        self.dictionary = DictionaryService(store=self.store)
        self.audio = AudioService()
        self.hotkeys = HotkeyManager()
        self.guard = SingleInstanceGuard()
        self.icon: pystray.Icon | None = None

        self.popup = DefinitionPopup(
            settings_provider=lambda: self.settings,
            audio=self.audio,
            on_lookup_word=self._lookup_inside_popup,
            on_toggle_save=self._toggle_save_entry,
            is_saved=self.store.is_saved,
            on_open_studio=self._open_studio_from_popup,
            on_autocomplete=lambda q: self.dictionary.autocomplete(q, limit=5),
        )
        self.studio = WhimsStudio(
            root=self.popup.root,
            store=self.store,
            dictionary=self.dictionary,
            audio=self.audio,
            settings_provider=lambda: self.settings,
            on_settings_changed=self._apply_settings,
            on_toggle_startup=self._set_startup,
            is_in_startup=startup.is_in_startup,
            on_quick_popup=self._show_word_in_popup,
        )

    # ------------------------------------------------------------------
    # Thread-safe UI dispatch helpers
    # ------------------------------------------------------------------
    def _ui(self, fn, *args, **kwargs) -> None:
        if self._exiting:
            return
        with contextlib.suppress(tk.TclError, RuntimeError):
            self.popup.root.after(0, lambda: fn(*args, **kwargs))

    # ------------------------------------------------------------------
    # Lookup & hotkey actions
    # ------------------------------------------------------------------
    def _on_lookup_hotkey(self) -> None:
        """Triggered from hotkey thread. Uses only thread-safe Win32 calls before root.after."""
        try:
            source_app = get_foreground_process_name()
            if source_app and source_app in set(self.settings.ignored_apps):
                log.info("Skipped lookup capture inside ignored app.")
                return

            cursor_x, cursor_y = get_cursor_pos()
            raw_text = get_selected_text()
            query = normalize_query(raw_text)

            if not query:
                # Nothing selected -> open Spotlight-style floating quick search
                self._ui(self.popup.show_quick_search, cursor_x, cursor_y)
                return

            self._perform_popup_lookup(query, cursor_x, cursor_y, source_app=source_app)
        except Exception as exc:  # noqa: BLE001 - isolate background hotkey failures
            log.error(f"Error handling lookup hotkey: {exc}")

    def _on_studio_hotkey(self) -> None:
        self._ui(self.studio.show)

    def _lookup_inside_popup(self, word: str) -> None:
        cx, cy = self.popup._anchor_x, self.popup._anchor_y
        threading.Thread(
            target=self._perform_popup_lookup,
            args=(word, cx, cy),
            kwargs={"source_app": "Whims Popup"},
            daemon=True,
        ).start()

    def _show_word_in_popup(self, word: str) -> None:
        cx, cy = get_cursor_pos()
        threading.Thread(
            target=self._perform_popup_lookup,
            args=(word, cx, cy),
            kwargs={"source_app": "Whims Studio"},
            daemon=True,
        ).start()

    def _perform_popup_lookup(
        self,
        word: str,
        x: int,
        y: int,
        *,
        source_app: str = "",
    ) -> None:
        entry = self.dictionary.lookup_entry(word)
        if entry.found and not self.settings.private_mode:
            self.store.record_lookup(entry, source_app=source_app)

        syncing = self.settings.online_enrichment and not entry.enriched
        self._ui(self.popup.show_entry, entry, x, y, syncing=syncing)

        if syncing:
            def _on_enriched(enriched: WordEntry) -> None:
                self._ui(self.popup.update_entry_if_matching, enriched)
                self._ui(self.studio.notify_entry_enriched, enriched)

            self.dictionary.enrich_async(entry, _on_enriched)

    def _toggle_save_entry(self, entry: WordEntry) -> bool:
        if self.store.is_saved(entry.word):
            self.store.remove_saved_word(entry.word)
            return False
        self.store.save_word(entry)
        return True

    def _open_studio_from_popup(self, word: str | None) -> None:
        self._ui(self.studio.show, word=word)

    # ------------------------------------------------------------------
    # Settings & hotkey binding
    # ------------------------------------------------------------------
    def _register_hotkeys(self) -> tuple[bool, str]:
        ok_lookup = self.hotkeys.register(
            self.settings.lookup_hotkey,
            self._on_lookup_hotkey,
            name="lookup",
            suppress=False,
        )
        ok_studio = self.hotkeys.register(
            self.settings.studio_hotkey,
            self._on_studio_hotkey,
            name="studio",
            suppress=False,
        )
        if ok_lookup and ok_studio:
            return True, "Settings & shortcuts updated"
        if not ok_lookup:
            return False, f"Could not bind lookup hotkey '{self.settings.lookup_hotkey}'"
        return False, f"Could not bind studio hotkey '{self.settings.studio_hotkey}'"

    def _apply_settings(self, updated: AppSettings) -> tuple[bool, str]:
        old_lookup = self.settings.lookup_hotkey
        old_studio = self.settings.studio_hotkey
        self.settings = updated
        self.store.save_settings(updated)
        if updated.lookup_hotkey != old_lookup or updated.studio_hotkey != old_studio:
            ok, msg = self._register_hotkeys()
            self._refresh_tray_menu()
            return ok, msg
        self._refresh_tray_menu()
        return True, "Preferences saved"

    def _set_startup(self, enabled: bool) -> bool:
        return startup.add_to_startup() if enabled else startup.remove_from_startup()

    def _toggle_startup_from_tray(self, _icon=None, _item=None) -> None:
        self._set_startup(not startup.is_in_startup())

    def _toggle_private_from_tray(self, _icon=None, _item=None) -> None:
        self.settings.private_mode = not self.settings.private_mode
        self.store.save_settings(self.settings)
        self._refresh_tray_menu()

    # ------------------------------------------------------------------
    # System tray
    # ------------------------------------------------------------------
    def _create_menu(self) -> pystray.Menu:
        lk_hint = format_hotkey_display(self.settings.lookup_hotkey)
        return pystray.Menu(
            Item(
                "Open Whims Studio",
                lambda _i, _it: self._ui(self.studio.show),
                default=True,
            ),
            Item(
                f"Quick Search ({lk_hint})",
                lambda _i, _it: self._ui(self.popup.show_quick_search, *get_cursor_pos()),
            ),
            Item(
                f"Word of the Day: {get_word_of_the_day().word}",
                lambda _i, _it: self._ui(self.studio.show, word=get_word_of_the_day().word),
            ),
            pystray.Menu.SEPARATOR,
            Item(
                "Private Mode (pause history)",
                self._toggle_private_from_tray,
                checked=lambda _it: self.settings.private_mode,
            ),
            Item(
                "Run on Startup",
                self._toggle_startup_from_tray,
                checked=lambda _it: startup.is_in_startup(),
            ),
            pystray.Menu.SEPARATOR,
            Item("Exit Whims", self.exit_app),
        )

    def _refresh_tray_menu(self) -> None:
        if self.icon:
            with contextlib.suppress(Exception):
                self.icon.menu = self._create_menu()
                self.icon.update_menu()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if not self.guard.acquire(on_activate=lambda: self._ui(self.studio.show)):
            log.info("Another Whims instance is already running; signaled Studio wakeup.")
            return

        log.info("Starting Whims Studio v2...")
        self._register_hotkeys()

        # Start system tray immediately (never block UI on WordNet download!)
        tray_img = render_tray_icon(64, dark_taskbar=is_dark_taskbar())
        self.icon = pystray.Icon(
            "whims",
            tray_img,
            "Whims — Dictionary & Vocabulary Studio",
            self._create_menu(),
        )
        threading.Thread(target=self.icon.run, daemon=True).start()

        # Initialize WordNet offline corpus asynchronously in the background
        threading.Thread(
            target=lambda: self.dictionary.ensure_ready(allow_download=True),
            daemon=True,
        ).start()

        # Open Studio on launch unless user passed --minimized or enabled start minimized
        if not (self._start_minimized_flag or self.settings.start_minimized):
            self._ui(self.studio.show)

        log.info("Whims is running. Entering UI loop.")
        self.popup.root.mainloop()

    def exit_app(self, _icon=None, _item=None) -> None:
        if self._exiting:
            return
        self._exiting = True
        log.info("Exiting Whims...")
        self.hotkeys.unregister_all()
        if self.icon:
            with contextlib.suppress(Exception):
                self.icon.stop()
        self.guard.release()
        with contextlib.suppress(tk.TclError, RuntimeError):
            self.popup.root.after(0, self._shutdown_tk)

    def _shutdown_tk(self) -> None:
        self.popup.hide(animate=False)
        self.studio.destroy()
        self.store.close()
        with contextlib.suppress(tk.TclError):
            self.popup.root.quit()
            self.popup.root.destroy()


def main() -> None:
    parser = argparse.ArgumentParser(description="Whims — Offline-first Dictionary & Vocabulary Studio")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to the system tray.")
    args, _ = parser.parse_known_args()

    enable_high_dpi()
    app = WhimsApp(start_minimized_flag=args.minimized)
    try:
        app.start()
    except KeyboardInterrupt:
        app.exit_app()
        sys.exit(0)


if __name__ == "__main__":
    main()
