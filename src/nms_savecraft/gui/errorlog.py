"""errors.log (an errors.log beside timings.log, holding only timestamped errors
for testers to attach to bug reports): every error Savecraft or the NMS Save Vault core logs,
with its time and its traceback, an action of the window that failed, and an error no code
caught, in Savecraft's own folder. The windowed launcher has no console, so without it these
are lost. Rotated at 512 KB, as timings.log.

The file is for sending to someone: the user's home folder is written "~" however a line
spells it (an error's message doubles its backslashes, a link writes a space %20, Windows has
a short name for it), and a Steam account's number or an Xbox account's folder name is left
out of every line (as NMS Save Vault's core scrubs its own log)."""
from __future__ import annotations

import logging
import re
import sys
import threading
import urllib.parse
from logging.handlers import RotatingFileHandler
from pathlib import Path

NAME = "errors.log"
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
#: A Steam account's number (SteamID64, alone or in an st_<id> folder's name) and an Xbox
#: account's folder (16 hex digits, "_", 32 hex digits), as the core finds them.
_ACCOUNTS = ((re.compile(r"7656119\d{10}"), "<steam id>"),
             (re.compile(r"\b[0-9A-Fa-f]{16}_[0-9A-Fa-f]{32}\b"), "<xbox account>"))
_SEP = r"[\\/]+"                        # one slash or several, either way
_END = r"(?=[\\/]|$|\W)"                # the folder's whole name, not one starting like it

log = logging.getLogger("nms_savecraft")


class _Private(logging.Formatter):
    """The lines as logged, without the home folder's path or an account's number."""

    def __init__(self) -> None:
        super().__init__(_FORMAT)
        self.homes = _homes(str(Path.home()), _short(str(Path.home())))

    def format(self, record: logging.LogRecord) -> str:
        return _private(super().format(record), self.homes)


def _short(path: str) -> str | None:
    """Windows' short (8.3) name of ``path``; None elsewhere or when it has none."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        buffer = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buffer, len(buffer))
    except (OSError, AttributeError, ValueError):
        return None
    return buffer.value if 0 < n < len(buffer) and buffer.value != path else None


def _homes(home: str, short: str | None) -> list[re.Pattern]:
    """The home folder however a line may spell it: either slash, one or several, any case;
    with a space as %20; and its short name."""
    out = []
    for text in dict.fromkeys(f.rstrip("\\/") for f in (home, short) if f):
        parts = [p for p in re.split(_SEP, text) if p]
        if len(text) < 3 or not parts:
            continue
        lead = "/" if text.startswith("/") else ""
        for spelt in dict.fromkeys((tuple(parts),
                                    tuple(urllib.parse.quote(p, safe=":") for p in parts))):
            out.append(re.compile(lead + _SEP.join(re.escape(p) for p in spelt) + _END,
                                  re.IGNORECASE))
    return out


def _private(text: str, homes: list[re.Pattern]) -> str:
    for pattern in homes:
        text = pattern.sub("~", text)
    for pattern, words in _ACCOUNTS:
        text = pattern.sub(words, text)
    return text


def private(text: str, home: str | None = None, short: str | None = None) -> str:
    """``text`` with the home folder (``home``, else the user's, and its short name ``short``)
    written "~" and account numbers left out."""
    if home is None:
        home = str(Path.home())
        short = short or _short(home)
    return _private(text, _homes(home, short))


_handler: RotatingFileHandler | None = None
_hooks: tuple | None = None              # the hooks there were before keep(), for stop()


def keep(folder: Path) -> Path | None:
    """Write every error to ``folder``/errors.log from now on, and errors no code caught (in
    the window's thread or another); None when the file cannot be opened."""
    global _handler, _hooks
    path = Path(folder) / NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=1, encoding="utf-8",
                                      delay=True)
    except OSError:
        return None
    handler.setLevel(logging.ERROR)
    handler.setFormatter(_Private())
    logging.getLogger().addHandler(handler)     # Savecraft's and the core's alike
    _handler = handler
    earlier = sys.excepthook
    earlier_thread = threading.excepthook
    _hooks = (earlier, earlier_thread)

    def uncaught(kind, value, tb) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            log.critical("an error no code caught", exc_info=(kind, value, tb))
        earlier(kind, value, tb)
    sys.excepthook = uncaught

    def uncaught_thread(args) -> None:
        if args.exc_type is not SystemExit:
            log.critical("an error no code caught, in the thread %s",
                         args.thread.name if args.thread else "?",
                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        earlier_thread(args)
    threading.excepthook = uncaught_thread
    return path


def window_error(kind, value, tb) -> None:
    """An action of the window that failed (Tk's report_callback_exception), written to the
    file when it is kept."""
    if _handler is not None:
        log.error("an action of the window failed", exc_info=(kind, value, tb))


def stop() -> None:
    """Close the file and put the hooks back (tests)."""
    global _handler, _hooks
    if _handler is not None:
        logging.getLogger().removeHandler(_handler)
        _handler.close()
        _handler = None
    if _hooks is not None:
        sys.excepthook, threading.excepthook = _hooks
        _hooks = None
