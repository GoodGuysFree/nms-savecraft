"""Supercharged slots, held moves and undo through another vault, as tests of the fixed
behaviour. Made-up saves only."""
from __future__ import annotations

import sys
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, edits, gamedata, held, writer
from nms_savecraft import inventory_edits as ie

from .test_eggs_in_tools_and_cycles import _tool_save
from .test_move_chains_and_raw_view import chain  # noqa: F401


def _k(name: str) -> str:
    return next(iter(testing.obfuscated({name: 0})))


# --- goatfungus export: another kind's goatfungus extension ----------------------------------

def _export(world, tmp_path, monkeypatch, typed: str, kind: str):
    """actions.export_to over the test_gui world, the save dialog answered ``typed``."""
    from nms_savecraft import share
    from nms_savecraft.gui import actions, loader
    live, settings, cache = world
    snap = loader.load(settings, cache, folders=[live], history=False)
    copy = next(c for c in snap.index.copies if c.asset.kind == kind)
    app = SimpleNamespace(held=held.Held(), settings=settings, snapshot=snap, read_only=False,
                          set_status=lambda *a, **k: None)
    monkeypatch.setattr(actions, "busy", lambda app_, text, work: work())
    monkeypatch.setattr(actions, "_egg_first", lambda app_, c: True)
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename",
                        lambda **k: str(tmp_path / typed))
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: said.append(a[1]) or False)
    monkeypatch.setattr(share, "readable_names", lambda data: {_k("Name"): "Name"})
    return actions.export_to(app, copy), said


@pytest.fixture
def gui_world(tmp_path):
    from .test_gui import save
    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    return live, settings, tmp_path / "cache"


def test_a_ship_given_goatfungus_s_multitool_extension_is_not_written_as_nomnom_s(
        gui_world, tmp_path, monkeypatch):
    """A ship exported as Swift.wp0 (goatfungus's extension, the multi-tool's): the user asked
    for goatfungus's format. export_to takes .wp0 as one of FOREIGN's NomNom-ish extensions
    and writes NomNom's file, Swift.shp, instead (actions.py:728-746)."""
    written, said = _export(gui_world, tmp_path, monkeypatch, "Swift.wp0", "ship")
    data = written.read_bytes() if written is not None else b""
    assert written is None or b'"FileVersion"' not in data, (
        f"asked for goatfungus's file (.wp0), wrote NomNom's {written.name}; said {said}")


# --- supercharge: only a technology inventory --------------------------------------------------

def _data_root(root: Path) -> Path:
    """Game data as set 26540391 has it for these: every exosuit inventory's size type Suit
    (3, corner 9,2), every freighter inventory's FreighterSmall (4, corner 9,2)."""
    tables = {
        "rules.inventory_limits": {
            "Inventory": {"max_width": 10, "max_height": 6, "max_slots": 60,
                          "confidence": "likely", "size_type": "Suit"},
            "Inventory_Cargo": {"max_width": 10, "max_height": 6, "max_slots": 60,
                                "confidence": "likely", "size_type": "Suit"},
            "Inventory_TechOnly": {"max_width": 10, "max_height": 6, "max_slots": 60,
                                   "confidence": "likely", "size_type": "Suit"},
            "FreighterInventory_Cargo": {"max_width": 10, "max_height": 6, "max_slots": 60,
                                         "confidence": "likely", "size_type": "FreighterSmall"}},
        "rules.inventory": {"GenerationData": {"game": {"GenerationDataPerSizeType": {
            "Suit": {"MaxNumSpecialTechSlots": 3, "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}},
            "FreighterSmall": {"MaxNumSpecialTechSlots": 4,
                               "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}}}}}},
    }
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.13", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return root


def _grid(group):
    return {"Slots": [], "ValidSlotIndices": [{"X": x, "Y": y} for y in range(2) for x in range(4)],
            "Class": {"InventoryClass": "C"}, "StackSizeGroup": {"InventoryStackSizeGroup": group},
            "Width": 4, "Height": 2, "SpecialSlots": []}


def test_only_a_technology_inventory_is_offered_a_supercharged_slot(tmp_path):
    """The game supercharges technology slots (upgrades.TECH: a ship's Inventory_TechOnly, a
    multi-tool's Store; the ship's technology). supercharge_room takes
    the size type of any exosuit or freighter inventory (_limit_name returns inv.field), and
    the game data gives the exosuit's general and cargo inventories, and the freighter's
    cargo, the same size type as their technology ones: each is offered and supercharged."""
    data = gamedata.GameData(_data_root(tmp_path / "d"), "200")
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"Inventory": _grid("Personal"), "Inventory_Cargo": _grid("Personal"),
                            "Inventory_TechOnly": _grid("Personal"),
                            "FreighterInventory_Cargo": _grid("Freighter")}}})
    psd = ("BaseContext", "PlayerStateData")
    assert ie.can_supercharge(ie.inventory(root, psd + ("Inventory_TechOnly",)), data, 0, 0)
    offered = {}
    for field in ("Inventory", "Inventory_Cargo", "FreighterInventory_Cargo"):
        inv = ie.inventory(root, psd + (field,))
        if ie.can_supercharge(inv, data, 0, 0):
            edit = ie.supercharge(root, psd + (field,), 0, 0, data)
            offered[field] = edit.what
    assert not offered, f"supercharged slots offered on inventories that hold no technology: {offered}"


# --- the list of changes: a stopped write through the chosen vault, read in an S16 window -----

@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the vault is chosen in an installed NMS Save Vault's state.json: a "
                           'Windows install path')
def test_a_stopped_change_through_the_chosen_vault_holds_back_an_older_undo_in_an_s16_window(
        tmp_path):
    """C1 goes through the S16 vault (the chosen one was not reachable). C2, later, goes
    through the chosen vault, finishes there, but Savecraft stops before its 'done' line (its
    pending line names no vault: the chosen one). The chosen vault's drive is gone again: S16
    window (vault_root = the S16 vault). _settle_pending reads C2's line against the window's
    vault, not the chosen one, finds nothing and drops it: it is not 'unknown', so C1, older
    on the same slot, is offered for undo (writer.py:567)."""
    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _tool_save("One", ["Keep1", "Alpha", ""]), name="One",
                             saved_at=1_790_000_000)
    chosen = api.create_vault(tmp_path / "chosen")
    default = api.create_vault(tmp_path / "default")
    state = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "NMSSaveVault" / "state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"vault": str(chosen), "sources": []}), encoding="utf-8")
    one = Place(live, "steam", 1, "A")

    def apply(name, vault_root):
        store = held.Held()
        _e, made = writer.make_held(store, one, lambda r: edits.rename_save(r, name))
        store.hold(made)
        ready = writer.prepare_apply(store, vault_root=vault_root, live_dirs=[live])
        result = writer.write(ready, ready.plan.confirmations)
        assert result.status == "done", result
        return result

    with testing.game_closed():
        c1 = apply("First rename", default)             # S16 window
        c2 = apply("Second rename", None)               # the chosen vault is back
        listing = config.app_dir() / writer.CHANGES
        lines = listing.read_text(encoding="utf-8").splitlines()
        listing.write_text("\n".join(ln for ln in lines if c2.op_id not in ln) + "\n",
                           encoding="utf-8")            # it stopped before its 'done' line
        (tmp_path / "chosen").rename(tmp_path / "chosen-offline")      # the drive is gone
        listed = writer.changes(default)                # the S16 window's list
        first = next(c for c in listed if c["op_id"] == c1.op_id)
        assert not first["undoable"], (
            "C1 offered for undo while C2, newer on its slot, cannot be told (its vault is not "
            f"reachable); listed: {[(c['what'], c['undoable']) for c in listed]}")


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the vault is chosen in an installed NMS Save Vault's state.json: a "
                           'Windows install path')
def test_the_undo_offered_in_the_s16_window_would_put_back_what_c2_changed(tmp_path):
    """Severity check for the probe above: undo C1 from the S16 window. The slot holds C2's
    output, which the S16 vault never saw. Does the core block it, ask, or just write?"""
    from nms_savecraft.saveindex import Place
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _tool_save("One", ["Keep1", "Alpha", ""]), name="One",
                             saved_at=1_790_000_000)
    chosen = api.create_vault(tmp_path / "chosen")
    default = api.create_vault(tmp_path / "default")
    state = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "NMSSaveVault" / "state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"vault": str(chosen), "sources": []}), encoding="utf-8")
    one = Place(live, "steam", 1, "A")

    def apply(name, vault_root):
        store = held.Held()
        _e, made = writer.make_held(store, one, lambda r: edits.rename_save(r, name))
        store.hold(made)
        ready = writer.prepare_apply(store, vault_root=vault_root, live_dirs=[live])
        result = writer.write(ready, ready.plan.confirmations)
        assert result.status == "done", result
        return result

    with testing.game_closed():
        c1 = apply("First rename", default)
        c2 = apply("Second rename", None)
        listing = config.app_dir() / writer.CHANGES
        lines = listing.read_text(encoding="utf-8").splitlines()
        listing.write_text("\n".join(ln for ln in lines if c2.op_id not in ln) + "\n",
                           encoding="utf-8")
        (tmp_path / "chosen").rename(tmp_path / "chosen-offline")
        first = next(c for c in writer.changes(default) if c["op_id"] == c1.op_id)
        with pytest.raises(edits.EditError):            # C2 cannot be told: C1 waits
            writer.prepare_undo(first, vault_root=default, live_dirs=[live])
        after = api.read_member(api.scan_save_dir(live).slots[1].newest).root
        assert api.get(after, "CommonStateData", "SaveName") == "Second rename"


def test_a_c_class_tech_inventory_gets_no_more_supercharged_slots_than_its_class_gives(tmp_path):
    """DESIGN S27 / upgrades._supercharge: the game gives a class min(MaxNumSpecialTechSlots,
    class + 1) supercharged slots (C: 1). supercharge counts only the size type's maximum, so
    a C-class ship's technology gets a second (and on real data a third and fourth)."""
    from .test_inventory_edits import TECH, data_root, tech_save
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")      # FgtMedium: 2, corner 2,0
    root = tech_save()                                              # every inventory class C
    assert ie.inventory(root, TECH).inventory_class == "C"
    text = json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape")
    text = api.edit_text(text, list(ie.supercharge(root, TECH, 0, 0, data).changes))
    after = api.parse_text(text)
    # a 2nd is offered, after a question past the class's count
    assert ie.can_supercharge(ie.inventory(after, TECH), data, 1, 0)
    assert "1 supercharged" in ie.supercharge(after, TECH, 1, 0, data).ask


def test_a_freighter_s_count_follows_its_class(tmp_path):
    """The game gives a freighter C 1, B 2, A 3, S 4 supercharged slots
    (freightereditor.supercharge_count); past it the Inventories page asks, never refuses."""
    root_dir = _data_root(tmp_path / "d")
    shard = root_dir / "tables" / "rules.inventory_limits" / "0.json"
    table = json.loads(shard.read_text(encoding="utf-8"))
    table["records"]["FreighterInventory_TechOnly"] = {
        "max_width": 10, "max_height": 6, "max_slots": 60, "confidence": "likely",
        "size_type": "FreighterSmall"}
    shard.write_text(json.dumps(table), encoding="utf-8")
    data = gamedata.GameData(root_dir, "200")
    psd = ("BaseContext", "PlayerStateData")
    where = psd + ("FreighterInventory_TechOnly",)
    for cls, most in (("C", 1), ("B", 2), ("A", 3), ("S", 4)):
        grid = _grid("Freighter")
        grid["Class"] = {"InventoryClass": cls}
        grid["SpecialSlots"] = [{"Type": {"InventorySpecialSlotType": "TechBonus"},
                                 "Index": {"X": x, "Y": 0}} for x in range(most)]
        root = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
            "PlayerStateData": {"FreighterInventory_TechOnly": grid}}})
        assert ie.supercharge_room(ie.inventory(root, where), data)[0] == most, cls
        edit = ie.supercharge(root, where, 0, 1, data)
        slots = f"{most} supercharged slot{'s' if most != 1 else ''}"
        assert edit.ask == (f"The game itself gives this inventory {slots}; it has them. "
                            "Supercharge another anyway?"), cls
        assert edit.changes, cls


def test_the_tool_in_use_is_supercharged_in_its_copy_too(tmp_path):
    """Control: the active multi-tool's Store and the save's WeaponInventory get the same
    supercharged slot (mirrored)."""
    from .test_inventory_edits import data_root, inv
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")      # WeaponMedium: 1, corner 1,0
    store = inv()
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"ActiveMultioolIndex": 0, "WeaponInventory": json.loads(json.dumps(store)),
                            "Multitools": [{"Name": "T", "Resource": {"Filename": "X", "Seed": [True, "0x1"]},
                                            "Seed": [True, "0x1"], "Store": store}]}}})
    where = ("BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    edit = ie.supercharge(root, where, 0, 0, data)
    after = api.parse_text(api.edit_text(json.dumps(root).encode(), list(edit.changes)))
    psd = api.get(after, "BaseContext", "PlayerStateData")
    assert api.get(psd, "WeaponInventory") == api.get(api.items(psd, "Multitools")[0], "Store")


# --- held moves that carry their asset: out and back binds nothing ---------------

from .test_move_chains_and_raw_view import chain  # noqa: E402,F401,F811


def _carry(store, source, target, name):
    root = store.root(source) or api.read_member(writer.current_member(source)).root
    from nms_savecraft import copies
    wanted = next(a for a in api.assets_of(root) if a.kind == "multitool" and a.name == name)
    _arrive, made = writer.make_held_move(
        store, source, target, lambda s, t: copies.move_asset(s, wanted, t, "base"),
        carries=wanted)
    store.hold(made)


def test_an_asset_parked_and_fetched_back_binds_no_order_whatever_else_changed(chain):  # noqa: F811
    one, two, _three = chain
    store = held.Held()
    _carry(store, one, two, "Alpha")
    for place, name in ((one, "One renamed"), (two, "Two renamed")):
        _e, made = writer.make_held(store, place, lambda r, n=name: edits.rename_save(r, n))
        store.hold(made)
    _carry(store, two, one, "Alpha")                    # fetched back: held
    assert set(store.write_order()) == {one, two}


def test_a_carried_asset_moved_on_still_binds_its_first_save_to_its_last(chain):  # noqa: F811
    one, two, three = chain
    store = held.Held()
    _carry(store, one, two, "Alpha")
    _carry(store, two, three, "Alpha")
    order = store.write_order()
    assert order.index(three) < order.index(one)
    with pytest.raises(edits.EditError):
        _carry(store, three, one, "Gamma")              # Alpha 1 -> 3 and Gamma 3 -> 1
