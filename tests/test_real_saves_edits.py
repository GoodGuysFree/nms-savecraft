"""On copies of this machine's live Steam saves of the newest game version (slow): every edit
builder runs on them in memory and either builds an edit that applies or refuses with a
reason, never anything else. Nothing is written: each edit is applied to a parsed copy.
Counts and outcomes only; no names or ids are printed (2026-11-10)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import (appearance, copies, edits, gamedata, knowledge, share,
                           travel, upgrades)
from nms_savecraft import inventory_edits as ie

from .gamedata_env import GAMEDATA, needs_gamedata

REAL = GAMEDATA
REFUSED = (edits.EditError, api.EditRefused)


def _roots(folders) -> list[tuple[dict, int]]:
    out = []
    for folder in folders:
        if api.platform_of(folder) != "steam":
            continue
        for _no, slot in api.scan_save_dir(folder).slots.items():
            m = slot.newest
            if m is None or not m.valid or m.info is None or m.info.base_version < 4234:
                continue
            out.append((api.read_member(m).root, m.info.base_version))
    return out


def _applies(root: dict, edit: edits.Edit) -> None:
    api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def _try(fn) -> edits.Edit | None:
    try:
        return fn()
    except REFUSED:
        return None


@pytest.mark.slow
@needs_gamedata
def test_every_edit_builds_or_refuses_on_the_live_saves(real_live_copy):
    saves = _roots(real_live_copy)
    if len(saves) < 2:
        pytest.skip("fewer than two live Steam saves of the newest game version here")
    data = gamedata.GameData(REAL, gamedata.sets(REAL)[-1].build)
    built = 0
    for i, (root, base) in enumerate(saves):
        other = saves[(i + 1) % len(saves)][0]
        here, there = travel.active_context(root), travel.active_context(other)
        for fn in (lambda: knowledge.learn_from(other, root, "x", context=here, source_context=there),
                   lambda: appearance.take_look(other, root, "x", context=here, source_context=there),
                   lambda: appearance.take_vehicle_look(other, root, "x", "freighter",
                                                        context=here, source_context=there)):
            edit = _try(fn)
            if edit is not None:
                _applies(root, edit)
                built += 1
        # a claimed settlement and a song into the other save (S39, S40)
        from nms_savecraft import settlements as settlements_
        from nms_savecraft import songs as songs_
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
        for inv in api.inventories_of(root):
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
        # renames, the save's name, currencies, Get unstuck, class, traits: build and apply
        for fn in [lambda: edits.rename_save(root, "Probe name"),
                   lambda: edits.set_currencies(root, "base", {"Units": 1_000}),
                   *[(lambda d=d: travel.wake_in_station(root, d, here))
                     for d in travel.destinations(root, here)[:2]]]:
            edit = _try(fn)
            if edit is not None:
                _applies(root, edit)
                built += 1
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
    assert built > 0
