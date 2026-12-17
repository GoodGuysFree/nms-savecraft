"""On copies of this machine's live Steam saves of the newest game version (slow): every edit
builder runs on them in memory and either builds an edit that applies or refuses with a
reason, never anything else. Nothing is written: each edit is applied to a parsed copy.
Counts and outcomes only; no names or ids are printed (2026-11-10). One test per save and
group of edits, so the workers share them (tests/real_saves.py)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import (appearance, copies, edits, gamedata, knowledge, share,
                           travel, upgrades)
from nms_savecraft import inventory_edits as ie

from . import real_saves
from .gamedata_env import GAMEDATA, needs_gamedata

REAL = GAMEDATA
REFUSED = (edits.EditError, api.EditRefused)
#: the saves the edits run on; each takes its things from the next one (the last from the first)
NEWEST = 4234
SAVES = real_saves.live_saves("steam", NEWEST)
#: inventories take longest (over a minute on a large save): every third inventory a test
INVENTORY_PARTS = 3
GROUPS = ("looks", "settlements", "assets",
          *(f"inventories{n}" for n in range(INVENTORY_PARTS)), "renames", "classes")


def _roots(folders) -> list[tuple[dict, int]]:
    out = []
    for folder in folders:
        if api.platform_of(folder) != "steam":
            continue
        for _no, slot in api.scan_save_dir(folder).slots.items():
            m = slot.newest
            if m is None or not m.valid or m.info is None or m.info.base_version < NEWEST:
                continue
            out.append((api.read_member(m).root, m.info.base_version))
    return out


def pair(save, saves=None) -> tuple[tuple[int, int], tuple[int, int]]:
    """A save and the one it takes things from (the next in the list)."""
    saves = SAVES if saves is None else saves
    return save, saves[(saves.index(save) + 1) % len(saves)]


_DUMPED: dict[int, tuple[dict, str]] = {}


def _applies(root: dict, edit: edits.Edit) -> None:
    """The edit applies to the save's text and the result parses. The text of a save is made
    once (the tests never change a parsed save: conftest.real_live_root)."""
    held = _DUMPED.get(id(root))
    if held is None or held[0] is not root:
        held = _DUMPED[id(root)] = (root, api.dumps(root))
    api.parse_text(api.edit_text(held[1], list(edit.changes)))


def _try(fn) -> edits.Edit | None:
    try:
        return fn()
    except REFUSED:
        return None


def _looks(root, other, base, data) -> int:
    built = 0
    here, there = travel.active_context(root), travel.active_context(other)
    for fn in (lambda: knowledge.learn_from(other, root, "x", context=here, source_context=there),
               lambda: appearance.take_look(other, root, "x", context=here, source_context=there),
               lambda: appearance.take_vehicle_look(other, root, "x", "freighter",
                                                    context=here, source_context=there)):
        edit = _try(fn)
        if edit is not None:
            _applies(root, edit)
            built += 1
    return built


def _settlements(root, other, base, data) -> int:
    # a claimed settlement and a song into the other save (S39, S40)
    from nms_savecraft import settlements as settlements_
    from nms_savecraft import songs as songs_
    built = 0
    # a save with no main game (an expedition-only save) claims none, as the app reads it
    # (saveindex.settlement_rows)
    for s in (_try(lambda: settlements_.claimed(root)) or [])[:2]:
        edit = _try(lambda: settlements_.copy_settlement(root, s, other))
        if edit is not None:
            _applies(other, edit)
            built += 1
    for song in songs_.songs(root)[:1]:
        edit = _try(lambda: songs_.copy_song(root, song, other))
        if edit is not None:
            _applies(other, edit)
            built += 1
    return built


def _assets(root, other, base, data) -> int:
    built = 0
    seen: dict = {}
    for a in api.assets_of(root):
        if seen.setdefault(a.kind, 0) >= 2:
            continue
        seen[a.kind] += 1
        if a.kind in copies.COPIES and a.context == "base":
            edit = _try(lambda: copies.copy_asset(root, a, other, "base"))
            if edit is not None:
                _applies(other, edit)
                built += 1
        if a.kind in share.SHAREABLE:
            data_ = _try(lambda: share.export_asset(root, a, base))
            if data_ is not None:
                shared = share.read_shared(data_)          # its own file always reads
                edit = _try(lambda: share.import_asset(shared, other))
                if edit is not None:
                    _applies(other, edit)
                    built += 1
    return built


def _inventories(root, other, base, data, part: int = 0) -> int:
    built = 0
    for n, inv in enumerate(api.inventories_of(root)):
        if n % INVENTORY_PARTS != part:
            continue
        for s in inv.slots[:1]:
            ie.stack_identity(root, ie.SlotRef(inv.where, s.number, s.item, s.x, s.y))
        ie.supercharge_room(inv, data)
        offered = ie.installable(inv, data)
        free = ie.free_slots(inv)
        if offered and free:                    # the first offered, in the first free slot
            edit = _try(lambda: ie.install(root, tuple(inv.where), offered[0][0], *free[0],
                                           data))
            if edit is not None:
                _applies(root, edit)
                built += 1
        spot = next(((x, y) for x, y in inv.valid if ie.can_supercharge(inv, data, x, y)),
                    None)
        if spot is not None:
            edit = _try(lambda: ie.supercharge(root, tuple(inv.where), *spot, data))
            if edit is not None:
                _applies(root, edit)
                built += 1
    return built


def _renames(root, other, base, data) -> int:
    # renames, the save's name, currencies, Get unstuck: build and apply
    built = 0
    here = travel.active_context(root)
    for fn in [lambda: edits.rename_save(root, "Probe name"),
               lambda: edits.set_currencies(root, "base", {"Units": 1_000}),
               *[(lambda d=d: travel.wake_in_station(root, d, here))
                 for d in travel.destinations(root, here)[:2]]]:
        edit = _try(fn)
        if edit is not None:
            _applies(root, edit)
            built += 1
    assert built, "not even the save's name changes"
    return built


def _classes(root, other, base, data) -> int:
    # each kind's name, class and traits
    built = 0
    seen_kind: dict = {}
    for a in api.assets_of(root):
        if seen_kind.setdefault(a.kind, 0) >= 1:
            continue
        seen_kind[a.kind] += 1
        builders = []
        if a.kind in edits.NAME_FIELD:
            builders.append(lambda: edits.rename(root, a, "Probe"))
        if a.kind in upgrades.FIELDS and a.cls:
            builders.append(lambda: upgrades.set_class(root, a, "S", data))
        if a.kind == "companion":
            builders.append(lambda: edits.set_traits(root, a, {"Aggression": 0.5}))
        for fn in builders:
            edit = _try(fn)
            if edit is not None:
                _applies(root, edit)
                built += 1
    return built


RUN = {"looks": _looks, "settlements": _settlements, "assets": _assets,
       "renames": _renames, "classes": _classes,
       **{f"inventories{n}": (lambda *a, n=n: _inventories(*a, part=n))
          for n in range(INVENTORY_PARTS)}}


@pytest.fixture(scope="module")
def data():
    return gamedata.GameData(REAL, gamedata.sets(REAL)[-1].build)


@pytest.mark.slow
@needs_gamedata
@pytest.mark.parametrize("save,group",
                         real_saves.params(SAVES if len(SAVES) >= 2 else [], GROUPS))
def test_every_edit_builds_or_refuses_on_the_live_saves(save, group, real_live_root, data):
    here, there = pair(save)
    root, base = real_live_root(here)
    other, _ = real_live_root(there)
    built = RUN[group](root, other, base, data)
    print(f"{group}: {built} built and applied")


def test_each_save_takes_from_the_next_one():
    saves = [(0, 1), (0, 2), (1, 1)]
    assert [pair(s, saves)[1] for s in saves] == [(0, 2), (1, 1), (0, 1)]
    assert set(RUN) == set(GROUPS)
