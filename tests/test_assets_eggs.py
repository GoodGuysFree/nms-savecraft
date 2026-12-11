"""Eggs whose record and item do not match, on the Assets page. A record without an item would
not be seen at all, so it is shown as an egg record of its own, marked in the (!) column, its
tip explaining and its right-click menu adding the missing item. A duplicate marks both items,
with one fix: remove one of them. An item with an empty record can always be removed.
Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import eggcheck, writer

from .test_copies import egg, egg_item
from .test_gui import close, open_app, pump, save, world  # noqa: F401


@pytest.fixture
def eggs(world, tmp_path):
    """First: A (^EGG1 twice: a duplicate), B (no item), C (fine), and ^EGG5 whose record is
    empty."""
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    blank = dict(egg("", 0), CreatureID="^")      # an empty record keeps every field
    psd["Eggs"] = [egg("A", 1), egg("B", 2), egg("C", 3), egg("D", 4)] + [
        dict(blank) for _ in range(14)]
    psd["Inventory"]["Slots"] += [egg_item(1, 4), egg_item(1, 5), egg_item(3, 6), egg_item(5, 7),
                                  egg_item(4, 8)]
    # D: a second item of it in a refiner (IN MACHINE: grey)
    psd["RefinerBufferData"] = [{"InventoryContainer": {"Slots": [egg_item(4, 0)],
                                 "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1}}]
    for s, x in zip(psd["Inventory"]["Slots"][-5:], (4, 5, 6, 7, 8)):
        s["Index"] = {"X": x, "Y": 0}
    psd["Inventory"]["ValidSlotIndices"] = [{"X": x, "Y": y} for x in range(10) for y in range(2)]
    psd["Inventory"]["Width"], psd["Inventory"]["Height"] = 10, 2
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("assets")
            page.kind = "egg"
            page.refresh()
            yield window, page
        finally:
            close(window)


def _row(page, pick):
    return next((iid, c) for iid, c in page.rows.items() if pick(c))


def _texts(groups):
    return [a.text for g in groups for a in g]


def test_an_egg_record_without_its_item_is_shown_apart_in_red(eggs):
    _window, page = eggs
    iid, c = _row(page, lambda c: c.asset.name == "B")
    cells = page.cells(c)
    assert cells["kind"] == "Egg record" and cells["loads"] == "NO ITEM"
    assert eggcheck.TAG in page.tree.item(iid, "tags")
    assert page._mark_tip(iid).startswith("Not visible in game.")


def test_its_missing_item_is_added_back_from_its_menu(eggs):
    window, page = eggs
    _iid, c = _row(page, lambda c: c.asset.name == "B")
    (fix,) = [a for a in page.actions_of(c)[0] if a.text == "Add its missing egg item"]
    assert fix.changes and not fix.why
    with testing.game_closed():
        fix.command()
    assert len(window.held) == 1
    root = writer.root_now(window.held, c.place)
    assert [i.egg for i in eggcheck.issues(root) if i.kind == eggcheck.NO_ITEM] == []


def test_a_duplicated_egg_is_marked_and_one_item_is_removed(eggs):
    window, page = eggs
    iid, c = _row(page, lambda c: c.asset.name == "A")
    assert page.cells(c)["loads"] == "2 ITEMS" and eggcheck.TAG in page.tree.item(iid, "tags")
    assert page._mark_tip(iid) == "One egg, two egg items (a glitch). Right-click to remove one."
    fixes = [a for a in page.actions_of(c)[0] if a.text.startswith("Remove the egg item in")]
    assert len(fixes) == 2 and len({a.text for a in fixes}) == 2      # each says where
    with testing.game_closed():
        fixes[1].command()
    root = writer.root_now(window.held, c.place)
    assert [(i.kind, i.egg) for i in eggcheck.issues(root) if i.egg == 1] == []
    slots = api.items(root, "BaseContext", "PlayerStateData", "Inventory", "Slots")
    assert [api.get(s, "Id") for s in slots].count("^EGG1") == 1
    assert api.get(api.items(root, "BaseContext", "PlayerStateData", "Eggs")[0], "CustomName") == "A"


def test_an_egg_item_without_its_record_is_a_row_of_its_own_to_remove(eggs):
    window, page = eggs
    iid, c = _row(page, lambda c: isinstance(c.asset.facts, dict) and c.asset.facts.get("egg_item"))
    cells = page.cells(c)
    assert cells["kind"] == "Egg item" and cells["loads"] == "NO RECORD"
    assert eggcheck.TAG in page.tree.item(iid, "tags")
    assert page._mark_tip(iid) == ("Not a real egg: its egg record is empty. Right-click to "
                                   "remove it, or rebuild its record from the vault.")
    groups = page.actions_of(c)
    # nothing an egg does; both are offered
    assert _texts(groups) == ["Remove this egg item", "Rebuild its egg record from the vault..."]
    with testing.game_closed():
        groups[0][0].command()
    root = writer.root_now(window.held, c.place)
    slots = api.items(root, "BaseContext", "PlayerStateData", "Inventory", "Slots")
    assert "^EGG5" not in [api.get(s, "Id") for s in slots]


def test_a_fine_egg_is_not_marked(eggs):
    _window, page = eggs
    iid, c = _row(page, lambda c: c.asset.name == "C")
    assert page.cells(c)["kind"] == "Egg" and page.cells(c)["loads"] == ""
    assert eggcheck.TAG not in page.tree.item(iid, "tags")


def test_the_eggs_count_lists_the_item_row_too(eggs):
    _window, page = eggs
    page._fill_kinds()
    assert page.kinds.item("egg", "values")[1] == "5"       # A, B, C, D and the item of no record


def test_an_egg_item_s_record_is_rebuilt_from_the_vault(eggs, tmp_path, monkeypatch):
    """The newest vault version that still held Eggs[4] gives it back, after the question."""
    from nms_savecraft import history
    from nms_savecraft.gui import actions
    window, page = eggs
    iid, c = _row(page, lambda c: isinstance(c.asset.facts, dict) and c.asset.facts.get("egg_item"))
    then = save("First")
    blank = dict(egg("", 0), CreatureID="^")
    then["BaseContext"]["PlayerStateData"]["Eggs"] = [
        egg("A", 1), egg("B", 2), egg("C", 3), egg("D", 4), egg("Gone", 5)] + [
        dict(blank) for _ in range(13)]
    old = tmp_path / "st_old"
    testing.write_steam_save(old, 1, then, name="First")
    root_then = api.read_member(api.scan_save_dir(old).slots[1].newest).root
    version = history.Version("v1", 1_780_000_000, 0, "First", "entry", "data", 0)
    monkeypatch.setattr(history, "versions", lambda pid, **k: [version])
    monkeypatch.setattr(history, "read_root", lambda v, **k: root_then)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    assert c.playthrough                                    # the save's playthrough, from its meta
    (rebuild,) = [a for a in page.actions_of(c)[0] if a.text.startswith("Rebuild")]
    with testing.game_closed():
        rebuild.command()
    assert asked and "Gone" in asked[0] and "2026" in asked[0]
    root = writer.root_now(window.held, c.place)
    assert eggcheck.issues(root) == [i for i in eggcheck.issues(root) if i.egg != 5]
    eggs_now = api.items(root, "BaseContext", "PlayerStateData", "Eggs")
    assert api.get(eggs_now[4], "CustomName") == "Gone"


def test_a_second_item_in_a_machine_is_grey_not_red(eggs):
    """The machine and grave rows are grey; "IN MACHINE" (was "STRAY COPY")."""
    _window, page = eggs
    iid, c = _row(page, lambda c: c.asset.name == "D")
    assert page.cells(c)["loads"] == "IN MACHINE"
    tags = page.tree.item(iid, "tags")
    assert eggcheck.STRAY_TAG in tags and eggcheck.TAG not in tags
    assert page._mark_tip(iid) == "Another item of this egg is in a refiner or other machine."
    assert page.cells(c)["kind"] == "Egg"
