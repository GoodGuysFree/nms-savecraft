"""A file's asset is checked at every level against the save it goes into (shared files
used to be checked to their second level only): a value of a kind
the save never holds under that name there (a number where it keeps text, a list where it
keeps a dict) refuses the file, naming the field as the Raw view does. Where the save holds a
field both ways (an empty slot's number, a filled one's text), either goes. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_copies import root_of, world  # noqa: F401 - the fixture
from .test_share import _k, exported, import_into_target


def _keyed(node):
    return json.loads(api.dumps_named(node))


def test_kinds_are_known_per_field_and_parent():
    root = _keyed({"A": {"Name": "x", "Seed": [True, "0x1"]}, "B": {"Name": 3}})
    held = share.kinds(root)
    assert held[(_k("A"), _k("Name"))] == {"text"}
    # a whole number, a fraction and 64-bit text told apart (CWE-704)
    assert held[(_k("B"), _k("Name"))] == {"int"}
    assert held[(_k("Seed"), "[]")] == {"bool", "hex"}             # "0x1": 64-bit text


def test_a_value_of_a_kind_the_save_never_holds_there_is_found_at_any_depth():
    held = share.kinds(_keyed({"A": {"B": {"C": {"D": 1}}}}))
    assert share.odd_field(_keyed({"B": {"C": {"D": 2}}}), _k("A"), held) is None
    assert share.odd_field(_keyed({"B": {"C": {"D": "two"}}}), _k("A"), held) == _k("D")
    assert share.odd_field(_keyed({"B": {"C": [1]}}), _k("A"), held) == _k("C")
    # a field the save holds nothing under: the other checks decide
    assert share.odd_field(_keyed({"B": {"E": "x"}}), _k("A"), held) is None
    # null stands for anything
    assert share.odd_field(_keyed({"B": {"C": {"D": None}}}), _k("A"), held) is None


def test_a_ship_file_holding_a_wrong_kind_deep_inside_is_refused_naming_it(world, monkeypatch):
    live, vault = world
    doc = json.loads(exported(live, "ship", "Old"))
    seed = doc["entry"][_k("Resource")][_k("Seed")]   # [true, "0x60"]: true/false and text
    seed[1] = {"oops": 1}
    monkeypatch.setattr(share, "FIELD_NAMES", lambda key: {_k("Seed"): "Seed"}.get(key, key))
    with pytest.raises(EditError, match="holds its Seed as another kind of value"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


def test_a_sound_ship_file_still_goes_in(world):
    live, vault = world
    with testing.game_closed():
        import_into_target(live, vault, exported(live, "ship", "Old"))


def test_a_number_written_as_text_is_a_number():
    """The game writes a 64-bit value as a number while it fits and as
    "0x..." text past that, and an empty slot holds 0 there: a save whose companion slots are
    all empty refused every companion file for its seed."""
    held = share.kinds(_keyed({"Pets": [{"SpeciesSeed": 0}]}))
    assert share.odd_field(_keyed({"SpeciesSeed": "0x9F3A55E1C2B4D601"}), _k("Pets"), held) is None
    # the game writes a number or "0x..." text there, never digits as text (CWE-704: text
    # went into whole-number fields)
    assert share.odd_field(_keyed({"SpeciesSeed": "12345"}), _k("Pets"), held) == _k("SpeciesSeed")
    assert share.odd_field(_keyed({"SpeciesSeed": "a dog"}), _k("Pets"), held) == _k("SpeciesSeed")


def test_empty_text_stands_for_anything():
    """An empty song slot's author is "", a filled one's its account number (all digits)."""
    held = share.kinds(_keyed({"Songs": [{"Author": ""}]}))
    assert share.odd_field(_keyed({"Author": "76561198000000001"}), _k("Songs"), held) is None
