"""Clipboard Show me (need 28): next to the clipboard's Clear, a Show me button jumps to the page
where the clip was taken (its save and version too) and selects the same again. Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import testing

from nms_savecraft import clipboard
from nms_savecraft.gui import itemactions

from .test_gui import editable, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture

CTRL = 0x0004


def test_show_me_is_greyed_until_something_is_copied_from_somewhere(window):
    assert window.clip_show.instate(["disabled"])
    window.clipboard.copy(clipboard.Clip("ship", b"", "x", "nowhere"))     # no origin
    assert window.clip_show.instate(["disabled"])
    page = _page(window)
    page.select(0)
    page.copy_selected()
    assert window.clip_show.instate(["!disabled"])
    window.clipboard.clear()
    assert window.clip_show.instate(["disabled"])


def test_a_ship_copied_on_ship_slots_is_shown_there_again(window):
    page = _page(window)
    place = page.chosen()
    page.select(3)                              # Hatchery Run's fighter in slot 4
    assert page.copy_selected() is not None
    other = _page(window, slot=2)               # another save, another card
    other.select(0)
    window.show("assets")
    window.show_clip_origin()
    assert window.current == "shipslots"
    page = window.pages["shipslots"]
    assert page.chosen() == place and page.selected == 3 and page.live()


def test_a_corvette_design_copied_from_the_side_panel_is_chosen_again(window):
    page = _page(window)
    at = page.slots.orphans[0].at
    page.select(None, at)
    page.copy_design_chosen()
    page.select(0)
    window.show("assets")
    window.show_clip_origin()
    page = window.pages["shipslots"]
    assert page.design == at


def test_stacks_copied_on_inventories_are_picked_again(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    stacks = sorted((s.x, s.y) for s in page.container.slots if s.item)[:2]
    where = tuple(page.container.where)
    _click(page, *stacks[0])
    from .test_inventory_paste import _ctrl_click
    _ctrl_click(page, *stacks[1])
    page.copy_picked()
    place = page._place()
    app.open_inventory(place, "base", "ship", 0)
    app.show("assets")
    app.show_clip_origin()
    page = app.pages["inventories"]
    assert app.current == "inventories" and tuple(page.container.where) == where
    assert page.picked_cells() == set(stacks)


def test_a_ship_copied_from_its_card_on_assets_is_shown_on_assets(editable):
    app, _asked, _live = editable
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    with testing.game_closed():
        itemactions.copy_to_clipboard(app, ship)
    app.show("saves")
    shown = []
    page = app.show("assets")
    real = page.show_copy
    page.show_copy = lambda c: (shown.append(c), real(c))
    app.show("saves")
    app.show_clip_origin()
    assert app.current == "assets"
    assert shown and shown[-1].place == ship.place and shown[-1].asset.index == ship.asset.index


def test_the_origin_is_not_part_of_what_the_clip_is():
    a = clipboard.Clip("ship", b"x", "Hall", "S1", origin=("shipslots", None, None, 0, None))
    b = clipboard.Clip("ship", b"x", "Hall", "S1", origin=None)
    assert a == b


def test_a_place_gone_says_so(window):
    page = _page(window)
    page.select(0)
    clip = page.copy_selected()
    gone = SimpleNamespace(folder=None, platform="steam", slot=99, member="A")
    window.clipboard.copy(clipboard.Clip(clip.kind, clip.payload, clip.label, clip.source,
                                         origin=("shipslots", gone, None, 0, None)))
    window.show_clip_origin()
    assert "not on this machine" in window.status_text.get()


# --- Show me used to scroll the view though the source items were all visible already: if they
# are visible, the view does not move ------------------------------------------------------

def test_rows_in_view_from_the_canvas_view():
    from nms_savecraft.gui.pages_inventory import rows_in_view
    assert rows_in_view((0.0, 1.0), 6) == (0, 5)            # all of it shows
    assert rows_in_view((0.0, 0.5), 6) == (0, 2)            # the top half: rows 0 to 2 whole
    assert rows_in_view((0.25, 0.75), 8) == (2, 5)
    assert rows_in_view((0.1, 0.6), 10) == (1, 5)


def test_show_me_leaves_the_view_alone_when_the_stacks_are_in_sight(editable, monkeypatch):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    stacks = sorted((s.x, s.y) for s in page.container.slots if s.item)[:2]
    _click(page, *stacks[0])
    from .test_inventory_paste import _ctrl_click
    _ctrl_click(page, *stacks[1])
    page.copy_picked()
    moves = []
    monkeypatch.setattr(page.canvas, "yview", lambda *a: (0.0, 1.0) if not a else None)
    monkeypatch.setattr(page.canvas, "yview_moveto", lambda f: moves.append(f))
    app.show("assets")
    app.show_clip_origin()
    assert app.current == "inventories" and page.picked_cells() == set(stacks)
    assert moves == [], f"the view moved to {moves} with every stack in sight"
    # out of sight (only the rows above the stacks show): it moves
    top = min(y for _x, y in stacks)
    rows = max(page.container.height or 1, 1)
    monkeypatch.setattr(page.canvas, "yview",
                        lambda *a: (0.0, max(top, 0.5) / rows / 2) if not a else None)
    app.show("assets")
    app.show_clip_origin()
    assert moves, "stacks out of sight: the view should move to them"
