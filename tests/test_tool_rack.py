"""The multi-tool rack storage (cold storage a player reaches from a multi-tool rack built on
any base): one list of 18 per game, shared by every rack. Store a multi-tool,
take it out, delete one; both lists kept dense as the game keeps them. Made-up saves."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import testing

from nms_savecraft import multitools, toolrack
from nms_savecraft.edits import EditError

from .test_copies import empty_tool, tool
from .test_corvettes import K, applied


def _stored(name, seed, items=1):
    r = copy.deepcopy(toolrack.EMPTY_RECORD)
    t = tool(name, seed)
    if not items:
        t["Store"] = dict(t["Store"], Slots=[])
    r["MultitoolData"] = t
    r["ArchivedName"], r["WeaponClass"] = name, {"WeaponStatClass": "Rifle"}
    r["ArchivedInventoryClass"] = {"InventoryClass": "A"}
    return r


def _save(tools=None, active=0, stored=()):
    tools = tools if tools is not None else [tool("A", 1), tool("B", 2), tool("C", 3),
                                             empty_tool(), empty_tool(), empty_tool()]
    psd = {"ActiveMultioolIndex": active, "Multitools": tools,
           toolrack.LIST: list(stored) + [copy.deepcopy(toolrack.EMPTY_RECORD)
                                          for _ in range(toolrack.SIZE - len(stored))]}
    return testing.obfuscated({"CommonStateData": {"SaveName": "Main"},
                               "BaseContext": {"PlayerStateData": psd}})


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def _names(root):
    return [t.get(K("Name")) for t in _psd(root)[K("Multitools")] if multitools.filled(t)]


def _types(model, seed):
    return "Royal"


def test_an_empty_rack_reads_as_none():
    rack = toolrack.rack_of(_save())
    assert rack.records == () and rack.size == 18 and not rack.gap


def test_a_tool_goes_into_the_rack_whole_and_the_rest_close_up():
    root = _save(active=2, stored=[_stored("Kept", 9)])
    edit = toolrack.store(root, 0, shown_name="A", type_of=_types)
    assert edit.what == "store the multi-tool 'A' in the rack" and not edit.ask
    after = applied(root, edit)
    rack = toolrack.rack_of(after)
    assert [(r.at, r.name, r.weapon_class) for r in rack.records] == [
        (0, "Kept", "Rifle"), (1, "A", "Royal")]
    record = _psd(after)[K(toolrack.LIST)][1]
    assert record[K("MultitoolData")] == _psd(root)[K("Multitools")][0]   # whole, unchanged
    assert _names(after) == ["B", "C"]
    assert _psd(after)[K("Multitools")][0][K("Name")] == "B"             # no gap
    assert len(_psd(after)[K("Multitools")]) == 6
    assert _psd(after)[K("ActiveMultioolIndex")] == 1                    # follows its tool


def test_the_tool_in_use_stays():
    with pytest.raises(EditError, match="in use"):
        toolrack.store(_save(active=1), 1)


def test_an_empty_slot_and_the_only_tool_are_refused():
    with pytest.raises(EditError, match="empty"):
        toolrack.store(_save(), 4)
    alone = _save(tools=[tool("A", 1), empty_tool()], active=0)
    with pytest.raises(EditError, match="in use|only"):
        toolrack.store(alone, 0)


def test_a_full_rack_says_so():
    root = _save(stored=[_stored(f"S{n}", 0x100 + n) for n in range(18)])
    with pytest.raises(EditError, match="full"):
        toolrack.store(root, 1)


def test_a_rack_with_a_gap_is_left_alone():
    stored = [_stored("A", 9), copy.deepcopy(toolrack.EMPTY_RECORD), _stored("B", 10)]
    root = _save(stored=stored)
    assert toolrack.rack_of(root).gap
    for make in (lambda: toolrack.store(root, 1), lambda: toolrack.take_out(root, 0),
                 lambda: toolrack.delete(root, 2)):
        with pytest.raises(EditError, match="empty place"):
            make()


def test_a_tool_comes_back_after_the_others_and_the_rack_closes_up():
    root = _save(stored=[_stored("X", 9), _stored("Y", 10), _stored("Z", 11)])
    edit = toolrack.take_out(root, 1)
    assert edit.what == "take 'Y' out of the multi-tool rack"
    after = applied(root, edit)
    assert _names(after) == ["A", "B", "C", "Y"]
    assert [r.name for r in toolrack.rack_of(after).records] == ["X", "Z"]
    assert not toolrack.rack_of(after).gap and _psd(after)[K("ActiveMultioolIndex")] == 0


def test_six_tools_already_says_so():
    root = _save(tools=[tool(n, i + 1) for i, n in enumerate("ABCDEF")],
                 stored=[_stored("X", 9)])
    with pytest.raises(EditError, match="6 multi-tools already"):
        toolrack.take_out(root, 0)


def test_one_the_game_would_drop_stays_in_the_rack():
    root = _save(stored=[_stored("Bare", 9, items=0)])
    with pytest.raises(EditError, match="nothing in its Store"):
        toolrack.take_out(root, 0)


def test_delete_asks_and_closes_up():
    root = _save(stored=[_stored("X", 9), _stored("Y", 10)])
    edit = toolrack.delete(root, 0)
    assert "'X'" in edit.ask and "Undo" in edit.ask
    after = applied(root, edit)
    assert [r.name for r in toolrack.rack_of(after).records] == ["Y"]
    assert len(_psd(after)[K(toolrack.LIST)]) == 18


def test_the_last_record_of_a_full_rack_leaves_an_empty_one():
    root = _save(tools=[tool("A", 1)] + [empty_tool() for _ in range(5)],
                 stored=[_stored(f"S{n}", 0x100 + n) for n in range(18)])
    after = applied(root, toolrack.take_out(root, 17))
    rack = toolrack.rack_of(after)
    assert len(rack.records) == 17 and rack.size == 18 and not rack.gap


def test_stored_then_taken_out_is_the_same_tool():
    root = _save(active=0)
    after = applied(root, toolrack.store(root, 2, shown_name="C"))
    back = applied(after, toolrack.take_out(after, 0))
    assert _psd(back)[K("Multitools")][2] == _psd(root)[K("Multitools")][2]
    assert toolrack.rack_of(back).records == ()


def test_a_save_without_rack_storage_says_so():
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "Multitools": [tool("A", 1), tool("B", 2)]}}})
    assert toolrack.rack_of(root).size == 0
    with pytest.raises(EditError, match="no multi-tool rack storage"):
        toolrack.store(root, 1)
