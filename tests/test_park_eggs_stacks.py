"""Parking an egg and a stack in the vault's storage: an egg is its
record in the egg list and its item in an inventory, so both go and both come back; stacks are
parked from Inventories, each its own entry, fetched back into an inventory with
room, onto a stack of the same item first, as the game adds what it picks up). Made-up saves
and a temp vault only."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, storage
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_copies import egg, egg_item, empty_egg, empty_tool, save, ship, tool
from .test_gui import world  # noqa: F401 - the fixture
from .test_items import slot


def _root(eggs=(), items=(), cells=6, **more):
    root = save("Nest", [tool("Spark", 7), empty_tool()], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = list(eggs)
    psd["Inventory"] = {"Slots": list(items), "Width": cells, "Height": 1,
                        "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(cells)]}
    psd.update(more)
    return testing.obfuscated(root)


def _applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def _psd(root):
    return api.get(root, "BaseContext", "PlayerStateData")


def _items(root):
    return [(api.get(s, "Id"), api.get(s, "Amount"), api.get(s, "Index", "X"))
            for s in api.items(_psd(root), "Inventory", "Slots")]


def _egg(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "egg" and a.name == name)


def _exosuit(root):
    return next(i for i in api.inventories_of(root) if i.owner == "exosuit"
                and i.field == "Inventory")


def _ref(root, item):
    inv = _exosuit(root)
    s = next(s for s in inv.slots if s.item == item)
    return ie.SlotRef(tuple(inv.where), s.number, s.item, s.x, s.y)


def _entry(data):
    return storage._read_entry(json.loads(data))


# --- an egg -------------------------------------------------------------------------------

def test_an_egg_is_parked_with_its_item_and_fetched_back_as_a_pair():
    """A pair out of its save leaves no item naming nothing and no egg
    holding its slot; a pair in takes the lowest free slot no item names, and one item."""
    root = _root([empty_egg(), egg("Speckled", 4)], [slot("OXYGEN", 5, 0), egg_item(2, x=1)])
    data, edit = storage.egg_out(root, _egg(root, "Speckled"), "'Speckled'", 4236)
    after = _applied(root, edit)
    assert api.items(_psd(after), "Eggs")[1] == testing.obfuscated(empty_egg())
    assert _items(after) == [("^OXYGEN", 5, 0)]
    kept = _entry(data)
    assert (kept.kind, kept.name, kept.base_version) == ("egg", "Speckled", 4236)
    assert api.get(kept.entry, "CustomName") == "Speckled" and api.get(kept.item, "Id") == "^EGG2"
    target = _root([egg("Mine", 5), empty_egg(), empty_egg()], [egg_item(1)])
    back = copies.put_egg(target, kept.entry, kept.item, "base",
                          "fetch 'Speckled' back from storage")
    assert back.what == "fetch 'Speckled' back from storage, to Exosuit" and not back.ask
    there = _applied(target, back)
    assert api.items(_psd(there), "Eggs")[1] == kept.entry
    assert _items(there) == [("^EGG1", 1, 0), ("^EGG2", 1, 1)]


def test_an_egg_is_parked_with_every_egg_slot_full():
    """No empty egg slot to copy: the game's own default record."""
    eggs = [egg(f"E{i}", i + 1) for i in range(18)]
    root = _root(eggs, [egg_item(i + 1, x=i) for i in range(18)], cells=20)
    _data, edit = storage.egg_out(root, _egg(root, "E3"), "'E3'", 4236)
    after = _applied(root, edit)
    left = api.items(_psd(after), "Eggs")[3]
    assert copies._no_creature(left) and set(left) == set(api.items(_psd(root), "Eggs")[3])
    assert "^EGG4" not in [i for i, _a, _x in _items(after)]


def test_an_egg_with_no_item_or_no_room_is_refused_saying_why():
    root = _root([egg("Lost", 4)], [])
    with pytest.raises(EditError, match="no inventory"):
        storage.egg_out(root, _egg(root, "Lost"), "'Lost'", 4236)
    home = _root([egg("Speckled", 4)], [egg_item(1)])
    kept = _entry(storage.egg_out(home, _egg(home, "Speckled"), "'Speckled'", 4236)[0])
    full = _root([empty_egg(), empty_egg()], [slot("OXYGEN", 5, x) for x in range(6)])
    with pytest.raises(EditError, match="has a free slot for the egg"):
        copies.put_egg(full, kept.entry, kept.item, "base", "fetch it back")


# --- a stack -----------------------------------------------------------------------------

def test_a_stack_is_parked_and_fetched_back_onto_its_own_kind_first():
    root = _root(items=[slot("OXYGEN", 250, 0), slot("CASING", 3, 1, kind="Product")])
    data, edit = storage.stack_out(root, _ref(root, "OXYGEN"), "'250 Oxygen'", 4236)
    assert _items(_applied(root, edit)) == [("^CASING", 3, 1)]
    kept = _entry(data)
    assert (kept.kind, kept.name, kept.where["owner"]) == ("stack", "250 Oxygen", "exosuit")
    # 9,749 room on its own kind's stack there: all of it goes onto that one
    target = _root(items=[slot("OXYGEN", 250, 2)])
    where = tuple(_exosuit(target).where)
    there = _applied(target, storage.stack_in(target, kept, where))
    assert _items(there) == [("^OXYGEN", 500, 2)]
    # its own kind's stack almost full: the rest into the first free slot
    nearly = _root(items=[dict(slot("OXYGEN", 9990, 2))])
    there = _applied(nearly, storage.stack_in(nearly, kept, where))
    assert _items(there) == [("^OXYGEN", 9999, 2), ("^OXYGEN", 241, 0)]


def test_a_stack_with_no_room_is_refused_saying_how_much_fits():
    root = _root(items=[slot("OXYGEN", 250, 0)])
    kept = _entry(storage.stack_out(root, _ref(root, "OXYGEN"), "'250 Oxygen'", 4236)[0])
    full = _root(items=[slot("FUEL1", 5, x) for x in range(6)])
    where = tuple(_exosuit(full).where)
    with pytest.raises(EditError, match="room for 0 of the 250"):
        storage.stack_in(full, kept, where)
    assert "room for 0" in storage.stack_room(full, kept, where)


def test_an_egg_s_item_and_a_technology_are_not_parked_as_stacks():
    root = _root([egg("Speckled", 4)], [egg_item(1), slot("LASER", 1, 1, kind="Technology")])
    with pytest.raises(EditError, match="goes with its egg"):
        storage.stack_out(root, _ref(root, "EGG1"), "'Egg'", 4236)
    with pytest.raises(EditError, match="technology"):
        storage.stack_out(root, _ref(root, "LASER"), "'Laser'", 4236)


def test_an_egg_s_and_a_stack_s_files_are_listed_and_never_shared(tmp_path):
    vault = api.create_vault(tmp_path / "vault")
    root = _root([egg("Speckled", 4)], [egg_item(1, x=0), slot("OXYGEN", 250, 1)])
    parks = [storage.Park(storage.egg_out(root, _egg(root, "Speckled"), "'Speckled'", 4236)[0],
                          {"kind": "egg", "shown": "Speckled"}),
             storage.Park(storage.stack_out(root, _ref(root, "OXYGEN"), "'250 Oxygen'", 4236)[0],
                          {"kind": "stack", "shown": "250 Oxygen", "inventory": "Exosuit"})]
    storage.around_write(vault, [SimpleNamespace(stores=tuple(parks))],
                         lambda: SimpleNamespace(status="done", op_id="op"))
    found, bad = storage.listed(storage.storage_dir(vault))
    assert bad == [] and sorted((s.kind, s.shown) for s in found) == [
        ("egg", "Speckled"), ("stack", "250 Oxygen")]
    for s in found:
        with pytest.raises(EditError, match="not saved to a file of its own"):
            storage.share_bytes(s)


def test_a_damaged_entry_file_is_said_so():
    doc = json.loads(storage.entry_bytes("stack", "x", 4236, {"Id": "^EGG1", "Amount": 1,
                                                               "Type": {"InventoryType": "Product"}}))
    with pytest.raises(EditError, match="damaged"):
        storage._read_entry(doc)                        # an egg's item is no stack
    doc["version"] = storage.ENTRY_VERSION + 1
    with pytest.raises(EditError, match="newer Savecraft"):
        storage._read_entry(doc)


# --- in the window ------------------------------------------------------------------------

@pytest.fixture
def nests(world, tmp_path, monkeypatch):  # noqa: F811 - the fixture
    """Two saves Savecraft may change: First holds an egg (its item in the exosuit) and the
    stacks of test_gui.save; Second room for an egg. Yes to every question, notes typed."""
    pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions

    from .test_gui import open_app, pump
    from .test_gui import save as gui_save
    live, settings, cache = world
    for n, name in ((1, "First"), (2, "Second")):
        root = gui_save(name)
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Eggs"] = [empty_egg(), egg("Speckled", 4)] if n == 1 else [empty_egg(), empty_egg()]
        if n == 1:
            psd["Inventory"]["Slots"].append(egg_item(2, x=2))
        testing.write_steam_save(live, n, root, name=name, saved_at=1_790_000_000 + n)
    vault = api.create_vault(tmp_path / "vault")
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "kept")
    with testing.game_closed():
        import dataclasses
        window = open_app(settings=dataclasses.replace(settings, told_other_load="1"),
                          folders=[live], cache_dir=cache, history=False, watch=False,
                          vault_root=vault)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and not window.stale)
            yield window, live, vault
        finally:
            from .test_gui import close
            close(window)


def _saved(live, n):
    return api.read_member(api.scan_save_dir(live).slots[n].newest).root


def _pick(monkeypatch, *parts):
    """Each list to pick from answered with the entry naming the next of ``parts``."""
    from nms_savecraft.gui import actions
    todo = list(parts)

    def choose(parent, app_, question, names, **_k):
        wanted = todo.pop(0)
        return next(i for i, n in enumerate(names) if wanted in n)
    monkeypatch.setattr(actions, "choose", choose)


def test_an_egg_parked_in_the_window_comes_back_as_a_pair(nests, monkeypatch):
    from nms_savecraft.gui import actions

    from .test_gui import applied
    window, live, vault = nests
    copy = next(c for c in window.snapshot.index.copies if c.asset.kind == "egg")
    assert actions.park(window, copy) is not None
    applied(window)
    (stored,) = storage.listed(storage.storage_dir(vault))[0]
    assert stored.kind == "egg" and stored.notes == "kept"
    first = _saved(live, 1)
    assert copies._no_creature(api.items(_psd(first), "Eggs")[1])
    assert "^EGG2" not in [i for i, _a, _x in _items(first)]
    from .test_gui import pump
    window.reload()
    assert pump(window, lambda: not window.stale and not window.working)
    _pick(monkeypatch, "Second")
    assert actions.fetch_stored(window, stored) is not None
    applied(window)
    second = _saved(live, 2)
    assert api.get(api.items(_psd(second), "Eggs")[0], "CustomName") == "Speckled"
    assert "^EGG1" in [i for i, _a, _x in _items(second)]
    assert storage.listed(storage.storage_dir(vault))[0] == []


def test_stacks_parked_on_the_inventories_page_come_back_onto_their_own_kind(nests,
                                                                           monkeypatch):
    from nms_savecraft.gui import actions

    from .test_gui import applied, pump
    window, live, vault = nests
    place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.open_inventory(place, "base", "exosuit", None, "Inventory", 0, 0)
    page = window.pages["inventories"]
    stacks = [s for s in page.container.slots if s.item in ("OXYGEN", "CASING")]
    page._park(stacks, place)
    assert len(window.held.changes) == 2
    applied(window)
    found = storage.listed(storage.storage_dir(vault))[0]
    assert sorted(api.get(s.shared.entry, "Id") for s in found) == ["^CASING", "^OXYGEN"]
    assert all(s.kind == "stack" and s.text("inventory") for s in found)
    assert [i for i, _a, _x in _items(_saved(live, 1))] == ["^EGG2"]
    oxygen = next(s for s in found if api.get(s.shared.entry, "Id") == "^OXYGEN")
    _pick(monkeypatch, "Second", "Exosuit")
    assert pump(window, lambda: not window.stale and not window.working)    # read back first
    assert actions.fetch_stored(window, oxygen) is not None
    applied(window)
    assert ("^OXYGEN", 500, 0) in _items(_saved(live, 2))        # onto its own kind's stack
