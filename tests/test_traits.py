"""A companion's traits (user job 6, "customize: companion traits"): helpfulness, aggression and
independence, each from -1 to 1 (``Traits[0..2]``; on every real companion, 2026-11-10; the
order as NMSE names them)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits
from nms_savecraft.edits import EditError


def save(traits=(0.25, -0.5, 1.0)):
    pet = {"CreatureID": "^QUAD_PET", "CustomName": "Rex", "Traits": list(traits), "Scale": 1.0}
    empty = {"CreatureID": "^", "CustomName": "", "Traits": [0.0, 0.0, 0.0], "Scale": 1.0}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"Pets": [pet, empty]}}})


def rex(root):
    return next(a for a in api.assets_of(root) if a.kind == "companion")


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def test_a_companion_s_traits_are_read_by_name():
    root = save()
    assert edits.traits(root, rex(root)) == {"Helpfulness": 0.25, "Aggression": -0.5,
                                             "Independence": 1.0}


def test_traits_are_set_and_only_those_changed():
    root = save()
    edit = edits.set_traits(root, rex(root), {"Aggression": 0.75})
    assert edit.what == "set the aggression of 'Rex' to 0.75"
    after = applied(root, edit)
    pets = api.items(after, "BaseContext", "PlayerStateData", "Pets")
    assert api.items(pets[0], "Traits") == [0.25, 0.75, 1.0]


@pytest.mark.parametrize("wanted, why", [
    ({"Aggression": 1.5}, "from -1 to 1"),
    ({"Aggression": float("nan")}, "from -1 to 1"),
    ({"Mood": 0.5}, "not a trait"),
    ({}, "Nothing to change"),
])
def test_a_trait_out_of_the_game_s_range_is_refused(wanted, why):
    root = save()
    with pytest.raises(EditError, match=why):
        edits.set_traits(root, rex(root), wanted)


def test_a_companion_keeping_its_traits_in_another_shape_is_not_changed():
    root = save(traits=(0.1, 0.2))
    with pytest.raises(EditError, match="another shape"):
        edits.set_traits(root, rex(root), {"Aggression": 0.5})


# --- size (warn if too small or larger than the game normally allows; Scale is the whole size, kept as is on load, clamped to the species'
# range only at hatch) -------------------------------------------------------------------------

class _Data:
    def __init__(self, records):
        self.records = records

    def table(self, name):
        assert name == "assets.creatures"
        return self.records


DATA = _Data({"QUAD_PET": {"game": {"creaturedatatable": {"MinScale": 0.5, "MaxScale": 1.5}}}})


def test_a_companion_s_size_and_its_species_normal_range_are_read():
    root = save()
    assert edits.pet_size(root, rex(root)) == 1.0
    assert edits.normal_size(DATA, "^QUAD_PET") == (0.5, 1.5)
    assert edits.normal_size(DATA, "^NO_SUCH") is None
    assert edits.normal_size(None, "^QUAD_PET") is None
    # the egg species overrides the game data does not carry
    assert edits.normal_size(_Data({}), "^FLYINGSNAKE") == (0.3, 1.0)


def test_a_size_in_the_normal_range_is_set_without_a_question():
    root = save()
    edit = edits.set_traits(root, rex(root), {edits.SIZE: 1.25}, data=DATA)
    assert edit.what == "set the size of 'Rex' to 1.25" and not edit.ask
    pets = api.items(applied(root, edit), "BaseContext", "PlayerStateData", "Pets")
    assert api.get(pets[0], "Scale") == 1.25
    assert api.items(pets[0], "Traits") == [0.25, -0.5, 1.0]


@pytest.mark.parametrize("value, words", [(0.3, "smaller than the game makes"),
                                          (2.5, "larger than the game normally allows")])
def test_a_size_out_of_the_normal_range_asks_first(value, words):
    root = save()
    edit = edits.set_traits(root, rex(root), {edits.SIZE: value}, data=DATA)
    assert words in edit.ask and "0.5" in edit.ask and "1.5" in edit.ask


def test_traits_and_size_together_are_one_change():
    root = save()
    edit = edits.set_traits(root, rex(root), {"Aggression": 0.5, edits.SIZE: 1.0 + 0.5},
                            data=DATA)
    pets = api.items(applied(root, edit), "BaseContext", "PlayerStateData", "Pets")
    assert api.items(pets[0], "Traits") == [0.25, 0.5, 1.0] and api.get(pets[0], "Scale") == 1.5
    assert "size 1.5" in edit.what


@pytest.mark.parametrize("value", [0.05, 9.0, float("nan"), float("inf")])
def test_a_size_past_the_game_s_widest_limits_is_refused(value):
    root = save()
    with pytest.raises(EditError, match="from 0.1 to 8"):
        edits.set_traits(root, rex(root), {edits.SIZE: value}, data=DATA)
