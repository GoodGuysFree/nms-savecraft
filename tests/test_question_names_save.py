"""A question about a change made in ANOTHER save says which save (a beta tester's report:
copying a base, "a box popped up about terrain manipulations, but didn't indicate which save";
"That save's store of terrain edits is full ..."). A copy or a move into another save names it
first; a change of the save itself asks as before. Made-up saves; no real dialog opens."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import edits, writer
from nms_savecraft.gui import actions

from .test_collect_quicksilver import _place, window  # noqa: F401 - the fixture

TERRAIN = ("That save's store of terrain edits is full: to make room for this base's, 3 older "
           "terrain edits of that save go. Put it in?")


def _asked(monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or False)
    return asked


def test_a_copy_into_another_save_names_that_save_first(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("copy base 'Home' in from another save", (), TERRAIN), None))
    to, source = _place(window, 2), _place(window, 1)
    with testing.game_closed():
        assert actions.run_edit(window, to, lambda root: None, reads=(source,)) is None
    label = window.snapshot.save_label(to, "Giver")
    assert asked and asked[0].startswith(f"Into {label}:"), asked
    assert TERRAIN in asked[0]


def test_a_move_into_another_save_names_the_save_it_goes_into(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held_move", lambda *a, **k: (
        edits.Edit("move ship 'Swift' in from another save", (), "That save has 6 ships. "
                   "Put it in?"), None))
    source, to = _place(window, 1), _place(window, 4)
    with testing.game_closed():
        assert actions.run_move(window, source, to, lambda s, t: None) is None
    assert asked and asked[0].startswith(f"Into {window.snapshot.save_label(to, 'Other')}:")


def test_a_change_of_the_save_itself_asks_as_before(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("sort the exosuit", (), "Sort it anyway?"), None))
    with testing.game_closed():
        actions.run_edit(window, _place(window, 1), lambda root: None)
    assert asked == ["Sort it anyway?"]


# --- copies and moves into another save --------------------------------------------------------

def test_a_copy_into_an_expedition_names_the_expedition(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("copy base 'Home' in from another save", (), TERRAIN), None))
    to = _place(window, 2)
    with testing.game_closed():
        actions.run_edit(window, to, lambda root: None, reads=(_place(window, 1),),
                         game="expedition")
    label = window.snapshot.save_label(to, "Giver", "expedition")
    assert asked and asked[0].startswith(f"Into {label}:"), asked


def test_a_copy_that_reads_no_live_save_can_still_name_its_save(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("paste ship 'Swift'", (), "That save has 6 ships. Put it in?"), None))
    to = _place(window, 2)
    with testing.game_closed():
        actions.run_edit(window, to, lambda root: None, into=True)    # a vault version's copy
    assert asked and asked[0].startswith(f"Into {window.snapshot.save_label(to, 'Giver')}:")


def test_a_change_of_the_save_that_also_reads_another_asks_as_before(window, monkeypatch):
    asked = _asked(monkeypatch)
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("move ship 'Swift' to slot 3", (), "Move it anyway?"), None))
    here = _place(window, 1)
    with testing.game_closed():
        actions.run_edit(window, here, lambda root: None, reads=(here, _place(window, 2)))
    assert asked == ["Move it anyway?"]


def test_the_unlock_question_names_the_save_too(window, monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import gates
    asked = []
    monkeypatch.setattr(gates, "touches", lambda edit: True)
    monkeypatch.setattr(actions, "busy", lambda app, msg, fn: [
        (_place(window, 2), [SimpleNamespace(name="Pulse Spitter", writable=True)])])
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda _t, text, **k: asked.append(text))
    edit = edits.Edit("copy ship 'Swift' in from another save", ())
    assert actions._unlocks_wanted(window, edit, None, "Into Giver  [S2]:") is None
    assert asked and asked[0].startswith("Into Giver  [S2]:\n\nThis change brings in")


def test_holding_a_change_hands_the_unlock_question_the_same_words(window, monkeypatch):
    seen = []
    monkeypatch.setattr(writer, "make_held", lambda *a, **k: (
        edits.Edit("copy ship 'Swift' in from another save", ()), None))
    monkeypatch.setattr(actions, "_under_the_limit", lambda *a: True)
    monkeypatch.setattr(actions, "_unlocks_wanted",
                        lambda app, edit, made, into="": seen.append(into))
    to = _place(window, 2)
    with testing.game_closed():
        actions.run_edit(window, to, lambda root: None, reads=(_place(window, 1),))
    assert seen == [f"Into {window.snapshot.save_label(to, 'Giver')}:"]
