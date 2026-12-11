"""A change names an asset its save keeps no name for by the name Savecraft shows (a change once
said "set the traits of frigate the frigate" for one named 'Vexli KY1'): every edit's wording for an
unnamed one ("the frigate", "this ship", "#4")."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import edits
from nms_savecraft.gui import actions


def _copy(kind, index=3):
    return SimpleNamespace(asset=SimpleNamespace(name="", kind=kind, index=index))


@pytest.mark.parametrize("kind, what, want", [
    ("frigate", "set the traits of frigate the frigate", "set the traits of frigate 'Vexli KY1'"),
    ("companion", "set the traits of the companion", "set the traits of 'Vexli KY1'"),
    ("ship", "give ship this ship the look of 'Bold'", "give ship 'Vexli KY1' the look of 'Bold'"),
    ("ship", "make ship #4 the current ship", "make ship 'Vexli KY1' the current ship"),
    ("multitool", "set the multi-tool to class S", "set 'Vexli KY1' to class S"),
    ("ship", "copy a ship in from another save", "copy 'Vexli KY1' in from another save"),
])
def test_an_unnamed_one_is_named_as_shown(monkeypatch, kind, what, want):
    monkeypatch.setattr(actions.present, "generated_name", lambda _c, _d: "Vexli KY1")
    app = SimpleNamespace(snapshot=None)
    made = actions._named(app, _copy(kind), edits.Edit(what, (), "ask?"))
    assert made.what == want and made.ask == "ask?"


def test_a_named_one_is_left_as_it_is(monkeypatch):
    monkeypatch.setattr(actions.present, "generated_name", lambda _c, _d: "Vexli KY1")
    copy = SimpleNamespace(asset=SimpleNamespace(name="Mine", kind="frigate", index=0))
    edit = edits.Edit("set the traits of frigate 'Mine'", ())
    assert actions._named(SimpleNamespace(snapshot=None), copy, edit) is edit
