"""Native Windows desktop shell (Edge WebView2) for Agent 群聊室."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import os
import sys
import threading
import time
import traceback
import winreg
from pathlib import Path
from typing import Any

import webview

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from roundtable import server as chat_server  # noqa: E402

APP_TITLE = "Agent 群聊室"
APP_USER_MODEL_ID = "AgentRoundtable.Desktop"
MUTEX_NAME = "Local\\AgentRoundtableDesktopSingleInstance"
STATE_FILE = BASE_DIR / "data" / "window_state.json"
PID_FILE = BASE_DIR / "data" / "desktop.pid"
LOG_FILE = BASE_DIR / "data" / "desktop_error.log"
PROFILE_DIR = BASE_DIR / "data" / "webview_profile"
ICON_PATH = BASE_DIR / "assets" / "app.ico"


def _detect_windows_dark_mode() -> bool:
    """Read Windows Personalize AppsUseLightTheme registry key (0 = dark, 1 = light)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except OSError:
        return False


def _load_window_state() -> dict[str, Any]:
    default = {
        "width": 1360,
        "height": 860,
        "x": None,
        "y": None,
        "theme": "dark" if _detect_windows_dark_mode() else "light",
    }
    if not STATE_FILE.exists():
        return default
    try:
        saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            default.update(saved)
    except Exception:
        pass
    default["width"] = max(920, min(int(default.get("width") or 1360), 3840))
    default["height"] = max(640, min(int(default.get("height") or 860), 2160))
    if default.get("theme") not in ("light", "dark", "system"):
        default["theme"] = "system"
    return default


def _save_window_state(state: dict[str, Any]) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except Exception:
        pass


def _write_pid_file() -> None:
    try:
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


def _clear_pid_file() -> None:
    try:
        if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
            PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _focus_existing_window() -> bool:
    """Bring an existing visible desktop window to the foreground."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, APP_TITLE)
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    else:
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    return True


def _terminate_stale_pid() -> None:
    """Terminate a recorded headless zombie python process left behind by a previous run."""
    if os.name != "nt" or not PID_FILE.exists():
        return
    try:
        old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return
    if old_pid <= 0 or old_pid == os.getpid():
        return
    kernel32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    PROCESS_TERMINATE = 0x0001
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE, False, old_pid)
    if not handle:
        return
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = ctypes.wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            image_name = Path(buf.value).name.lower()
            if "python" in image_name:
                kernel32.TerminateProcess(handle, 1)
                kernel32.WaitForSingleObject(handle, 1500)
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(handle)


def _acquire_single_instance() -> int | None:
    """Ensure only one desktop window runs; focus existing window or recover from a zombie instance."""
    if os.name != "nt":
        return 1
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if handle and kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        # Wait briefly in case the existing instance is still creating its window.
        for _ in range(5):
            if _focus_existing_window():
                kernel32.CloseHandle(handle)
                return None
            time.sleep(0.1)
        # No window exists for the mutex holder -> stale zombie process; try to clean it up and recover.
        kernel32.CloseHandle(handle)
        _terminate_stale_pid()
        time.sleep(0.15)
        retry_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if retry_handle and kernel32.GetLastError() != 183:
            return retry_handle
        if retry_handle:
            kernel32.CloseHandle(retry_handle)
        # Even if an unrecorded legacy zombie still holds the mutex, allow launching cleanly on a fallback port.
        return 0
    return handle


def _set_app_user_model_id() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _get_window_hwnd(window: Any) -> int:
    if os.name != "nt":
        return 0
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            hwnd = int(native.Handle.ToInt64())
            if hwnd:
                return hwnd
    except Exception:
        pass
    try:
        return int(ctypes.windll.user32.FindWindowW(None, APP_TITLE) or 0)
    except Exception:
        return 0


_WNDPROC_REFS: dict[int, tuple[Any, Any]] = {}

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCLBUTTONDOWN = 0x00A1
GWLP_WNDPROC = -4
HTCAPTION = 2
TITLEBAR_CSS_HEIGHT = 36
WIN_CONTROLS_CSS_WIDTH = 132  # 3 * 44px buttons on the right
HT_EDGE_MAP = {
    "w": 10,   # HTLEFT
    "e": 11,   # HTRIGHT
    "n": 12,   # HTTOP
    "nw": 13,  # HTTOPLEFT
    "ne": 14,  # HTTOPRIGHT
    "s": 15,   # HTBOTTOM
    "sw": 16,  # HTBOTTOMLEFT
    "se": 17,  # HTBOTTOMRIGHT
}


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [
        ("rgrc", ctypes.wintypes.RECT * 3),
        ("lppos", ctypes.c_void_p),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.DWORD),
        ("rcMonitor", ctypes.wintypes.RECT),
        ("rcWork", ctypes.wintypes.RECT),
        ("dwFlags", ctypes.wintypes.DWORD),
    ]


def _install_borderless_chrome(window: Any) -> None:
    """Remove native Windows titlebar via WM_NCCALCSIZE while keeping native shadow, Aero Snap, and taskbar behavior."""
    if os.name != "nt":
        return
    hwnd = _get_window_hwnd(window)
    if not hwnd or hwnd in _WNDPROC_REFS:
        return
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        LRESULT = ctypes.c_ssize_t
        WPARAM = ctypes.c_size_t
        LPARAM = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.wintypes.HWND, ctypes.wintypes.UINT, WPARAM, LPARAM)

        set_wndproc = user32.SetWindowLongPtrW if hasattr(user32, "SetWindowLongPtrW") else user32.SetWindowLongW
        set_wndproc.argtypes = [ctypes.wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        set_wndproc.restype = ctypes.c_void_p

        call_wndproc = user32.CallWindowProcW
        call_wndproc.argtypes = [ctypes.c_void_p, ctypes.wintypes.HWND, ctypes.wintypes.UINT, WPARAM, LPARAM]
        call_wndproc.restype = LRESULT

        prev_proc_holder: list[Any] = [None]

        def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_NCCALCSIZE and wparam:
                if user32.IsZoomed(h):
                    params = ctypes.cast(lparam, ctypes.POINTER(_NCCALCSIZE_PARAMS)).contents
                    hmon = user32.MonitorFromWindow(h, 2)  # MONITOR_DEFAULTTONEAREST
                    mi = _MONITORINFO()
                    mi.cbSize = ctypes.sizeof(_MONITORINFO)
                    if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                        params.rgrc[0] = mi.rcWork
                return 0
            if msg == WM_NCHITTEST:
                res = call_wndproc(prev_proc_holder[0], h, msg, wparam, lparam)
                if res != 1:  # HTCLIENT
                    return res
                # Signed 16-bit screen coords from lParam
                sx = ctypes.c_short(lparam & 0xFFFF).value
                sy = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                wr = ctypes.wintypes.RECT()
                if user32.GetWindowRect(h, ctypes.byref(wr)):
                    zoomed = bool(user32.IsZoomed(h))
                    try:
                        dpi = int(user32.GetDpiForWindow(h)) or 96
                    except Exception:
                        dpi = 96
                    scale = dpi / 96.0
                    edge = int(round(5 * scale))
                    rel_x = sx - wr.left
                    rel_y = sy - wr.top
                    w_px = wr.right - wr.left
                    h_px = wr.bottom - wr.top
                    if not zoomed:
                        on_left = rel_x < edge
                        on_right = rel_x >= w_px - edge
                        on_top = rel_y < edge
                        on_bottom = rel_y >= h_px - edge
                        if on_top and on_left:
                            return 13  # HTTOPLEFT
                        if on_top and on_right:
                            return 14  # HTTOPRIGHT
                        if on_bottom and on_left:
                            return 16  # HTBOTTOMLEFT
                        if on_bottom and on_right:
                            return 17  # HTBOTTOMRIGHT
                        if on_top:
                            return 12  # HTTOP
                        if on_bottom:
                            return 15  # HTBOTTOM
                        if on_left:
                            return 10  # HTLEFT
                        if on_right:
                            return 11  # HTRIGHT
                    tb_h = int(round(TITLEBAR_CSS_HEIGHT * scale))
                    btns_w = int(round(WIN_CONTROLS_CSS_WIDTH * scale))
                    if 0 <= rel_y < tb_h and rel_x < (w_px - btns_w):
                        return HTCAPTION
                return res
            return call_wndproc(prev_proc_holder[0], h, msg, wparam, lparam)

        cb = WNDPROC(_wndproc)
        prev = set_wndproc(hwnd, GWLP_WNDPROC, ctypes.cast(cb, ctypes.c_void_p))
        if not prev:
            return
        prev_proc_holder[0] = prev
        _WNDPROC_REFS[hwnd] = (cb, prev)

        # Keep native DWM drop shadow (1px bottom margin avoids Win10 top white hairline)
        margins = _MARGINS(0, 0, 0, 1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))

        # Trigger non-client recalculation once so the native titlebar disappears immediately
        flags = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
    except Exception:
        pass


_DRAG_SEQ = 0
_DRAG_LOCK = threading.Lock()
VK_LBUTTON = 0x01
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


def _start_tracked_drag(window: Any) -> bool:
    """Smoothly drag the window by tracking physical cursor position while left mouse button is held."""
    global _DRAG_SEQ
    if os.name != "nt" or window is None:
        return False
    hwnd = _get_window_hwnd(window)
    if not hwnd:
        return False

    user32 = ctypes.windll.user32
    pt0 = ctypes.wintypes.POINT()
    wr0 = ctypes.wintypes.RECT()
    if not user32.GetCursorPos(ctypes.byref(pt0)) or not user32.GetWindowRect(hwnd, ctypes.byref(wr0)):
        return False

    with _DRAG_LOCK:
        _DRAG_SEQ += 1
        token = _DRAG_SEQ

    was_zoomed = bool(user32.IsZoomed(hwnd))
    start_mx, start_my = pt0.x, pt0.y
    start_wx, start_wy = wr0.left, wr0.top
    win_w = max(1, wr0.right - wr0.left)
    ratio_x = max(0.08, min(0.92, (start_mx - start_wx) / win_w))

    def _loop() -> None:
        nonlocal was_zoomed, start_mx, start_my, start_wx, start_wy
        pt = ctypes.wintypes.POINT()
        last_mx, last_my = start_mx, start_my
        moved = False
        # Wait briefly in case button state hasn't settled on the first tick
        for tick in range(15000):  # safety cap (~2 min continuous hold)
            if token != _DRAG_SEQ:
                return
            pressed = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            if not pressed:
                if tick == 0:
                    time.sleep(0.006)
                    if not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                        break
                else:
                    break
            if not user32.GetCursorPos(ctypes.byref(pt)):
                break
            mx, my = pt.x, pt.y
            if mx != last_mx or my != last_my:
                dx = mx - start_mx
                dy = my - start_my
                if was_zoomed:
                    if abs(dx) >= 6 or abs(dy) >= 6:
                        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                        wr_restored = ctypes.wintypes.RECT()
                        if user32.GetWindowRect(hwnd, ctypes.byref(wr_restored)):
                            rw = max(400, wr_restored.right - wr_restored.left)
                            start_wx = mx - int(rw * ratio_x)
                            start_wy = max(0, my - 18)
                            start_mx, start_my = mx, my
                            user32.SetWindowPos(
                                hwnd, 0, start_wx, start_wy, 0, 0,
                                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                            )
                        was_zoomed = False
                        moved = True
                else:
                    user32.SetWindowPos(
                        hwnd, 0, start_wx + dx, start_wy + dy, 0, 0,
                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                    )
                    if abs(dx) >= 4 or abs(dy) >= 4:
                        moved = True
                last_mx, last_my = mx, my
            time.sleep(0.008)

        # Snap-to-maximize when dropped against the top edge of the current monitor
        if moved and not was_zoomed and not user32.IsZoomed(hwnd):
            hmon = user32.MonitorFromWindow(hwnd, 2)
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                if last_my <= mi.rcWork.top + 2:
                    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE

    threading.Thread(target=_loop, daemon=True).start()
    return True


def _start_tracked_resize(window: Any, edge: str) -> bool:
    """Smoothly resize the borderless window from any edge/corner while left mouse button is held."""
    global _DRAG_SEQ
    edge = str(edge or "").lower()
    if os.name != "nt" or window is None or edge not in HT_EDGE_MAP:
        return False
    hwnd = _get_window_hwnd(window)
    if not hwnd or ctypes.windll.user32.IsZoomed(hwnd):
        return False

    user32 = ctypes.windll.user32
    pt0 = ctypes.wintypes.POINT()
    wr0 = ctypes.wintypes.RECT()
    if not user32.GetCursorPos(ctypes.byref(pt0)) or not user32.GetWindowRect(hwnd, ctypes.byref(wr0)):
        return False

    try:
        dpi = int(user32.GetDpiForWindow(hwnd)) or 96
    except Exception:
        dpi = 96
    scale = dpi / 96.0
    min_w = int(round(920 * scale))
    min_h = int(round(640 * scale))

    with _DRAG_LOCK:
        _DRAG_SEQ += 1
        token = _DRAG_SEQ

    start_mx, start_my = pt0.x, pt0.y
    l0, t0, r0, b0 = wr0.left, wr0.top, wr0.right, wr0.bottom

    def _loop() -> None:
        pt = ctypes.wintypes.POINT()
        last_mx, last_my = start_mx, start_my
        for tick in range(15000):
            if token != _DRAG_SEQ:
                return
            if not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                if tick == 0:
                    time.sleep(0.006)
                    if not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                        break
                else:
                    break
            if not user32.GetCursorPos(ctypes.byref(pt)):
                break
            mx, my = pt.x, pt.y
            if mx != last_mx or my != last_my:
                dx = mx - start_mx
                dy = my - start_my
                left, top, right, bottom = l0, t0, r0, b0
                if "w" in edge:
                    left = min(r0 - min_w, l0 + dx)
                if "e" in edge:
                    right = max(l0 + min_w, r0 + dx)
                if "n" in edge:
                    top = min(b0 - min_h, t0 + dy)
                if "s" in edge:
                    bottom = max(t0 + min_h, b0 + dy)
                user32.SetWindowPos(
                    hwnd, 0, left, top, right - left, bottom - top,
                    SWP_NOZORDER | SWP_NOACTIVATE,
                )
                last_mx, last_my = mx, my
            time.sleep(0.008)

    threading.Thread(target=_loop, daemon=True).start()
    return True


def _apply_native_titlebar_theme(window: Any, dark: bool) -> None:
    """Sync Windows DWM dark-mode frame attribute without forcing jarring non-client flicker."""
    if os.name != "nt":
        return
    hwnd = _get_window_hwnd(window)
    if not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if dark else 0)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+ / Win11), 19 = older Win10
        res = dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        # 35 = DWMWA_CAPTION_COLOR, 34 = DWMWA_BORDER_COLOR (Win11; harmless no-op on Win10)
        caption_bgr = ctypes.c_uint32(0x001E1C1C if dark else 0x00FFFFFF)
        border_bgr = ctypes.c_uint32(0x0033302F if dark else 0x00E0DDD9)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_bgr), ctypes.sizeof(border_bgr))
    except Exception:
        pass


def _apply_window_icon(window: Any) -> None:
    """Apply app.ico to Win32 titlebar and taskbar icon."""
    if os.name != "nt" or not ICON_PATH.exists():
        return
    hwnd = _get_window_hwnd(window)
    if not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        WM_SETICON = 0x0080
        hicon_small = user32.LoadImageW(0, str(ICON_PATH), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        hicon_big = user32.LoadImageW(0, str(ICON_PATH), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
    except Exception:
        pass


class DesktopApi:
    """Bridge exposed to frontend JS as window.pywebview.api."""

    def __init__(self, state: dict[str, Any]) -> None:
        self._state = state
        self._window: Any = None

    def attach(self, window: Any) -> None:
        self._window = window

    def set_theme(self, theme: str, effective: str = "") -> dict[str, Any]:
        pref = theme if theme in ("light", "dark", "system") else "system"
        self._state["theme"] = pref
        _save_window_state(self._state)
        is_dark = (effective == "dark") if effective in ("light", "dark") else (
            _detect_windows_dark_mode() if pref == "system" else pref == "dark"
        )
        if self._window is not None:
            _apply_native_titlebar_theme(self._window, is_dark)
        return {"ok": True, "theme": pref, "effective": "dark" if is_dark else "light"}

    def get_window_state(self) -> dict[str, Any]:
        hwnd = _get_window_hwnd(self._window) if self._window is not None else 0
        maximized = bool(os.name == "nt" and hwnd and ctypes.windll.user32.IsZoomed(hwnd))
        return {"maximized": maximized}

    def start_drag(self) -> dict[str, Any]:
        return {"ok": _start_tracked_drag(self._window)}

    def start_resize(self, edge: str) -> dict[str, Any]:
        return {"ok": _start_tracked_resize(self._window, edge)}

    def minimize_window(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        if os.name == "nt":
            hwnd = _get_window_hwnd(self._window)
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
                return {"ok": True}
        self._window.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "maximized": False}
        if os.name == "nt":
            hwnd = _get_window_hwnd(self._window)
            if hwnd:
                user32 = ctypes.windll.user32
                zoomed = bool(user32.IsZoomed(hwnd))
                user32.ShowWindow(hwnd, 9 if zoomed else 3)  # SW_RESTORE / SW_MAXIMIZE
                return {"ok": True, "maximized": not zoomed}
        self._window.maximize()
        return {"ok": True, "maximized": True}

    def close_window(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        if os.name == "nt":
            hwnd = _get_window_hwnd(self._window)
            if hwnd:
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                return {"ok": True}
        self._window.destroy()
        return {"ok": True}

    def save_markdown(self, filename: str, content: str) -> dict[str, Any]:
        if self._window is None:
            return {"saved": False}
        save_mode = getattr(getattr(webview, "FileDialog", None), "SAVE", None)
        if save_mode is None:
            save_mode = getattr(webview, "SAVE_DIALOG", 20)
        safe_name = (filename or "discussion.md").strip()
        if not safe_name.lower().endswith(".md"):
            safe_name += ".md"
        result = self._window.create_file_dialog(
            save_mode,
            directory=str(BASE_DIR / "exports"),
            save_filename=safe_name,
            file_types=("Markdown 文档 (*.md)", "所有文件 (*.*)"),
        )
        if not result:
            return {"saved": False}
        target = Path(result[0] if isinstance(result, (list, tuple)) else str(result))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"saved": True, "path": str(target)}

    def pick_executable(self) -> dict[str, Any]:
        if self._window is None:
            return {"picked": False, "path": ""}
        open_mode = getattr(getattr(webview, "FileDialog", None), "OPEN", None)
        if open_mode is None:
            open_mode = getattr(webview, "OPEN_DIALOG", 10)
        result = self._window.create_file_dialog(
            open_mode,
            allow_multiple=False,
            file_types=("可执行程序 (*.exe;*.cmd;*.bat;*.ps1)", "所有文件 (*.*)"),
        )
        if not result:
            return {"picked": False, "path": ""}
        chosen = result[0] if isinstance(result, (list, tuple)) else str(result)
        return {"picked": True, "path": str(chosen)}


def main() -> None:
    smoke_test = "--smoke-test" in sys.argv
    _set_app_user_model_id()
    mutex_handle = 1 if smoke_test else _acquire_single_instance()
    if mutex_handle is None:
        return
    if not smoke_test:
        _write_pid_file()

    win_state = _load_window_state()
    is_dark = _detect_windows_dark_mode() if win_state["theme"] == "system" else (win_state["theme"] == "dark")
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    http_server, store, url = chat_server.start_embedded_server(
        host="127.0.0.1", preferred_port=0 if smoke_test else 18796
    )
    api = DesktopApi(win_state)

    create_kwargs: dict[str, Any] = {
        "title": APP_TITLE,
        "url": f"{url}/?desktop=1",
        "js_api": api,
        "width": win_state["width"],
        "height": win_state["height"],
        "min_size": (920, 640),
        "resizable": True,
        "text_select": True,
        "background_color": "#1c1c1e" if is_dark else "#ffffff",
    }
    if isinstance(win_state.get("x"), int) and isinstance(win_state.get("y"), int):
        if -100 <= win_state["x"] <= 3400 and -50 <= win_state["y"] <= 1800:
            create_kwargs["x"] = win_state["x"]
            create_kwargs["y"] = win_state["y"]

    window = webview.create_window(**create_kwargs)
    api.attach(window)

    def _notify_maximized_state(is_max: bool) -> None:
        try:
            flag = "true" if is_max else "false"
            window.evaluate_js(f"window.__onDesktopWindowState && window.__onDesktopWindowState({flag})")
        except Exception:
            pass

    def _on_shown() -> None:
        _apply_window_icon(window)
        _install_borderless_chrome(window)
        _apply_native_titlebar_theme(window, is_dark)
        if smoke_test:
            def _finish() -> None:
                time.sleep(1.0)
                hwnd = _get_window_hwnd(window)
                _apply_native_titlebar_theme(window, True)
                time.sleep(0.2)
                _apply_native_titlebar_theme(window, is_dark)
                borderless = hwnd in _WNDPROC_REFS
                print(f"SMOKE_OK url={url} hwnd={hwnd} borderless={borderless}", flush=True)
                window.destroy()
            threading.Thread(target=_finish, daemon=True).start()

    def _on_closing() -> None:
        try:
            hwnd = _get_window_hwnd(window)
            is_zoomed = bool(os.name == "nt" and hwnd and ctypes.windll.user32.IsZoomed(hwnd))
            if not is_zoomed:
                if window.width >= 920 and window.height >= 640:
                    win_state["width"] = int(window.width)
                    win_state["height"] = int(window.height)
                if isinstance(window.x, int) and isinstance(window.y, int):
                    win_state["x"] = int(window.x)
                    win_state["y"] = int(window.y)
            _save_window_state(win_state)
        except Exception:
            pass
        try:
            store.stop_all()
        except Exception:
            pass

    window.events.shown += _on_shown
    window.events.closing += _on_closing
    window.events.maximized += lambda: _notify_maximized_state(True)
    window.events.restored += lambda: _notify_maximized_state(False)

    start_kwargs: dict[str, Any] = {
        "private_mode": smoke_test,
    }
    if os.name == "nt":
        start_kwargs["gui"] = "edgechromium"
    if not smoke_test:
        start_kwargs["storage_path"] = str(PROFILE_DIR)
    if ICON_PATH.exists():
        start_kwargs["icon"] = str(ICON_PATH)

    try:
        webview.start(**start_kwargs)
    finally:
        try:
            store.stop_all()
        except Exception:
            pass

        def _shutdown_http() -> None:
            try:
                http_server.shutdown()
                http_server.server_close()
            except Exception:
                pass

        stopper = threading.Thread(target=_shutdown_http, daemon=True)
        stopper.start()
        stopper.join(timeout=1.5)

        if not smoke_test:
            _clear_pid_file()
        if os.name == "nt" and mutex_handle and mutex_handle > 1:
            try:
                ctypes.windll.kernel32.CloseHandle(mutex_handle)
            except Exception:
                pass
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)


def _report_fatal_error(exc: BaseException) -> None:
    detail = traceback.format_exc()
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOG_FILE.write_text(detail, encoding="utf-8")
    except Exception:
        pass
    if os.name == "nt" and "--smoke-test" not in sys.argv:
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"启动 Agent 群聊室失败：\n\n{exc}\n\n详细日志已保存至：\n{LOG_FILE}",
                APP_TITLE,
                0x10,  # MB_ICONERROR
            )
        except Exception:
            pass
    else:
        print(detail, file=sys.stderr, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        _report_fatal_error(exc)
        raise SystemExit(1)
