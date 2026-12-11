"""The player's look from another save (customize): the look the player wears
(``CharacterCustomisationData[0]``), and the six saved outfits with their names (``Outfits``,
``OutfitNames``), the shapes every real save keeps (2026-11-10)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import appearance
from nms_savecraft.edits import EditError


def look(parts):
    return {"DescriptorGroups": list(parts), "PaletteID": "^", "Colours": [], "TextureOptions": [],
            "BoneScales": [], "Scale": 1.0}


def save(parts, outfit_parts, names):
    ccd = [{"SelectedPreset": "^", "CustomData": look(parts)}] + [
        {"SelectedPreset": "^", "CustomData": look([])} for _ in range(25)]
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "CharacterCustomisationData": ccd, "Outfits": [look(p) for p in outfit_parts],
        "OutfitNames": list(names)}}})


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def worn(root):
    ccd = api.items(root, "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    return api.items(ccd[0], "CustomData", "DescriptorGroups")


def test_the_look_the_player_wears_comes_from_another_save():
    source = save(["^HELMET_A"], [["^X"]] * 6, ["Best"] + [""] * 5)
    target = save(["^HELMET_B"], [["^Y"]] * 6, ["Mine"] + [""] * 5)
    after = applied(target, appearance.take_look(source, target, "Main"))
    assert worn(after) == ["^HELMET_A"]
    psd = api.get(after, "BaseContext", "PlayerStateData")
    assert api.items(psd, "OutfitNames")[0] == "Mine"              # outfits stay
    ccd = api.items(psd, "CharacterCustomisationData")
    assert api.items(ccd[3], "CustomData", "DescriptorGroups") == []    # a ship's look stays


def test_the_saved_outfits_come_too_when_asked():
    source = save(["^HELMET_A"], [["^X"]] * 6, ["Best"] + [""] * 5)
    target = save(["^HELMET_B"], [["^Y"]] * 6, ["Mine"] + [""] * 5)
    edit = appearance.take_look(source, target, "Main", outfits=True)
    assert "outfits" in edit.what and "replaced" in edit.ask
    assert not appearance.take_look(source, target, "Main").ask      # the look alone: no ask
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "OutfitNames")[0] == "Best"
    assert api.items(api.items(psd, "Outfits")[0], "DescriptorGroups") == ["^X"]


def vehicles(freighter_part, skiff_part, model="MODELS/FREIGHTER_PROC.SCENE.MBIN"):
    root = save(["^P"], [["^X"]] * 6, [""] * 6)
    psd = api.get(root, "BaseContext", "PlayerStateData")
    ccd = api.items(psd, "CharacterCustomisationData")
    named = testing.obfuscated({"SelectedPreset": "^", "CustomData": look([freighter_part])})
    ccd[appearance.FREIGHTER] = named
    ccd[appearance.SKIFF] = testing.obfuscated({"SelectedPreset": "^",
                                                "CustomData": look([skiff_part])})
    psd[next(iter(testing.obfuscated({"CurrentFreighter": 0})))] = testing.obfuscated(
        {"Filename": model, "Seed": [True, "0x1"]})
    return root


def place_parts(root, place):
    ccd = api.items(root, "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    return api.items(ccd[place], "CustomData", "DescriptorGroups")


def test_the_freighter_s_look_comes_from_a_freighter_of_its_kind_only():
    source, target = vehicles("^RED", "^S1"), vehicles("^BLUE", "^S2")
    after = applied(target, appearance.take_vehicle_look(source, target, "Main", "freighter"))
    assert place_parts(after, appearance.FREIGHTER) == ["^RED"]
    assert place_parts(after, appearance.SKIFF) == ["^S2"] and worn(after) == ["^P"]
    other = vehicles("^RED", "^S1", model="MODELS/CAPITALFREIGHTER_PROC.SCENE.MBIN")
    with pytest.raises(EditError, match="same kind of freighter"):
        appearance.take_vehicle_look(other, target, "Main", "freighter")


def test_the_skiff_s_look_comes_from_another_save():
    source, target = vehicles("^RED", "^S1"), vehicles("^BLUE", "^S2")
    edit = appearance.take_vehicle_look(source, target, "Main", "skiff")
    assert "skiff" in edit.what
    after = applied(target, edit)
    assert place_parts(after, appearance.SKIFF) == ["^S1"]
    assert place_parts(after, appearance.FREIGHTER) == ["^BLUE"]


def test_a_look_alike_already_or_of_another_shape_is_refused():
    same = save(["^HELMET_A"], [["^X"]] * 6, [""] * 6)
    with pytest.raises(EditError, match="already"):
        appearance.take_look(same, same, "Main")
    odd = save(["^HELMET_A"], [["^X"]] * 5, [""] * 5)
    with pytest.raises(EditError, match="another shape"):
        appearance.take_look(odd, save(["^B"], [["^Y"]] * 6, [""] * 6), "Main", outfits=True)
