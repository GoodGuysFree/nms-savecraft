"""The Inventories page shows the slot's card over the card of the asset whose inventory it
is, its picture too, about half the height each; the asset card has one button, "Jump to asset
page", instead of its buttons; the asset card is at the bottom. Made-up saves."""
from __future__ import annotations

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _words(frame) -> str:
    from nms_savecraft.gui.widgets import Selectable
    out = []
    for w in frame.winfo_children():
        if "text" in w.keys() or isinstance(w, Selectable):
            out.append(str(w.cget("text")))
        out.append(_words(w))
    return " ".join(x for x in out if x)


def _buttons(frame) -> list[str]:
    from tkinter import ttk
    return [w.cget("text") for w in frame.winfo_children() if isinstance(w, ttk.Button)]


def _show(app, owner, index, field="Inventory"):
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", owner, index, field, None, None))
    app.update()
    assert pump(app, lambda: True)
    app.update()
    return page


def test_the_slot_s_card_is_over_the_ship_s_card_with_one_button(app):
    page = _show(app, "ship", 0)
    assert "Swift" in _words(page.asset_card)
    assert _buttons(page.asset_body) == ["Jump to asset page"]
    assert "Slot" in _words(page.detail)
    top, bottom = page.side.panes()
    assert str(top) == str(page.detail) and str(bottom) == str(page.asset_card)


def test_jump_to_asset_page_shows_the_asset_chosen_there(app):
    page = _show(app, "ship", 0)
    jump = next(w for w in page.asset_body.winfo_children()
                if "text" in w.keys() and w.cget("text") == "Jump to asset page")
    jump.invoke()
    app.update()
    assert app.current == "assets"
    assets = app.pages["assets"]
    (chosen,) = assets.tree.selection()
    c = assets.rows[chosen]
    assert (c.asset.kind, c.asset.index, c.place.slot) == ("ship", 0, 1)
    assert "Swift" in _words(assets.detail)


def test_the_exosuit_s_inventory_has_no_asset_card(app):
    page = _show(app, "exosuit", None)
    assert "No asset card" in _words(page.asset_card)
    assert _buttons(page.asset_body) == []


def test_the_two_cards_share_the_height_half_and_half(app):
    page = _show(app, "ship", 0)
    app.deiconify()
    app.geometry("1200x800")
    app.update()
    try:
        height = page.side.winfo_height()
        assert height > 100
        assert abs(page.side.sashpos(0) - height // 2) <= height // 10
    finally:
        app.withdraw()


def test_the_card_draws_the_ship_s_picture(app, monkeypatch):
    from nms_savecraft.gui import pages_assets
    from nms_savecraft.pictures import compose
    png = compose.png_bytes(bytearray(b"\x00\x80\xff\xff" * 64), 8, 8)
    asked = []
    monkeypatch.setattr(pages_assets.pictures, "of_asset",
                        lambda data, asset, look=None: asked.append(asset.name) or png)
    page = _show(app, "ship", 0)
    assert asked == ["Swift"]
    assert [w for w in page.asset_body.winfo_children() if getattr(w, "picture", None)]


def test_a_card_taller_than_its_half_scrolls(app, monkeypatch):
    """The text in green at the bottom used to wrap and be clipped below the end of the
    viewable area: the asset card scrolls in its half of the
    side, as the Assets page's card does, so its last line can be brought into view."""
    from tkinter import ttk

    from nms_savecraft.gui import pages_assets
    from nms_savecraft.pictures import compose
    side = 460
    png = compose.png_bytes(bytearray(b"\x40\x80\xc0\xff" * side * side), side, side)
    monkeypatch.setattr(pages_assets.pictures, "of_asset", lambda data, asset, look=None: png)
    app.deiconify()
    try:
        app.geometry("1100x560")
        app.update()
        page = _show(app, "ship", 0)
        app.update()
        view = page.asset_view
        assert page.asset_body.winfo_reqheight() > view.canvas.winfo_height()
        assert not view.fits()                      # taller than its half: it scrolls
        view.canvas.yview_moveto(1.0)
        app.update()
        badge = next(w for w in page.asset_body.winfo_children()
                     if isinstance(w, ttk.Label) and str(w.cget("style")) == "CardBadge.TLabel")
        top = view.canvas.canvasy(0)
        assert badge.winfo_y() + badge.winfo_height() <= top + view.canvas.winfo_height()
    finally:
        app.withdraw()


def test_a_right_click_on_the_card_s_edges_opens_its_menu_too(app, monkeypatch):
    """The card's words moved into a scrolled frame; a right-click on the
    card's padding or below a short card opens its menu still, as on its words."""
    import tkinter as tk

    from .test_gui import fire
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu.index("end")))
    page = _show(app, "ship", 0)
    for widget in (page.asset_body, page.asset_card, page.asset_view.canvas):
        fire(widget, "<Button-3>")
    assert len(shown) == 3 and all(n is not None for n in shown), shown
