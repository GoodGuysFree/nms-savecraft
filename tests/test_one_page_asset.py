"""One page per asset on the Inventories page: an asset with both a technology and a cargo
inventory is one page, technology on top and cargo below. It still shows as two lines on the
Inventories page; choosing either opens the page that shows both, scrolled to the one chosen.
The inventory chosen is drawn where it always was;
its owner's other inventories are drawn above it (its technology) and below it, each under its
name, and a click on one of them makes it the one chosen. Made-up saves."""
from __future__ import annotations

from pathlib import Path

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from .test_gui import close, inventory, open_app, pump, slot

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def _root():
    tech = inventory(slot("HYPERDRIVE", 100, 0, kind="Technology"),
                     slot("LAUNCHER", 100, 1, kind="Technology"))
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0)),
        "Inventory_TechOnly": inventory(slot("LAUNCHER", 100, 0, kind="Technology")),
        "Inventory_Cargo": inventory(slot("CASING", 3, 1, kind="Product")),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 2)),
                           "Inventory_TechOnly": tech}],
    }}}


@pytest.fixture
def app(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root(), name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "cache",
                       history=False, watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _show(app, owner, index, field):
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", owner, index, field, None, None))
    app.update()
    return page


def _fields(page):
    return [(inv.field, y < 0) for inv, y in page.other_blocks]


def test_the_cargo_shows_its_ship_s_technology_above_it(app):
    page = _show(app, "ship", 0, "Inventory")
    assert page.container.field == "Inventory"
    assert _fields(page) == [("Inventory_TechOnly", True)]       # above: drawn before 0


def test_the_technology_shows_the_cargo_below_it(app):
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert _fields(page) == [("Inventory", False)]                # below


def test_the_exosuit_shows_all_three_technology_first(app):
    page = _show(app, "exosuit", None, "Inventory_Cargo")
    assert _fields(page) == [("Inventory_TechOnly", True), ("Inventory", True)]
    names = page.canvas.find_withtag("blockname")
    assert len(names) == 3                                        # each under its own name


def test_the_exosuit_s_general_inventory_shows_the_other_two(app):
    page = _show(app, "exosuit", None, "Inventory")
    assert _fields(page) == [("Inventory_TechOnly", True), ("Inventory_Cargo", False)]


def test_a_click_on_the_other_inventory_chooses_it_and_the_view_stays(app):
    page = _show(app, "ship", 0, "Inventory")
    app.deiconify()
    try:
        app.geometry("1300x900")
        app.update()
        tech, y = page.other_blocks[0]
        cv = page.canvas
        step = page.cell + 5
        # the second technology's cell, as the screen shows it now
        sx, sy = step + page.cell // 2, int(y - cv.canvasy(0)) + page.cell // 2
        top_before = cv.canvasy(0)

        class E:
            x, y, state = sx, sy, 0
            widget = cv
        page._press(E())
        app.update()
        assert page.container.field == "Inventory_TechOnly"
        assert page._picked == (1, 0)
        sel = page.containers.selection()
        assert sel and page.inventories[int(sel[0])].field == "Inventory_TechOnly"
        assert cv.canvasy(0) == pytest.approx(top_before - y, abs=2)   # nothing moved
    finally:
        app.withdraw()


def test_choosing_the_cargo_in_the_list_scrolls_to_it(app):
    page = _show(app, "ship", 0, "Inventory")
    app.deiconify()
    try:
        app.geometry("1300x900")
        app.update()
        page.canvas.yview_moveto(0.0)
        iid = next(i for i in page.containers.get_children()
                   if page.inventories[int(i)].field == "Inventory" and
                   page.inventories[int(i)].owner == "ship")
        page.containers.selection_set(iid)
        page._on_container()
        app.update()
        top = page.canvas.canvasy(0)
        assert top <= 0 < top + page.canvas.winfo_height()            # its first row in view
    finally:
        app.withdraw()


# --- the other inventories' icons ----------------------------------------------------------

def _root_with_data():
    tech = inventory(slot("JET1", 100, 0, kind="Technology"),
                     slot("JET1", 100, 1, kind="Technology"))
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0)),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 0),
                                                  slot("CASING", 3, 1, kind="Product")),
                           "Inventory_TechOnly": tech}],
    }}}


@pytest.fixture
def app_data(tmp_path, monkeypatch):
    """The window with game data, every item given an icon file not read yet."""
    import tkinter as tk
    from dataclasses import replace

    from nms_savecraft import config

    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root_with_data(), name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            data = win.snapshot.data
            real_item = data.item

            def item(item_id, kind=None):
                found = real_item(item_id, kind)
                return replace(found, icon=Path(f"{item_id}.png")) if found is not None else None
            monkeypatch.setattr(data, "item", item)
            blank = tk.PhotoImage(master=win, width=4, height=4)
            read, ready = [], set()

            def icon(path, size, grow=False):
                read.append(path)
                ready.add(path)
                return blank
            monkeypatch.setattr(win, "icon", icon)
            monkeypatch.setattr(win, "icon_ready",
                                lambda path, size, grow=False: path is None or path in ready)
            yield win, read, ready
        finally:
            close(win)


def test_the_inventories_above_and_below_get_their_icons_after_the_grid(app_data):
    """The other inventories drawn above and below showed
    their item icons only when those icons were already loaded. Now they come right after the
    grid, as the chosen one's do."""
    app, read, ready = app_data
    page = _show(app, "ship", 0, "Inventory")
    ready.clear()                                       # none read yet
    page.draw()
    cv = page.canvas
    assert _fields(page) == [("Inventory_TechOnly", True)]
    assert not cv.find_withtag("o0icon0_0")            # the grid first, no icon read yet
    assert cv.find_withtag("o0cell0_0") and cv.find_withtag("o0cell1_0")
    assert pump(app, lambda: cv.find_withtag("o0icon0_0") and cv.find_withtag("o0icon1_0")
                and cv.find_withtag("icon0_0") and cv.find_withtag("icon1_0"), seconds=10)
    order = cv.find_all()
    (icon,), (square,) = cv.find_withtag("o0icon1_0"), cv.find_withtag("o0cell1_0")
    assert order.index(square) < order.index(icon)    # over its square
    tech_top = page.other_blocks[0][1]
    assert cv.coords(icon)[1] < 0 and cv.coords(icon)[1] >= tech_top   # in its own block


def test_an_icon_already_read_is_drawn_in_the_other_inventory_at_once(app_data):
    app, read, ready = app_data
    page = _show(app, "ship", 0, "Inventory")
    assert pump(app, lambda: page._icon_job is None, seconds=10)
    assert Path("JET1.png") in ready
    page.draw()                                        # read already: drawn with the grid
    assert page.canvas.find_withtag("o0icon0_0") and page.canvas.find_withtag("o0icon1_0")
    assert page._icon_queue == []                       # nothing left to come


def test_the_cells_of_another_block_are_ordered_by_where_they_are_drawn():
    from nms_savecraft.gui import pages_inventory
    # a block drawn above (top -110) and the chosen one (top 0); the view shows the chosen one
    cells = [(0, 0, -110), (1, 0, -110), (0, 0, 0), (1, 0, 0)]
    first = pages_inventory.icon_order(cells, view=(0, 0, 200, 100), step=55, cell=50)
    assert first == [(0, 0, 0), (1, 0, 0), (0, 0, -110), (1, 0, -110)]


@pytest.mark.parametrize("chosen", ["Inventory", "Inventory_TechOnly"])
def test_the_class_badges_show_whichever_inventory_is_chosen(app_data, monkeypatch, chosen):
    """With the ship's general inventory chosen, its technology above lost its class badges."""
    from nms_savecraft.gui import pages_inventory
    app, _read, _ready = app_data
    page = _show(app, "ship", 0, chosen)
    plain, drawn = page.shown_item, []

    def shown(slot_, inv=None):
        item = plain(slot_, inv)
        return SimpleNamespace(**{n: getattr(item, n, None) for n in dir(item)
                                  if not n.startswith("_")} | {
            "cls": "S" if slot_.item == "JET1" else None})
    monkeypatch.setattr(page, "shown_item", shown)
    monkeypatch.setattr(pages_inventory, "_badge",
                        lambda cv, left, bottom, letter, font, tags: drawn.append(tags[-1]))
    page.draw()
    assert [t[-8:] for t in drawn] == ["class0_0", "class1_0"]
