"""The Inventories page's toolbar: a greyed "Split (planned)" button
and right-click entry (splitting a stack comes later), and Add item... greyed while the cell
picked is a closed slot (nothing can be added there)."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures


def _page(app):
    app._running = False                # as with the game closed: the game may run meanwhile
    page = app.show("inventories")
    page.container = next(i for i in page.inventories if i.valid)
    return page


def test_split_is_on_for_a_stack_picked_that_can_be_split(app):
    """Split is built; greyed with why until a stack is picked."""
    page = _page(app)
    assert page.split_btn.cget("text") == "Split..."
    page.sel = None
    page.draw()
    assert page.split_btn.instate(["disabled"])
    page.sel = next(s for s in page.container.slots if s.item and s.kind != "Technology"
                    and isinstance(s.amount, int) and s.amount >= 2)
    page.draw()
    assert page.split_btn.instate(["!disabled"]) == (not page._split_why(page.container))


def test_add_item_is_greyed_while_a_closed_slot_is_picked(app):
    page = _page(app)
    c = page.container
    page._picked = (max(x for x, _y in c.valid) + 3, 0)        # past every open slot
    whys = dict(page._tool_whys(c))
    assert whys[page.add_btn] == "that slot is not open"
    page._picked = c.valid[0]
    assert dict(page._tool_whys(c))[page.add_btn] in ("", "no free slot")


def test_a_cell_past_the_most_slots_is_neither_drawn_nor_picked(app, monkeypatch):
    """A multi-tool of 21 slots, all open, showed 30 cells, the last 9
    like closed slots and selectable. A cell no slot can ever open is left out."""
    from nms_savecraft import inventory_edits as ie
    page = _page(app)
    c = page.container
    xs = [x for x, _y in c.valid]
    past = (max(xs) + 1, 0)
    monkeypatch.setattr(page, "_shape", lambda inv: (max(xs) + 3, 1 + max(y for _x, y in c.valid)))
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": max(xs) + 1, "max_height": 9, "max_slots": len(set(c.valid))})
    assert not page._inside(*past)
    assert page._inside(*c.valid[0])
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: None)     # not known: kept
    assert page._inside(*past)


def test_the_supercharge_question_is_asked_once_a_session(app, monkeypatch):
    """The question does not appear more than once per session.
    After one Yes, a supercharge past the game's count is made without asking again."""
    from nms_savecraft import edits
    from nms_savecraft import inventory_edits as ie
    page = _page(app)
    made = []
    monkeypatch.setattr(ie, "supercharge", lambda r, w, x, y, d: edits.Edit("s", ("c",), "Past?"))
    monkeypatch.setattr(page, "_edit", lambda build, place=None, marks=(): made.append(build({}))
                        or "held")
    page._supercharge((0, 0), None)
    page._supercharge((1, 0), None)
    assert [m.ask for m in made] == ["Past?", ""]
