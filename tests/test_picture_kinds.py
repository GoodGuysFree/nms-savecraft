"""Pictures of the freighter, exocraft, companions and corvettes, from what their save keeps,
as the game data maps it; a corvette's says it may be inaccurate (a line in red saying
'May be inaccurate'). Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import api, testing

from nms_savecraft import pictures, saveindex

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_held import save

PSD = ("BaseContext", "PlayerStateData")
FREIGHTER = "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/CAPITALFREIGHTER_PROC.SCENE.MBIN"
NOTHING = {"DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
           "BoneScales": [], "Scale": 1.0}
PAINTED = {"DescriptorGroups": [], "PaletteID": "^", "TextureOptions": [], "BoneScales": [],
           "Scale": 1.0, "Colours": [{"Palette": {"Palette": "Paint", "ColourAlt": "Primary",
                                                  "Index": -1}, "Colour": [1.0, 0.0, 0.0, 1.0]}]}


def _root(base_seed=(False, "0x0")):
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    looks = [{"SelectedPreset": "^", "CustomData": dict(NOTHING)} for _ in range(23)]
    looks[15] = {"SelectedPreset": "^", "CustomData": dict(PAINTED)}           # the freighter
    looks[1] = {"SelectedPreset": "^DEFAULT_VEHICLE", "CustomData": dict(NOTHING)}  # Roamer
    psd["CharacterCustomisationData"] = looks
    psd["Pets"] = [{"CreatureID": "^FLYINGLIZARD", "CreatureSeed": [True, "0x7"],
                    "ColourBaseSeed": list(base_seed), "Descriptors": ["^_BODY_A", "^_HEAD_B"]}]
    psd["PersistentPlayerBases"] = [
        {"BaseType": {"PersistentBaseTypes": "PlayerShipBase"}, "UserData": 1, "Objects": [
            {"Timestamp": 5, "ObjectID": "^B_COK_A", "UserData": 0, "Position": [0.0, 0.0, 0.0],
             "Up": [0.0, 1.0, 0.0], "At": [0.0, 0.0, 1.0]}]},
        {"BaseType": {"PersistentBaseTypes": "PlayerShipBase"}, "UserData": 9, "Objects": []}]
    return root


def _asset(kind, index, *where, model="", facts=None):
    return SimpleNamespace(kind=kind, context="base", index=index, where=PSD + where,
                           model=model, facts=facts or {})


ASSETS = [_asset("freighter", None, "CurrentFreighter"),
          _asset("exocraft", 0, "VehicleOwnership", 0),
          _asset("exocraft", 4, "VehicleOwnership", 4),             # the cut Hovercraft
          _asset("companion", 0, "Pets", 0, model="FLYINGLIZARD"),
          _asset("corvette", 1, "ShipOwnership", 1),
          _asset("corvette", 2, "ShipOwnership", 2)]                # no base of its own


def test_a_save_s_facts_keep_what_each_new_kind_s_picture_needs():
    root = testing.obfuscated(_root())
    looks = saveindex.looks_of(root, ASSETS)
    assert set(looks) == {"base|freighter|None", "base|exocraft|0", "base|companion|0",
                          "base|corvette|1"}
    entry = looks["base|freighter|None"]["entry"]
    assert api.items(api.get(entry, "CustomData"), "Colours")       # its place 15, as kept
    assert api.get(looks["base|exocraft|0"]["entry"], "SelectedPreset") == "^DEFAULT_VEHICLE"
    assert looks["base|companion|0"] == {"seed": "0x0000000000000007",
                                         "table": "0x0000000000000007",
                                         "ids": ["^_BODY_A", "^_HEAD_B"]}
    (part,) = looks["base|corvette|1"]["objects"]
    assert part == {"ObjectID": "^B_COK_A", "Position": [0.0, 0.0, 0.0], "Up": [0.0, 1.0, 0.0],
                    "At": [0.0, 0.0, 1.0], "UserData": 0}           # no Timestamp


def test_a_companion_s_colours_follow_its_colour_seed_when_it_has_one():
    looks = saveindex.looks_of(testing.obfuscated(_root(base_seed=(True, "0x99"))), ASSETS)
    assert looks["base|companion|0"]["table"] == "0x0000000000000099"


def test_each_kind_is_drawn_from_its_own_scene(monkeypatch):
    asked = []
    monkeypatch.setattr(pictures, "picture",
                        lambda data, scene, seed, **k: asked.append((scene, seed, k)) or b"png")
    monkeypatch.setattr(pictures, "corvette_picture",
                        lambda data, objects: asked.append(("corvette", objects)) or b"png")
    monkeypatch.setattr(pictures, "_pets", lambda data: {"FLYINGLIZARD": "CREATURE.SCENE.MBIN"})
    entry = {"SelectedPreset": "^"}
    freighter = _asset("freighter", None, "CurrentFreighter", model=FREIGHTER,
                       facts={"seed": "0x10", "home_seed": "0x20"})
    assert pictures.of_asset(None, freighter, {"entry": entry})
    assert asked[-1] == (FREIGHTER, 0x10, {"entry": entry, "place": 15, "table_seed": 0x20})
    assert pictures.of_asset(None, _asset("exocraft", 6, "VehicleOwnership", 6), {})
    assert asked[-1] == ("MODELS/COMMON/VEHICLES/MECH_SUIT/MECH_SUIT.SCENE.MBIN", None,
                         {"entry": {}, "place": 14})
    assert pictures.of_asset(None, _asset("exocraft", 4, "VehicleOwnership", 4), {}) is None
    pet = _asset("companion", 0, "Pets", 0, model="FLYINGLIZARD")
    assert pictures.of_asset(None, pet, {"seed": "0x7", "table": "0x99", "ids": ["^_BODY_A"]})
    assert asked[-1] == ("CREATURE.SCENE.MBIN", 7, {"ids": ["^_BODY_A"], "table_seed": 0x99})
    assert pictures.of_asset(None, _asset("companion", 1, "Pets", 1, model="NOPE"),
                             {"seed": "0x7"}) is None
    objects = [{"ObjectID": "^B_COK_A"}]
    assert pictures.of_asset(None, _asset("corvette", 1, "ShipOwnership", 1),
                             {"objects": objects})
    assert asked[-1] == ("corvette", objects)


def test_a_corvette_s_picture_says_it_may_be_inaccurate(app, monkeypatch):
    import dataclasses

    from tkinter import ttk

    from nms_savecraft.gui import pages_assets
    from nms_savecraft.pictures import compose
    png = compose.png_bytes(bytearray(b"\x00\x80\xff\xff" * 64), 8, 8)
    monkeypatch.setattr(pages_assets.pictures, "of_asset", lambda data, asset, look=None: png)
    page = app.show("assets")
    app.update()
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")

    def notes(c):
        page.card(c, page.detail)
        return [w for w in page.detail.winfo_children()
                if isinstance(w, ttk.Label) and w.cget("text") == "May be inaccurate"]
    assert notes(ship) == []
    for kind in ("corvette", "companion"):          # companions too
        other = dataclasses.replace(ship, asset=dataclasses.replace(ship.asset, kind=kind))
        (note,) = notes(other)
        assert str(note.cget("foreground")) == app.p["danger"]
        # pointed at, it says why (a Mac tester could not find out)
        from nms_savecraft.gui import itemactions
        assert itemactions.tip_of(note) == pages_assets.INACCURATE_WHY


def test_several_rows_selected_clear_the_card(app):
    """Two ships selected with Ctrl+click on Assets (or elsewhere) clear the asset card."""
    from tkinter import ttk
    page = app.show("assets")
    app.update()
    ships = [i for i in page.tree.get_children() if page.rows.get(i) is not None
             and page.rows[i].asset.kind == "ship"][:2]
    page.tree.selection_set(ships[:1])
    app.update()
    assert any(isinstance(w, ttk.Button) for w in page.detail.winfo_children())
    page.tree.selection_set(ships)
    app.update()
    words = [w.cget("text") for w in page.detail.winfo_children() if isinstance(w, ttk.Label)]
    assert words == ["2 selected"]
    assert not any(isinstance(w, ttk.Button) for w in page.detail.winfo_children())


def test_the_set_s_own_exocraft_and_freighter_places_are_used(monkeypatch):
    """index.json says each exocraft's model and place and the freighter's
    place; one that differs from the place the save's facts were read at draws nothing."""
    index = {"exocraft": {"6": {"scene": "MODELS/X/MECH.SCENE.MBIN", "place": 14},
                          "0": {"scene": "MODELS/X/BUGGY.SCENE.MBIN", "place": 99}},
             "freighter_place": 15}
    monkeypatch.setattr(pictures, "_set", lambda data: (SimpleNamespace(index=index), {}))
    asked = []
    monkeypatch.setattr(pictures, "picture",
                        lambda data, scene, seed, **k: asked.append((scene, k)) or b"png")
    assert pictures.of_asset(None, _asset("exocraft", 6, "VehicleOwnership", 6), {})
    assert asked[-1] == ("MODELS/X/MECH.SCENE.MBIN", {"entry": {}, "place": 14})
    assert pictures.of_asset(None, _asset("exocraft", 0, "VehicleOwnership", 0), {}) is None
    assert pictures.of_asset(None, _asset("exocraft", 1, "VehicleOwnership", 1), {}) is None
    index["freighter_place"] = 16
    freighter = _asset("freighter", None, "CurrentFreighter", model=FREIGHTER,
                       facts={"seed": "0x10", "home_seed": "0x20"})
    assert pictures.of_asset(None, freighter, {}) is None


# --- frigates and squadron pilots ---------------------------------------------------------

FRIGATES = {"Combat": {"scene": "MODELS/F/COMBATFRIGATELOD0.SCENE.MBIN", "model": "x"},
            "DeepSpaceCommon": {"scene": "MODELS/F/LIVINGFRIGATE.SCENE.MBIN", "model": "y"}}
PILOT = "MODELS/COMMON/PLAYER/PLAYERCHARACTER/NPCGEK.SCENE.MBIN"


def test_a_frigate_s_and_a_pilot_s_seeds_are_kept_for_their_pictures():
    root = _root()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["FleetFrigates"] = [{"FrigateClass": {"FrigateClass": "DeepSpaceCommon"},
                             "ResourceSeed": [True, "0xABC"], "HomeSystemSeed": [True, "0x1"]}]
    psd["SquadronPilots"] = [{"NPCResource": {"Filename": PILOT, "Seed": [True, "0x55"]},
                              "ShipResource": {"Filename": "SHIP", "Seed": [True, "0x2"]}},
                             {"NPCResource": {"Filename": "", "Seed": [False, "0x0"]}}]
    looks = saveindex.looks_of(testing.obfuscated(root),
                               [_asset("frigate", 0, "FleetFrigates", 0, model="DeepSpaceCommon"),
                                _asset("pilot", 0, "SquadronPilots", 0, facts={"npc": PILOT})])
    assert looks["base|frigate|0"] == {"seed": "0x0000000000000ABC"}
    assert looks["base|pilot|0"] == {"seed": "0x0000000000000055"}


def test_a_frigate_is_drawn_by_its_class_and_a_pilot_by_its_body(monkeypatch):
    """A frigate's model comes from its class (the save names none), its shape from
    ResourceSeed (a living one has many); a pilot is its NPCResource with its seed."""
    monkeypatch.setattr(pictures, "_set", lambda data: (SimpleNamespace(
        index={"frigates": FRIGATES}), {}))
    asked = []
    monkeypatch.setattr(pictures, "picture",
                        lambda data, scene, seed, **k: asked.append((scene, seed)) or b"png")
    living = _asset("frigate", 0, "FleetFrigates", 0, model="DeepSpaceCommon")
    assert pictures.of_asset(None, living, {"seed": "0xABC"})
    assert asked[-1] == ("MODELS/F/LIVINGFRIGATE.SCENE.MBIN", 0xABC)
    assert pictures.of_asset(None, _asset("frigate", 1, "FleetFrigates", 1, model="Swarm"),
                             {"seed": "0x1"}) is None          # no hull drawn for it
    assert pictures.of_asset(None, _asset("frigate", 2, "FleetFrigates", 2, model="Combat"),
                             {}) is None                       # no seed kept: none
    pilot = _asset("pilot", 0, "SquadronPilots", 0, facts={"npc": PILOT})
    assert pictures.of_asset(None, pilot, {"seed": "0x55"})
    assert asked[-1] == (PILOT, 0x55)
    assert pictures.of_asset(None, _asset("pilot", 1, "SquadronPilots", 1, facts={"npc": ""}),
                             {"seed": "0x55"}) is None


def test_frigate_and_pilot_pictures_say_they_may_be_inaccurate():
    """Neither is compared with the game yet (a pilot's colours look
    stronger)."""
    from nms_savecraft.gui import pages_assets
    assert {"frigate", "pilot"} <= pages_assets.INACCURATE
