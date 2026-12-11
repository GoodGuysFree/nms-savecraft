"""The question before a freighter replaces another save's names both saves and both freighters
(it used to ask "That save's freighter (its own freighter) is
replaced by this one", naming neither): "Hatchery Run's freighter 'Northern Ark' is replaced by
'Ember Hope' from Builders Yard". A freighter its save keeps no name for goes by the
name Savecraft shows for it (the one the game makes up). Made-up saves only."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import testing

from nms_savecraft import copies, present

from .test_freighter_copy import CAPITAL, FREIGHTER, MINE, THEIRS, freighter, psd


def named_save(p, name):
    return testing.obfuscated({"CommonStateData": {"SaveName": name},
                               "BaseContext": {"PlayerStateData": p}})


def test_the_question_names_both_saves_and_the_names_shown_for_unnamed_freighters():
    source = named_save(psd(CAPITAL, "", 40, THEIRS), "Builders Yard")
    target = named_save(psd(FREIGHTER, "", 7, MINE), "Hatchery Run")
    edit = copies.copy_asset(source, freighter(source), target,
                             shown=("Ember Hope", "Northern Ark"))
    assert edit.ask.startswith("Hatchery Run's freighter 'Northern Ark' is replaced by "
                               "'Ember Hope' from Builders Yard, with its interior")
    assert "Hatchery Run's frigates and squadron stay" in edit.ask
    assert "its own freighter" not in edit.ask and "this one" not in edit.ask


def test_a_name_the_player_gave_comes_before_the_one_shown():
    source = named_save(psd(CAPITAL, "Ark", 40, THEIRS), "Builders Yard")
    target = named_save(psd(FREIGHTER, "Home", 7, MINE), "Hatchery Run")
    edit = copies.copy_asset(source, freighter(source), target, shown=("Ember", "Northern"))
    assert edit.ask.startswith("Hatchery Run's freighter 'Home' is replaced by 'Ark' from "
                               "Builders Yard")


def test_with_no_name_at_all_the_question_still_names_the_saves():
    source = named_save(psd(CAPITAL, "", 40, THEIRS), "Builders Yard")
    target = named_save(psd(FREIGHTER, "", 7, MINE), "Hatchery Run")
    edit = copies.copy_asset(source, freighter(source), target)
    assert edit.ask.startswith("Hatchery Run's freighter is replaced by the freighter from "
                               "Builders Yard, with")


def test_from_the_slot_s_other_save_the_question_says_where_it_comes_from():
    """It used to name neither freighter: the slot's other save has the
    same name, so it says where in the slot the freighter comes from."""
    source = named_save(psd(FREIGHTER, "", 40, MINE), "Hatchery Run")
    target = named_save(psd(CAPITAL, "", 7, MINE), "Hatchery Run")
    edit = copies.copy_asset(source, freighter(source), target, shown=("Old", "New"),
                             came="the slot's other save")
    assert edit.ask.startswith("Hatchery Run's freighter 'New' is replaced by 'Old' from the "
                               "slot's other save, with")


def test_copy_from_the_other_save_passes_both_names(monkeypatch):
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    place = SimpleNamespace(slot=14, member="A")
    asset = SimpleNamespace(kind="freighter", index=None, context="main", key="f", name="")
    other = SimpleNamespace(place=place, asset=asset, load="other")
    loaded = SimpleNamespace(place=place, asset=asset, load="")
    held = SimpleNamespace(place=place, member="B-member")
    snap = SimpleNamespace(data=None, live=SimpleNamespace(others=[held]),
                           index=SimpleNamespace(copies=(other, loaded)))
    app = SimpleNamespace(snapshot=snap, settings=SimpleNamespace(game_data_dir=lambda: None))
    names = {id(other): "Old", id(loaded): "New"}
    monkeypatch.setattr(present, "generated_name", lambda c, data: names[id(c)])
    for name, value in (("_shown_old", lambda app: False), ("_working", lambda app: False),
                        ("_ready", lambda app, places, title="": True),
                        ("busy", lambda app, text, work: {"source": 1}),
                        ("_named", lambda app, copy, made: made),
                        ("tech_names", lambda app: None),
                        ("run_edit", lambda app, place, make, **kw: make({"target": 1}))):
        monkeypatch.setattr(actions, name, value)
    monkeypatch.setattr(writer, "source_readiness", lambda member, data: "")
    seen = {}
    monkeypatch.setattr(copies, "copy_asset", lambda *a, **kw: seen.update(kw) or "edit")
    assert actions.copy_from_other(app, other) == "edit"
    assert seen["shown"] == ("Old", "New") and seen["came"] == "the slot's other save"


def test_the_gui_finds_the_names_shown_for_both_freighters(monkeypatch):
    from nms_savecraft.gui import actions
    here, there = SimpleNamespace(slot=1), SimpleNamespace(slot=2)

    def copy(place, key, load=""):
        asset = SimpleNamespace(kind="freighter", index=None, context="main", key=key)
        return SimpleNamespace(place=place, asset=asset, load=load)
    mine, theirs, other = copy(here, "a"), copy(there, "b"), copy(there, "c", load="other")
    snap = SimpleNamespace(data=object(), index=SimpleNamespace(copies=(mine, other, theirs)))
    monkeypatch.setattr(present, "generated_name", lambda c, data: f"name {c.asset.key}")
    app = SimpleNamespace(snapshot=snap)
    assert actions._freighter_shown(app, mine, there) == ("name a", "name b")
    ship = SimpleNamespace(place=here, asset=SimpleNamespace(kind="ship"))
    assert actions._freighter_shown(app, ship, there) == ("", "")
