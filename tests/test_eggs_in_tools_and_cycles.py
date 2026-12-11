"""Eggs whose items are in a multi-tool, and cycles of moves through three saves, as tests
of the fixed behaviour. Made-up saves only."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, writer
from nms_savecraft import inventory_edits as ie

from .test_inventory_edits import EMPTY_EGG, inv, slot

TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"
STORE = ("BaseContext", "PlayerStateData", "Multitools", 0, "Store")


def _egg_tool_save(active: int):
    """One multi-tool (Multitools[0]) holding an egg's only item, EGG1; the save's copy of the
    tool in use (WeaponInventory) is that tool's Store when ``active`` is 0."""
    tool = inv(slot("EGG1", 1, 1, 0, 0, "Product"))
    other = inv()
    psd = {
        "ActiveMultioolIndex": active,
        "WeaponInventory": tool if active == 0 else other,
        "Multitools": [{"Name": "Egg tool", "Resource": {"Filename": TOOL, "Seed": [True, "0x1"]},
                        "Seed": [True, "0x1"], "Store": tool},
                       {"Name": "Other", "Resource": {"Filename": TOOL, "Seed": [True, "0x2"]},
                        "Seed": [True, "0x2"], "Store": other}],
        "Eggs": [{**EMPTY_EGG, "CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                  "SpeciesSeed": 4, "GenusSeed": 5, "BirthTime": 7}, dict(EMPTY_EGG)],
    }
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd}})


def _after(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def _egg_left(after) -> tuple[bool, list]:
    psd = api.get(after, "BaseContext", "PlayerStateData")
    eggs = api.items(psd, "Eggs")
    return eggs[0] != eggs[1], copies._egg_items(api.get(after, "BaseContext"))


def test_an_egg_s_item_in_a_tool_not_in_use_takes_its_egg():
    root = _egg_tool_save(active=1)
    edit = ie.delete(root, ie.SlotRef(STORE, 0, "EGG1", 0, 0))
    still_holds, items = _egg_left(_after(root, edit))
    assert not still_holds and items == [] and "egg" in edit.what


def test_an_egg_s_item_in_the_tool_in_use_takes_its_egg_when_removed():
    """The only item of an egg removed takes its egg (else the egg holds its slot for
    good). In the multi-tool in use the save keeps the item twice (Store and its copy,
    WeaponInventory); the delete removes both, but the egg is left."""
    root = _egg_tool_save(active=0)
    edit = ie.delete(root, ie.SlotRef(STORE, 0, "EGG1", 0, 0))
    still_holds, items = _egg_left(_after(root, edit))
    assert items == [], "no item names the egg after the delete"
    assert not still_holds, (f"egg 1 still holds its creature with no item naming it "
                             f"(edit: {edit.what!r}, {len(edit.changes)} changes)")


# --- held moves: a move back that is safe ---------------------------------------------------

def _tool_save(name, tool_names):
    # an empty slot as the game keeps one: every empty entry alike (a multi-tool moved out
    # shifts the later ones down, so which empty entry ends where must not matter)
    tools = [{"Name": n, "Resource": {"Filename": TOOL, "Seed": [True, f"0x{i + 1}"]},
              "Seed": [True, f"0x{i + 1}"]} if n else
             {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
              "Seed": [False, "0x0"]} for i, n in enumerate(tool_names)]
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "PrimaryShip": 0, "PrimaryWeapon": 0, "ActiveMultioolIndex": 0,
        "ShipOwnership": [], "Multitools": tools}}}


@pytest.fixture
def two_saves(tmp_path):
    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _tool_save("One", ["Keep1", "Alpha", ""]), name="One",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _tool_save("Two", ["Keep2", "", ""]), name="Two",
                             saved_at=1_790_000_100)
    with testing.game_closed():
        yield Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A")


def _hold_move(store, source, target, name):
    root = store.root(source) or api.read_member(writer.current_member(source)).root
    wanted = next(a for a in api.assets_of(root) if a.kind == "multitool" and a.name == name)
    _arrive, made = writer.make_held_move(
        store, source, target, lambda s, t: copies.move_asset(s, wanted, t, "base"))
    store.hold(made)


def test_parking_a_tool_and_fetching_it_back_is_held(two_saves):
    """Park Alpha (save 1 -> save 2), then fetch it back (2 -> 1): one asset, out and back.
    No write order can lose it (save 2 ends as it was), yet make refuses the second move as
    'a move the other way'."""
    one, two = two_saves
    store = held.Held()
    _hold_move(store, one, two, "Alpha")
    try:
        _hold_move(store, two, one, "Alpha")
    except edits.EditError as exc:
        pytest.fail(f"the fetch-back was refused: {exc}")
    assert len(store.changes) == 2
    assert store.write_order() == []            # out and back: neither save changes in the end


@pytest.fixture
def three_saves(tmp_path):
    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    for n, names in ((1, ["K1", "Alpha", ""]), (2, ["K2", "Beta", ""]), (3, ["K3", "Gamma", ""])):
        testing.write_steam_save(live, n, _tool_save(f"S{n}", names), name=f"S{n}",
                                 saved_at=1_790_000_000 + n)
    with testing.game_closed():
        yield [Place(live, "steam", n, "A") for n in (1, 2, 3)]


def test_a_cycle_through_three_saves_is_refused(three_saves):
    """Alpha 1->2, Beta 2->3, Gamma 3->1: every save gives; the third must be refused."""
    one, two, three = three_saves
    store = held.Held()
    _hold_move(store, one, two, "Alpha")
    _hold_move(store, two, three, "Beta")
    order = store.write_order()
    assert order.index(one) > order.index(two) > order.index(three)
    with pytest.raises(edits.EditError):
        _hold_move(store, three, one, "Gamma")


def test_a_change_kept_in_the_s16_vault_can_still_be_undone_once_the_chosen_one_is_back(
        tmp_path):
    """S16: the vault NMS Save Vault chose was unplugged; the user started a new vault in the
    default place and applied a change through it (app.vault_root). Next time Savecraft opens
    (vault_root None), the chosen vault is plugged in again. The change list still offers the
    change for undo (it records no vault), but its undo is planned in the chosen vault."""
    import os
    from pathlib import Path

    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _tool_save("One", ["Keep1", "Alpha", ""]), name="One",
                             saved_at=1_790_000_000)
    chosen = api.create_vault(tmp_path / "chosen")
    default = api.create_vault(tmp_path / "default")          # the S16 vault
    path = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "NMSSaveVault" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"vault": str(chosen), "sources": []}), encoding="utf-8")
    one = Place(live, "steam", 1, "A")
    with testing.game_closed():
        store = held.Held()
        _e, made = writer.make_held(store, one, lambda r: edits.rename_save(r, "Renamed"))
        store.hold(made)
        ready = writer.prepare_apply(store, vault_root=default, live_dirs=[live])
        assert writer.write(ready, ready.plan.confirmations).status == "done"
        (change,) = writer.changes()                      # as the next window lists it
        assert change["undoable"]
        session, plan = writer.prepare_undo(change, vault_root=None, live_dirs=[live])
        assert not plan.blocked, ("offered for undo, but: "
                                  + " | ".join(writer.notices(plan)))
