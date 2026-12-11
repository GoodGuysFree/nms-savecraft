"""Which save files have a corvette problem (the Ship slots page's "(!)"), kept between runs.

Keyed by the sha256 of a save's data file: that is the Vault's version id (a stored member's
``vid`` is its data hash), so a live file and every Vault copy of it share one answer, and a
version is checked once. When Savecraft makes a backup for any reason, it writes the status,
so it need not check again; only a backup made with NMS Save Vault directly, not from inside
Savecraft, has to be checked. So every write
Savecraft makes records the save as it was (what the Vault keeps before writing) and as written
(:func:`record_places`, before and after)."""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterable
from pathlib import Path

from nms_save_vault.core import api

from . import shipslots

log = logging.getLogger(__name__)

#: v3: the main game and the expedition count (Ship slots shows either); v2 counted only the
#: main game, so its answers are not read and each version is checked once more.
FILE = "ship-slots-problems-v3.json"


def _path(cache_dir) -> Path | None:
    return Path(cache_dir) / FILE if cache_dir else None


def load(cache_dir) -> dict[str, bool]:
    """Every answer kept: {data sha256: has a problem}. Older keys ("<playthrough>|<vid>") are
    read as their vid; anything else unreadable is left out (checked again)."""
    path = _path(cache_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
    except (OSError, ValueError):
        return {}
    out: dict[str, bool] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            key = str(k).rsplit("|", 1)[-1]
            if len(key) == 64 and all(c in "0123456789abcdef" for c in key):
                out[key] = bool(v)
    return out


def save(cache_dir, flags: dict[str, bool]) -> None:
    path = _path(cache_dir)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(flags), encoding="utf-8")
    except OSError:
        log.info("the ship slots' problem list could not be kept")


def record(cache_dir, found: dict[str, bool]) -> None:
    """Add ``found`` to what is kept."""
    if found:
        flags = load(cache_dir)
        flags.update(found)
        save(cache_dir, flags)


def sha_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def of_bytes(data: bytes, size_hint: int | None = None) -> tuple[str, bool]:
    """(the key, whether it has a corvette problem) of a save data file's bytes."""
    root = api.decode_save(data, bare_size_hint=size_hint or None).root
    return sha_of(data), shipslots.has_problems(root)


def record_places(cache_dir, places: Iterable, *, root_of=None) -> None:
    """Record the live saves at ``places`` (saveindex.Place) as they are on disk now. Called
    before a write (what the Vault keeps) and after it (what was written). Never raises: an
    answer missing is only checked later. A save recorded already is not decoded again;
    ``root_of(place)``: the save as just written, parsed already (its held changes), checked
    instead of decoding the file (responsiveness, 2026-11-23)."""
    from . import writer
    found: dict[str, bool] = {}
    known = load(cache_dir) if cache_dir is not None else {}
    for place in places:
        try:
            member = writer.current_member(place)
            data = Path(member.data_path).read_bytes()
            key = sha_of(data)
            if key in known:
                continue
            root = root_of(place) if root_of is not None else None
            if root is not None:
                found[key] = shipslots.has_problems(root)
                continue
            hint = getattr(member.info, "size_decompressed", None) if member.info else None
            key, problems = of_bytes(data, hint)
            found[key] = problems
        except Exception:  # noqa: BLE001 - the "(!)" is extra: a write never fails for it
            log.info("a save's corvette check was not recorded", exc_info=True)
    record(cache_dir, found)
