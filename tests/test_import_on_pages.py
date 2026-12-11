"""Import from a file... on the pages that show one save (the ship slots, multi-tools, and
companions and eggs pages): their right-click menus have it beside Export to a file..., and it puts
the file into the save the page shows, asking no more which save; on Ship slots a ship goes into the
empty slot right-clicked. The page stays where it was."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft.gui import actions, itemactions

from .test_gui import app, close, open_app, pump, save, world  # noqa: F401 - the fixtures
from .test_shipslots_page import window  # noqa: F401 - the Ship slots fixture


def _entries(groups) -> dict[str, itemactions.Action]:
    return {a.text: a for group in groups for a in group}


@pytest.mark.parametrize("key,menu", [
    ("shipslots", lambda page: page._groups(None)),
    ("multitools", lambda page: page._groups(None)),
    ("companions", lambda page: page._groups(("pet", None))),
])
def test_each_page_s_menu_imports_into_the_save_it_shows(app, monkeypatch, key, menu):
    asked = []
    monkeypatch.setattr(actions, "import_from", lambda a, **k: asked.append(k))
    page = app.show(key)
    app.update()
    entry = _entries(menu(page))[itemactions.IMPORT]
    assert entry.changes                        # greyed while the game runs
    entry.command()
    assert asked == [{"into": (page.chosen(), "base"), "slot": None}]


@pytest.mark.parametrize("key,menu", [
    ("shipslots", lambda page: page._groups(next(c.slot for c in page.slots.cards
                                                 if c.asset is not None))),
    ("multitools", lambda page: page._groups(None)),
    ("companions", lambda page: page._groups(("pet", None))),
])
def test_import_sits_right_after_export(app, monkeypatch, key, menu):
    """Import and export together: Import from a
    file... right after Export to a file..., in its group, and only there. (The test save has
    no multi-tool or companion: there, the Assets page's entries are stood in for.)"""
    page = app.show(key)
    app.update()
    if key != "shipslots":
        act = itemactions.Action
        monkeypatch.setattr(itemactions, "of_asset", lambda *a, **k: [
            [act("Show every copy"), act(itemactions.EXPORT)], [act("Rename...")]])
    groups = menu(page)
    texts = [a.text for g in groups for a in g]
    assert texts.count(itemactions.IMPORT) == 1
    group = next(g for g in groups if any(a.text == itemactions.EXPORT for a in g))
    words = [a.text for a in group]
    assert words[words.index(itemactions.EXPORT) + 1] == itemactions.IMPORT


def test_with_no_export_import_is_a_group_of_its_own():
    act = itemactions.Action
    imp = act(itemactions.IMPORT)
    assert itemactions.beside_export([[act("Rename...")]], imp) == [[act("Rename...")], [imp]]
    groups = [[act("Show every copy"), act(itemactions.EXPORT), act("Copy to clipboard")],
              [act("Rename...")]]
    assert itemactions.beside_export(groups, imp) == [
        [act("Show every copy"), act(itemactions.EXPORT), imp, act("Copy to clipboard")],
        [act("Rename...")]]


def test_an_empty_ship_slot_takes_the_file_s_ship_and_an_older_version_none(app, monkeypatch):
    asked = []
    monkeypatch.setattr(actions, "import_from", lambda a, **k: asked.append(k))
    place = app.snapshot.live.saves[0].place
    itemactions.import_here(app, place, slot=4).command()
    assert asked == [{"into": (place, "base"), "slot": 4}]
    assert itemactions.import_here(app, place, live=False).why == itemactions.OLDER
    assert itemactions.import_here(app, None).why == itemactions.NO_SAVE


def test_a_file_goes_into_the_page_s_save_without_asking_which(world, tmp_path, monkeypatch):
    from nms_save_vault.core import testing as core_testing
    live, settings, cache = world
    store = {"Slots": [], "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1}
    tool = {"Name": "Spark", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN",
                                          "Seed": [True, "0x7"]},
            "Seed": [True, "0x7"], "Store": store}
    empty = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
             "Seed": [False, "0x0"], "Store": store}
    for slot_no, tools in ((1, [tool]), (2, [empty, dict(empty), dict(empty)])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    file = tmp_path / "Spark.scm"
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(file))
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(file),))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: pytest.fail("asked which save"))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spark = next(c for c in window.snapshot.index.copies if c.asset.kind == "multitool")
            assert actions.export_to(window, spark) == file
            second = next(s.place for s in window.snapshot.live.saves if s.place.slot == 2)
            window.show("multitools")
            made = actions.import_from(window, into=(second, "base"))
            assert made is not None and len(window.held) == 1
            assert [p for p, _e in window.held.changes[0].parts] == [second]
            first = window.snapshot
            assert pump(window, lambda: window.snapshot is not first)
            assert pump(window, lambda: "Spark waits to go into" in window.status_text.get())
            assert window.current == "multitools"          # the page it came from stays
            # several files at once: into the page's save too, no question
            monkeypatch.setattr(actions.filedialog, "askopenfilenames",
                                lambda **k: (str(file), str(file)))
            actions.import_from(window, into=(second, "base"))
            assert len(window.held) == 3, told              # a change for each file
            assert window.current == "multitools"
        finally:
            close(window)


def test_a_ship_file_goes_into_the_empty_slot_right_clicked(window, tmp_path, monkeypatch):
    """End to end on Ship slots: a ship exported from its slot, then Import from a file... on
    an empty card puts it there, not into the first free slot; on a filled card it is
    refused."""
    from nms_save_vault.core import api

    from .test_gui import applied
    from .test_shipslots_page import _page
    page = _page(window)
    cards = page.slots.cards
    ship = next(c for c in cards if c.asset is not None and c.asset.kind == "ship")
    empties = [c.slot for c in cards if c.asset is None]
    assert len(empties) >= 2
    target = empties[-1]                            # not the first free one
    file = tmp_path / "ship.scs"
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(file))
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(file),))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    place = page.chosen()
    copy = next(c for c in window.snapshot.index.copies if c.place == place
                and c.asset.kind == "ship" and c.asset.index == ship.slot)
    assert actions.export_to(window, copy) == file
    entries = {a.text: a for g in page.menu_groups(target) for a in g}
    entries[itemactions.IMPORT].command()
    assert len(window.held) == 1, told
    applied(window)
    member = api.read_member(api.scan_save_dir(place.folder).slots[place.slot].newest)
    ships = api.items(api.get(member.root, "BaseContext", "PlayerStateData"), "ShipOwnership")
    assert api.get(ships[target], "Name") == api.get(ships[ship.slot], "Name")
    # a filled card: refused, said
    itemactions.import_here(window, place, slot=ship.slot).command()
    assert any("holds a ship now" in t for t in told)
