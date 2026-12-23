"""Copy and paste of item stacks: the rules, no Tk (user need 26: Ctrl+click picks several
stacks, Ctrl+V pastes them keeping their arrangement, Ctrl+Shift+V into empty slots, and a paste
is never invalid): copy several stacks, paste them
keeping their arrangement into empty open slots, or into the empty slots in order; anything
that does not fit is refused with why and nothing is pasted). Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft import itemclip
from nms_savecraft.edits import EditError

from .test_items import inventory, slot

SHIP_MODEL = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def _inv(*slots, width=5, height=2):
    inv = inventory(*slots)
    inv["Width"], inv["Height"] = width, height
    inv["ValidSlotIndices"] = [{"X": x, "Y": y} for y in range(height) for x in range(width)]
    return inv


def _root(exosuit, cargo=None):
    psd = {"UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0, "Inventory": exosuit,
           "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP_MODEL,
                                                            "Seed": [True, "0x51"]},
                              "Inventory": cargo if cargo is not None else _inv(),
                              "Inventory_TechOnly": _inv()}]}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd}})


def _where(root, owner="exosuit", field="Inventory"):
    return next(i.where for i in api.inventories_of(root) if i.owner == owner and i.field == field)


def _pasted(edit, root=None, where=None) -> dict:
    """(x, y) -> (item, amount, max) of each stack the edit puts in: its one change sets the
    slots list whole, every slot there before kept as it was, the new ones after them."""
    (change,) = edit.changes
    assert isinstance(change, api.Replace) and change.where[-1] == "Slots"
    nodes = json.loads(change.raw)
    before = []
    if root is not None:
        before = ie._node(root, tuple(where) + ("Slots",))
        assert nodes[:len(before)] == json.loads(api.dumps(before))    # kept as they were
    out = {}
    for node in nodes[len(before):]:
        out[(api.get(node, "Index", "X"), api.get(node, "Index", "Y"))] = (
            str(api.get(node, "Id")).lstrip("^"), api.get(node, "Amount"),
            api.get(node, "MaxAmount"))
    return out


SOURCE = _inv(slot("OXYGEN", 250, 0), slot("CARBON", 100, 1), slot("FERRITE", 40, 0, 1))


def _clip(root, cells=((0, 0), (1, 0), (0, 1))):
    return itemclip.copy_stacks(root, _where(root), list(cells), None)


def test_copy_keeps_the_stacks_and_their_arrangement():
    root = _root(SOURCE)
    clip = _clip(root, [(1, 0), (0, 1), (0, 0)])
    assert [(s.item, s.amount, s.dx, s.dy) for s in clip.stacks] == [
        ("OXYGEN", 250, 0, 0), ("CARBON", 100, 1, 0), ("FERRITE", 40, 0, 1)]
    assert clip.context == "base"


def test_empty_cells_picked_are_left_out_and_none_but_them_is_refused():
    root = _root(SOURCE)
    assert len(_clip(root, [(0, 0), (4, 1)]).stacks) == 1
    with pytest.raises(EditError, match="Pick"):
        _clip(root, [(4, 1)])


def test_copy_refuses_an_egg_and_a_damaged_slot_but_takes_technology():
    """Technology is copied too (tests/test_tech_copy.py); a damaged slot's placeholder is
    not."""
    egg = slot("EGG1", 1, 2, kind="Product")
    tech = slot("LAUNCHER", 100, 3, kind="Technology")
    damaged = slot("SHIPSLOT_DMG3", 1, 4, kind="Technology")
    root = _root(_inv(slot("OXYGEN", 250, 0), egg, tech, damaged))
    skipped = []                         # among others: left out, and said (GGF 2026-12-23)
    assert [s.item for s in itemclip.copy_stacks(root, _where(root), [(0, 0), (2, 0)], None,
                                                 skipped).stacks] == ["OXYGEN"]
    assert skipped and "egg" in skipped[0][1]
    with pytest.raises(EditError, match="egg"):
        _clip(root, [(2, 0)])
    assert [s.item for s in _clip(root, [(3, 0)]).stacks] == ["LAUNCHER"]
    with pytest.raises(EditError, match="damaged slot"):
        _clip(root, [(4, 0)])


def test_paste_keeps_the_arrangement_from_the_cell_chosen():
    root = _root(SOURCE)
    edit = itemclip.paste(root, _where(root, "ship"), (2, 0), _clip(root), None,
                          same_save=False, most=lambda *a: 9999)
    assert {xy: v[:2] for xy, v in _pasted(edit).items()} == {
        (2, 0): ("OXYGEN", 250), (3, 0): ("CARBON", 100), (2, 1): ("FERRITE", 40)}
    assert all(v[2] == 9999 for v in _pasted(edit).values())     # the target's limit
    assert "3 stacks" in edit.what


def test_paste_into_empty_slots_fills_them_in_order():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 0)))
    edit = itemclip.paste(root, _where(root, "ship"), None, _clip(root), None, same_save=False,
                          empty_only=True, most=lambda *a: 9999)
    assert {xy: v[0] for xy, v in _pasted(edit, root, _where(root, "ship")).items()} == {
        (1, 0): "OXYGEN", (2, 0): "CARBON", (3, 0): "FERRITE"}


def test_paste_onto_a_stack_is_refused_and_nothing_is_pasted():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 3)))
    with pytest.raises(EditError, match="holds a stack"):
        itemclip.paste(root, _where(root, "ship"), (2, 0), _clip(root, [(0, 0), (1, 0)]), None,
                       same_save=False, most=lambda *a: 9999)


def test_paste_past_the_open_slots_is_refused():
    root = _root(SOURCE)
    with pytest.raises(EditError, match="not open"):
        itemclip.paste(root, _where(root, "ship"), (4, 0), _clip(root, [(0, 0), (1, 0)]), None,
                       same_save=False, most=lambda *a: 9999)


def test_not_enough_empty_slots_is_refused():
    full = _inv(*[slot("SODIUM", 5, x, y) for y in range(2) for x in range(5) if (x, y) != (4, 1)])
    root = _root(SOURCE, full)
    with pytest.raises(EditError, match="empty slot"):
        itemclip.paste(root, _where(root, "ship"), None, _clip(root, [(0, 0), (1, 0)]), None,
                       same_save=False, empty_only=True, most=lambda *a: 9999)


def test_a_technology_inventory_takes_no_items():
    root = _root(SOURCE)
    with pytest.raises(EditError, match="technology"):
        itemclip.paste(root, _where(root, "ship", "Inventory_TechOnly"), (0, 0),
                       _clip(root, [(0, 0)]), None, same_save=False, most=lambda *a: 9999)


def test_a_stack_bigger_than_the_target_allows_is_refused():
    root = _root(_inv(slot("OXYGEN", 5000, 0)))
    with pytest.raises(EditError, match="fit"):
        itemclip.paste(root, _where(root, "ship"), (0, 0), _clip(root, [(0, 0)]), None,
                       same_save=False, most=lambda *a: 250)


def test_an_unknown_limit_is_refused():
    """Neither the target nor the stack (no limit of its own) tells how many fit."""
    nolimit = slot("OXYGEN", 250, 0)
    nolimit["MaxAmount"] = 0
    root = _root(_inv(nolimit))
    with pytest.raises(EditError, match="how many"):
        itemclip.paste(root, _where(root, "ship"), (0, 0), _clip(root, [(0, 0)]), None,
                       same_save=False, most=lambda *a: None)


def test_in_the_same_save_a_seeded_item_asks_first():
    root = _root(_inv(slot("UP_LASER#12345", 1, 0, kind="Product")))
    edit = itemclip.paste(root, _where(root, "ship"), (0, 0), _clip(root, [(0, 0)]), None,
                          same_save=True, most=lambda *a: 1)
    assert edit.ask                                     # the same item twice: asked first
    other = itemclip.paste(root, _where(root, "ship"), (0, 0), _clip(root, [(0, 0)]), None,
                           same_save=False, most=lambda *a: 1)
    assert not other.ask                                # into another save: as Copy to it


def test_preview_says_which_target_cells_take_what():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 3)))
    clip = _clip(root, [(0, 0), (1, 0)])
    ship = ie.inventory(root, _where(root, "ship"))
    assert itemclip.preview(ship, (1, 0), clip, None) == [(1, 0, ""), (2, 0, "")]
    assert itemclip.preview(ship, (2, 0), clip, None) == [(2, 0, ""), (3, 0, "holds a stack")]
    cells = itemclip.preview(ship, (4, 1), clip, None)
    assert cells[0] == (4, 1, "") and cells[1][:2] == (5, 1) and cells[1][2]


def test_the_clip_reads_as_its_stacks():
    root = _root(SOURCE)
    assert itemclip.words(_clip(root)) == "3 stacks: OXYGEN, CARBON, FERRITE"
    assert itemclip.words(_clip(root, [(0, 0)])) == "OXYGEN (250)"


# --- written and read back -------------------------------------------------------------

def test_a_paste_written_to_a_save_reads_back_as_the_stacks_copied(tmp_path):
    """Oxygen and Metal Plating, copied from the exosuit, pasted into storage container 0 of
    the same save in their arrangement: written through the core, read back whole; the
    plating's limit is the container's (20), not the exosuit's (10)."""
    from .test_inventory_edits import data_root, root_of, save, where, write
    from nms_savecraft import gamedata
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main")
    vault = api.create_vault(tmp_path / "vault")
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    with testing.game_closed():
        world = (live, vault, data)
        clip = itemclip.copy_stacks(root_of(live), where("Inventory"), [(0, 0), (1, 0)], data)
        write(world, lambda root: itemclip.paste(root, where("Chest2Inventory"), (1, 1), clip,
                                                 data, same_save=True))
        after = {(s.x, s.y): (s.item, s.amount, s.max_amount)
                 for s in ie.inventory(root_of(live), where("Chest2Inventory")).slots}
    assert after == {(1, 1): ("OXYGEN", 100, 9999), (2, 1): ("CASING", 3, 20)}
    source = {(s.x, s.y): s.item for s in ie.inventory(root_of(live), where("Inventory")).slots}
    assert source[(0, 0)] == "OXYGEN" and source[(1, 0)] == "CASING"     # a copy: they stay


def test_a_refused_arrangement_points_to_the_empty_slots_when_they_would_do():
    """On the live saves' copies half the pastes in their arrangement fell on a stack or a
    closed slot (tests/test_real_saves_overnight.py): the refusal says Shift+V would put
    them in the empty slots, when there are enough."""
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 3)))
    with pytest.raises(EditError, match=r"Shift\+V"):   # Alt+V, then Shift
        itemclip.paste(root, _where(root, "ship"), (2, 0), _clip(root, [(0, 0), (1, 0)]), None,
                       same_save=False, most=lambda *a: 9999)
    full = _inv(*[slot("SODIUM", 5, x, y) for y in range(2) for x in range(5) if (x, y) != (4, 1)])
    root = _root(SOURCE, full)
    with pytest.raises(EditError) as no_room:
        itemclip.paste(root, _where(root, "ship"), (4, 1), _clip(root, [(0, 0), (1, 0)]), None,
                       same_save=False, most=lambda *a: 9999)
    assert "Shift+V" not in str(no_room.value)            # one empty slot for two stacks
