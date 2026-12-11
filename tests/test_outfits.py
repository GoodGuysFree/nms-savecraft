"""The Outfits page: each save has room for the current outfit and up to 6 stored outfits; the
page shows the current character of each save and its 6 slots, what they look like, and copies
an outfit to another save. Made-up saves only."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import outfits
from nms_savecraft.edits import EditError
from nms_savecraft.pictures import compose

from .test_play_unlocks import data  # noqa: F401 - fixture

EMPTY = {"DescriptorGroups": [], "PaletteID": "", "Colours": [], "TextureOptions": [],
         "BoneScales": [], "Scale": 1.0}


def _set(presets=None):
    pics = object.__new__(compose.PictureSet)          # no picture files: the looks alone
    pics._custom = {"presets": presets or {}}
    return pics


def _look(*groups):
    return dict(EMPTY, DescriptorGroups=list(groups))


def test_a_worn_stored_outfit_is_drawn_from_its_slot_and_an_empty_one_is_not():
    """^OUTFITn is the save's Outfits[n-1] (n clamped to 1-6); an empty
    slot (no parts, colours or texture options) draws the seeded look, as an empty CustomData."""
    pics = _set()
    stored = [dict(EMPTY), _look("BHEAD_9"), dict(EMPTY), dict(EMPTY), dict(EMPTY),
              _look("LEGS_RUIN")]

    def worn(name):
        return {"SelectedPreset": name, "CustomData": dict(EMPTY)}
    assert pics.customisation(worn("^OUTFIT2"), 0, stored=stored)["DescriptorGroups"] == \
        ["BHEAD_9"]
    assert pics.customisation(worn("^OUTFIT1"), 0, stored=stored) is None       # empty slot
    assert pics.customisation(worn("^OUTFIT2"), 0) is None                      # none given
    assert pics.customisation(worn("^OUTFIT9"), 0, stored=stored)["DescriptorGroups"] == \
        ["LEGS_RUIN"]                                                           # clamped to 6
    coloured = dict(EMPTY, Colours=[{"Palette": {"Palette": "Paint", "ColourAlt": "Primary",
                                                 "Index": -1}, "Colour": [1, 0, 0, 1]}])
    assert pics.customisation(worn("^OUTFIT1"), 0, stored=[coloured]) is not None
    # what it wears itself wins over the slot it names
    own = {"SelectedPreset": "^OUTFIT2", "CustomData": _look("BUI_HEAD_7")}
    assert pics.customisation(own, 0, stored=stored)["DescriptorGroups"] == ["BUI_HEAD_7"]


def test_a_built_in_player_look_is_drawn_from_the_picture_set_s_presets():
    pics = _set({"START_04": _look("GEK_HEAD_1")})
    made = pics.customisation({"SelectedPreset": "^START_04", "CustomData": dict(EMPTY)}, 0)
    assert made["DescriptorGroups"] == ["GEK_HEAD_1"]
    assert pics.customisation({"SelectedPreset": "^NO_SUCH", "CustomData": dict(EMPTY)}, 0) \
        is None


# --- the outfits of a save, and a copy into another ----------------------------------------------

def look(*parts):
    return {"DescriptorGroups": [f"^{p}" for p in parts], "PaletteID": "^", "Colours": [],
            "TextureOptions": [], "BoneScales": [], "Scale": 1.0}


def a_save(wears=("HEAD_A",), preset="^", stored=(("X",),) + ((),) * 5, names=None,
           expedition=False, known=()):
    ccd = [{"SelectedPreset": preset, "CustomData": look(*wears)}] + [
        {"SelectedPreset": "^", "CustomData": look()} for _ in range(25)]
    psd = {"CharacterCustomisationData": ccd, "Outfits": [look(*p) for p in stored],
           "OutfitNames": list(names or ["Best"] + [""] * 5),
           "KnownSpecials": [f"^{k}" for k in known]}
    root = {"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": psd}}
    if expedition:
        root["ActiveContext"] = "Season"
        root["ExpeditionContext"] = {"PlayerStateData": json.loads(json.dumps(psd))}
    return testing.obfuscated(root)


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def psd_of(root, context="BaseContext"):
    return api.get(root, context, "PlayerStateData")


def parts_of(cd):
    return [g.lstrip("^") for g in api.items(cd, "DescriptorGroups")]


def test_a_save_s_outfits_are_what_it_wears_and_its_six_stored_ones():
    found = outfits.outfits_of(a_save(stored=(("X",), (), ("Y", "Z"), (), (), ()),
                                      names=["Best", "", "Third", "", "", ""]))
    assert [o.slot for o in found] == [None, 0, 1, 2, 3, 4, 5]
    worn, *stored = found
    assert outfits.parts(worn.look) == ["HEAD_A"] and worn.worn_slot is None and not worn.preset
    assert [(o.name, outfits.parts(o.look) if o.look else None) for o in stored] == [
        ("Best", ["X"]), ("", None), ("Third", ["Y", "Z"]), ("", None), ("", None), ("", None)]
    assert [o.empty for o in stored] == [False, True, False, True, True, True]


def test_what_it_wears_may_be_a_stored_outfit_or_a_built_in_look():
    worn = outfits.outfits_of(a_save(wears=(), preset="^OUTFIT3",
                                     stored=((), (), ("Y",), (), (), ())))[0]
    assert worn.worn_slot == 2 and outfits.parts(worn.look) == ["Y"]
    built_in = outfits.outfits_of(a_save(wears=(), preset="^START_04"))[0]
    assert built_in.preset == "START_04" and built_in.look is None and not built_in.empty
    plain = outfits.outfits_of(a_save(wears=()))[0]
    assert plain.look is None and not plain.preset and plain.empty


def test_an_expedition_s_outfits_are_its_own():
    root = a_save(expedition=True)
    exp = psd_of(root, "ExpeditionContext")
    api.items(exp, "OutfitNames")[0] = "On the road"
    found = outfits.outfits_of(root)
    assert found[1].name == "On the road"
    assert outfits.context_of(root) == "expedition"


def test_an_outfit_is_copied_into_a_slot_of_another_save_with_its_name():
    source, target = a_save(stored=(("X", "Y"),) + ((),) * 5), a_save(stored=((),) * 6,
                                                                         names=[""] * 6)
    outfit = outfits.outfits_of(source)[1]
    edit = outfits.copy_outfit(target, outfit, "Source", slot=3)
    after = psd_of(applied(target, edit))
    assert parts_of(api.items(after, "Outfits")[3]) == ["X", "Y"]
    assert api.items(after, "OutfitNames") == ["", "", "", "Best", "", ""]
    assert parts_of(api.get(api.items(after, "CharacterCustomisationData")[0], "CustomData")) \
        == ["HEAD_A"]                                           # what it wears stays
    assert "outfit 4" in edit.what and "Source" in edit.what


def test_overwriting_the_slot_a_save_wears_keeps_what_it_wears():
    target = a_save(wears=(), preset="^OUTFIT2", stored=((), ("OLD",), (), (), (), ()))
    source = a_save(stored=(("NEW",),) + ((),) * 5)
    edit = outfits.copy_outfit(target, outfits.outfits_of(source)[1], "Source", slot=1)
    after = psd_of(applied(target, edit))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert api.get(worn, "SelectedPreset") == "^"
    assert parts_of(api.get(worn, "CustomData")) == ["OLD"]     # as it wore it
    assert parts_of(api.items(after, "Outfits")[1]) == ["NEW"]


def test_an_outfit_is_worn_in_another_save():
    source = a_save(stored=(("X",),) + ((),) * 5)
    target = a_save(wears=("MINE",))
    after = psd_of(applied(target, outfits.copy_outfit(target, outfits.outfits_of(source)[1],
                                                       "Source", slot=None)))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert api.get(worn, "SelectedPreset") == "^" and parts_of(api.get(worn, "CustomData")) == ["X"]
    assert parts_of(api.items(after, "Outfits")[0]) == ["X"]   # the stored ones stay


def test_a_built_in_look_is_worn_as_the_game_names_it_and_not_stored():
    source = a_save(wears=(), preset="^GEK_1")
    target = a_save(wears=("MINE",))
    worn_out = outfits.outfits_of(source)[0]
    after = psd_of(applied(target, outfits.copy_outfit(target, worn_out, "Source", slot=None)))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert api.get(worn, "SelectedPreset") == "^GEK_1"
    assert parts_of(api.get(worn, "CustomData")) == []
    with pytest.raises(EditError, match="built into the game"):
        outfits.copy_outfit(target, worn_out, "Source", slot=0)


class _Presets:
    """Game data with one look built into the game (rules.look_presets, nmsdata 1.19.0)."""

    def table(self, name):
        return {"^GEK_1": {"outfit": look("GEK_BASE", "GEK_HEAD_1")}} \
            if name == "rules.look_presets" else {}


def test_a_built_in_look_is_stored_as_the_game_stores_it():
    """A built-in look can be stored in an outfit slot: the game copies the preset's look into
    the slot, named CUST_PRESETS_NAME."""
    source = a_save(wears=(), preset="^GEK_1")
    target = a_save(wears=("MINE",), stored=((),) * 6, names=[""] * 6)
    worn_out = outfits.with_preset(outfits.outfits_of(source)[0], _Presets())
    after = psd_of(applied(target, outfits.copy_outfit(target, worn_out, "Source", slot=1)))
    assert parts_of(api.items(after, "Outfits")[1]) == ["GEK_BASE", "GEK_HEAD_1"]
    assert api.items(after, "OutfitNames")[1] == outfits.PRESET_NAME
    # worn and kept: the worn entry names the preset, as the game's own
    both = psd_of(applied(target, outfits.copy_outfit(target, worn_out, "Source", slot=2,
                                                      wear=True)))
    assert api.get(api.items(both, "CharacterCustomisationData")[0], "SelectedPreset") == "^GEK_1"


def test_a_change_names_an_outfit_as_the_page_shows_it():
    """The Changes page said "copy the outfit 'CUST_PRESETS_NAME'" and "'START_04'"
    were shown: an unnamed outfit by the game's name for it, a built-in look said as one."""
    target = a_save(wears=("MINE",), stored=((),) * 6, names=[""] * 6)
    built_in = outfits.with_preset(outfits.outfits_of(a_save(wears=(), preset="^GEK_1"))[0],
                                   _Presets())
    edit = outfits.copy_outfit(target, built_in, "Source", slot=4)
    assert edit.what == "copy the built-in look GEK_1 of 'Source' into outfit 5"
    unnamed = outfits.outfits_of(a_save(names=[outfits.PRESET_NAME] + [""] * 5))[1]
    edit = outfits.copy_outfit(target, unnamed, "Source", slot=5)
    assert edit.what == "copy the outfit 'Unnamed Outfit' of 'Source' into outfit 6"


def test_an_unknown_or_fallback_built_in_look_stays_worn_only():
    assert outfits.preset_look(_Presets(), "VYKEEN_2") is None
    assert outfits.preset_look(_Presets(), "BUI_3") is None
    assert outfits.preset_look(None, "GEK_1") is None


def test_the_real_presets_are_read(tmp_path):
    from nms_savecraft import gamedata
    from .gamedata_env import GAMEDATA as real
    from .conftest import newest_build
    build = newest_build(real) if real is not None else ""
    if not build:
        pytest.skip("no unpacked game data here")
    data = gamedata.GameData(real, build)
    if not data.table("rules.look_presets"):
        pytest.skip("game data older than nmsdata 1.19.0")
    got = outfits.preset_look(data, "FOURTH_4")
    assert parts_of(got)[:2] == ["FOURTH_BASE", "FOURTH_HEAD_6"]
    assert outfits.has_look(got)


def test_what_it_wears_from_a_stored_slot_is_copied_as_that_outfit():
    source = a_save(wears=(), preset="^OUTFIT1", stored=(("X",),) + ((),) * 5)
    target = a_save(wears=("MINE",), stored=((),) * 6, names=[""] * 6)
    worn_out = outfits.outfits_of(source)[0]
    after = psd_of(applied(target, outfits.copy_outfit(target, worn_out, "Source", slot=None)))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert api.get(worn, "SelectedPreset") == "^" and parts_of(api.get(worn, "CustomData")) == ["X"]


def test_an_empty_slot_or_the_same_outfit_is_not_copied():
    source = a_save(stored=(("X",),) + ((),) * 5)
    with pytest.raises(EditError, match="empty"):
        outfits.copy_outfit(a_save(), outfits.outfits_of(source)[2], "Source", slot=0)
    with pytest.raises(EditError, match="already"):
        outfits.copy_outfit(source, outfits.outfits_of(source)[1], "Source", slot=0)


def test_a_save_keeping_its_outfits_in_another_shape_is_not_changed():
    target = a_save(stored=((),) * 5, names=[""] * 5)
    with pytest.raises(EditError, match="shape"):
        outfits.copy_outfit(target, outfits.outfits_of(a_save())[1], "Source", slot=5)


def test_an_expedition_save_gets_the_outfit_in_the_expedition_it_plays():
    target = a_save(expedition=True, stored=((),) * 6, names=[""] * 6)
    edit = outfits.copy_outfit(target, outfits.outfits_of(a_save())[1], "Source", slot=0)
    after = applied(target, edit)
    assert parts_of(api.items(psd_of(after, "ExpeditionContext"), "Outfits")[0]) == ["X"]
    assert parts_of(api.items(psd_of(after, "BaseContext"), "Outfits")[0]) == []


# --- parts the other save has not unlocked: assume not, and ask whether to unlock them in the
# target save ----------------------------------------------------------------------------------

def test_the_parts_the_other_save_has_not_unlocked_are_named(data):
    outfit = outfits.outfits_of(a_save(stored=(("B", "FREE"),) + ((),) * 5))[1]
    missing = outfits.missing_unlocks(data, outfit, a_save(), None)
    assert [(m.id, m.name, m.list) for m in missing] == [
        ("BUI_HEAD_7", "Casing of the Hunt", "KnownSpecials")]       # one gate is enough
    assert outfits.missing_unlocks(data, outfit, a_save(known=["SPEC_FISH_HAT3"]), None) == []
    account = testing.obfuscated({"UserSettingsData": {"UnlockedSpecials": ["^BUI_HEAD_7"]}})
    assert outfits.missing_unlocks(data, outfit, a_save(), account) == []     # the account's


def test_the_account_s_list_counts_only_for_a_quicksilver_special():
    """The game takes an id from the account's UnlockedSpecials
    only for a SpecialShop product (list KnownSpecials), not for one the save keeps in
    KnownProducts."""
    from types import SimpleNamespace
    records = {
        "SPECIAL": {"list": "KnownSpecials", "unlocks": [{"kind": "part", "group": "G1"}]},
        "PRODUCT": {"list": "KnownProducts", "unlocks": [{"kind": "part", "group": "G2"}]}}
    stub = SimpleNamespace(table=lambda name: records if name == "rules.unlocks" else {},
                           item=lambda rid: None)
    outfit = outfits.outfits_of(a_save(stored=(("G1", "G2"),) + ((),) * 5))[1]
    account = testing.obfuscated({"UserSettingsData": {"UnlockedSpecials": ["^SPECIAL",
                                                                            "^PRODUCT"]}})
    assert [m.id for m in outfits.missing_unlocks(stub, outfit, a_save(), account)] == ["PRODUCT"]


def test_a_copy_may_unlock_what_the_outfit_needs_in_the_same_change(data):
    source = a_save(stored=(("B",),) + ((),) * 5)
    target = a_save(stored=((),) * 6, names=[""] * 6, known=["OTHER"])
    outfit = outfits.outfits_of(source)[1]
    missing = outfits.missing_unlocks(data, outfit, target, None)
    edit = outfits.copy_outfit(target, outfit, "Source", slot=0, unlock=missing)
    after = psd_of(applied(target, edit))
    assert api.items(after, "KnownSpecials") == ["^OTHER", "^BUI_HEAD_7"]
    assert parts_of(api.items(after, "Outfits")[0]) == ["B"]
    assert "unlock" in edit.what


# --- wearing another outfit: what it wore ----------------------------------------------------

def test_what_it_wears_is_kept_in_an_empty_slot_unless_a_slot_holds_it_already():
    """Wear it now asks whether to move the current outfit to an empty slot (if there is one),
    or says there is no empty slot and it will be overwritten; when a slot already holds what
    the save wears, no copy is made."""
    assert outfits.to_keep(a_save(wears=("MINE",), stored=(("X",), (), ("Y",), (), (), ()))) \
        == ("empty", 1)
    assert outfits.to_keep(a_save(wears=("MINE",), stored=(("X",),) * 6)) == ("lost", None)
    assert outfits.to_keep(a_save(wears=("Y",), stored=(("X",), (), ("Y",), (), (), ()))) \
        == ("kept", None)                                       # outfit 3 is that look
    assert outfits.to_keep(a_save(wears=(), preset="^OUTFIT1")) == ("kept", None)
    assert outfits.to_keep(a_save(wears=(), preset="^GEK_1")) == ("kept", None)   # built in
    # the slot the copy fills does not keep it, and is not the empty one offered
    assert outfits.to_keep(a_save(wears=("Y",), stored=((), ("Y",), (), (), (), ())), besides=1) \
        == ("empty", 0)
    assert outfits.to_keep(a_save(wears=("MINE",), stored=((),) + (("X",),) * 5), besides=0) \
        == ("lost", None)


def test_wearing_another_outfit_keeps_what_it_wore_in_the_slot_given():
    source = a_save(stored=(("NEW",),) + ((),) * 5)
    target = a_save(wears=("MINE",), stored=(("X",), (), (), (), (), ()))
    edit = outfits.copy_outfit(target, outfits.outfits_of(source)[1], "Source", slot=None, keep=1)
    after = psd_of(applied(target, edit))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert parts_of(api.get(worn, "CustomData")) == ["NEW"]
    assert parts_of(api.items(after, "Outfits")[1]) == ["MINE"]
    assert "keeping what it wore in outfit 2" in edit.what
    with pytest.raises(EditError, match="not empty"):
        outfits.copy_outfit(target, outfits.outfits_of(source)[1], "Source", slot=None, keep=0)


def test_an_outfit_is_kept_in_a_slot_and_worn_in_one_change():
    """Ctrl+click picks Wear it now and another slot: kept in that slot and worn at once."""
    source = a_save(stored=(("NEW",),) + ((),) * 5)
    target = a_save(wears=("MINE",), stored=((),) * 6, names=[""] * 6)
    edit = outfits.copy_outfit(target, outfits.outfits_of(source)[1], "Source", slot=2,
                               wear=True, keep=0)
    after = psd_of(applied(target, edit))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert parts_of(api.get(worn, "CustomData")) == ["NEW"]
    assert parts_of(api.items(after, "Outfits")[2]) == ["NEW"]
    assert api.items(after, "OutfitNames")[2] == "Best"
    assert parts_of(api.items(after, "Outfits")[0]) == ["MINE"]
    assert edit.what.startswith("copy the outfit 'Best' of 'Source' into outfit 3 and wear it")


def test_wearing_the_outfit_of_the_slot_it_fills_needs_no_second_change():
    target = a_save(wears=(), preset="^OUTFIT2", stored=((), ("OLD",), (), (), (), ()))
    source = a_save(stored=(("NEW",),) + ((),) * 5)
    edit = outfits.copy_outfit(target, outfits.outfits_of(source)[1], "Source", slot=1, wear=True)
    after = psd_of(applied(target, edit))
    worn = api.items(after, "CharacterCustomisationData")[0]
    assert parts_of(api.get(worn, "CustomData")) == ["NEW"]
    assert parts_of(api.items(after, "Outfits")[1]) == ["NEW"]


# --- Clear an outfit ----------------------------------------------------------------------------

def test_clearing_an_outfit_leaves_the_slot_as_the_game_keeps_an_empty_one():
    """Every empty outfit slot of the real saves looked at (103 of them) is the same: no parts,
    colours or texture options, PaletteID "^", no bone scales, Scale 1.0, and no name."""
    root = a_save()
    edit = outfits.clear_outfit(root, 0)
    assert "Best" in edit.what and edit.ask
    after = applied(root, edit)
    stored = api.items(psd_of(after), "Outfits")
    assert api.parse_text(api.dumps(stored[0])) == api.parse_text(api.dumps_named(look()))
    assert api.items(psd_of(after), "OutfitNames")[0] == ""
    assert outfits.outfits_of(after)[1].empty
    assert stored[1:] == api.items(psd_of(root), "Outfits")[1:]           # the others stay


def test_clearing_the_slot_the_player_wears_keeps_the_look_worn():
    root = a_save(wears=(), preset="^OUTFIT1")
    after = applied(root, outfits.clear_outfit(root, 0))
    worn = outfits.outfits_of(after)[0]
    assert outfits.parts(worn.look) == ["X"] and worn.worn_slot is None


def test_an_empty_slot_has_nothing_to_clear():
    with pytest.raises(EditError, match="empty"):
        outfits.clear_outfit(a_save(), 1)


def test_clearing_in_the_expedition_it_plays():
    root = a_save(expedition=True)
    after = applied(root, outfits.clear_outfit(root, 0))
    assert outfits.outfits_of(after)[1].empty                         # the expedition's
    assert api.items(psd_of(after), "OutfitNames")[0] == "Best"          # main game untouched


def _as_orb(root, *, converted=True, end=1_000):
    """``root`` (made by a_save) with a season that starts the player as an orb, and its player
    still one."""
    from .test_corvettes import K
    api.get(root, "CommonStateData")[K("SeasonData")] = testing.obfuscated({
        "SeasonId": 99, "StartAsOrb": True, "Stages": [{"Milestones": []}],
        "HasBeenConverted": converted, "EndTimeUTC": end})
    api.get(root, "BaseContext", "PlayerStateData")[K("OrbPlayer")] = True
    return root


def test_an_outfit_copied_into_a_save_stuck_as_an_orb_says_so_first():
    """The outfit would not show; the Problems page fixes it."""
    source = a_save(stored=(("X", "Y"),) + ((),) * 5)
    stuck = _as_orb(a_save(stored=((),) * 6, names=[""] * 6))
    edit = outfits.copy_outfit(stuck, outfits.outfits_of(source)[1], "Source", slot=3)
    assert "stuck as an orb" in edit.ask and "Problems page" in edit.ask
    running = _as_orb(a_save(stored=((),) * 6, names=[""] * 6), converted=False,
                      end=4_000_000_000)
    edit = outfits.copy_outfit(running, outfits.outfits_of(source)[1], "Source", slot=3)
    assert "milestone" in edit.ask and "Problems page" not in edit.ask
    plain = outfits.copy_outfit(a_save(stored=((),) * 6, names=[""] * 6),
                                outfits.outfits_of(source)[1], "Source", slot=3)
    assert not plain.ask
