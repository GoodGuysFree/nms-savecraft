"""The mouse's sideways wheel scrolls sideways, and a slot's place is counted from 1 (the
horizontal scroller used to move up and down, and places were shown 0-based)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import present
from nms_savecraft.gui import app as app_module

from .test_gui import app, editable, world  # noqa: F401 - the fixtures


@pytest.mark.parametrize("x, y, text", [(0, 0, "column 1, row 1"), (8, 0, "column 9, row 1"),
                                        (None, None, ""), (3, None, "")])
def test_a_slot_s_place_is_counted_from_one(x, y, text):
    assert present.slot_text(x, y) == text


def test_the_sideways_wheel_scrolls_the_inventory_grid_sideways_not_up_and_down(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    cv = page.canvas
    assert "_wheel_sideways" in cv.bind("<Shift-MouseWheel>") or cv.bind("<Shift-MouseWheel>")
    moved = []
    cv.xview = lambda: (0.0, 0.5)                   # wider than the view
    cv.xview_scroll = lambda n, what: moved.append(("x", n))
    cv.yview_scroll = lambda n, what: moved.append(("y", n))
    for handler, delta in ((page._wheel_sideways, -120), (page._wheel_sideways, 120),
                           (page._wheel, -120)):    # right (Tk's sign), left, the wheel down
        assert handler(SimpleNamespace(delta=delta)) == "break"
    assert moved == [("x", 1), ("x", -1), ("y", 1)]
    assert cv.bind("<Shift-MouseWheel>") != cv.bind("<MouseWheel>")


def test_the_sideways_wheel_moves_a_list_a_good_step_not_a_pixel():
    moved = []
    widget = SimpleNamespace(xview=lambda: (0.2, 0.7),
                             xview_scroll=lambda n, what: moved.append((n, what)))
    assert app_module.sideways(SimpleNamespace(widget=widget, delta=-120)) == "break"
    assert app_module.sideways(SimpleNamespace(widget=widget, delta=240)) == "break"
    assert moved == [(app_module.SIDEWAYS_STEP, "units"), (-2 * app_module.SIDEWAYS_STEP, "units")]


def test_the_sideways_wheel_leaves_a_list_or_grid_that_fits_where_it_is(editable):
    """When the central area fits in the view, the sideways wheel does not move it."""
    moved = []
    fits = SimpleNamespace(xview=lambda: (0.0, 1.0),
                           xview_scroll=lambda n, what: moved.append(n))
    assert app_module.sideways(SimpleNamespace(widget=fits, delta=-120)) == "break"
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    page.canvas.xview = lambda: (0.0, 1.0)
    page.canvas.xview_scroll = lambda n, what: moved.append(n)
    assert page._wheel_sideways(SimpleNamespace(delta=-120)) == "break"
    assert moved == []


def test_the_slot_card_s_words_take_the_card_s_whole_width(editable):
    """A wider card panel used to leave its words as narrow as before: they stretch with the card (and can be copied, as the asset card's)."""
    from nms_savecraft.gui import widgets
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    page.sel = next(s for s in page.container.slots if s.item)
    page._show_slot()
    texts = [w for w in page.detail.winfo_children() if isinstance(w, widgets.Selectable)]
    values = [w for f in page.detail.winfo_children() if f.winfo_class() == "TFrame"
              for w in f.winfo_children() if isinstance(w, widgets.Selectable)]
    assert texts and all(w.pack_info()["fill"] == "x" for w in texts)
    assert values and all(w.pack_info()["fill"] == "x" and w.pack_info()["expand"]
                          for w in values)
    assert "column" in " ".join(w.cget("text") for w in values)
    assert not [w for w in page.detail.winfo_children()
                if w.winfo_class() == "TLabel" and str(w.cget("wraplength")) not in ("", "0")]


def test_every_list_takes_the_sideways_wheel(editable):
    app, _asked, _live = editable
    assert app.bind_class("Treeview", "<Shift-MouseWheel>")
