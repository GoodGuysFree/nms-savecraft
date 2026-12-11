"""The first time something leaves the save a slot loads while the slot's other save (its
auto-save or restore point) still has it, Savecraft says so once: nearly every time something
is deleted from a save, the same thing from the other load slot appears, which may confuse, so
the first time a dialog says the item can still be seen in the auto-save or restore point."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import assets
from nms_savecraft.gui import app as app_module


def _place(member):
    return SimpleNamespace(folder="F", platform="steam", slot=14, member=member)


def _copy(member, key, load=""):
    return SimpleNamespace(place=_place(member), load=load,
                           asset=SimpleNamespace(kind="ship", key=key, context="base", name=key))


def _index(mine, others=()):
    return SimpleNamespace(copies=tuple(mine), others=tuple(others))


def test_what_left_the_loaded_save_but_stays_in_the_other_is_found():
    before = _index([_copy("A", "Dart"), _copy("A", "Keel")])
    after = _index([_copy("A", "Keel")], [_copy("B", "Dart", "other")])
    assert [c.asset.key for c in assets.newly_other(before, after)] == ["Dart"]


def test_what_was_in_the_other_save_already_is_not_news():
    before = _index([_copy("A", "Keel")], [_copy("B", "Dart", "other")])
    after = _index([_copy("A", "Keel")], [_copy("B", "Dart", "other")])
    assert assets.newly_other(before, after) == []


def test_the_note_names_the_two_halves():
    gone = _copy("B", "Dart", "other")                 # the restore point still has it
    text = app_module.other_load_note("'Dart'", "Hatchery Run  [S14]", gone)
    assert "auto-save" in text and "restore point" in text
    assert text.index("auto-save") < text.index("restore point")
    flipped = app_module.other_load_note("'Dart'", "Hatchery Run  [S14]", _copy("A", "Dart",
                                                                              "other"))
    assert flipped.index("restore point") < flipped.index("auto-save")
