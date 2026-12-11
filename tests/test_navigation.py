"""Back and forward: navigation arrows to go back where the user was before, and forward
again, like the back and forward buttons of a web browser. A step is a move to another page,
another kind of asset, another inventory or save, or a new search; going back shows the page
as it was left, its row still selected. Made-up saves; no real dialog opens."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures


def _kinds(page) -> list[str]:
    return [k for k in page.kinds.get_children() if k != "all"]


def _pick_kind(app, page, kind) -> None:
    page.kinds.selection_set(kind or "all")
    page._on_kind()
    app.update()


def test_back_and_forward_move_between_pages_like_a_browser(app):
    app.show("assets")
    app.backward.clear()
    app.ahead.clear()
    app._arrows()
    assert app.back_btn.instate(["disabled"]) and app.fwd_btn.instate(["disabled"])
    app.show("items")
    app.show("saves")
    assert app.back_btn.instate(["!disabled"])
    app.go_back()
    assert app.current == "items"
    app.go_back()
    assert app.current == "assets"
    assert app.back_btn.instate(["disabled"]) and app.fwd_btn.instate(["!disabled"])
    app.go_forward()
    assert app.current == "items"
    app.show("history")                         # a new step: what was ahead is gone
    assert app.fwd_btn.instate(["disabled"])
    app.go_back()
    assert app.current == "items"


def test_showing_the_page_already_shown_is_no_step(app):
    app.show("assets")
    before = list(app.backward)
    app.show("assets")
    assert app.backward == before


def test_going_back_shows_the_kind_and_the_row_as_they_were_left(app):
    page = app.show("assets")
    kinds = _kinds(page)
    assert kinds
    _pick_kind(app, page, kinds[0])
    iid = next(iter(page.rows))
    page.tree.selection_set(iid)
    app.update()
    chosen = page.rows[iid]
    app.show("items")
    page.show_kind("")                          # changed behind its back meanwhile
    app.go_back()
    app.update()
    assert app.current == "assets" and page.kind == kinds[0]
    (now,) = page.tree.selection()
    from nms_savecraft.gui.pages_assets import same_asset
    assert same_asset(page.rows[now], chosen)


def test_another_kind_of_asset_is_a_step(app):
    page = app.show("assets")
    kinds = _kinds(page)
    _pick_kind(app, page, "")
    _pick_kind(app, page, kinds[0])
    app.go_back()
    app.update()
    assert page.kind == ""
    app.go_forward()
    app.update()
    assert page.kind == kinds[0]


def test_another_inventory_is_a_step_and_back_shows_the_first(app):
    page = app.show("inventories")
    app.update()
    assert len(page.inventories) >= 2
    first = page.container
    page.containers.selection_set("1")
    page._on_container()
    app.update()
    assert page.container is not first
    app.go_back()
    app.update()
    assert app.current == "inventories"
    assert (page.container.owner, page.container.field) == (first.owner, first.field)


def test_a_new_search_is_a_step(app):
    page = app.show("items")
    page.query.set("Oxygen")
    page._enter()
    page.query.set("Metal")
    page._enter()
    app.go_back()
    app.update()
    assert page.query.get() == "Oxygen"


def test_going_back_leaves_no_step_behind_it(app):
    page = app.show("assets")
    kinds = _kinds(page)
    _pick_kind(app, page, kinds[0])
    app.show("items")
    n = len(app.backward)
    app.go_back()
    app.update()                                # the lists' selection events come late
    assert len(app.backward) == n - 1 and len(app.ahead) == 1


def test_the_keys_and_the_mouse_s_side_buttons_go_back_and_forward(app):
    for key in ("<Alt-Left>", "<Alt-Right>"):
        assert app.bind_all(key)
    if app.tk.call("tk", "windowingsystem") == "win32":
        assert app.bind_all("<Button-4>") and app.bind_all("<Button-5>")
