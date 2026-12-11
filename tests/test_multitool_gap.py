"""A multi-tool moved out of a save leaves no empty entry before filled ones (in the
game, Master's rack drew the multi-tools after the emptied slot with the active one's
look, "Only One Multi-Tool Available", and the game's next save dropped them). The game never
keeps such a gap (no save it wrote in our vault holds one; ship lists hold many): it reads its
multi-tools up to the first empty entry. So the later ones move down a place, ActiveMultioolIndex
with them, and the emptied entry goes to the end. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies

from .test_copies import empty_tool, tool


def save(name, tools, active=0, expedition=None):
    psd = {"ActiveMultioolIndex": active, "PrimaryShip": 0, "Multitools": tools,
           "ShipOwnership": [], "ShipUsesLegacyColours": []}
    root = {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": psd}}
    if expedition is not None:
        root["ActiveContext"] = "Main"
        root["ExpeditionContext"] = {"PlayerStateData": {
            "ActiveMultioolIndex": 0, "PrimaryShip": 0, "Multitools": expedition,
            "ShipOwnership": [], "ShipUsesLegacyColours": []}}
    return testing.obfuscated(root)


def applied(root, changes):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(changes))
    return api.parse_text(text)


def names(root, context="BaseContext"):
    psd = api.get(root, context, "PlayerStateData")
    return [api.get(t, "Name") or ("-" if not api.get(t, "Resource", "Filename") else "?")
            for t in api.items(psd, "Multitools")], api.get(psd, "ActiveMultioolIndex")


def tool_named(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "multitool" and a.name == name)


@pytest.mark.parametrize("active, after", [(0, 0), (3, 2)])
def test_a_multitool_moved_out_leaves_no_gap(active, after):
    source = save("Master", [tool("Held", 1), tool("Moved", 2), tool("Two", 3), tool("Three", 4),
                             tool("Four", 5), empty_tool()], active=active)
    target = save("Other", [tool("Theirs", 9)] + [empty_tool() for _ in range(5)])
    leave, arrive = copies.move_asset(source, tool_named(source, "Moved"), target)
    left = applied(source, leave.changes)
    assert names(left) == (["Held", "Two", "Three", "Four", "-", "-"], after)
    # the one in use is the one it was (by its seed), not another
    psd = api.get(left, "BaseContext", "PlayerStateData")
    held = api.items(psd, "Multitools")[after]
    assert api.get(held, "Name") == ["Held", "Moved", "Two", "Three", "Four"][active]
    got = applied(target, arrive.changes)
    assert names(got)[0][:2] == ["Theirs", "Moved"]


def test_a_multitool_moved_between_games_leaves_no_gap_either():
    root = save("Two", [tool("Held", 1), tool("Away", 2), tool("Stays", 3)] +
                [empty_tool() for _ in range(3)],
                expedition=[tool("Trip", 7)] + [empty_tool() for _ in range(5)])
    edit = copies.move_between_games(root, tool_named(root, "Away"), "expedition")
    got = applied(root, edit.changes)
    assert names(got) == (["Held", "Stays", "-", "-", "-", "-"], 0)
    assert names(got, "ExpeditionContext")[0][:2] == ["Trip", "Away"]
