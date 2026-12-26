"""The top-level windows a set of processes shows, from the OS (no Tk, no permissions
needed): for driving Savecraft as an outside program (the installed kit). macOS through
CoreGraphics' window list, Windows through EnumWindows; elsewhere None (not known).

Only window ids, owners and sizes are read: a window's title needs the Screen Recording
permission on macOS, so the app proves itself by its owner process instead."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    id: int
    pid: int
    width: int
    height: int


def descendants(pid: int) -> set[int]:
    """``pid`` and every process under it (a launcher script runs the interpreter as a child)."""
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True,
                         check=False).stdout if sys.platform != "win32" else ""
    children: dict[int, list[int]] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2:
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, stack = {pid}, [pid]
    while stack:
        for child in children.get(stack.pop(), ()):
            if child not in found:
                found.add(child)
                stack.append(child)
    return found


def windows_of(pids: set[int]) -> list[Window] | None:
    if sys.platform == "darwin":
        return _mac(pids)
    if sys.platform == "win32":
        return _win(pids)
    return None


def _mac(pids: set[int]) -> list[Window]:
    cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
    cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    cg.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    cf.CFDictionaryGetValue.restype = ctypes.c_void_p
    cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFNumberGetValue.restype = ctypes.c_bool
    cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    on_screen_only, no_window = 1, 0
    utf8, sint64 = 0x08000100, 4

    def key(name: str):
        return cf.CFStringCreateWithCString(None, name.encode(), utf8)

    def number(d, k) -> int:
        ref = cf.CFDictionaryGetValue(d, k)
        value = ctypes.c_int64(0)
        if ref:
            cf.CFNumberGetValue(ref, sint64, ctypes.byref(value))
        return value.value

    keys = {n: key(n) for n in ("kCGWindowOwnerPID", "kCGWindowNumber", "kCGWindowLayer",
                                "kCGWindowBounds", "Width", "Height")}
    listed = cg.CGWindowListCopyWindowInfo(on_screen_only, no_window)
    out = []
    try:
        for i in range(cf.CFArrayGetCount(listed)):
            d = cf.CFArrayGetValueAtIndex(listed, i)
            pid = number(d, keys["kCGWindowOwnerPID"])
            if pid not in pids or number(d, keys["kCGWindowLayer"]) != 0:
                continue
            bounds = cf.CFDictionaryGetValue(d, keys["kCGWindowBounds"])
            out.append(Window(number(d, keys["kCGWindowNumber"]), pid,
                              number(bounds, keys["Width"]), number(bounds, keys["Height"])))
    finally:
        cf.CFRelease(listed)
        for k in keys.values():
            cf.CFRelease(k)
    return out


def _win(pids: set[int]) -> list[Window]:
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    out: list[Window] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            out.append(Window(int(hwnd), pid.value, rect.right - rect.left,
                              rect.bottom - rect.top))
        return True
    user32.EnumWindows(proc(each), 0)
    return out


def screenshot(window: Window, path: os.PathLike) -> bool:
    """The window's picture into ``path`` (macOS: needs the Screen Recording permission for
    the terminal; without it the picture is of the desktop only). False where not offered."""
    if sys.platform != "darwin":
        return False
    done = subprocess.run(["screencapture", "-x", "-o", f"-l{window.id}", os.fspath(path)],
                          capture_output=True, check=False)
    return done.returncode == 0
