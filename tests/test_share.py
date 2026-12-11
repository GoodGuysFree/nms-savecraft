"""Share a multi-tool, a ship, a squadron pilot or a companion as a file (phase 9): what is
exported comes back exactly, into a free slot of another save, through the core into a temp
vault; a file that is not Savecraft's or is damaged is refused, and one of an older game
version is upgraded to the target's shape."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, share, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_copies import (  # noqa: F401
    CORVETTE,
    accessories,
    accessories_of,
    asset,
    empty_ship,
    empty_tool,
    kennel,
    pet,
    pets_of,
    root_of,
    save,
    ship,
    tool,
    world,
)
from .test_gamedata import build_root

BASE = 4233


def exported(live, kind, name):
    root = root_of(live, 1)
    return share.export_asset(root, asset(root, kind, name), BASE)


def import_into_target(live, vault, data):
    shared = share.read_shared(data)
    ready = writer.prepare(Place(live, "steam", 2, "A"), lambda t: share.import_asset(shared, t),
                           vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    return ready.edit


def test_a_multitool_comes_back_from_its_file_exactly(world):
    live, vault = world
    data = exported(live, "multitool", "Spark")
    assert data.isascii()                               # the hashed ids are escaped
    doc = json.loads(data)
    assert (doc["format"], doc["version"], doc["kind"], doc["name"], doc["game"]) == (
        share.FORMAT, 1, "multitool", "Spark", {"base_version": BASE})
    edit = import_into_target(live, vault, data)
    assert edit.what == "put 'Spark' in from a file"
    source, target = root_of(live, 1), root_of(live, 2)
    assert copies.same_entry(source, asset(source, "multitool", "Spark"),
                             target, asset(target, "multitool", "Spark"))


def test_a_ship_comes_back_with_its_colour_flag(world):
    live, vault = world
    data = exported(live, "ship", "Old")
    assert json.loads(data)["legacy_colours"] is True
    import_into_target(live, vault, data)
    target = root_of(live, 2)
    assert asset(target, "ship", "Old").index == 1
    assert api.items(target, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours") == [
        False, True, False]


def test_a_file_name_is_plain_with_its_kind_s_extension(world):
    """".scX", s ship, m multi-tool, p squadron pilot, c companion. Every
    ".sc" file, and the old ".nmsasset.json", is read as Savecraft's."""
    live, _vault = world
    root = root_of(live, 1)
    assert share.file_name(asset(root, "ship", "Old")) == "ship-Old.scs"
    assert share.file_name(asset(root, "multitool", "Spark")) == "multitool-Spark.scm"
    nameless = api.Asset("base", "pilot", 0, (), "k", "", None, None, None, None, None, {})
    assert share.file_name(nameless) == "pilot.scp"
    pet_ = api.Asset("base", "companion", 0, (), "k", "", None, None, None, None, None, {})
    assert share.file_name(pet_) == "companion.scc"
    named = api.Asset("base", "ship", 0, (), "k", "Talvenor of Perfection", None, None,
                      None, None, None, {})
    assert share.file_name(named) == "ship-Talvenor-of-Perfection.scs"
    odd = api.Asset("base", "ship", 0, (), "k", ' A: b?/c*  ', None, None, None, None, None, {})
    assert share.file_name(odd) == "ship-A-bc.scs"
    # a pilot used to give "pilot.scp"; its name is the one the game makes
    assert share.file_name(nameless, "Pilot: Ozal-Mun") == "pilot-Ozal-Mun.scp"
    unnamed = api.Asset("base", "ship", 0, (), "k", "", None, None, None, None, None, {})
    assert share.file_name(unnamed, "Talvenor of Perfection") == "ship-Talvenor-of-Perfection.scs"
    assert all(share.own_file(n) for n in ("a.scs", "a.SCM", "a.scb", "a.nmsasset.json"))
    assert not any(share.own_file(n) for n in ("a.shp", "a.sc", "a.scss", "a.json"))


def _doc(live, **change):
    doc = json.loads(exported(live, "ship", "Old"))
    for k, v in change.items():
        if v is _GONE:
            doc.pop(k)
        else:
            doc[k] = v
    return json.dumps(doc).encode()


_GONE = object()


@pytest.mark.parametrize("change, why", [
    ({"format": "something else"}, "not an asset file"),
    ({"version": share.VERSION + 1}, "newer Savecraft"),
    ({"version": 0}, "damaged"),
    ({"version": True}, "damaged"),
    ({"accessories": {}}, "damaged"),                    # a companion's, on a ship
    ({"kind": "corvette"}, "damaged"),
    ({"name": 5}, "damaged"),
    ({"game": {"base_version": True}}, "damaged"),
    ({"game": _GONE}, "damaged"),
    ({"entry": []}, "damaged"),
    ({"entry": {}}, "damaged"),                          # an empty slot
    ({"legacy_colours": "yes"}, "damaged"),
])
def test_a_damaged_or_foreign_file_is_refused(world, change, why):
    live, _vault = world
    with pytest.raises(EditError, match=why):
        share.read_shared(_doc(live, **change))


def test_anything_a_save_would_not_hold_is_refused(world):
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    with pytest.raises(EditError, match="not an asset file"):
        share.read_shared(b"\xff\xfe not text")
    with pytest.raises(EditError, match="not an asset file"):
        share.read_shared(json.dumps(doc).replace('"Old"', "NaN", 1).encode())
    doc["entry"]["x"] = 2 ** 70
    with pytest.raises(EditError, match="damaged"):
        share.read_shared(json.dumps(doc).encode())
    with pytest.raises(EditError, match="too large"):
        share.read_shared(b" " * (share.MAX_BYTES + 1))


def test_a_file_needs_a_free_slot(world):
    live, _vault = world
    shared = share.read_shared(exported(live, "multitool", "Spark"))
    full = testing.obfuscated(save("Full", [tool("A", 1), tool("B", 2)], [ship("X")], [False]))
    with pytest.raises(EditError, match="no free multi-tool slot"):
        share.import_asset(shared, full)


def test_an_entry_of_another_shape_than_the_kind_it_claims_is_refused(world):
    """A multi-tool's entry declared a ship, or a made-up entry, never lands in
    the ship list: its fields must be those of the save's own entries of that kind."""
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["kind"] = "ship"
    shared = share.read_shared(json.dumps(doc).encode())
    target = root_of(live, 2)
    with pytest.raises(EditError, match="not the shape|keeps none"):
        share.import_asset(shared, target)
    bare = json.loads(exported(live, "ship", "Old"))
    bare["entry"] = {k: v for k, v in bare["entry"].items() if k in (
        testing.obfuscated({"Name": 0, "Resource": 0}))}
    bare["entry"]["junk"] = 1
    with pytest.raises(EditError, match="not the shape|keeps none"):
        share.import_asset(share.read_shared(json.dumps(bare).encode()), target)


@pytest.mark.parametrize("value, why", [
    (1e400, "damaged"),                                  # read as infinity: not JSON in a save
    ("x" * (share.MAX_TEXT + 1), "damaged"),
])
def test_a_value_no_save_holds_is_refused(world, value, why):
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    doc["entry"]["extra"] = value
    text = json.dumps(doc).replace("Infinity", "1e400")
    with pytest.raises(EditError, match=why):
        share.read_shared(text.encode())


@pytest.mark.parametrize("name", ["A" * 40, "Bad\x01name"])
def test_a_name_the_game_would_not_take_is_refused(world, name):
    """The rename rules hold for a name that comes in a file."""
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    key = next(iter(testing.obfuscated({"Name": 0})))
    doc["entry"][key] = name
    with pytest.raises(EditError, match="name"):
        share.read_shared(json.dumps(doc).encode())


@pytest.mark.parametrize("kind", [["ship"], {"ship": 1}, 5])
def test_a_kind_that_is_not_text_is_a_damaged_file(world, kind):
    """It used to raise TypeError, which the window never showed."""
    live, _vault = world
    with pytest.raises(EditError, match="damaged"):
        share.read_shared(_doc(live, kind=kind))


def _k(name):
    return next(iter(testing.obfuscated({name: 0})))


def test_a_corvette_declared_a_ship_is_refused(world):
    """The core reads the entry as a corvette (its interior is a base
    that does not come with it); copying corvettes is not offered either."""
    from .test_copies import CORVETTE
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    doc["entry"][_k("Resource")][_k("Filename")] = CORVETTE
    with pytest.raises(EditError, match="does not hold a ship"):
        share.read_shared(json.dumps(doc).encode())


@pytest.mark.parametrize("change, why", [
    (lambda slots, s: slots.extend(dict(s) for _ in range(30)), "more stacks than"),
    (lambda slots, s: s.update({_k("Index"): {_k("X"): 999, _k("Y"): 0}}), "does not keep so"),
    (lambda slots, s: s.update({_k("Amount"): 2 ** 63 - 1, _k("MaxAmount"): 1}), "outside its limit"),
])
def test_a_file_s_inventory_is_checked_as_the_game_keeps_one(world, change, why):
    """What is in the entry's inventory is read as the core reads a
    save; nothing a real one never holds goes in."""
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    slots = doc["entry"][_k("Store")][_k("Slots")]
    change(slots, slots[0])
    with pytest.raises(EditError, match=why):
        share.read_shared(json.dumps(doc).encode())


def test_ownership_data_is_never_in_a_file(world):
    """A platform id is not exported, and a file holding one is not
    imported."""
    live, _vault = world
    root = root_of(live, 1)
    owned = asset(root, "ship", "Old")
    node = root
    for step in owned.where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    node[_k("Owner")] = {_k("UID"): "76561198000000001"}
    with pytest.raises(EditError, match="ownership"):
        share.export_asset(root, owned, BASE)
    doc = json.loads(exported(live, "ship", "Old"))
    doc["entry"][_k("Owner")] = {_k("UID"): "76561198000000001"}
    with pytest.raises(EditError, match="ownership"):
        share.read_shared(json.dumps(doc).encode())


@pytest.mark.parametrize("change", [
    lambda store: store.update({_k("Slots"): "not a list"}),
    lambda store: store.update({_k("Width"): "wide"}),
    lambda store: store[_k("Slots")][0].update({_k("Id"): 5}),
    lambda store: store[_k("Slots")][0].update({_k("Type"): 3}),
    lambda store: store[_k("Slots")][0].update({_k("Type"): {_k("InventoryType"): "Product"},
                                                _k("Amount"): -5}),
    lambda store: store.update({_k("ValidSlotIndices"): [{_k("X"): "a", _k("Y"): 0}]}),
])
def test_an_inventory_the_core_would_skip_is_refused(world, change):
    """The core's readers skip what they cannot read, so a file with such an
    inventory used to read as sound; each field is checked as the game keeps it."""
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    change(doc["entry"][_k("Store")])
    with pytest.raises(EditError, match="That file holds"):
        share.read_shared(json.dumps(doc).encode())


def test_a_ship_s_look_travels_in_its_file(world):
    from .test_copies import look, with_looks
    live, vault = world
    source = save("Source", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)],
                  [False, False, True])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(2)] = look(chosen=True)
    with_looks(live, 1, source, looks)
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    held = [look() for _ in range(26)]
    held[0] = look(chosen=True)                     # the player's: chosen on every real save
    with_looks(live, 2, target, held)
    data = exported(live, "ship", "Old")
    assert json.loads(data)["look"] == testing.obfuscated(look(chosen=True))
    import_into_target(live, vault, data)
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(1)] == testing.obfuscated(look(chosen=True))
    doc = json.loads(data)
    doc["look"] = {"junk": 1}
    with pytest.raises(EditError, match="look"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


# --- other editors' files ----------------------------------------------------------------------


def import_foreign_into_target(live, vault, data, file_name):
    foreign = share.read_foreign(data, file_name)
    ready = writer.prepare(Place(live, "steam", 2, "A"), lambda t: share.import_foreign(foreign, t),
                           vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    return foreign


def test_a_goatfungus_multitool_with_readable_names_is_put_in_the_save_s_spelling(world):
    live, vault = world
    data = json.dumps(tool("Lent", 11)).encode()              # readable names, no wrapper
    foreign = import_foreign_into_target(live, vault, data, "Lent.wp0")
    assert (foreign.made_by, foreign.kind, foreign.name) == ("goatfungus", "multitool", "Lent")
    target = root_of(live, 2)
    got = asset(target, "multitool", "Lent")
    node = target
    for step in got.where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    assert node == testing.obfuscated(tool("Lent", 11))


def test_a_nomnom_ship_comes_in_with_its_colour_flag(world):
    live, vault = world
    hashed = testing.obfuscated(ship("Kite", seed=0x91))
    hashed[_k("Name")] = "Kite"
    data = json.dumps({"Data": {"Ship": hashed, "UseLegacyColours": True}, "DateCreated": "x",
                       "Description": "", "FileVersion": 2, "Preview": None, "Starred": False}).encode()
    foreign = import_foreign_into_target(live, vault, data, "Kite.shp")
    assert foreign.made_by == "NomNom"
    target = root_of(live, 2)
    assert asset(target, "ship", "Kite").index == 1
    assert api.items(target, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours")[1] is True


def test_an_nms_companion_ship_and_mixed_spellings_are_read(world):
    live, vault = world
    entry = testing.obfuscated(ship("Wren", seed=0x93))
    entry["Name"] = entry.pop(_k("Name"))                      # one field still readable
    doc = {"FileVersion": 1, "Ship": {_k("ShipOwnership"): entry, _k("ShipUsesLegacyColours"): False}}
    foreign = import_foreign_into_target(live, vault, json.dumps(doc).encode(), "Wren.shp")
    assert foreign.made_by == "NMS Companion" and foreign.legacy_colours is False
    assert asset(root_of(live, 2), "ship", "Wren").index == 1


@pytest.mark.parametrize("data, file_name, why", [
    (b"{}", "x.txt", "reads ships"),
    (b"not json", "x.sh0", "cannot be read"),
    (b"[1]", "x.sh0", "does not hold an asset"),
    (json.dumps({"Data": {"Other": {}}, "FileVersion": 2}).encode(), "x.shp", "holds no asset"),
])
def test_a_file_savecraft_cannot_read_says_why(data, file_name, why):
    with pytest.raises(EditError, match=why):
        share.read_foreign(data, file_name)


def test_a_foreign_entry_unlike_the_save_s_own_is_refused(world):
    """A field the save has nowhere, a corvette given as a ship, or an entry missing a field
    the game version of the save has (an older file): never put in."""
    from .test_copies import CORVETTE
    live, _vault = world
    target = root_of(live, 2)
    extra = dict(tool("Odd", 12), NoSuchField=1)
    with pytest.raises(EditError, match="does not have"):
        share.import_foreign(share.read_foreign(json.dumps(extra).encode(), "o.wp0"), target)
    corvette = ship("Hulk", CORVETTE, 1_760_000_000)
    with pytest.raises(EditError, match="does not hold a ship"):
        share.import_foreign(share.read_foreign(json.dumps(corvette).encode(), "c.sh0"), target)
    older = tool("Old", 13)
    del older["IsLarge"]
    with pytest.raises(EditError, match="not the shape|keeps none"):
        share.import_foreign(share.read_foreign(json.dumps(older).encode(), "o.wp0"), target)


def _product(store):
    stack = store[_k("Slots")][0]
    stack[_k("Type")] = {_k("InventoryType"): "Product"}
    return stack


@pytest.mark.parametrize("change", [
    lambda store: _product(store).update({_k("Amount"): 2 ** 63 - 1, _k("MaxAmount"): 0}),
    lambda store: _product(store).update({_k("Amount"): 1.5, _k("MaxAmount"): 10}),
    lambda store: store[_k("Slots")][0].update({_k("Amount"): -2 ** 63}),     # a technology
    lambda store: store[_k("Slots")][0].update({_k("Index"): {_k("X"): 2 ** 62, _k("Y"): 2 ** 62}}),
    lambda store: store[_k("ValidSlotIndices")].append({_k("X"): 2 ** 62, _k("Y"): 0}),
    lambda store: store.pop(_k("Width")),
    lambda store: store.update({_k("SpecialSlots"): "garbage"}),
    lambda store: store.update({_k("Class"): 7}),
    lambda store: store.update({_k("BaseStatValues"): [1, 2]}),
])
def test_an_inventory_outside_what_real_saves_hold_is_refused(world, change):
    """A limit of nothing, a place far outside the grid, a part of a stack, a
    charge below -1, a size missing, a field of the wrong kind: none in a real save."""
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    change(doc["entry"][_k("Store")])
    with pytest.raises(EditError, match="That file holds"):
        share.read_shared(json.dumps(doc).encode())


def test_a_nomnom_file_savecraft_writes_reads_back_in_savecraft_as_nomnom_s(world):
    """NomNom's own format, as libNOM.collect writes it: one line, "FileVersion":2 as text,
    the entry with the save's hashed names, a ship's colour flag."""
    live, vault = world
    root = root_of(live, 1)
    data = share.export_nomnom(root, asset(root, "ship", "Old"), now="2026-11-09T06:00:00Z")
    assert b'"FileVersion":2' in data and b"\n" not in data
    doc = json.loads(data)
    assert set(doc) == {"Data", "DateCreated", "Description", "FileVersion", "Preview",
                        "Preview2", "Preview3", "Preview4", "Preview5", "Preview6", "Starred"}
    assert set(doc["Data"]) == {"Ship", "UseLegacyColours", "Colours", "PersistentPlayerBases"}
    assert doc["Data"]["UseLegacyColours"] is True
    foreign = import_foreign_into_target(live, vault, data, "Old.shp")
    assert (foreign.made_by, foreign.name) == ("NomNom", "Old")
    target = root_of(live, 2)
    assert copies.same_entry(root, asset(root, "ship", "Old"), target, asset(target, "ship", "Old"))
    tool_file = json.loads(share.export_nomnom(root, asset(root, "multitool", "Spark"), now="x"))
    assert set(tool_file["Data"]) == {"Multitool", "Type"}


def _target_with_a_left_look(live):
    from .test_copies import look, with_looks
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    left = [look() for _ in range(26)]
    left[copies.look_index(1)] = look(chosen=True)                  # a sold ship's
    with_looks(live, 2, target, left)
    return look


def test_a_file_without_a_look_clears_the_one_left_in_the_slot(world):
    """A Savecraft file made before looks were kept, and NomNom's file with
    or without its colours: the slot never keeps a sold ship's look."""
    live, vault = world
    look = _target_with_a_left_look(live)
    doc = json.loads(exported(live, "ship", "Old"))
    doc.pop("look", None)
    import_into_target(live, vault, json.dumps(doc).encode())
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(1)] == testing.obfuscated(look())


def test_nomnom_s_colours_come_on_a_look_with_nothing_else_chosen(world):
    live, vault = world
    look = _target_with_a_left_look(live)
    root = root_of(live, 1)
    paint = [{_k("Palette"): "^PAINT", _k("Colour"): [0.1, 0.2, 0.3, 1.0]}]
    data = json.loads(share.export_nomnom(root, asset(root, "ship", "Old"), now="x"))
    data["Data"]["Colours"] = paint
    import_foreign_into_target(live, vault, json.dumps(data, separators=(",", ":")).encode(), "Old.shp")
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    want = testing.obfuscated(look())
    want[_k("CustomData")][_k("Colours")] = paint
    assert held[copies.look_index(1)] == want


def test_a_hashed_field_the_save_lacks_is_said_as_such(world):
    """It used to raise the core's "not a field name" instead."""
    live, _vault = world
    entry = dict(tool("Odd", 12))
    entry["@Zz"] = 1
    with pytest.raises(EditError, match="does not have"):
        share.import_foreign(share.read_foreign(json.dumps(entry).encode(), "o.wp0"), root_of(live, 2))


def test_a_field_where_the_save_keeps_none_is_refused(world):
    """The save's name inside a stack was a known field (of the save) and used to go in."""
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["entry"][_k("Store")][_k("Slots")][0][_k("SaveName")] = "x"
    with pytest.raises(EditError, match="keeps none"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


def test_a_file_version_as_text_is_said_as_such():
    with pytest.raises(EditError, match="version of NomNom"):
        share.read_foreign(json.dumps({"Data": {"Ship": {}}, "FileVersion": "2"}).encode(), "x.shp")


def _nomnom_with_colours(live, colours):
    root = root_of(live, 1)
    data = json.loads(share.export_nomnom(root, asset(root, "ship", "Old"), now="x"))
    data["Data"]["Colours"] = colours
    return share.read_foreign(json.dumps(data, separators=(",", ":")).encode(), "Old.shp")


@pytest.mark.parametrize("colours", [[1, 2, 3], [{"Palette": "^PAINT", "Colour": [0.1, 0.2, 0.3, 1.0],
                                                   "SaveName": "x"}],
                                     [{"Palette": "^PAINT", "Colour": "red"}],
                                     [{"Palette": "^PAINT", "Colour": [0.1], "Shade": 1}]])
def test_nomnom_colours_unlike_the_save_s_own_are_left_out_and_said(world, colours):
    """They used to be only checked to be plain values; numbers, a field from elsewhere
    in the save went into the ship's look."""
    live, _vault = world
    look = _target_with_a_left_look(live)
    edit = share.import_foreign(_nomnom_with_colours(live, colours), root_of(live, 2))
    assert edit.what.endswith("without its colours (not as this save keeps colours)")
    blank = api.dumps(testing.obfuscated(look()))
    assert any(c.raw == blank for c in edit.changes if isinstance(c, api.Replace))


def test_nomnom_colours_with_ownership_data_are_refused(world):
    live, _vault = world
    _target_with_a_left_look(live)
    colours = [{"Palette": "^PAINT", "Colour": [0.1, 0.2, 0.3, 1.0], "UID": "1"}]
    with pytest.raises(EditError, match="ownership"):
        share.import_foreign(_nomnom_with_colours(live, colours), root_of(live, 2))


def test_a_savecraft_look_unlike_the_save_s_own_at_any_depth_is_refused(world):
    """The look used to be compared two levels deep; its colours were never looked at."""
    live, _vault = world
    _target_with_a_left_look(live)
    doc = json.loads(exported(live, "ship", "Old"))
    doc["look"] = testing.obfuscated({"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": [], "PaletteID": "^", "Colours": [1, 2, 3], "TextureOptions": [],
        "BoneScales": [], "Scale": 1.0}})
    with pytest.raises(EditError, match="look is not the shape"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


def test_nomnom_colours_with_no_look_to_put_them_on_are_said_left_out(world):
    """They used to be dropped with no word."""
    from .test_copies import look, with_looks
    live, _vault = world
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    with_looks(live, 2, target, [look(chosen=True) for _ in range(26)])
    colours = [{"Palette": "^PAINT", "Colour": [0.1, 0.2, 0.3, 1.0]}]
    edit = share.import_foreign(_nomnom_with_colours(live, colours), root_of(live, 2))
    assert edit.what.endswith("without its colours (this save keeps no look to put them on)")


def test_a_file_whose_ship_holds_an_egg_is_refused(world):
    """An egg's item names an egg of the save it sits in; from a file it would name one of
    the target's."""
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    hold_key = _k("Inventory")
    doc["entry"].setdefault(hold_key, {})
    doc["entry"][hold_key][_k("Slots")] = [testing.obfuscated(
        {"Type": {"InventoryType": "Product"}, "Id": "^EGG1", "Amount": 1, "MaxAmount": 1,
         "DamageFactor": 0.0, "FullyInstalled": True, "Index": {"X": 0, "Y": 0}})]
    with pytest.raises(EditError, match="egg"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


# --- companions --------------------------------------------------------------------------------


def _pets(live):
    """Source: Rex and Fang. Target: its own, a locked empty slot and an unlocked one."""
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2)], [True, True])
    kennel(live, 2, [pet("Mine", 3), pet(None, 0), pet(None, 0)], [True, False, True])


def _companion_file(live, name="Fang", base=BASE):
    root = root_of(live, 1)
    return share.export_asset(root, asset(root, "companion", name), base)


def _psd(root, field):
    return api.items(root, "BaseContext", "PlayerStateData", field)


def test_a_companion_comes_back_from_its_file_with_its_accessories(world):
    live, vault = world
    _pets(live)
    data = _companion_file(live)
    doc = json.loads(data)
    assert (doc["kind"], doc["name"], doc["version"]) == ("companion", "Fang", 2)
    assert doc["accessories"] == testing.obfuscated(accessories(1))
    edit = import_into_target(live, vault, data)
    assert edit.what == "put 'Fang' in from a file"
    target = root_of(live, 2)
    assert pets_of(target) == ["Mine", "", "Fang"]                  # slot 1 is locked
    assert _psd(target, "Pets")[2] == _psd(root_of(live, 1), "Pets")[1]
    assert accessories_of(target)[2] == testing.obfuscated(accessories(1))


def test_a_companion_from_a_file_unlocks_a_slot_after_asking_or_finds_none(world):
    live, _vault = world
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2)], [True, True])
    kennel(live, 2, [pet("Mine", 3), pet(None, 0)], [True, False])
    shared = share.read_shared(_companion_file(live))
    edit = share.import_asset(shared, root_of(live, 2))
    assert "unlock" in edit.ask.lower()
    kennel(live, 2, [pet("Mine", 3), pet("Also", 4)], [True, True])
    with pytest.raises(EditError, match="no free companion slot"):
        share.import_asset(shared, root_of(live, 2))


_BLANK = {"LID": "", "PTK": "", "TS": 0, "UID": "", "USN": ""}


def test_who_gave_a_companion_never_goes_in_its_file(world):
    """Every real companion holds SenderData (who gave its egg: platform ids; empty on every
    real save, 2026-11-09). It is left out of the file, and the companion takes the target
    slot's own; a file that holds one is refused."""
    live, vault = world
    gifted = dict(pet("Fang", 2), SenderData={"LID": "", "PTK": "ST", "TS": 5,
                                              "UID": "76561198000000009", "USN": "Friend"})
    kennel(live, 1, [dict(pet("Rex", 1), SenderData=_BLANK), gifted], [True, True])
    kennel(live, 2, [dict(pet("Mine", 3), SenderData=_BLANK), dict(pet(None, 0), SenderData=_BLANK)],
           [True, True])
    data = _companion_file(live)
    assert b"Friend" not in data and b"76561198000000009" not in data
    import_into_target(live, vault, data)
    got = _psd(root_of(live, 2), "Pets")[1]
    assert got[_k("SenderData")] == testing.obfuscated(_BLANK)
    mine = dict(_psd(root_of(live, 1), "Pets")[1])
    mine[_k("SenderData")] = got[_k("SenderData")]
    assert got == mine
    doc = json.loads(data)
    doc["entry"][_k("SenderData")] = testing.obfuscated(gifted["SenderData"])
    with pytest.raises(EditError, match="ownership"):
        share.read_shared(json.dumps(doc).encode())


@pytest.mark.parametrize("change, why", [
    (lambda doc: doc["entry"].update({_k("CreatureID"): "^"}), "damaged"),          # an empty slot
    (lambda doc: doc["entry"].update({_k("CustomName"): "A" * 40}), "name"),
    (lambda doc: doc.update(accessories=[1]), "damaged"),
    (lambda doc: doc["accessories"].update({_k("UID"): "1"}), "ownership"),
])
def test_a_damaged_companion_file_is_refused(world, change, why):
    live, _vault = world
    _pets(live)
    doc = json.loads(_companion_file(live))
    change(doc)
    with pytest.raises(EditError, match=why):
        share.read_shared(json.dumps(doc).encode())


@pytest.mark.parametrize("change, why", [
    (lambda doc: doc["entry"].update({_k("SaveName"): "x"}), "keeps none"),
    (lambda doc: doc["entry"].pop(_k("HasFur")), "not the shape"),
    (lambda doc: doc.update(accessories=testing.obfuscated({"Data": [1, 2]})), "accessories"),
])
def test_a_companion_unlike_the_save_s_own_is_refused(world, change, why):
    live, _vault = world
    _pets(live)
    doc = json.loads(_companion_file(live))
    change(doc)
    with pytest.raises(EditError, match=why):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


def _dressed(selected, groups, bones=()):
    """One accessory of a companion as a real save keeps it: its descriptors and bone scales
    in lists that are empty on most companions."""
    return {"SelectedCustomisation": selected, "CustomData": {
        "DescriptorGroups": groups, "PaletteID": "^", "Colours": [], "TextureOptions": [],
        "BoneScales": [{"BoneName": b, "Scale": 1.2} for b in bones], "Scale": 1.0}}


def _player_look():
    """The player's look as every real save keeps one: its lists filled."""
    return {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": ["^HEAD_A"], "PaletteID": "^", "Colours": [],
        "TextureOptions": [], "BoneScales": [{"BoneName": "^SPINE", "Scale": 1.0}],
        "Scale": 1.0}}


def _kennel_dressed(live, slot_no, pets, worn, looks=()):
    """As ``kennel``, each companion wearing its accessory ``worn[i]``."""
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Pets"], psd["UnlockedPetSlots"] = pets, [True] * len(pets)
    psd["PetAccessoryCustomisation"] = [{"Data": [w, _dressed("^", []), _dressed("^", [])]}
                                        for w in worn]
    psd["PetBattleTeam"] = {"TeamMembers": [{"PetIndex": -1} for _ in range(3)]}
    if looks:
        psd["CharacterCustomisationData"] = list(looks)
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def test_a_companion_whose_accessories_fill_lists_the_save_keeps_empty_comes_in(world):
    """Two companions of a main save wear accessories
    with descriptors and bone scales, and every other save, whose companions keep those lists
    empty, refused them as "not the shape". A look and an accessory keep one kind of data, so
    an entry of a list the companions keep empty is compared with the save's looks' entries
    of that list (every real save's player look fills them); with none to compare, plain
    values stand and an object does not."""
    live, vault = world
    _kennel_dressed(live, 1, [pet("Rex", 1), pet("Fang", 2)],
                    [_dressed("^", []), _dressed("^ACC_HAT", ["^HAT_RED"], ["^HEAD"])],
                    [_player_look()])
    data = _companion_file(live)
    _kennel_dressed(live, 2, [pet("Mine", 3), pet(None, 0)], [_dressed("^", []), _dressed("^", [])])
    with pytest.raises(EditError, match="accessories are not the shape"):  # no look to compare
        share.import_asset(share.read_shared(data), root_of(live, 2))
    _kennel_dressed(live, 2, [pet("Mine", 3), pet(None, 0)], [_dressed("^", []), _dressed("^", [])],
                    [_player_look()])
    doc = json.loads(data)
    doc["accessories"] = testing.obfuscated({"Data": [
        _dressed("^ACC_HAT", [{"Id": "^HAT_RED"}]), _dressed("^", []), _dressed("^", [])]})
    with pytest.raises(EditError, match="accessories are not the shape"):  # unlike the look's
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))
    import_into_target(live, vault, data)
    assert accessories_of(root_of(live, 2))[1] == accessories_of(root_of(live, 1))[1]


# --- files of an older game version (an older one is always read) ------------------------------


def test_a_file_of_any_game_version_is_taken(tmp_path):
    """Older ones fitted to the save; newer ones too."""
    data = build_root(tmp_path / "data")                    # 7.12 writes 4232, 7.13 4233
    assert writer.file_readiness(4233, data) == (None, False)
    assert writer.file_readiness(4232, data) == (None, True)
    assert writer.file_readiness(4000, data) == (None, True)
    assert writer.file_readiness(4234, data) == (None, True)
    assert writer.file_readiness(4233, None)[0]


def _full_empty_tool():
    """An empty multi-tool slot as a real save keeps one: every field a multi-tool has."""
    return {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Seed": [False, "0x0"],
            "Store": {"Slots": [], "ValidSlotIndices": [], "Width": 1, "Height": 1},
            "Layout": {"Slots": 0}, "IsLarge": False}


def test_a_file_of_an_older_game_version_is_upgraded_to_the_save_s_shape_after_asking(world):
    """What the target's own empty slot has and the file lacks is filled from that slot; what
    the target never keeps there is dropped, in a stack too. The same file of this game
    version is refused, as before."""
    live, vault = world
    testing.write_steam_save(live, 2, save("Target", [tool("Mine", 9), _full_empty_tool()],
                                           [ship("Home", seed=0x70)], [False]), name="Target")
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["game"]["base_version"] = BASE - 1
    entry = doc["entry"]
    del entry[_k("Layout")], entry[_k("IsLarge")]           # fields that game had not yet
    entry["Zq1"] = 1                                        # one this game keeps no more
    entry[_k("Store")][_k("Slots")][0]["Zq2"] = 2
    shared = share.read_shared(json.dumps(doc).encode())
    with pytest.raises(EditError, match="keeps none|not the shape"):
        share.import_asset(shared, root_of(live, 2))
    edit = share.import_asset(shared, root_of(live, 2), upgrade=True)
    assert edit.ask == ("That file is from an older game version; it will be upgraded to this "
                        "save's (2 fields added, 2 dropped). Put it in?")
    ready = writer.prepare(Place(live, "steam", 2, "A"),
                           lambda t: share.import_asset(shared, t, upgrade=True),
                           vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    got = _psd(root_of(live, 2), "Multitools")[1]
    want = testing.obfuscated(dict(tool("Spark", 7), Layout={"Slots": 0}))
    assert got == want and list(got) == list(want)          # in the save's own order


def test_an_older_file_already_of_the_save_s_shape_is_put_in_without_a_question(world):
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["game"]["base_version"] = BASE - 1
    edit = share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2),
                              upgrade=True)
    assert edit.ask == "" and edit.changes


def test_an_older_companion_gets_the_fields_this_save_keeps_a_companion_with(world):
    """Real saves of older game versions keep companions without the pet battle fields."""
    live, _vault = world
    battler = {"PetBattlerVictories": 0, "PetBattlerMoveList": []}
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2)], [True, True])
    kennel(live, 2, [dict(pet("Mine", 3), **battler), dict(pet(None, 0), **battler)], [True, True])
    shared = share.read_shared(_companion_file(live, base=BASE - 1))
    with pytest.raises(EditError, match="not the shape"):
        share.import_asset(shared, root_of(live, 2))
    edit = share.import_asset(shared, root_of(live, 2), upgrade=True)
    assert "(2 fields added, 0 dropped)" in edit.ask
    (put,) = [c for c in edit.changes if c.where[-2:] == ("Pets", 1)]
    assert json.loads(put.raw) == testing.obfuscated(dict(pet("Fang", 2), **battler))


def test_an_older_ship_s_look_is_upgraded_with_it(world):
    from .test_copies import look, with_looks
    live, _vault = world
    source = save("Source", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)],
                  [False, False, True])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(2)] = look(chosen=True)
    with_looks(live, 1, source, looks)
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    held = [look() for _ in range(26)]
    held[0] = look(chosen=True)
    with_looks(live, 2, target, held)
    doc = json.loads(exported(live, "ship", "Old"))
    doc["game"]["base_version"] = BASE - 1
    del doc["look"][_k("CustomData")][_k("Scale")]
    edit = share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2),
                              upgrade=True)
    assert "(1 field added, 0 dropped)" in edit.ask
    assert api.dumps(testing.obfuscated(look(chosen=True))) in [c.raw for c in edit.changes]
