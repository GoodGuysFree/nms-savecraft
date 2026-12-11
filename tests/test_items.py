"""Find any item anywhere: every stack of every live save, from saves made up with the core's
testing module; each save version is decoded once and then read from the cache."""
from __future__ import annotations

from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import items


def slot(item, amount, x, y=0, kind="Substance"):
    return {"Type": {"InventoryType": kind}, "Id": f"^{item}", "Amount": amount,
            "MaxAmount": 9999, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


def inventory(*slots):
    return {"Slots": list(slots), "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)],
            "Width": 5, "Height": 1}


def save(name, oxygen):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Inventory": inventory(slot("OXYGEN", oxygen, 0), slot("FUEL1", 7, 1)),
        "ShipOwnership": [{"Resource": {"Filename": "MODELS/SHIP.SCENE.MBIN"},
                           "Inventory_Cargo": inventory(slot("OXYGEN", 900, 2))}],
        "Chest1Inventory": inventory(),
    }}}


@pytest.fixture
def folder(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First", 250), name="First")
    testing.write_steam_save(live, 4, save("Second", 30), member=1, name="Second")
    return live


def test_every_stack_of_every_save_is_found_with_its_place(folder):
    found = items.all_stacks([folder])
    assert found.unreadable == ()
    oxygen = sorted((s.place.slot, s.place.member, s.save_name, s.owner, s.index, s.field,
                     s.number, s.amount, s.x) for s in found.stacks if s.item == "OXYGEN")
    assert oxygen == [
        (1, "A", "First", "exosuit", None, "Inventory", 0, 250, 0),
        (1, "A", "First", "ship", 0, "Inventory_Cargo", 0, 900, 2),
        (4, "B", "Second", "exosuit", None, "Inventory", 0, 30, 0),
        (4, "B", "Second", "ship", 0, "Inventory_Cargo", 0, 900, 2),
    ]
    assert {s.place.platform for s in found.stacks} == {"steam"}
    assert {s.item for s in found.stacks} == {"OXYGEN", "FUEL1"}


def test_a_save_version_is_decoded_once_then_read_from_the_cache(folder, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    first = items.all_stacks([folder], cache_dir=cache)
    assert len(list(cache.glob("*.json"))) == 2
    decoded = []
    real = api.decode_save
    monkeypatch.setattr(api, "decode_save", lambda data, **kw: decoded.append(1) or real(data, **kw))
    assert items.all_stacks([folder], cache_dir=cache) == first and decoded == []
    testing.write_steam_save(folder, 1, save("First", 251), name="First")   # the game saved
    again = items.all_stacks([folder], cache_dir=cache)
    assert decoded == [1] and len(list(cache.glob("*.json"))) == 3
    assert 251 in {s.amount for s in again.stacks if s.place.slot == 1}


def test_a_damaged_cache_file_is_read_again_never_trusted(folder, tmp_path):
    cache = tmp_path / "cache"
    first = items.all_stacks([folder], cache_dir=cache)
    for path in cache.glob("*.json"):
        path.write_text("{damaged", encoding="utf-8")
    assert items.all_stacks([folder], cache_dir=cache) == first


@pytest.mark.parametrize("damage", [
    lambda held: held["stacks"][0].pop(),                         # a row one field short
    lambda held: held["stacks"][0].__setitem__(5, 7),             # an id that is not text
    lambda held: held["assets"][0][0].__setitem__(3, "PlayerStateData"),   # a path as text
    lambda held: held["assets"][0][0].__setitem__(1, None),       # no kind
    lambda held: held.__setitem__("galaxy", []),
    lambda held: held["assets"][0].__setitem__(1, 5),             # a state that is not text
])
def test_a_cache_file_of_the_wrong_shape_is_read_again_never_trusted(folder, tmp_path, damage):
    import json

    from nms_savecraft import saveindex

    cache = tmp_path / "cache"
    first = saveindex.read_live([folder], cache_dir=cache)
    for path in cache.glob("*.json"):
        held = json.loads(path.read_text(encoding="utf-8"))
        damage(held)
        path.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.read_live([folder], cache_dir=cache) == first


def test_a_cache_file_of_another_core_index_version_is_read_again(folder, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    items.all_stacks([folder], cache_dir=cache)
    decoded = []
    real = api.decode_save
    monkeypatch.setattr(api, "decode_save", lambda data, **kw: decoded.append(1) or real(data, **kw))
    monkeypatch.setattr(api, "INDEX_VERSION", api.INDEX_VERSION + 1)   # the core's rules changed
    items.all_stacks([folder], cache_dir=cache)
    assert decoded == [1, 1]


def test_a_save_that_cannot_be_read_never_stops_the_others(folder):
    data = folder / "save.hg"                                   # slot 1, member A
    data.write_bytes(data.read_bytes()[:40])
    found = items.all_stacks([folder])
    assert [(p.slot, p.member) for p in found.unreadable] == [(1, "A")]
    assert {s.place.slot for s in found.stacks} == {4}


def test_no_folder_means_this_machine_s_live_saves(monkeypatch, folder):
    monkeypatch.setattr(api, "live_save_dirs", lambda: [Path(folder)])
    assert len(items.all_stacks().stacks) == 6


@pytest.mark.slow
def test_this_machine_s_live_saves_all_read(tmp_path, real_live_copy):
    """Copies of the live saves on this machine: every one reads, and a second look comes
    from the cache in a temp folder."""
    found = items.all_stacks(real_live_copy, cache_dir=tmp_path)
    if not found.stacks and not found.unreadable:
        pytest.skip("no stacks in the live saves on this machine")
    assert found.unreadable == ()
    assert items.all_stacks(real_live_copy, cache_dir=tmp_path) == found
