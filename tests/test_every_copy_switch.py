"""Every copy: show a copy in its own save. A button on the window, or a double-click, switches
to that save and selects the ship on its Ship slots page. Made-up saves."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft.gui import itemactions

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_gui_edge_cases import _hidden_toplevels


def _widgets(win, kind):
    out, todo = [], [win]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, kind):
            out.append(w)
    return out


def _ship_copies(app):
    ships = [c for c in app.snapshot.index.copies if c.asset.kind == "ship" and c.load != "other"]
    first = min(ships, key=lambda c: c.place.slot)
    other = next(c for c in ships if c.place != first.place)
    return first, other


def _open(app, monkeypatch, copy, here):
    made = _hidden_toplevels(monkeypatch)
    itemactions.every_copy(app, copy, here=here)
    win = made[-1]
    (tree,) = _widgets(win, ttk.Treeview)
    (show,) = [b for b in _widgets(win, ttk.Button) if b.cget("text") == itemactions.SHOW_THERE]
    return win, tree, show


def _row_of(app, tree, copy):
    label = app.snapshot.save_label(copy.place, copy.save_name)
    return next(i for i in tree.get_children() if tree.set(i, "save") == label)


def test_the_button_shows_the_copy_picked_in_its_own_save_on_assets(app, monkeypatch):
    first, other = _ship_copies(app)
    page = app.show("assets")
    page.show_copy(first)
    app.update()
    steps = len(app.backward)
    win, tree, show = _open(app, monkeypatch, first, "assets")
    assert show.instate(["disabled"])                   # until a copy is picked
    tree.selection_set(_row_of(app, tree, other))
    tree.event_generate("<<TreeviewSelect>>")
    app.update()
    assert show.instate(["!disabled"])
    show.invoke()
    app.update()
    assert not win.winfo_exists()                       # the window closes
    page = app.pages["assets"]
    (sel,) = page.tree.selection()
    assert page.rows[sel].place == other.place and page.rows[sel].asset.key == other.asset.key
    assert len(app.backward) == steps + 1               # Back returns to the copy shown before


def test_on_ship_slots_it_shows_that_ship_there_selected(app, monkeypatch):
    """The button, and a double-click (bound to the same: a double-click cannot be made in a
    test's window), switch Ship slots to the copy's save with its card selected."""
    first, other = _ship_copies(app)
    app.show("shipslots")
    app.update()
    _win, tree, show = _open(app, monkeypatch, first, "shipslots")
    assert tree.bind("<Double-1>")
    tree.selection_set(_row_of(app, tree, other))
    tree.event_generate("<<TreeviewSelect>>")
    app.update()
    show.invoke()
    app.update()
    assert app.current == "shipslots"
    slots = app.pages["shipslots"]
    assert slots.chosen() == other.place
    assert slots.selected == other.asset.index


def test_the_shared_menu_opens_it_for_the_page_it_is_on(app, monkeypatch):
    """Show every copy from Ship slots' own menu switches on Ship slots (its ``here``)."""
    seen = []
    monkeypatch.setattr(itemactions, "every_copy",
                        lambda a, c, over=None, here="assets": seen.append(here))
    first, _other = _ship_copies(app)
    for here in ("assets", "shipslots"):
        acts = [x for g in itemactions.of_asset(app, first, here=here) for x in g
                if x.text == "Show every copy"]
        acts[0].command()
    assert seen == ["assets", "shipslots"]
