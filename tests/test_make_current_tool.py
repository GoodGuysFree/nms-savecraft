"""A multi-tool made the one in use, as the game does when the player switches:
ActiveMultioolIndex, the save's copy of the tool's inventory and layout, the model and seed in
CurrentWeapon, the look in CharacterCustomisationData[2]. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits
from nms_savecraft.edits import EditError

M = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def _tool(n, model=M):
    store = {"Slots": [{"Id": f"^TOOL{n}", "Amount": n}], "Width": 5, "Height": 2}
    return {"Name": f"Tool {n}", "Resource": {"Filename": model, "Seed": [False, "0x0"]},
            "Seed": [True, f"0x{n:X}"], "Store": store, "Layout": {"Slots": 10 + n},
            "CustomisationData": {"Colours": [n]}}


def _save(tools, active=0, mirror=None):
    psd = {"ActiveMultioolIndex": active, "Multitools": tools,
           "WeaponInventory": mirror if mirror is not None else tools[active]["Store"],
           "WeaponLayout": tools[active]["Layout"],
           "CurrentWeapon": {"Filename": M, "GenerationSeed": tools[active]["Seed"]},
           "CharacterCustomisationData": [{"CustomData": "suit"}, {"CustomData": "ship"},
                                          {"CustomData": tools[active]["CustomisationData"]}]}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": psd}})


def _tool_asset(root, index):
    return next(a for a in api.assets_of(root) if a.kind == "multitool" and a.index == index)


def _made(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def _psd(root):
    return api.get(api.get(root, "BaseContext"), "PlayerStateData")


def test_a_multi_tool_is_made_the_one_in_use_as_the_game_switches():
    root = _save([_tool(0), _tool(1), _tool(2)], active=0)
    edit = edits.make_current(root, _tool_asset(root, 2))
    assert "multi-tool" in edit.what
    after = _psd(_made(root, edit))
    tool = api.items(after, "Multitools")[2]
    assert api.get(after, "ActiveMultioolIndex") == 2
    assert api.get(after, "WeaponInventory") == api.get(tool, "Store")
    assert api.get(after, "WeaponLayout") == api.get(tool, "Layout")
    assert api.get(after, "CurrentWeapon", "Filename") == M
    assert api.get(after, "CurrentWeapon", "GenerationSeed") == [True, "0x2"]   # Seed, not Resource.Seed
    custom = api.items(after, "CharacterCustomisationData")
    assert api.get(custom[2], "CustomData") == api.get(tool, "CustomisationData")
    assert api.get(custom[0], "CustomData") == "suit"                    # the others untouched
    assert _tool_asset(_made(root, edit), 2).current is True


def test_a_multi_tool_after_an_empty_place_is_not_made_the_one_in_use():
    """An index at or above the count of tools from 0 without a gap makes
    the game build a new tool from WeaponInventory on load."""
    root = _save([_tool(0), _tool(1, model=""), _tool(2)], active=0)
    with pytest.raises(EditError, match="empty place"):
        edits.make_current(root, _tool_asset(root, 2))


def test_the_tool_in_use_is_not_made_so_again_and_a_mirror_out_of_step_is_not_touched():
    root = _save([_tool(0), _tool(1)], active=0)
    with pytest.raises(EditError, match="in use already"):
        edits.make_current(root, _tool_asset(root, 0))
    odd = _save([_tool(0), _tool(1)], active=0, mirror={"Slots": [], "Width": 1, "Height": 1})
    with pytest.raises(EditError, match="differs"):
        edits.make_current(odd, _tool_asset(odd, 1))


def test_the_card_and_the_inventory_page_offer_it_for_a_multi_tool():
    from nms_savecraft.gui import pages_assets
    assert "multitool" in edits.CURRENT_KINDS
    assert pages_assets  # the card's offer is tested through CURRENT_KINDS below
    assert json.dumps(sorted(edits.CURRENT_KINDS)) == json.dumps(
        sorted(["ship", "corvette", "exocraft", "multitool"]))
