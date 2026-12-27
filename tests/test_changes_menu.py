"""A right-click on the Changes page offers Undo: the row clicked is selected; a
past change that can be undone is undone as by Undo the selected one, one that cannot says
why, greyed; a pending change is taken back newest first, as by Undo. Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import writer
from nms_savecraft.edits import Edit
from nms_savecraft.gui import actions

from .test_gui import close
from .test_unlock_held import _held_unlock, quiet  # noqa: F401 - the fixture
from .test_unlock_rewards import _window, world  # noqa: F401 - the fixture
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it
from nms_savecraft.gui.widgets import right_buttons


def _labels(menu):
    return [(menu.entrycget(i, "label"), entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"] \
        if menu.index("end") is not None else []


def _past(**kw):
    return {"op_id": "op-20261120T000000Z-0001", "at": 1795140000, "what": "rename ship",
            "folder": "x", "platform": "steam", "slot": 1, "save": "First", "undoable": True,
            **kw}


def test_a_right_click_on_a_past_change_selects_it_and_undoes_it(world, tmp_path, monkeypatch):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("changes")
            page._fill([_past(what="newer", op_id="op-20261120T000000Z-0002"), _past()])
            undone = []
            monkeypatch.setattr(actions, "undo_change", lambda app, change: undone.append(change))
            menu = page.row_menu(page.tree, "c1")
            assert page.tree.selection() == ("c1",)
            # then its Compare with before... (tests/test_ui_list_menus.py)
            assert _labels(menu) == [("Undo", "normal"), ("Compare with before...", "normal")]
            menu.invoke(0)
            assert [c["what"] for c in undone] == ["rename ship"]
        finally:
            close(window)


def test_a_past_change_that_cannot_be_undone_says_why_greyed(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("changes")
            page._fill([_past(gone=True), _past(undoable=False), _past(undoes="op-1")])
            for iid, why in (("c0", "no longer in your save"),
                             ("c1", "undo the newer changes to that save first"),
                             ("c2", "cannot be undone here")):
                (label, state), _compare = _labels(page.row_menu(page.tree, iid))
                assert label == f"Undo: {why}" and state == "disabled"
        finally:
            close(window)


def test_a_right_click_on_a_pending_change_takes_back_the_newest(world, tmp_path, quiet):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            place = window.snapshot.live.saves[0].place
            _edit, made = writer.make_held(window.held, place, lambda root: Edit(
                "rename the save", (api.Replace(("CommonStateData", "SaveName"),
                                                api.dumps("Renamed")),)))
            window.held.hold(made)
            window.on_held()
            _held_unlock(window, live, "Metal Plating")
            assert len(window.held) == 2
            page = window.show("changes")
            (label, state), = _labels(page.row_menu(page.held_tree, "h1"))   # the older one
            assert (label, state) == ("Undo: the newest change first", "disabled")
            menu = page.row_menu(page.held_tree, "h2")
            assert page.held_tree.selection() == ("h2",)
            assert _labels(menu) == [("Undo", "normal")]
            menu.invoke(0)
            assert len(window.held) == 1
        finally:
            close(window)


def test_a_right_click_on_nothing_offers_nothing(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("changes")
            assert _labels(page.row_menu(page.tree, "")) == []
            right = right_buttons(page.tree)[0]         # this system's right-click
            assert page.tree.bind(right) and page.held_tree.bind(right)
        finally:
            close(window)
