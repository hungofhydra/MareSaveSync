"""Windows without the title bar of Windows, for looks that draw their own (Windows only; elsewhere nothing changes).

extend() lets a window's content reach over its title bar. It stays a normal window for Windows: it has its shadow, its
other edges resize it, it snaps, and maximizing it leaves the taskbar free. drag() is what the drawn title bar calls to
move the window (or resize it by its top edge).
"""
from __future__ import annotations

import ctypes
import tkinter as tk

from .theme import WIN

NCCALCSIZE, NCLBUTTONDOWN, NCDESTROY = 0x83, 0xA1, 0x82
CAPTION, TOP = 2, 12                    # hit test codes: what is being dragged
GWL_STYLE, WS_CAPTION = -16, 0x00C00000
SWP_REFRAME = 0x37                      # no size, move, z-order or activation: only work out the frame again

_hooked: dict = {}                      # window handle -> on?  (Tk replaces a window's handle now and then)
_proc = None                            # keeps the callback alive

if WIN:
    from ctypes import wintypes
    _user, _com = ctypes.WinDLL("user32"), ctypes.WinDLL("comctl32")
    _LRESULT, _PTR = ctypes.c_ssize_t, ctypes.c_size_t
    _PROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, _PTR, _LRESULT, _PTR, _PTR)
    _com.SetWindowSubclass.argtypes = [wintypes.HWND, _PROC, _PTR, _PTR]
    _com.DefSubclassProc.argtypes, _com.DefSubclassProc.restype = [wintypes.HWND, wintypes.UINT, _PTR, _LRESULT], _LRESULT
    _user.GetParent.argtypes, _user.GetParent.restype = [wintypes.HWND], wintypes.HWND
    _user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user.IsZoomed.argtypes = [wintypes.HWND]
    _user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    _user.SendMessageW.argtypes, _user.SendMessageW.restype = [wintypes.HWND, wintypes.UINT, _PTR, _LRESULT], _LRESULT

    def _on_message(hwnd, msg, wp, lp, _id, _data):
        if msg == NCDESTROY:                    # Windows may give its handle to another window
            _hooked.pop(hwnd, None)
        if msg == NCCALCSIZE and wp and _hooked.get(hwnd) and _user.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION:
            area = ctypes.cast(lp, ctypes.POINTER(wintypes.RECT))[0]
            top, left = area.top, area.left
            res = _com.DefSubclassProc(hwnd, msg, wp, lp)
            # maximized, a window is a bit larger than the screen on every side
            area.top = top + (area.left - left if _user.IsZoomed(hwnd) else 0)
            return res
        return _com.DefSubclassProc(hwnd, msg, wp, lp)


def extend(win: tk.Misc, on: bool = True) -> None:
    """Take a window's title bar away, or give it back. Call it again when the window was shown or changed."""
    global _proc
    if not WIN:
        return
    hwnd = _user.GetParent(win.winfo_id())
    if not hwnd or _hooked.get(hwnd, False) == on:
        return
    if hwnd not in _hooked:
        _proc = _proc or _PROC(_on_message)
        if not _com.SetWindowSubclass(hwnd, _proc, 1, 0):
            return
    _hooked[hwnd] = on
    _user.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_REFRAME)


def extended(win: tk.Misc) -> bool:
    return WIN and bool(_hooked.get(_user.GetParent(win.winfo_id())))


def drag(win: tk.Misc, edge: int = CAPTION) -> None:
    """The mouse went down on the drawn title bar: Windows moves the window until it's released."""
    if WIN:
        _user.ReleaseCapture()
        _user.SendMessageW(_user.GetParent(win.winfo_id()), NCLBUTTONDOWN, edge, 0)
