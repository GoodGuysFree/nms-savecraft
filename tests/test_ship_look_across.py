"""Customize: a ship takes the look of a ship of its model in another save (the other save
is only read). Within one save it stays as it was (G24)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies
from nms_savecraft.edits import EditError

from .test_copies import look, save, ship, tool


def with_looks(root, painted: dict, colours):
    looks = [look() for _ in range(26)]
    for slot_no, colour in painted.items():
        chosen = look(chosen=True)
        chosen["CustomData"]["Colours"][0]["Colour"] = colour
        looks[copies.look_index(slot_no)] = chosen
    root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = looks
    root["BaseContext"]["PlayerStateData"]["ShipUsesLegacyColours"] = colours
    return testing.obfuscated(root)


def ships(root):
    return [a for a in api.assets_of(root) if a.kind == "ship"]


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def worn(root, slot):
    looks = api.items(root, "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    return api.items(looks[copies.look_index(slot)], "CustomData", "Colours")


def test_a_ship_takes_the_look_of_a_ship_of_its_model_in_another_save():
    red = [0.9, 0.1, 0.1, 1.0]
    source = with_looks(save("Other", [tool("T", 7)], [ship("Home", seed=0x70), ship("Painted")],
                             [False, True]), {1: red}, [False, True])
    target = with_looks(save("Mine", [tool("T", 7)], [ship("Plain")], [False]), {}, [False])
    plain, painted = ships(target)[0], ships(source)[1]
    edit = copies.take_look(target, plain, painted, source=source, source_name="Other")
    assert "'Painted' of 'Other'" in edit.what
    after = applied(target, edit)
    assert api.get(worn(after, 0)[0], "Colour") == red
    assert api.items(after, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours") == [True]
    assert ships(applied(target, edit))[0].name == "Plain"        # only its look changes


def _seed(root, i):
    return api.get(api.items(root, "BaseContext", "PlayerStateData", "ShipOwnership")[i],
                   "Resource", "Seed")


def test_the_shape_comes_with_the_seed():
    """A fighter took the other's colours but kept its shape. In the game data, a ship never
    customised (no parts chosen) is shaped and painted by its seed; route A: the donor's seed and
    colour flag, the look left as the donor's."""
    source = with_looks(save("Other", [tool("T", 7)], [ship("Donor", seed=0xF1ED)], [False]),
                        {}, [False])
    target = with_looks(save("Mine", [tool("T", 7)], [ship("", seed=0xA547)], [True]), {}, [True])
    edit = copies.take_look(target, ships(target)[0], ships(source)[0], source=source,
                            source_name="Other", name="Gleaming Spire DX4")
    after = applied(target, edit)
    assert _seed(after, 0) == [True, "0xF1ED"]
    assert api.items(after, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours") == [False]
    # its own made-up name is kept: the seed would bring the donor's
    assert ships(after)[0].name == "Gleaming Spire DX4"
    assert copies.LOOK_WARNING in edit.ask and edit.ask.endswith("Put it in?")


def test_a_named_ship_keeps_its_name_and_the_same_seed_is_no_change():
    source = with_looks(save("Other", [tool("T", 7)], [ship("Donor", seed=0xF1ED)], [False]),
                        {}, [False])
    target = with_looks(save("Mine", [tool("T", 7)], [ship("Mine", seed=0xA547)], [False]), {},
                        [False])
    after = applied(target, copies.take_look(target, ships(target)[0], ships(source)[0],
                                             source=source, name="Ignored"))
    assert ships(after)[0].name == "Mine" and _seed(after, 0) == [True, "0xF1ED"]
    with pytest.raises(EditError, match="already"):
        copies.take_look(after, ships(after)[0], ships(source)[0], source=source)


def test_a_ship_of_another_model_in_another_save_is_refused():
    source = with_looks(save("Other", [tool("T", 7)], [ship("Odd", "MODELS/OTHER.SCENE.MBIN")],
                             [False]), {}, [False])
    target = with_looks(save("Mine", [tool("T", 7)], [ship("Plain")], [False]), {}, [False])
    with pytest.raises(EditError, match="same model"):
        copies.take_look(target, ships(target)[0], ships(source)[0], source=source)
