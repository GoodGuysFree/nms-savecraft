"""Collapse all, on the Assets page while it groups its rows. One button: Collapse all while a
group is open, Expand all once every one is closed; off while nothing is grouped. The groups
closed stay closed when the list is filled again (a change held, a read)."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures


def _groups(page):
    return page.tree.get_children("")


def _open(page):
    return [bool(page.tree.item(g, "open")) for g in _groups(page)]


def test_the_button_is_off_until_the_rows_are_grouped(app):
    page = app.pages["assets"]
    page.group.set("Nothing")
    page.refresh()
    assert page.collapse_btn.instate(["disabled"])
    page.group.set("Save")
    page.refresh()
    assert not page.collapse_btn.instate(["disabled"])
    assert str(page.collapse_btn.cget("text")) == "Collapse all"


def test_collapse_all_closes_every_group_and_expand_all_opens_them(app):
    page = app.pages["assets"]
    page.group.set("Save")
    page.refresh()
    assert len(_groups(page)) == 2 and _open(page) == [True, True]
    page.collapse_btn.invoke()
    assert _open(page) == [False, False]
    assert str(page.collapse_btn.cget("text")) == "Expand all"
    page.collapse_btn.invoke()
    assert _open(page) == [True, True]
    assert str(page.collapse_btn.cget("text")) == "Collapse all"


def test_groups_closed_stay_closed_when_the_list_is_filled_again(app):
    page = app.pages["assets"]
    page.group.set("Save")
    page.refresh()
    page.collapse_btn.invoke()
    page.refresh()                                  # as a read or a change held fills it
    assert _open(page) == [False, False]
    assert str(page.collapse_btn.cget("text")) == "Expand all"


def test_one_group_opened_by_hand_makes_the_button_collapse_again(app):
    page = app.pages["assets"]
    page.group.set("Save")
    page.refresh()
    page.collapse_btn.invoke()
    first = _groups(page)[0]
    page.tree.item(first, open=True)
    page.tree.event_generate("<<TreeviewOpen>>")
    app.update()
    page.refresh()
    assert _open(page) == [True, False]             # as the user left them
    assert str(page.collapse_btn.cget("text")) == "Collapse all"


def _dot_room(page):
    """What a row's change dot needs in the tree's own column, one group level down: the
    tree's indent and the dot."""
    from tkinter import ttk

    from nms_savecraft.gui import widgets
    style = ttk.Style(page.tree)
    indent = int(page.tree.winfo_fpixels(str(style.lookup("Treeview", "indent") or 20)))
    return indent + widgets.px(page.tree, 10)


def test_grouped_rows_leave_their_change_dot_room_before_the_name(app):
    """The red dot used to sit too far right while grouping, touching the "M" of Minotaur;
    without grouping it looked right. A grouped row sits
    one indent further right: the tree's own column widens by it, and narrows back."""
    page = app.pages["assets"]
    page.group.set("Nothing")
    page.refresh()
    flat = int(page.tree.column("#0", "width"))
    page.group.set("Save")
    page.refresh()
    grouped = int(page.tree.column("#0", "width"))
    assert grouped >= _dot_room(page)
    assert grouped > flat
    page.group.set("Nothing")
    page.refresh()
    assert int(page.tree.column("#0", "width")) == flat
