"""Light and dark at once: switching the theme takes effect immediately. Choosing the look in Settings recolours the open window: its styles, the
side bar, the lists' marks, the inventory grid, the asset card. Made-up saves."""
from __future__ import annotations

from nms_savecraft.gui import theme, widgets

from .test_gui import app, world  # noqa: F401 - the fixtures


def _switch(app) -> dict:
    """Choose in Settings the look the window does not show now; its palette."""
    target = "dark" if app.p == theme.PALETTES["light"] else "light"
    page = app.show("settings")
    page.theme.set(target)
    page._save()
    app.update()
    return theme.PALETTES[target]


def test_choosing_the_look_recolours_the_window_at_once(app):
    assets = app.show("assets")
    iid = next(iter(assets.rows))
    assets.tree.selection_set(iid)
    app.update()
    inventories = app.page("inventories")
    first = app.snapshot
    p = _switch(app)
    assert app.p == p
    assert app.snapshot is first                    # only the look: no reading again
    from tkinter import ttk
    assert ttk.Style(app).lookup(".", "background") == p["bg"]
    assert str(app.nav.cget("background")) == p["nav_bg"]
    sel = app.nav_buttons["settings"]
    assert str(sel.cget("background")) == p["nav_sel"]
    assert str(app.nav_buttons["assets"].cget("background")) == p["nav_bg"]
    from nms_savecraft.gui.pages_assets import OTHER_CONTEXT
    assert str(assets.tree.tag_configure(OTHER_CONTEXT, "background")) == p["other_context"]
    assert str(assets.tree.tag_configure(widgets.HOVER, "background")) == p["hover_bg"]
    app.show("assets")
    app.update()
    card = [w for w in assets.detail.winfo_children() if isinstance(w, widgets.Selectable)]
    assert card and str(card[0].cget("background")) == p["card"]
    page = app.show("inventories")
    app.update()
    assert page is inventories and str(page.canvas.cget("background")) == p["bg"]
    fills = {page.canvas.itemcget(i, "fill") for i in page.canvas.find_withtag("cell")}
    assert fills & {p["slot_bg"], p["slot_empty"]}
    old = theme.PALETTES["light" if p is theme.PALETTES["dark"] else "dark"]
    assert not fills & {old["slot_bg"], old["slot_empty"]}


def test_the_settings_page_no_longer_says_it_waits_for_a_restart(app):
    page = app.show("settings")
    texts = [w.cget("text") for w in _all(page) if w.winfo_class() == "TLabel"]
    assert not any("next time" in str(t) for t in texts)


def _all(widget):
    for w in widget.winfo_children():
        yield w
        yield from _all(w)
