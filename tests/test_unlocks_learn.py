"""The Unlocks page's Recipes and Words (nmsdata 1.23.0 ``rules.learnable`` and
``rules.words``):

- Technology, Products, Base parts, Refiner and Cooking recipes: each id the game data says a
  save may learn (``learnable``), named as the game names it (a recipe by what it makes), known
  when the save's list (KnownTech, KnownProducts, KnownRefinerRecipes) holds it; on an
  expedition, never one an expedition mission tests.
- Words, by race: each word group of the race, named by its first word, known when the save's
  KnownWordGroups entry of it has the race's flag; learned with that flag alone, and the
  game's word counts (GLOBAL_STATS) set as the game sets them.

Made-up saves and game data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards
from nms_savecraft.edits import EditError

from .test_gamedata import TABLES
from .test_gui import close, open_app, pump, save


def _rec(kind, lst, learnable=True, reason=None, **more):
    return {"kind": kind, "list": lst, "learnable": learnable, "reason": reason,
            "sources": more.pop("sources", ["tree"]), "missions": [], "season_missions": [],
            "anomaly_tree": more.pop("anomaly_tree", False), "build_menu": None,
            "item_table": None, **more}


LEARNABLE = {
    "JET1": _rec("technology", "KnownTech"),
    "LAUNCHER": _rec("technology", "KnownTech"),
    "TREE_T": _rec("technology", "KnownTech", anomaly_tree=True),   # the Anomaly sells it
    "STORY_T": _rec("technology", "KnownTech", False, "story"),
    "SEASON_T": _rec("technology", "KnownTech", season_missions=["SEASON_MISSION_1"]),
    "CASING": _rec("product", "KnownProducts"),
    "B_DECOR": _rec("product", "KnownProducts"),         # a product of Type BuildingPart
    "BUILDBED": _rec("basepart", "KnownProducts", build_menu=True),
    "REFINERECIPE_14": _rec("refiner", "KnownRefinerRecipes", sources=["refiner"],
                            result="FUEL1", inputs=1),
    "RECIPE_12": _rec("cooking", "KnownRefinerRecipes", sources=["refiner"],
                      result="FOOD_PIE", inputs=2),
    # an in-play unlock (a freighter colour) the Anomaly sells and a mission looks for
    "FREIGHT_RED": _rec("product", "KnownProducts", False, "mission", anomaly_tree=True),
    "_rules": {"basis": "made up"},
}
UNLOCKS = {"FREIGHT_RED": {"list": "KnownProducts", "item_table": "items.product",
                           "unlocks": [{"kind": "colour", "palette": "FREIGHTER", "index": 3}],
                           "sources": [{"type": "tree", "id": "FreighterTech"}],
                           "rewards_page": False}}


def _group(race, index, *texts, learnable=True, stat=None):
    return {"race": race, "race_index": index, "races": [race], "categories": ["MISC"],
            "learnable": learnable, "stat": stat,
            "words": {race: [{"id": t.upper(), "text": t, "frequency": 1} for t in texts]}}


WORDS = {
    "TRA_GEK": _group("Traders", 0, "TRA_GEK", "TRA_GEKS", stat="TWORDS_LEARNT"),
    "TRA_TRADE": _group("Traders", 0, "TRA_TRADE", stat="TWORDS_LEARNT"),
    "EXP_KORVAX": _group("Explorers", 2, "EXP_KORVAX", stat="EWORDS_LEARNT"),
    "ATLAS_SUN": _group("Atlas", 4, "ATLAS_SUN"),
    "BUI_ATLAS": _group("Builders", 8, "BUI_ATLAS", stat="BWORDS_LEARNT"),
    "BUI_MINE": _group("None", 7, "BUI_MINING", learnable=False),
    "_rules": {"basis": "made up"},
}
TEXT = {"TRA_GEK": "gek", "TRA_GEKS": "geks", "TRA_TRADE": "trade", "EXP_KORVAX": "korvax",
        "ATLAS_SUN": "sun", "BUI_ATLAS": "atlas", "BUI_MINING": "mining",
        "LAUNCHER_L": "Launch Thruster", "TREE_T_L": "Tree Thing", "STORY_T_L": "Story Thing", "SEASON_T_L": "Season Thing",
        "B_DECOR_L": "Decoration", "BUILDBED_L": "Bed", "FUEL1_L": "Starship Launch Fuel",
        "FOOD_PIE_L": "Pie", "FREIGHT_RED_L": "Red"}


def _tables() -> dict:
    tables = json.loads(json.dumps(TABLES))
    tech = tables["items.technology"]
    for t in ("LAUNCHER", "TREE_T", "STORY_T", "SEASON_T"):
        tech[t] = {"kind": "technology", "icon": None, "retired": False,
                   "game": {"NameLower": f"{t}_L"}}
    products = tables["items.product"]
    for p, more in (("B_DECOR", {"Type": "BuildingPart"}), ("FUEL1", {}), ("FOOD_PIE", {}),
                    ("FREIGHT_RED", {})):
        products[p] = {"kind": "product", "icon": None, "retired": False,
                       "game": {"NameLower": f"{p}_L", **more}}
    tables["items.basepart"] = {"BUILDBED": {"kind": "basepart", "icon": None, "retired": False,
                                             "game": {"NameLower": "BUILDBED_L",
                                                      "Type": "BuildingPart"}}}
    tables["text.english"].update(TEXT)
    tables["rules.learnable"] = LEARNABLE
    tables["rules.words"] = WORDS
    tables["rules.unlocks"] = UNLOCKS
    return tables


def data_root(root: Path) -> Path:
    for build, release, bases in (("100", "7.12", [4232]), ("200", "7.13", [4233])):
        meta = {}
        for name, records in _tables().items():
            shard = f"tables/{name}/{build}{name.replace('.', '')[:8]}.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                      encoding="utf-8")
            meta[name] = {"key": "id", "count": len(records), "status": "complete", "shards": [shard]}
        (root / "sets" / build).mkdir(parents=True)
        (root / "sets" / build / "set.json").write_text(json.dumps({
            "format": 1, "set": build, "game": {"release": release, "base_versions": bases},
            "tables": meta}), encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")


def _stat(name, n):
    return {"Id": f"^{name}", "Value": {"IntValue": n} if n else {}}


def _plain_psd():
    return {"KnownTech": ["^JET1", "^STORY_T"], "KnownProducts": ["^CASING"],
            "KnownRefinerRecipes": ["^REFINERECIPE_14"], "KnownWords": [],
            "KnownWordGroups": [
                {"Group": "^TRA_GEK", "Races": [True] + [False] * 8},
                {"Group": "^EXP_GONE", "Races": [False, False, True] + [False] * 6}],  # retired
            "Stats": [{"GroupId": "^GLOBAL_STATS",
                       "Stats": [_stat("CARGO_SPECIAL", 3), _stat("WORDS_LEARNT", 2),
                                 _stat("TWORDS_LEARNT", 1), _stat("EWORDS_LEARNT", 1)]},
                      {"GroupId": "^PLANET_STATS", "Stats": [_stat("WORDS_LEARNT", 7)]}]}


def _rows(data, psd=None, **kw):
    return [r for r in rewards.rewards_of(data, None, None,
                                          play_psd=testing.obfuscated(psd or _plain_psd()), **kw)
            if r.kind in rewards.RECIPE_KINDS or r.kind in rewards.WORD_KINDS]


def _by(rows):
    return {(r.kind, r.id): r for r in rows}


# --- the lists ----------------------------------------------------------------------------------

def test_recipes_are_the_learnable_ids_by_kind_named_as_the_game_names_them(data):
    rows = _by(_rows(data))
    # every kind but corvette and legacy parts (none in this data: test_unlocks_groups and
    # test_legacy_parts have them)
    assert {k for k, _i in rows if k in rewards.RECIPE_KINDS} == set(rewards.RECIPE_KINDS) - {
        "corvette", "legacy"}
    assert rows["tech", "JET1"].name == "Jetpack" and rows["tech", "JET1"].unlocked
    assert not rows["tech", "LAUNCHER"].unlocked and rows["tech", "LAUNCHER"].list == "KnownTech"
    assert ("tech", "STORY_T") not in rows              # a story's: never offered
    assert rows["products", "CASING"].unlocked and rows["products", "CASING"].name == "Metal Plating"
    assert ("parts", "B_DECOR") in rows and ("parts", "BUILDBED") in rows   # both base parts
    assert rows["recipes", "REFINERECIPE_14"].name == "Starship Launch Fuel"   # what it makes
    assert rows["recipes", "REFINERECIPE_14"].unlocked
    assert rows["cooking", "RECIPE_12"].name == "Pie" and not rows["cooking", "RECIPE_12"].unlocked
    assert rows["cooking", "RECIPE_12"].list == "KnownRefinerRecipes"
    assert rows["tech", "LAUNCHER"].status == rewards.UNKNOWN


def test_on_an_expedition_what_an_expedition_mission_tests_is_marked(data):
    """GGF 2026-12-25 (in place of hiding it): listed, marked as a milestone item."""
    assert not _by(_rows(data))["tech", "SEASON_T"].milestone
    assert _by(_rows(data, expedition=True))["tech", "SEASON_T"].milestone


def test_words_are_listed_by_race_named_by_their_first_word(data):
    rows = _by(_rows(data))
    gek = rows["words/gek", "TRA_GEK"]
    assert gek.name == "Gek" and gek.unlocked and gek.list == "KnownWordGroups"
    assert not rows["words/gek", "TRA_TRADE"].unlocked
    assert not rows["words/korvax", "EXP_KORVAX"].unlocked
    assert ("words/atlas", "ATLAS_SUN") in rows and ("words/autophage", "BUI_ATLAS") in rows
    assert not any(i in ("BUI_MINE", "EXP_GONE") for _k, i in rows)    # none of no race, none gone
    assert rewards.kind_title("words/vykeen") == "Vy'keen words"


def test_older_game_data_lists_no_recipes_or_words(tmp_path):
    from .test_gamedata import build_root
    old = gamedata.GameData(build_root(tmp_path / "old"), "200")
    assert _rows(old) == []


# --- the write ----------------------------------------------------------------------------------

def _root(psd=None):
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(psd or _plain_psd())
    return testing.obfuscated(raw)


def _after(root, edit):
    text = api.edit_text(json.dumps(root).encode("utf-8"), list(edit.changes))
    return api.get(api.parse_text(text), "BaseContext", "PlayerStateData")


def _stats(psd, group="^GLOBAL_STATS"):
    found = next(g for g in api.items(psd, "Stats") if api.get(g, "GroupId") == group)
    return {api.get(s, "Id"): api.get(s, "Value", "IntValue") or 0 for s in api.items(found, "Stats")}


def test_a_recipe_is_learned_into_its_list(data):
    root = _root()
    rows = _by(_rows(data))
    edit = rewards.learn(root, [rows["tech", "LAUNCHER"], rows["cooking", "RECIPE_12"],
                                rows["parts", "BUILDBED"]], data)
    after = _after(root, edit)
    assert api.items(after, "KnownTech") == ["^JET1", "^STORY_T", "^LAUNCHER"]
    assert api.items(after, "KnownRefinerRecipes") == ["^REFINERECIPE_14", "^RECIPE_12"]
    assert api.items(after, "KnownProducts") == ["^CASING", "^BUILDBED"]


def test_one_the_game_data_does_not_let_a_save_learn_is_refused(data):
    story = rewards.Reward("tech", "STORY_T", "Story Thing", False, None, list="KnownTech")
    with pytest.raises(EditError, match="does not write that one"):
        rewards.learn(_root(), [story], data)


def test_words_are_learned_with_their_race_s_flag_and_the_game_s_counts(data):
    root = _root()
    rows = _by(_rows(data))
    chosen = [rows["words/gek", "TRA_TRADE"], rows["words/korvax", "EXP_KORVAX"],
              rows["words/autophage", "BUI_ATLAS"], rows["words/atlas", "ATLAS_SUN"]]
    edit = rewards.learn(root, chosen, data)
    assert edit.what.startswith("unlock 4 words in this save")
    after = _after(root, edit)
    groups = {api.get(g, "Group"): api.items(g, "Races") for g in api.items(after, "KnownWordGroups")}
    flag = {g: [i for i, on in enumerate(r) if on] for g, r in groups.items()}
    assert flag == {"^TRA_GEK": [0], "^EXP_GONE": [2], "^TRA_TRADE": [0], "^EXP_KORVAX": [2],
                    "^BUI_ATLAS": [8], "^ATLAS_SUN": [4]}
    assert all(len(r) == 9 for r in groups.values())
    stats = _stats(after)
    assert stats["^WORDS_LEARNT"] == 6                  # every entry, the gone one too
    assert stats["^TWORDS_LEARNT"] == 2 and stats["^EWORDS_LEARNT"] == 2
    assert stats["^BWORDS_LEARNT"] == 1                 # missing before: added
    assert "^WWORDS_LEARNT" not in stats or stats["^WWORDS_LEARNT"] == 0
    assert stats["^CARGO_SPECIAL"] == 3                 # the others as they were
    assert _stats(after, "^PLANET_STATS") == {"^WORDS_LEARNT": 7}       # never touched
    assert api.items(after, "KnownWords") == []


def test_a_word_known_to_its_race_is_not_learned_again(data):
    gek = _by(_rows(data))["words/gek", "TRA_GEK"]
    with pytest.raises(EditError, match="knows those already"):
        rewards.learn(_root(), [gek], data)


def test_a_word_group_the_save_has_for_another_race_gets_its_own_race_s_flag(data):
    psd = _plain_psd()
    psd["KnownWordGroups"].append({"Group": "^TRA_TRADE", "Races": [False, True] + [False] * 7})
    root = _root(psd)
    trade = rewards.Reward("words/gek", "TRA_TRADE", "Trade", False, None, list="KnownWordGroups")
    after = _after(root, rewards.learn(root, [trade], data))
    races = next(api.items(g, "Races") for g in api.items(after, "KnownWordGroups")
                 if api.get(g, "Group") == "^TRA_TRADE")
    assert [i for i, on in enumerate(races) if on] == [0, 1]
    assert len(api.items(after, "KnownWordGroups")) == 3        # set on the entry it has


# --- the page -----------------------------------------------------------------------------------

@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(_plain_psd())
    testing.write_steam_save(live, 1, raw, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, data_root(tmp_path / "nmsdata"), tmp_path / "vault"


def test_the_page_lists_recipes_and_words_and_learns_all_of_a_race(world, tmp_path):
    from nms_savecraft import config
    live, data, vault = world
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=vault)
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            kinds = {i: page.kinds.item(i, "values") for i in page.kinds.get_children()}
            assert kinds["group/recipes"][0] == "Recipes (this save)"
            assert kinds["group/words"][0] == "Words (this save)"
            assert kinds["tech"][1] == "1 / 4" and kinds["words/gek"][1] == "1 / 2"
            # the Anomaly's research trees' too (Learn all learns them)
            page.kinds.selection_set("tech")
            page.update()
            names = {page.tree.set(i, "name"): page.tree.set(i, "source")
                     for i in page.tree.get_children()}
            assert names["Tree Thing"] == "The Anomaly"
            page.learn_all_btn.invoke()
            assert pump(window, lambda: window.held.changes and not window._loading)
            assert set(window.held.changes[-1].learns[1]) == {"LAUNCHER", "SEASON_T", "TREE_T"}
            # in-play unlocks all at once, the freighter colours too (they were left out once)
            page.kinds.selection_set("colours")
            page.update()
            assert [page.tree.set(i, "name") for i in page.tree.get_children()] == ["Red"]
            assert page.learn_all_btn.instate(["!disabled"])
            assert page.learn_all_btn.cget("text") == "Unlock all"
            page.learn_all_btn.invoke()
            assert pump(window, lambda: window.held.changes[-1].learns[1] == ("FREIGHT_RED",)
                        and not window._loading)
            page.kinds.selection_set("words/gek")
            page.update()
            assert "this save" in page.where.cget("text")
            page.learn_all_btn.invoke()
            assert pump(window, lambda: window.held.changes and not window._loading)
            assert window.held.changes[-1].learns[1] == ("TRA_TRADE",)
        finally:
            close(window)


# --- word counts and reading the words once ----------------------------------------------------

def test_words_are_learned_in_a_save_that_has_none_of_the_word_counts(data):
    """The counts missing were inserted one after another at the list's end, where only
    the first can go: a save that never learned a word could learn none."""
    psd = _plain_psd()
    psd["Stats"][0]["Stats"] = [_stat("CARGO_SPECIAL", 3)]
    root = _root(psd)
    rows = _by(_rows(data, psd))
    edit = rewards.learn(root, [rows["words/gek", "TRA_TRADE"], rows["words/korvax", "EXP_KORVAX"]],
                         data)
    stats = _stats(_after(root, edit))
    assert stats == {"^CARGO_SPECIAL": 3, "^WORDS_LEARNT": 4, "^TWORDS_LEARNT": 2,
                     "^EWORDS_LEARNT": 2}


def test_the_save_s_words_are_read_once_however_many_are_learned(data, monkeypatch):
    """Each word chosen read every word the save knows again: 928 Gek words over
    2,915 groups took 2.6 s."""
    rows = [r for r in _rows(data) if r.kind in rewards.WORD_KINDS and not r.unlocked]
    calls = []
    real = rewards._word_flags
    monkeypatch.setattr(rewards, "_word_flags", lambda psd: calls.append(1) or real(psd))
    rewards.learn(_root(), rows, data)
    assert len(rows) >= 3 and len(calls) == 1


def test_a_recipe_says_its_own_name_and_its_ingredients(tmp_path):
    """Recipes named by what they make alone read alike (26 refiner rows "Sodium Nitrate"):
    the recipe's own name follows, and From lists its ingredients, which no two recipes of a
    kind share (nmsdata 1.23.1)."""
    LEARNABLE["REFINERECIPE_15"] = _rec(
        "refiner", "KnownRefinerRecipes", sources=["refiner"], result="FUEL1", inputs=2,
        name="R_NAME_FUEL", operation="R_OP_FUEL", result_amount=1,
        ingredients=[{"id": "OXYGEN", "amount": 2}, {"id": "CASING", "amount": 1}])
    TEXT["R_NAME_FUEL"] = "Refine Fuel"
    try:
        data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
        rows = _by(_rows(data))
    finally:
        del LEARNABLE["REFINERECIPE_15"], TEXT["R_NAME_FUEL"]
    recipe = rows["recipes", "REFINERECIPE_15"]
    assert recipe.name == "Starship Launch Fuel (Refine Fuel)"
    assert recipe.source == "2 Oxygen + 1 Metal Plating"
    assert rows["recipes", "REFINERECIPE_14"].name == "Starship Launch Fuel"   # older data
