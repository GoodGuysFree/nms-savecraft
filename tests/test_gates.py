"""What a change brings into a save that it has not unlocked: a move or copy into a save
that lacks the unlocks asks whether to unlock them. Made-up saves and game data; no real
dialog."""
from __future__ import annotations

import json

from nms_save_vault.core import api, testing

from nms_savecraft import gates, pictures
from nms_savecraft.edits import Edit

from .test_play_unlocks import data  # noqa: F401 - fixture


def look(*parts, textures=()):
    return {"DescriptorGroups": [f"^{p}" for p in parts], "PaletteID": "^", "Colours": [],
            "TextureOptions": [{"TextureOptionGroupName": f"^{g}", "TextureOptionName": f"^{o}"}
                               for g, o in textures],
            "BoneScales": [], "Scale": 1.0}


def ship(*tech):
    return {"Name": "S", "Inventory_TechOnly": {"Slots": [
        {"Id": f"^{t}", "Amount": 1} for t in tech]}}


def a_save(*, ships=(), known=(), tech=(), wears=(), preset="^", truck=None, engine=None,
           expedition=False):
    ccd = [{"SelectedPreset": preset, "CustomData": look(*wears)}] + [
        {"SelectedPreset": "^", "CustomData": dict(truck) if (truck and i == 9) else look()}
        for i in range(25)]
    psd = {"CharacterCustomisationData": ccd, "ShipOwnership": [ship(*s) for s in ships],
           "KnownSpecials": [f"^{k}" for k in known], "KnownTech": [f"^{t}" for t in tech]}
    if engine:
        psd["FreighterEngineEffect"] = engine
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


def test_what_a_save_uses_that_a_gate_may_hold_back(monkeypatch):
    monkeypatch.setattr(pictures, "preset_parts", lambda data, name: ["BHEAD_9"]
                        if name == "BUI_4" else [])
    root = a_save(ships=[("T_SHIP_RED", "HYPERDRIVE")], wears=("B",), engine="^BLACKHOLE",
                  truck=look("WHEELS", textures=[("VEHICLE_TRUCK", "1")]))
    refs = gates.referenced(psd_of(root), object())
    assert {("part", "B"), ("part", "WHEELS"), ("texture", ("VEHICLE_TRUCK", "1")),
            ("tech", "T_SHIP_RED"), ("tech", "HYPERDRIVE"), ("engine", "BLACKHOLE")} <= refs
    worn = gates.referenced(psd_of(a_save(preset="^BUI_4")), object())
    assert ("part", "BHEAD_9") in worn                     # a look built into the game, by name


def test_a_ship_copied_in_with_a_trail_the_save_lacks_needs_it(data):
    before = a_save()
    after = a_save(ships=[("T_SHIP_RED",)])
    (m,) = gates.brought(data, before, after, None)
    assert (m.id, m.list, m.tech, m.tech_list, m.context) == (
        "SHIP_RED", "KnownSpecials", "T_SHIP_RED", "KnownTech", "base")
    assert m.name == "Red Starship Trail"
    knows = a_save(ships=[("T_SHIP_RED",)], tech=["T_SHIP_RED"])
    assert gates.brought(data, a_save(tech=["T_SHIP_RED"]), knows, None) == []


def test_only_what_the_change_brings_is_asked_about(data):
    had = a_save(ships=[("T_SHIP_RED",)])               # the save used it before already
    assert gates.brought(data, had, a_save(ships=[("T_SHIP_RED",), ("T_SHIP_RED",)]), None) == []


def test_a_texture_and_a_part_unlocked_already_are_not_asked_about(data):
    truck = look(textures=[("VEHICLE_TRUCK", "1")])
    (m,) = gates.brought(data, a_save(), a_save(truck=truck), None)
    assert m.id == "TRUCK_PAINT02"
    assert gates.brought(data, a_save(known=["TRUCK_PAINT02"]),
                         a_save(known=["TRUCK_PAINT02"], truck=truck), None) == []
    account = testing.obfuscated({"UserSettingsData": {"UnlockedSpecials": ["^BUI_HEAD_7"]}})
    assert gates.brought(data, a_save(), a_save(wears=("B",)), account) == []


def test_the_unlock_goes_into_the_context_that_needs_it(data):
    before = a_save(expedition=True)
    after = a_save(expedition=True)
    exp = psd_of(after, "ExpeditionContext")
    api.items(exp, "ShipOwnership").append(api.items(psd_of(a_save(ships=[("T_SHIP_RED",)])),
                                                     "ShipOwnership")[0])
    (m,) = gates.brought(data, before, after, None)
    assert m.context == "expedition"
    done = applied(after, gates.unlock(after, [m]))
    assert api.items(psd_of(done, "ExpeditionContext"), "KnownSpecials") == ["^SHIP_RED"]
    assert api.items(psd_of(done, "ExpeditionContext"), "KnownTech") == ["^T_SHIP_RED"]
    assert api.items(psd_of(done), "KnownSpecials") == []


def test_only_changes_to_what_carries_a_look_or_a_ship_are_checked():
    assert gates.touches(Edit("x", (api.Replace(("BaseContext", "PlayerStateData",
                                                 "ShipOwnership", 0), b"{}"),)))
    assert gates.touches(Edit("x", (api.AddMember(("BaseContext", "PlayerStateData"),
                                                  "FreighterEngineEffect", b'"X"'),)))
    assert not gates.touches(Edit("x", (api.Replace(("BaseContext", "PlayerStateData",
                                                     "Units"), b"5"),)))
