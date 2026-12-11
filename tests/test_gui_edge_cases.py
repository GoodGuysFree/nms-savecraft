"""GUI edge cases, each kept as a test.
Made-up saves unless said; real data only read (a copy of real saves, skipped where it is not
on this machine); nothing real is written."""
from __future__ import annotations

import time

import pytest

from .gamedata_env import GAMEDATA
from .test_gui import app, editable, pump, world  # noqa: F401 - the fixtures


def _show(app, owner, index, field="Inventory", slot=1):
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == slot)
    page.restore((place, "base", owner, index, field, None, None))
    app.update()
    assert pump(app, lambda: True)
    app.update()
    return page


def _selectables(frame) -> list:
    from nms_savecraft.gui.widgets import Selectable
    out = []
    for w in frame.winfo_children():
        if isinstance(w, Selectable):
            out.append(w)
        out.extend(_selectables(w))
    return out


def _jump(page):
    jump = next(w for w in page.asset_body.winfo_children()
                if "text" in w.keys() and w.cget("text") == "Jump to asset page")
    jump.invoke()


def _hidden_toplevels(monkeypatch):
    import tkinter as tk
    made = []

    class Hidden(tk.Toplevel):                      # never on the screen, nothing to grab
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            made.append(self)

        def grab_set(self):
            pass
    monkeypatch.setattr(tk, "Toplevel", Hidden)
    return made


def _catch_bgerror(app) -> list:
    """Tcl's background errors (an after script that fails), kept here instead of Tk's own
    error dialog."""
    errors = []
    app.tk.createcommand("bgerror", lambda *a: errors.append(" ".join(str(x) for x in a)))
    return errors


# --- the Add item window closed while its icons are still being given -------------------

def test_add_item_closed_while_icons_load_leaves_no_tcl_error(app, monkeypatch):
    """Closing the Add item window before every batch of icons is in: the batch already
    scheduled (win.after) must not fire a Tcl error ("invalid command name ...callit"),
    which Tk shows as its own error dialog."""
    from nms_savecraft.gui import pages_inventory
    monkeypatch.setattr(pages_inventory, "ICON_BATCH", 1)       # a few batches, small data
    made = _hidden_toplevels(monkeypatch)
    errors = _catch_bgerror(app)
    items = pages_inventory.catalog(app.snapshot.data, None)
    assert len(items) >= 3, "the made-up game data offers too few items for batches"
    # due before the dialog's first scheduled batch: as a quick click on Add or Cancel
    app.after(0, lambda: made[-1].destroy())
    assert pages_inventory.add_item_dialog(app, app, app.snapshot.data) is None
    end = time.time() + 0.5
    while time.time() < end:
        app.update()
        time.sleep(0.01)
    assert errors == []


# --- the Inventories page's asset card and the light/dark look --------------------------

def test_inventory_asset_card_follows_a_change_of_look(app):
    """The look switched (light/dark) while an inventory is shown: its asset card is drawn
    in the new look, as the Assets page's card is (on_theme)."""
    from dataclasses import replace

    from nms_savecraft.gui import theme
    page = _show(app, "ship", 0)
    before = _selectables(page.asset_card)
    assert before, "the asset card shows the ship's name"
    now = theme.resolve(app.settings.theme)
    other = "light" if now == "dark" else "dark"
    app.apply_settings(replace(app.settings, theme=other))
    app.update()
    pump(app, lambda: True)
    app.update()
    assert app.p["card"] == theme.PALETTES[other]["card"]
    shown = {str(w.cget("background")) for w in _selectables(page.asset_card)}
    assert shown == {app.p["card"]}, shown


# --- Jump to asset page -----------------------------------------------------------

def test_jump_to_asset_page_chooses_a_copy_whose_platform_is_unticked(app):
    """Steam unticked on the Assets page, a Steam save's ship inventory shown: Jump to asset
    page lists and chooses that ship (show_copy: "listed, chosen and in view")."""
    assets = app.pages["assets"]
    assets.platforms["steam"].set(False)
    assets.fold()
    page = _show(app, "ship", 0)
    _jump(page)
    app.update()
    assert app.current == "assets"
    chosen = assets.tree.selection()
    assert len(chosen) == 1 and chosen[0] in assets.rows, chosen
    c = assets.rows[chosen[0]]
    assert (c.asset.kind, c.asset.index, c.place.slot) == ("ship", 0, 1)


def test_jump_that_unticks_one_row_per_asset_keeps_the_kind_counts_true(app):
    """One row per asset lists save 2's Swift only; a jump to save 1's turns it off to list
    it: the kind counts then count every copy, as the box's own untick does (fold)."""
    assets = app.pages["assets"]
    assets.one_per_asset.set(True)
    assets.fold()
    assert assets.kinds.item("all", "values")[1] == "1"
    page = _show(app, "ship", 0, slot=1)
    _jump(page)
    app.update()
    assert assets.one_per_asset.get() is False
    listed = len(assets.rows)
    assert listed == 2
    assert assets.kinds.item("all", "values")[1] == str(listed)


# --- what a removal takes out of an inventory: its cell's dot and its owner's row ------

def test_an_item_removed_from_a_ship_dots_its_cell_and_the_ship_s_row(editable):
    """Remove a stack from a ship's inventory: the change's dot is on the cell it left (as
    every other change to a slot is, by position) and on the ship's row on the Assets page,
    as before the GONE marks; not only on the save."""
    from nms_savecraft import inventory_edits as ie
    from nms_savecraft.gui import dots
    app, _asked, _live = editable
    page = _show(app, "ship", 0)
    slot = next(s for s in page.container.slots if s.item)
    where, ref, place = tuple(page.container.where), page._ref(slot), page._place()
    first = app.snapshot
    assert page._edit(lambda r: ie.delete(r, ref, page._data()), place) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    marks = dots.Marks(app.held)
    assert marks.of(place) == dots.NEW                         # the save: dotted
    ship = next(c for c in app.snapshot.index.copies
                if c.place == place and c.asset.kind == "ship")
    found = {"cell": marks.cell(place, where, slot.x, slot.y),
             "ship row": marks.of(place, ship.asset.where)}
    assert found == {"cell": dots.NEW, "ship row": dots.NEW}, found


# --- rows taken out, in the order they stood, with a Filter --------------------------

PORT_NAMES = ["Fox A", "Fox B", "Fox C", "Other 3", "Other 4", "Other 5", "Other 6", "Other 7",
              "Other 8", "Fox J", "Other 10", "Fox L"]


@pytest.fixture
def many_ports_app(tmp_path):
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_freighter_copy import address
    from .test_gamedata import build_root
    from .test_gui import close, open_app, save
    root = save("Main")
    root["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = [
        {"UniverseAddress": address(n + 1), "TeleporterType": "Base", "Name": name,
         "Position": [1.0, 2.0, 3.0]} for n, name in enumerate(PORT_NAMES)]
    live = tmp_path / "st_76561198000000001"
    core_testing.write_steam_save(live, 1, root, name="Main", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        yield window
        close(window)


def test_two_rows_taken_out_past_the_filtered_list_keep_the_order_they_stood_in(
        many_ports_app):
    """Fox J (10th) then Fox L (12th) taken off the list; Filter "Fox" lists Fox A, B and C
    only: the two struck-through rows follow them in the order they stood, J then L (the
    order is by str(now): "...10)" sorts before "...9)")."""
    from nms_savecraft.gui import actions, pages_assets
    app = many_ports_app
    for name in ("Fox J", "Fox L"):
        c = next(c for c in app.snapshot.index.copies if c.asset.name == name)
        first = app.snapshot
        actions.forget_location(app, c)
        assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    page.kind = None
    page.filter_text.set("Fox")
    page.refresh()
    app.update()
    order = []
    for iid in page.tree.get_children():
        name = page.tree.item(iid, "values")[0]
        if name.startswith("Fox"):
            order.append((name, pages_assets.GONE in page.tree.item(iid, "tags")))
    assert order == [("Fox A", False), ("Fox B", False), ("Fox C", False), ("Fox J", True),
                     ("Fox L", True)], order


# --- the asset card in its half of the side: its one button in sight ------------------

def test_the_jump_button_is_in_sight_at_the_window_s_first_size(app, monkeypatch):
    """At the size the window opens with (no size kept), a ship with its picture: the
    asset card's one button, Jump to asset page, can be seen in its half of the side."""
    from nms_savecraft.gui import pages_assets
    from nms_savecraft.pictures import compose
    side = 460                                      # the picture set's (up to ~460 px)
    png = compose.png_bytes(bytearray(b"\x40\x80\xc0\xff" * side * side), side, side)
    monkeypatch.setattr(pages_assets.pictures, "of_asset", lambda data, asset, look=None: png)
    app.deiconify()
    try:
        app.update()
        page = _show(app, "ship", 0)
        app.update()
        pump(app, lambda: True)
        app.update()
        jump = next(w for w in page.asset_body.winfo_children()
                    if "text" in w.keys() and w.cget("text") == "Jump to asset page")
        # the card scrolls in its half (it was once cut off at the bottom, and
        # this passed only because a button packed out of room reads y 0): scrolled
        # down, the button is in sight
        page.asset_view.canvas.yview_moveto(1.0)
        app.update()
        bottom = jump.winfo_y() + jump.winfo_height()
        room = page.asset_view.canvas.canvasy(0) + page.asset_view.canvas.winfo_height()
        assert jump.winfo_ismapped() and bottom <= room, (app.geometry(), bottom, room)
    finally:
        app.withdraw()


# --- a never-built exocraft's inventory: its asset card's words ------------------------

def test_a_never_built_exocraft_s_card_does_not_say_it_belongs_to_no_exocraft(tmp_path):
    """Exocraft 1 was never built: its inventories are listed (not owned) with no asset
    card; the card must not say the inventory belongs to no exocraft."""
    import tkinter as tk

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_exocraft_marks import _with_exocraft
    from .test_gamedata import build_root
    from .test_gui import close, open_app
    from .test_inventory_asset_card import _words
    live = tmp_path / "st_76561198000000001"
    core_testing.write_steam_save(live, 1, _with_exocraft("Main", located=(0,),
                                                          bays=("^GARAGE_M",)),
                                  name="Main", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    try:
        window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                          history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        page = window.show("inventories")
        window.update()
        place = window.snapshot.live.saves[0].place
        page.restore((place, "base", "exocraft", 1, "Inventory", None, None))
        window.update()
        pump(window, lambda: True)
        window.update()
        assert page.container is not None and page.container.owner == "exocraft"
        words = _words(page.asset_card)
        assert "belongs to no ship, multi-tool, exocraft" not in words, words
    finally:
        close(window)


# --- real data (read-only): the asset card of a real corvette and ship ----------------------

# a copy of this machine's live saves (conftest.real_live_copy), its account folder found, not
# named (no account id in the repo), and the unpacked game data folder (set
# NMS_SAVECRAFT_TEST_GAMEDATA)
REAL_DATA = str(GAMEDATA) if GAMEDATA is not None else ""


@pytest.fixture
def real_app(tmp_path, real_live_copy):
    import os
    import tkinter as tk

    from nms_savecraft import config

    from .test_gui import close, open_app
    steam = next((f for f in real_live_copy if f.name.startswith("st_")), None)
    if steam is None or not os.path.isdir(REAL_DATA):
        pytest.skip("no real data here")
    settings = config.Settings(game_data=REAL_DATA)
    try:
        window = open_app(settings=settings, folders=[steam],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None and not window._loading, 120)
    yield window
    close(window)


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["corvette", "ship"])
def test_real_the_jump_button_is_in_sight_at_the_window_s_first_size(real_app, kind):
    app = real_app
    copy = next((c for c in app.snapshot.index.copies if c.asset.kind == kind
                 and c.load != "other" and c.asset.context == "base"), None)
    if copy is None:
        pytest.skip(f"no {kind} in the live saves' copy")
    app.deiconify()
    try:
        app.update()
        page = app.show("inventories")
        app.update()
        page.restore((copy.place, "base", "ship", copy.asset.index, "Inventory", None, None))
        app.update()
        pump(app, lambda: True)
        app.update()
        jump = next(w for w in page.asset_body.winfo_children()
                    if "text" in w.keys() and w.cget("text") == "Jump to asset page")
        # the card scrolls in its half (it was once cut off at the bottom, and
        # this passed only because a button packed out of room reads y 0): scrolled
        # down, the button is in sight
        page.asset_view.canvas.yview_moveto(1.0)
        app.update()
        bottom = jump.winfo_y() + jump.winfo_height()
        room = page.asset_view.canvas.canvasy(0) + page.asset_view.canvas.winfo_height()
        assert jump.winfo_ismapped() and bottom <= room, (app.geometry(), bottom, room)
    finally:
        app.withdraw()


# --- an exocraft made current from the Inventories page: its row's dot ----------------

@pytest.fixture
def exo_primary_app(tmp_path):
    import tkinter as tk

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_exocraft_marks import _with_exocraft
    from .test_gamedata import build_root
    from .test_gui import close, open_app
    root = _with_exocraft("Main", located=(0, 2), bays=("^GARAGE_M",))
    root["BaseContext"]["PlayerStateData"]["PrimaryVehicle"] = 2
    live = tmp_path / "st_76561198000000001"
    core_testing.write_steam_save(live, 1, root, name="Main", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None and not window._loading)
        yield window
        close(window)


def test_an_exocraft_made_current_from_its_inventory_is_dotted_as_from_its_card(
        exo_primary_app):
    """Make it my current exocraft, from the Inventories page's button: the exocraft's row
    on the Assets page has the change's dot, as when it is made current from its card
    (actions.make_current marks its row)."""
    from nms_savecraft.gui import dots
    app = exo_primary_app
    exo = next(c for c in app.snapshot.index.copies
               if c.asset.kind == "exocraft" and c.asset.index == 0)
    assert exo.asset.current is False
    page = app.show("inventories")
    app.update()
    page.restore((exo.place, "base", "exocraft", 0, "Inventory", None, None))
    app.update()
    assert page.owner_btn.winfo_manager() == "pack"
    first = app.snapshot
    page.owner_btn.invoke()
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert dots.Marks(app.held).of(exo.place, exo.asset.where) == dots.NEW


# --- real data: the Add item window, every row and its icons in batches -------------------

@pytest.mark.slow
def test_real_add_item_lists_every_row_and_answers_while_its_icons_come(real_app, monkeypatch):
    """The exosuit's Add item on real game data: how many rows, how long the window takes to
    open and to answer one letter typed, and the longest batch of icons (the window answers
    only between batches)."""
    from tkinter import ttk

    from nms_savecraft.gui import pages_inventory
    app = real_app
    made = _hidden_toplevels(monkeypatch)
    page = app.show("inventories")
    app.update()
    suit = next(i for i in page.inventories if i.owner == "exosuit" and i.field == "Inventory")
    items = pages_inventory.catalog(app.snapshot.data, suit)
    stamps = []
    real_icon = app.icon

    def timed(path, size, grow=False):
        out = real_icon(path, size, grow)
        stamps.append(time.perf_counter())
        return out
    monkeypatch.setattr(app, "icon", timed)
    said = {}

    def watch():
        win = made[-1]
        if len(stamps) >= len(items):
            entry = next(w for w in win.winfo_children()[0].winfo_children()
                         if isinstance(w, ttk.Entry))
            began = time.perf_counter()
            entry.insert("end", "a")                # one letter typed: the list is made again
            said["typed"] = time.perf_counter() - began
            win.destroy()
            return
        app.after(20, watch)
    began = time.perf_counter()
    app.after(0, lambda: said.setdefault("opened", time.perf_counter() - began))
    app.after(20, watch)
    pages_inventory.add_item_dialog(app, app, app.snapshot.data, suit)
    batches = made[-1].icon_batches             # each batch's time, as the window took it
    longest = max(batches)
    print(f"rows {len(items)}, opened {said.get('opened'):.3f}s, all icons "
          f"{stamps[len(items) - 1] - stamps[0]:.3f}s, {len(batches)} batches, longest batch "
          f"{longest:.3f}s, "
          f"one letter {said.get('typed', -1):.3f}s")
    # one icon call per opening can take about 0.3 s (a Tk photo call, not the batching)
    assert longest < 0.35 and said.get("typed", 0) < 0.25


# --- closes_on_escape: a window gone before its idle look ----------------------------------

def test_a_window_gone_before_it_takes_the_keyboard_leaves_no_tcl_error(app):
    """As tests/test_dialog_focus.py's "gone before it is shown", with Tcl's background
    errors caught: the guard in take() (winfo_exists) never runs, as win.destroy() deleted
    the idle callback's Tcl command first."""
    import tkinter as tk

    from nms_savecraft.gui import widgets
    errors = _catch_bgerror(app)
    win = tk.Toplevel(app)
    win.withdraw()
    widgets.closes_on_escape(win)
    win.destroy()
    app.update()
    assert errors == []


# --- Open all slots where only one more slot may open ----------------------------------

def test_open_all_slots_when_one_more_may_open_opens_the_one_clicked(editable, monkeypatch):
    """The exosuit has 5 slots open and may have 6: right-click a closed cell far along the
    second row; its menu's "Open all slots" (offered beside "Open this slot") must not open
    another cell than the one clicked."""
    import tkinter as tk
    from types import SimpleNamespace

    from nms_savecraft import held
    from nms_savecraft import inventory_edits as ie
    from nms_savecraft.gui import pages_inventory
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    assert c.owner == "exosuit"
    n = len(set(c.valid))
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 5, "max_height": 2, "max_slots": n + 1})
    closed = ie.closed_slots(c, page._data(), page._model())
    assert len(closed) > 1
    clicked = closed[-1]
    offered = []

    def popup(menu, *_a):
        labels = {menu.entrycget(i, "label"): i for i in range(menu.index("end") + 1)
                  if menu.type(i) == "command"}
        offered.extend(labels)
        if "Open all slots" in labels:
            menu.invoke(labels["Open all slots"])
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._context(SimpleNamespace(x=clicked[0] * step + 5, y=clicked[1] * step + 5,
                                  x_root=0, y_root=0))
    if "Open all slots" not in offered:
        return                                  # not offered: no surprise
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    newest, _older = app.held.marks()
    opened = {m[-2:] for _p, m in newest if m[:1] == (held.CELL,)}
    assert opened == {clicked}, (opened, clicked)
