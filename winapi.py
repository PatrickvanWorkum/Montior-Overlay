"""Thin ctypes wrappers for the Win32 calls the overlay needs."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

user32.SetWindowLongPtrW.restype = ctypes.c_void_p
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
user32.GetWindowLongPtrW.restype = ctypes.c_void_p
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindow.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]

GW_HWNDPREV = 3
_PROCESS_NAME = ctypes.create_unicode_buffer(512)
_last_foreground: tuple[int, str] = (0, "")


def _hwnd(handle) -> wintypes.HWND:
    return wintypes.HWND(int(handle))


def apply_overlay_styles(handle, click_through: bool = True) -> None:
    """Make a window layered, non-activating and (optionally) click-through."""
    hwnd = _hwnd(handle)
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) or 0
    style = int(style) | WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    if click_through:
        style |= WS_EX_TRANSPARENT
    else:
        style &= ~WS_EX_TRANSPARENT
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ctypes.c_void_p(style))


def raise_to_top(handle) -> None:
    """Re-assert topmost only when some other window has climbed above the bar."""
    hwnd = _hwnd(handle)
    kernel32.SetLastError(0)
    above = user32.GetWindow(hwnd, GW_HWNDPREV)
    if not above and not ctypes.get_last_error():
        return
    user32.SetWindowPos(
        hwnd,
        wintypes.HWND(HWND_TOPMOST),
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


class _Ratio(ctypes.Structure):
    _fields_ = [("uiNumerator", ctypes.c_uint32), ("uiDenominator", ctypes.c_uint32)]


class DwmTimingInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rateRefresh", _Ratio),
        ("qpcRefreshPeriod", ctypes.c_uint64),
        ("rateCompose", _Ratio),
        ("qpcVBlank", ctypes.c_uint64),
        ("cRefresh", ctypes.c_uint64),
        ("cDXRefresh", ctypes.c_uint32),
        ("qpcCompose", ctypes.c_uint64),
        ("cFrame", ctypes.c_uint64),
        ("cDXPresent", ctypes.c_uint32),
        ("cRefreshFrame", ctypes.c_uint64),
        ("cFrameSubmitted", ctypes.c_uint64),
        ("cDXPresentSubmitted", ctypes.c_uint32),
        ("cFrameConfirmed", ctypes.c_uint64),
        ("cDXPresentConfirmed", ctypes.c_uint32),
        ("cRefreshConfirmed", ctypes.c_uint64),
        ("cDXRefreshConfirmed", ctypes.c_uint32),
        ("cFramesLate", ctypes.c_uint64),
        ("cFramesOutstanding", ctypes.c_uint32),
        ("cFrameDisplayed", ctypes.c_uint64),
        ("qpcFrameDisplayed", ctypes.c_uint64),
        ("cRefreshFrameDisplayed", ctypes.c_uint64),
        ("cFrameComplete", ctypes.c_uint64),
        ("qpcFrameComplete", ctypes.c_uint64),
        ("cFramePending", ctypes.c_uint64),
        ("qpcFramePending", ctypes.c_uint64),
        ("cFramesDisplayed", ctypes.c_uint64),
        ("cFramesComplete", ctypes.c_uint64),
        ("cFramesPending", ctypes.c_uint64),
        ("cFramesAvailable", ctypes.c_uint64),
        ("cFramesDropped", ctypes.c_uint64),
        ("cFramesMissed", ctypes.c_uint64),
        ("cRefreshNextDisplayed", ctypes.c_uint64),
        ("cRefreshNextPresented", ctypes.c_uint64),
        ("cRefreshesDisplayed", ctypes.c_uint64),
        ("cRefreshesPresented", ctypes.c_uint64),
        ("cRefreshStarted", ctypes.c_uint64),
        ("cPixelsReceived", ctypes.c_uint64),
        ("cPixelsDrawn", ctypes.c_uint64),
        ("cBuffersEmpty", ctypes.c_uint64),
    ]


def composition_timing() -> DwmTimingInfo | None:
    info = DwmTimingInfo()
    info.cbSize = ctypes.sizeof(DwmTimingInfo)
    if dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(info)) != 0:
        return None
    return info


def refresh_rate_hz() -> float | None:
    info = composition_timing()
    if info is None or not info.rateRefresh.uiDenominator:
        return None
    return info.rateRefresh.uiNumerator / info.rateRefresh.uiDenominator


def performance_counter_ticks() -> tuple[int, int]:
    counter = ctypes.c_uint64()
    freq = ctypes.c_uint64()
    kernel32.QueryPerformanceCounter(ctypes.byref(counter))
    kernel32.QueryPerformanceFrequency(ctypes.byref(freq))
    return counter.value, freq.value or 1


def _process_name(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(len(_PROCESS_NAME))
        if kernel32.QueryFullProcessImageNameW(handle, 0, _PROCESS_NAME, ctypes.byref(size)):
            return os.path.basename(_PROCESS_NAME.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def foreground_window_info() -> tuple[str, int, bool]:
    """Return (process name, pid, looks like a fullscreen app) for the focused window."""
    global _last_foreground
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", 0, False

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid_value = int(pid.value)
    if pid_value == _last_foreground[0]:
        name = _last_foreground[1]
    else:
        name = _process_name(pid_value)
        _last_foreground = (pid_value, name)

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
    fullscreen = (rect.right - rect.left) >= screen_w and (rect.bottom - rect.top) >= screen_h
    return name, pid_value, fullscreen
