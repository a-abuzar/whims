"""Windows 11 DWM glass effects, multi-monitor geometry, DPI, and single-instance helpers."""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass

from .logger import log

# DWM attribute constants (Windows 10/11)
DWMWA_USE_IMMUTABLE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_SYSTEMBACKDROP_TYPE = 38

DWMWCP_ROUND = 2
DWMSBT_MAINWINDOW = 2  # Mica
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic

# Win32 accent policy constants for Windows 10/11 acrylic blur behind borderless windows
WCA_ACCENT_POLICY = 19
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4

MONITOR_DEFAULTTONEAREST = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ALREADY_EXISTS = 183

# Loopback port used solely for single-instance "show studio" wakeup
_WAKEUP_HOST = "127.0.0.1"
_WAKEUP_PORT = 47831
_WAKEUP_TOKEN = b"WHIMS_SHOW_STUDIO\n"


@dataclass(slots=True)
class WorkArea:
    """Monitor usable rectangle (excludes taskbar)."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


class _ACCENTPOLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _hex_to_abgr(hex_color: str, alpha: int = 0xCC) -> int:
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        clean = "141626"
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return ((alpha & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF)


def _hex_to_colorref(hex_color: str) -> int:
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        clean = "383C5C"
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return (b << 16) | (g << 8) | r


def enable_high_dpi() -> None:
    """Enable Per-Monitor V2 DPI awareness on Windows with graceful fallbacks."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(OSError, AttributeError):
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    with contextlib.suppress(OSError, AttributeError):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    with contextlib.suppress(OSError, AttributeError):
        ctypes.windll.shcore.SetProcessDpiAwareness(1)


def get_cursor_pos() -> tuple[int, int]:
    """Thread-safe cursor position lookup (safe to call from hotkey threads)."""
    if sys.platform == "win32":
        pt = wt.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    return 400, 300


def get_monitor_work_area(x: int, y: int, fallback_w: int = 1920, fallback_h: int = 1080) -> WorkArea:
    """Return the usable work area of the monitor containing (x, y)."""
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
            user32.MonitorFromPoint.restype = wt.HMONITOR
            user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(_MONITORINFO)]
            user32.GetMonitorInfoW.restype = wt.BOOL
            pt = wt.POINT(int(x), int(y))
            hmon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
            if hmon:
                info = _MONITORINFO()
                info.cbSize = ctypes.sizeof(_MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcWork
                    return WorkArea(int(r.left), int(r.top), int(r.right), int(r.bottom))
        except (OSError, AttributeError) as exc:
            log.warning(f"MonitorFromPoint failed: {exc}")
    return WorkArea(0, 0, fallback_w, fallback_h)


def compute_popup_position(
    cursor_x: int,
    cursor_y: int,
    popup_w: int,
    popup_h: int,
    work_area: WorkArea,
    offset: int = 14,
    margin: int = 12,
) -> tuple[int, int]:
    """Place popup cleanly near the cursor without clipping off any monitor edge or taskbar."""
    x = cursor_x + offset
    y = cursor_y + offset

    if x + popup_w + margin > work_area.right:
        x = cursor_x - popup_w - offset
    if y + popup_h + margin > work_area.bottom:
        y = cursor_y - popup_h - offset

    max_x = max(work_area.left + margin, work_area.right - popup_w - margin)
    max_y = max(work_area.top + margin, work_area.bottom - popup_h - margin)

    x = max(work_area.left + margin, min(x, max_x))
    y = max(work_area.top + margin, min(y, max_y))
    return int(x), int(y)


def get_hwnd(tk_window) -> int | None:
    """Resolve the real top-level Win32 HWND for a Tk/CTk window."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [wt.HWND]
        user32.GetParent.restype = wt.HWND
        wid = int(tk_window.winfo_id())
        parent = user32.GetParent(wid)
        return int(parent) if parent else wid
    except (OSError, ValueError, AttributeError):
        return None


def apply_window_chrome(
    tk_window,
    *,
    dark: bool = True,
    border_hex: str = "#383C5C",
    rounded: bool = True,
    backdrop: str = "acrylic",
    tint_hex: str = "#121424",
    tint_alpha: int = 0xCC,
) -> None:
    """Apply Windows 11 rounded corners, dark titlebar, border tint, and Acrylic/Mica blur."""
    if sys.platform != "win32":
        return
    hwnd = get_hwnd(tk_window)
    if not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, wt.LPCVOID, wt.DWORD]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        dark_val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMUTABLE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
        )
        if rounded:
            corner_val = ctypes.c_int(DWMWCP_ROUND)
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(corner_val),
                ctypes.sizeof(corner_val),
            )
        border_val = ctypes.c_uint32(_hex_to_colorref(border_hex))
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_BORDER_COLOR, ctypes.byref(border_val), ctypes.sizeof(border_val)
        )

        if backdrop in {"acrylic", "mica"}:
            sb_val = ctypes.c_int(DWMSBT_TRANSIENTWINDOW if backdrop == "acrylic" else DWMSBT_MAINWINDOW)
            dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(sb_val), ctypes.sizeof(sb_val)
            )

        if backdrop == "acrylic":
            # Also apply composition attribute for crisp frosted blur on overrideredirect popups
            set_wca = getattr(ctypes.windll.user32, "SetWindowCompositionAttribute", None)
            if set_wca:
                set_wca.argtypes = [wt.HWND, ctypes.POINTER(_WINDOWCOMPOSITIONATTRIBDATA)]
                set_wca.restype = wt.BOOL
                accent = _ACCENTPOLICY()
                accent.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
                accent.AccentFlags = 2
                accent.GradientColor = _hex_to_abgr(tint_hex, tint_alpha)
                accent.AnimationId = 0
                data = _WINDOWCOMPOSITIONATTRIBDATA()
                data.Attribute = WCA_ACCENT_POLICY
                data.Data = ctypes.cast(ctypes.byref(accent), ctypes.c_void_p)
                data.SizeOfData = ctypes.sizeof(accent)
                set_wca(hwnd, ctypes.byref(data))
    except (OSError, AttributeError) as exc:
        log.debug(f"DWM styling skipped: {exc}")


def set_no_activate(tk_window) -> None:
    """Prevent a floating popup window from stealing keyboard focus from the active app."""
    if sys.platform != "win32":
        return
    hwnd = get_hwnd(tk_window)
    if not hwnd:
        return
    with contextlib.suppress(OSError, AttributeError):
        user32 = ctypes.windll.user32
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        get_long.argtypes = [wt.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        style = get_long(hwnd, GWL_EXSTYLE)
        set_long(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


def get_clipboard_sequence_number() -> int | None:
    """Return the Windows clipboard sequence counter (safe, zero clipboard mutation)."""
    if sys.platform != "win32":
        return None
    try:
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except (OSError, AttributeError):
        return None


def get_foreground_process_name() -> str:
    """Return the executable basename (lowercase) of the active foreground window."""
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.GetForegroundWindow.restype = wt.HWND
        user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        user32.GetWindowThreadProcessId.restype = wt.DWORD
        kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        kernel32.OpenProcess.restype = wt.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            wt.LPWSTR,
            ctypes.POINTER(wt.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
        kernel32.CloseHandle.argtypes = [wt.HANDLE]
        kernel32.CloseHandle.restype = wt.BOOL

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wt.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                full_path = buf.value
                return full_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        finally:
            kernel32.CloseHandle(handle)
    except (OSError, AttributeError):
        pass
    return ""


def is_dark_taskbar() -> bool:
    """Check whether Windows uses a dark taskbar/system theme."""
    if sys.platform != "win32":
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(val) == 0
    except OSError:
        return True


def release_modifier_keys() -> None:
    """Best-effort release of Shift/Alt/Win modifiers before sending Ctrl+C."""
    if sys.platform != "win32":
        return
    # VK_SHIFT=0x10, VK_LSHIFT=0xA0, VK_RSHIFT=0xA1, VK_MENU=0x12, VK_LMENU=0xA4, VK_RMENU=0xA5
    keyeventf_keyup = 0x0002
    user32 = ctypes.windll.user32
    with contextlib.suppress(OSError, AttributeError):
        for vk in (0xA0, 0xA1, 0x10, 0xA4, 0xA5, 0x12):
            if user32.GetAsyncKeyState(vk) & 0x8000:
                user32.keybd_event(vk, 0, keyeventf_keyup, 0)


class SingleInstanceGuard:
    """Prevents duplicate Whims instances and wakes the running Studio on relaunch."""

    def __init__(self, mutex_name: str = "Global\\WhimsDictionaryStudioMutex_v2") -> None:
        self._mutex_name = mutex_name
        self._handle: int | None = None
        self._server: socket.socket | None = None
        self._stop = threading.Event()
        self.is_primary = True

    def acquire(self, on_activate: Callable[[], None] | None = None) -> bool:
        if sys.platform == "win32":
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
            kernel32.CreateMutexW.restype = wt.HANDLE
            kernel32.GetLastError.restype = wt.DWORD
            kernel32.CloseHandle.argtypes = [wt.HANDLE]
            kernel32.CloseHandle.restype = wt.BOOL
            handle = kernel32.CreateMutexW(None, False, self._mutex_name)
            if not handle:
                return True
            last_err = kernel32.GetLastError()
            if last_err == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                self.is_primary = False
                self._signal_existing_instance()
                return False
            self._handle = int(handle)

        if on_activate:
            self._start_listener(on_activate)
        return True

    def _signal_existing_instance(self) -> None:
        with contextlib.suppress(OSError), socket.create_connection((_WAKEUP_HOST, _WAKEUP_PORT), timeout=0.6) as sock:
            sock.sendall(_WAKEUP_TOKEN)

    def _start_listener(self, on_activate: Callable[[], None]) -> None:
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((_WAKEUP_HOST, _WAKEUP_PORT))
            srv.listen(4)
            srv.settimeout(0.5)
            self._server = srv
        except OSError:
            return

        def _loop() -> None:
            while not self._stop.is_set():
                try:
                    conn, _ = srv.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                with conn, contextlib.suppress(OSError):
                    data = conn.recv(64)
                    if data.strip() == _WAKEUP_TOKEN.strip():
                        on_activate()

        threading.Thread(target=_loop, daemon=True).start()

    def release(self) -> None:
        self._stop.set()
        if self._server:
            with contextlib.suppress(OSError):
                self._server.close()
            self._server = None
        if sys.platform == "win32" and self._handle:
            with contextlib.suppress(OSError, AttributeError):
                kernel32 = ctypes.windll.kernel32
                kernel32.CloseHandle.argtypes = [wt.HANDLE]
                kernel32.CloseHandle.restype = wt.BOOL
                kernel32.CloseHandle(wt.HANDLE(self._handle))
            self._handle = None
