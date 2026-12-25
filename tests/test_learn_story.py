"""Learn from another save leaves the story alone (it had upset a beta
tester's Artemis quest line). With the game data it teaches only what
Learn all would: a story id (an Atlas seed, the hyperdrive upgrade Artemis hands out, ...) only
behind "story items too", and then only once every mission that looks for it is finished in that
save; while the Artemis word step is open, one Gek, one Vy'keen and one Korvax word stay unknown.
Refiner recipes and portal glyphs are learned as before."""
from __future__ import annotations

import json

from nms_save_vault.core import api, testing

from nms_savecraft import knowledge

KEPT = 0x7FFFFFFF


class _Data:
    """A game data stand-in: rules.learnable, rules.words and the missions' finished stages."""
    mission_version = 42

    def __init__(self, learnable=None, words=None):
        self.tables = {
            "rules.learnable": learnable if learnable is not None else LEARNABLE,
            "rules.words": words if words is not None else {},
            "missions": {"ATLAS1": {"finished": 12}, "AP_SEEDCHECK": {"finished": 5},
                         "ACT2_STEP4": {"finished": 9}, "ACT1_STEP6": {"finished": 36}}}

    def table(self, name):
        return self.tables.get(name, {})

    def missions_alike(self, version):
        """7.15's numbering (41) left every mission here as 7.16's (42)."""
        return frozenset(self.tables["missions"]) if version == 41 else frozenset()

    def item(self, raw, kind=None):
        return None

    def text(self, key):
        return key


def _rec(learnable, reason=None, missions=(), season=(), kind="product", lst="KnownProducts"):
    return {"learnable": learnable, "reason": reason, "missions": list(missions),
            "season_missions": list(season), "kind": kind, "list": lst, "anomaly_tree": False}


LEARNABLE = {
    "CASING": _rec(True),
    "JET1": _rec(True, kind="technology", lst="KnownTech"),
    "ATLAS_SEED_1": _rec(False, "mission", ["AP_SEEDCHECK", "ATLAS1"]),
    "HDRIVEBOOST1": _rec(False, "mission", ["ACT2_STEP4"], kind="technology", lst="KnownTech"),
    "ATLASSUIT": _rec(False, "story", kind="technology", lst="KnownTech"),
    "SHOP_THING": _rec(False, "shop"),
    "EXPED_PART": _rec(True, season=["BUILD_BASE"]),
}


def _save(tech=(), products=(), refiner=(), runes=0, words=(), progress=(), version=42,
          context="BaseContext"):
    race = lambda *on: [i in on for i in range(9)]          # noqa: E731
    psd = {"KnownTech": [f"^{t}" for t in tech], "KnownProducts": [f"^{p}" for p in products],
           "KnownRefinerRecipes": [f"^{r}" for r in refiner], "KnownPortalRunes": runes,
           "KnownWordGroups": [{"Group": f"^{w}", "Races": race(*on)} for w, on in words],
           "MissionVersion": version,
           "MissionProgress": [{"Mission": f"^{m}", "Progress": p, "Seed": 0}
                               for m, p in progress]}
    root = {"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": psd}}
    if context == "ExpeditionContext":
        root["ExpeditionContext"] = {"PlayerStateData": json.loads(json.dumps(psd))}
    return testing.obfuscated(root)


def _applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def _known(root, name, context="BaseContext"):
    return [v.lstrip("^") for v in api.items(api.get(root, context, "PlayerStateData"), name)]


def _words(root):
    psd = api.get(root, "BaseContext", "PlayerStateData")
    return {api.get(g, "Group").lstrip("^"): [i for i, r in enumerate(api.items(g, "Races")) if r]
            for g in api.items(psd, "KnownWordGroups")}


DONOR = dict(tech=["JET1", "HDRIVEBOOST1", "ATLASSUIT"],
             products=["CASING", "ATLAS_SEED_1", "SHOP_THING", "NOT_IN_THE_DATA"],
             refiner=["R_ANY"])


def test_with_the_game_data_it_learns_only_what_learn_all_would():
    """The tester's save: every id the other save knew came over, the Atlas seeds and the
    hyperdrive upgrade Artemis hands out among them; now none of those, nor what was only held
    or bought, but the recipes still."""
    source, target = _save(**DONOR), _save()
    rules = knowledge.rules_for(target, "base", _Data())
    after = _applied(target, knowledge.learn_from(source, target, "Main", rules=rules))
    assert _known(after, "KnownTech") == ["JET1"]
    assert _known(after, "KnownProducts") == ["CASING"]
    assert _known(after, "KnownRefinerRecipes") == ["R_ANY"]


def test_without_game_data_it_learns_as_before():
    source, target = _save(**DONOR), _save()
    assert knowledge.rules_for(target, "base", None) is None
    after = _applied(target, knowledge.learn_from(source, target, "Main", rules=None))
    assert "ATLAS_SEED_1" in _known(after, "KnownProducts")


def test_story_items_too_come_only_once_their_missions_are_finished():
    """ATLAS_SEED_1: the Atlas Path's first steps finished (one kept, one at its last stage);
    HDRIVEBOOST1: its Artemis step still running, so it stays; a story reward with no mission
    comes with the switch."""
    source = _save(**DONOR)
    target = _save(progress=[("ATLAS1", KEPT), ("AP_SEEDCHECK", 5), ("ACT2_STEP4", 3)])
    rules = knowledge.rules_for(target, "base", _Data(), story=True)
    after = _applied(target, knowledge.learn_from(source, target, "Main", rules=rules))
    assert _known(after, "KnownTech") == ["JET1", "ATLASSUIT"]
    assert _known(after, "KnownProducts") == ["CASING", "ATLAS_SEED_1"]
    off = knowledge.rules_for(target, "base", _Data())          # the switch off: none of them
    assert knowledge.news(source, target, rules=off) == {"tech": 1, "products": 1, "recipes": 1}


def test_a_save_that_numbers_its_missions_otherwise_counts_only_the_kept_ones():
    target = _save(progress=[("ATLAS1", KEPT), ("AP_SEEDCHECK", 5)], version=30)
    assert knowledge.finished_missions(target, "base", _Data()) == {"ATLAS1"}
    rules = knowledge.rules_for(target, "base", _Data(), story=True)
    assert not rules.takes("^ATLAS_SEED_1")
    # 7.15's numbering (41) is 7.16's (42) but for withheld missions
    alike = _save(progress=[("ATLAS1", KEPT), ("AP_SEEDCHECK", 5)], version=41)
    assert knowledge.finished_missions(alike, "base", _Data()) == {"ATLAS1", "AP_SEEDCHECK"}


def test_a_mission_whose_stages_are_withheld_never_counts_as_finished():
    data = _Data()
    data.tables["missions"]["AP_SEEDCHECK"] = {"finished": 5, "stage_numbers": "withheld"}
    target = _save(progress=[("AP_SEEDCHECK", 9)])
    assert knowledge.finished_missions(target, "base", data) == frozenset()


def test_the_missions_read_are_the_learning_context_s():
    """The main game finished the Atlas Path's first step, the expedition did not."""
    base = {"KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [],
            "MissionVersion": 42, "MissionProgress": [{"Mission": "^ATLAS1", "Progress": KEPT}]}
    trip = {**base, "MissionProgress": []}
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": base},
                               "ExpeditionContext": {"PlayerStateData": trip}})
    assert knowledge.finished_missions(root, "base", _Data()) == {"ATLAS1"}
    assert knowledge.finished_missions(root, "expedition", _Data()) == frozenset()


def test_a_legacy_base_part_is_taught_as_learn_all_teaches_it():
    learnable = {**LEARNABLE, "OLD_WALL": {**_rec(False, "retired", kind="basepart"),
                                           "groups": [{"id": "BASIC_LEGACY"}]}}
    rules = knowledge.rules_for(_save(), "base", _Data(learnable=learnable))
    assert rules.takes("^OLD_WALL") and not rules.takes("^SHOP_THING")


def test_an_expedition_learns_nothing_an_expedition_mission_looks_for():
    source = _save(products=["CASING", "EXPED_PART"], context="ExpeditionContext")
    target = _save(context="ExpeditionContext")
    rules = knowledge.rules_for(target, "expedition", _Data())
    found = knowledge.missing(source, target, context="expedition",
                              source_context="expedition", rules=rules)
    assert found == {"KnownProducts": ["^CASING"]}
    base = knowledge.rules_for(target, "base", _Data())
    assert knowledge.missing(source, target, rules=base) == {
        "KnownProducts": ["^CASING", "^EXPED_PART"]}


WORDS = {"G1": {"learnable": True, "race": "Traders"}, "G2": {"learnable": True, "race": "Traders"},
         "W1": {"learnable": True, "race": "Warriors"},
         "E1": {"learnable": True, "race": "Explorers"}, "E2": {"learnable": True, "race": "Explorers"},
         "A1": {"learnable": True, "race": "Atlas"}}
ALL_WORDS = [("G1", (0,)), ("G2", (0,)), ("W1", (1,)), ("E1", (2,)), ("E2", (2,)), ("A1", (4,))]


def test_while_the_word_step_is_open_no_gek_vykeen_or_korvax_word_is_taught():
    """ACT1_STEP6 waits, up to four times, for a word of those races learned in play: a save that
    knew them all would wait for good. Atlas words still come."""
    source, target = _save(words=ALL_WORDS), _save(words=[("G1", (0,))])
    rules = knowledge.rules_for(target, "base", _Data(words=WORDS))
    assert rules.words_open
    edit = knowledge.learn_from(source, target, "Main", rules=rules, only=["words"])
    assert "1 word" in edit.ask
    assert _words(_applied(target, edit)) == {"G1": [0], "A1": [4]}
    assert knowledge.news(source, target, rules=rules) == {"words": 1}


def test_once_the_word_step_is_finished_every_word_is_learned():
    source = _save(words=ALL_WORDS)
    target = _save(words=[("G1", (0,))], progress=[("ACT1_STEP6", KEPT)])
    rules = knowledge.rules_for(target, "base", _Data(words=WORDS))
    assert not rules.words_open
    edit = knowledge.learn_from(source, target, "Main", rules=rules, only=["words"])
    assert "5 words" in edit.ask


def test_a_group_keeps_its_other_races_and_the_word_counts_follow_what_is_written():
    """A group of both a story race and Atlas: its Atlas word comes, its Gek one stays; the
    save's word counts are those of the entries written."""
    def stat(name, n):
        return {"Id": f"^{name}", "Value": {"IntValue": n} if n else {}}
    source = _save(words=[("G2", (0, 4)), ("W1", (1,))])
    target = testing.obfuscated({"CommonStateData": {"SaveName": "T"}, "BaseContext": {
        "PlayerStateData": {"KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [],
                            "KnownWordGroups": [{"Group": "^G1", "Races": [i == 0 for i in range(9)]}],
                            "MissionProgress": [], "MissionVersion": 42,
                            "Stats": [{"GroupId": "^GLOBAL_STATS", "Stats": [
                                stat("WORDS_LEARNT", 1), stat("TWORDS_LEARNT", 1)]}]}}})
    rules = knowledge.rules_for(target, "base", _Data())
    after = _applied(target, knowledge.learn_from(source, target, "Main", rules=rules,
                                                  only=["words"]))
    assert _words(after) == {"G1": [0], "G2": [4]}
    psd = api.get(after, "BaseContext", "PlayerStateData")
    stats = next(g for g in api.items(psd, "Stats") if api.get(g, "GroupId") == "^GLOBAL_STATS")
    counts = {api.get(x, "Id"): api.get(x, "Value", "IntValue") or 0
              for x in api.items(stats, "Stats")}
    assert counts["^WORDS_LEARNT"] == 2 and counts["^TWORDS_LEARNT"] == 1


def test_all_the_other_saves_learn_by_the_same_rules():
    others = [(_save(tech=["JET1", "HDRIVEBOOST1"]), "base"),
              (_save(products=["CASING", "ATLAS_SEED_1", "ATLASSUIT"], words=ALL_WORDS), "base")]
    target = _save()
    rules = knowledge.rules_for(target, "base", _Data(words=WORDS))
    counts = knowledge.news_all(others, target, rules=rules)
    assert counts == {"tech": 1, "products": 1, "words": 1}
    story = knowledge.rules_for(target, "base", _Data(words=WORDS), story=True)
    # one merge, counted both ways: the same as each counted on its own
    assert knowledge.news_all_both(others, target, rules, story) == (
        counts, knowledge.news_all(others, target, rules=story))
    after = _applied(target, knowledge.learn_from_all(others, target, rules=rules))
    assert _known(after, "KnownTech") == ["JET1"] and _known(after, "KnownProducts") == ["CASING"]
    assert _words(after) == {"A1": [4]}


# --- the window and the Saves page flow ------------------------------------------------------

from nms_savecraft.gui import learning                              # noqa: E402

from .test_learn_window import _App, _app, _saves, root             # noqa: E402,F401
from .test_gui import close, world                                  # noqa: E402,F401


def _learn_window(root, counts, story_counts):
    win = learning.LearnWindow(root, _App(), counts, total=1, question="Learn what?",
                               story_counts=story_counts)
    win.update_idletasks()
    return win


def test_the_window_offers_story_items_off_and_counts_them_when_ticked(root):
    win = _learn_window(root, [{"tech": 1}], [{"tech": 3, "products": 2}])
    assert win.story_box is not None and not win.story.get()
    assert str(win.boxes["tech"].cget("text")) == "Technologies: 1 new"
    assert win.boxes["products"].instate(["disabled"])
    win.story.set(True)
    win._recount()
    assert str(win.boxes["tech"].cget("text")) == "Technologies: 3 new"
    assert not win.boxes["products"].instate(["disabled"])
    win.vars["tech"].set(True)
    win.changed()
    win.go.invoke()
    assert win.result == {"tech", learning.STORY}


def test_no_story_tick_when_it_would_teach_nothing_more(root):
    same = _learn_window(root, [{"tech": 1}], [{"tech": 1}])
    none = _learn_window(root, [{"tech": 1}], None)
    try:
        assert same.story_box is None and none.story_box is None
    finally:
        same.destroy()
        none.destroy()


def test_a_save_learns_by_the_story_rules_from_the_saves_page(world, tmp_path, monkeypatch):
    """The whole flow: the window is offered what Learn all would teach, and the story items
    as a tick of their own; ticked, a story reward with no mission comes too, the hyperdrive
    upgrade of an Artemis step still running does not."""
    from nms_savecraft.gui import actions
    real = knowledge.rules_for
    given = []

    def rules_for(root_, ctx, data, story=False):
        given.append(data)                  # the window's own game data, every time
        return real(root_, ctx, _Data(), story=story)
    monkeypatch.setattr(knowledge, "rules_for", rules_for)
    _saves(world[0], {1: ["^JET1", "^HDRIVEBOOST1", "^ATLASSUIT"], 2: []})
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k.get("story_counts"))) or {"tech", learning.STORY})
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            shown = window.snapshot.data                    # the game data of the read shown
            change = actions.learn_from(window, by_slot[2])
            assert given and all(d is shown for d in given)
            assert offered == [([{"tech": 1}], [{"tech": 2}])]
            assert change is not None
            from .test_gui import applied
            applied(window)
            psd = api.get(api.read_member(api.scan_save_dir(world[0]).slots[2].newest).root,
                          "BaseContext", "PlayerStateData")
            assert api.items(psd, "KnownTech") == ["^JET1", "^ATLASSUIT"]
        finally:
            close(window)


def _story_data(monkeypatch):
    real = knowledge.rules_for
    monkeypatch.setattr(knowledge, "rules_for", lambda root_, ctx, data, story=False: real(
        root_, ctx, _Data(), story=story))


def test_when_all_it_lacks_is_kept_for_its_story_the_window_says_so(world, tmp_path, monkeypatch):
    """Not "knows everything already": it does not; Savecraft keeps those back."""
    from nms_savecraft.gui import actions
    _story_data(monkeypatch)
    _saves(world[0], {1: ["^HDRIVEBOOST1"], 2: []})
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
    assert told == [actions.KEPT_FOR_STORY]


def test_several_saves_learn_the_story_items_ticked_each_by_its_own_missions(
        world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    _story_data(monkeypatch)
    _saves(world[0], {1: ["^JET1", "^ATLASSUIT"], 2: [], 3: ["^JET1"]})
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k.get("story_counts"))) or {"tech", learning.STORY})
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.learn_from(window, [by_slot[2], by_slot[3]])
            # slot 3 knows JET1: only the story item is new to it
            assert offered == [([{"tech": 1}, {}], [{"tech": 2}, {"tech": 1}])]
            from .test_gui import applied
            applied(window)
            slots = api.scan_save_dir(world[0]).slots

            def tech(n):
                psd = api.get(api.read_member(slots[n].newest).root, "BaseContext",
                              "PlayerStateData")
                return api.items(psd, "KnownTech")
            assert tech(2) == ["^JET1", "^ATLASSUIT"] and tech(3) == ["^JET1", "^ATLASSUIT"]
        finally:
            close(window)
