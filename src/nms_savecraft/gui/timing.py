"""How long the window's slow steps take, kept in ``timings.log`` in Savecraft's own folder to
measure them (2026-11-17: "Still too slow. Perhaps add logging and measure in the next
version"). A few lines per change; the file stays small (rotated at 512 KB)."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger("nms_savecraft.timing")
_FORMAT = "%(asctime)s %(message)s"


def keep(folder: Path) -> Path | None:
    """Write the timings to ``folder``/timings.log from now on; None when it cannot be."""
    path = Path(folder) / "timings.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=1, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(_FORMAT))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return path


def stop() -> None:
    """Close the file (tests)."""
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()
