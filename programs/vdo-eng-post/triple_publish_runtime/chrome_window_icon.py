"""Chrome window lookup without Triple Bot product/extension branding."""
from __future__ import annotations

import sys


_CHROME_FRAME_CLASS = "Chrome_WidgetWin_1"


def _find_windows_for_pid(pid: int) -> list[int]:
    """Visible, un-owned top-level Chrome frame windows owned by ``pid`` (best-effort; [])."""
    if sys.platform != "win32" or not pid:
        return []
    import ctypes
    from ctypes import POINTER, byref, wintypes

    user32 = ctypes.windll.user32
    GW_OWNER = 4

    # argtypes matter on 64-bit: an HWND is pointer-sized and would be truncated to 32 bits
    # if ctypes defaulted these to c_int.
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    hwnds: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        try:
            owner_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, byref(owner_pid))
            if owner_pid.value != pid:
                return True
            if not user32.IsWindowVisible(hwnd):
                return True
            if user32.GetWindow(hwnd, GW_OWNER):  # owned dialog/popup, not the browser frame
                return True
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value == _CHROME_FRAME_CLASS:
                hwnds.append(hwnd)
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(_cb), 0)
    except Exception:
        return []
    return hwnds


def apply_async(pid: int, *, icon_path=None, timeout: float = 10.0) -> None:
    """Auto Motion Post deliberately retains Chrome's normal taskbar icon."""
    return None
