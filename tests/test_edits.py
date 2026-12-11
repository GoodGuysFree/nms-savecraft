"""Named edits (phase 6) on made-up saves: each builds the patch that changes exactly what it
names, from the save as it is now, and refuses what it cannot do."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
FREIGHTER = "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTER_PROC.SCENE.MBIN"


def ship(name, seed=0x51):
    return {"Name": name, "Resource": {"Filename": SHIP, "Seed": [True, f"0x{seed:016X}"]}}


PSD = {"Units": -1, "Nanites": 5, "PrimaryShip": 0, "PrimaryVehicle": 0,
       "ShipOwnership": [ship("Swift"), ship("Mule", 0x52)],
       "VehicleOwnership": [{"Name": "", "Location": 7}, {"Name": "Dune", "Location": "0x1"}],
       # the Nomad's Geobay: Dune can be summoned, so it may be made the one in use
       "PersistentPlayerBases": [{"BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
                                  "Objects": [{"ObjectID": "^GARAGE_S"}]}],
       "CurrentFreighter": {"Filename": FREIGHTER, "Seed": [True, "0x9"]},
       "PlayerFreighterName": "Lark",
       "Pets": [{"CreatureID": "^CAT", "CreatureSeed": [True, "0x1"], "BirthTime": 5}]}
SAVE = {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": PSD}}


def root():
    return testing.obfuscated(SAVE)


def asset(kind, name=None):
    return next(a for a in api.assets_of(root()) if a.kind == kind and (name is None or a.name == name))


def test_renaming_an_asset_replaces_its_name_and_nothing_else():
    edit = edits.rename(root(), asset("ship", "Mule"), "  Old Mule ")
    assert edit.what == "rename ship 'Mule' to 'Old Mule'"
    (change,) = edit.changes
    assert isinstance(change, api.Replace)
    assert change.where == ("BaseContext", "PlayerStateData", "ShipOwnership", 1, "Name")
    assert json.loads(change.raw) == "Old Mule"


def test_a_name_the_save_lacks_is_added():
    (change,) = edits.rename(root(), asset("companion"), "Moss").changes
    assert isinstance(change, api.AddMember) and change.name == "CustomName"
    assert change.where == ("BaseContext", "PlayerStateData", "Pets", 0)


def test_the_current_freighter_is_renamed_where_the_game_keeps_its_name():
    (change,) = edits.rename(root(), asset("freighter"), "Heron").changes
    assert change.where == ("BaseContext", "PlayerStateData", "PlayerFreighterName")


@pytest.mark.parametrize("name, why", [("", "empty"), ("   ", "empty"), ("x" * 32, "at most 31"),
                                       ("é" * 16, "at most 31"),       # 32 bytes of UTF-8
                                       ("a\nb", "control"), ("a\tb", "control"),
                                       ("a\x1bb", "control"), ("a\rb", "control")])
def test_a_bad_name_is_refused(name, why):
    with pytest.raises(edits.EditError, match=why):
        edits.rename(root(), asset("ship", "Swift"), name)


@pytest.mark.parametrize("kind, chars, size", [
    ("ship", 31, 31), ("multitool", 31, 31), ("exocraft", 31, 31), ("freighter", 31, 31),
    ("companion", 32, 31), ("frigate", 42, 31), ("base", 42, 63), ("save", 42, 127)])
def test_names_are_as_long_as_the_game_lets_them_be_counted_in_characters(kind, chars, size):
    """The game's rename box counts characters (code points), and the 32-byte fields hold 31
    bytes, as the game does."""
    limit = edits.NAME_LIMITS[kind]
    assert limit == (chars, size)
    wide = "日" * min(chars, size // 3)                  # 3 bytes each
    assert edits.clean_name(wide, limit) == wide
    assert edits.clean_name("x" * min(chars, size), limit)
    with pytest.raises(edits.EditError, match=f"at most {min(chars, size)}"):
        edits.clean_name("x" * (min(chars, size) + 1), limit)


def test_letters_the_game_takes_are_taken_in_a_name():
    zwj = "Ship 👩‍🚀"                                    # a joined emoji: zero-width joiner inside
    assert edits.clean_name(zwj, edits.NAME_LIMITS["ship"]) == zwj


def test_an_asset_the_save_no_longer_holds_is_refused():
    gone = asset("ship", "Mule")
    save = json.loads(json.dumps(SAVE))
    del save["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]
    with pytest.raises(edits.EditError, match="no longer holds"):
        edits.rename(testing.obfuscated(save), gone, "x")


def test_an_asset_that_moved_is_found_by_its_key():
    mule = asset("ship", "Mule")
    save = json.loads(json.dumps(SAVE))
    ships = save["BaseContext"]["PlayerStateData"]["ShipOwnership"]
    ships.insert(0, ship("New", 0x99))
    (change,) = edits.rename(testing.obfuscated(save), mule, "Old Mule").changes
    assert change.where[-2] == 2                        # where it is now, not where it was


def test_the_save_is_renamed_in_its_common_state():
    edit = edits.rename_save(root(), "Second Life")
    (change,) = edit.changes
    assert change.where == ("CommonStateData", "SaveName") and json.loads(change.raw) == "Second Life"
    with pytest.raises(edits.EditError, match="no name"):
        edits.rename_save(testing.obfuscated({"PlayerStateData": {}}), "x")


@pytest.mark.parametrize("currency, amount, stored", [
    ("Units", 4_294_967_295, -1), ("Units", 2_147_483_648, -2_147_483_648), ("Units", 5, 5),
    ("Nanites", 0, 0), ("Quicksilver", 1200, 1200)])
def test_a_currency_is_stored_as_the_game_stores_it(currency, amount, stored):
    edit = edits.set_currency(root(), "base", currency, amount)
    (change,) = edit.changes
    assert json.loads(change.raw) == stored
    assert edit.what == f"set {currency} to {amount:,}"


@pytest.mark.parametrize("amount", [-1, 4_294_967_296, 1.5, True, "5"])
def test_a_currency_out_of_range_is_refused(amount):
    with pytest.raises(edits.EditError, match="whole number"):
        edits.set_currency(root(), "base", "Units", amount)


def test_currencies_read_as_the_game_shows_them():
    assert edits.currencies(root(), "base") == {"Units": 4_294_967_295, "Nanites": 5,
                                                "Quicksilver": None}
    with pytest.raises(edits.EditError, match="no expedition"):
        edits.currencies(root(), "expedition")


def test_a_ship_or_an_exocraft_is_made_the_one_in_use():
    edit = edits.make_current(root(), asset("ship", "Mule"))
    (change,) = edit.changes
    assert change.where == ("BaseContext", "PlayerStateData", "PrimaryShip")
    assert json.loads(change.raw) == 1 and edit.what == "make ship 'Mule' the current ship"
    (change,) = edits.make_current(root(), asset("exocraft", "Dune")).changes
    assert change.where[-1] == "PrimaryVehicle" and json.loads(change.raw) == 1
    with pytest.raises(edits.EditError, match="already"):
        edits.make_current(root(), asset("ship", "Swift"))
    with pytest.raises(edits.EditError, match="Only a ship"):
        edits.make_current(root(), asset("companion"))


def changed(spawn=None, mule=None):
    """SAVE with the player's state ``spawn`` and the second ship's entry ``mule``."""
    import copy
    plain = copy.deepcopy(SAVE)
    if spawn:
        plain["BaseContext"]["SpawnStateData"] = {"LastKnownPlayerState": spawn}
    if mule:
        plain["BaseContext"]["PlayerStateData"]["ShipOwnership"][1] = mule
    return testing.obfuscated(plain)


@pytest.mark.parametrize("state", ["InShip", "InShipLanded", "OnFootInCorvette",
                                   "OnFootInCorvetteLanded"])
def test_no_ship_is_made_the_one_in_use_while_the_player_is_aboard_one(state):
    from nms_savecraft import shipeditor
    with pytest.raises(edits.EditError, match="not made the current ship") as err:
        edits.make_current(changed(spawn=state), asset("ship", "Mule"))
    assert shipeditor.ABOARD_WHY in str(err.value)
    assert edits.make_current(changed(spawn="OnFoot"), asset("ship", "Mule")).changes


def test_a_ship_the_game_does_not_load_is_not_made_the_one_in_use():
    seedless = {"Name": "Mule", "Resource": {"Filename": SHIP, "Seed": [False, "0x0"]}}
    r = changed(mule=seedless)
    mule = next(a for a in api.assets_of(r) if a.name == "Mule")
    with pytest.raises(edits.EditError, match="not made the current ship"):
        edits.make_current(r, mule)


def test_a_corvette_with_no_design_is_not_made_the_one_in_use():
    from nms_savecraft import shipslots
    corvette = {"Name": "Mule", "Resource": {"Filename": shipslots.CORVETTE_MODEL,
                                             "Seed": [True, "0x52"]}}
    r = changed(mule=corvette)
    mule = next(a for a in api.assets_of(r) if a.name == "Mule")
    assert mule.kind == "corvette"
    with pytest.raises(edits.EditError, match="no design"):
        edits.make_current(r, mule)


def test_a_name_of_31_bytes_fits_and_accents_count_twice():
    assert edits.rename(root(), asset("ship", "Swift"), "x" * 31).what.endswith("x" * 31 + "'")
    assert edits.rename(root(), asset("ship", "Swift"), "\u00e9" * 15)


def test_several_currencies_are_one_change():
    edit = edits.set_currencies(root(), "base", {"Units": 7, "Nanites": 9})
    assert edit.what == "set Units to 7, set Nanites to 9" and len(edit.changes) == 2
    with pytest.raises(edits.EditError):
        edits.set_currencies(root(), "base", {})


TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def _tool_save(name):
    return testing.obfuscated({"CommonStateData": {"SaveName": "Main"}, "BaseContext": {
        "PlayerStateData": {"Multitools": [{"Name": name, "Resource": {
            "Filename": TOOL, "Seed": [True, "0x7"]}, "Seed": [True, "0x7"]}]}}})


def test_a_renamed_multitool_is_said_as_the_window_names_it():
    """The Changes row used to say "rename multitool to 'Held two'": the
    spelling the code uses, and not which multi-tool (it had no name of its own; the window
    shows the one the game makes up)."""
    save = _tool_save("")
    (tool,) = [a for a in api.assets_of(save) if a.kind == "multitool"]
    edit = edits.rename(save, tool, "Held two", shown="Blazing Ostrom ER7")
    assert edit.what == "rename multi-tool 'Blazing Ostrom ER7' to 'Held two'"
    assert edits.rename(save, tool, "Held two").what == "rename multi-tool to 'Held two'"


def test_its_own_name_is_said_before_the_one_shown():
    save = _tool_save("Spark")
    (tool,) = [a for a in api.assets_of(save) if a.kind == "multitool"]
    assert edits.rename(save, tool, "Held two", shown="Something else").what == \
        "rename multi-tool 'Spark' to 'Held two'"


@pytest.mark.parametrize("kind, word", [("exocraft", "exocraft"), ("companion", "companion")])
def test_every_kind_is_said_in_plain_words(kind, word):
    assert edits.rename(root(), asset(kind), "Moss").what.startswith(f"rename {word} ")


def test_an_old_style_multitool_is_not_renamed_in_the_wrong_field():
    save = testing.obfuscated({"PlayerStateData": {
        "CurrentWeapon": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x7"]}}})
    (tool,) = [a for a in api.assets_of(save) if a.kind == "multitool"]
    with pytest.raises(edits.EditError, match="before multi-tool collections"):
        edits.rename(save, tool, "Spark")
