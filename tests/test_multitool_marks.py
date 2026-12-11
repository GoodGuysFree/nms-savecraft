"""After a multi-tool was removed, the change dots on the multi-tools after it sat one tool off. A
multi-tool that leaves its save, or one whose Store a change empties, closes up the list in one edit
of the whole ``Multitools`` list (multitools.py: the game drops a tool past a gap); the marks of the
changes held before it named the later tools by their old places, and stayed there. Made-up
saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, writer
from nms_savecraft import inventory_edits as ie
from nms_savecraft.saveindex import Place

from .test_copies import empty_tool, tool

TOOLS = ("BaseContext", "PlayerStateData", "Multitools")


def _two_items(name, seed):
    """A multi-tool with two items in its Store: one taken out leaves it counted."""
    t = tool(name, seed)
    first = t["Store"]["Slots"][0]
    t["Store"] = dict(t["Store"], Slots=[first, dict(first, Index={"X": 1, "Y": 0})])
    return t


def _save(name, tools, active=0):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "ActiveMultioolIndex": active, "PrimaryShip": 0,
        "Multitools": tools, "ShipOwnership": [], "ShipUsesLegacyColours": []}}}


@pytest.fixture
def two(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save("Main", [tool("Ash", 1), tool("Birch", 2),
                                                     tool("Cedar", 3), _two_items("Dune", 4),
                                                     empty_tool()], active=3),
                             name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _save("Store", [tool("Elm", 5), empty_tool(),
                                                      empty_tool()]),
                             name="Store", saved_at=1_790_000_100)
    with testing.game_closed():
        yield Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A")


def _tool(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "multitool" and a.name == name)


def _hold(store, place, build):
    _edit, made = writer.make_held(store, place, build)
    store.hold(made)


def _move_out(store, one, other, name):
    _edit, made = writer.make_held_move(
        store, one, other, lambda s, t: copies.move_asset(s, _tool(s, name), t, "base"),
        carries=None)
    store.hold(made)


def _named(marks, place):
    return {m for p, m in marks if p == place and m[:1] != (held.CELL,)}


def test_f2_a_rename_s_mark_follows_its_tool_when_one_before_it_leaves(two):
    one, other = two
    store = held.Held()
    _hold(store, one, lambda root: edits.rename(root, _tool(root, "Cedar"), "Cypress"))
    _move_out(store, one, other, "Ash")
    assert [a.name for a in api.assets_of(store.root(one)) if a.kind == "multitool"][:3] == [
        "Birch", "Cypress", "Dune"]
    _newest, older = store.marks()
    renamed = {m for m in _named(older, one) if m[:len(TOOLS)] == TOOLS and len(m) > len(TOOLS)}
    assert renamed and all(m[len(TOOLS)] == 1 for m in renamed), renamed


def test_f2_a_cell_mark_follows_its_tool_when_one_before_it_leaves(two):
    one, other = two
    store = held.Held()

    def take_out(root):
        dune = _tool(root, "Dune")
        inv = next(i for i in api.inventories_of(root) if tuple(i.where)[:len(TOOLS) + 1]
                   == TOOLS + (dune.index,))
        slot = next(s for s in inv.slots if s.x == 1)
        return ie.delete(root, ie.SlotRef(tuple(inv.where), slot.number, slot.item, slot.x,
                                          slot.y))
    _hold(store, one, take_out)
    _move_out(store, one, other, "Birch")
    _newest, older = store.marks()
    cells = {m for p, m in older if p == one and m[:1] == (held.CELL,)}
    assert cells and all(m[1:1 + len(TOOLS) + 1] == TOOLS + (2,) for m in cells), cells


def test_f2_a_mark_of_the_tool_that_left_is_gone_and_no_other_tool_takes_it(two):
    one, other = two
    store = held.Held()
    _hold(store, one, lambda root: edits.rename(root, _tool(root, "Ash"), "Aspen"))
    _move_out(store, one, other, "Aspen")
    _hold(store, other, lambda root: edits.rename_save(root, "Kept"))   # the move: older now
    _newest, older = store.marks()
    named = {m for m in _named(older, one) if m[:len(TOOLS)] == TOOLS and len(m) > len(TOOLS)
             and m[len(TOOLS) + 1:] == ("Name",)}
    assert not named, named


# --- regression tests ---


def test_twins_that_cannot_be_told_apart_lose_their_marks_not_swap_them():
    """Two multi-tools alike in every byte, one of them leaving: which one went cannot be
    told, so neither's marks follow (none is put on the wrong tool); one alike in number
    before and after keeps its order."""
    from nms_save_vault.core import api as core_api
    a, x, b, e = ({"Name": n} for n in "AXBE")
    before = testing.obfuscated({"Multitools": [a, x, b, dict(x), e]})
    after = testing.obfuscated({"Multitools": [a, b, dict(x), e, dict(e)]})
    (found,) = held._renumbering([core_api.Replace(("Multitools",), b"[]")], lambda: before,
                                 lambda: after)
    assert found == (("Multitools",), (0, None, 1, None, 3))
    before = testing.obfuscated({"Multitools": [a, x, dict(x), e]})
    after = testing.obfuscated({"Multitools": [dict(x), a, dict(x), e]})    # both twins stay
    (found,) = held._renumbering([core_api.Replace(("Multitools",), b"[]")], lambda: before,
                                 lambda: after)
    assert found == (("Multitools",), (1, 0, 2, 3))
