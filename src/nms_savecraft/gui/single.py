"""One Savecraft at a time: two windows over the same saves would each hold
changes the other cannot see. Starting Savecraft while it runs brings the open window to the
front, and the new start ends. Windows only: elsewhere every start opens its window. No Tk.
"""
from __future__ import annotations

import ctypes
import logging
import sys

log = logging.getLogger(__name__)

#: The claim's name: one per user's session ("Local\" is the session's namespace).
NAME = "Local\\NMSSavecraft.one-window"
#: How the main window's title starts (app.title_text: the version and more follow).
TITLE = "NMS Savecraft"
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9

_held = None                            # the claim, held for as long as this process runs


def _create_mutex(name: str) -> tuple[int, bool]:
    """(the handle, whether another process made it first)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, name)
    return int(handle or 0), ctypes.get_last_error() == ERROR_ALREADY_EXISTS


def _close(handle: int) -> None:
    ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(handle))


def first() -> bool:
    """True when no other Savecraft runs: this one now holds the claim. True as well when it
    cannot be told (not Windows, the call refused): a window too many is better than none."""
    global _held
    if sys.platform != "win32":
        return True
    try:
        handle, taken = _create_mutex(NAME)
    except (AttributeError, OSError) as exc:
        log.info("whether Savecraft runs already cannot be told: %s", type(exc).__name__)
        return True
    if not handle:
        return True
    if taken:
        _close(handle)
        return False
    _held = handle
    return True


#: The window class of a Tk window on Windows (a message box is "#32770", Explorer another).
TK_CLASS = "TkTopLevel"


def is_main_title(title: str) -> bool:
    """Whether ``title`` is the main window's ("NMS Savecraft 0.1.0 - supports ..."), not one of
    its dialogs ("NMS Savecraft - Install technology") nor another program's."""
    return title == TITLE or (title.startswith(TITLE + " ")
                              and not title.startswith(TITLE + " - "))


def _main_window(user32) -> int:
    """The open main window's handle: a Tk top-level window whose title is the main window's
    (the title holds the version, so an exact match never found it); 0 when there is none."""
    import ctypes.wintypes as wt
    found: list[int] = []
    buf = ctypes.create_unicode_buffer(512)

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _lparam):
        if user32.GetClassNameW(hwnd, buf, len(buf)) and buf.value == TK_CLASS:
            user32.GetWindowTextW(hwnd, buf, len(buf))
            if is_main_title(buf.value):
                found.append(hwnd)
                return False                        # found: stop looking
        return True
    user32.EnumWindows(each, 0)
    return found[0] if found else 0


def bring_forward() -> bool:
    """Bring the open Savecraft window to the front (restored when minimised); False when it
    is not found."""
    try:
        user32 = ctypes.WinDLL("user32")
        hwnd = _main_window(user32)                 # not a message box, a dialog or a folder
        if not hwnd:
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        return bool(user32.SetForegroundWindow(hwnd))
    except (AttributeError, OSError):
        return False
