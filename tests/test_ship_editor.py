"""The ship editor's edit (picture, changeable stats, seed, colours, Use old colours): a new
seed keeps the
ship authenticated (its look entry untouched), Use old colours is the slot's flag alone, colours
on a seed-built ship are a Colours-only entry from its seed's own colours, a Fabricator-built
ship keeps its parts, base stats go into all three inventories and one outside the game's range
is warned about, never refused. Made-up saves and game data in temp folders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, pictures, shipeditor
from nms_savecraft.edits import EditError
from nms_savecraft.pictures import colour as nc
from nms_savecraft.pictures import compose

from .test_pictures import _picture_set

FIGHTER = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
HAULER = "MODELS/COMMON/SPACECRAFT/DROPSHIPS/DROPSHIP_PROC.SCENE.MBIN"
CORVETTE = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"
PSD = ("BaseContext", "PlayerStateData")
#: The game's S-class Fighter rows (its base stat ranges).
S_FIGHTER = [("SHIP_DAMAGE", 70.0, 90.0), ("SHIP_SHIELD", 24.0, 38.0),
             ("SHIP_HYPERDRIVE", 0.0, 0.0), ("SHIP_AGILE", 35.0, 45.0)]
#: The game's A-class Fighter rows.
A_FIGHTER = [("SHIP_DAMAGE", 50.0, 75.0), ("SHIP_SHIELD", 24.0, 30.0),
             ("SHIP_HYPERDRIVE", 0.0, 0.0), ("SHIP_AGILE", 20.0, 30.0)]
STATS = [("SHIP_DAMAGE", 80.5), ("SHIP_SHIELD", 30.0), ("SHIP_HYPERDRIVE", 0.0),
         ("SHIP_AGILE", 40.0)]


def _rows(rows):
    return {"BaseStats": [{"BaseStatID": sid, "Min": lo, "Max": hi} for sid, lo, hi in rows]}


#: The customisation palettes a Fabricator-built ship's colours snap to: SHIP holds no black,
#: SHIP_METALLIC holds pure green.
PALETTES = {
    "SHIP": {"n": 5, "c": [[i / 63.0, 0.5, 1.0 - i / 63.0, 1.0] for i in range(64)]},
    "SHIP_METALLIC": {"n": 5, "c": [[0.0, 1.0, 0.0, 1.0], [0.5, 0.5, 0.5, 1.0]]
                      + [[1.0, 1.0, 1.0, 1.0]] * 62},
}


def add_palettes(folder: Path, palettes=PALETTES) -> None:
    """The picture set's customisation data: its palettes."""
    (folder / "custom.json").write_text(json.dumps({"palettes": palettes}), encoding="utf-8")


def game_data(root: Path, palettes=PALETTES) -> gamedata.GameData:
    """Game data with the Fighter's S-class stat ranges, the ship types and a picture set."""
    tables = {
        "rules.inventory": {"ShipBaseStatsData": {"game": {
            "Fighter": {"BaseStatsPerClass": {"S": _rows(S_FIGHTER),
                                              "A": _rows(A_FIGHTER)}}}}},
        "assets.ships": {FIGHTER: {"ship_class": "Fighter"}, HAULER: {"ship_class": "Dropship"},
                         CORVETTE: {"ship_class": "Corvette"}},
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
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    _picture_set(root / "pictures" / "200")
    add_palettes(root / "pictures" / "200", palettes)
    pictures.forget()
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    made = game_data(tmp_path / "nmsdata")
    yield made
    pictures.forget()


def inventory(values=STATS, cls="S", marker=None):
    rows = [{"BaseStatID": f"^{sid}", "Value": v} for sid, v in values]
    if marker:
        rows.append({"BaseStatID": f"^{marker}", "Value": 1.0})
    return {"Slots": [], "ValidSlotIndices": [], "Class": {"InventoryClass": cls},
            "BaseStatValues": rows, "SpecialSlots": [], "Width": 10, "Height": 6}


def ship(name="Swift", model=FIGHTER, seed=0x51, values=STATS, marker=None):
    return {"Name": name, "Resource": {"Filename": model, "Seed": [True, f"0x{seed:016X}"]},
            "Inventory": inventory(values, marker=marker),
            "Inventory_Cargo": inventory(values, marker=marker),
            "Inventory_TechOnly": inventory(values, marker=marker)}


def empty_ship():
    return {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
            "Inventory": {"Slots": [], "ValidSlotIndices": [], "Width": 4, "Height": 1}}


def look(groups=(), palette="^", colours=(), texture=()):
    return {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": list(groups), "PaletteID": palette,
        "Colours": [{"Palette": {"Palette": p, "ColourAlt": a, "Index": -1}, "Colour": list(c)}
                    for p, a, c in colours],
        "TextureOptions": [{"TextureOptionGroupName": g, "TextureOptionName": o}
                           for g, o in texture],
        "BoneScales": [], "Scale": 1.0}}


def plain_save(ships, looks=None, flags=None, expedition=False, name="Run"):
    """A save with readable field names (as testing.write_steam_save takes one)."""
    looks = looks if looks is not None else {}
    psd = {"ShipOwnership": ships + [empty_ship() for _ in range(12 - len(ships))],
           "PrimaryShip": 0, "ShipUsesLegacyColours": flags or [False] * 12,
           "CharacterCustomisationData": [looks.get(i, look()) for i in range(23)],
           "PersistentPlayerBases": []}
    outer = "ExpeditionContext" if expedition else "BaseContext"
    return {"CommonStateData": {"SaveName": name}, outer: {"PlayerStateData": psd}}


def save(ships, looks=None, flags=None, expedition=False):
    """As a save holds it: its field names hashed."""
    return testing.obfuscated(plain_save(ships, looks, flags, expedition))


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def node(root, *path):
    out = root
    for step in path:
        out = api.get(out, step) if isinstance(step, str) else out[step]
    return out


def custom(root, slot, psd=PSD):
    return node(root, *psd, "CharacterCustomisationData", slot + 3 if slot < 6 else slot + 11,
                "CustomData")


def stats_of(root, slot, field="Inventory", psd=PSD):
    return [(str(api.get(r, "BaseStatID")).lstrip("^"), api.get(r, "Value"))
            for r in api.items(node(root, *psd, "ShipOwnership", slot, field), "BaseStatValues")]


def wanted(ship, **kw):
    kw.setdefault("seed", ship.seed)
    kw.setdefault("legacy", ship.legacy)
    return shipeditor.Wanted(**kw)


# --- what it reads ----------------------------------------------------------------------------

def test_it_reads_the_ship_s_seed_flag_look_and_stats_with_the_game_s_ranges(data):
    root = save([ship(seed=0xABC)], flags=[True] + [False] * 11)
    s = shipeditor.read(root, "base", 0, data)
    assert (s.model, s.name, s.cls, s.kind_type, s.seed) == (FIGHTER, "Swift", "S", "Fighter",
                                                            0xABC)
    assert s.legacy and s.look == 3 and not s.built and not s.coloured and not s.corvette
    assert [(x.sid, x.words, x.value, x.low, x.high) for x in s.stats] == [
        ("SHIP_DAMAGE", "Base damage", 80.5, 70.0, 90.0),
        ("SHIP_SHIELD", "Base shield", 30.0, 24.0, 38.0),
        ("SHIP_HYPERDRIVE", "Base hyperdrive", 0.0, 0.0, 0.0),
        ("SHIP_AGILE", "Base maneuverability", 40.0, 35.0, 45.0)]
    assert s.stats[0].range_words("S") == "S class: 70 to 90"
    assert s.stats[2].range_words("S") == "S class: 0"


def test_an_empty_slot_is_not_read():
    with pytest.raises(EditError, match="empty"):
        shipeditor.read(save([ship()]), "base", 4)


def test_a_living_ship_s_marker_is_never_offered_as_a_stat(data):
    root = save([ship(marker="ALIEN_SHIP")])
    assert "ALIEN_SHIP" not in [x.sid for x in shipeditor.read(root, "base", 0, data).stats]


# --- the seed ---------------------------------------------------------------------------------

def test_a_new_seed_keeps_its_look_entry_class_and_stats_and_so_its_authentication(data):
    """The seed is the look; authentication is lost only through
    DescriptorGroups, which a seed change never touches."""
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, seed=0x1234567890ABCDEF), data=data)
    after = applied(root, edit)
    assert node(after, *PSD, "ShipOwnership", 0, "Resource", "Seed") == [True,
                                                                          "0x1234567890ABCDEF"]
    assert node(after, *PSD, "CharacterCustomisationData") == node(
        root, *PSD, "CharacterCustomisationData")
    assert api.items(custom(after, 0), "DescriptorGroups") == []
    for field in shipeditor.STAT_FIELDS:
        assert stats_of(after, 0, field) == stats_of(root, 0, field)
        assert node(after, *PSD, "ShipOwnership", 0, field, "Class") == node(
            root, *PSD, "ShipOwnership", 0, field, "Class")
    assert node(after, *PSD, "ShipOwnership", 0, "Name") == "Swift"
    assert edit.what == "edit ship 'Swift': a new seed" and not edit.ask


def _names_by_seed(monkeypatch):
    """The game's made-up ship names, by seed (the test game data has no name tables)."""
    from nms_savecraft import present
    monkeypatch.setattr(present, "generated_name", lambda copy, data: (
        f"Wing {copy.asset.facts['seed'][-4:]} ({copy.asset.model.rsplit('/', 1)[-1]})"
        if copy.asset.kind == "ship" else ""))


def test_an_unnamed_ship_stores_no_name_and_shows_the_one_its_new_seed_carries(data,
                                                                               monkeypatch):
    """A renamed ship shows its stored name; otherwise the name the new seed would carry."""
    _names_by_seed(monkeypatch)
    root = save([ship(name="")])
    s = shipeditor.read(root, "base", 0, data)
    assert shipeditor.seed_name(s, 0x77, data) == "Wing 0077 (FIGHTER_PROC.SCENE.MBIN)"
    edit = shipeditor.edit(root, s, wanted(s, seed=0x77), name="Wing 0051", data=data)
    after = applied(root, edit)
    assert node(after, *PSD, "ShipOwnership", 0, "Name") == ""
    assert len(edit.changes) == 1
    assert edit.what == ("edit ship 'Wing 0051': a new seed (named 'Wing 0077 "
                         "(FIGHTER_PROC.SCENE.MBIN)')")


def test_a_renamed_ship_keeps_its_stored_name_when_its_seed_changes(data, monkeypatch):
    _names_by_seed(monkeypatch)
    root = save([ship(name="Swift")])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, seed=0x77), name="Swift", data=data)
    assert node(applied(root, edit), *PSD, "ShipOwnership", 0, "Name") == "Swift"
    assert edit.what == "edit ship 'Swift': a new seed"


def test_a_seed_is_typed_in_hex():
    assert shipeditor.parse_seed("0x00000000000000FF") == 0xFF
    assert shipeditor.parse_seed(" abc ") == 0xABC
    for bad in ("", "0x", "xyz", "1" * 17):
        with pytest.raises(ValueError):
            shipeditor.parse_seed(bad)
    assert shipeditor.seed_text(0xFF) == "0x00000000000000FF"


# --- Use old colours ----------------------------------------------------------------------------

def test_use_old_colours_is_the_slot_s_flag_alone(data):
    root = save([ship(), ship("Two", seed=0x52)])
    s = shipeditor.read(root, "base", 1, data)
    edit = shipeditor.edit(root, s, wanted(s, legacy=True), data=data)
    assert len(edit.changes) == 1
    after = applied(root, edit)
    assert node(after, *PSD, "ShipUsesLegacyColours") == [False, True] + [False] * 10
    assert edit.what == "edit ship 'Two': its old colours"


def test_use_old_colours_is_offered_only_where_it_does_something(data):
    seeded = shipeditor.read(save([ship()]), "base", 0, data)
    assert shipeditor.why_no_legacy(seeded) == ""
    assert shipeditor.why_no_legacy(seeded, wanted(seeded, colours={("Paint", "Primary"):
                                                                    (1, 0, 0, 1)}))
    built = shipeditor.read(save([ship()], {3: look(["^FIGHT_COCKA"], colours=[
        ("Paint", "Primary", (0.5, 0.5, 0.5, 1.0))])}), "base", 0, data)
    assert "Fabricator" in shipeditor.why_no_legacy(built)
    coloured = shipeditor.read(save([ship()], {3: look(colours=[
        ("Paint", "Primary", (0.5, 0.5, 0.5, 1.0))])}), "base", 0, data)
    assert shipeditor.why_no_legacy(coloured)
    assert shipeditor.why_no_legacy(coloured, wanted(coloured, seed_colours=True)) == ""


# --- colours ------------------------------------------------------------------------------------

def test_colours_on_a_seed_ship_are_its_seed_s_own_with_the_chosen_one_changed(data):
    """DescriptorGroups stay empty (authenticated), the seed's 330 colours with
    the one chosen changed, PaletteID ^NULL keeps them exact."""
    root = save([ship(seed=0x99)])
    s = shipeditor.read(root, "base", 0, data)
    red = (1.0, 0.0, 0.0, 1.0)
    edit = shipeditor.edit(root, s, wanted(s, colours={("Paint", "Alternative1"): red}), data=data)
    after = applied(root, edit)
    made = custom(after, 0)
    assert api.items(made, "DescriptorGroups") == [] and api.get(made, "PaletteID") == "^NULL"
    assert api.items(made, "TextureOptions") == []
    entries = [shipeditor._colour_of(e) for e in api.items(made, "Colours")]
    assert len(entries) == 66 * 5
    own = shipeditor.seed_colours(data, 0x99, False)
    for palette, alt, rgba in entries:
        i, k = nc.PALETTE_NAMES.index(palette), shipeditor.ALTS.index(alt)
        want = red if (palette, alt) == ("Paint", "Alternative1") else own[i][k]
        assert rgba == pytest.approx(want), (palette, alt)
    # the shape of an entry the save holds: Index -1 kept
    assert api.get(api.items(made, "Colours")[0], "Palette", "Index") == -1
    assert node(after, *PSD, "ShipOwnership", 0, "Resource") == node(
        root, *PSD, "ShipOwnership", 0, "Resource")
    assert edit.what == "edit ship 'Swift': new colours"


def test_colours_start_from_the_old_colour_set_when_it_is_ticked(data):
    root = save([ship(seed=0x99)], flags=[True] + [False] * 11)
    s = shipeditor.read(root, "base", 0, data)
    made = shipeditor.custom_of(s, wanted(s, colours={("Paint", "Primary"): (0, 0, 1, 1)}), data)
    legacy = shipeditor.seed_colours(data, 0x99, True)
    rock = next(c for c in made["Colours"] if c["Palette"] == {"Palette": "Rock",
                                                              "ColourAlt": "Primary"})
    assert tuple(rock["Colour"]) == pytest.approx(legacy[4][0])


def test_a_fabricator_built_ship_keeps_its_parts_and_palette_only_its_colour_changes(data):
    """Never empty a Fabricator ship's groups; its Primary goes into the
    slot the Fabricator writes it to (Fighter, COATING: Undercoat Alternative1)."""
    grey, white = (0.5, 0.5, 0.5, 1.0), (1.0, 1.0, 1.0, 1.0)
    entry = look(["^FIGHT_COCKA", "^FIGHT_WINGG"], "^SHIP_METALLIC",
                 [("Undercoat", "Alternative1", grey), ("Paint", "Primary", white)],
                 [("^SHIP_FIGHT", "^COATING")])
    root = save([ship()], {3: entry})
    s = shipeditor.read(root, "base", 0, data)
    assert s.built and [w for w, *_ in shipeditor.fabricator_slots(s)] == [
        "Primary", "Secondary", "Accent"]
    slots = shipeditor.colour_slots(s, wanted(s), data)
    assert [(w, p, a) for w, p, a, _c in slots] == [
        ("Primary", "Undercoat", "Alternative1"), ("Secondary", "Paint", "Primary"),
        ("Accent", "Paint", "Alternative3")]
    green = (0.0, 1.0, 0.0, 1.0)
    after = applied(root, shipeditor.edit(root, s, wanted(s, colours={
        ("Undercoat", "Alternative1"): green}), data=data))
    made = custom(after, 0)
    assert api.items(made, "DescriptorGroups") == ["^FIGHT_COCKA", "^FIGHT_WINGG"]
    assert api.get(made, "PaletteID") == "^SHIP_METALLIC"
    assert api.items(made, "TextureOptions") == api.items(custom(root, 0), "TextureOptions")
    assert [shipeditor._colour_of(e) for e in api.items(made, "Colours")] == [
        ("Undercoat", "Alternative1", green), ("Paint", "Primary", white)]


def test_a_colour_chosen_changes_that_slot_only_the_others_kept_as_they_are(data):
    """An entry it holds twice (the later one counts) and one it cannot read stay as they were."""
    a, b, c = (0.1, 0.2, 0.3, 1.0), (0.4, 0.5, 0.6, 1.0), (0.7, 0.8, 0.9, 1.0)
    entry = look(palette="^NULL", colours=[("Paint", "Primary", a), ("Undercoat", "Primary", b),
                                           ("Paint", "Primary", c)])
    entry["CustomData"]["Colours"].append({"Palette": {"Palette": "Paint"}, "Colour": "odd"})
    root = save([ship()], {3: entry})
    s = shipeditor.read(root, "base", 0, data)
    red = (1.0, 0.0, 0.0, 1.0)
    after = applied(root, shipeditor.edit(root, s, wanted(s, colours={
        ("Undercoat", "Primary"): red}), data=data))
    held, made = api.items(custom(root, 0), "Colours"), api.items(custom(after, 0), "Colours")
    assert len(made) == 4
    assert [made[0], made[2], made[3]] == [held[0], held[2], held[3]]
    assert shipeditor._colour_of(made[1]) == ("Undercoat", "Primary", red)


def test_back_to_the_seed_s_own_colours_empties_its_look_entry(data):
    root = save([ship(), ship("Two", seed=0x52)], {4: look(palette="^NULL", colours=[
        ("Paint", "Primary", (0.1, 0.1, 0.1, 1.0))])})
    s = shipeditor.read(root, "base", 1, data)
    assert s.resettable and s.coloured
    edit = shipeditor.edit(root, s, wanted(s, seed_colours=True), data=data)
    after = applied(root, edit)
    assert node(after, *PSD, "CharacterCustomisationData", 4) == node(
        root, *PSD, "CharacterCustomisationData", 3)        # a slot never customised
    assert edit.what == "edit ship 'Two': its seed's own colours"


def test_back_to_the_seed_s_own_then_a_colour_chosen_starts_from_the_seed(data):
    """Its old colours and texture option are left behind: the seed's own with the one chosen."""
    old = (0.1, 0.1, 0.1, 1.0)
    root = save([ship(seed=0x99)], {3: look(palette="^PLAYER", colours=[
        ("Paint", "Primary", old), ("Undercoat", "Primary", old)],
        texture=[("^SHIP_FIGHT", "^STEALTH")])})
    s = shipeditor.read(root, "base", 0, data)
    blue = (0.0, 0.0, 1.0, 1.0)
    after = applied(root, shipeditor.edit(root, s, wanted(
        s, seed_colours=True, colours={("Paint", "Primary"): blue}), data=data))
    made = custom(after, 0)
    entries = {(p, a): c for p, a, c in (shipeditor._colour_of(e)
                                         for e in api.items(made, "Colours"))}
    own = shipeditor.seed_colours(data, 0x99, False)
    assert len(entries) == 330 and entries[("Paint", "Primary")] == pytest.approx(blue)
    assert entries[("Undercoat", "Primary")] == pytest.approx(own[20][0])
    assert api.items(made, "TextureOptions") == [] and api.get(made, "PaletteID") == "^NULL"
    assert api.items(made, "DescriptorGroups") == []


def test_the_colours_offered_on_a_seed_ship_are_the_slots_its_look_reads(data, monkeypatch):
    """The colour task's picks (the picture's port of it): each palette slot once, Alternative4
    read as colour 3, slots it does not read left out."""
    picks = [{"palette": 10, "alt": 0, "on": True}, {"palette": 20, "alt": 1, "on": True},
             {"palette": 10, "alt": 0, "on": True}, {"palette": 10, "alt": 4, "on": True},
             {"palette": 9, "alt": 2, "on": False}, {"palette": 4, "alt": 6, "on": True}]
    monkeypatch.setattr(compose.PictureSet, "colours",
                        lambda self, *a, **k: {"table": [], "groups": [], "picks": picks})
    root = save([ship(seed=0x99)])
    s = shipeditor.read(root, "base", 0, data)
    slots = shipeditor.colour_slots(s, wanted(s), data)
    own = shipeditor.seed_colours(data, 0x99, False)
    assert [(w, p, a) for w, p, a, _c in slots] == [
        ("Paint 1", "Paint", "Primary"), ("Undercoat 1", "Undercoat", "Alternative1"),
        ("Paint 2", "Paint", "Alternative3")]
    assert slots[0][3] == pytest.approx(own[10][0])
    chosen = shipeditor.colour_slots(s, wanted(s, colours={("Paint", "Primary"): (1, 0, 0, 1)}),
                                     data)
    assert chosen[0][3] == pytest.approx((1.0, 0.0, 0.0, 1.0))


def test_no_colours_without_the_game_data_s_pictures_or_for_a_corvette(tmp_path, data):
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    assert "pictures" in shipeditor.why_no_colours(s, None)
    assert shipeditor.colour_slots(s, wanted(s), None) == []
    corvette = shipeditor.read(save([ship(model=CORVETTE)]), "base", 0, data)
    assert corvette.corvette and shipeditor.why_no_colours(corvette, data) == shipeditor.CORVETTE


def test_the_picture_follows_the_seed_and_the_colours(data):
    root = save([ship(seed=0x1)])
    s = shipeditor.read(root, "base", 0, data)
    one = shipeditor.picture(s, wanted(s), data)
    assert one is not None and one.startswith(b"\x89PNG")
    assert shipeditor.picture(s, wanted(s), data) == pictures.picture(data, FIGHTER, 0x1)
    assert any(shipeditor.picture(s, wanted(s, seed=n), data) != one for n in range(2, 40))


# --- stats --------------------------------------------------------------------------------------

def test_stats_go_into_all_three_inventories_and_one_in_range_asks_nothing(data):
    root = save([ship(marker="ROBOT_SHIP")])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 85.0, "SHIP_SHIELD": 30.0}),
                           data=data)
    assert not edit.ask
    after = applied(root, edit)
    for field in shipeditor.STAT_FIELDS:
        assert stats_of(after, 0, field) == [("SHIP_DAMAGE", 85.0), ("SHIP_SHIELD", 30.0),
                                             ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 40.0),
                                             ("ROBOT_SHIP", 1.0)]
    assert edit.what == "edit ship 'Swift': base damage 85"
    assert len(edit.changes) == 3                   # the shield was not changed


def test_a_stat_outside_the_game_s_range_is_written_with_a_warning(data):
    """Any value, with a warning."""
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 999.0,
                                                     "SHIP_HYPERDRIVE": 5.0}), data=data)
    # the action first ("Put it in?" was confusing)
    assert edit.ask.startswith("Set these base stats? Base damage 999 is outside 70 to 90; "
                               "Base hyperdrive 5 is not 0: the ranges the game rolls for an "
                               "S-class Fighter.")
    assert edit.ask.endswith("The game keeps a value above it.")
    assert "Put it in?" not in edit.ask
    s2 = shipeditor.read(root, "base", 0, data)
    assert shipeditor.action(s2, wanted(s2, stats={"SHIP_DAMAGE": 999.0}), data) ==         "Set these stats"
    assert stats_of(applied(root, edit), 0, "Inventory_Cargo")[0] == ("SHIP_DAMAGE", 999.0)
    assert shipeditor.outside(s, {"SHIP_DAMAGE": 90.0}) == []
    assert shipeditor.outside(s, {"SHIP_DAMAGE": 69.0}) == ["Base damage 69 is outside 70 to 90"]


def test_a_stat_with_no_range_known_is_never_warned_about():
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, None)
    assert shipeditor.outside(s, {"SHIP_DAMAGE": 5000.0}) == []


# --- refusals and finding the ship ----------------------------------------------------------------

def test_nothing_chosen_changes_nothing(data):
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    assert not shipeditor.changed(s, wanted(s))
    assert shipeditor.changed(s, wanted(s, stats={"SHIP_DAMAGE": 81.0}))
    assert not shipeditor.changed(s, wanted(s, stats={"SHIP_DAMAGE": 80.5}))
    with pytest.raises(EditError, match="Nothing"):
        shipeditor.edit(root, s, wanted(s), data=data)


def test_a_ship_changed_since_it_was_read_is_refused(data):
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    other = save([ship(seed=0x52)])
    with pytest.raises(EditError, match="no longer holds"):
        shipeditor.edit(other, s, wanted(s, legacy=True), data=data)


def test_a_corvette_is_refused(data):
    root = save([ship(model=CORVETTE, seed=1_760_000_000)])
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="corvette"):
        shipeditor.edit(root, s, wanted(s, legacy=True), data=data)


def test_the_ship_is_found_exactly_never_another_of_its_model(data):
    """Procedural ships share their scene files; a ship listed before its seed
    changed is refused, never taken for the one in its slot now."""
    root = save([ship(), ship("Two", seed=0x52)])
    two = next(a for a in api.assets_of(root) if a.kind == "ship" and a.index == 1)
    assert shipeditor.slot_of(root, two) == 1
    s = shipeditor.read(root, "base", 1, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, seed=0x99), data=data))
    with pytest.raises(EditError, match="moved since the list was read; the list is read again"):
        shipeditor.slot_of(after, two)
    moved = save([ship("Two", seed=0x52)])          # the same ship in another slot: found there
    assert shipeditor.slot_of(moved, two) == 0


def test_a_ship_of_an_expedition_only_save_is_edited_in_its_own_game(data):
    root = save([ship()], expedition=True)
    s = shipeditor.read(root, "expedition", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, legacy=True), data=data))
    assert node(after, "ExpeditionContext", "PlayerStateData", "ShipUsesLegacyColours")[0] is True


# --- edge cases of the editor --------------------------------------------------------------------

def test_a_stat_left_outside_its_range_is_never_warned_about(data):
    """Another editor's 999 left as it is asks nothing on another change."""
    root = save([ship(values=[("SHIP_DAMAGE", 999.0), ("SHIP_SHIELD", 30.0),
                              ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 40.0)])])
    s = shipeditor.read(root, "base", 0, data)
    assert shipeditor.outside(s, {"SHIP_DAMAGE": 999.0}) == []
    assert not shipeditor.edit(root, s, wanted(s, legacy=True), data=data).ask
    assert not shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 999.0,
                                                         "SHIP_SHIELD": 35.0}), data=data).ask
    asked = shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 950.0}), data=data).ask
    assert asked.startswith("Set these base stats? Base damage 950 is outside 70 to 90")


def _fabricated(palette="^"):
    return look(["^FIGHT_COCKA"], palette, [("Undercoat", "Primary", (0.5, 0.5, 0.5, 1.0)),
                                            ("Paint", "Primary", (1.0, 1.0, 1.0, 1.0))],
                [("^SHIP_FIGHT", "^PANELS")])


def test_a_fabricator_ship_s_colour_is_snapped_to_the_ship_palette_as_the_game_does(data):
    """An empty PaletteID takes the ship place's SHIP palette,
    which holds no black: what is chosen, shown and written is the colour the game shows."""
    root = save([ship()], {3: _fabricated()})
    s = shipeditor.read(root, "base", 0, data)
    black = (0.0, 0.0, 0.0, 1.0)
    want = tuple(nc.snap_colour(list(black), PALETTES["SHIP"]))
    assert want != black and shipeditor.snapped(s, black, data) == want
    w = wanted(s, colours={("Undercoat", "Primary"): black})
    assert shipeditor.colour_slots(s, w, data)[0][3] == pytest.approx(want)
    after = applied(root, shipeditor.edit(root, s, w, data=data))
    made = custom(after, 0)
    assert api.get(made, "PaletteID") == "^"                # the save's own, kept
    assert shipeditor._colour_of(api.items(made, "Colours")[0])[2] == pytest.approx(want)
    assert shipeditor.shown_custom(s, shipeditor.custom_of(s, w, data))["PaletteID"] == "^SHIP"
    seeded = shipeditor.read(save([ship()]), "base", 0, data)
    assert shipeditor.snapped(seeded, black, data) == black  # a seed ship's: ^NULL, exact


def test_a_fabricator_ship_s_colours_are_not_offered_without_its_palette(tmp_path):
    data = game_data(tmp_path / "bare", palettes={"SHIP_METALLIC": PALETTES["SHIP_METALLIC"]})
    root = save([ship()], {3: _fabricated()})
    s = shipeditor.read(root, "base", 0, data)
    assert "palette" in shipeditor.why_no_colours(s, data)
    assert shipeditor.colour_slots(s, wanted(s), data) == []
    with pytest.raises(EditError, match="palette"):
        shipeditor.edit(root, s, wanted(s, colours={("Undercoat", "Primary"): (0, 0, 0, 1)}),
                        data=data)
    metallic = shipeditor.read(save([ship()], {3: _fabricated("^SHIP_METALLIC")}), "base", 0,
                               data)
    assert shipeditor.why_no_colours(metallic, data) == ""
    pictures.forget()


# --- name and class in the editor: Edit ship renames it and sets its class ---------------------

def test_a_name_is_set_with_rename_s_rules_and_an_empty_one_leaves_it_none(data, monkeypatch):
    _names_by_seed(monkeypatch)
    root = save([ship(name="Swift")])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, name="  Heron "), data=data)
    assert node(applied(root, edit), *PSD, "ShipOwnership", 0, "Name") == "Heron"
    assert edit.what == "edit ship 'Swift': the name 'Heron'"
    with pytest.raises(EditError, match="at most 31"):
        shipeditor.edit(root, s, wanted(s, name="x" * 32), data=data)
    cleared = shipeditor.edit(root, s, wanted(s, name="", seed=0x77), data=data)
    assert node(applied(root, cleared), *PSD, "ShipOwnership", 0, "Name") == ""
    assert cleared.what == ("edit ship 'Swift': no name of its own, a new seed (named 'Wing "
                            "0077 (FIGHTER_PROC.SCENE.MBIN)')")
    assert not shipeditor.changed(s, wanted(s, name="Swift"))
    assert shipeditor.changed(s, wanted(s, name="Heron"))


def test_a_class_is_set_as_set_class_sets_it(data):
    """The same edit as Set class...: the class on its three inventories, its stats rolled
    from its seed for that class."""
    from nms_savecraft import upgrades
    root = save([ship(seed=0x51)])
    s = shipeditor.read(root, "base", 0, data)
    assert shipeditor.class_why(s, data) == ""
    edit = shipeditor.edit(root, s, wanted(s, cls="A"), data=data)
    after = applied(root, edit)
    want = [(sid.lstrip("^"), v) for sid, v in upgrades.roll(upgrades.Rng(0x51),
                                                             _rows(A_FIGHTER)["BaseStats"])]
    for f in shipeditor.STAT_FIELDS:
        assert node(after, *PSD, "ShipOwnership", 0, f, "Class", "InventoryClass") == "A"
        assert stats_of(after, 0, f) == want
    assert edit.what == "edit ship 'Swift': class A" and not edit.ask
    shown = shipeditor.as_chosen(s, wanted(s, cls="A"), data)
    assert [(x.sid, x.value, x.low, x.high) for x in shown.stats] == [
        (sid, v, lo, hi) for (sid, v), (_s, lo, hi) in zip(want, A_FIGHTER)]


def test_a_stat_typed_over_a_new_class_s_roll_is_kept_and_warned_by_that_class(data):
    root = save([ship(seed=0x51)])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, cls="A", stats={"SHIP_DAMAGE": 80.0}), data=data)
    after = applied(root, edit)
    for f in shipeditor.STAT_FIELDS:
        assert stats_of(after, 0, f)[0] == ("SHIP_DAMAGE", 80.0)
    assert edit.ask.startswith("Make it A class? Base damage 80 is outside 50 to 75: the "
                               "range the game rolls for an A-class Fighter.")
    assert edit.what == "edit ship 'Swift': class A, base damage 80"


def test_a_new_class_and_a_new_seed_roll_from_the_new_seed(data):
    from nms_savecraft import upgrades
    root = save([ship(seed=0x51)])
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, cls="A", seed=0x99), data=data))
    want = [(sid.lstrip("^"), v) for sid, v in upgrades.roll(upgrades.Rng(0x99),
                                                             _rows(A_FIGHTER)["BaseStats"])]
    assert stats_of(after, 0, "Inventory_Cargo") == want


def test_no_class_without_the_game_data_s_stats():
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, None)
    assert shipeditor.class_why(s, None)
    with pytest.raises(EditError, match="class cannot be changed"):
        shipeditor.edit(root, s, wanted(s, cls="A"), data=None)


def test_one_lookup_of_a_ship_s_type_for_the_editor_and_set_class(data):
    """The editor used to look the model up upper-cased too, Set class... only as
    spelled, so a class was offered and then refused. One rule now (upgrades.ship_record)."""
    from nms_savecraft import upgrades
    root = save([ship("Low", FIGHTER.lower())])
    s = shipeditor.read(root, "base", 0, data)
    assert s.kind_type == "Fighter" and shipeditor.class_why(s, data) == ""
    a = next(x for x in api.assets_of(root) if x.kind == "ship")
    assert upgrades.item_type(data, root, a) == "Fighter"
    assert upgrades.ship_record(data, FIGHTER.lower()) == upgrades.ship_record(data, FIGHTER)
    assert upgrades.ship_record(data, "") is None and upgrades.ship_record(None, FIGHTER) is None



# --- Inventory and Inventory_TechOnly are raised to the seed's roll at spawn --------------------

def test_a_stat_set_below_its_seed_s_roll_is_written_as_the_roll(data):
    """The game raises a ship's stats to its seed's roll when it spawns the ship; so does
    Savecraft, but never lowers them. No question about it."""
    from nms_savecraft import upgrades
    root = save([ship(seed=0x51)])
    s = shipeditor.read(root, "base", 0, data)
    roll = dict((sid.lstrip("^"), v) for sid, v in upgrades.roll(
        upgrades.Rng(0x51), _rows(S_FIGHTER)["BaseStats"]))
    assert shipeditor.floors(s, wanted(s), data) == pytest.approx(roll)
    edit = shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 75.0}), data=data)
    assert edit.ask == ""
    for field in shipeditor.STAT_FIELDS:
        got = stats_of(applied(root, edit), 0, field)[0]
        assert got[0] == "SHIP_DAMAGE" and got[1] == pytest.approx(roll["SHIP_DAMAGE"], abs=1e-3)
    assert not shipeditor.edit(root, s, wanted(s, stats={"SHIP_DAMAGE": 88.0}), data=data).ask
    # a new seed moves the floor: rolled from the seed chosen
    other = dict((sid.lstrip("^"), v) for sid, v in upgrades.roll(
        upgrades.Rng(0x99), _rows(S_FIGHTER)["BaseStats"]))
    assert shipeditor.floors(s, wanted(s, seed=0x99), data) == pytest.approx(other)
    assert shipeditor.floors(s, wanted(s), None) == {}
