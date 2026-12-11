"""An egg of a creature the game data doesn't know (a mod's, on a modded save) is left as it is
(DESIGN.md S7): the game counts its slot as free, so an item given back there would name the
next egg laid in it too. It is still listed, with a plain line, and no path offers or makes its
missing item. When it can't be told (no game data, data without a creature table, a save newer
than the data), it is listed as before, but no item is written for a creature the data lacks.
Made-up saves and made-up game data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import eggcheck, gamedata, problems
from nms_savecraft.edits import EditError

from .test_copies import egg, egg_item
from .test_eggcheck import _root
from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixtures

LINE = "an egg of a creature the game data doesn't know (a mod's?): left as it is"
BASE = 4236


def with_creatures(root: Path, ids=("QUAD_PET",)) -> Path:
    """``root`` (made-up game data) with an ``assets.creatures`` table in each set."""
    shard = "tables/assets.creatures/a.json"
    (root / shard).parent.mkdir(parents=True, exist_ok=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": "assets.creatures", "records": {
        i: {"game": {}} for i in ids}}), encoding="utf-8")
    for path in root.glob("sets/*/set.json"):
        info = json.loads(path.read_text(encoding="utf-8"))
        info["tables"]["assets.creatures"] = {"key": "id", "count": len(ids),
                                              "status": "complete", "shards": [shard]}
        path.write_text(json.dumps(info), encoding="utf-8")
    return root


def _data(tmp_path, creatures=True):
    root = build_root(tmp_path / "nmsdata", builds=(("300", "7.16", [BASE]),))
    return gamedata.GameData(with_creatures(root) if creatures else root, "300")


def _mod(name, seed):
    return dict(egg(name, seed), CreatureID="^MOD_BEAST")


def _save(tmp_path):
    """Eggs: A (fine), Mod (a mod's creature, no item), B (no item)."""
    return _root(tmp_path / "st_1", [egg("A", 1), _mod("Mod", 2), egg("B", 3)], [egg_item(1, 0)])


def test_an_egg_of_a_creature_the_data_does_not_know_is_left_as_it_is(tmp_path):
    root = _save(tmp_path)
    found = eggcheck.judged(eggcheck.issues(root), _data(tmp_path), BASE)
    assert [(i.kind, i.egg) for i in found] == [(eggcheck.UNKNOWN, 2), (eggcheck.NO_ITEM, 3)]
    assert found[0].creature == "^MOD_BEAST"
    mark, words = eggcheck.mark_of(found[0])
    assert mark and len(mark) <= 10 and words == LINE[0].upper() + LINE[1:] + "."


@pytest.mark.parametrize("how", ["no data", "no creature table", "a newer save"])
def test_when_it_can_t_be_told_it_is_listed_as_before(tmp_path, how):
    root = _save(tmp_path)
    data = None if how == "no data" else _data(tmp_path, creatures=how != "no creature table")
    base = BASE + 10 if how == "a newer save" else BASE
    found = eggcheck.judged(eggcheck.issues(root), data, base)
    assert [(i.kind, i.egg) for i in found] == [(eggcheck.NO_ITEM, 2), (eggcheck.NO_ITEM, 3)]


def test_no_item_is_ever_made_for_it(tmp_path):
    root, data = _save(tmp_path), _data(tmp_path)
    with pytest.raises(EditError, match="doesn't know"):
        eggcheck.add_item(root, "base", 2, data)
    assert "B" in eggcheck.add_item(root, "base", 3, data).what      # a known one still is


def test_the_problems_page_lists_it_with_no_fix(tmp_path):
    root, data = _save(tmp_path), _data(tmp_path)
    found = [p for p in problems.check(problems.Look(root, data, BASE)) if p.kind == "egg"]
    mod = next(p for p in found if "'Mod'" in p.words)
    assert mod.warning and not mod.fix and LINE in mod.words
    assert next(p for p in found if "'B'" in p.words).fix == "Add its missing egg item."
    with pytest.raises(EditError):
        problems.fix_edit(root, mod, data)


def test_a_newer_save_s_unknown_creature_gets_no_fix_either(tmp_path):
    """Undecided (the save is newer than the data): listed as before, but its fix is refused."""
    root, data = _save(tmp_path), _data(tmp_path)
    found = problems.check(problems.Look(root, data, BASE + 10))
    mod = next(p for p in found if "'Mod'" in p.words)
    assert not mod.fix and not mod.warning and "can't fix it" in mod.words


def test_its_creature_is_kept_through_the_cache(tmp_path):
    from nms_savecraft import saveindex
    live = tmp_path / "st_1"
    _root(live, [egg("A", 1), _mod("Mod", 2)], [egg_item(1, 0)])
    raw = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    saveindex.facts_of(raw, cache_dir=cache)
    again = eggcheck.of_facts(saveindex.facts_of(raw, cache_dir=cache))     # from the cache
    assert [(i.kind, i.egg, i.creature) for i in again] == [(eggcheck.NO_ITEM, 2, "^MOD_BEAST")]


# --- the Assets page and the Companions page ---------------------------------------------------

@pytest.fixture
def modded(world, tmp_path):
    """First: A (fine), Mod (a mod's creature, no item), B (no item); game data that knows
    QUAD_PET only."""
    tk = pytest.importorskip("tkinter")
    from nms_savecraft import config
    live, _settings, cache = world
    data = with_creatures(build_root(tmp_path / "moddata", builds=(("300", "7.16", [BASE]),)))
    settings = config.Settings(game_data=str(data))
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    blank = dict(egg("", 0), CreatureID="^")
    psd["Eggs"] = [egg("A", 1), _mod("Mod", 2), egg("B", 3)] + [dict(blank) for _ in range(15)]
    psd["Inventory"]["Slots"] += [dict(egg_item(1, 4), Index={"X": 4, "Y": 0})]
    psd["Inventory"]["ValidSlotIndices"] = [{"X": x, "Y": y} for x in range(10) for y in range(2)]
    psd["Inventory"]["Width"], psd["Inventory"]["Height"] = 10, 2
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("assets")
            page.kind = "egg"
            page.refresh()
            yield window, page
        finally:
            close(window)


def _texts(groups):
    return [a.text for g in groups for a in g]


def test_the_assets_page_says_it_and_offers_no_item(modded):
    _window, page = modded
    c = next(c for c in page.rows.values() if c.asset.name == "Mod")
    issue = page.egg_issue(c)
    assert issue is not None and issue.kind == eggcheck.UNKNOWN
    assert LINE in page.egg_words(c, issue).lower()
    assert page.egg_fixes(c, issue) == []
    assert "Add its missing egg item" not in _texts(page.actions_of(c))
    b = next(c for c in page.rows.values() if c.asset.name == "B")
    assert "Add its missing egg item" in _texts(page.actions_of(b))


def test_the_companions_page_says_it_and_offers_no_item(modded):
    window, _page = modded
    comp = window.show("companions")
    comp.save_box.current(0)
    comp._picked()
    pump(window, lambda: comp.root is not None)
    issue = comp.issues.get(1)
    assert issue is not None and issue.kind == eggcheck.UNKNOWN
    entries = [label for label, _cmd, _on in comp.menu_entries(("egg", 1))]
    assert "Add its missing egg item" not in entries
    assert "Add its missing egg item" in [label for label, _cmd, _on in
                                          comp.menu_entries(("egg", 2))]
