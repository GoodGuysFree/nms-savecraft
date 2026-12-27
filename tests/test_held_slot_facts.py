"""A change of inventory slots alone (a slot repaired, an amount, a stack put in) makes again
only what it can change of what the window shows of the save (saveindex.slot_facts): the facts
come out exactly as made whole (root_facts), in a fraction of the time on a save with many
bases and inventories. Each change's steps go to timings.log."""
from __future__ import annotations

import logging

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, held, inventory_edits, writer
from nms_savecraft.saveindex import Place, root_facts

from .test_items import inventory, slot

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def _save():
    return {"CommonStateData": {"SaveName": "Slots"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0), slot("EGG1", 1, 1, kind="Product"),
                               slot("CASING", 3, 2, kind="Product")),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 0)),
                           "Inventory_TechOnly": inventory()}],
        "Eggs": [{"CreatureID": "^FIEND"}],
        "VehicleOwnership": [{"Inventory": inventory(slot("OXYGEN", 10, 0))}],
    }}}


@pytest.fixture
def made(tmp_path):
    """A held store with a first change of the save made whole, and a way to make the next."""
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, _save(), name="Slots")
    place = Place(folder, "steam", 1, "A")
    store = held.Held()
    _e, first = writer.make_held(store, place, lambda r: edits.rename_save(r, "Slots again"))
    store.hold(first)

    def make(build):
        _e, change = writer.make_held(store, place, build)
        store.hold(change)
        return change.shown[place][0], root_facts(api.parse_text(change.texts[place]))
    return make


def _inv(root, owner, field="Inventory"):
    return next(i for i in api.inventories_of(root) if i.owner == owner and i.field == field)


def _ref(inv, n):
    s = inv.slots[n]
    return inventory_edits.SlotRef(tuple(inv.where), s.number, s.item, s.x, s.y)


@pytest.fixture
def steps(caplog):
    caplog.set_level(logging.INFO, logger="nms_savecraft.timing")
    return lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith(
        "change made")]


def test_an_amount_changed_is_shown_as_made_whole_from_its_slots_alone(made, steps):
    fast, whole = made(lambda r: inventory_edits.set_amount(r, _ref(_inv(r, "exosuit"), 0), 7))
    assert fast == whole
    assert "facts slots " in steps()[-1]
    assert [s for s in fast.stacks if s[5] == "OXYGEN" and s[1] == "exosuit"][0][7] == 7


def test_a_ship_slot_damaged_and_repaired_changes_its_state_as_made_whole(made, steps):
    fast, whole = made(lambda r: inventory_edits.damage_slot(
        r, tuple(_inv(r, "ship").where), 1, 0))
    assert fast == whole and "facts slots " in steps()[-1]
    fast, whole = made(lambda r: inventory_edits.repair_slot(
        r, tuple(_inv(r, "ship").where), 1, 0))
    assert fast == whole and "facts slots " in steps()[-1]


def test_an_egg_s_item_changed_makes_the_egg_check_again(made, steps):
    fast, whole = made(lambda r: inventory_edits.set_amount(r, _ref(_inv(r, "exosuit"), 1), 2))
    assert fast == whole
    assert "facts slots, egg check " in steps()[-1]


def test_an_exocraft_s_slots_and_other_changes_are_made_whole(made, steps):
    fast, whole = made(lambda r: inventory_edits.set_amount(r, _ref(_inv(r, "exocraft"), 0), 5))
    assert fast == whole and "facts whole " in steps()[-1]      # its state reads its slots
    fast, whole = made(lambda r: edits.rename_save(r, "Not slots"))
    assert fast == whole and "facts whole " in steps()[-1]


def test_which_changes_are_of_slots_alone():
    slots = ("BaseContext", "PlayerStateData", "Inventory", "Slots", 0, "Amount")
    assert held._slots_only([api.Replace(slots, b"1")])
    assert held._slots_only([api.Remove(slots[:5])])
    assert not held._slots_only([api.Replace(("CommonStateData", "SaveName"), b'"x"')])
    assert not held._slots_only([api.Replace(("BaseContext", "PlayerStateData",
                                              "VehicleOwnership", 0, "Inventory", "Slots", 0,
                                              "Amount"), b"1")])
    assert not held._slots_only([api.Replace(slots, b"1"),
                                 api.Replace(("CommonStateData", "SaveName"), b'"x"')])
    assert not held._slots_only([])
    # a damaged slot's SpecialSlots, added to an inventory that had none
    assert held._slots_only([api.AddMember(slots[:3], "SpecialSlots", b"[]")])
    assert not held._slots_only([api.AddMember(slots[:3], "Name", b'"x"')])


def test_the_window_logs_a_change_refused_while_another_is_made(editable, caplog):  # noqa: F811
    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    caplog.set_level(logging.INFO, logger="nms_savecraft.timing")
    place = app.snapshot.live.saves[0].place
    app.working = True
    try:
        assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "x"),
                                title="Rename save") is None
    finally:
        app.working = False
    said = [r.getMessage() for r in caplog.records]
    assert "change asked while another is made, refused: Rename save" in said
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "Renamed"),
                            title="Rename save") is not None
    said = [r.getMessage() for r in caplog.records]
    assert "change started: Rename save (1 save)" in said
    assert any(m.startswith("change made in ") for m in said)


from .test_gui import editable, world  # noqa: E402, F401 - the fixtures


def test_the_save_after_a_change_is_made_from_the_parts_the_proof_parsed(tmp_path, caplog):
    """The next change is made from the parse of the save last held: the parts its proof
    parsed are put into it (api.root_with_parts), and the result reads exactly as the whole
    text parsed, while the parse it was made from is left as it was."""
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, _save(), name="Slots")
    place = Place(folder, "steam", 1, "A")
    store = held.Held()
    _e, first = writer.make_held(store, place, lambda r: edits.rename_save(r, "Slots again"))
    store.hold(first)
    kept = store.shared_root(place)
    snapshot = api.parse_text(store.text(place))
    with caplog.at_level(logging.INFO, logger="nms_savecraft.timing"):
        _e, second = writer.make_held(store, place, lambda r: edits.rename_save(r, "Third"))
    assert second.roots[place] == api.parse_text(second.texts[place])
    assert kept == snapshot, "the parse it was made from is unchanged"
    assert any("read again" in r.getMessage() and "from parts" in r.getMessage()
               for r in caplog.records)
