"""A question that only warns is asked once a session (a question that explains a limitation
or warns appears once per session): after a Yes it is not asked again while the window is open. A question that
names what it replaces, or what a save holds, is still asked every time."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import copies, edits
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import actions


def test_the_warnings_are_listed():
    # the station's is asked every time, ticked (test_station_acknowledge)
    for text in (ie._ONE_OF_A_KIND, ie._SEEDED, copies.EXPEDITION_WARNING):
        assert text in edits.WARNINGS


def test_a_seen_warning_is_left_out():
    ask, shown = edits.unwarned(ie._SEEDED, set())
    assert ask == ie._SEEDED and shown == {ie._SEEDED}
    assert edits.unwarned(ie._SEEDED, {ie._SEEDED}) == ("", set())


def test_a_warning_and_the_rest_of_its_question():
    more = (ie._SEEDED + " That save has 9 stations, the most the game lets you claim. Put it in?")
    left = edits.unwarned(more, {ie._SEEDED})[0]
    assert left.startswith("That save has 9 stations") and left.endswith("Put it in?")


def test_a_question_that_is_no_warning_stays():
    ask = "This replaces the freighter 'Ark' in 'Main'. Go ahead?"
    assert edits.unwarned(ask, set(edits.WARNINGS)) == (ask, set())


def test_warning_and_another_question_together():
    ask = copies.EXPEDITION_WARNING + "\n\nThis replaces 'Ark'. Go ahead?"
    left, shown = edits.unwarned(ask, {copies.EXPEDITION_WARNING})
    assert left == "This replaces 'Ark'. Go ahead?" and shown == set()


def test_the_window_asks_a_warning_once_after_yes(monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    app = SimpleNamespace()
    edit = edits.Edit("duplicate", (), ie._ONE_OF_A_KIND)
    ok, shown = actions._warned_ask(app, edit)
    assert ok and asked == [ie._ONE_OF_A_KIND]
    actions._warnings_agreed(app, shown)
    ok, _ = actions._warned_ask(app, edit)
    assert ok and len(asked) == 1


def test_a_no_asks_again_next_time(monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or False)
    app = SimpleNamespace()
    edit = edits.Edit("duplicate", (), ie._SEEDED)
    assert not actions._warned_ask(app, edit)[0]
    assert not actions._warned_ask(app, edit)[0]
    assert len(asked) == 2


def test_an_older_save_is_asked_about_once_a_session(monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda _t, text, **k: asked.append(text) or True)
    monkeypatch.setattr(actions.writer, "newest_set", lambda _d: None)
    monkeypatch.setattr(actions.writer, "older_release", lambda _m, _d: "7.10")
    app = SimpleNamespace(settings=SimpleNamespace(game_data_dir=lambda: None))
    member = SimpleNamespace(info=SimpleNamespace(base_version=4230))
    one = SimpleNamespace(folder="a", slot=1)
    two = SimpleNamespace(folder="a", slot=2)
    found = actions._older(app, one, member)
    assert actions._older_asked(app, [found])
    assert actions._older(app, two, member) is None
