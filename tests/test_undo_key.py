"""Ctrl+Z undoes one change, as Undo on the Changes page does for the latest change: only the
last change, and only if you did not switch to a different page. Once you switch, Ctrl+Z says
to go to the Changes page and select the change to undo. On the Changes page, Ctrl+Z is the
same as pressing Undo there, and undoes repeatedly. Made-up saves; a held unlock stands for any change (it writes nothing)."""
from __future__ import annotations

import pytest

from nms_savecraft.gui import app as app_module

from .test_gui import app, world  # noqa: F401 - the fixtures


def _hold(window, n: int):
    place = window.snapshot.live.saves[0].place
    change = window.held.hold_unlock(f"unlock {n}", place.folder,
                                     [("UnlockedTitles", f"^T_{n}")], [f"Title {n}"])
    window.on_held()
    return change


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(app_module.messagebox, "showinfo",
                        lambda title, text, **kw: out.append(text))
    return out


def test_the_change_just_made_here_is_taken_back_once(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    _hold(app, 2)
    app.undo_key()
    assert [c.what for c in app.held.changes] == ["unlock 1"] and not said
    app.undo_key()                                  # only the last change
    assert len(app.held.changes) == 1 and said == [app_module.UNDO_ELSEWHERE]


def test_after_another_page_it_says_where_to_undo(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    app.show("assets")
    app.undo_key()
    assert len(app.held.changes) == 1 and said == [app_module.UNDO_ELSEWHERE]
    assert app_module.UNDO_ELSEWHERE == ("You need to go to the Changes page and select the "
                                         "change you want to Undo.")


def test_on_the_changes_page_it_undoes_again_and_again(app, said):  # noqa: F811
    app.show("rewards")
    _hold(app, 1)
    _hold(app, 2)
    app.show("changes")
    app.undo_key()
    app.undo_key()
    assert app.held.changes == [] and not said


def test_in_a_text_box_it_is_the_box_s_own(app, said):  # noqa: F811
    from tkinter import ttk
    page = app.show("rewards")
    _hold(app, 1)
    box = ttk.Entry(page)
    box.pack()
    app.deiconify()
    box.focus_force()
    app.update()
    if app.focus_get() is not box:
        pytest.skip("the hidden desktop gave the focus elsewhere")
    assert app.undo_key() is None and len(app.held.changes) == 1


def test_taking_back_a_waiting_change_reads_lightly(app, monkeypatch):  # noqa: F811
    """The time from pressing Ctrl+Z until the save name reverted used to be about 4 seconds:
    a change taken back (or all discarded) wrote nothing, so the vault's
    history stands, as when it was held."""
    from nms_savecraft.gui import actions
    reads = []
    monkeypatch.setattr(app, "reload", lambda light=False: reads.append(light))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    app.show("rewards")
    _hold(app, 1)
    _hold(app, 2)
    actions.undo_held(app)
    actions.discard_held(app)
    assert reads == [True, True] and app.held.changes == []
