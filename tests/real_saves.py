"""The live saves of this machine, as the slow real-data tests split their work: one test per
save (and per group of edits), so ``pytest -m slow -n 4`` spreads them over the workers. The
list is read once per process at collection, read-only (each save's header only); the tests
then read copies (conftest.real_live_folder). A test's id names the folder's place in the list
and the slot, never the account the folder is named for."""
from __future__ import annotations

import functools
from pathlib import Path

import pytest


@functools.lru_cache(maxsize=1)
def _found() -> tuple[tuple[int, str, int, int | None, int], ...]:
    """(folder number, platform, slot, the newest save's game version, its size) of each slot
    whose newest save reads, in the order of ``api.live_save_dirs()``."""
    from nms_save_vault.core import api
    try:
        folders = [Path(f) for f in api.live_save_dirs()]
    except (OSError, ValueError):
        return ()
    out = []
    for n, folder in enumerate(folders):
        try:
            slots = api.scan_save_dir(folder).slots
        except (OSError, ValueError):
            continue
        for no, slot in sorted(slots.items()):
            m = slot.newest
            if m is None or not m.valid or m.info is None:
                continue
            try:
                size = Path(m.data_path).stat().st_size
            except (OSError, TypeError):
                size = 0
            out.append((n, api.platform_of(folder), no, m.info.base_version, size))
    return tuple(out)


def live_saves(platform: str | None = None, min_base: int | None = None) -> list[tuple[int, int]]:
    """(folder number, slot) of each live save, of ``platform`` and at least ``min_base``."""
    return [(n, slot) for n, plat, slot, base, _size in _found()
            if (platform is None or plat == platform)
            and (min_base is None or (base is not None and base >= min_base))]


def size(save: tuple[int, int]) -> int:
    """How large a save is (the larger, the longer its tests take)."""
    return next((s for n, _p, slot, _b, s in _found() if (n, slot) == save), 0)


def save_id(save: tuple[int, int]) -> str:
    return f"f{save[0]}s{save[1]}"


def params(saves: list[tuple[int, int]], groups: tuple[str, ...] = ()) -> list:
    """pytest params: each save, or each save with each group."""
    if not groups:
        return [pytest.param(s, id=save_id(s)) for s in saves]
    return [pytest.param(s, g, id=f"{save_id(s)}-{g}") for s in saves for g in groups]
