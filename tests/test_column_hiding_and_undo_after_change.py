"""The Assets page's kinds, hidden columns, Systems visited's first seen, Ctrl+Z after an undo
and the copy targets. Made-up saves and numbers."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import present, visited
from nms_savecraft.gui import actions

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_undo_key import _hold, said  # noqa: F401 - the fixture
from .test_visited_merge import entry, facts


def _app_with(copy, there):
    """A window whose index has ``copy`` in another save ``there`` too."""
    index = SimpleNamespace(everywhere=lambda c: [copy, there])
    live = SimpleNamespace(saves=[SimpleNamespace(place=there.place, facts=SimpleNamespace(
        room={"base": {"multitool": True}}))])
    return SimpleNamespace(snapshot=SimpleNamespace(index=index, live=live))


@pytest.mark.parametrize("kind, held", [("exocraft", False), ("freighter", False),
                                        ("multitool", True)])
def test_what_takes_the_place_of_that_save_s_own_is_never_held_already(kind, held):
    """An exocraft's (and the freighter's) identity is its slot: every save of the
    playthrough "held it already", though the copy takes the place of that save's own."""
    asset = SimpleNamespace(kind=kind, context="base")
    copy = SimpleNamespace(asset=asset, place="here")
    there = SimpleNamespace(asset=asset, place="there")
    why = actions._target_why(_app_with(copy, there), copy)("there", "base")
    assert (why == actions.HOLDS_IT) is held


def test_a_right_click_finds_its_column_when_one_is_hidden(app):  # noqa: F811
    """With First seen hidden, a right-click on Copies read as First seen."""
    from nms_savecraft.gui.pages_assets import _shown_ids, column_of
    page = app.show("assets")
    page.show_kind("ship")
    app.update()
    shown = _shown_ids(page.tree)
    assert "seen" not in shown
    n = shown.index("copies") + 1
    assert column_of(page.tree, f"#{n}") == "copies" and column_of(page.tree, "#0") == ""


def test_a_hidden_column_takes_no_share_of_the_width(app):  # noqa: F811
    page = app.show("assets")
    page.show_kind("ship")
    app.deiconify()
    app.geometry("1200x700")
    app.update()
    page.tree.refit()
    from nms_savecraft.gui.pages_assets import _shown_ids
    shown = sum(int(page.tree.column(c, "width")) for c in _shown_ids(page.tree))
    first = int(page.tree.column("#0", "width"))
    assert shown + first >= page.tree.winfo_width() - 12


def test_a_new_change_after_an_undo_is_taken_back_too(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    app.undo_key()
    _hold(app, 2)
    app.undo_key()                                  # B, the last change, made here
    assert app.held.changes == [] and not said


def test_an_undo_refused_while_writing_is_not_used_up(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    app.working = True
    try:
        app.undo_key()                              # refused: a change is being written
    finally:
        app.working = False
    assert len(app.held.changes) == 1
    app.undo_key()
    assert app.held.changes == [] and not said


def test_odd_events_are_left_alone(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    assert app.undo_key(SimpleNamespace(widget="popdown.f.l", state=0)) is None   # Tk's own
    assert app.undo_key(SimpleNamespace(widget=app, state=0x1)) is None          # Ctrl+Shift+Z
    assert len(app.held.changes) == 1 and not said


def test_a_version_without_its_time_does_not_hide_the_others():
    a = (1, 1, 1, 0x11)
    (row,) = visited.merge([dict(facts([entry(*a)]), time=1_790_000_000),
                            dict(facts([entry(*a)]), time=0)])
    assert row.first_seen == 1_790_000_000


def test_a_system_s_card_says_nothing_of_another_galaxy_s():
    """Two systems of other galaxies share neither the galaxy nor the address (the address
    is the galaxy's portal glyphs): the card says nothing of the other."""
    asset = SimpleNamespace(kind="system", cls=None, context="base", current=None, name="",
                            model=None, address=None, galaxy=0,
                            facts={"system": [1, 1, 1, 0x11], "planets": [], "sources": [],
                                   "inferred": False, "candidates": [0, 9]})
    copy = SimpleNamespace(asset=asset, galaxy=0, save_name="S", place=SimpleNamespace(
        platform="steam", slot=1, folder="st_1"), gen=None, load="")
    rows = dict(present.facts(copy, None, lives_in="S"))
    assert "Same coordinates" not in rows and not any("too" in v for v in rows.values())

