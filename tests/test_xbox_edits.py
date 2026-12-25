"""Xbox / Game Pass saves are changed too (core 0.6.5.3: plan_edit and plan_edits take Xbox slots, all Steam or all Xbox in one
write; duplicating a save stays Steam and GOG only; account unlocks are Xbox's too since core
0.6.5.4). Made-up places."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api

from nms_savecraft import copies, writer
from nms_savecraft.gui import actions, itemactions
from nms_savecraft.saveindex import Place

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
STEAM = Place(Path("st_1"), "steam", 1, "A")
STEAM2 = Place(Path("st_1"), "steam", 2, "A")
XBOX = Place(Path("wgs"), "xbox", 1, "A")
XBOX2 = Place(Path("wgs"), "xbox", 2, "A")
#: GOG's folder: Steam's format, read by the core as "steam"; its player is GOG's ("gog")
GOG = Place(Path("DefaultUser"), "steam", 1, "A")


def _copy(place, kind="ship", current=False):
    a = api.Asset(context="base", kind=kind, index=0,
                  where=("BaseContext", "PlayerStateData", "ShipOwnership", 0),
                  key=f"{SHIP}|0x51", name="Swift", model=SHIP, cls="C", current=current,
                  galaxy=None, address=None)
    return SimpleNamespace(place=place, asset=a, load=None, playthrough=None)


def _app(*places, store=None):
    saves = [SimpleNamespace(place=p, facts=SimpleNamespace(galaxy={"base": 0}, room={}),
                             readable=True) for p in places]
    return SimpleNamespace(snapshot=SimpleNamespace(live=SimpleNamespace(saves=saves, others=[]),
                                                    index=SimpleNamespace(everywhere=lambda c: [c],
                                                                          copies=[])),
                           storage_place=lambda: store)


def test_xbox_and_steam_are_the_platforms_savecraft_changes():
    assert writer.changed_platform("steam") and writer.changed_platform("xbox")
    assert not writer.changed_platform("ps")


def test_an_xbox_save_s_changes_are_offered():
    groups = itemactions.of_asset(_app(XBOX, XBOX2), _copy(XBOX), here="assets")
    whys = {a.text: a.why for g in groups for a in g if a.changes}
    for text in ("Edit ship...", "Take the look of another ship...", "Make it my current ship",
                 "Delete ship...", "Copy to another save...", "Move to another save..."):
        assert whys[text] == "", text


def test_a_move_stays_on_one_platform():
    """The core writes a pair all Steam or all Xbox: a move between the two is refused, a copy
    is one save's write and goes either way."""
    why = actions.move_target_why(_app(STEAM, XBOX), _copy(STEAM))
    assert why(XBOX, "base") == actions.MOVE_PLATFORM and why(STEAM2, "base") == ""
    assert itemactions._move_why(_app(STEAM, XBOX), _copy(STEAM)) == itemactions.NO_OTHER_SAME
    assert itemactions._move_why(_app(STEAM, STEAM2, XBOX), _copy(STEAM)) == ""
    assert actions.copy_targets(_app(STEAM, XBOX).snapshot, _copy(STEAM))


def test_an_xbox_save_s_asset_is_parked_too():
    """Storage is kept in the vault: any save Savecraft changes parks into it."""
    app = _app(STEAM, XBOX)
    act = lambda text, cmd=None, why="", changes=False: SimpleNamespace(text=text, why=why)  # noqa: E731
    assert itemactions._park(app, _copy(XBOX), act).why == ""
    assert itemactions._park(app, _copy(STEAM), act).why == ""


def test_steam_and_xbox_changes_are_not_held_together():
    held = SimpleNamespace(changes=[object()], places=lambda: [STEAM])
    assert actions.mixes_platforms(SimpleNamespace(held=held), [XBOX])
    assert not actions.mixes_platforms(SimpleNamespace(held=held), [STEAM2])
    empty = SimpleNamespace(changes=[], places=lambda: [])
    assert not actions.mixes_platforms(SimpleNamespace(held=empty), [XBOX])


def test_readiness_takes_xbox_saves(monkeypatch):
    monkeypatch.setattr(api, "game_running", lambda: False)
    member = SimpleNamespace(valid=False, info=None)
    said = writer.readiness(XBOX, member, None) or ""
    assert "Steam and GOG" not in said
    assert "Steam and GOG" not in (writer.undo_readiness({"platform": "xbox"}) or "")


def test_a_copy_into_an_xbox_save_takes_its_xbox_owner(monkeypatch):
    """A corvette's interior, a base or a settlement copied becomes the target player's: the
    owner block of the target's platform first (a cross-save player has both)."""
    seen = []
    monkeypatch.setattr(api, "rehomed", lambda entry, target, context="base", *, platform=None:
                        seen.append(platform) or b"{}")
    with copies.target_platform("xbox"):
        api.rehomed({}, {}, "base", platform=copies.TARGET_PLATFORM.get())
    assert seen == ["xbox"] and copies.TARGET_PLATFORM.get() == "steam"


@pytest.mark.parametrize("platform", ["steam", "xbox", "gog"])
def test_the_writer_builds_with_the_target_s_platform(platform, monkeypatch):
    seen = []
    store = SimpleNamespace(shared_root=lambda p: {}, make=lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(writer, "held_root", lambda s, p: ({}, {}))
    monkeypatch.setattr(writer, "_tools_kept", lambda parts, made: (None, (), ()))
    place = {"xbox": XBOX, "gog": GOG}.get(platform, STEAM)

    def build(root):
        seen.append(copies.TARGET_PLATFORM.get())
        return writer.Edit("x", ())
    writer.make_held(store, place, build)
    assert seen == [platform]


def test_duplicating_stays_steam_and_gog(monkeypatch):
    """Account unlocks are Xbox's too since core 0.6.5.4 (test_xbox_unlocks); Duplicate is
    not (plan_duplicate is Steam's)."""
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda t, text, **k: said.append(text))
    app = SimpleNamespace(working=False, snapshot=None, read_only=False)
    monkeypatch.setattr(actions, "_working", lambda a: False)
    monkeypatch.setattr(actions, "_shown_old", lambda a: False)
    actions.duplicate_save(app, XBOX)
    assert len(said) == 1 and "Steam and GOG" in said[0]


# --- changes held for the other platform ---------------------------------------------------------

def _said(monkeypatch):
    out = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda t, text, **k: out.append(text))
    return out


def _held_app(*held_places, saves=()):
    held = SimpleNamespace(changes=[object()] if held_places else [],
                           places=lambda: list(held_places))
    app = _app(*saves)
    app.held = held
    return app


def test_a_change_made_beside_the_other_platform_s_is_refused_everywhere(monkeypatch):
    """run_made (Learn, Forget) held beside an Xbox change; Apply then failed."""
    said = _said(monkeypatch)
    monkeypatch.setattr(actions, "_working", lambda a: False)
    app = _held_app(XBOX)
    assert actions.run_made(app, [STEAM], lambda: pytest.fail("made")) is None
    assert said == [actions.MIXED_PLATFORMS]


def test_parking_several_greys_the_one_in_use(app):  # noqa: F811
    from nms_savecraft import assets
    page = app.show("assets")
    place = app.snapshot.live.saves[0].place
    c = assets.Copy(place, "First", 1, 1, 0, _copy(place, current=True).asset, "")
    whys = {a.text: a.why for g in page._many_actions([c, c]) for a in g}
    # the one it cannot park named
    assert whys["Park the 2 selected in storage"].startswith("'Swift': ")


def test_a_stack_goes_only_to_a_save_of_its_platform():
    from nms_savecraft.gui import pages_inventory
    why = pages_inventory.stack_target_why(STEAM)
    assert why(XBOX, "base") == actions.MOVE_PLATFORM and why(STEAM2, "base") == ""


def test_an_xgs_only_xbox_folder_is_only_read():
    xgs = Place(Path("Packages/x/SystemAppData/xgs/acct"), "xbox", 1, "A")
    assert not writer.changed_place(xgs) and writer.changed_place(XBOX)
    assert writer.place_why(xgs) == writer.XGS_ONLY
    assert itemactions._steam_why(_copy(xgs)) == writer.XGS_ONLY


def test_several_saves_of_both_platforms_are_refused_once(monkeypatch):
    said = _said(monkeypatch)
    app = _held_app()
    assert not actions.one_platform(app, [STEAM, XBOX])
    assert said == [actions.MIXED_PLATFORMS]
    assert actions.one_platform(_held_app(STEAM), [STEAM2])


def test_an_xbox_save_s_account_unlocks_are_asked_for_too(monkeypatch):
    """Core 0.6.5.4 reads and writes an Xbox account's data: what a change needs unlocked
    there is asked as on Steam (it was skipped while the core read none)."""
    from nms_savecraft import gates
    monkeypatch.setattr(gates, "touches", lambda edit: True)
    special = SimpleNamespace(name="X", writable=True)
    monkeypatch.setattr(gates, "brought", lambda data, before, after, account: [special])
    monkeypatch.setattr(actions, "busy", lambda app, text, work: work())
    monkeypatch.setattr(api, "read_account", lambda folder: None)
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", lambda *a, **k: True)
    app = SimpleNamespace(snapshot=SimpleNamespace(data=object()), held=object())
    made = SimpleNamespace(texts={XBOX: "{}", STEAM: "{}"}, befores={XBOX: {}, STEAM: {}},
                           roots={XBOX: {}, STEAM: {}})
    assert actions._unlocks_wanted(app, object(), made) == [(XBOX, [special]),
                                                            (STEAM, [special])]


def test_the_writer_s_direct_paths_build_for_the_target_s_platform(monkeypatch, tmp_path):
    seen = []
    data = tmp_path / "save"
    data.write_bytes(b"{}")
    monkeypatch.setattr(writer, "current_member",
                        lambda place, *a: SimpleNamespace(data_path=data, info=None))
    monkeypatch.setattr(api, "decode_save", lambda raw, **k: SimpleNamespace(root={}))

    def build(root):
        seen.append(copies.TARGET_PLATFORM.get())
        raise writer.EditError("stop")
    with pytest.raises(Exception):
        writer.prepare(XBOX, build)
    assert seen == ["xbox"]


@pytest.mark.parametrize("target,platform", [(STEAM2, "steam"), (XBOX2, "xbox"), (GOG, "gog")])
def test_a_move_builds_with_the_target_s_platform(target, platform, monkeypatch):
    seen = []
    store = SimpleNamespace(make=lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(writer, "held_root", lambda s, p: ({}, {}))
    monkeypatch.setattr(writer, "_tools_kept", lambda parts, made: (None, (), ()))

    def build(source_root, target_root):
        seen.append(copies.TARGET_PLATFORM.get())
        return writer.Edit("x", ()), writer.Edit("x", ())
    writer.make_held_move(store, STEAM, target, build)
    assert seen == [platform]


def test_the_writer_s_direct_paths_build_for_a_gog_save_as_gog(monkeypatch, tmp_path):
    seen = []
    data = tmp_path / "save"
    data.write_bytes(b"{}")
    monkeypatch.setattr(writer, "current_member",
                        lambda place, *a: SimpleNamespace(data_path=data, info=None))
    monkeypatch.setattr(api, "decode_save", lambda raw, **k: SimpleNamespace(root={}))

    def build(*roots):
        seen.append(copies.TARGET_PLATFORM.get())
        raise writer.EditError("stop")
    with pytest.raises(Exception):
        writer.prepare(GOG, build)
    with pytest.raises(Exception):
        writer.prepare_move(STEAM, GOG, build)
    assert seen == ["gog", "gog"]


def test_a_gog_save_s_title_list_names_its_gog_player(monkeypatch):
    seen = []
    app = SimpleNamespace(snapshot=SimpleNamespace(data=object()),
                          held=SimpleNamespace(unlock_marks=lambda folder: set()))
    monkeypatch.setattr(actions, "_working", lambda a: False)
    monkeypatch.setattr(actions, "_ready", lambda *a, **k: True)
    monkeypatch.setattr(actions, "busy", lambda a, words, work: work())
    monkeypatch.setattr(api, "read_account", lambda folder: None)
    monkeypatch.setattr(writer, "root_seen", lambda store, place: {})
    monkeypatch.setattr(api, "player_name", lambda root, platform: seen.append(platform))
    monkeypatch.setattr(actions.titles, "title_of", lambda root: None)
    monkeypatch.setattr(actions.rewards, "titles_of", lambda *a: [])
    monkeypatch.setattr(actions, "ask_title", lambda *a, **k: None)
    for place in (GOG, STEAM, XBOX):
        assert actions.choose_title(app, place) is None
    assert seen == ["gog", "steam", "xbox"]


from .test_gui import app, world  # noqa: E402, F401 - the fixtures
