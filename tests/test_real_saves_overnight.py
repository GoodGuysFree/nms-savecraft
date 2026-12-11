"""On copies of this machine's live Steam saves of the newest game version (slow): what was built
on 2026-11-29 runs on them in memory: copy and paste of stacks (into another save, in their
arrangement and into the empty slots), Sort by every way, Remove of a placed save beacon, and
the base stats and their ranges. Each builds an edit that applies or refuses with a reason,
never anything else. Nothing is written. Counts and outcomes only; no names or ids printed."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import gamedata, itemclip, placed, saveindex, upgrades
from nms_savecraft import inventory_edits as ie

from .gamedata_env import needs_gamedata
from .test_real_saves_edits import REAL, _applies, _roots, _try


def _items(inv) -> list[tuple[int, int]]:
    return [(s.x, s.y) for s in inv.slots
            if s.item and s.kind in ("Substance", "Product") and not ie._egg(s)
            and s.x is not None and s.y is not None]


@pytest.mark.slow
@needs_gamedata
def test_the_night_s_edits_build_or_refuse_on_the_live_saves(real_live_copy):
    saves = _roots(real_live_copy)
    if len(saves) < 2:
        pytest.skip("fewer than two live Steam saves of the newest game version here")
    data = gamedata.GameData(REAL, gamedata.sets(REAL)[-1].build)
    built = refused = 0
    reasons: dict = {}
    for i, (root, _base) in enumerate(saves):
        other = saves[(i + 1) % len(saves)][0]
        targets = [t for t in api.inventories_of(other)
                   if not ie.tech_only(t) and t.owner != "grave" and len(ie.free_slots(t)) >= 3]
        for inv in api.inventories_of(root):
            cells = _items(inv)
            if len(cells) < 2:
                continue
            clip = itemclip.copy_stacks(root, tuple(inv.where), cells[:3], data)
            for dst in targets[:2]:
                for empty_only in (True, False):
                    at = None if empty_only else ie.free_slots(dst)[0]
                    try:
                        edit = itemclip.paste(other, tuple(dst.where), at, clip, data,
                                              same_save=False, empty_only=empty_only)
                    except (ie.EditError, api.EditRefused) as exc:
                        refused += 1
                        # the reason's kind only, no item names: "... which holds a stack"
                        why = str(exc).split(", which ")[-1][:50]
                        reasons[why] = reasons.get(why, 0) + 1
                        continue
                    _applies(other, edit)
                    built += 1
            for by, _words in ie.SORTS:
                edit = _try(lambda: ie.sort(root, tuple(inv.where), data, by=by))
                if edit is not None:
                    _applies(root, edit)
                    built += 1
            break                                   # one inventory a save is enough
        for row in saveindex.beacon_rows(root)[:2]:
            context, oid, address, stamp, where = row
            asset = api.Asset(context=context, kind="beacon", index=where[-1], where=tuple(where),
                              key="k", name="", model=oid, cls=None, current=None, galaxy=0,
                              address=address, facts={"placed": stamp})
            edit = placed.remove(root, asset)       # each found must build
            _applies(root, edit)
            built += 1
        assets = [a for a in api.assets_of(root) if a.kind in ("ship", "corvette", "multitool")]
        stats = saveindex.stats_of(root, assets)
        for a in assets:
            for sid, value in stats.get(saveindex.name_key(a), []):
                assert isinstance(sid, str) and isinstance(value, (int, float))
            upgrades.stat_ranges(data, a.kind, a.model, a.cls)      # never raises
    print(f"night's edits on {len(saves)} saves: {built} built and applied, {refused} refused")
    print("refused because:", sorted(reasons.items(), key=lambda kv: -kv[1])[:6])
    assert built
