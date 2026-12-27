"""Right-click menus on the lists that act on a row, and one meaning for a double-click (only
where it makes sense: no menu that says 'Nothing to do here' greyed out just to have a menu;
a double-click always opens the inventory of the item). A row's menu holds what its buttons
do, in their words, greyed as they are: one that cannot be done says why after its words
(greyed, never hidden); while the game runs it is only greyed, as the banner says why. The
entry acts on the row right-clicked; a right-click on one of several selected keeps them all.
Made-up saves; no real dialog opens (each action run is recorded instead)."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, rawview as savekeys
from nms_savecraft.gui import actions
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it

from .test_gamedata import build_root
from .test_greyed_buttons import game
from .test_gui import SHIP, app, close, fire, open_app, pump, save, world  # noqa: F401
from .test_history_page import _two_versions


# --- helpers ---------------------------------------------------------------------------------

def shows(widget, monkeypatch, iid=None, column=None, sequence="<Button-3>"):
    """Right-click ``widget`` (at its row ``iid``, in its column ``column`` like "#1"), as the
    user does: the menu shown, or None for none."""
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: shown.append(m))
    if iid is not None:
        monkeypatch.setattr(widget, "identify_row", lambda y: iid)
    if column is not None:
        monkeypatch.setattr(widget, "identify_column", lambda x: column)
    fire(widget, sequence)
    return shown[-1] if shown else None


def _no_menu(widget) -> bool:
    """Nothing answers a right-click on ``widget`` (any of this system's: widgets.right_buttons)."""
    from nms_savecraft.gui.widgets import right_buttons
    return not any(widget.bind(s) for s in right_buttons(widget))


def entries(menu) -> list[tuple[str, str]]:
    if menu is None or menu.index("end") is None:
        return []
    return [(str(menu.entrycget(i, "label")), entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"]


def press(menu, label: str) -> None:
    """Choose the entry ``label`` (a greyed one does nothing)."""
    i = next(i for i in range(menu.index("end") + 1)
             if menu.type(i) == "command" and str(menu.entrycget(i, "label")) == label)
    menu.invoke(i)


def is_off(button) -> str:
    return "disabled" if button.instate(["disabled"]) else "normal"


# --- Find items ------------------------------------------------------------------------------

@pytest.fixture
def finder(tmp_path):
    from .test_play_unlocks import data_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": [], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def test_find_items_rows_offer_their_button_and_act_on_the_row_clicked(finder, monkeypatch):
    page = finder.show("items")
    page.search("casing")
    stack = next(i for i in page.tree.get_children() if i in page.rows)
    unlock = next(i for i in page.tree.get_children() if i in page.unlock_rows)
    page.tree.selection_set([])
    menu = shows(page.tree, monkeypatch, stack)
    assert page.tree.selection() == (stack,)
    assert entries(menu) == [("Show in its inventory", "normal")]
    press(menu, "Show in its inventory")
    assert finder.current == "inventories"
    page = finder.show("items")
    page.tree.selection_set([stack, unlock])            # several: they all stay
    menu = shows(page.tree, monkeypatch, unlock)
    assert set(page.tree.selection()) == {stack, unlock}
    assert entries(menu) == [("Show on the Unlocks page", "normal")]
    press(menu, "Show on the Unlocks page")             # the row clicked, not the first one
    assert finder.current == "rewards"


def test_find_items_has_no_menu_off_its_rows(finder, monkeypatch):
    page = finder.show("items")
    page.search("casing")
    assert shows(page.tree, monkeypatch, "") is None


# --- Storage ---------------------------------------------------------------------------------

@pytest.fixture
def storage(tmp_path):
    """Two saves and a vault whose storage holds one parked multi-tool."""
    from nms_savecraft import share
    from nms_savecraft import storage as storage_
    from .test_copies import tool
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Store"), name="Store", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Other"), name="Other", saved_at=1_790_000_100)
    vault = api.create_vault(tmp_path / "vault")
    root = testing.obfuscated({"CommonStateData": {"SaveName": "Store"}, "BaseContext": {
        "PlayerStateData": {"ActiveMultioolIndex": 0, "Multitools": [tool("Main", 1),
                                                                      tool("Mule", 2)]}}})
    mule = next(a for a in api.assets_of(root) if a.name == "Mule")
    park = storage_.Park(share.export_asset(root, mule, 4236),
                         {"kind": "multitool", "name": "Mule", "shown": "Mule",
                          "save_name": "Store", "platform": "steam", "notes": ""})
    storage_.around_write(vault, [SimpleNamespace(stores=(park,))],
                          lambda: SimpleNamespace(status="done", op_id="op"))
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                       folders=[live], cache_dir=tmp_path / "c", history=False, watch=False,
                       vault_root=vault)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        game(win, False)
        try:
            yield win, vault
        finally:
            close(win)


def _parked(page):
    return next(iter(page.rows))


def _spy(monkeypatch):
    """Record each action asked for, by the parked thing's name, instead of doing it."""
    done = []
    for name in ("fetch_stored", "edit_notes", "export_stored", "delete_stored"):
        monkeypatch.setattr(actions, name, lambda app_, stored, *_a, n=name, **_k: done.append(
            (n, stored.shown)))
    return done


def test_a_parked_thing_s_menu_holds_what_its_card_does(storage, monkeypatch):
    window, _vault = storage
    page = window.show("storage")
    done = _spy(monkeypatch)
    row = _parked(page)
    menu = shows(page.tree, monkeypatch, row)
    assert page.tree.selection() == (row,)
    assert entries(menu) == [("Fetch back...", "normal"), ("Notes...", "normal"),
                             ("Export to a file...", "normal"),
                             ("Delete from storage...", "normal")]
    for label in ("Fetch back...", "Notes...", "Export to a file...", "Delete from storage..."):
        press(menu, label)
    assert done == [("fetch_stored", "Mule"), ("edit_notes", "Mule"), ("export_stored", "Mule"),
                    ("delete_stored", "Mule")]


def test_fetch_back_is_greyed_while_the_game_runs_and_the_rest_still_works(storage,
                                                                            monkeypatch):
    """Fetch back... changes a save; the notes, a file and a delete change none."""
    window, _vault = storage
    page = window.show("storage")
    done = _spy(monkeypatch)
    game(window, True)
    row = _parked(page)
    menu = shows(page.tree, monkeypatch, row)
    assert ("Fetch back...", "disabled") in entries(menu)
    assert ("Notes...", "normal") in entries(menu)
    page._show_card()
    assert is_off(page.buttons["Fetch back..."]) == "disabled"
    press(menu, "Fetch back...")
    press(menu, "Notes...")
    assert done == [("edit_notes", "Mule")]


def test_storage_has_no_menu_off_its_rows(storage, monkeypatch):
    window, _vault = storage
    page = window.show("storage")
    assert shows(page.tree, monkeypatch, "") is None


# --- History ---------------------------------------------------------------------------------

def _compared(app, tmp_path, monkeypatch, edit=None):
    page = _two_versions(app, tmp_path, monkeypatch, edit=edit)
    page.tree.selection_set(["now", "v0"])
    app.update()
    return page


def test_a_difference_s_menu_gets_it_back(app, tmp_path, monkeypatch):
    page = _compared(app, tmp_path, monkeypatch)
    got = []
    monkeypatch.setattr(page, "get_back", lambda: got.append(page.changes.selection()))
    (row,) = page.changes.get_children()
    menu = shows(page.changes, monkeypatch, row)
    assert page.changes.selection() == (row,)
    assert entries(menu) == [("Get it back into the save now", "normal")]
    assert is_off(page.back_btn) == "normal"
    press(menu, "Get it back into the save now")
    assert got == [(row,)]
    game(app, True)                                     # the game runs: greyed, as the button
    menu = shows(page.changes, monkeypatch, row)
    assert entries(menu) == [("Get it back into the save now", "disabled")]
    press(menu, "Get it back into the save now")
    assert len(got) == 1


def test_a_difference_that_cannot_come_back_says_why_greyed(app, tmp_path, monkeypatch):
    page = _compared(app, tmp_path, monkeypatch)
    (row,) = page.changes.get_children()
    change = page._compared[1][row]
    page._compared[1][row] = SimpleNamespace(before=None, kind="added", asset=change.asset)
    menu = shows(page.changes, monkeypatch, row)
    assert entries(menu) == [("Get it back into the save now: it is not in the older version",
                              "disabled")]
    assert is_off(page.back_btn) == "disabled"
    page._compared[1][row] = SimpleNamespace(before=SimpleNamespace(kind="location"),
                                             kind="changed", asset=change.asset)
    menu = shows(page.changes, monkeypatch, row)
    assert entries(menu) == [("Get it back into the save now: a saved location is not "
                              "brought back", "disabled")]


def test_one_of_two_differences_right_clicked_keeps_both_and_greys_as_the_button(
        app, tmp_path, monkeypatch):
    def second_ship(older):
        ships = older["BaseContext"]["PlayerStateData"]["ShipOwnership"]
        ships.append({"Name": "Gone", "Resource": {"Filename": SHIP, "Seed": [True, "0x77"]},
                      "Inventory": ships[0]["Inventory"]})
    page = _compared(app, tmp_path, monkeypatch, edit=second_ship)
    rows = page.changes.get_children()
    assert len(rows) == 2
    page.changes.selection_set(rows)
    menu = shows(page.changes, monkeypatch, rows[1])
    assert set(page.changes.selection()) == set(rows)
    assert entries(menu) == [("Get it back into the save now: one at a time", "disabled")]
    assert is_off(page.back_btn) == "disabled"


def test_history_has_no_menu_where_nothing_can_be_done(app, tmp_path, monkeypatch):
    page = _compared(app, tmp_path, monkeypatch)
    assert shows(page.changes, monkeypatch, "") is None
    assert _no_menu(page.items)                         # the items that differ: nothing to do


# --- the Before window -----------------------------------------------------------------------

def _asset(kind, name, index=0):
    return api.Asset(context="base", kind=kind, index=index, key=f"{kind}{index}", name=name,
                     model="M", cls=None, current=None, galaxy=None, address=None, facts={},
                     where=("x",))


def _before_window(app):
    from nms_savecraft.gui.pages_other import BeforeWindow
    went, came = _asset("ship", "Rust"), _asset("ship", "Newer", 1)
    diffs = [SimpleNamespace(kind="removed", asset=went, before=went),
             SimpleNamespace(kind="added", asset=came, before=None)]
    return BeforeWindow(app, {"what": "rename ship"}, SimpleNamespace(saved_at=0, base_version=4233),
                        app.snapshot.live.saves[0], diffs, [("OXYGEN", "Substance", 1, 2)])


def test_the_before_window_s_differences_bring_back_the_selected(app, monkeypatch):
    game(app, False)
    win = _before_window(app)
    try:
        brought = []
        monkeypatch.setattr(win, "bring_back", lambda: brought.append(win.diffs.selection()))
        went, came = win.diffs.get_children()
        menu = shows(win.diffs, monkeypatch, went)
        assert win.diffs.selection() == (went,)
        assert entries(menu) == [("Get the selected back into the save now", "normal")]
        press(menu, "Get the selected back into the save now")
        assert brought == [(went,)]
        menu = shows(win.diffs, monkeypatch, came)          # it came since: nothing to bring
        assert entries(menu) == [("Get the selected back into the save now: it came since then", "disabled")]
        assert is_off(win.back_btn) == "disabled"
        win.diffs.selection_set([went, came])
        menu = shows(win.diffs, monkeypatch, came)          # one of several: they all stay
        assert set(win.diffs.selection()) == {went, came}
        assert entries(menu) == [("Get the selected back into the save now", "normal")]
        game(app, True)
        menu = shows(win.diffs, monkeypatch, came)
        assert entries(menu) == [("Get the selected back into the save now", "disabled")]
        assert shows(win.diffs, monkeypatch, "") is None
        assert _no_menu(win.items)                          # the items: nothing to do
    finally:
        win.destroy()


# --- the Changes page ------------------------------------------------------------------------

def _past(**kw):
    return {"op_id": "op-20261120T000000Z-0001", "at": 1795140000, "what": "rename ship",
            "folder": "x", "platform": "steam", "slot": 1, "save": "First", "undoable": True,
            **kw}


def test_a_past_change_s_menu_compares_with_before_greyed_as_its_button(app, monkeypatch):
    page = app.show("changes")
    page._fill([_past(), _past(undoes="op-1", op_id="op-2"),
                _past(unlock={"kind": "titles"}, op_id="op-3")])
    compared = []
    monkeypatch.setattr(page, "compare_before", lambda: compared.append(page.tree.selection()))
    menu = shows(page.tree, monkeypatch, "c0")
    assert entries(menu)[1] == ("Compare with before...", "normal")
    press(menu, "Compare with before...")
    assert compared == [("c0",)]
    for iid, why in (("c1", "not for an undo"), ("c2", "it changed no save")):
        menu = shows(page.tree, monkeypatch, iid)
        assert entries(menu)[1] == (f"Compare with before...: {why}", "disabled")
        assert is_off(page.compare_btn) == "disabled"
    game(app, True)                                     # it only reads: on while the game runs
    menu = shows(page.tree, monkeypatch, "c0")
    assert entries(menu)[1] == ("Compare with before...", "normal")


# --- the Saves page --------------------------------------------------------------------------

def test_the_saves_menu_sorts_by_the_column_clicked(app, monkeypatch):
    game(app, False)
    page = app.show("saves")
    first = list(page.rows)[0]
    menu = shows(page.tree, monkeypatch, first, column="#1")    # Save
    assert entries(menu)[-1] == ("Sort by Save (ascending)", "normal")
    press(menu, "Sort by Save (ascending)")
    assert page.tree.sorter.state() == ("name", False, 0)
    menu = shows(page.tree, monkeypatch, first, column="#1")
    assert entries(menu)[-1] == ("Sort by Save (descending)", "normal")
    version = 1 + list(page.tree["columns"]).index("version")
    menu = shows(page.tree, monkeypatch, first, column=f"#{version}")
    assert entries(menu)[-1] == ("Sort by Game version (ascending)", "normal")
    state = 1 + list(page.tree["columns"]).index("state")       # a column with no heading
    menu = shows(page.tree, monkeypatch, first, column=f"#{state}")
    assert not any(label.startswith("Sort by") for label, _s in entries(menu))
    menu = shows(page.tree, monkeypatch, first, column="#0")    # the dot's own column
    assert not any(label.startswith("Sort by") for label, _s in entries(menu))


# --- the raw view ----------------------------------------------------------------------------

@pytest.fixture
def raw(app, monkeypatch):
    from nms_savecraft.gui import rawview as view_mod
    from .test_rawview import readable_save
    copied = []
    monkeypatch.setattr(view_mod, "to_clipboard", lambda widget, text: copied.append(text))
    root = readable_save()
    root["Big"] = list(range(600))                      # 500 shown, then "more..."
    view = view_mod.RawView(app, root, savekeys.Names(None), "First")
    view.win.withdraw()
    try:
        yield view, copied
    finally:
        view.win.destroy()


def _row(view, text, parent=""):
    return next(i for i in view.tree.get_children(parent) if view.tree.item(i, "text") == text)


def test_a_raw_view_row_s_menu_copies_its_path_and_value(raw, monkeypatch):
    view, copied = raw
    version = _row(view, "Version")
    menu = shows(view.tree, monkeypatch, version)
    assert view.tree.selection() == (version,)
    assert entries(menu) == [("Copy path", "normal"), ("Copy value", "normal")]
    press(menu, "Copy path")
    press(menu, "Copy value")
    assert copied == ["Version", "4233"]


def test_ownership_data_s_value_is_greyed_with_why_and_a_more_row_has_no_menu(raw, monkeypatch):
    view, copied = raw
    csd = _row(view, "CommonStateData")
    view.expand(csd)
    hidden = _row(view, "UsedDiscoveryOwnersV2", csd)
    menu = shows(view.tree, monkeypatch, hidden)
    assert entries(menu) == [("Copy path", "normal"),
                             ("Copy value: ownership data is never copied", "disabled")]
    press(menu, "Copy value: ownership data is never copied")
    assert copied == []
    big = _row(view, "Big")
    view.expand(big)
    more = view.tree.get_children(big)[-1]
    assert view.rows[more].more is not None
    assert shows(view.tree, monkeypatch, more) is None  # the next page, not a field
    assert shows(view.tree, monkeypatch, "") is None


def test_ctrl_c_in_the_raw_view_copies_the_value_there_only(raw):
    view, copied = raw
    version = _row(view, "Version")
    view.tree.selection_set(version)
    assert fire(view.tree, "<Control-c>") == "break"
    assert copied == ["4233"]
    assert not view.win.bind("<Control-c>")             # the Find box copies its own words
    assert "copy_value" not in str(view.app.bind_all("<Control-c>"))


# --- Outfits ---------------------------------------------------------------------------------

def test_an_outfit_s_menu_copies_it_to_another_save(tmp_path, monkeypatch):
    from .test_outfits_page import a_save
    from .test_play_unlocks import data_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, a_save("First"), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, a_save("Second"), name="Second", saved_at=1_790_000_100)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nd"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False)
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        game(window, False)
        page = window.show("outfits")
        copied = []
        monkeypatch.setattr(actions, "copy_outfit", lambda app_, place, o: copied.append(o))
        assert not page.found[1].empty and page.found[2].empty
        menu = shows(page.tiles[1], monkeypatch)
        # Clear, and Export and Import side by side
        full = [("Copy to another save...", "normal"), ("Export to a file...", "normal"),
                ("Import from a file...", "normal"), ("Clear outfit...", "normal")]
        assert entries(menu) == full
        press(menu, "Copy to another save...")
        assert copied == [page.found[1]]
        menu = shows(page.rooms[1], monkeypatch)        # on its picture too
        assert entries(menu) == full
        menu = shows(page.tiles[2], monkeypatch)        # an empty slot: greyed, saying why
        assert entries(menu) == [("Copy to another save...: the slot is empty", "disabled"),
                                 ("Export to a file...: the slot is empty", "disabled"),
                                 ("Import from a file...", "normal"),
                                 ("Clear outfit...: the slot is empty", "disabled")]
        press(menu, "Copy to another save...: the slot is empty")
        assert len(copied) == 1
        game(window, True)
        menu = shows(page.tiles[1], monkeypatch)
        # Export only reads its save: also while the game runs
        assert entries(menu) == [("Copy to another save...", "disabled"),
                                 ("Export to a file...", "normal"),
                                 ("Import from a file...", "disabled"),
                                 ("Clear outfit...", "disabled")]
        assert [is_off(b) for b in page.buttons[:3]] == ["disabled"] * 3
    finally:
        close(window)
