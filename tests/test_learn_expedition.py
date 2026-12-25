"""Learn from another save into a save on an expedition (a warning
before, not a refusal; the running season's milestone items and the ids the season drops are
skipped, and the word counts are not written there: its end bonus pays 45 nanites a word).
Made-up saves; no real dialog."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import knowledge
from nms_savecraft.gui import learning

from .test_gui import app, close, world  # noqa: F401 - the fixtures
from .test_learn_story import ALL_WORDS, _applied, _Data, _rec, _save
from .test_learn_window import _App, _app, root  # noqa: F401 - the fixture

#: What the expedition's season names: a milestone's item, and the ids it drops on load.
SEASON = {"SeasonId": 48, "Stages": [
    {"Milestones": [{"Mission": "^BUILD_PART", "IdToUseInMissionData": "^CASING"},
                    {"Mission": "^DIVE_DEEP", "IdToUseInMissionData": "^"}]},
    {"Milestones": [{"Mission": "^INSTALL_TECH", "IdToUseInMissionData": "^JET1"}]}],
    "ForgottenTech": ["^SCAN1"], "ForgottenProducts": ["^FORGOT"],
    "NeverLearnableTech": ["^NEVER"]}

LEARNABLE = {"CASING": _rec(True), "FORGOT": _rec(True), "PLAIN": _rec(True),
             "JET1": _rec(True, kind="technology", lst="KnownTech"),
             "SCAN1": _rec(True, kind="technology", lst="KnownTech"),
             "NEVER": _rec(True, kind="technology", lst="KnownTech"),
             "LASER": _rec(True, kind="technology", lst="KnownTech")}


def _on_expedition(season=None, **known):
    """A save playing its expedition (both parts know ``known``), with ``season`` its season."""
    root = _save(context="ExpeditionContext", **known)
    root[next(iter(json.loads(api.dumps_named({"ActiveContext": 0}))))] = "Season"
    common = api.get(root, "CommonStateData")
    common.update(json.loads(api.dumps_named({"SeasonData": SEASON if season is None
                                              else season})))
    return root


DONOR = dict(tech=["JET1", "SCAN1", "NEVER", "LASER"], products=["CASING", "FORGOT", "PLAIN"])


def test_the_season_s_milestone_items_and_dropped_ids_are_left_out():
    source, target = _save(**DONOR), _on_expedition()
    assert knowledge.season_ids(target) == {"CASING", "JET1", "SCAN1", "FORGOT", "NEVER"}
    rules = knowledge.rules_for(target, "expedition", _Data(learnable=LEARNABLE))
    found = knowledge.missing(source, target, context="expedition", rules=rules)
    assert found == {"KnownTech": ["^LASER"], "KnownProducts": ["^PLAIN"]}
    # without the game data's rules too: the season's ids come from the save
    assert knowledge.missing(source, target, context="expedition") == found
    # its main game learns them all
    assert knowledge.missing(source, target, context="base", rules=knowledge.rules_for(
        target, "base", _Data(learnable=LEARNABLE))) == {
        "KnownTech": ["^JET1", "^SCAN1", "^NEVER", "^LASER"],
        "KnownProducts": ["^CASING", "^FORGOT", "^PLAIN"]}


def test_a_save_with_no_season_data_leaves_nothing_out():
    root = _save(context="ExpeditionContext")
    assert knowledge.season_ids(root) == frozenset()


def _stats(root, context):
    psd = api.get(root, context, "PlayerStateData")
    group = next(g for g in api.items(psd, "Stats") if api.get(g, "GroupId") == "^GLOBAL_STATS")
    return {api.get(s, "Id"): api.get(s, "Value", "IntValue") or 0
            for s in api.items(group, "Stats")}


def _with_stats(root):
    stats = json.loads(api.dumps_named({"Stats": [{"GroupId": "^GLOBAL_STATS", "Stats": [
        {"Id": "^WORDS_LEARNT", "Value": {"IntValue": 1}}]}]}))
    for context in ("BaseContext", "ExpeditionContext"):
        api.get(root, context, "PlayerStateData").update(json.loads(json.dumps(stats)))
    return root


def test_words_are_learned_into_an_expedition_but_its_word_counts_stay():
    """Written, the counts would finish its word milestones and pay its end bonus
    (45 nanites a word) at once."""
    source = _save(words=ALL_WORDS)
    target = _with_stats(_on_expedition(words=[("G1", (0,))]))
    rules = knowledge.rules_for(target, "expedition", _Data())
    edit = knowledge.learn_from(source, target, "Main", context="expedition", rules=rules,
                                only=["words"])
    after = _applied(target, edit)
    psd = api.get(after, "ExpeditionContext", "PlayerStateData")
    assert len(api.items(psd, "KnownWordGroups")) > 1
    assert _stats(after, "ExpeditionContext") == {"^WORDS_LEARNT": 1}
    # the main game's are written as before
    base = knowledge.learn_from(source, target, "Main", context="base", only=["words"],
                                rules=knowledge.rules_for(target, "base", _Data()))
    assert _stats(_applied(target, base), "BaseContext")["^WORDS_LEARNT"] > 1


def test_the_warning_has_a_line_for_each_kind_ticked():
    assert knowledge.expedition_warning([]) == ""
    words = knowledge.expedition_warning(["words"]).splitlines()
    assert words[0] == knowledge.EXPEDITION_HEAD and len(words) == 3
    assert "45 nanites for every word copied" in words[1]
    assert words[-1] == "- None of this goes back to your main save when the expedition ends."
    tech = knowledge.expedition_warning(["tech", "recipes"])
    assert "tech progression is skipped" in tech and "learn the blueprint" in tech
    assert "Space Anomaly" in tech and "Words" not in tech and "Glyphs" not in tech
    assert "Glyphs: portals work" in knowledge.expedition_warning(["glyphs"])


def test_the_window_warns_as_kinds_are_ticked_and_learn_stays_offered(root):
    win = learning.LearnWindow(root, _App(), [{"tech": 2, "words": 3}], total=1,
                               question="Learn what?", expedition=knowledge.EXPEDITION_HEAD)
    win.update_idletasks()
    try:
        assert win.warning.winfo_manager() == "pack"
        assert str(win.warning.cget("text")) == ""          # nothing ticked yet
        win.vars["words"].set(True)
        win.changed()
        text = str(win.warning.cget("text"))
        assert text.startswith(knowledge.EXPEDITION_HEAD) and "45 nanites" in text
        assert "tech progression" not in text
        assert not win.go.instate(["disabled"])             # a warning, not a refusal
        win.go.invoke()
        assert win.result == {"words"}
    finally:
        if win.winfo_exists():
            win.destroy()


def test_no_warning_into_a_main_game(root):
    win = learning.LearnWindow(root, _App(), [{"tech": 2}], total=1, question="Learn what?")
    try:
        assert win.warning.winfo_manager() == ""
    finally:
        win.destroy()


def test_a_save_on_an_expedition_learns_from_the_saves_page_after_the_warning(
        world, tmp_path, monkeypatch):  # noqa: F811 - the fixture
    """The whole flow: the window is told the save plays an expedition, and the expedition
    learns what the season does not name; its main game learns nothing."""
    from nms_savecraft.gui import actions
    from .test_gui import applied, save
    real = knowledge.rules_for
    monkeypatch.setattr(knowledge, "rules_for", lambda root_, ctx, data, story=False: real(
        root_, ctx, _Data(learnable=LEARNABLE), story=story))
    live = world[0]
    donor = save("S1")
    donor["BaseContext"]["PlayerStateData"].update(KnownTech=["^LASER", "^JET1"],
                                                   KnownProducts=[], KnownRefinerRecipes=[])
    testing.write_steam_save(live, 1, donor, name="S1", saved_at=1_790_000_001)
    playing = save("S2")
    playing["BaseContext"]["PlayerStateData"].update(KnownTech=[], KnownProducts=[],
                                                     KnownRefinerRecipes=[])
    playing["ExpeditionContext"] = json.loads(json.dumps(playing["BaseContext"]))
    playing["ActiveContext"] = "Season"
    playing["CommonStateData"]["SeasonData"] = SEASON
    testing.write_steam_save(live, 2, playing, name="S2", saved_at=1_790_000_002)
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k)) or {"tech"})
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.learn_from(window, by_slot[2])
            (counts, k), = offered
            assert counts == [{"tech": 1}]                  # JET1: the season's milestone item
            assert k["expedition"] == knowledge.EXPEDITION_HEAD
            assert change is not None
            applied(window)
            root_ = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert api.items(api.get(root_, "ExpeditionContext", "PlayerStateData"),
                             "KnownTech") == ["^LASER"]
            assert api.items(api.get(root_, "BaseContext", "PlayerStateData"),
                             "KnownTech") == []
        finally:
            close(window)


# --- the Unlocks page's Learn into an expedition: the same rules ----------------------------

from nms_savecraft import rewards                                       # noqa: E402
from nms_savecraft.edits import EditError                               # noqa: E402

from . import test_unlocks_learn as unlocks                             # noqa: E402
from .test_unlocks_learn import data  # noqa: E402,F401 - the fixture

#: The running season names Launch Thruster for a milestone and forgets the Decoration part.
AWAY_SEASON = {"SeasonId": 48, "Stages": [{"Milestones": [
    {"Mission": "^INSTALL_TECH", "IdToUseInMissionData": "^LAUNCHER"}]}],
    "ForgottenProducts": ["^B_DECOR"]}


def _away_raw():
    from .test_gui import save
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(unlocks._plain_psd())
    raw["ExpeditionContext"] = {"PlayerStateData": unlocks._plain_psd()}
    raw["ActiveContext"] = "Season"
    raw["CommonStateData"]["SeasonData"] = AWAY_SEASON
    return raw


def _away(root, edit):
    text = api.edit_text(json.dumps(root).encode("utf-8"), list(edit.changes))
    return api.get(api.parse_text(text), "ExpeditionContext", "PlayerStateData")


def test_unlocks_on_an_expedition_mark_its_milestone_items_and_hide_its_drops(data):  # noqa: F811
    """GGF 2026-12-25 (in place of P41's hiding them): the running expedition's milestone
    items are listed, marked; what the season drops on every load is not."""
    root = testing.obfuscated(_away_raw())
    assert knowledge.season_ids(root) == {"LAUNCHER", "B_DECOR"}
    season, drops = knowledge.season_milestone_ids(root), knowledge.season_drop_ids(root)
    assert season == {"LAUNCHER"} and drops == {"B_DECOR"}
    rows = unlocks._by(unlocks._rows(data, expedition=True, season=season, drops=drops))
    assert rows["tech", "LAUNCHER"].milestone and ("parts", "B_DECOR") not in rows
    assert not rows["tech", "TREE_T"].milestone and ("parts", "BUILDBED") in rows
    # its main game marks nothing (the season counts only on an expedition)
    every = unlocks._by(unlocks._rows(data, season=season, drops=drops))
    assert not every["tech", "LAUNCHER"].milestone and ("parts", "B_DECOR") in every


def test_learn_into_an_expedition_leaves_the_season_s_ids_out_and_warns_first(data):  # noqa: F811
    root = testing.obfuscated(_away_raw())
    rows = unlocks._by(unlocks._rows(data))
    edit = rewards.learn(root, [rows["tech", "LAUNCHER"], rows["tech", "TREE_T"]], data)
    assert api.items(_away(root, edit), "KnownTech") == ["^JET1", "^STORY_T", "^TREE_T"]
    assert edit.ask.startswith(knowledge.EXPEDITION_HEAD) and edit.ask.endswith("Go ahead?")
    assert "skips its tech progression" in edit.ask and "Words" not in edit.ask
    assert "main-game" not in edit.ask              # it comes from the game data
    with pytest.raises(EditError, match="leaves those out of an expedition"):
        rewards.learn(root, [rows["tech", "LAUNCHER"]], data)
    # ticked through the strongest warning, a milestone item is learned
    edit = rewards.learn(root, [rows["tech", "LAUNCHER"]], data, milestones_ok=True)
    assert "^LAUNCHER" in api.items(_away(root, edit), "KnownTech")


def test_words_learned_into_an_expedition_leave_its_word_counts(data):  # noqa: F811
    root = testing.obfuscated(_away_raw())
    rows = unlocks._by(unlocks._rows(data))
    edit = rewards.learn(root, [rows["words/gek", "TRA_TRADE"]], data)
    after = _away(root, edit)
    assert "^TRA_TRADE" in [api.get(g, "Group") for g in api.items(after, "KnownWordGroups")]
    assert unlocks._stats(after)["^WORDS_LEARNT"] == 2              # as it was
    assert "45 nanites" in edit.ask
    # into its main game: no warning, as before
    base = testing.obfuscated({**_away_raw(), "ActiveContext": "Main"})
    assert not rewards.learn(base, [rows["tech", "LAUNCHER"]], data).ask


def test_learn_all_on_the_unlocks_page_warns_and_learns_into_the_expedition(
        tmp_path, monkeypatch):
    from nms_savecraft import config
    from nms_savecraft.gui import messagebox
    from .test_gui import open_app, pump
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _away_raw(), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(unlocks.data_root(
            tmp_path / "nmsdata"))), folders=[live], cache_dir=tmp_path / "cache",
            history=False, watch=False, vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            page.kinds.selection_set("tech")
            page.update()
            names = [page.tree.set(i, "name") for i in page.tree.get_children()]
            # listed, marked; Learn all leaves it to be chosen on its own
            assert "Tree Thing" in names and "Launch Thruster (expedition milestone)" in names
            page.learn_all_btn.invoke()
            assert pump(window, lambda: window.held.changes and not window._loading)
            assert window.held.changes[-1].learns[1] == ("TREE_T",)
            assert asked and asked[-1].count(knowledge.EXPEDITION_HEAD) == 1
        finally:
            close(window)


# --- regression tests ----------------------------------------------------------------------------

def _two_saves(live, donor_tech, donor_away=False):
    """Slot 1: the donor (on its expedition when ``donor_away``, knowing ``donor_tech`` there);
    slot 2: a save on its expedition that knows nothing, its season :data:`SEASON`."""
    from .test_gui import save
    donor = save("S1")
    donor["BaseContext"]["PlayerStateData"].update(KnownTech=list(donor_tech), KnownProducts=[],
                                                   KnownRefinerRecipes=[])
    if donor_away:
        donor["ExpeditionContext"] = json.loads(json.dumps(donor["BaseContext"]))
        donor["BaseContext"]["PlayerStateData"]["KnownTech"] = []
        donor["ActiveContext"] = "Season"
    testing.write_steam_save(live, 1, donor, name="S1", saved_at=1_790_000_001)
    playing = save("S2")
    playing["BaseContext"]["PlayerStateData"].update(KnownTech=[], KnownProducts=[],
                                                     KnownRefinerRecipes=[])
    playing["ExpeditionContext"] = json.loads(json.dumps(playing["BaseContext"]))
    playing["ActiveContext"] = "Season"
    playing["CommonStateData"]["SeasonData"] = SEASON
    testing.write_steam_save(live, 2, playing, name="S2", saved_at=1_790_000_002)


def _learn_rules(monkeypatch):
    real = knowledge.rules_for
    monkeypatch.setattr(knowledge, "rules_for", lambda root_, ctx, data, story=False: real(
        root_, ctx, _Data(learnable=LEARNABLE), story=story))


def test_from_one_expedition_into_another_there_is_no_warning(world, tmp_path,  # noqa: F811
                                                               monkeypatch):
    """No warning from an expedition into an expedition."""
    from nms_savecraft.gui import actions
    _learn_rules(monkeypatch)
    _two_saves(world[0], ["^LASER"], donor_away=True)
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k)) or None)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.learn_from(window, by_slot[2])
            (counts, k), = offered
            assert counts == [{"tech": 1}] and k["expedition"] == ""
        finally:
            close(window)


def test_when_all_it_lacks_is_the_season_s_own_learn_says_they_are_left_out(
        world, tmp_path, monkeypatch):  # noqa: F811
    """Not "knows everything already": it does not."""
    from nms_savecraft.gui import actions
    _learn_rules(monkeypatch)
    _two_saves(world[0], ["^JET1", "^SCAN1"])                 # a milestone's, a dropped one
    told = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            assert actions.learn_from(window, by_slot[2]) is None and not window.held
        finally:
            close(window)
    assert told == [actions.SEASON_KEPT]


def test_season_kept_tells_the_season_s_own_from_knowing_everything():
    target = _on_expedition()
    assert knowledge.season_kept(_save(tech=["JET1"]), target, context="expedition")
    assert not knowledge.season_kept(_save(tech=["LASER"]), target, context="expedition")
    assert not knowledge.season_kept(_save(tech=["JET1"]), target, context="base")


def test_the_unlocks_page_s_warning_names_no_main_game():
    text = knowledge.expedition_warning(["tech", "words"], from_main=False)
    assert "main-game" not in text and "copied" not in text
    assert "skips its tech progression" in text and "every word learned here" in text


def test_a_milestone_item_is_learned_only_through_the_strongest_warning(tmp_path, monkeypatch):
    """GGF 2026-12-25: bright red, large, and only after 'I understand it may destroy the
    expedition context' is ticked; cancelled, nothing is held."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions, messagebox, milestonewarn
    from .test_gui import open_app, pump
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _away_raw(), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    said = []
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(unlocks.data_root(
            tmp_path / "nmsdata"))), folders=[live], cache_dir=tmp_path / "cache",
            history=False, watch=False, vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            page.update()
            row = next(r for r in page.found if r.id == "LAUNCHER")
            place = page._chosen()
            monkeypatch.setattr(milestonewarn, "asked",
                                lambda app, names: said.append(names) or False)
            assert actions.learn_unlocks(window, place, [row]) is None     # cancelled
            assert said == [["Launch Thruster"]] and not window.held.changes
            monkeypatch.setattr(milestonewarn, "asked", lambda app, names: True)
            assert actions.learn_unlocks(window, place, [row]) is not None
            assert window.held.changes[-1].learns[1] == ("LAUNCHER",)
            assert pump(window, lambda: not window._loading)
        finally:
            close(window)


def test_the_warning_lets_go_only_once_ticked(app):  # noqa: F811
    from nms_savecraft.gui import milestonewarn
    seen = {}

    def look():
        win = next(w for w in app.winfo_children() if hasattr(w, "parts")
                   and "tick" in w.parts)
        go = win.parts["go"]
        seen["before"] = go.instate(["disabled"])
        win.parts["tick"].invoke()
        seen["after"] = go.instate(["disabled"])
        go.invoke()
    app.after(100, look)
    assert milestonewarn.window(app, ["Launch Thruster"]) is True
    assert seen == {"before": True, "after": False}
