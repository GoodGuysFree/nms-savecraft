"""The save edits and imported files, checked against the save-edit rules and for security:
a value's kind told apart (a whole number, a fraction, digits text, 64-bit
text); typed ship stats a float32 the save writes plainly; a pasted stack's amount a whole
number above 0; the Fabricator's tables and the name colours read from the game data where
its export has them; a model the game data does not know that may be the Fabricator's never
emptied by Restore authentication; an outfit's parts checked by the game data's own table
too; stacks put back from a draft shaped as the save keeps its stacks; an imported file's
items checked as a paste's are; an outfit file's size, body sliders and colours within the
game's range. Made-up saves."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import authentication, itemclip, present, share, shipeditor
from nms_savecraft.edits import EditError

from .test_authentication import GOLDEN, PARTS, fleet
from .test_clip_old_saves import _root, _slot, _stacks
from .test_copies import root_of, tool, world  # noqa: F401 - the fixture
from .test_outfit_files import _file, a_save, look
from .test_outfit_files import _root as _outfit_root
from .test_share import exported
from .test_shipslots import FIGHTER


class _Data:
    """Game data with the items ``known`` and the tables ``tables`` (name -> records)."""

    def __init__(self, known=(), **tables):
        self.known, self.tables = set(known), tables

    def item(self, raw, kind=None):
        return object() if raw in self.known else None

    def table(self, name):
        return self.tables.get(name.replace(".", "_"), {})


# --- a value's kind (CWE-704) -------------------------------------------------------------

def _odd(save_values, value):
    held = share.kinds({"P": [{"F": v} for v in save_values]})
    return share.odd_field({"F": value}, "P", held)


def test_a_whole_number_field_takes_no_fraction_and_no_digits_text():
    assert _odd([5, 7], 2.5) == "F"                     # 2.5 into an Amount
    assert _odd([5, 7], "5") == "F"                     # text into it
    assert _odd([5, 7], "0x1F") == "F"                  # 64-bit text where it keeps small ones
    assert _odd([5, 7], 9) is None and _odd([5, 7], 0) is None
    assert _odd([1.5, 0.25], 2) is None                 # a whole number where it keeps fractions


def test_64_bit_text_goes_where_the_save_keeps_it_or_only_empty_slots():
    """An empty slot holds 0 where a filled one holds "0x..." text."""
    assert _odd([0, 0], "0x00000000DEADBEEF") is None
    assert _odd([2 ** 40], "0x00000000DEADBEEF") is None
    assert _odd(["0x00000000DEADBEEF"], 12) is None     # a small one written as a number
    assert _odd(["Alice"], "76561198000000001") is None   # text of either kind is text
    assert share._kind_of("123\n") == "text"            # whole text only


# --- typed stats (CWE-681) ------------------------------------------------------------------

@pytest.mark.parametrize("value", [1e39, 1e-05, 1e16, float("nan"), float("inf"), "lots"])
def test_a_stat_the_save_would_write_oddly_is_refused(value):
    with pytest.raises(EditError, match="A stat must be"):
        shipeditor._stat_value(value)


def test_a_plain_stat_is_taken():
    assert shipeditor._stat_value("12.5") == 12.5 and shipeditor._stat_value(0) == 0.0
    assert shipeditor._stat_value(9999999999999998) == 9999999999999998.0


# --- a pasted stack's amount (CWE-1284) ---------------------------------------------------

@pytest.mark.parametrize("amount", [-5, 0, True, None, 2.5])
def test_a_stack_whose_amount_the_game_does_not_keep_is_not_pasted(amount):
    root = _root([_slot()])
    clip = _stacks(_slot())
    odd = itemclip.Stacks((itemclip.Stack(clip.stacks[0].node, "OXYGEN", "Substance", amount,
                                          9999, 0, 0),), "base", None, None)
    where = next(i.where for i in api.inventories_of(root) if i.field == "Inventory")
    with pytest.raises(EditError, match="amount the game does not keep"):
        itemclip.paste(root, where, (1, 0), odd, None, same_save=False, most=lambda *_a: 500)
    marks = itemclip.preview(api.inventories_of(root)[0], (1, 0), odd, None,
                             most=lambda *_a: 500)
    assert "not a whole number above 0" in marks[0][2]
    assert itemclip.paste(root, where, (1, 0), clip, None, same_save=False,
                          most=lambda *_a: 500).changes


# --- game tables from the game data ------------------------------------------------------------

def test_the_fabricator_s_colours_come_from_the_game_data_when_it_has_them():
    ship = SimpleNamespace(texture=[("^SHIP_FIGHT", "^PANELS")], kind_type="Fighter")
    words = [p for _w, p, _a in shipeditor.fabricator_slots(ship)]
    assert words == ["Undercoat", "Paint", "Paint"]                 # the 7.16 table
    data = _Data(rules_fabricator_colours={"Fighter|PANELS": {
        "slots": [["Paint", "Primary"], ["Metal", "Primary"], ["Paint", "Alternative1"]]}})
    assert [(p, a) for _w, p, a in shipeditor.fabricator_slots(ship, data)] == [
        ("Paint", "Primary"), ("Metal", "Primary"), ("Paint", "Alternative1")]
    odd = _Data(rules_fabricator_colours={"Fighter|PANELS": {"slots": "?"}})
    assert [p for _w, p, _a in shipeditor.fabricator_slots(ship, odd)] == words   # not its form


def test_the_name_colours_come_from_the_game_data_when_it_has_them():
    assert present.container_colour("<RED>Ores<>") == "#FF776F"
    data = _Data(rules_name_colours={"RED": {"colour": "#FF0000"}})
    assert present.container_colour("<red>Ores<>", data) == "#FF0000"
    assert present.container_colour("<TRA>Ores<>", data) is None   # only the data's styles


NEW_PROC = "MODELS/COMMON/SPACECRAFT/FIGHTERS/NEWSHIP_PROC.SCENE.MBIN"
SHIPS = _Data(assets_ships={FIGHTER: {"ship_class": "Fighter"},
                            GOLDEN: {"ship_class": "Fighter"}})


def test_a_model_the_game_data_does_not_know_named_as_the_fabricator_s_is_never_emptied():
    """A Fabricator model a game update adds is not in the 7.16 set; a newer
    save is changed, so its parts, perhaps its shape, are kept."""
    assert authentication.lost(NEW_PROC, PARTS)                     # no game data: as before
    assert not authentication.lost(NEW_PROC, PARTS, data=SHIPS)
    assert authentication.why_not(NEW_PROC, PARTS, data=SHIPS) == authentication.UNKNOWN_MODEL
    assert authentication.lost(GOLDEN, PARTS, data=SHIPS)           # a known model: as before
    named = fleet(named=True)
    named["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]["Resource"]["Filename"] = NEW_PROC
    root = testing.obfuscated(named)
    with pytest.raises(EditError, match="does not know"):
        authentication.restore(root, 1, data=SHIPS)
    assert authentication.restore(root, 1).changes                  # without the data: as before
    # the export's own flag, once it has one, names the Fabricator's models
    flagged = _Data(assets_ships={FIGHTER: {"fabricator": False}, NEW_PROC: {"fabricator": True}})
    assert authentication.fabricator_scenes(flagged) == {"NEWSHIP_PROC"}
    assert authentication.lost(FIGHTER, PARTS, data=flagged)


# --- an outfit's parts, by the game data's own table ---------------------------------------

def test_an_outfit_s_parts_are_checked_by_the_customisation_table_too(monkeypatch):
    from nms_savecraft import pictures
    monkeypatch.setattr(pictures, "known_parts", lambda data: frozenset())    # no pictures
    shared = share.read_outfit(_file())
    data = _Data(assets_customisation={"HEAD_B": {}})
    with pytest.raises(EditError, match=r"does not know \(TORSO_B\)"):
        share.import_outfit(shared, _outfit_root(a_save("Second")), slot=2, data=data)


# --- stacks put back from a draft --------------------------------------------------------------

def test_stacks_savecraft_makes_are_shaped_as_the_save_keeps_its_stacks():
    product = {"Type": {"InventoryType": "Product"}, "Id": "^CASING", "Amount": 1,
               "MaxAmount": 10, "Index": {"X": 0, "Y": 0}, "Extra": 4}
    root = _root([product, {**product, "Index": {"X": 1, "Y": 0}}, _slot(Index={"X": 2, "Y": 0})])
    made = json.loads(api.dumps_named({
        "Type": {"InventoryType": "Product"}, "Id": "^PART", "Amount": 2, "MaxAmount": 10,
        "DamageFactor": 0.0, "Index": {"X": 3, "Y": 0}}))
    (node,) = itemclip.shaped_stacks(root, [made], "Product")
    assert api.get(node, "Extra") == 4                      # every product here holds it
    assert api.get(node, "DamageFactor") is None            # this save keeps it on no stack
    assert list(node) == list(_stacks(product).stacks[0].node)


# --- an imported file's items -----------------------------------------------------------------

def test_a_file_of_another_version_holding_an_unknown_item_is_refused(world):  # noqa: F811
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["game"]["base_version"] = 4236
    slot = doc["entry"][share._key("Store")][share._key("Slots")][0]
    slot[share._key("Id")] = "^NOT_IN_GAME"
    shared = share.read_shared(json.dumps(doc).encode())
    with pytest.raises(EditError, match=r"multi-tool holds what this game version does not "
                                        r"know \(NOT_IN_GAME\)"):
        share.import_asset(shared, root_of(live, 2), upgrade=True, data=_Data())
    assert share.import_asset(shared, root_of(live, 2), upgrade=True,
                              data=_Data({"NOT_IN_GAME"})).changes
    assert share.import_asset(shared, root_of(live, 2)).changes     # one game's: as a paste


def test_another_editor_s_file_is_always_checked(world):  # noqa: F811
    live, _vault = world
    entry = tool("Lent", 11)
    entry["Store"]["Slots"][0]["Id"] = "^NOT_IN_GAME"
    foreign = share.read_foreign(json.dumps(entry).encode(), "Lent.wp0")
    with pytest.raises(EditError, match="does not know .NOT_IN_GAME."):
        share.import_foreign(foreign, root_of(live, 2), data=_Data())
    assert share.import_foreign(foreign, root_of(live, 2)).changes


# --- an outfit file's numbers (CWE-1284) ------------------------------------------------------

@pytest.mark.parametrize("change,words", [
    (lambda e: e.update(Scale=1e300), "size the game never gives"),
    (lambda e: e.update(Scale=0.5), "size the game never gives"),
    (lambda e: e["BoneScales"][0].update(Scale=5.0), "body shape outside"),
    (lambda e: e["Colours"][0].update(Colour=[2.0, 0.0, 0.0, 1.0]), "colour outside"),
])
def test_an_outfit_file_outside_the_game_s_range_is_refused(change, words):
    entry = look("HEAD_B", "TORSO_B")
    change(entry)
    with pytest.raises(EditError, match=words):
        share.read_outfit(_file(entry=_outfit_root(entry)))
    vykeen = look("HEAD_B")
    vykeen["Scale"] = 1.100000023841858                     # a Vy'keen's, as float32
    assert share.read_outfit(_file(entry=_outfit_root(vykeen))).look
