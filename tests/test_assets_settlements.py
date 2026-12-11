"""Settlements on the Assets page: each settlement a save has claimed (main game), a row of kind
Settlement with its name, its galaxy and coordinates as Location, its population on the card,
and Copy to another save... (the Saves page's settlement copy, for this one). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import present, saveindex, settlements, writer

from .test_gui import close, open_app, pump, save, world  # noqa: F401
from .test_settlements import HAVEN_UA, endpoint, history, state

MINE = {"UID": "76561198000000001", "LID": "", "USN": "Me", "PTK": "ST"}


def _with_haven(root):
    psd = root["BaseContext"]["PlayerStateData"]
    psd["SettlementStatesV2"] = [state(9, "Haven", HAVEN_UA, MINE)] + [state(0)] * 99
    psd["SettlementHistory"] = [history(9, 100.5)] + [history()] * 3
    psd["SettlementLocalSaveData"] = []
    psd["SettlementStateRingBufferIndexV2"] = 1
    psd["TeleportEndpoints"] = [endpoint(HAVEN_UA, (1.0, 2.0, 3.0))]
    return root


def _blank_settlements(root):
    psd = root["BaseContext"]["PlayerStateData"]
    psd["SettlementStatesV2"] = [state(0)] * 100
    psd["SettlementHistory"] = [history()] * 4
    psd["SettlementLocalSaveData"] = []
    psd["SettlementStateRingBufferIndexV2"] = 0
    psd["TeleportEndpoints"] = []
    psd["PersistentPlayerBases"] = [{"BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
                                     "Owner": {**MINE, "TS": 5}, "Objects": [],
                                     "LastEditedById": "", "LastEditedByUsername": ""}]
    return root


def test_a_save_s_facts_keep_its_claimed_settlements_through_the_cache(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _with_haven(save("First")), name="First")
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    for _ in range(2):                                       # read, then from the cache
        facts = saveindex.facts_of(data, cache_dir=cache)
        (row,) = facts.settlements
        assert row[0] == "base" and row[2] == "Haven" and row[3] == f"0x{HAVEN_UA:016X}"
        assert row[4] == 9                                   # its population


@pytest.fixture
def two(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    testing.write_steam_save(live, 1, _with_haven(save("First")), name="First",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _blank_settlements(save("Second")), name="Second",
                             saved_at=1_790_000_100)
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
            yield window, page
        finally:
            close(window)


def _haven(page):
    return next((iid, c) for iid, c in page.rows.items() if c.asset.kind == "settlement")


def test_a_claimed_settlement_is_a_row_with_where_it_is(two):
    window, page = two
    page.kind = "settlement"
    page.refresh()
    _iid, c = _haven(page)
    cells = page.cells(c)
    assert (cells["name"], cells["kind"]) == ("Haven", "Settlement")
    assert cells["galaxy"] == present.galaxy_text(window.snapshot.data, 3)
    rows = dict(present.facts(c, window.snapshot.data))
    assert rows["Location"].startswith(present.galaxy_text(window.snapshot.data, 3))
    assert "coordinates" in rows["Location"] and rows["Population"] == "9"
    page._fill_kinds()
    assert page.kinds.item("settlement", "values") == ("Settlements", "1")


def test_a_settlement_is_copied_to_another_save_from_its_row(two, monkeypatch):
    from nms_savecraft.gui import actions
    window, page = two
    page.kind = "settlement"
    page.refresh()
    _iid, c = _haven(page)
    groups = page.actions_of(c)
    (copy_it,) = [a for g in groups for a in g if a.text == "Copy to another save..."]
    second = next(s.place for s in window.snapshot.live.saves if s.place.slot == 2)
    monkeypatch.setattr(actions, "ask_save", lambda *a, **k: second)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        copy_it.command()
    assert len(window.held) == 1
    (said,) = asked                     # the copies play apart from here (the game's behaviour)
    assert "play it separately" in said
    assert [s.name for s in settlements.claimed(writer.root_now(window.held, second))] == ["Haven"]
