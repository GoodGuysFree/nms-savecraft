"""File names with control characters and parking several frigates, each a test that failed
before its fix.
Made-up saves only; no real Tk dialog."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_gui import applied, close, open_app, pump
from .test_gui import world  # noqa: F401 - the fixture
from .test_share_frigate import frigate
from .test_share_frigate import save as fleet_save
from .test_share_frigate import applied as edit_applied

NAME_KEY = next(iter(testing.obfuscated({"CustomName": 0})))


def _doc(name):
    source = fleet_save([frigate(name)])
    asset = next(a for a in api.assets_of(source) if a.kind == "frigate")
    return json.loads(share.export_asset(source, asset, 4234))


# --- a file's name with a control character at its end goes into the save --------------

@pytest.mark.parametrize("bad", ["Bold\n", "Bold\t", "\rBold", "Bold\x1f", "Bold\x85"])
def test_a_file_name_with_a_control_character_at_its_end_is_refused(bad):
    """tests/test_share_names.py: 'A file's name is still refused when it is too long or holds
    a control character'. clean_name strips the ends before it looks for one, and
    _check_name no longer compares, so one at an end is read and put in a save."""
    doc = _doc("Fine")
    doc["entry"][NAME_KEY] = bad
    try:
        shared = share.read_shared(json.dumps(doc).encode("ascii"))
    except EditError:
        return
    target = fleet_save([frigate("Mine")])
    after = edit_applied(target, share.import_asset(shared, target))
    names = [api.get(f, "CustomName") for f in
             api.items(after, "BaseContext", "PlayerStateData", "FleetFrigates")]
    pytest.fail(f"a name with a control character was imported into the save: {names!r}")


def test_control_one_inside_the_name_is_refused():
    doc = _doc("Fine")
    doc["entry"][NAME_KEY] = "Bo\nld"
    with pytest.raises(EditError, match="name"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_a_goatfungus_ship_named_with_a_control_character_at_its_end_is_refused():
    """The same through another editor's file (import_foreign -> _check_name)."""
    from .test_copies import empty_ship, ship, tool
    from .test_copies import save as ship_save
    donor = ship_save("Other", [tool("T", 7)], [ship("Swift\n")], [False])
    entry = donor["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]
    foreign = share.read_foreign(json.dumps(entry).encode("ascii"), "x.sh0")
    target = testing.obfuscated(ship_save("Mine", [tool("T", 8)],
                                          [ship("Mine", seed=0x70), empty_ship()],
                                          [False, False]))
    try:
        edit = share.import_foreign(foreign, target)
    except EditError as exc:
        if "name" in str(exc):
            return
        pytest.skip(f"refused for another reason: {exc}")
    pytest.fail(f"imported: {edit.what!r}")


# --- several selected frigates: the second is found at its old index ------------------

def _fleet_root(name, fleet):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0},
        "CurrentFreighter": {"Filename": "MODELS/FREIGHTER_PROC.SCENE.MBIN",
                             "Seed": [True, "0x9"]},
        "FleetFrigates": fleet, "FleetExpeditions": []}}}


def _twin(cls):
    f = frigate("Twin")
    f["InventoryClass"] = {"InventoryClass": cls}        # clones that grew apart: the Class column
    return f


def _classes(live, slot):
    root = api.read_member(api.scan_save_dir(live).slots[slot].newest).root
    return sorted(a.cls for a in api.assets_of(root) if a.kind == "frigate")


def _stored_classes(vault) -> list:
    """The classes of the frigates parked in the vault's storage."""
    from nms_savecraft import storage
    found, _bad = storage.listed(storage.storage_dir(vault, create=False))
    return sorted(api.get(s.shared.entry, "InventoryClass", "InventoryClass") for s in found)


def _park_two_of_three(world_, tmp_path, monkeypatch, fleet, pick):
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world_
    testing.write_steam_save(live, 1, _fleet_root("First", fleet), name="First",
                             saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _fleet_root("Store", []), name="Store",
                             saved_at=1_790_000_002)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "")
    vault = api.create_vault(tmp_path / "vault")
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=vault)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            frigates = sorted((c for c in window.snapshot.index.copies
                               if c.asset.kind == "frigate" and c.place.slot == 1),
                              key=lambda c: c.asset.index)
            chosen = [frigates[i] for i in pick]
            assert actions.park_many(window, chosen) == len(pick), told
            applied(window)
            return _classes(live, 1), _stored_classes(vault), [c.asset.cls for c in chosen], told
        finally:
            close(window)


def test_the_two_selected_frigates_are_the_two_parked(world, tmp_path, monkeypatch):
    """Three frigates of one key and name (copied in twice, grown apart: classes C, B, A).
    The first two selected and parked: the first leaves, the others move up one, and the
    second is looked for at its old index, where the third now is (edits.find): A is parked
    and B stays."""
    kept, parked, chosen, told = _park_two_of_three(
        world, tmp_path, monkeypatch, [_twin("C"), _twin("B"), _twin("A")], (0, 1))
    assert chosen == ["C", "B"]
    assert parked == ["B", "C"] and kept == ["A"], (kept, parked, told)


def test_the_first_and_third_selected_are_both_parked(world, tmp_path, monkeypatch):
    """The first and third selected: after the first leaves, the third is at index 1 and two
    'Twin' frigates of its key remain, none at its old index: it is refused as no longer in
    the save (it is), and only one of the two is parked."""
    kept, parked, chosen, told = _park_two_of_three(
        world, tmp_path, monkeypatch, [_twin("C"), _twin("B"), _twin("A")], (0, 2))
    assert chosen == ["C", "A"]
    assert parked == ["A", "C"] and kept == ["B"], (kept, parked, told)


def test_control_the_later_index_first_parks_the_two_selected(world, tmp_path, monkeypatch):
    kept, parked, chosen, told = _park_two_of_three(
        world, tmp_path, monkeypatch, [_twin("C"), _twin("B"), _twin("A")], (2, 0))
    assert chosen == ["A", "C"]
    assert parked == ["A", "C"] and kept == ["B"], (kept, parked, told)


# --- an earlier fix covered only "none may be changed"; with one that may, the other is told it
# looks like that already -------------------------------------------------------------------

def _look(part):
    return {"DescriptorGroups": [part], "PaletteID": "^", "Colours": [], "TextureOptions": [],
            "BoneScales": [], "Scale": 1.0}


def _r12_window(world_, tmp_path):
    from .test_frigate_files_and_other_versions import _window
    return _window(world_, tmp_path)


def test_a_save_of_another_version_is_not_told_it_looks_like_that(world, tmp_path,
                                                                       monkeypatch):
    """Two saves selected: slot 2 (newest version) looks like slot 1 already, slot 3 is of
    another game version. _changeable keeps slot 2 only; it raises 'alike', so the user is
    told 'None of these saves can take that look: each looks like that already...', which
    slot 3 does not (it may not be changed); nothing says so."""
    from nms_savecraft.gui import actions
    from .test_gui import save
    live, _settings, _cache = world
    for slot_no, part, base in ((1, "^A", None), (2, "^A", None), (3, "^C", 4232)):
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
        window = _r12_window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.take_player_look(window, [by_slot[2], by_slot[3]])
            assert len(window.held) == 0
            msg = " ".join(told)
            assert not ("each looks like that already" in msg and "version" not in msg), told
        finally:
            close(window)


# --- an earlier fix incomplete: no game data counts every source "of another game version" -------

def test_no_game_data_is_not_called_saves_to_load_and_save_in_the_game(world, tmp_path,
                                                                           monkeypatch):
    """Learn from 'All my other saves' with no game data chosen: source_readiness says 'Choose
    the game data in Settings first.' for every source, each is counted as of another game
    version, and the user is told to load each save in the game and save it there, which does
    not help."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions
    from .test_gui import save
    live, _settings, _cache = world
    for slot_no, tech in ((1, ["^A"]), (2, ["^B"]), (3, [])):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: told.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # All my other saves
    with testing.game_closed():
        window = _r12_window(world, tmp_path)
        try:
            monkeypatch.setattr(config.Settings, "game_data_dir", lambda self: None)
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.learn_from(window, by_slot[3])
            msg = " ".join(told)
            assert "game data" in msg, told
        finally:
            close(window)
