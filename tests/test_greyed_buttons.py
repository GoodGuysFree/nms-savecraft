"""A button or a menu entry that could only answer "select a save first", "only one",
"nothing to ..." is greyed in that situation, and what changes a save is greyed while the game
runs. Made-up saves (tests/test_gui.py); no real dialog opens."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it


def game(app, running: bool) -> None:
    """The game starts (True) or stops (False), as the window's own check tells the pages."""
    app._running = running
    for page in app.pages.values():
        if hasattr(page, "on_read_only"):
            page.on_read_only()


def off(button) -> bool:
    return button.instate(["disabled"])


# --- the Saves page -------------------------------------------------------------------------

ONE_SAVE = ("rename_btn", "unstuck_btn", "planet_btn", "settlement_btn", "raw_btn", "duplicate_btn",
            "mission_btn", "learn_btn")


def _select(app, tree, iids):
    tree.selection_set(iids)
    app.update()


def test_the_saves_page_s_buttons_wait_for_the_saves_they_act_on(app):
    game(app, False)
    page = app.show("saves")
    rows = list(page.rows)
    assert len(rows) >= 2
    _select(app, page.tree, [])
    assert all(off(getattr(page, b)) for b in ONE_SAVE + ("money_btn",))
    _select(app, page.tree, rows[:1])
    assert not any(off(getattr(page, b)) for b in ONE_SAVE + ("money_btn",))
    _select(app, page.tree, rows[:2])           # several: only Currencies... takes them (job 18)
    assert all(off(getattr(page, b)) for b in ONE_SAVE)
    assert not off(page.money_btn)


def test_the_saves_page_s_buttons_follow_a_new_read(app):
    game(app, False)
    page = app.show("saves")
    _select(app, page.tree, list(page.rows)[:1])
    page.on_snapshot(app.snapshot)              # the save stays selected, its buttons on
    assert not off(page.rename_btn) and not off(page.money_btn)
    _select(app, page.tree, [])
    page.on_snapshot(app.snapshot)
    assert off(page.rename_btn) and off(page.money_btn)


def test_while_the_game_runs_only_the_raw_view_stays_on(app):
    page = app.show("saves")
    _select(app, page.tree, list(page.rows)[:1])
    game(app, True)
    assert all(off(getattr(page, b)) for b in ONE_SAVE + ("money_btn",) if b != "raw_btn")
    assert not off(page.raw_btn)                # it only reads
    game(app, False)
    assert not off(page.rename_btn)


# --- the Changes page -----------------------------------------------------------------------

def _past_changes():
    base = {"at": 1_790_000_000, "save": "First", "folder": "x", "platform": "steam", "slot": 1,
            "state": "in_your_save"}
    return [dict(base, what="rename a", undoable=True),             # c0: may be undone
            dict(base, what="rename b", gone=True),                 # c1: no longer in the save
            dict(base, what="rename c"),                            # c2: undo the newer first
            dict(base, what="undo: rename d", undoes="op-0"),       # c3: an undo
            dict(base, what="unlock e", unlock={"adds": []}, undoable=True)]   # c4: an unlock


def test_the_changes_page_s_buttons_wait_for_a_change_they_act_on(app):
    game(app, False)
    page = app.show("changes")
    page._fill(_past_changes())
    app.update()
    assert off(page.undo_btn) and off(page.compare_btn) and not off(page.clear_btn)
    expected = {"c0": (True, True), "c1": (False, True), "c2": (False, True),
                "c3": (False, False), "c4": (True, False)}       # (Undo, Compare with before)
    for iid, (undo, compare) in expected.items():
        _select(app, page.tree, [iid])
        assert (not off(page.undo_btn), not off(page.compare_btn)) == (undo, compare), iid
    _select(app, page.tree, ["c0"])
    game(app, True)                 # Undo changes a save; Compare with before... only reads
    assert off(page.undo_btn) and not off(page.compare_btn)
    game(app, False)
    assert not off(page.undo_btn)
    page._fill([])                  # nothing listed: nothing to clear, select or compare
    assert off(page.clear_btn) and off(page.undo_btn) and off(page.compare_btn)


def test_bring_back_waits_for_something_that_can_come_back(app):
    import dataclasses
    from types import SimpleNamespace

    from nms_savecraft import history
    from nms_savecraft.gui import pages_other
    game(app, False)
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    live_save = next(s for s in app.snapshot.live.saves if s.place == ship.place)
    place = dataclasses.replace(ship.asset, kind="location")
    diffs = [history.Change("removed", ship.asset, ship.asset),        # d0: comes back
             history.Change("added", ship.asset),                     # d1: came since
             history.Change("removed", place, place)]                 # d2: not a kind copied
    before = SimpleNamespace(saved_at=0, base_version=0)
    page = app.show("changes")
    window = pages_other.BeforeWindow(app, {"what": "rename"}, before, live_save, diffs, [])
    page.before = window            # as Compare with before... keeps the window it opened
    try:
        assert off(window.back_btn)
        for iids, on in ((["d0"], True), (["d1"], False), (["d2"], False),
                         (["d1", "d2"], False), (["d0", "d1"], True)):
            _select(app, window.diffs, iids)
            assert (not off(window.back_btn)) == on, iids
        game(app, True)             # the game starts while it is open
        assert off(window.back_btn)
        game(app, False)
        assert not off(window.back_btn)
    finally:
        window.destroy()
    game(app, True)                 # a window closed since is let be
    game(app, False)


# --- the Unlocks page -----------------------------------------------------------------------

def test_unlock_selected_waits_for_something_to_unlock(tmp_path):
    from nms_save_vault.core import api, testing

    from nms_savecraft import config

    from .test_gamedata import build_root
    from .test_gui import close, open_app, pump, save
    from .test_unlock_rewards import _row
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            game(window, False)
            page = window.show("rewards")
            plating, title = _row(page, "Metal Plating"), _row(page, "the First")
            assert off(page.unlock_btn)                         # nothing chosen
            _select(window, page.tree, [plating])
            assert not off(page.unlock_btn)
            _select(window, page.tree, [title])                 # unlocked already
            assert off(page.unlock_btn)
            _select(window, page.tree, [plating, title])
            assert not off(page.unlock_btn)
            _select(window, page.tree, [plating])
            game(window, True)                                  # the game runs
            assert off(page.unlock_btn)
            game(window, False)
            assert not off(page.unlock_btn)
            assert page._unlock() is not None                   # held: the list is filled again
            window.update()
            assert off(page.unlock_btn)
            _select(window, page.tree, [_row(page, "Metal Plating")])   # pending already
            assert off(page.unlock_btn)
            window.held.undo()
            window.on_held()                                    # taken back: on again
            _select(window, page.tree, [_row(page, "Metal Plating")])
            assert not off(page.unlock_btn)
        finally:
            close(window)


# --- the Outfits page -----------------------------------------------------------------------

def test_copy_an_outfit_is_greyed_while_the_game_runs(tmp_path):
    from nms_save_vault.core import testing

    from nms_savecraft import config

    from .test_gui import close, open_app, pump
    from .test_outfits_page import a_save
    from .test_play_unlocks import data_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, a_save("First"), name="First", saved_at=1_790_000_000)
    window = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "d"))),
                      folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False)
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        game(window, False)
        page = window.show("outfits")
        full = [b for b, o in zip(page.buttons, page.found) if not o.empty]
        empty = [b for b, o in zip(page.buttons, page.found) if o.empty]
        assert full and empty and not any(off(b) for b in full)
        assert all(off(b) for b in empty)                   # as before
        game(window, True)
        assert all(off(b) for b in page.buttons)
        game(window, False)
        full = [b for b, o in zip(page.buttons, page.found) if not o.empty]
        assert not any(off(b) for b in full)
        page.read()                                         # drawn again while it runs
        game(window, True)
        page.read()
        assert all(off(b) for b in page.buttons)
    finally:
        close(window)


# --- the Find items page --------------------------------------------------------------------

def test_show_in_its_inventory_waits_for_a_row(app):
    page = app.show("items")
    assert off(page.go)                             # nothing found yet
    page.search("metal plat")
    assert page.rows and off(page.go)               # found, nothing chosen
    _select(app, page.tree, [next(iter(page.rows))])
    assert not off(page.go)
    page.search("metal plat")                       # the same row stays chosen
    assert page.tree.selection() and not off(page.go)
    page.search("nothing like it")
    assert off(page.go)
    page.search("")
    assert off(page.go)


# --- the Inventories page -------------------------------------------------------------------

def _refused(make) -> bool:
    from nms_savecraft.edits import EditError
    try:
        make()
    except EditError:
        return True
    return False


def _rooted(folder, **fields):
    """A made-up save (tests/test_inventory_edits.py) with ``fields`` (name -> inventory)
    besides its own, written to ``folder`` and read back as the edits read a save."""
    from nms_save_vault.core import api, testing

    from .test_inventory_edits import save
    made = save()
    made["BaseContext"]["PlayerStateData"].update(fields)
    testing.write_steam_save(folder, 1, made, name="Main")
    return api.read_member(api.scan_save_dir(folder).slots[1].newest).root


def test_what_the_tool_buttons_ask_is_what_each_edit_refuses_or_not(tmp_path):
    """Repair all, Fill all and Sort are greyed exactly where the edit would answer that there
    is nothing to do; a stack's Fill or Recharge too."""
    from nms_save_vault.core import api

    from nms_savecraft import gamedata
    from nms_savecraft import inventory_edits as ie

    from .test_inventory_edits import data_root, inv, slot, where
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = _rooted(
        tmp_path / "st_76561198000000001",
        Chest3Inventory=inv(*(slot("CASING", 20, 20, x, y, "Product") for y in range(2)
                              for x in range(4)), group="Chest"),          # full, sorted
        Chest4Inventory=inv(slot("CASING", 3, 20, 0, 0, "Product"),
                            slot("OXYGEN", 5, 9999, 1, 0), group="Chest"),  # not sorted
        Chest5Inventory=inv(slot("JET1", 100, 100, 0, 0, "Technology", damage=1.0),
                            slot("JET1", -1, 100, 1, 0, "Technology"), group="Chest"))
    seen = {"repairs": set(), "fills": set(), "sorts": set()}
    for found in api.inventories_of(root):
        at = where(found.field)
        for name, ask, edit in (
                ("repairs", ie.repairs, lambda: ie.repair_all(root, at)),
                ("fills", ie.fills, lambda: ie.fill_all(root, at)),
                ("sorts", lambda i: ie.sorts(i, data), lambda: ie.sort(root, at, data))):
            assert ask(found) == (not _refused(edit)), (name, found.field)
            seen[name].add(ask(found))
        for s in found.slots:
            ref = ie.SlotRef(tuple(found.where), s.number, s.item, s.x, s.y)
            assert ie.fillable(s) == (not _refused(lambda: ie.fill(root, ref, data))), s
    assert all(answers == {True, False} for answers in seen.values()), seen


def _shown(app, page, **changed):
    """The inventory shown, as ``changed`` (dataclasses.replace) makes it, drawn."""
    from dataclasses import replace
    page.container = replace(page.container, **changed)
    page.sel = page._picked = None
    page.draw()
    return {b.cget("text"): not off(b) for b in page.tool_buttons}


def test_the_inventory_tools_wait_for_something_to_do(app, monkeypatch):
    from dataclasses import replace

    from nms_savecraft import inventory_edits as ie
    game(app, False)
    page = app.show("inventories")
    app.update()
    c = page.container                  # the exosuit's: Oxygen 250, Metal Plating 3; 5 slots
    oxygen, casing = sorted(c.slots, key=lambda s: s.x)
    full = [replace(s, amount=s.max_amount) for s in (oxygen, casing)]
    tools = _shown(app, page)
    assert tools == {"Add item...": True, "Repair all": False, "Fill all": True,
                     "Sort...": True,           # with its ways now
                     "Open all slots": True,    # the game data gives no limit: it says so
                     # a technology inventory's only
                     "Supercharge all slots": False, "Revert supercharged": False}
    assert _shown(app, page, slots=())["Sort..."] is False      # nothing to sort
    assert _shown(app, page, slots=tuple(full))["Fill all"] is False
    assert _shown(app, page, slots=(replace(oxygen, kind="Technology", damage=1.0),
                                    casing))["Repair all"]
    assert _shown(app, page, slots=c.slots, valid=((0, 0), (1, 0)))["Add item..."] is False
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 5, "max_height": 1, "max_slots": 5})
    assert _shown(app, page, slots=c.slots, valid=c.valid)["Open all slots"] is False
    assert _shown(app, page, valid=((0, 0), (1, 0)))["Open all slots"] is True
    game(app, True)
    assert not any(_shown(app, page, valid=c.valid).values())
    game(app, False)
    assert any(_shown(app, page).values())


def _entries(page, monkeypatch, x, y) -> dict:
    import tkinter as tk
    from types import SimpleNamespace

    from nms_savecraft.gui import pages_inventory
    shown = {}

    def popup(menu, *_a):
        shown.update((menu.entrycget(i, "label"), entry_state(menu, i))
                     for i in range(menu.index("end") + 1) if menu.type(i) == "command")
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0))
    return shown


def test_a_stack_s_menu_greys_fill_when_full_and_move_with_nowhere_to_go(app, monkeypatch):
    from dataclasses import replace
    game(app, False)
    page = app.show("inventories")
    app.update()
    c = page.container
    oxygen, casing = sorted(c.slots, key=lambda s: s.x)
    _shown(app, page)
    menu = _entries(page, monkeypatch, oxygen.x, oxygen.y)
    assert menu["Fill to the limit"] == "normal"
    assert menu["Move to another inventory..."] == menu["Copy to another inventory..."] == "normal"
    _shown(app, page, slots=(replace(oxygen, amount=oxygen.max_amount), casing))
    assert _entries(page, monkeypatch, oxygen.x, oxygen.y)["Fill to the limit"] == "disabled"
    tech = replace(oxygen, kind="Technology", amount=-1, max_amount=100)    # the game's -1
    _shown(app, page, slots=(tech, casing))
    assert _entries(page, monkeypatch, oxygen.x, oxygen.y)["Recharge"] == "disabled"
    _shown(app, page, slots=(replace(tech, amount=50), casing))
    assert _entries(page, monkeypatch, oxygen.x, oxygen.y)["Recharge"] == "normal"
    _shown(app, page, slots=c.slots)
    monkeypatch.setattr(page, "_targets", lambda: [])     # no other inventory has room
    menu = _entries(page, monkeypatch, oxygen.x, oxygen.y)
    why = ": no other inventory has a free slot"        # said
    assert menu["Move to another inventory..." + why] \
        == menu["Copy to another inventory..." + why] == "disabled"


def test_the_add_item_window_s_add_waits_for_an_item_chosen(app):
    from tkinter import ttk

    from nms_savecraft.gui import pages_inventory
    seen = []

    def look():
        win = next(w for w in app.winfo_children() if w.winfo_class() == "Toplevel"
                   and w.title() == "NMS Savecraft - Add item")
        frm = win.winfo_children()[0]
        tree = next(w for w in frm.winfo_children()[2].winfo_children()
                    if isinstance(w, ttk.Treeview))
        add = next(b for row in frm.winfo_children() for b in row.winfo_children()
                   if isinstance(b, ttk.Button) and b.cget("text") == "Add")
        entry = next(w for w in frm.winfo_children() if isinstance(w, ttk.Entry))
        seen.append(off(add))                           # nothing chosen
        tree.selection_set(tree.get_children()[0])
        app.update()
        seen.append(off(add))                           # one chosen
        entry.insert("end", "nothing is called this")   # the list empties
        app.update()
        seen.append(off(add))
        win.destroy()
    app.after(50, look)
    assert pages_inventory.add_item_dialog(app, app, app.snapshot.data) is None
    assert seen == [True, False, True]


# --- the Raw view window --------------------------------------------------------------------

def test_the_raw_view_s_buttons_wait_for_a_text_to_find_and_a_field_to_copy(app):
    from nms_savecraft import rawview
    from nms_savecraft.gui import rawview as view_mod
    view = view_mod.RawView(app, {"Name": "Swift", "Data": [0] * 600}, rawview.names_of(None),
                            "made up")
    try:
        app.update()
        assert off(view.next_btn) and off(view.prev_btn)            # nothing to find
        assert off(view.copy_path_btn) and off(view.copy_value_btn)  # no field chosen
        view.query.set("swift")
        assert not off(view.next_btn) and not off(view.prev_btn)
        view.query.set("   ")
        assert off(view.next_btn)
        name, data = view.tree.get_children()
        _select(app, view.tree, [name])
        assert not off(view.copy_path_btn) and not off(view.copy_value_btn)
        view.expand(data)
        more = view.tree.get_children(data)[-1]                     # the "more..." row
        assert view.rows[more].more is not None
        _select(app, view.tree, [more])
        assert off(view.copy_path_btn) and off(view.copy_value_btn)
        view.more(more)                                             # the next page in its place
        app.update()
        assert off(view.copy_path_btn)
    finally:
        view.win.destroy()


# --- the Settings page ----------------------------------------------------------------------

def test_clear_the_cache_waits_for_something_in_it(app):
    page = app.show("settings")
    cache = app.cache_dir
    if not any(p.is_file() for p in cache.iterdir()):     # the read keeps what it decoded
        (cache / "made-up").write_bytes(b"x")
    page._describe()
    assert not off(page.clear_btn)
    page.clear_btn.invoke()
    assert not cache.exists() and off(page.clear_btn)
    cache.mkdir()
    (cache / "made-up").write_bytes(b"x")                 # a later read kept one again
    page.on_snapshot(app.snapshot)
    assert not off(page.clear_btn)


# --- Clear sort, on every page that has it --------------------------------------------------

def _clear_sort(page):
    from tkinter import ttk
    found, todo = [], [page]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, ttk.Button) and w.cget("text") == "Clear sort":
            found.append(w)
    (button,) = found
    return button


def test_clear_sort_waits_for_a_list_sorted(app):
    for key in ("assets", "items", "storage", "rewards", "saves"):
        page = app.show(key)
        button = _clear_sort(page)
        trees = [t for t in _trees(page) if getattr(t, "sorter", None) is not None]
        assert trees and off(button), key                  # as the rows came in
        for tree in trees:
            tree.sorter.by(tree["columns"][0])
            assert not off(button), key
            button.invoke()
            assert off(button), key
    page = app.show("assets")                              # each kind keeps its own sort
    button = _clear_sort(page)
    page.sorter.by("name")
    page.show_kind("ship")
    assert off(button)
    page.show_kind("")
    assert not off(button)
    button.invoke()


def _trees(page):
    from tkinter import ttk
    found, todo = [], [page]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, ttk.Treeview):
            found.append(w)
    return found
