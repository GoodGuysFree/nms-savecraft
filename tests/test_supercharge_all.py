"""Supercharge all slots and Revert supercharged of a technology inventory, on made-up saves:
every open slot supercharged in one change, the game's own count only asked about; without
rules.supercharged_layout the game's default layout is not known, so Revert supercharged is
refused saying so."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api

from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_inventory_edits import TECH, data_root, owned_save, specials, tech_save


def _data(tmp_path):
    return gamedata.GameData(data_root(tmp_path / "d"), "200")


def _applied(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def test_every_open_slot_is_supercharged_in_one_change_asked_past_the_game_s_count(tmp_path):
    data = _data(tmp_path)
    root = tech_save("B")                           # 4 open slots; the game gives B 2
    assert ie.supercharge_all_refused(ie.inventory(root, TECH), data) == ""
    edit = ie.supercharge_all(root, TECH, data)
    assert edit.ask == ("The game itself gives this inventory 2 supercharged slots; this makes "
                        "it 4. Supercharge all anyway?")
    assert len(edit.changes) == 1                   # one change: one undo puts it back
    after = _applied(root, edit)
    assert sorted(specials(after, TECH)) == [(0, 0), (1, 0), (2, 0), (3, 0)]
    assert ie.supercharge_all_refused(ie.inventory(after, TECH), data) == \
        "every open slot is supercharged"
    with pytest.raises(EditError, match="Every open slot is supercharged"):
        ie.supercharge_all(after, TECH, data)


def test_the_slots_left_are_added_to_those_supercharged_already(tmp_path):
    data = _data(tmp_path)
    root = tech_save("B")
    one = _applied(root, ie.supercharge(root, TECH, 1, 0, data))
    edit = ie.supercharge_all(one, TECH, data)
    assert "this makes it 4" in edit.ask
    assert sorted(specials(_applied(one, edit), TECH)) == [(0, 0), (1, 0), (2, 0), (3, 0)]


def test_within_the_game_s_count_it_asks_nothing(tmp_path, monkeypatch):
    data = _data(tmp_path)
    monkeypatch.setattr(ie, "supercharge_room", lambda inv, d: (8, 9, 5))
    assert ie.supercharge_all(tech_save("B"), TECH, data).ask == ""


def test_without_the_game_s_count_it_asks(tmp_path):
    root = tech_save("B")
    assert "does not say how many" in ie.supercharge_all(root, TECH, None).ask


def test_only_a_technology_inventory_is_offered(tmp_path):
    data = _data(tmp_path)
    root = tech_save("B")
    general = ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory")
    assert ie.supercharge_all_refused(ie.inventory(root, general), data) == \
        "only a technology inventory's slots are supercharged"
    with pytest.raises(EditError, match="technology inventory"):
        ie.supercharge_all(root, general, data)


def test_the_multi_tool_in_use_keeps_its_copy_the_same(tmp_path):
    data = _data(tmp_path)
    root = owned_save()
    store = ("BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    after = _applied(root, ie.supercharge_all(root, store, data))
    assert len(specials(after, store)) == 3
    assert len(api.items(after, "BaseContext", "PlayerStateData", "WeaponInventory",
                         "SpecialSlots")) == 3


def test_an_asset_s_technology_inventory_is_the_one_it_acts_on(tmp_path):
    data = _data(tmp_path)
    root = tech_save("B")
    ship = next(a for a in api.assets_of(root) if a.kind == "ship")
    assert tuple(ie.asset_tech_inventory(root, ship, data).where) == TECH
    tool = next(a for a in api.assets_of(owned_save()) if a.kind == "multitool")
    assert ie.asset_tech_inventory(owned_save(), tool, data).field == "Store"


# --- Revert supercharged ----------------------------------------------------------------------

def test_the_game_s_default_layout_is_not_known_yet(tmp_path):
    data = _data(tmp_path)
    for owner in ("ship", "multitool", "exosuit", "freighter", "exocraft"):
        assert ie.default_supercharged(owner, None, "S", data) is None
    root = tech_save("B")
    assert ie.revert_supercharged_refused(ie.inventory(root, TECH), data) == \
        "the game's default layout is not known yet"
    with pytest.raises(EditError, match="The game's default layout is not known yet"):
        ie.revert_supercharged(root, TECH, data)


def test_with_a_default_layout_the_inventory_takes_it_in_one_change(tmp_path, monkeypatch):
    """Once the game data gives the layout, the supercharged slots become exactly it."""
    data = _data(tmp_path)
    seen = []

    def layout(owner, model, cls, data_, seed=None):
        seen.append((owner, model, cls, seed))
        return frozenset({(0, 0), (2, 0)})
    monkeypatch.setattr(ie, "default_supercharged", layout)
    root = tech_save("B")
    every = _applied(root, ie.supercharge_all(root, TECH, data))
    edit = ie.revert_supercharged(every, TECH, data)
    assert len(edit.changes) == 1
    after = _applied(every, edit)
    assert sorted(specials(after, TECH)) == [(0, 0), (2, 0)]
    assert seen[-1] == ("ship", None, "B", 0x51)       # its class and Resource.Seed
    assert ie.revert_supercharged_refused(ie.inventory(after, TECH), data, 0x51) == \
        "its supercharged slots are the game's own already"
    with pytest.raises(EditError, match="the game's own already"):
        ie.revert_supercharged(after, TECH, data)


def test_supercharge_all_is_not_offered_for_an_exocraft(tmp_path, monkeypatch):
    """GGF: no point offering Supercharge all on an exocraft; its slots are supercharged one at
    a time, and Revert supercharged stays."""
    import dataclasses
    data = _data(tmp_path)
    root = tech_save("B")
    inv = ie.inventory(root, TECH)
    car = dataclasses.replace(inv, owner="exocraft", index=0)
    assert ie.supercharge_all_offered(inv) and not ie.supercharge_all_offered(car)
    assert ie.supercharge_all_refused(car, data) == ie.NOT_FOR_EXOCRAFT
    monkeypatch.setattr(ie, "inventory", lambda root_, where: car)
    with pytest.raises(EditError):
        ie.supercharge_all(root, TECH, data)


def test_an_exocraft_s_menu_has_revert_supercharged_only(monkeypatch):
    from types import SimpleNamespace
    from nms_savecraft.gui import itemactions
    monkeypatch.setattr(itemactions, "_steam_why", lambda copy: "")
    monkeypatch.setattr(itemactions, "_data", lambda app: None)
    monkeypatch.setattr(ie, "asset_revert_known", lambda a, data: True)
    act = lambda label, run, why, change: label          # noqa: E731
    for kind, want in (("exocraft", [itemactions.REVERT_SUPERCHARGED]),
                       ("ship", [itemactions.SUPERCHARGE_ALL, itemactions.REVERT_SUPERCHARGED])):
        copy = SimpleNamespace(asset=SimpleNamespace(kind=kind, index=0))
        assert itemactions._charge_actions(None, copy, act) == want
