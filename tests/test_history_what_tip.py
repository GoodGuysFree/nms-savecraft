"""History's What changed, cut off by its column, shows whole in a tooltip that stays while the
pointer is over it (user need 27: no timeout, it stays on hover). Made-up rows."""
from __future__ import annotations

from nms_savecraft.gui import widgets

from .test_gui import app, world  # noqa: F401 - the fixtures

LONG = ("its name, its colours, its class (C to S), its seed and 3 of its inventories "
        "(the cargo, the technology and the second technology)")


def _row(page, what):
    return page.changes.insert("", "end", values=("changed", "Ship", "Swift", "Fighter", what))


def test_a_cut_off_what_changed_is_its_tip_in_full(app):
    page = app.show("history")
    iid = _row(page, LONG)
    page.changes.column("what", width=widgets.px(page, 120))
    app.update()
    assert page.what_tip(iid) == LONG


def test_one_that_fits_has_no_tip(app):
    page = app.show("history")
    iid = _row(page, "renamed")
    page.changes.column("what", width=widgets.px(page, 300))
    app.update()
    assert page.what_tip(iid) == ""


def test_a_wider_column_drops_the_tip(app):
    page = app.show("history")
    iid = _row(page, LONG)
    page.changes.column("what", width=widgets.px(page, 120))
    assert page.what_tip(iid) == LONG
    page.changes.column("what", width=widgets.px(page, 2000))
    assert page.what_tip(iid) == ""


def test_cropped_measures_the_cell_against_its_column(app):
    page = app.show("history")
    tree = page.changes
    iid = _row(page, LONG)
    tree.column("what", width=widgets.px(page, 120))
    assert widgets.cropped(tree, iid, "what")
    tree.column("what", width=widgets.px(page, 2000))
    assert not widgets.cropped(tree, iid, "what")
    assert not widgets.cropped(tree, "", "what")                    # no row: nothing cut off
