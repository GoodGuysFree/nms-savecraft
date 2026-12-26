"""tests/test_gui.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_gui as main
from .mac import CTRL, adapts, again

globals().update(again(main))
adapts(main, "test_ctrl_dragging_a_stack_duplicates_it_into_a_free_slot",
       "test_every_slot_shows_its_item_s_name")
pump, applied, exosuit = main.pump, main.applied, main.exosuit


def test_ctrl_dragging_a_stack_duplicates_it_into_a_free_slot(editable):
    """Command-drag (Ctrl-drag elsewhere) duplicates a stack, but never an item that must not
    appear twice. Onto a slot that holds something, nothing changes."""
    from types import SimpleNamespace

    from nms_savecraft.gui import pages_inventory
    app, asked, live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._press(SimpleNamespace(x=2, y=2, state=CTRL))
    page._release(SimpleNamespace(x=3 * step + 2, y=2, state=CTRL))     # (0, 0) to (3, 0)
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert len(app.held) == 1 and "duplicate" in app.held.changes[0].what
    applied(app)
    got = exosuit(live, 2)
    assert got[(0, 0)] == got[(3, 0)] == ("OXYGEN", 250)
    held = len(app.held)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page._press(SimpleNamespace(x=2, y=2, state=CTRL))
    page._release(SimpleNamespace(x=3 * step + 2, y=2, state=CTRL))     # (3, 0) holds one now
    app.update()
    assert len(app.held) == held and "not empty" in asked[-1]


def test_every_slot_shows_its_item_s_name(app):
    """The words are in the look's slot text colour: the Mac's system look may be the light
    one (black words outlined in white), where Windows' test runs see the dark one."""
    page = app.show("inventories")
    stack = next(s for s in app.snapshot.found.stacks if s.item == "CASING")
    page.canvas.winfo_width = lambda: 800             # a window of a usual size
    app.open_inventory(stack.place, stack.context, stack.owner, stack.index, stack.field)
    cv = page.canvas
    for (x, y), name in (((0, 0), "Oxygen"), ((1, 0), "Metal Plating")):
        shown = [i for i in cv.find_withtag(f"name{x}_{y}")
                 if cv.itemcget(i, "fill") == app.p["slot_text"]]   # not the outline's copies
        assert " ".join(cv.itemcget(i, "text") for i in shown) == name
