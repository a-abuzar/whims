"""Tests for platform geometry, hotkeys, audio URL safety, curated WOTD, and brand assets."""

from datetime import date

from whims.audio import is_safe_audio_url
from whims.brand import render_app_icon, render_tray_icon
from whims.curated import CURATED_LIST, get_word_of_the_day
from whims.hotkeys import format_hotkey_display, is_valid_hotkey, normalize_hotkey
from whims.win_platform import WorkArea, compute_popup_position


def test_popup_position_clamping_primary_and_negative_monitor():
    primary = WorkArea(0, 0, 1920, 1040)
    assert compute_popup_position(100, 100, 400, 300, primary) == (114, 114)

    # Near bottom-right corner -> flips left and up cleanly
    x, y = compute_popup_position(1900, 1020, 400, 300, primary)
    assert x + 400 <= 1920 - 12
    assert y + 300 <= 1040 - 12

    # Secondary monitor placed left of primary (negative X)
    left_mon = WorkArea(-1920, 0, 0, 1040)
    lx, ly = compute_popup_position(-1900, 50, 400, 300, left_mon)
    assert lx >= -1920 + 12
    assert lx + 400 <= -12
    assert ly >= 12


def test_hotkey_validation_and_display():
    assert normalize_hotkey("Ctrl + Shift + D") == "ctrl+shift+d"
    assert is_valid_hotkey("ctrl+shift+d")
    assert is_valid_hotkey("alt+w")
    assert not is_valid_hotkey("d")
    assert not is_valid_hotkey("ctrl+shift")
    assert not is_valid_hotkey("")
    assert format_hotkey_display("ctrl+shift+d") == "Ctrl + Shift + D"


def test_audio_url_allowlist():
    assert is_safe_audio_url("https://api.dictionaryapi.dev/media/pronunciations/en/hello-us.mp3")
    assert is_safe_audio_url("https://ssl.gstatic.com/dictionary/static/sounds/20200429/test.mp3")
    assert not is_safe_audio_url("http://api.dictionaryapi.dev/media/hello.mp3")  # HTTP blocked
    assert not is_safe_audio_url("https://evil.example.com/hello.mp3")  # untrusted host blocked
    assert not is_safe_audio_url("https://api.dictionaryapi.dev/media/hello.exe")  # non-audio blocked
    assert not is_safe_audio_url("")


def test_curated_lexicon_and_wotd_determinism():
    assert len(CURATED_LIST) >= 50
    w1 = get_word_of_the_day(date(2026, 12, 22))
    w2 = get_word_of_the_day(date(2026, 12, 22))
    w3 = get_word_of_the_day(date(2026, 12, 23))
    assert w1.word == w2.word
    assert w1.word != w3.word


def test_brand_icon_rendering():
    app_icon = render_app_icon(128)
    assert app_icon.size == (128, 128)
    assert app_icon.mode == "RGBA"
    # Corner pixel outside squircle should stay transparent
    assert app_icon.getpixel((0, 0))[3] == 0

    tray_tiny = render_tray_icon(16, dark_taskbar=True)
    assert tray_tiny.size == (16, 16)
    assert tray_tiny.mode == "RGBA"
