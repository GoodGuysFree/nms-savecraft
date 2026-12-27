"""Show that the program is working (find all the places where delays could
reach more than 1 second, and implement a 'waiting' icon ... Consider that some people will be
running these 2 programs on a much slower machines. The very least we can do if they must wait,
or if did something that is going to change what they see on-screen and will only see it when
the action is complete - to show a waiting symbol).

Two pointers, as Windows draws them:

- :func:`wait_cursor` - work done on the window's own thread, which cannot answer meanwhile:
  the busy pointer (the hourglass) over the whole window before the work starts, and no
  clicks until it ends (Tk's busy window: a click made while waiting is not acted on later).
- :class:`Indicator` - work done away from the window (a worker job) whose result will change
  what it shows: the arrow with the hourglass ("app starting") while the window still answers.

:func:`time_callbacks` logs every handler of the window that took a second or more, by name,
in timings.log, so a slow machine's log says where it waited. (NMS Save Vault has the same
module; Savecraft keeps its own copy, as it uses only the core of NMS Save Vault.)"""
from __future__ import annotations

import functools
import logging
import threading
import time
import tkinter as tk
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

#: The pointer while the window cannot answer (Windows: the busy pointer).
WAIT = "watch"
#: The pointer while work goes on away from the window (Windows: "app starting"; elsewhere
#: Tk has no such pointer and the watch is used).
STARTING = "starting"
#: How often the indicator looks at the work (ms).
POLL_MS = 120
#: A handler at least this long is logged (s).
SLOW_SECONDS = 1.0

_held: dict[str, list] = {}     # toplevel path -> [depth, whether this module holds it]


def _top(widget) -> tk.Misc | None:
    """The window holding ``widget``; while that one is not shown yet (a dialog being
    built), the main window, which is what the user sees meanwhile. None for a widget not made
    yet (Tk would look the name up in its interpreter, which is not there)."""
    if "tk" not in getattr(widget, "__dict__", {}):
        return None
    try:
        top = widget.winfo_toplevel()
        if not top.winfo_viewable():
            root = widget._root()
            if root.winfo_viewable():
                return root
        return top
    except (tk.TclError, AttributeError):
        return None


def is_held(widget) -> bool:
    """Whether ``widget``'s window shows the busy pointer (Tk's busy window holds it)."""
    top = _top(widget)
    try:
        return top is not None and bool(int(top.tk.call("tk", "busy", "status", top._w)))
    except tk.TclError:
        return False


@contextmanager
def wait_cursor(widget) -> Iterator[None]:
    """Work on the window's thread that may take a while: the busy pointer over the window
    holding ``widget``, on screen before the work starts, and no clicks until it ends. Nested
    uses hold once; a window already held by someone else is left to them."""
    top = _top(widget)
    if top is None:
        yield
        return
    key = str(top)
    entry = _held.get(key)
    if entry is None:
        mine = False
        try:
            if not is_held(top):
                top.tk.call("tk", "busy", "hold", top._w, "-cursor", WAIT)
                mine = True
            top.update_idletasks()      # the busy window and its pointer reach the screen now
        except tk.TclError:             # the window is going
            pass
        entry = _held[key] = [0, mine]
    entry[0] += 1
    try:
        yield
    finally:
        entry[0] -= 1
        if entry[0] <= 0:
            _held.pop(key, None)
            if entry[1]:
                try:
                    top.tk.call("tk", "busy", "forget", top._w)
                except tk.TclError:
                    pass


def waits(method: Callable) -> Callable:
    """A method of a widget that may take a while: run under :func:`wait_cursor` of ``self``."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with wait_cursor(self):
            return method(self, *args, **kwargs)
    return run


def _toplevels(root: tk.Misc) -> list[tk.Misc]:
    """Every other window of the app: each Toplevel among ``root``'s descendants (a dialog
    opened from inside another one too)."""
    out, todo = [], list(root.winfo_children())
    while todo:
        w = todo.pop()
        if isinstance(w, tk.Toplevel):
            out.append(w)
        try:
            todo.extend(w.winfo_children())
        except tk.TclError:
            pass
    return out


class Indicator:
    """The arrow with the hourglass over ``root`` and every other window of the app while
    ``busy()`` says work away from the window is under way (looked at every :data:`POLL_MS`,
    and at once on :meth:`update`). A Toplevel's pointer is its own, not its parent's: a dialog
    whose worker job runs shows it too (as NMS Save Vault does), one opened
    meanwhile at the next look, and each gets back the pointer it had."""

    def __init__(self, root: tk.Misc, busy: Callable[[], bool]) -> None:
        self.root, self.busy = root, busy
        self.shown = False
        self._after = None
        self._own: dict[str, tuple[tk.Misc, str]] = {}    # window -> (it, its own pointer)
        self._tick()

    @staticmethod
    def _set(w: tk.Misc, on: bool, own: str = "") -> None:
        try:
            try:
                w.configure(cursor=STARTING if on else own)
            except tk.TclError:         # "starting" is Windows' own
                w.configure(cursor=WAIT if on else own)
        except tk.TclError:             # the window is going
            pass

    def update(self) -> None:
        try:
            on = bool(self.busy())
        except Exception:  # noqa: BLE001 - an indicator never breaks the window
            on = False
        try:
            now = str(self.root.cget("cursor"))
        except tk.TclError:             # the window is going
            return
        if on:
            for w in _toplevels(self.root):
                key = str(w)
                try:
                    theirs = str(w.cget("cursor"))
                except tk.TclError:
                    continue
                if key not in self._own:
                    self._own[key] = (w, "" if theirs in (STARTING, WAIT) else theirs)
                if theirs not in (STARTING, WAIT):
                    self._set(w, True)
        elif self._own:
            for w, own in self._own.values():
                try:
                    alive = bool(w.winfo_exists())
                except tk.TclError:
                    alive = False
                if alive:
                    self._set(w, False, own)
            self._own.clear()
        if on == self.shown and (not on or now in (STARTING, WAIT)):
            return                      # as it should be (another hand may have reset it)
        self.shown = on
        self._set(self.root, on)

    def _tick(self) -> None:
        self.update()
        try:
            self._after = self.root.after(POLL_MS, self._tick)
        except tk.TclError:
            self._after = None

    def stop(self) -> None:
        if self._after is not None:
            try:
                self.root.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None


#: The longest background work waits for one hold, at a time (s): a hold never let go (a bug)
#: slows the background, never stops it.
QUIET_MOST_S = 20.0


class Quiet:
    """Background work steps aside while the window makes what the user is looking at
    (the Ship slots pictures took "4 or 5 seconds per ship" beside the background
    read of every save, 0.2-0.6 s alone; the two share one Python). The window's work holds it
    (:meth:`held`, from any thread); the background waits between its steps (:meth:`wait`).
    Holds no reference to the window: a worker may keep it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holders = 0

    @contextmanager
    def held(self) -> Iterator[None]:
        with self._lock:
            self._holders += 1
        try:
            yield
        finally:
            with self._lock:
                self._holders -= 1

    def holding(self) -> bool:
        return self._holders > 0

    def wait(self, most: float = QUIET_MOST_S) -> None:
        """In the background: return once nothing holds it, or after ``most`` seconds."""
        end = time.monotonic() + most
        while self._holders > 0 and time.monotonic() < end:
            time.sleep(0.05)


_timing = {"threshold": SLOW_SECONDS, "logger": log}


#: The handlers of the window run while a change is made (actions.change: the window keeps
#: answering meanwhile), counted by name, innermost change last (:func:`counted`).
_during: list[Counter] = []


@contextmanager
def counted() -> Iterator[Counter]:
    """Count, by name, every handler of the window that runs inside the block (with
    :func:`time_callbacks` in place): what the user did while a change was being made."""
    seen: Counter = Counter()
    _during.append(seen)
    try:
        yield seen
    finally:
        _during.remove(seen)


def handler_name(func) -> str:
    """A handler's name for the log; an ``after`` callback by the function it runs (Tkinter
    wraps each in a ``callit`` of its own, which says nothing of what ran)."""
    name = getattr(func, "__qualname__", None) or repr(func)
    if name.endswith("after.<locals>.callit"):
        code, cells = getattr(func, "__code__", None), getattr(func, "__closure__", None) or ()
        if code is not None and "func" in code.co_freevars:
            try:
                return "after: " + handler_name(cells[code.co_freevars.index("func")]
                                                .cell_contents)
            except (IndexError, ValueError):    # a cell not filled yet
                pass
    return name


def time_callbacks(threshold: float = SLOW_SECONDS, logger: logging.Logger = log) -> None:
    """Log every handler of the window (a command, a binding, an ``after``) that took
    ``threshold`` seconds or more, by name. Put in place once per process; called again, it
    takes the new threshold and log."""
    _timing.update(threshold=threshold, logger=logger)
    if getattr(tk.CallWrapper.__call__, "_timed", False):
        return
    real = tk.CallWrapper.__call__
    running: list[tuple[str, float]] = []     # the handlers running now, outermost first

    def timed(self, *args):
        start = time.perf_counter()
        name = handler_name(getattr(self, "func", None))
        if _during:
            _during[-1][name] += 1
        running.append((name, start))
        try:
            return real(self, *args)
        finally:
            running.pop()
            took = time.perf_counter() - start
            if took >= _timing["threshold"]:
                # inside: the outermost handler still running, which may never have ended (a
                # dialog or a change left open: every handler of the window runs inside it)
                outer = (f" (inside {running[0][0]}, running for {start - running[0][1]:.0f} s)"
                         if running else "")
                _timing["logger"].info("slow: %s took %.1f s%s", name, took, outer)
    timed._timed = True  # type: ignore[attr-defined]
    tk.CallWrapper.__call__ = timed
