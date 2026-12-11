"""Frigate files and saves of another game version, each a test that failed before its fix
(a stack moved between games while away and back, refused safely by Apply All, is a known
limit: DESIGN S12). Made-up saves only; no real Tk dialog."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share, writer
from nms_savecraft.edits import EditError

from .test_gui import close, open_app, pump, save
from .test_gui import world  # noqa: F401 - the fixture
from .test_share_frigate import applied, frigate, the_frigate
from .test_share_frigate import save as fleet_save


# --- a frigate file goes unchecked into an empty fleet ---------------------------------

def test_a_ship_entry_in_a_frigate_file_is_refused_by_an_empty_fleet():
    """S18: a file of the newest game version 'goes in only with the shape the save keeps its
    kind in'. Into a save with a freighter and no frigate yet, no check is made at all: a
    ship's whole entry (with its inventories), sent as a frigate file, joins FleetFrigates."""
    from .test_copies import save as ship_save
    from .test_copies import ship, tool
    donor = testing.obfuscated(ship_save("Other", [tool("T", 7)], [ship("Swift")], [False]))
    entry = api.items(donor, "BaseContext", "PlayerStateData", "ShipOwnership")[0]
    doc = {"format": share.FORMAT, "version": 3, "kind": "frigate", "name": "",
           "game": {"base_version": 4234}, "entry": entry}
    shared = share.read_shared(json.dumps(doc).encode("ascii"))     # read as a frigate
    target = fleet_save([])                                         # a freighter, no frigates
    with pytest.raises(EditError):
        edit = share.import_asset(shared, target)
        fleet = api.items(applied(target, edit), "BaseContext", "PlayerStateData",
                          "FleetFrigates")
        assert api.get(fleet[0], "Inventory") is None, "a ship's inventory joined the fleet"


def test_control_the_same_file_is_refused_by_a_fleet_with_a_frigate():
    from .test_copies import save as ship_save
    from .test_copies import ship, tool
    donor = testing.obfuscated(ship_save("Other", [tool("T", 7)], [ship("Swift")], [False]))
    entry = api.items(donor, "BaseContext", "PlayerStateData", "ShipOwnership")[0]
    doc = {"format": share.FORMAT, "version": 3, "kind": "frigate", "name": "",
           "game": {"base_version": 4234}, "entry": entry}
    shared = share.read_shared(json.dumps(doc).encode("ascii"))
    with pytest.raises(EditError, match="shape|field"):
        share.import_asset(shared, fleet_save([frigate("Mine")]))


# --- an older frigate file is filled from another frigate's state -----------------------

def test_an_upgraded_frigate_takes_no_other_frigate_s_damage():
    """S18: an older file's missing fields are filled from 'the target slot's own empty
    entry'. A fleet has none, so a frigate's are filled from the fleet's first frigate: the
    imported one takes that frigate's damage and repair counts."""
    mine = frigate("Mine")
    mine.update(DamageTaken=7, NumberOfTimesDamaged=3, RepairsMade=2)
    target = fleet_save([mine])
    source = fleet_save([frigate("Old")])
    doc = json.loads(share.export_asset(source, the_frigate(source, "Old"), 4000))
    for name in ("DamageTaken", "NumberOfTimesDamaged", "RepairsMade"):   # an older version's
        doc["entry"].pop(next(iter(testing.obfuscated({name: 0}))))
    shared = share.read_shared(json.dumps(doc).encode("ascii"))
    # a fleet has no empty entry to fill them from: such a file is refused, saying why
    with pytest.raises(EditError, match="does not fill them in from another frigate"):
        share.import_asset(shared, target, upgrade=True)


# --- a frigate the game named (its rename box takes 42 characters) cannot come back -----

def test_a_frigate_with_a_name_the_game_takes_comes_back_from_its_file():
    """edits.NAME_LIMITS: the game's rename box takes 42 characters for a frigate. A frigate
    named so in its save is exported, but its own file is refused on reading ('not one the
    game takes'), while copying it to another save takes it."""
    from nms_savecraft import copies
    name = "The Long Haul Of The Outer Rim Ex"              # 33 characters, plain ASCII
    source = fleet_save([frigate(name)])
    data = share.export_asset(source, the_frigate(source, name), 4234)
    copies.copy_frigate(source, the_frigate(source, name), fleet_save([frigate("Mine")]))
    shared = share.read_shared(data)                        # EditError: not one the game takes
    assert shared.name == name


# --- a source save that cannot be read is said to be of another game version ------------

def _window(world, tmp_path):
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                      watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def test_a_damaged_other_save_is_not_called_another_game_version(world, tmp_path,
                                                                              monkeypatch):
    """Learn from 'All my other saves' when one of them has a damaged meta file now (the core
    reads no info: source_readiness says 'That save cannot be read now'). The question says
    it is 'of another game version' (the fix counts only exceptions as unreadable)."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, tech in ((1, ["^A"]), (2, ["^B"]), (3, [])):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # All my other saves
    offered_kinds = []
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            meta = writer.current_member(by_slot[2]).meta_path
            from pathlib import Path
            Path(meta).write_bytes(b"\x00" * 64)                    # damaged now
            assert not writer.current_member(by_slot[2]).valid
            actions.learn_from(window, by_slot[3])
            told = " ".join(asked + [k["note"] for _c, k in offered_kinds]) + " " + \
                window.status_text.get()
            assert "left out" in told, told
            assert "another game version" not in told, told
        finally:
            close(window)


# --- several saves that may not be changed are told they look alike already ------------

def _look(part):
    return {"DescriptorGroups": [part], "PaletteID": "^", "Colours": [], "TextureOptions": [],
            "BoneScales": [], "Scale": 1.0}


def test_saves_of_another_version_are_not_told_they_look_like_that(world, tmp_path,
                                                                                monkeypatch):
    """A fix drops the saves that may not be changed before the one question. When all
    are dropped (two saves of another game version, or two Xbox saves) the user is told
    'each looks like that already, keeps it in another shape, or has another kind of
    freighter', none of which is so; before the fix _ready said why."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, part, base in ((1, "^A", None), (2, "^B", 4232), (3, "^C", 4232)):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = [
            {"SelectedPreset": "^", "CustomData": _look(part)}]
        extra = {"base_version": base} if base else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: told.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # slot 1; the look alone
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.take_player_look(window, [by_slot[2], by_slot[3]])
            assert len(window.held) == 0
            assert told and "looks like that already" not in told[-1], told
        finally:
            close(window)
