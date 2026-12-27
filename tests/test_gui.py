"""The window on made-up saves: it reads them on a worker thread, lists their assets, finds an
item and jumps to its slot, lists the saves; and the settings it keeps. Nothing real is read:
the live folder, the cache, the settings and the game data are all in tmp_path."""
from __future__ import annotations

import sys
import time

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config
from nms_savecraft.gui import app as app_module
from nms_savecraft.gui import loader

from .test_gamedata import build_root
from .test_items import inventory, slot
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it
from nms_savecraft.gui.widgets import MODIFIER_BITS



def system_of(platform: str) -> str:
    """Tk's windowing system on ``platform`` (sys.platform), as widgets.windowing_system says
    it with a window: "win32", "aqua" on a Mac, else "x11"."""
    return {"win32": "win32", "darwin": "aqua"}.get(platform, "x11")


SYSTEM = system_of(sys.platform)
#: The state bit of the key that picks several in a made-up mouse event: Ctrl, Command on a
#: Mac (widgets.MODIFIER_BITS).
CTRL = MODIFIER_BITS[SYSTEM]["ctrl"]

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def open_app(**kw):
    """A window for a test. Making a Tk interpreter now and then fails to read Tcl's own
    init.tcl on some machines (e.g. Microsoft Store Python, "No error"), or another of its own
    library files (auto.tcl, under many test processes at once): that is retried; a machine
    with no display is skipped."""
    tk = pytest.importorskip("tkinter")
    from nms_savecraft.gui.app import App
    for attempt in range(3):
        try:
            return App(**kw)
        except tk.TclError as exc:
            text = str(exc)
            glitch = "usable" in text or "tcl_findLibrary" in text or (
                "couldn't read file" in text and ".tcl" in text)
            if not glitch:
                pytest.skip(f"no display: {exc}")
            time.sleep(0.2)
    pytest.fail("Tcl could not start three times running")


def close(window):
    """Close a window and free its Tk objects here, on the main thread: left to the garbage
    collector, they could be freed on a worker thread, which breaks Tcl for the process."""
    import gc
    window.destroy()
    gc.collect()


def save(name):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0), slot("CASING", 3, 1, kind="Product")),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP,
                                                         "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 2))}],
    }}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Second"), name="Second", saved_at=1_790_000_100)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    return live, settings, tmp_path / "cache"


def test_the_loader_reads_saves_assets_items_and_names(world):
    live, settings, cache = world
    said = []
    snap = loader.load(settings, cache, folders=[live], history=False, progress=said.append)
    assert said[0] == "reading the saves"
    assert [(r.name, r.place.slot, r.readable) for r in snap.saves] == [
        ("First", 1, True), ("Second", 2, True)]
    assert {c.asset.name for c in snap.index.copies} == {"Swift"}
    assert snap.data is not None and snap.data_note == "game data 7.13"
    assert len(snap.found.stacks) == 6


@pytest.mark.parametrize("base, expected", [(4233, "7.13"), (4232, "7.12"), (4000, "before 7.12"),
                                            (5000, "after 7.13"), (None, "")])
def test_a_save_s_version_is_named_by_the_release_that_writes_it(tmp_path, base, expected):
    assert loader.release_of(build_root(tmp_path / "d"), base) == expected
    assert loader.release_of(None, base) == ""


def test_without_game_data_the_note_says_none_came_with_savecraft(tmp_path):
    data, note = loader.game_data(config.Settings(game_data=str(tmp_path / "nothing")))
    assert data is None and "came with Savecraft" in note


def test_settings_are_kept_and_read_back(tmp_path):
    assert config.load() == config.Settings()          # nothing kept yet (a temp user folder)
    chosen = config.Settings(theme="dark", game_data=str(tmp_path))
    config.save(chosen)
    assert config.load() == chosen
    (config.app_dir() / "settings.json").write_text("{damaged", encoding="utf-8")
    assert config.load() == config.Settings()
    (config.app_dir() / "settings.json").write_text('{"theme": "neon", "extra": 1}', encoding="utf-8")
    assert config.load() == config.Settings()


@pytest.fixture
def app(world):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    try:
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    window.withdraw()
    deadline = time.time() + 30
    while window.snapshot is None and time.time() < deadline:
        window.update()
        time.sleep(0.02)
    assert window.snapshot is not None, window.status_text.get()
    yield window
    close(window)


def test_the_window_lists_every_copy_and_one_row_per_asset_when_asked(app):
    """A save lists every ship it holds (sorted by save file, the player sees every ship they
    know is in that save); one row per asset,
    the newest save's copy, only when the box is ticked. The kind counts follow."""
    page = app.pages["assets"]
    assert sorted(c.place.slot for c in page.rows.values()) == [1, 2]
    assert all("1 elsewhere" in page.tree.item(i, "values")[-1] for i in page.rows)
    assert page.kinds.item("all", "values")[1] == "2"
    assert page.count.cget("text").startswith("2 shown  -  every copy in every save")
    page.one_per_asset.set(True)
    page.fold()
    assert [c.place.slot for c in page.rows.values()] == [2]          # the newer save's copy
    assert page.kinds.item("all", "values")[1] == "1"
    assert "one row per asset" in page.count.cget("text")
    page.one_per_asset.set(False)
    page.fold()
    assert len(page.rows) == 2
    page.filter_text.set("nothing like it")
    assert page.rows == {}
    assert app.status_text.get().startswith("2 saves on Steam")


def test_finding_an_item_jumps_to_its_slot(app):
    items = app.show("items")
    items.search("metal plat")                         # Metal Plating, by the game's name
    assert len(items.rows) == 2
    first = next(iter(items.rows))
    items.tree.selection_set(first)
    items._open()
    page = app.pages["inventories"]
    assert app.current == "inventories"
    assert page.container.field == "Inventory" and page.sel is not None
    assert (page.sel.item, page.sel.amount) == ("CASING", 3)


def test_the_asset_card_opens_its_inventory_and_the_saves_are_listed(app):
    assets = app.pages["assets"]
    iid = next(iter(assets.rows))
    assets.tree.selection_set(iid)
    app.update()
    assets._open_selected()
    page = app.pages["inventories"]
    assert (page.container.owner, page.container.index) == ("ship", 0)
    saves = app.show("saves")
    rows = [saves.tree.item(i, "values") for i in saves.tree.get_children()]
    assert [(r[0], r[6]) for r in rows] == [("First", "7.13"), ("Second", "7.13")]


def test_a_change_of_settings_is_kept_and_read_again(app, monkeypatch):
    reads = []
    monkeypatch.setattr(app, "reload", lambda: reads.append(1))
    page = app.show("settings")
    page.theme.set("dark")
    page._save()
    assert config.load().theme == "dark" and reads == []    # the look alone: shown at once
    from dataclasses import replace
    app.apply_settings(replace(app.settings, storage="elsewhere"))
    assert config.load().storage == "elsewhere" and reads == [1]


@pytest.fixture
def editable(world, tmp_path, monkeypatch):
    """The window over a live folder that may be changed: the game closed, dialogs answered."""
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: "Heron")
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                         watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        yield window, asked, live
        close(window)


def applied(window):
    """Apply All Changes, as the Changes page's button does: the held changes are written."""
    from nms_savecraft.gui import actions
    first = window.snapshot
    result = actions.apply_all(window)
    assert result is not None and result.status == "done", result
    assert not window.held
    pump(window, lambda: window.snapshot is not first)
    return result


def ship_names(live):
    from nms_save_vault.core import api
    out = []
    for n in (1, 2):
        root = api.read_member(api.scan_save_dir(live).slots[n].newest).root
        out.append(api.get(api.items(root, "BaseContext", "PlayerStateData", "ShipOwnership")[0], "Name"))
    return out


def test_a_rename_from_the_card_starts_the_vault_writes_and_can_be_undone(editable, tmp_path):
    from nms_savecraft.gui import actions
    app, asked, live = editable
    assert not app.read_only
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)  # Swift
    actions.rename_asset(app, copy)
    assert ship_names(live) == ["Swift", "Swift"] and len(app.held) == 1    # held, not written
    applied(app)
    assert "There is no vault yet" in asked[0]                       # asked before starting one
    assert (tmp_path / "vault").is_dir()
    assert ship_names(live) == ["Swift", "Heron"]
    changes = app.show("changes")
    changes.on_snapshot(app.snapshot)
    (iid,) = changes.tree.get_children()
    assert changes.rows[iid]["what"] == "rename ship 'Swift' to 'Heron'"
    actions.undo_change(app, changes.rows[iid])
    assert ship_names(live) == ["Swift", "Swift"]


def test_while_the_game_runs_the_card_offers_no_change(app):
    app._running = True
    page = app.pages["assets"]
    page._show_detail(next(iter(page.rows.values())))
    buttons = [w for w in page.detail.winfo_children() if w.winfo_class() == "TButton"]
    edit = next(b for b in buttons if b.cget("text") == "Edit ship...")   # a ship's
    assert edit.instate(["disabled"])


def pump(window, until, seconds=30):
    deadline = time.time() + seconds
    while not until() and time.time() < deadline:
        window.update()
        time.sleep(0.02)
    return until()


def test_a_page_that_fails_on_a_new_read_never_stops_the_window(app, monkeypatch):
    first = app.snapshot
    page = app.pages["assets"]
    monkeypatch.setattr(page, "on_snapshot", lambda snap: 1 / 0)
    app.reload()
    assert pump(app, lambda: app.snapshot is not first)
    assert "could not show" in app.status_text.get()
    second = app.snapshot
    monkeypatch.undo()
    app.reload()                                        # the window still takes new reads
    assert pump(app, lambda: app.snapshot is not second)


def test_settings_open_when_the_game_data_is_damaged(app):
    root = app.settings.game_data_dir()
    (root / "sets" / "200" / "set.json").write_text("{damaged", encoding="utf-8")
    page = app.show("settings")
    assert "cannot be read" in page.data_note.cget("text")


def test_two_accounts_saves_are_told_apart_and_opened_rightly(tmp_path):
    tk = pytest.importorskip("tkinter")
    one = tmp_path / "st_76561198000000001"
    two = tmp_path / "st_76561198000000002"
    testing.write_steam_save(one, 1, save("Main"), name="Main", saved_at=1_790_000_000)
    other = save("Main")
    other["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Resource"]["Seed"] = [True, "0x77"]
    testing.write_steam_save(two, 1, other, name="Main", saved_at=1_790_000_100)
    try:
        window = open_app(settings=config.Settings(), folders=[one, two], cache_dir=tmp_path / "c",
                     history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        inventories = window.show("inventories")
        assert len(inventories.places) == 2
        assert all("76561198" not in label for label in inventories.places)    # never the id
        assets = window.pages["assets"]
        for copy in [c for c in window.snapshot.index.copies if c.asset.kind == "ship"]:
            window.open_inventory(copy.place, "base", "ship", 0)
            assert inventories.places[inventories.save.get()].place == copy.place
    finally:
        close(window)


def test_a_new_read_keeps_the_inventory_and_slot_in_view(app):
    stack = next(s for s in app.snapshot.found.stacks if s.item == "CASING")
    app.open_inventory(stack.place, stack.context, stack.owner, stack.index, stack.field,
                       stack.x, stack.y)
    page = app.pages["inventories"]
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first)
    assert (page.container.field, page.sel.item) == ("Inventory", "CASING")


def test_the_top_search_finds_items_without_game_data_and_shows_every_kind(app):
    app.snapshot = loader.Snapshot(app.snapshot.live, app.snapshot.index, app.snapshot.found,
                                   app.snapshot.saves, None, "no game data", app.snapshot.accounts)
    app.search.delete(0, "end")
    app.search.insert(0, "oxygen")
    app._global_search()
    assert app.current == "items" and app.pages["items"].rows
    assets = app.show("assets")
    assets.kinds.selection_set("ship")
    app.update()
    app.search.delete(0, "end")
    app.search.insert(0, "nothing of the sort")
    app._global_search()
    assert app.current == "assets" and assets.kind == ""


def test_the_top_search_box_empties_once_it_has_sent_its_text(app):
    """The box only sends its text to the Assets filter or to Find
    items, once; kept there it looked like a live filter that clearing would undo."""
    for q, page, field in (("oxygen", "items", "query"), ("nothing of the sort", "assets",
                                                           "filter_text")):
        app.search.delete(0, "end")
        app.search.insert(0, q)
        app._global_search()
        assert app.current == page
        assert app.search.get() == app_module.SEARCH_HINT
        assert getattr(app.pages[page], field).get() == q


def exosuit(live, slot_no):
    from nms_save_vault.core import api
    root = api.read_member(api.scan_save_dir(live).slots[slot_no].newest).root
    (inv,) = [i for i in api.inventories_of(root) if i.field == "Inventory" and i.owner == "exosuit"]
    return {(s.x, s.y): (s.item, s.amount) for s in inv.slots}


def test_dragging_a_stack_moves_it_and_add_item_fills_a_free_slot(editable, monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft.gui import pages_inventory
    app, asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._press(SimpleNamespace(x=2, y=2))
    page._release(SimpleNamespace(x=3 * step + 2, y=2))
    assert pump(app, lambda: app.snapshot is not first)
    monkeypatch.setattr(pages_inventory, "add_item_dialog", lambda *a, **_k: ("OXYGEN", "Substance", 7))
    second = app.snapshot
    page._add()                                 # made from the save as held: (0, 0) is free
    assert pump(app, lambda: app.snapshot is not second)
    assert (0, 0) in exosuit(live, 2) and len(app.held) == 2              # nothing written yet
    applied(app)
    assert exosuit(live, 2)[(3, 0)] == ("OXYGEN", 250)
    assert exosuit(live, 2)[(0, 0)] == ("OXYGEN", 7)                      # the first free slot
    assert "There is no vault yet" in asked[0]


def test_ctrl_dragging_a_stack_duplicates_it_into_a_free_slot(editable):
    """Ctrl-drag duplicates a stack, but never an item that must not appear twice. Onto a slot that
    holds something, nothing changes; technology is never duplicated."""
    from types import SimpleNamespace

    from nms_savecraft.gui import pages_inventory
    app, asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    step = page.cell + pages_inventory.GAP
    ctrl = CTRL                                     # Ctrl (Command on a Mac)
    first = app.snapshot
    page._press(SimpleNamespace(x=2, y=2, state=ctrl))
    page._release(SimpleNamespace(x=3 * step + 2, y=2, state=ctrl))     # (0, 0) to (3, 0)
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert len(app.held) == 1 and "duplicate" in app.held.changes[0].what
    applied(app)
    got = exosuit(live, 2)
    assert got[(0, 0)] == got[(3, 0)] == ("OXYGEN", 250)
    held = len(app.held)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page._press(SimpleNamespace(x=2, y=2, state=ctrl))
    page._release(SimpleNamespace(x=3 * step + 2, y=2, state=ctrl))     # (3, 0) holds one now
    app.update()
    assert len(app.held) == held and "not empty" in asked[-1]


def test_the_toolbar_says_ctrl_drag_copies():
    import inspect

    from nms_savecraft.gui import pages_inventory
    assert "Ctrl-drag to copy" in inspect.getsource(pages_inventory)


def test_a_multitool_is_copied_from_the_card_into_another_save(world, tmp_path, monkeypatch):
    """The card's "Copy to another save...": the user picks the save; only that one changes."""
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    tool = {"Name": "Spark", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x7"]},
            "Seed": [True, "0x7"], "Store": {"Slots": []}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [tool]), (2, [empty])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)        # the only other save
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                         watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spark = next(c for c in window.snapshot.index.copies if c.asset.kind == "multitool")
            before = (live / "save.hg").read_bytes()
            assert actions.copy_to(window, spark) is not None
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [a.name for a in api.assets_of(root) if a.kind == "multitool"] == ["Spark"]
            assert (live / "save.hg").read_bytes() == before
        finally:
            close(window)


def test_an_error_names_its_reason_never_the_save_folder():
    from nms_savecraft.gui import actions
    exc = PermissionError(13, "Access is denied", r"C:\x\st_76561198000000001\save.hg")
    assert actions.why(exc) == "Access is denied" and "7656" not in actions.why(exc)


def test_the_core_s_warnings_are_shown_even_without_a_confirmation(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft.gui import actions
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    warned = SimpleNamespace(warnings=(SimpleNamespace(text="Two saves are mixed in this slot."),),
                             blocked=(), confirmations=frozenset())
    assert actions.confirm(None, warned, "Go?") is False and "mixed" in asked[0]
    quiet = SimpleNamespace(warnings=(), blocked=(), confirmations=frozenset())
    assert actions.confirm(None, quiet, "Go?") is True and len(asked) == 1


def test_a_stopped_write_is_settled_as_the_user_chooses(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import writer as w
    from nms_savecraft.gui import actions
    item = SimpleNamespace(op_id="op1", text="It stopped.", recommended="back",
                           choices=("forward", "back"))
    done = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 1)
    monkeypatch.setattr(w, "resolve", lambda session, op, choice, confirmed=(): done.append(
        (op, choice)) or SimpleNamespace(status="done", text=""))
    assert actions.settle(None, w.Interrupted(object(), [item])) is True
    assert done == [("op1", "back")]


def test_buttons_follow_the_game_starting_and_stopping(app, monkeypatch):
    from nms_save_vault.core import api
    saves = app.show("saves")
    saves.tree.selection_set(next(iter(saves.rows)))    # a save to act on
    app.update()
    changes = app.show("changes")
    changes._fill([{"what": "rename a ship", "undoable": True, "state": "in_your_save"}])
    changes.tree.selection_set("c0")                    # a change to undo
    app.update()
    monkeypatch.setattr(api, "game_running", lambda: False)
    app._check_running()
    assert not saves.rename_btn.instate(["disabled"]) and not changes.undo_btn.instate(["disabled"])
    monkeypatch.setattr(api, "game_running", lambda: True)
    app._check_running()
    assert saves.money_btn.instate(["disabled"]) and changes.undo_btn.instate(["disabled"])


def test_history_compares_the_save_now_with_a_vault_version(app, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nms_save_vault.core import api
    older = save("First")
    psd = older["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"][0]["Name"] = "Rust"
    psd["Inventory"]["Slots"][0]["Amount"] = 100
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    pid = next(c.playthrough for c in app.snapshot.index.copies)
    old = SimpleNamespace(valid=True, pid=pid, vid="old", meta_ts=1_700_000_000, play_time=3600,
                          name="First", data="save.hg", size_decompressed=0, base_version=4233)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [SimpleNamespace(id="e1", origin=None, members=[old])],
        read_file=lambda entry, path: data))
    page = app.show("history")
    page.on_snapshot(app.snapshot)
    assert list(page.versions) == ["now", "v0"]
    page.tree.selection_set(["now", "v0"])
    page.compare()
    rows = [page.changes.item(i, "values") for i in page.changes.get_children()]
    assert [(r[0], r[2]) for r in rows] == [("changed", "Swift")]
    items = {page.items.item(i, "values")[0]: page.items.item(i, "values")[1:] for i in page.items.get_children()}
    assert items["Oxygen"] == ("1,000", "1,150")              # exosuit and ship together


def test_a_ship_s_inventory_offers_to_make_it_the_current_ship(app):
    """U5: from the inventory too. Slot 2's save has one ship, the current one: offered greyed,
    never hidden."""
    page = app.show("inventories")
    stack = next(s for s in app.snapshot.found.stacks if s.owner == "ship")
    app.open_inventory(stack.place, "base", "ship", 0)
    assert page.owner_btn.instate(["disabled"])
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    from dataclasses import replace
    ships = [replace(copy, asset=replace(copy.asset, current=False))]
    page._owner_copy = lambda: ships[0]                 # as if another ship were in use
    page.draw()
    app.update()
    assert page.owner_btn.cget("text") == "Make it my current ship"


def test_on_first_start_the_saves_come_before_the_vault_s_history(world, monkeypatch):
    live, settings, cache = world
    calls = []
    real = loader.load

    def load(*args, **kw):
        calls.append(kw["history"])
        return real(*args, **{**kw, "history": False})
    monkeypatch.setattr(loader, "load", load)
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=True, watch=False)
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None and not window._loading)
        assert calls == [False, True]
        window.reload()                                 # later reads are whole at once
        assert pump(window, lambda: len(calls) == 3 and not window._loading)
        assert calls[2] is True
    finally:
        close(window)



def test_no_account_id_or_path_reaches_a_message():
    from nms_savecraft.gui import actions
    text = actions.scrub("could not be prepared ([WinError 32] in use: "
                         "C:\\Users\\a\\st_76561198000000001\\save.hg). Nothing was changed.")
    assert "7656" not in text and "Users" not in text and "Nothing was changed." in text
    assert "7656" not in actions.why(ValueError("st_76561198000000001 is busy"))


def test_putting_a_stopped_write_back_settles_it(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import writer as w
    from nms_savecraft.gui import actions
    items = [SimpleNamespace(op_id=f"op{n}", text="It stopped.", recommended="back",
                             choices=("forward", "back")) for n in (1, 2)]
    done = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 1)
    monkeypatch.setattr(w, "resolve", lambda session, op, choice, confirmed=(): done.append(op)
                        or SimpleNamespace(status="rolled_back", text=""))
    assert actions.settle(None, w.Interrupted(object(), items)) is True and done == ["op1", "op2"]



@pytest.mark.parametrize("text, gone, kept", [
    ("could not be prepared ([Errno 13] Permission denied: 'C:\\Users\\Alex Doe\\AppData"
     "\\st_76561198000000001\\save.hg'). Nothing was changed.",
     ("Doe", "AppData", "7656"), ("Nothing was changed.",)),
    ('in use: "D:\\Saves Folder\\NMS\\x.hg"', ("Saves Folder",), ("in use:",)),
    ("Best_Run and last_good stay; st_76561198000000001 goes", ("7656",), ("Best_Run", "last_good")),
    ("a wgs/000901F4_ABCDEF goes", ("000901F4",), ("goes",)),
])
def test_scrub_removes_whole_paths_and_only_account_folders(text, gone, kept):
    from nms_savecraft.gui import actions
    out = actions.scrub(text)
    assert not any(g in out for g in gone), out
    assert all(k in out for k in kept), out


def test_a_change_not_read_back_is_read_again_less_often_each_time(app, monkeypatch):
    import time as _time
    reads = []
    monkeypatch.setattr(app, "reload", lambda: reads.append(1))
    app.stale = True
    app._check_changes()
    assert reads == [1]
    app._check_changes()                                # too soon: the next try waits
    assert reads == [1]
    app._retry_at = _time.monotonic() - 1
    app._check_changes()
    assert reads == [1, 1] and app._retry_at - _time.monotonic() > 10   # waits longer now
    app.stale = False
    app._retry_at = 0
    app._check_changes()                                # read back: nothing more
    assert reads == [1, 1]



def test_a_multitool_is_moved_from_the_card_and_both_saves_change(world, tmp_path, monkeypatch):
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    spare = {"Name": "Spare", "Resource": {"Filename": "MODELS/T2.SCENE.MBIN", "Seed": [True, "0x8"]},
             "Seed": [True, "0x8"], "Store": {"Slots": []}}
    in_use = {"Name": "Main tool", "Resource": {"Filename": "MODELS/T1.SCENE.MBIN", "Seed": [True, "0x9"]},
              "Seed": [True, "0x9"], "Store": {"Slots": []}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [in_use, spare]), (2, [in_use, empty])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            copy = next(c for c in window.snapshot.index.copies
                        if c.asset.kind == "multitool" and c.asset.name == "Spare")
            assert actions.move_to(window, copy) is not None
            applied(window)
            tools = {}
            for n in (1, 2):
                root = api.read_member(api.scan_save_dir(live).slots[n].newest).root
                tools[n] = [a.name for a in api.assets_of(root) if a.kind == "multitool"]
            assert tools == {1: ["Main tool"], 2: ["Main tool", "Spare"]}
        finally:
            close(window)


def test_a_ship_gone_since_a_vault_version_is_got_back_into_the_save(world, tmp_path, monkeypatch):
    """History: a ship the save no longer has is copied back from an older version, into a
    free slot of the save as it is now; a version of an older game is refused."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import history
    from nms_savecraft.gui import actions
    from nms_savecraft.saveindex import facts_of
    live, settings, cache = world
    empty = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": {"Slots": []}}
    now = save("First")
    now["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(empty)
    testing.write_steam_save(live, 1, now, name="First", saved_at=1_790_000_000)
    older = save("First")
    rust = {"Name": "Rust", "Resource": {"Filename": SHIP, "Seed": [True, "0x77"]},
            "Inventory": inventory(slot("OXYGEN", 5, 0))}
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(rust)
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    versions = [history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg", 0, 4233)]
    monkeypatch.setattr(history, "versions", lambda pid, **kw: versions)
    monkeypatch.setattr(history, "read", lambda v, **kw: facts_of(data))
    monkeypatch.setattr(history, "read_root", lambda v, **kw: api.decode_save(data).root)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)

    def ships():
        root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
        return [a.name for a in api.assets_of(root) if a.kind == "ship"]
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("history")
            assert page.back_btn.instate(["disabled"])       # nothing picked to bring back yet
            def pick_rust():
                page.save.set(next(k for k, s in page.places.items() if s.place.slot == 1))
                page._fill()
                page.tree.selection_set(["now", "v0"])
                page.compare()
                gone = next(i for i in page.changes.get_children()
                            if page.changes.item(i, "values")[:3] == ("removed", "Ship", "Rust"))
                page.changes.selection_set([gone])
                window.update()
                assert not page.back_btn.instate(["disabled"])  # the game closed, a ship picked
            versions[0] = history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg",
                                          0, 4232)                  # the vault says an older game
            pick_rust()
            page.get_back()
            assert said and "7.13" in said[-1] and ships() == ["Swift"]
            versions[0] = history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg",
                                          0, 4233)
            pick_rust()
            page.get_back()
            applied(window)
            assert ships() == ["Swift", "Rust"]
            from nms_savecraft import writer
            (change,) = writer.changes(tmp_path / "vault")
            assert change["what"].startswith("copy 'Rust' back from the version of ")
        finally:
            close(window)


def test_a_comparison_never_gets_anything_back_into_another_save(world, tmp_path, monkeypatch):
    """Compare a version of save 1, then show save 2: the comparison is gone, and
    nothing of save 1's past is put into save 2."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import history
    from nms_savecraft.gui import actions
    from nms_savecraft.saveindex import facts_of
    live, settings, cache = world
    empty = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": {"Slots": []}}
    for n, name in ((1, "First"), (2, "Second")):
        now = save(name)
        now["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(empty)
        testing.write_steam_save(live, n, now, name=name, saved_at=1_790_000_000 + n)
    older = save("First")
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(
        {"Name": "Rust", "Resource": {"Filename": SHIP, "Seed": [True, "0x77"]},
         "Inventory": inventory(slot("OXYGEN", 5, 0))})
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    version = history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg", 0, 4233)
    monkeypatch.setattr(history, "versions", lambda pid, **kw: [version])
    monkeypatch.setattr(history, "read", lambda v, **kw: facts_of(data))
    monkeypatch.setattr(history, "read_root", lambda v, **kw: api.decode_save(data).root)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)

    def ships(n):
        root = api.read_member(api.scan_save_dir(live).slots[n].newest).root
        return [a.name for a in api.assets_of(root) if a.kind == "ship"]
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("history")
            page.save.set(next(k for k, s in page.places.items() if s.place.slot == 1))
            page._fill()
            page.tree.selection_set(["now", "v0"])
            page.compare()
            gone = next(i for i in page.changes.get_children()
                        if page.changes.item(i, "values")[:3] == ("removed", "Ship", "Rust"))
            page.changes.selection_set([gone])
            page.save.set(next(k for k, s in page.places.items() if s.place.slot == 2))
            page._fill()
            assert page.changes.get_children() == ()
            page.get_back()
            assert ships(1) == ["Swift"] and ships(2) == ["Swift"]
        finally:
            close(window)


def test_a_stack_never_goes_into_a_grave_and_its_slot_is_taken_before_asking(editable, monkeypatch):
    """The slot to move is fixed before the dialogs (a re-read while they are
    open changes nothing); a grave is never offered."""
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    page.inventories = [*page.inventories, replace_owner(page.container, "grave", "GraveInventory")]
    assert all(inv.owner != "grave" for inv in page._targets())
    offered = []
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")

    def pick(parent, app_, question, names, **_k):
        offered.append(names)
        if "save" in question:
            page.container = page.inventories[-1]         # a re-read while the dialog is open
            return 0
        return next(i for i, n in enumerate(names) if n.startswith("Exosuit"))
    monkeypatch.setattr(actions, "choose", pick)
    real_read = page._read
    page._read = lambda live_save: [*real_read(live_save),
                                    replace_owner(real_read(live_save)[0], "grave", "GraveInventory")]
    first = app.snapshot
    page._move_to_save(oxygen)
    assert pump(app, lambda: app.snapshot is not first)
    assert not any(n.startswith("Grave") for n in offered[-1])
    applied(app)
    assert (0, 0) not in exosuit(live, 2) and exosuit(live, 1)[(2, 0)] == ("OXYGEN", 250)


def replace_owner(inv, owner, field):
    from dataclasses import replace
    return replace(inv, owner=owner, field=field, where=("BaseContext", "PlayerStateData", field))


def test_a_stack_moves_to_another_save_from_its_slot_menu(editable, monkeypatch):
    """"Move to another save...": the save, then its inventory; the stack leaves one save and
    lands in the other's first free slot, in one write."""
    from nms_savecraft.gui import actions
    app, _asked, live = editable

    def pick(parent, app_, question, names, **_k):
        return 0 if "save" in question else next(i for i, n in enumerate(names)
                                                 if n.startswith("Exosuit"))
    monkeypatch.setattr(actions, "choose", pick)
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    assert [s.place.slot for s in page._other_saves()] == [1]
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    first = app.snapshot
    page._move_to_save(oxygen)
    assert pump(app, lambda: app.snapshot is not first)
    applied(app)
    assert (0, 0) not in exosuit(live, 2)
    assert exosuit(live, 1)[(2, 0)] == ("OXYGEN", 250)          # its first free slot


def test_a_write_that_stopped_is_offered_as_soon_as_savecraft_starts(world, tmp_path, monkeypatch):
    """Not only at the next change. The game could save over one of its saves
    before then, and a move that stopped between two saves could not be put back."""
    from types import SimpleNamespace

    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import writer as w
    from nms_savecraft.gui import actions
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    waiting = [SimpleNamespace(op_id="op1", app="nms-savecraft", text="It stopped.",
                               recommended="back", choices=("forward", "back", "leave"))]
    monkeypatch.setattr(api.LiveSession, "interrupted", lambda self: waiting)
    # a stopped write faked without a journal line: the quick look would find none
    from nms_savecraft import writer as _writer
    monkeypatch.setattr(_writer, "look_needed", lambda *_a, **_k: True)
    asked, done = [], []
    monkeypatch.setattr(actions, "choose", lambda parent, app, q, names, **_k: asked.append(q) or 1)

    def resolve(session, op, choice, confirmed=()):
        done.append((op, choice))
        waiting.clear()
        return SimpleNamespace(status="rolled_back", text="")
    monkeypatch.setattr(w, "resolve", resolve)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: bool(done))
            assert done == [("op1", "back")] and "stopped part-way" in asked[0]
        finally:
            close(window)


def test_the_changes_page_names_every_save_a_change_wrote():
    """A move names both slots, the one it landed in first."""
    from nms_savecraft.gui import pages_other
    assert pages_other.slot_text({"slot": 2, "also": [{"slot": 1}]}) == "2, 1"
    assert pages_other.slot_text({"slot": 4}) == "4"


def test_a_multitool_is_exported_to_a_file_and_imported_into_another_save(world, tmp_path, monkeypatch):
    """Phase 9: the card's "Export to a file..." writes the file; "Import from a file..."
    puts it into the save the user picks."""
    import json

    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import share
    from nms_savecraft.gui import actions
    live, settings, cache = world
    store = {"Slots": [], "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1}
    tool = {"Name": "Spark", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x7"]},
            "Seed": [True, "0x7"], "Store": store}
    empty = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},   # as a real save
             "Seed": [False, "0x0"], "Store": store}                             # keeps one
    for slot_no, tools in ((1, [tool]), (2, [empty])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    file = tmp_path / "out" / "Spark.scm"
    file.parent.mkdir()
    dialogs = {}
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename",
                        lambda **k: dialogs.update(save=k) or str(file))
    monkeypatch.setattr(actions.filedialog, "askopenfilenames",
                        lambda **k: dialogs.update(open=k) or (str(file),))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))

    def second_emptied(later):
        """The game saved the second save since, with its multi-tool slot empty again."""
        empty_again = save("Second")
        empty_again["BaseContext"]["PlayerStateData"]["Multitools"] = [dict(empty)]
        testing.write_steam_save(live, 2, empty_again, name="Second",
                                 saved_at=int(time.time()) + later)     # newer than the import
        window.reload()
        first = window.snapshot
        assert pump(window, lambda: window.snapshot is not first)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spark = next(c for c in window.snapshot.index.copies if c.asset.kind == "multitool")
            assert actions.export_to(window, spark) == file
            assert (dialogs["save"]["initialfile"], dialogs["save"]["defaultextension"]) == (
                "multitool-Spark.scm", ".scm")
            assert ("Savecraft multi-tool", "*.scm") in dialogs["save"]["filetypes"]
            assert share.read_shared(file.read_bytes()).name == "Spark"
            nomnom = tmp_path / "out" / "Spark.mlt"            # NomNom's name: NomNom's format
            monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(nomnom))
            assert actions.export_to(window, spark) == nomnom
            assert json.loads(nomnom.read_bytes())["FileVersion"] == 2
            monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(file))
            labels = [window.snapshot.save_label(s.place, s.member.save_name)
                      for s in window.snapshot.live.saves if s.place.platform == "steam"]
            monkeypatch.setattr(actions, "choose", lambda *a, **k: next(
                i for i, s in enumerate(window.snapshot.live.saves) if s.place.slot == 2))
            assert actions.import_from(window) is not None, said
            listed = dialogs["open"]["filetypes"][0][1].split()
            assert {"*.scs", "*.scm", "*.scp", "*.scc", "*.nmsasset.json", "*.shp"} <= set(listed)
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [a.name for a in api.assets_of(root) if a.kind == "multitool"] == ["Spark"]
            doc = json.loads(file.read_bytes())
            # a file of a newer game is taken too: test_newer_saves.py
            file.write_bytes(b"not an asset")
            assert actions.import_from(window) is None and "not an asset file" in said[-1]
            asked = []
            monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
            older = tmp_path / "out" / "Spark.nmsasset.json"       # the first files' name
            doc["game"]["base_version"] = 4232                     # game 7.12
            doc["entry"]["Zq1"] = 1                                # a field 7.13 keeps no more
            older.write_text(json.dumps(doc), encoding="utf-8")
            monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(older),))
            second_emptied(100)
            assert actions.import_from(window) is not None, said[-2:]
            applied(window)
            assert "older game version" in asked[0] and "1 dropped" in asked[0]
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            (put,) = api.items(root, "BaseContext", "PlayerStateData", "Multitools")
            assert api.get(put, "Name") == "Spark" and "Zq1" not in put
            asked.clear()
            other = tmp_path / "out" / "Lent.wp0"          # a goatfungus file: readable names
            lent = dict(tool, Name="Lent", Seed=[True, "0x8"])
            other.write_text(json.dumps(lent), encoding="utf-8")
            monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(other),))
            second_emptied(200)
            got = actions.import_from(window)
            assert got is not None, said[-2:]
            applied(window)
            assert "goatfungus file" in asked[0]
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [a.name for a in api.assets_of(root) if a.kind == "multitool"] == ["Lent"]
            assert labels
        finally:
            close(window)


def test_a_stopped_write_waits_for_the_game_to_close_and_is_offered_once(world, tmp_path, monkeypatch):
    """The game is asked again when the offer is due; while it runs nothing
    is offered, and the offer comes with the next read after it closed, once."""
    from types import SimpleNamespace

    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    waiting = [SimpleNamespace(op_id="op1", app="nms-savecraft", text="It stopped.",
                               recommended="back", choices=("back", "leave"))]
    monkeypatch.setattr(api.LiveSession, "interrupted", lambda self: waiting)
    # a stopped write faked without a journal line: the quick look would find none
    from nms_savecraft import writer as _writer
    monkeypatch.setattr(_writer, "look_needed", lambda *_a, **_k: True)
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a[2]) and None)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            monkeypatch.setattr(api, "game_running", lambda: True)    # it started meanwhile
            assert pump(window, lambda: window.snapshot is not None)
            for _ in range(20):
                window.update()
            assert asked == []
            monkeypatch.setattr(api, "game_running", lambda: False)
            first = window.snapshot
            window.reload()
            assert pump(window, lambda: window.snapshot is not first and bool(asked))
            again = window.snapshot
            window.reload()
            assert pump(window, lambda: window.snapshot is not again)
            for _ in range(20):
                window.update()
            assert len(asked) == 1
        finally:
            close(window)


@pytest.mark.parametrize("action", ["amount", "remove"])
def test_an_edit_goes_to_the_save_shown_when_it_began(editable, monkeypatch, action):
    """A re-read while the dialog is open, in which the shown save
    cannot be read for a moment, made the page fall back to the first save; the edit went
    there."""
    from nms_savecraft.gui import messagebox as sd
    from nms_savecraft.gui import messagebox

    from nms_savecraft.gui import actions
    app, asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    slot = page.sel
    before1 = exosuit(live, 1)
    data_file = live / "save3.hg"                       # slot 2, member A
    good = data_file.read_bytes()

    calls = []

    def dialog(*a, **k):
        calls.append(a)
        if len(calls) > 1:                              # "start a vault?": yes
            return True
        data_file.write_bytes(b"\x00" * 64)              # half-written by another app
        first = app.snapshot
        app.reload()
        assert pump(app, lambda: app.snapshot is not first)
        data_file.write_bytes(good)
        return 77 if action == "amount" else True
    monkeypatch.setattr(sd, "askinteger", dialog)
    monkeypatch.setattr(messagebox, "askyesno", dialog)
    first = app.snapshot
    (page._amount if action == "amount" else page._remove)(slot)
    pump(app, lambda: app.snapshot is not first and not app._loading, seconds=10)
    actions.apply_all(app)
    pump(app, lambda: not app._loading, seconds=10)
    assert exosuit(live, 1) == before1, asked          # never the other save
    held = exosuit(live, 2).get((0, 0))
    edited = ("OXYGEN", 77) if action == "amount" else None
    # the save shown is edited, or the core refuses it as changed since (it was rewritten)
    assert held == edited or (held == ("OXYGEN", 250) and "changed since" in asked[-1]), asked


def test_an_edit_that_cannot_be_built_is_said_and_changes_nothing(editable):
    """An error from building the edit on an odd save reached Tk,
    which shows nothing."""
    from nms_savecraft.gui import actions
    app, asked, live = editable
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 2)
    before = (live / "save3.hg").read_bytes()

    def odd(root):
        raise KeyError("a field this save does not have")
    assert actions.run_edit(app, place, odd) is None
    assert "Savecraft could not make this change" in asked[-1] and "KeyError" not in asked[-1]
    assert (live / "save3.hg").read_bytes() == before


def test_a_change_runs_off_the_tk_thread_and_nothing_else_starts_meanwhile(editable, monkeypatch):
    """The window keeps painting while a save is rebuilt and written
    (seconds for a big one); a second change, a read and closing all wait."""
    import threading

    from nms_savecraft import edits, writer
    from nms_savecraft.gui import actions
    app, asked, live = editable
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 2)
    seen, tried = {}, threading.Event()
    real = writer.make_held

    def meanwhile():                                    # on the Tk thread, during the work
        seen["second"] = actions.run_edit(app, place, lambda r: edits.rename_save(r, "Twice"))
        loading = app._loading
        app.reload()
        seen["read"] = app._loading != loading
        app._close()
        tried.set()

    def slow(*a, **k):
        seen["thread"] = threading.current_thread().name
        app_after_done = tried.wait(10)
        seen["waited"] = app_after_done
        return real(*a, **k)
    monkeypatch.setattr(writer, "make_held", slow)
    app.after(50, meanwhile)
    result = actions.run_edit(app, place, lambda r: edits.rename_save(r, "Once"))
    assert result is not None and len(app.held) == 1
    assert seen == {"thread": "savecraft-write", "waited": True, "second": None, "read": False}
    assert app.winfo_exists()                           # not closed mid-write


def test_the_inventory_page_keeps_one_decoded_version_per_save(editable):
    """Every version the game saved used to stay in memory."""
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks if s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    for name in ("One", "Two"):
        first = app.snapshot
        assert actions.run_edit(app, stack.place, lambda r, n=name: edits.rename_save(r, n)) is not None
        assert pump(app, lambda: app.snapshot is not first and not app._loading)
        app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    assert sum(1 for k in page._decoded if k[0] == stack.place) == 1


def test_while_a_change_is_made_nothing_else_runs_and_a_read_comes_once_after(editable, monkeypatch):
    """From its first question to its end a change holds the
    window: the start-up offer waits, closing waits, a read asked meanwhile runs once after
    it, and the status bar does not keep saying it is still at work."""
    from nms_savecraft import edits
    from nms_savecraft.gui import actions, loader
    app, _asked, live = editable
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 2)
    assert pump(app, lambda: not app._loading)
    reads = []
    real_load = loader.load
    monkeypatch.setattr(loader, "load", lambda *a, **k: reads.append(1) or real_load(*a, **k))
    from nms_savecraft import writer
    opened = []
    real_open = writer.open_session
    monkeypatch.setattr(writer, "open_session", lambda *a, **k: opened.append(1) or real_open(*a, **k))
    seen = {}

    def question(*a, **k):                              # the confirm question of the change
        app._offered = False
        before = len(opened)
        app._offer_stopped()                            # unguarded, it opens a session
        seen["offer"] = len(opened) - before
        app._offered = True                             # (and not offered after, in this test)
        app.reload()
        seen["working"] = app.working
        return answer[0]
    monkeypatch.setattr(actions.messagebox, "askyesno", question)
    monkeypatch.setattr(actions, "confirm", lambda app_, plan, q, **_kw: question())
    for answer in ([True], [False]):
        name = "Held" if answer[0] else "Asked"
        assert actions.run_edit(app, place, lambda r: edits.rename_save(r, name)) is not None
        assert pump(app, lambda: not app._loading)
        reads.clear()
        result = actions.apply_all(app)                 # its questions come when it is applied
        assert app.winfo_exists() and not app.working and seen["working"]
        assert seen["offer"] == 0
        assert pump(app, lambda: not app._loading)
        assert len(reads) == 1, reads                   # one read, after the change
        if answer == [True]:
            assert result.status == "done"
        else:
            assert result is None and "making the change" not in app.status_text.get()


def test_closing_waits_for_the_change_being_made(editable):
    """Closing during a change (its question included) waits for it to end."""
    app, _asked, _live = editable
    from nms_savecraft.gui import actions
    closed = []
    app.destroy = lambda: closed.append(1)              # this window only; removed below
    try:
        with actions.change(app):
            app._close()
            for _ in range(40):
                app.update()
            assert closed == []
        assert pump(app, lambda: bool(closed), seconds=5)
    finally:
        del app.destroy


def test_closing_again_while_waiting_sets_one_retry(editable, monkeypatch):
    """Each click of the window's X while a change is written set another 500 ms retry; one
    waits, however many clicks."""
    app, _asked, _live = editable
    from nms_savecraft.gui import actions
    real_after, retries = app.after, []

    def after(ms, fn=None, *args):
        if fn is not None and getattr(fn, "__name__", "") in ("_close", "_close_again"):
            retries.append(ms)
        return real_after(ms, fn, *args) if fn is not None else real_after(ms)
    monkeypatch.setattr(app, "after", after)
    closed = []
    app.destroy = lambda: closed.append(1)              # this window only; removed below
    try:
        with actions.change(app):
            for _ in range(5):
                app._close()
            assert len(retries) == 1 and closed == []
        assert pump(app, lambda: bool(closed), seconds=5)
        assert closed == [1]
    finally:
        del app.destroy


def test_closing_waits_for_work_on_a_thread_of_its_own(editable):
    """Thinning the vault or downloading an update (side jobs) runs on a thread the user waits
    on: the window closes after it, not in the middle of it."""
    app, _asked, _live = editable
    closed = []
    app.destroy = lambda: closed.append(1)              # this window only; removed below
    try:
        app.side_jobs += 1
        app._close()
        for _ in range(40):
            app.update()
        assert closed == []
        app.side_jobs -= 1
        assert pump(app, lambda: bool(closed), seconds=5)
    finally:
        del app.destroy



def test_a_read_asked_during_a_stand_alone_read_is_run(editable, monkeypatch):
    """A read off the Tk thread outside a change (the currencies dialog's, a
    copy's) put a read asked meanwhile aside, and nothing ran it."""
    from nms_savecraft.gui import actions, loader
    app, _asked, _live = editable
    assert pump(app, lambda: not app._loading)
    reads = []
    real_load = loader.load
    monkeypatch.setattr(loader, "load", lambda *a, **k: reads.append(1) or real_load(*a, **k))
    app.after(10, app.reload)                                       # on the Tk thread, meanwhile
    import time as _time
    actions.busy(app, "Reading...", lambda: _time.sleep(0.3))
    assert pump(app, lambda: bool(reads) and not app._loading)


def test_a_save_replaced_within_the_same_second_shows_its_new_stacks(editable):
    """The inventory view's cache knows a replaced file by its id, not only by
    its size and time (a write of the same size within one second keeps both)."""
    import os
    app, _asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    assert exosuit(live, 2)[(0, 0)] == ("OXYGEN", 250)
    data = live / "save3.hg"
    before = data.stat()
    root = save("Second")
    root["BaseContext"]["PlayerStateData"]["Inventory"]["Slots"][0]["Amount"] = 260
    staging = live.parent / "staging"
    testing.write_steam_save(staging, 2, root, name="Second", saved_at=1_790_000_100)
    os.replace(staging / "save3.hg", data)                          # a new file, same size
    os.utime(data, ns=(before.st_mtime_ns, before.st_mtime_ns))     # and the same time
    assert data.stat().st_size == before.st_size
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    held = {(s.x, s.y): s.amount for s in page.container.slots}
    assert held[(0, 0)] == 260


def test_a_save_picked_while_another_is_read_shows_its_own_inventories(editable, monkeypatch):
    """A save is decoded off the Tk thread (seconds for a big one); one picked meanwhile is
    shown with its own inventories, never with those of the one that was being read."""
    import time as _time

    from nms_save_vault.core import api

    from nms_savecraft.gui import pages_inventory
    app, _asked, live = editable
    page = app.show("inventories")
    page._decoded.clear()
    labels = {s.place.slot: k for k, s in page.places.items()}
    real = api.read_member
    slow = {"first": True}

    def read(member):
        if slow.pop("first", False):
            _time.sleep(0.3)                             # the first save is a big one
        return real(member)
    monkeypatch.setattr(api, "read_member", read)

    def pick_the_other():
        page.save.set(labels[1])
        page._fill_containers()
    page.save.set(labels[2])
    app.after(50, pick_the_other)
    page._fill_containers()
    assert page.save.get() == labels[1]
    key1 = next(k for k in page._decoded if k[0].slot == 1)
    assert page.inventories == [i for i in page._decoded[key1] if pages_inventory.listed(i)]


def test_copy_currencies_and_get_back_wait_while_a_change_is_made(editable, monkeypatch):
    """None of them starts while a change is being made."""
    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a) or None)
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    place = copy.place
    history_page = app.show("history")
    with actions.change(app):
        assert actions.copy_to(app, copy) is None
        assert actions.set_currencies(app, place) is None
        history_page.get_back()
    assert asked == [] and not any(isinstance(w, __import__("tkinter").Toplevel)
                                   for w in app.winfo_children())


def test_several_selected_assets_are_parked_at_once(world, tmp_path, monkeypatch):
    """Several at once: with two spare multi-tools selected, the row's menu offers to
    park the two in storage; each is its own held change, and both land in the vault's storage,
    out of their save."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import storage
    from nms_savecraft.gui import actions
    live, settings, cache = world

    def tool(name, seed):
        return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                           "Seed": [True, f"0x{seed}"]},
                "Seed": [True, f"0x{seed}"], "Store": {"Slots": [], "ValidSlotIndices": [],
                                                       "Width": 3, "Height": 1}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [tool("Main tool", 1), tool("Spare A", 2), tool("Spare B", 3)]),
                           (2, [tool("Main tool", 1), empty, empty])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "")
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("assets")
            page.refresh()
            spares = [i for i, c in page.rows.items() if c.asset.name.startswith("Spare")]
            assert len(spares) == 2
            page.tree.selection_set(spares)
            menu = page.row_menu(spares[0], "")
            labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                      if menu.type(i) == "command"]
            assert "Park the 2 selected in storage" in labels
            assert set(page.tree.selection()) == set(spares)        # the selection stays
            n = actions.park_many(window, [page.rows[i] for i in spares])
            assert n == 2 and len(window.held.changes) == 2, (
                told, n, [c.what for c in window.held.changes], window.status_text.get())
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
            assert [a.name for a in api.assets_of(root) if a.kind == "multitool"] == ["Main tool"]
            kept = list(storage.storage_dir(tmp_path / "vault").glob("*.json"))
            assert len(kept) == 2
        finally:
            close(window)


def test_several_selected_assets_move_to_one_save_after_one_question(world, tmp_path,
                                                                      monkeypatch):
    """Move the N selected to another save... asks which save once; each is its own move."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def tool(name, seed):
        return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                           "Seed": [True, f"0x{seed}"]},
                "Seed": [True, f"0x{seed}"], "Store": {"Slots": [], "ValidSlotIndices": [],
                                                       "Width": 3, "Height": 1}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [tool("Main tool", 1), tool("Spare A", 2), tool("Spare B", 3)]),
                           (2, [tool("Main tool", 1), empty, empty])):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    questions = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: questions.append(
        (q, names)) or 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spares = [c for c in window.snapshot.index.copies if c.asset.name.startswith("Spare")]
            page = window.show("assets")
            page.refresh()
            rows = [i for i, c in page.rows.items() if c.asset.name.startswith("Spare")]
            page.tree.selection_set(rows)
            menu = page.row_menu(rows[0], "")
            labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                      if menu.type(i) == "command"]
            assert {"Copy the 2 selected to another save...",
                    "Move the 2 selected to another save..."} <= set(labels)
            assert actions.move_many(window, spares) == 2
            assert len(questions) == 1 and questions[0][0] == "Move the 2 selected into which save?"
            applied(window)
            names = {n: {a.name for a in api.assets_of(api.read_member(
                api.scan_save_dir(live).slots[n].newest).root) if a.kind == "multitool"}
                for n in (1, 2)}
            assert names == {1: {"Main tool"}, 2: {"Main tool", "Spare A", "Spare B"}}
        finally:
            close(window)


def test_several_selected_assets_are_copied_to_one_save(world, tmp_path, monkeypatch):
    """Copy the N selected to another save... asks which save once; each is its own change,
    and the save they come from keeps them."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def tool(name, seed):
        return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                           "Seed": [True, f"0x{seed}"]},
                "Seed": [True, f"0x{seed}"], "Store": {"Slots": [], "ValidSlotIndices": [],
                                                       "Width": 3, "Height": 1}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [tool("Main tool", 1), tool("Spare A", 2), tool("Spare B", 3)]),
                           (2, [tool("Main tool", 1), empty, empty])):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    questions = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: questions.append(q) or 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spares = [c for c in window.snapshot.index.copies if c.asset.name.startswith("Spare")]
            assert actions.copy_many(window, spares) == 2
            assert questions == ["Copy the 2 selected into which save?"]
            applied(window)
            names = {n: sorted(a.name for a in api.assets_of(api.read_member(
                api.scan_save_dir(live).slots[n].newest).root) if a.kind == "multitool")
                for n in (1, 2)}
            assert names == {1: ["Main tool", "Spare A", "Spare B"],
                             2: ["Main tool", "Spare A", "Spare B"]}
        finally:
            close(window)


def test_several_selected_assets_are_exported_to_one_folder(world, tmp_path, monkeypatch):
    """Export the N selected to files...: one folder asked once, a file each, never over a
    file there; the saves are only read."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import share
    from nms_savecraft.gui import actions
    live, settings, cache = world

    def tool(name, seed):
        return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                           "Seed": [True, f"0x{seed}"]},
                "Seed": [True, f"0x{seed}"], "Store": {"Slots": []}}
    root = save("S1")
    root["BaseContext"]["PlayerStateData"]["Multitools"] = [
        tool("Main tool", 1), tool("Spare A", 2), tool("Spare B", 3)]
    root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
    testing.write_steam_save(live, 1, root, name="S1", saved_at=1_790_000_001)
    out = tmp_path / "files"
    out.mkdir()
    (out / "multitool-Spare-A.scm").write_bytes(b"mine")                  # there already: kept
    told = []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spares = [c for c in window.snapshot.index.copies if c.asset.name.startswith("Spare")]
            written = actions.export_many(window, spares)
            assert sorted(p.name for p in written) == ["multitool-Spare-A (2).scm",
                                                       "multitool-Spare-B.scm"]
            assert (out / "multitool-Spare-A.scm").read_bytes() == b"mine"
            import json
            assert all(json.loads(p.read_bytes())["kind"] == "multitool" for p in written)
            assert all(json.loads(p.read_bytes())["format"] == share.FORMAT for p in written)
            assert "2 files saved" in told[-1] and not window.held
        finally:
            close(window)


def test_the_storage_page_says_when_nothing_is_parked(app):
    from nms_savecraft.gui import pages_storage
    page = app.show("storage")
    # what to do, not "0 in storage"
    assert not page.rows and page.count.cget("text") == pages_storage.EMPTY
    assert [w.cget("text") for w in page.card.winfo_children()
            if w.winfo_class() == "TLabel"] == [pages_storage.EMPTY]


def test_a_nomnom_file_of_another_kind_s_suffix_is_written_as_nomnom_s_own(app, tmp_path, monkeypatch):
    """A ship saved as .mlt was written in Savecraft's format, which neither NomNom
    nor Savecraft then read; the dialog offers only the kind's own NomNom suffix."""
    from nms_savecraft.gui import actions
    seen = {}

    def ask(**k):
        seen.update(k)
        return str(tmp_path / "Swift.mlt")
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", ask)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    written = actions.export_to(app, copy)
    assert written == tmp_path / "Swift.shp" and b'"FileVersion":2' in written.read_bytes()
    assert ("NomNom file", "*.shp") in seen["filetypes"]


def test_a_nomnom_name_swapped_on_export_never_writes_over_a_file_unasked(app, tmp_path, monkeypatch):
    """Another kind's NomNom extension chosen (Swift.mlt) becomes Swift.shp, and
    the Swift.shp there is never replaced unasked."""
    from nms_savecraft.gui import actions
    (tmp_path / "Swift.shp").write_bytes(b"mine")
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "Swift.mlt"))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    assert actions.export_to(app, copy) is None
    assert (tmp_path / "Swift.shp").read_bytes() == b"mine" and "Replace it?" in asked[0]


def test_a_file_already_there_with_its_own_name_is_asked_about_once(app, tmp_path, monkeypatch):
    """The Platform.scv chosen over the one there was asked about twice:
    Windows' box asks, then Savecraft asked again, because the box gives the path with "/"
    and the same path with its own suffix read as another file."""
    from nms_savecraft import share
    from nms_savecraft.gui import actions
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    there = tmp_path / ("Swift" + share.SUFFIXES["ship"])
    there.write_bytes(b"old")
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename",
                        lambda **k: there.as_posix())      # as Windows' box returns it
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    written = actions.export_to(app, copy)
    assert asked == [] and written == there and there.read_bytes() != b"old"


def test_a_ship_is_exported_as_goatfungus_s_file_by_its_extension(app, tmp_path, monkeypatch):
    """Phase 9: .sh0 chosen writes goatfungus's file (the bare entry, readable names)."""
    import json

    from nms_savecraft import share
    from nms_savecraft.gui import actions
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "Swift.sh0"))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(share, "readable_names", lambda data: {
        next(iter(json.loads(share.api.dumps_named({"Name": 0})))): "Name"})
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    written = actions.export_to(app, copy)
    assert written == tmp_path / "Swift.sh0" and json.loads(written.read_bytes())["Name"] == "Swift"


def test_a_savecraft_file_is_written_with_its_kind_s_extension(app, tmp_path, monkeypatch):
    """A ship's file is .scs; given another kind's .sc extension, it is
    named for its own kind."""
    from nms_savecraft import share
    from nms_savecraft.gui import actions
    seen = {}

    def ask(**k):
        seen.update(k)
        return str(tmp_path / "Swift.scm")
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", ask)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    written = actions.export_to(app, copy)
    assert written == tmp_path / "Swift.scs" and share.read_shared(written.read_bytes()).kind == "ship"
    assert (seen["initialfile"], seen["defaultextension"]) == ("ship-Swift.scs", ".scs")
    assert ("Savecraft ship", "*.scs") in seen["filetypes"]


def test_a_companion_is_exported_from_its_card_and_imported_into_another_save(world, tmp_path,
                                                                             monkeypatch):
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def pet(name, seed=0):
        return {"CreatureID": "^QUAD_PET" if name else "^", "CustomName": name,
                "CreatureSeed": [bool(name), f"0x{seed:X}"], "BirthTime": 1_700_000_000 + seed if name else 0,
                "Biome": {"Biome": "Lush"}, "Descriptors": []}
    for slot_no, pets in ((1, [pet("Fang", 5)]), (2, [pet("Mine", 6), pet("")])):
        root = save("First" if slot_no == 1 else "Second")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Pets"], psd["UnlockedPetSlots"] = pets, [True] * len(pets)
        psd["PetAccessoryCustomisation"] = [{"Data": [{"SelectedCustomisation": "^"}]} for _ in pets]
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    file = tmp_path / "Fang.scc"
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(file))
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(file),))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            fang = next(c for c in window.snapshot.index.copies
                        if c.asset.kind == "companion" and c.asset.name == "Fang")
            assert action(window.pages["assets"].actions_of(fang), "Export to a file...")() \
                == file, said
            monkeypatch.setattr(actions, "choose", lambda *a, **k: next(
                i for i, s in enumerate(window.snapshot.live.saves) if s.place.slot == 2))
            assert actions.import_from(window) is not None, said
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [a.name for a in api.assets_of(root) if a.kind == "companion"] == ["Mine", "Fang"]
        finally:
            close(window)


def test_several_files_are_imported_into_one_save(world, tmp_path, monkeypatch):
    """Import from a file... with several files: one question for the save, a change for each
    file that goes in; one that cannot is named with why, and the others go in all the same."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def pet(name, seed=0):
        return {"CreatureID": "^QUAD_PET" if name else "^", "CustomName": name,
                "CreatureSeed": [bool(name), f"0x{seed:X}"], "BirthTime": 1_700_000_000 + seed if name else 0,
                "Biome": {"Biome": "Lush"}, "Descriptors": []}
    for slot_no, pets in ((1, [pet("Fang", 5), pet("Wolf", 7)]), (2, [pet("Mine", 6), pet(""), pet("")])):
        root = save("First" if slot_no == 1 else "Second")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Pets"], psd["UnlockedPetSlots"] = pets, [True] * len(pets)
        psd["PetAccessoryCustomisation"] = [{"Data": [{"SelectedCustomisation": "^"}]} for _ in pets]
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    out = tmp_path / "files"
    out.mkdir()
    junk = out / "junk.scs"
    junk.write_bytes(b"not a file")
    said = []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            pets = [c for c in window.snapshot.index.copies
                    if c.asset.kind == "companion" and c.asset.name in ("Fang", "Wolf")]
            files = actions.export_many(window, pets)
            assert len(files) == 2
            monkeypatch.setattr(actions.filedialog, "askopenfilenames",
                                lambda **k: tuple(str(f) for f in [*files, junk]))
            asked = []
            monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: asked.append(q) or next(
                i for i, s in enumerate(window.snapshot.live.saves) if s.place.slot == 2))
            assert actions.import_from(window) is not None, said
            assert asked == ["Put the 2 files into which save?"]
            assert "2 of the 3 files" in said[-1] and "junk.scs" in said[-1]
            # the window shows where they went: the last one selected
            assert pump(window, lambda: not window.stale and not window._loading)
            page = window.pages["assets"]
            assert window.current == "assets"
            (row,) = page.tree.selection()
            assert page.rows[row].place.slot == 2 and page.rows[row].asset.kind == "companion"
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert sorted(a.name for a in api.assets_of(root) if a.kind == "companion") == \
                ["Fang", "Mine", "Wolf"]
        finally:
            close(window)


def test_a_companion_s_traits_are_set_from_its_card(world, tmp_path, monkeypatch):
    """User job 6: Traits... on a companion's card; the change is held like any other."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Pets"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Fang", "CreatureSeed": [True, "0x5"],
                    "Traits": [0.25, -0.5, 1.0], "Biome": {"Biome": "Lush"}, "Descriptors": []}]
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "traits_dialog", lambda app_, now, **_k: (
        {"Aggression": 0.75} if now == {"Helpfulness": 0.25, "Aggression": -0.5,
                                         "Independence": 1.0} else None))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            fang = next(c for c in window.snapshot.index.copies if c.asset.kind == "companion")
            assert action(window.pages["assets"].actions_of(fang), "Traits...")() is not None
            applied(window)
            after = api.read_member(api.scan_save_dir(live).slots[1].newest).root
            pets = api.items(after, "BaseContext", "PlayerStateData", "Pets")
            assert api.items(pets[0], "Traits") == [0.25, 0.75, 1.0]
        finally:
            close(window)


def test_a_card_action_waits_until_a_change_is_read_back(app, monkeypatch):
    """Actions built from what the window shows used to wait for nothing."""
    from nms_savecraft.gui import actions
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a) or None)
    monkeypatch.setattr(actions, "ask_name", lambda *a, **k: asked.append(a) or None)
    for name in ("askyesno", "showinfo", "showerror"):
        monkeypatch.setattr(actions.messagebox, name, lambda *a, **k: asked.append(a) or False)
    monkeypatch.setattr(actions, "run_edit", lambda *a, **k: asked.append(a))
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    app.stale = True
    try:
        for action in (actions.copy_to, actions.move_to, actions.rename_asset, actions.make_current,
                       actions.park, actions.forget_location):
            assert action(app, copy) is None
    finally:
        app.stale = False
    assert asked == []


def test_a_second_stopped_write_during_an_undo_is_said(app, monkeypatch):
    """It used to escape the button's callback as a traceback."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    said = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(writer, "undo_readiness", lambda change: "")
    monkeypatch.setattr(actions, "settle", lambda app_, stopped: True)

    def stopped(*a, **k):
        raise writer.Interrupted(session=None, pending=())
    monkeypatch.setattr(writer, "prepare_undo", stopped)
    assert actions.undo_change(app, {"what": "rename ship"}) is None
    assert any("stopped part-way" in s for s in said)


def test_a_stack_is_copied_to_another_save_from_its_slot_menu_and_stays(editable, monkeypatch):
    from nms_savecraft.gui import actions
    app, _asked, live = editable

    def pick(parent, app_, question, names, **_k):
        return 0 if "save" in question else next(i for i, n in enumerate(names)
                                                 if n.startswith("Exosuit"))
    monkeypatch.setattr(actions, "choose", pick)
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    first = app.snapshot
    page._move_to_save(oxygen, copy=True)
    assert pump(app, lambda: app.snapshot is not first)
    applied(app)
    assert exosuit(live, 2)[(0, 0)] == ("OXYGEN", 250)          # it stays
    assert exosuit(live, 1)[(2, 0)] == ("OXYGEN", 250)


def test_a_slot_action_that_asks_first_asks_nothing_while_a_change_is_read_back(editable, monkeypatch):
    """The first question of an inventory action came before the guard (a deferred finding)."""
    from nms_savecraft.gui import messagebox
    simpledialog = messagebox

    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a) or None)
    monkeypatch.setattr(simpledialog, "askinteger", lambda *a, **k: asked.append(a) or None)
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a) or False)
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    app.stale = True
    try:
        page._amount(oxygen)
        page._remove(oxygen)
        page._move_to(oxygen)
        page._add((3, 3))
    finally:
        app.stale = False
    assert asked == []


def test_a_comparison_whose_list_changed_while_it_read_is_dropped(app, monkeypatch):
    """The read let the save box refill the list; the rows of one save were then
    recorded as another's, and Get it back copied one save's past into the other."""
    from nms_savecraft.gui import actions
    page = app.show("history")
    page.versions = {"a": "older", "b": "newer"}
    page.tree.insert("", "end", iid="a", values=("x",))
    page.tree.insert("", "end", iid="b", values=("y",))
    page.tree.selection_set(("a", "b"))
    monkeypatch.setattr(page, "_facts", lambda iid: None)

    def busy(app_, text, work):
        result = work()
        page.versions = {}              # the list was filled again meanwhile
        return result
    monkeypatch.setattr(actions, "busy", busy)
    page._compared = (None, {}, None)
    page.compare()
    assert page._compared == (None, {}, None)
    assert "changed while" in app.status_text.get()


def test_a_stack_copied_to_another_save_comes_only_from_a_save_of_the_newest_version(editable, monkeypatch):
    """The copy used to never check its source's game version (S10)."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    app, asked, live = editable
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: 0 if "save" in q else next(
        i for i, n in enumerate(names) if n.startswith("Exosuit")))
    monkeypatch.setattr(writer, "source_readiness", lambda member, root: "That save is older.")
    edits_made = []
    monkeypatch.setattr(actions, "run_edit", lambda *a, **k: edits_made.append(a))
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    page._move_to_save(next(s for s in page.container.slots if s.item == "OXYGEN"), copy=True)
    assert edits_made == [] and "That save is older." in asked


def test_the_card_stays_on_an_asset_its_save_saved_again(app):
    """Any save of its slot (a new time, state or member) used to clear it."""
    import dataclasses

    from nms_savecraft.gui import pages_assets
    page = app.pages["assets"]
    c = next(iter(page.rows.values()))
    later = dataclasses.replace(c, saved_at=c.saved_at + 60, state="other",
                                place=dataclasses.replace(c.place, member="B"))
    assert pages_assets.same_asset(c, later)
    assert not pages_assets.same_asset(c, dataclasses.replace(
        c, asset=dataclasses.replace(c.asset, key="another")))


def test_the_banner_shows_when_savecraft_cannot_tell_whether_the_game_runs(app, monkeypatch):
    """It started as "cannot tell", so that answer changed nothing."""
    from nms_save_vault.core import api
    from nms_savecraft.gui.app import App
    monkeypatch.setattr(api, "game_running", lambda: None)
    app._running = App.UNKNOWN
    app._check_running()
    assert app.read_only and app.right_text.get() == "game running: read-only"
    # the banner names it too: "read-only mode"
    assert app.banner.winfo_manager() and app.banner.cget("text").startswith("Read-only mode:")


def test_a_comparison_whose_list_is_refilled_before_it_reads_is_dropped(app, monkeypatch):
    """The worker looked the versions up while the list was refilled."""
    from nms_savecraft.gui import actions
    page = app.show("history")
    page.versions = {"a": "older", "b": "newer"}
    page.tree.insert("", "end", iid="a", values=("x",))
    page.tree.insert("", "end", iid="b", values=("y",))
    page.tree.selection_set(("a", "b"))
    monkeypatch.setattr(page, "_facts_of", lambda held: None)

    def busy(app_, text, work):
        page.versions = {}              # the list was filled again before the read ran
        return work()
    monkeypatch.setattr(actions, "busy", busy)
    page.compare()
    assert "changed while" in app.status_text.get()


def fire(widget, sequence, x=0, y=0):
    """Run what ``widget`` binds to ``sequence``, as an event at (x, y) would: a test window has
    no keyboard focus and no place on the screen, so a generated event never arrives.
    "<Button-3>" means a right-click: the one this system's mouse makes
    (widgets.right_buttons: <Button-2> on a Mac)."""
    import re

    from nms_savecraft.gui.widgets import right_buttons
    if sequence == "<Button-3>":
        sequence = right_buttons(widget)[0]
    command = re.search(r"\[(\S+)", widget.bind(sequence)).group(1)
    fields = ["0"] * 19                 # tkinter's %# %b %f %h %k %s %t %w %x %y ... %D
    fields[8], fields[9], fields[14] = str(x), str(y), str(widget)
    return widget.tk.call(command, *fields)


def commands(menu) -> dict:
    """A menu's entries: label -> (index, state)."""
    return {menu.entrycget(i, "label"): (i, entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"}


def card_buttons(page) -> list[str]:
    return [w.cget("text") for w in page.detail.winfo_children() if w.winfo_class() == "TButton"]


def action(groups, text: str):
    """What the entry ``text`` of an asset's actions (itemactions.of_asset) does; it must be
    on, not greyed."""
    return next(a.command for group in groups for a in group if a.text == text and not a.why)


def test_every_list_goes_home_and_end_and_marks_the_row_under_the_mouse(app):
    """Home and End did nothing in the lists; the row under the mouse is now marked."""
    from nms_savecraft.gui import widgets
    page = app.pages["assets"]
    page.group.set("Save")
    page.refresh()
    tree = page.tree
    groups = tree.get_children("")
    assert len(groups) == 2
    assert fire(tree, "<End>") == "break"
    assert tree.selection() == (tree.get_children(groups[-1])[-1],) == (tree.focus(),)
    fire(tree, "<Home>")
    assert tree.selection() == (groups[0],)
    assert page.kinds.bind("<Home>") and app.show("items").tree.bind("<End>")
    assert str(tree.tag_configure(widgets.HOVER, "background")) == app.p["hover_bg"]
    row = tree.get_children(groups[0])[0]
    widgets.hover(tree, groups[0])
    assert tree.tag_has(widgets.HOVER) == (groups[0],)
    widgets.hover(tree, row)
    assert tree.tag_has(widgets.HOVER) == (row,) and "group" in tree.item(groups[0], "tags")
    fire(tree, "<Leave>")
    assert tree.tag_has(widgets.HOVER) == ()


def test_the_asset_in_use_has_a_star_after_its_name(app):
    """The ship in use has an asterisk after its name; the card says it in words."""
    page = app.pages["assets"]
    iid = next(i for i, c in page.rows.items() if c.place.slot == 2)
    assert page.rows[iid].asset.current is True and page.tree.set(iid, "name") == "Swift *"
    page._show_detail(page.rows[iid])
    labels = [w for w in page.detail.winfo_children() if w.winfo_class() in ("TLabel", "Text")]
    assert labels[0].cget("text") == "Swift"
    rows = [[w.cget("text") for w in f.winfo_children()] for f in page.detail.winfo_children()
            if f.winfo_class() == "TFrame"]
    assert ["In use", "yes"] in rows


def test_a_row_s_menu_offers_what_its_card_does_and_shows_only_or_sorts_by_a_cell(app):
    """Right-click a row for its actions, to show only the rows with the value of the
    cell under the mouse, or to sort by that column."""
    page = app.pages["assets"]
    page.refresh()
    first = next(i for i, c in page.rows.items() if c.place.slot == 1)
    app._running = True                             # read-only: changes are off, as on the card
    menu = page.row_menu(first, "save")
    assert page.tree.selection() == (first,)        # right-click selects the row
    app.update()
    card = card_buttons(page)
    entries = commands(menu)
    # a greyed entry says why after its words; the button says it on hover;
    # the menu has Import from a file... too, right after Export to a file... (import and
    # export together), the page's own button, not the card's
    words = [label.split(": ")[0] for label in entries if label != "Import from a file..."]
    assert words[:len(card)] == card
    assert "Edit ship..." in card                   # a ship's name is set there (2026-12-06)
    assert entries["Edit ship..."][1] == "disabled" and entries["Show every copy"][1] == "normal"
    app._running = False
    assert commands(page.row_menu(first, "save"))["Edit ship..."][1] == "normal"
    assert "Show only Name: Swift" in commands(page.row_menu(first, "name"))   # not its star
    label = f"Show only Save: {page.tree.set(first, 'save')}"
    menu = page.row_menu(first, "save")
    menu.invoke(commands(menu)[label][0])
    assert [c.place.slot for c in page.rows.values()] == [1]
    assert page.only_bar.winfo_manager()            # the way back is in sight
    menu = page.row_menu(next(iter(page.rows)), "save")
    menu.invoke(commands(menu)["Clear Filter"][0])
    assert sorted(c.place.slot for c in page.rows.values()) == [1, 2]
    assert not page.only_bar.winfo_manager()

    def order():
        return [page.rows[i].place.slot for i in page.tree.get_children("")]
    menu = page.row_menu(next(iter(page.rows)), "save")
    menu.invoke(commands(menu)["Sort by Save (ascending)"][0])
    assert order() == [1, 2]
    menu = page.row_menu(next(iter(page.rows)), "save")
    menu.invoke(commands(menu)["Sort by Save (descending)"][0])
    assert order() == [2, 1]
    page.refresh()                                  # a new read keeps the order
    assert order() == [2, 1]


def test_the_context_the_game_does_not_load_is_tinted(tmp_path):
    """Both contexts are listed (they are); the rows of the one the game does not load
    now look slightly different, assets and stacks alike."""
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    root = save("Trip")
    expedition = save("Trip")["BaseContext"]
    expedition["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Ark"
    root.update({"ActiveContext": "Season", "ExpeditionContext": expedition})
    testing.write_steam_save(live, 1, root, name="Trip")
    try:
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "c", history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        page = window.pages["assets"]
        tinted = {page.tree.set(i, "name"): "other_context" in page.tree.item(i, "tags")
                  for i in page.rows}
        assert tinted == {"Swift *": True, "Ark *": False}
        assert str(page.tree.tag_configure("other_context", "background")) == window.p["other_context"]
        items = window.show("items")
        items.search("oxygen")
        where = {items.tree.set(i, "where"): "other_context" in items.tree.item(i, "tags")
                 for i in items.rows}
        assert len(where) == 4 and all(t == ("(expedition)" not in w) for w, t in where.items())
    finally:
        close(window)


def test_escape_closes_savecraft_s_own_windows_as_cancel_does(app, monkeypatch):
    import tkinter as tk

    from nms_save_vault.core import api

    from nms_savecraft.gui import actions, pages_inventory
    made = []
    # the game closed whatever this machine runs (it opens no window while the game runs)
    monkeypatch.setattr(api, "game_running", lambda: False)
    app._check_running()

    class Hidden(tk.Toplevel):                      # never on the screen, nothing to grab
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            made.append(self)

        def grab_set(self):
            pass
    monkeypatch.setattr(tk, "Toplevel", Hidden)

    left_open = []

    def escape(win) -> None:
        try:
            fire(win, "<Escape>")
        finally:
            if win.winfo_exists():                  # never a test that waits for ever
                left_open.append(win.title())
                win.destroy()

    def escape_soon():
        app.after(20, lambda: escape(made[-1]))
    escape_soon()
    assert actions.choose(app, app, "Which one?", ["one", "two"], title="Pick") is None
    escape_soon()
    assert pages_inventory.add_item_dialog(app, app, app.snapshot.data) is None
    actions.set_currencies(app, app.snapshot.live.saves[0].place)
    page = app.pages["assets"]
    page._copies(next(iter(page.rows.values())))
    for win in made[2:]:
        escape(win)
    assert len(made) == 4 and left_open == []


def test_a_slot_names_its_item_in_the_lines_it_has_room_for():
    """A slot shows its item's name, not only the amount."""
    from nms_savecraft.gui.pages_inventory import cell_lines
    assert cell_lines("Oxygen", 10, len, 2) == ["Oxygen"]
    assert cell_lines("Chromatic Metal", 10, len, 2) == ["Chromatic", "Metal"]
    assert cell_lines("Chromatic Metal", 10, len, 1) == ["Chromatic\u2026"]
    assert cell_lines("Superconducting Fibre", 10, len, 2) == ["Supercond\u2026", "Fibre"]
    assert cell_lines("A B C D E F", 3, len, 2) == ["A B", "C\u2026"]


def test_every_slot_shows_its_item_s_name(app):
    page = app.show("inventories")
    stack = next(s for s in app.snapshot.found.stacks if s.item == "CASING")
    page.canvas.winfo_width = lambda: 800             # a window of a usual size
    app.open_inventory(stack.place, stack.context, stack.owner, stack.index, stack.field)
    cv = page.canvas
    for (x, y), name in (((0, 0), "Oxygen"), ((1, 0), "Metal Plating")):
        shown = [i for i in cv.find_withtag(f"name{x}_{y}")      # the look's words, not
                 if cv.itemcget(i, "fill") == app.p["slot_text"]]  # their outline's copies
        assert " ".join(cv.itemcget(i, "text") for i in shown) == name


def test_the_window_gets_the_gil_back_at_once_from_a_reading_worker(app):
    """The window was very sluggish while the vault's history was read. The worker
    decodes saves in pure Python; each Tk call waited up to a timer tick (about 12 ms on
    Windows) for the GIL. Below a millisecond the wait is next to nothing."""
    import sys
    assert sys.getswitchinterval() < 0.001


def test_held_changes_are_listed_taken_back_newest_first_and_applied_together(editable):
    """One list of changes across the saves; Undo takes back the newest;
    Apply All Changes writes them; the window shows the saves as held meanwhile."""
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    one, two = (next(s.place for s in app.snapshot.live.saves if s.place.slot == n) for n in (1, 2))
    for place, name in ((one, "Uno"), (two, "Dos"), (one, "Eins")):
        first = app.snapshot
        assert actions.run_edit(app, place, lambda r, n=name: edits.rename_save(r, n)) is not None
        assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("changes")
    rows = [page.held_tree.item(i, "values") for i in page.held_tree.get_children()]
    assert [r[0] for r in rows] == ["3", "2", "1"] and "Eins" in rows[0][1]       # newest first
    assert app.nav_buttons["changes"].cget("text").endswith("(3)")
    assert {r.name for r in app.snapshot.saves} == {"Eins", "Dos"}                # shown as held
    assert ship_names(live) == ["Swift", "Swift"]                                 # none written
    first = app.snapshot
    assert actions.undo_held(app).what == "rename the save to 'Eins'"
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert {r.name for r in app.snapshot.saves} == {"Uno", "Dos"}
    applied(app)
    from nms_save_vault.core import api
    names = [api.scan_save_dir(live).slots[n].newest.save_name for n in (1, 2)]
    assert names == ["Uno", "Dos"] and app.nav_buttons["changes"].cget("text").strip() == "Changes"
    assert len(page.rows) == 1 and page.held_tree.get_children() == ()           # one write


def test_closing_with_changes_held_asks_and_cancel_keeps_the_window(editable, monkeypatch):
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "Kept")) is not None
    closed, answers = [], [None, False]
    app.destroy = lambda: closed.append(1)              # this window only; removed below
    try:
        monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                            lambda *a, **k: answers.pop(0))
        app._close()                                    # Cancel (or ESC): keep working
        assert closed == [] and len(app.held) == 1
        app._close()                                    # No: close without them
        assert closed == [1]
        from nms_save_vault.core import api
        assert api.scan_save_dir(live).slots[1].newest.save_name != "Kept"
    finally:
        del app.destroy


def test_changes_to_a_save_the_game_saved_since_are_taken_back_and_said(editable):
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, asked, live = editable
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "Lost")) is not None
    testing.write_steam_save(live, 1, save("First"), member=1, name="First",
                             saved_at=1_790_000_900)                 # the game saved it
    assert actions.apply_all(app) is None
    assert "dropped them" in asked[-1] and "rename the save to 'Lost'" in asked[-1]
    assert not app.held


def test_dots_mark_what_the_changes_touched_red_the_newest_yellow_older(editable, monkeypatch):
    """A red dot on every item the newest change touched, yellow on older changes'."""
    from types import SimpleNamespace

    from nms_savecraft import edits
    from nms_savecraft.gui import actions, dots, pages_inventory
    app, _asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._press(SimpleNamespace(x=2, y=2))
    page._release(SimpleNamespace(x=3 * step + 2, y=2))           # (0, 0) to (3, 0)
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 3, 0)

    def dot(x, y):
        found = page.canvas.find_withtag(f"dot{x}_{y}")
        return page.canvas.itemcget(found[0], "fill") if found else None
    assert dot(3, 0) == dots.COLOURS[dots.NEW]
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship" and c.place.slot == 2)
    second = app.snapshot
    assert actions.run_edit(app, ship.place, lambda r: edits.rename(r, ship.asset, "Heron")) is not None
    assert pump(app, lambda: app.snapshot is not second and not app._loading)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 3, 0)
    assert dot(3, 0) == dots.COLOURS[dots.OLD] and dot(1, 0) is None
    assets = app.show("assets")
    images = {assets.rows[i].asset.name: assets.tree.item(i, "image") for i in assets.rows}
    assert images["Heron"] and str(images["Heron"][0]) == str(dots.image(app, dots.NEW))
    saves = app.show("saves")
    row = next(i for i in saves.tree.get_children() if saves.rows[i].place.slot == 2)
    assert str(saves.tree.item(row, "image")[0]) == str(dots.image(app, dots.NEW))
    other = next(i for i in saves.tree.get_children() if saves.rows[i].place.slot == 1)
    assert not saves.tree.item(other, "image")
    actions.undo_held(app)
    actions.undo_held(app)
    assert pump(app, lambda: not app._loading and not app.stale)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    assert dot(0, 0) is None and dot(3, 0) is None


def test_an_unreachable_vault_is_asked_about_retry_or_a_new_one(editable, tmp_path, monkeypatch):
    """S16: retry once the drive is connected, or start a new vault in the
    default place; Cancel (or ESC) writes nothing."""
    from nms_save_vault.core import api

    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    gone = tmp_path / "unplugged" / "vault"
    app.vault_root = None                               # the vault NMS Save Vault chose
    monkeypatch.setattr(api, "vault_dir", lambda: gone)
    monkeypatch.setattr(api, "default_vault_dir", lambda: tmp_path / "default")
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "Kept")) is not None
    answers, questions = [None, 0, 1], []
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: questions.append(
        (q, names)) or answers.pop(0))
    assert actions.apply_all(app) is None and len(app.held) == 1           # Cancel
    assert "isn't reachable" in questions[0][0] and str(gone) in questions[0][0]
    assert questions[0][1] == ["Retry", "Start a new vault in the default place"]
    applied(app)                                        # Retry (still gone), then a new vault
    assert app.vault_root == tmp_path / "default" and len(questions) == 3
    assert api.scan_save_dir(live).slots[1].newest.save_name == "Kept"


def test_a_save_the_game_saved_since_is_let_go_on_the_next_read_and_said_after_the_game(
        editable, monkeypatch):
    """The window no longer shows held changes over a save the game saved;
    the user is told when the game is closed, never in a dialog over it; a change asked for
    meanwhile is still made."""
    from nms_save_vault.core import api

    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, asked, live = editable
    one, two = (next(s.place for s in app.snapshot.live.saves if s.place.slot == n) for n in (1, 2))
    assert actions.run_edit(app, one, lambda r: edits.rename_save(r, "Lost")) is not None
    testing.write_steam_save(live, 1, save("First"), member=1, name="First", saved_at=1_790_000_900)
    assert actions.run_edit(app, two, lambda r: edits.rename_save(r, "Made")) is not None   # H-7
    assert "rename the save to 'Lost'" in asked[-1] and [c.what for c in app.held.changes] == [
        "rename the save to 'Made'"]
    assert pump(app, lambda: not app._loading and not app.stale)
    assert actions.run_edit(app, one, lambda r: edits.rename_save(r, "Lost again")) is not None
    assert pump(app, lambda: not app._loading)
    shown = len(asked)
    monkeypatch.setattr(api, "game_running", lambda: True)
    app._check_running()                                # the game starts; it saves slot 1
    testing.write_steam_save(live, 1, save("First"), member=0, name="First", saved_at=1_790_001_900)
    app.reload()
    assert len(asked) == shown and "dropped" in app.status_text.get()           # no dialog now
    assert [c.what for c in app.held.changes] == ["rename the save to 'Made'"]
    monkeypatch.setattr(api, "game_running", lambda: False)
    app._check_running()                                # the game closes: now it is said
    app.update()
    assert len(asked) == shown + 1 and "'Lost again'" in asked[-1]


def test_a_ship_is_copied_to_the_save_s_expedition_from_its_card(tmp_path, monkeypatch):
    """S26: an asset goes between its save's main game and its expedition; into an
    expedition the game does not load now, after a warning. A copy, not a move: the original
    stays."""
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    root = save("Trip")
    spare = dict(root["BaseContext"]["PlayerStateData"]["ShipOwnership"][0], Name="Spare")
    spare["Resource"] = {"Filename": SHIP, "Seed": [True, "0x52"]}
    root["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(spare)
    expedition = save("Trip")["BaseContext"]
    empty = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
             "Inventory": inventory()}
    expedition["PlayerStateData"]["ShipOwnership"].append(empty)
    root.update({"ActiveContext": "Main", "ExpeditionContext": expedition})
    testing.write_steam_save(live, 1, root, name="Trip")
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    with core_testing.game_closed():
        try:
            window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                              folders=[live], cache_dir=tmp_path / "c", history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.pages["assets"]
            copy = next(c for c in window.snapshot.index.copies if c.asset.name == "Spare")
            assert not [a for g in page.actions_of(copy) for a in g
                        if a.text.startswith("Move to the expedition")]
            move = action(page.actions_of(copy), "Copy to the expedition")
            assert actions.copy_to_game(window, copy, "expedition") is not None
            assert "may be erased when a new expedition starts" in asked[0]
            applied(window)
            ships = {(a.context, a.name) for a in api.assets_of(
                api.read_member(api.scan_save_dir(live).slots[1].newest).root) if a.kind == "ship"}
            assert ("expedition", "Spare") in ships and ("base", "Spare") in ships
            assert callable(move)
        finally:
            close(window)


def test_a_ship_s_class_is_set_from_its_card(editable, monkeypatch):
    """Set class...; the change is held like any other, and a game data without
    the stats tables says why it cannot be made. A ship's card has it in Edit ship... since
    2026-12-06 (which also took these two options off the right-click menu); the several's Set
    class still sets one."""
    from nms_savecraft.gui import actions
    app, asked, _live = editable
    page = app.pages["assets"]
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    texts = [a.text for g in page.actions_of(ship) for a in g]
    assert "Set class..." not in texts and "Edit ship..." in texts
    questions = []
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: questions.append(
        (q, names)) or 2)
    assert actions.set_class(app, ship) is None                   # this game data has no stats
    assert "Which class?" in questions[0][0] and questions[0][1][2].startswith("A class")
    assert "what type of ship" in asked[-1] and not app.held


def test_a_save_learns_what_another_knows_from_the_saves_page(editable, monkeypatch):
    """User job 5: Learn from another save... asks which save, then holds the change."""
    from nms_savecraft.gui import actions
    app, asked, _live = editable
    first = app.snapshot.live.saves[0]
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: asked.append(q) or 0)
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    change = actions.learn_from(app, first.place)
    # the test saves know nothing: there is nothing to learn, and it says so
    assert change is None and any("knows everything" in t for t in told) and not app.held
    assert "Learn what which save knows?" in asked


def test_several_saves_learn_at_once_after_one_question(world, tmp_path, monkeypatch):
    """Select several saves; Learn from another save... asks which save once, then one
    question for all, and holds one change for each save that has something to learn."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no, tech in ((1, ["^A", "^B"]), (2, []), (3, ["^A", "^B"]), (4, ["^A"])):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    api.create_vault(tmp_path / "vault")
    asked, offered_kinds = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            sources = []

            def pick(parent, app_, q, names, **_k):
                sources.append(names)
                return 0                                   # the first other save: slot 1
            monkeypatch.setattr(actions, "choose", pick)
            actions.learn_from(window, [by_slot[2], by_slot[3], by_slot[4]])
            assert len(sources[0]) == 1                    # only a save not chosen to learn
            # one window for all, by kind: two of the three have news
            counts, k = offered_kinds[0]
            assert len(offered_kinds) == 1 and len(counts) == 2 and k["total"] == 3
            assert not [q for q in asked if "Go ahead?" in q]
            assert len(window.held) == 2                   # slot 3 knows it all already
        finally:
            close(window)


def test_a_ship_takes_the_look_of_a_ship_of_its_model_in_another_save(world, tmp_path,
                                                                     monkeypatch):
    """Customize: Take the look of another ship... also offers ships of its model in the
    other saves, each named with its save; the change reads that save."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def look(colour):
        return {"SelectedPreset": "^", "CustomData": {
            "DescriptorGroups": ["^SHIP_PART"] if colour else [], "PaletteID": "^",
            "Colours": [{"Palette": "^PAINT", "Colour": colour}] if colour else [],
            "TextureOptions": [], "BoneScales": [], "Scale": 1.0}}
    for slot_no, colour in ((1, [0.9, 0.1, 0.1, 1.0]), (2, None)):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["CharacterCustomisationData"] = [look(None) for _ in range(26)]
        psd["CharacterCustomisationData"][3] = look(colour)
        psd["ShipUsesLegacyColours"] = [False]
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    api.create_vault(tmp_path / "vault")
    offered = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: offered.append(
        names) or 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            mine = next(c for c in window.snapshot.index.copies
                        if c.asset.kind == "ship" and c.place.slot == 2)
            actions.take_look(window, mine)
            assert len(offered[0]) == 1 and "(S1  [S1])" in offered[0][0]
            # the name the Assets page shows, never "#<n>"
            from nms_savecraft import present
            theirs = next(c for c in window.snapshot.index.copies
                          if c.asset.kind == "ship" and c.place.slot == 1)
            shown = present.shown_name(theirs, window.snapshot.data)
            assert shown and offered[0][0].startswith(shown) and "#" not in offered[0][0]
            assert len(window.held) == 1
            assert "of 'S1'" in window.held.changes[0].what
        finally:
            close(window)


def test_a_save_learns_what_all_the_other_saves_know(world, tmp_path, monkeypatch):
    """'All my other saves' comes first when there are two or more; one change teaches
    what any of them knows, after one question."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no, tech in ((1, ["^A"]), (2, ["^B"]), (3, [])):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    api.create_vault(tmp_path / "vault")
    asked, offered, offered_kinds = [], [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: offered.append(
        names) or 0)
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.learn_from(window, by_slot[3])
            assert offered[0][0] == "All my other saves (2)" and len(offered[0]) == 3
            assert offered_kinds[0][0] == [{"tech": 2}]           # the window says it
            assert "other saves" in offered_kinds[0][1]["question"]
            assert change is not None and change.what == "learn what my other saves know"
            assert len(window.held) == 1
        finally:
            close(window)


def test_a_save_takes_the_look_of_another_from_the_saves_page(world, tmp_path, monkeypatch):
    """Customize: Take a look from another save... asks which save and what to take, asks
    again before saved outfits are replaced, and holds one change reading the other save."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def look(part):
        return {"DescriptorGroups": [part], "PaletteID": "^", "Colours": [],
                "TextureOptions": [], "BoneScales": [], "Scale": 1.0}
    for slot_no, part in ((1, "^HELMET_A"), (2, "^HELMET_B")):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["CharacterCustomisationData"] = [{"SelectedPreset": "^", "CustomData": look(part)}]
        psd["Outfits"], psd["OutfitNames"] = [look(part)] * 6, [f"N{slot_no}"] + [""] * 5
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    api.create_vault(tmp_path / "vault")
    asked, questions = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: questions.append(
        (q, names)) or (1 if q == "Take what?" else 0))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.take_player_look(window, by_slot[2])
            assert questions[0][0] == "Take the look of which save?" and len(questions[0][1]) == 1
            assert questions[1][0] == "Take what?" and len(questions[1][1]) == 4
            assert any("saved outfits and their names are replaced" in q for q in asked)
            assert change is not None and len(window.held) == 1
            assert "take the look and the saved outfits of 'S1'" == change.what
        finally:
            close(window)


def test_several_saves_take_one_look_after_one_question(world, tmp_path, monkeypatch):
    """Take a look from another save... over several saves asks once and holds a
    change for each save that does not look like that already."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def look(part):
        return {"DescriptorGroups": [part], "PaletteID": "^", "Colours": [],
                "TextureOptions": [], "BoneScales": [], "Scale": 1.0}
    for slot_no, part in ((1, "^A"), (2, "^B"), (3, "^A"), (4, "^C")):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = [
            {"SelectedPreset": "^", "CustomData": look(part)}]
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    api.create_vault(tmp_path / "vault")
    asked, offered = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: offered.append(
        names) or 0)                                    # slot 1, then the look alone
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.take_player_look(window, [by_slot[2], by_slot[3], by_slot[4]])
            assert len(offered[0]) == 1                    # only a save not chosen
            assert len(asked) == 1 and "2 of the 3 saves take the look of 'S1'" in asked[0]
            assert len(window.held) == 2                   # slot 3 looks like that already
        finally:
            close(window)


def test_currencies_are_set_in_several_saves_after_one_question(world, tmp_path, monkeypatch):
    """Currencies... with several saves selected: what is typed is set in each save
    that may be changed (one change each, after one question); one of another game version
    is left out, and the question says so."""
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no, extra in ((1, {}), (2, {}), (3, {"base_version": 4232})):
        testing.write_steam_save(live, slot_no, save(f"S{slot_no}"), name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            assert actions.currencies_for(window, places, {"Units": 123_456}) == 2
            assert "Units 123,456 in the main game of 2 of the 3 saves" in asked[0]
            assert "cannot be changed now" in asked[0]
            applied(window)
            for n in (1, 2):
                root = api.read_member(api.scan_save_dir(live).slots[n].newest).root
                assert edits.currencies(root, "base")["Units"] == 123_456
        finally:
            close(window)


def test_the_saves_page_opens_currencies_for_several_saves(world, tmp_path, monkeypatch):
    """With two saves selected, Currencies... opens the window for both (fields empty)."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no in (1, 2):
        testing.write_steam_save(live, slot_no, save(f"S{slot_no}"), name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    opened = []
    real = actions.set_currencies_many
    monkeypatch.setattr(actions, "set_currencies_many", lambda app, places: opened.append(places))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("saves")
            page.tree.selection_set(list(page.rows))
            page._money()
            assert len(opened) == 1 and len(opened[0]) == 2
            real(window, opened[0])                 # the real window: it opens, fields empty
            tops = [w for w in window.winfo_children() if w.winfo_class() == "Toplevel"]
            assert [t.title() for t in tops] == ["NMS Savecraft - Currencies of 2 saves (main game)"]
            entries = [w for w in tops[0].winfo_children()[0].winfo_children()
                       if w.winfo_class() == "TEntry"]
            assert len(entries) == 3 and all(e.get() == "" for e in entries)
            tops[0].destroy()
        finally:
            close(window)


def test_renaming_a_save_that_may_not_change_says_why_before_asking_a_name(world, tmp_path,
                                                                           monkeypatch):
    """Rename save... on a save of another game version says why at
    once, never after a name was typed."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    testing.write_steam_save(live, 1, save("Old"), name="Old", saved_at=1_790_000_001,
                             base_version=4232)
    named, told = [], []
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: named.append(a) or "X")
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            place = window.snapshot.live.saves[0].place
            actions.rename_save(window, place, "Old")
            assert not named and told and not window.held
        finally:
            close(window)


def test_the_rewards_page_shows_what_the_account_unlocked_and_the_save_claimed(world):
    """Read only: the account file of the save's folder (plain JSON, as the
    game writes it) against the save's Redeemed lists."""
    import json

    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import testing as core_testing
    live, settings, cache = world
    account = core_testing.obfuscated({"UserSettingsData": {
        "UnlockedSeasonRewards": ["^CASING"], "UnlockedTitles": ["^T_ONE"]}})
    (live / "accountdata.hg").write_bytes(json.dumps(account).encode() + b"\x00")
    try:
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        page = window.show("rewards")
        rows = {page.tree.set(i, "name"): page.tree.set(i, "status") for i in page.tree.get_children()
                if page.tree.set(i, "kind") != "Portal glyphs"}     # the save's own, listed too
        assert rows == {"Metal Plating": "Free to claim in the game",
                        "the First": "Unlocked for the account"}
        assert "1 reward to claim in the game" in page.count.cget("text")
        page.status.set("Free to claim")
        page.fill()
        assert len(page.tree.get_children()) == 1
    finally:
        close(window)


def test_a_corvette_holding_an_egg_is_offered_the_egg_out_too(world, tmp_path, monkeypatch):
    """Its inventories are a ship's (owner "ship"): the offer finds the egg there as well."""
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    egg_item = slot("EGG1", 1, 0, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Hall", "Resource": {
        "Filename": "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN", "Seed": [True, "0x61"]},
        "Inventory": inventory(egg_item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    psd["FreighterInventory"] = inventory()
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Second"), name="Second", saved_at=1_790_000_100)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: 0)
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            hall = next(c for c in window.snapshot.index.copies if c.asset.name == "Hall")
            assert hall.asset.kind == "corvette"
            assert actions.copy_to(window, hall) is None and not window.held     # declined
            assert any("This corvette 'Hall' holds an egg" in q for q in asked if isinstance(q, str))
        finally:
            close(window)


def test_a_ship_holding_an_egg_offers_to_move_the_egg_out_first_and_then_is_copied(world, tmp_path,
                                                                                  monkeypatch):
    """S25: a ship holding an egg's item cannot leave its save; instead of only refusing,
    Savecraft offers to move the egg to the exosuit or the freighter (the user picks), as a
    held change, and then copies the ship."""
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import api
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import copies
    from nms_savecraft.gui import actions
    live, settings, cache = world
    egg_item = slot("EGG1", 1, 0, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {"Filename": SHIP, "Seed": [True, "0x61"]},
                                 "Inventory": inventory(egg_item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    psd["FreighterInventory"] = inventory()
    psd["CurrentFreighter"] = {"Filename": "MODELS/FREIGHTER.SCENE.MBIN"}   # owned: takes an egg
    second = save("Second")
    second["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(
        {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": inventory()})
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, second, name="Second", saved_at=1_790_000_100)
    asked, answer = [], [False]
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or answer[0])
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: asked.append((q, names)) or (
        names.index("Freighter") if "egg" in q else 0))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            nest = next(c for c in window.snapshot.index.copies if c.asset.name == "Nest")
            assert actions.copy_to(window, nest) is None and not window.held    # declined
            assert asked[0][0] == "Copy it into which save?"        # first where it goes
            assert "Move the egg to the exosuit or the freighter first?" in asked[1]
            answer[0] = True
            assert actions.copy_to(window, nest) is not None
            assert ("Move the egg into which?", ["Exosuit", "Freighter"]) in asked
            assert len(window.held) == 2
            applied(window)
            roots = {n: api.read_member(api.scan_save_dir(live).slots[n].newest).root for n in (1, 2)}
            mine = next(a for a in api.assets_of(roots[1]) if a.name == "Nest")
            assert copies.eggs_held(roots[1], mine) == []
            freighter = api.items(roots[1], "BaseContext", "PlayerStateData", "FreighterInventory",
                                  "Slots")
            assert [api.get(s, "Id") for s in freighter] == ["^EGG1"]
            assert "Nest" in [a.name for a in api.assets_of(roots[2]) if a.kind == "ship"]
        finally:
            close(window)


class _Versions:
    """Game data whose rules.save_versions knows an old release and an inferred one."""

    def table(self, name):
        return {"4221": {"release": "6.45.1"}, "4213": {"release": None, "name": "Xeno Arena"},
                "4236": {"release": "7.16"}} if name == "rules.save_versions" else {}


@pytest.mark.parametrize("base", [4221, 4213, 4236, 9999])
def test_the_saves_page_and_the_pick_lists_name_a_version_alike(tmp_path, monkeypatch, base):
    """'before 7.03' on the Saves page, 'before 7.00' / '6.45.1' where a
    save is picked."""
    monkeypatch.setattr(loader, "_newest_data", lambda root, build: _Versions())
    assert loader.release_of(build_root(tmp_path / "d"), base) == \
        loader.release_words(base, _Versions())
    assert loader.release_words(4221, _Versions()) == "6.45.1"
    assert loader.release_words(4213, _Versions()).startswith("before ")
