"""One Add item that does what the inventory shown takes, and a right-click that selects the
cell under it: right-clicking a cell selects it if no cell is selected; if only one other
cell is selected, right-clicking a different cell moves the selection."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import actions, pages_inventory

from .test_gui import app, editable, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _menu


def _page(editable, tech: bool):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    filled = [s for s in c.slots if s.item]
    # a free slot: the first stack taken out of the made-up inventory
    c = replace(c, slots=tuple(s for s in c.slots if s is not filled[0]))
    if tech:
        c = replace(c, owner="exosuit", field="Inventory_TechOnly",
                    slots=tuple(s for s in c.slots if not s.item or s.kind == "Technology"))
    page.container = c
    page.draw()
    return page


@pytest.fixture
def asked(monkeypatch):
    """What each picker was asked, and nothing picked: no change is made."""
    seen = []

    def choose(_parent, _app, prompt, names, *_a, **_k):
        seen.append(("choose", prompt, list(names)))
        return None

    def dialog(_parent, _app, _data, inv, **_k):
        seen.append(("add", inv.field))
        return None
    monkeypatch.setattr(actions, "choose", choose)
    monkeypatch.setattr(pages_inventory, "add_item_dialog", dialog)
    monkeypatch.setattr(ie, "installable", lambda inv, data, pair=(), ship_class_=None: [("HYPERDRIVE", "Hyperdrive")]
                        if ie.tech_only(inv) else [])
    return seen


def test_add_item_in_a_technology_inventory_offers_the_technology_it_takes(editable, asked):
    page = _page(editable, tech=True)
    page._add()
    assert asked == [("choose", "Install which technology?", ["Hyperdrive"])]


def test_add_item_in_a_cargo_inventory_offers_substances_and_products(editable, asked):
    page = _page(editable, tech=False)
    page._add()
    assert asked == [("add", page.container.field)]


def test_add_item_in_a_technology_inventory_with_nothing_to_install_says_so(editable, asked,
                                                                             monkeypatch):
    page = _page(editable, tech=True)
    monkeypatch.setattr(ie, "installable", lambda inv, data, pair=(), ship_class_=None: [])
    said = []
    monkeypatch.setattr(page.app, "set_status", said.append)
    page._add()
    assert asked == [] and said == ["No technology can be installed here."]


@pytest.mark.parametrize("tech", [True, False])
def test_an_empty_cell_s_menu_has_one_add_item_whatever_the_inventory(editable, asked,
                                                                      monkeypatch, tech):
    page = _page(editable, tech=tech)
    free = ie.free_slots(page.container)[0]
    labels = _menu(page, monkeypatch, *free)
    assert labels.count("Add item here...") == 1
    assert "Install technology..." not in labels


def test_add_item_here_in_a_technology_inventory_installs_in_the_cell_clicked(editable, asked,
                                                                              monkeypatch):
    page = _page(editable, tech=True)
    spot = ie.free_slots(page.container)[-1]
    done = []
    monkeypatch.setattr(actions, "choose", lambda *_a, **_k: 0)
    monkeypatch.setattr(ie, "install", lambda root, where, tech, x, y, data: done.append(
        (tech, x, y)))
    monkeypatch.setattr(page, "_edit", lambda build, place=None, marks=(): build({}))
    page._add(spot)
    assert done == [("HYPERDRIVE", *spot)]


def test_add_item_in_a_technology_inventory_installs_in_its_first_free_slot(editable, asked,
                                                                            monkeypatch):
    page = _page(editable, tech=True)
    done = []
    monkeypatch.setattr(actions, "choose", lambda *_a, **_k: 0)
    monkeypatch.setattr(ie, "install", lambda root, where, tech, x, y, data: done.append((x, y)))
    monkeypatch.setattr(page, "_edit", lambda build, place=None, marks=(): build({}))
    page._add()
    assert done == [ie.free_slots(page.container)[0]]


def test_install_offers_nothing_its_owner_has_in_its_other_inventory(editable, asked, monkeypatch):
    """The game checks an owner's
    general and technology inventories together."""
    page = _page(editable, tech=True)
    seen = []
    monkeypatch.setattr(ie, "installable", lambda inv, data, pair=(), ship_class_=None: seen.append(pair) or [])
    page._install(ie.free_slots(page.container)[0])
    assert seen == [ie.owner_pair(page.container, page.inventories)]


def test_more_upgrade_modules_of_one_group_than_the_game_keeps_are_told(editable, asked,
                                                                         monkeypatch):
    page = _page(editable, tech=True)
    monkeypatch.setattr(ie, "over_group_limit", lambda invs, data: [("Movement System", 4)])
    page.draw()
    assert page.shape_note.cget("text").endswith("; 4 Movement System modules: the game keeps 3")


# --- the right-click selects ------------------------------------------------------------------

def _boxed(page):
    """The cell the blue box is drawn on."""
    (box,) = page.canvas.find_withtag("picked")
    x0, y0, _x1, _y1 = page.canvas.coords(box)
    step = page.cell + pages_inventory.GAP
    return int(x0) // step, int(y0) // step


def test_a_right_click_with_nothing_selected_selects_the_cell(editable, asked, monkeypatch):
    page = _page(editable, tech=False)
    page._picked = page.sel = None
    page.draw()
    stack = next(s for s in page.container.slots if s.item)
    _menu(page, monkeypatch, stack.x, stack.y)
    assert page._picked == (stack.x, stack.y) and page.sel is stack
    assert _boxed(page) == (stack.x, stack.y)


def test_a_right_click_on_another_cell_moves_the_selection_there(editable, asked, monkeypatch):
    page = _page(editable, tech=False)
    first = next(s for s in page.container.slots if s.item)
    other = ie.free_slots(page.container)[0]
    step = page.cell + pages_inventory.GAP
    page._press(SimpleNamespace(x=first.x * step + 5, y=first.y * step + 5))
    page._release(SimpleNamespace(x=first.x * step + 5, y=first.y * step + 5, state=0))
    assert page._picked == (first.x, first.y)
    _menu(page, monkeypatch, *other)
    assert page._picked == other and page.sel is None
    assert _boxed(page) == other
    _menu(page, monkeypatch, first.x, first.y)          # and back to the stack
    assert page._picked == (first.x, first.y) and page.sel is first


def test_a_right_click_on_an_empty_cell_selects_it_too(editable, asked, monkeypatch):
    page = _page(editable, tech=False)
    page._picked = page.sel = None
    free = ie.free_slots(page.container)[-1]
    _menu(page, monkeypatch, *free)
    assert page._picked == free and page.sel is None
    assert _boxed(page) == free
