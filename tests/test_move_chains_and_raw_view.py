"""Chains of moves through several saves, the raw view's hidden ids, and eggs in the tool in
use, as tests of the fixed behaviour. Made-up saves only; no Tk."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, rawview, writer
from nms_savecraft import config

from .test_eggs_in_tools_and_cycles import _hold_move, _tool_save, TOOL


def _k(name: str) -> str:
    return next(iter(testing.obfuscated({name: 0})))


# --- held moves: an asset moved on through a save that ends as it was ------------------------

def _real_empty_save(name, tool_names):
    """As _tool_save, but every empty multi-tool slot as the game keeps one: all alike (no
    seed: test_copies.empty_tool)."""
    from .test_copies import empty_tool
    root = _tool_save(name, tool_names)
    tools = root["BaseContext"]["PlayerStateData"]["Multitools"]
    for i, n in enumerate(tool_names):
        if not n:
            tools[i] = empty_tool()
    return root


@pytest.fixture
def chain(tmp_path):
    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    for n, names in ((1, ["K1", "Alpha", ""]), (2, ["K2", "", ""]), (3, ["K3", "Gamma", ""])):
        testing.write_steam_save(live, n, _real_empty_save(f"S{n}", names), name=f"S{n}",
                                 saved_at=1_790_000_000 + n)
    with testing.game_closed():
        yield [Place(live, "steam", n, "A") for n in (1, 2, 3)]


def test_an_asset_moved_on_through_a_middle_save_is_written_into_its_last_save_first(chain):
    """Alpha 1 -> 2, then Alpha 2 -> 3. Save 2 ends as it was, so only 1 and 3 are written.
    Alpha leaves save 1 and arrives in save 3: save 3 must be written before save 1, or a
    write that dies between them leaves Alpha in neither (save 2 never had it on disk)."""
    one, two, three = chain
    store = held.Held()
    _hold_move(store, one, two, "Alpha")
    _hold_move(store, two, three, "Alpha")
    order = store.write_order()
    assert one in order and three in order, order
    assert order.index(three) < order.index(one), (
        f"write order {[p.slot for p in order]}: save 1 (gives Alpha) before save 3 "
        "(receives it)")


def test_a_cycle_closed_through_a_save_that_ends_as_it_was_is_refused(chain):
    """Alpha 1 -> 2, Alpha 2 -> 3, then Gamma 3 -> 1. Save 1 loses Alpha and gains Gamma,
    save 3 gains Alpha and loses Gamma: whichever is written first, a write that dies
    between them loses one asset. Once, the third move was refused."""
    one, two, three = chain
    store = held.Held()
    _hold_move(store, one, two, "Alpha")
    _hold_move(store, two, three, "Alpha")
    try:
        _hold_move(store, three, one, "Gamma")
    except edits.EditError:
        return
    order = store.write_order()
    pytest.fail(f"held; it would be written in the order {[p.slot for p in order]}, "
                "and no order keeps both Alpha and Gamma safe")


# --- the raw view: ownership data outside the deny list --------------------------------------

def _bytebeat_save():
    """A ByteBeat song the player made: the game keeps its author's online id, user name and
    platform with it (save.keys of 7.14 names AuthorOnlineID, AuthorUsername, AuthorPlatform,
    under ByteBeatLibrary.MySongs). The id and name here are made up."""
    psd = {"ByteBeatLibrary": {"MySongs": [{"Name": "Tune", "AuthorOnlineID": "76561198000000001",
                                           "AuthorUsername": "SomePlayerName",
                                           "AuthorPlatform": "Steam"}]}}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd}})


def _names():
    table = {_k(n): {"names": [n]} for n in (
        "CommonStateData", "SaveName", "BaseContext", "PlayerStateData", "ByteBeatLibrary",
        "MySongs", "Name", "AuthorOnlineID", "AuthorUsername", "AuthorPlatform")}
    return rawview.Names(table)


def test_the_save_keys_of_7_14_name_these_keys():
    """The keys the game data's save.keys gives for these names (the unpacked game data, set 26540391:
    m7b AuthorOnlineID, 4ha AuthorUsername, d2f AuthorPlatform)."""
    assert (_k("AuthorOnlineID"), _k("AuthorUsername"), _k("AuthorPlatform")) == ("m7b", "4ha", "d2f")


def test_the_raw_view_never_shows_an_online_id_or_a_user_name():
    root, names = _bytebeat_save(), _names()
    song = ("BaseContext", "PlayerStateData", "ByteBeatLibrary", "MySongs", 0)
    song = tuple(_k(s) if isinstance(s, str) else s for s in song)
    shown = [r.value for r in rawview.children(root, song, names)]
    found = rawview.find(root, names, "7656119")
    copied = rawview.value_text(root, song, names) or ""
    leaks = {"row values": [v for v in shown if "76561198" in v or "SomePlayer" in v],
             "search finds the id": found,
             "copy holds the id or name": "76561198" in copied or "SomePlayerName" in copied}
    assert not any(leaks.values()), leaks


# --- the egg of the tool in use, moved to another save ---------------------------------------

def test_an_egg_whose_item_is_in_the_tool_in_use_can_be_moved(tmp_path):
    """The double count (the tool in use is kept twice: Store and WeaponInventory) is fixed
    in inventory_edits, but move_egg counts the egg's items the same way: two found, one
    reachable, so it refuses with 'where Savecraft does not reach'. Its leave edit is mirrored,
    so both copies would go."""
    from .test_copies import egg, egg_item, empty_egg, hold
    item = egg_item(1)
    store = dict(hold(), Slots=[item])
    src = {"CommonStateData": {"SaveName": "Source"}, "BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "PrimaryShip": 0,
        "Multitools": [{"Name": "Egg tool", "Resource": {"Filename": TOOL, "Seed": [True, "0x1"]},
                        "Seed": [True, "0x1"], "Store": store}],
        "WeaponInventory": json.loads(json.dumps(store)),
        "ShipOwnership": [], "Inventory": hold(),
        "Eggs": [egg("Speckled", 4), empty_egg()]}}}
    dst = {"CommonStateData": {"SaveName": "Target"}, "BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "PrimaryShip": 0, "Multitools": [], "ShipOwnership": [],
        "Inventory": hold(), "Eggs": [empty_egg(), empty_egg()]}}}
    source, target = testing.obfuscated(src), testing.obfuscated(dst)
    wanted = next(a for a in api.assets_of(source) if a.kind == "egg" and a.name == "Speckled")
    try:
        leave, _arrive = copies.move_asset(source, wanted, target)
    except edits.EditError as exc:
        pytest.fail(f"refused: {exc}")
    assert len(leave.changes) == 3      # the Store item, its WeaponInventory copy, the entry


# --- the S16 vault recorded with a change that stopped part-way ------------------------------

def test_a_change_finished_in_the_s16_vault_is_listed_once_the_chosen_one_is_back(tmp_path):
    """A write through the S16 vault (app.vault_root = the new default one) finished in the
    vault, but Savecraft stopped before its line 'done' (the pending line, which records the
    vault, is all the list has). Next window the chosen vault is back
    (vault_root None): the list settles that line against the chosen vault, not the one it
    records, so the change is not listed (and nothing holds back an older undo of its slot)."""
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
        result = writer.write(ready, ready.plan.confirmations)
        assert result.status == "done"
        listing = config.app_dir() / writer.CHANGES
        lines = listing.read_text(encoding="utf-8").splitlines()
        kept = [ln for ln in lines if '"pending"' in ln]            # it stopped before 'done'
        assert kept and '"vault"' in kept[0]
        listing.write_text("\n".join(kept) + "\n", encoding="utf-8")
        in_s16 = [c["op_id"] for c in writer.changes(default)]
        assert result.op_id in in_s16                                # the S16 window lists it
        later = [c["op_id"] for c in writer.changes(None)]           # the chosen vault is back
        assert result.op_id in later, "the change is gone from the list once the chosen vault is back"
