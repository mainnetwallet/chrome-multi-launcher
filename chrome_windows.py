"""Remember the Chrome windows that appear during a launch, so they can be closed together."""
from __future__ import annotations

import os
from typing import Callable, Set


def list_chrome_windows() -> Set[int]:
    """Handles of all visible top-level chrome.exe windows (empty outside Windows)."""
    if os.name != "nt":
        return set()
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def is_chrome(hwnd) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid.value)  # query limited information
        if not process:
            return False
        try:
            path = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if not kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                return False
            return path.value.lower().endswith("\\chrome.exe")
        finally:
            kernel32.CloseHandle(process)

    found: Set[int] = set()

    def visit(hwnd, _param):
        # Skip hidden windows and owned popups (menus, dialogs, tooltips).
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, name, 64)
            if (name.value == "Chrome_WidgetWin_1" and user32.GetWindowTextLengthW(hwnd)
                    and is_chrome(hwnd)):
                found.add(int(hwnd))
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return found


def request_close(hwnd: int) -> None:
    """Ask a window to close, like pressing its X button (nothing is force-killed)."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE


class Tracker:
    def __init__(self, lister: Callable[[], Set[int]] = list_chrome_windows,
                 closer: Callable[[int], None] = request_close) -> None:
        self.lister = lister
        self.closer = closer
        self.baseline: Set[int] = set()
        self.opened: Set[int] = set()

    def begin(self) -> None:
        """Call before launching: windows that already exist are not ours."""
        self.baseline = self.lister()

    def scan(self, adopt: bool) -> int:
        """Forget closed windows; with ``adopt`` also take in newly appeared ones."""
        current = self.lister()
        if adopt:
            self.opened |= current - self.baseline
        self.opened &= current
        return len(self.opened)

    def close_all(self) -> int:
        for hwnd in self.opened:
            self.closer(hwnd)
        return len(self.opened)
