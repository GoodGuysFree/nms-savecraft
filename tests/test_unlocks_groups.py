"""The Unlocks page's recipes grouped:

- technology grouped by target (all Minotaur tech together, all spaceship tech, all suit
  tech), and products and base parts sub-grouped too: a Group column,
  sortable: a technology's target (its game Category), a product's and a base part's subtitle
  (what the game shows under its name), a recipe's by what it makes.
- corvette modules apart from other base parts, a sub-kind of their own in the list on the
  left: Corvette parts (a CorvettePartCategory), grouped
  by that category.
- a corvette part's rotations shown as one item, unlocked or learned in one step: one row per corvette part name, learning every one of its ids.

Made-up saves and game data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards

from . import test_unlocks_learn as base
from .test_gui import close, open_app, pump, save

HULLS = ("B_HULL_A", "B_HULL_B", "B_HULL_C")      # one part, three rotations


def _tables() -> dict:
    tables = base._tables()
    tables["items.technology"]["JET1"]["game"]["Category"] = "Suit"
    tables["items.technology"]["LAUNCHER"]["game"]["Category"] = "AllShipsExceptAlien"
    tables["items.technology"]["TREE_T"]["game"]["Category"] = "Mech"
    tables["items.product"]["CASING"]["game"]["Subtitle"] = "SUB_ALLOY"
    tables["items.product"]["FUEL1"]["game"]["Subtitle"] = "SUB_FUEL"
    tables["items.basepart"]["BUILDBED"]["game"].update(Subtitle="SUB_DECOR",
                                                       CorvettePartCategory="None")
    for h in HULLS:
        tables["items.basepart"][h] = {"kind": "basepart", "icon": None, "retired": False,
                                       "game": {"NameLower": "HULL_L", "Type": "BuildingPart",
                                                "CorvettePartCategory": "Hull",
                                                "Subtitle": "SUB_PLATING"}}
        tables["rules.learnable"][h] = base._rec("basepart", "KnownProducts", build_menu=False)
    tables["text.english"].update(SUB_ALLOY="Alloy Metal", SUB_FUEL="Starship Fuel",
                                  SUB_DECOR="Decoration", SUB_PLATING="Corvette External Plating",
                                  HULL_L="Hull Plate")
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


def _psd():
    psd = base._plain_psd()
    psd["KnownProducts"] = ["^CASING", "^B_HULL_A"]           # one rotation known
    return psd


def _rows(data):
    return {(r.kind, r.id): r for r in rewards.rewards_of(
        data, None, None, play_psd=testing.obfuscated(_psd()))}


def test_technology_is_grouped_by_what_it_fits(data):
    rows = _rows(data)
    assert rows["tech", "JET1"].group == "Exosuit"
    assert rows["tech", "LAUNCHER"].group == "Starship"
    assert rows["tech", "TREE_T"].group == "Minotaur"


def test_products_base_parts_and_recipes_are_grouped_by_the_game_s_subtitle(data):
    rows = _rows(data)
    assert rows["products", "CASING"].group == "Alloy Metal"
    assert rows["parts", "BUILDBED"].group == "Decoration"
    assert rows["recipes", "REFINERECIPE_14"].group == "Starship Fuel"     # what it makes


def test_corvette_parts_are_their_own_kind_one_row_for_all_their_rotations(data):
    rows = _rows(data)
    assert rewards.kind_title("corvette") == "Corvette parts"
    hulls = [r for (k, _i), r in rows.items() if k == "corvette"]
    assert len(hulls) == 1 and not any(k == "parts" and i in HULLS for k, i in rows)
    hull = hulls[0]
    assert hull.name == "Hull Plate" and hull.group == "Hull"
    assert not hull.unlocked                          # two of its rotations are not known
    root = base._root(_psd())
    after = base._after(root, rewards.learn(root, [hull], data))
    assert api.items(after, "KnownProducts") == ["^CASING", "^B_HULL_A", "^B_HULL_B", "^B_HULL_C"]
    known = {(r.kind, r.id): r for r in rewards.rewards_of(data, None, None, play_psd=after)}
    assert [r.unlocked for (k, _i), r in known.items() if k == "corvette"] == [True]


def test_the_page_lists_corvette_parts_on_the_left_and_a_group_column(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(_psd())
    testing.write_steam_save(live, 1, raw, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    root = data_root(tmp_path / "nmsdata")
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            kinds = list(page.kinds.get_children())
            assert kinds.index("parts") < kinds.index("corvette") < kinds.index("recipes")
            assert page.kinds.item("corvette", "values") == ("    Corvette parts", "0 / 1")
            assert page.tree.heading("group", "text") == "Group"
            page.kinds.selection_set("tech")
            page.update()
            groups = {page.tree.set(i, "name"): page.tree.set(i, "group")
                      for i in page.tree.get_children()}
            assert groups["Jetpack"] == "Exosuit"
        finally:
            close(window)


# --- expedition rewards ----------------------------------------------------------------------------

def test_expedition_rewards_say_their_expedition_and_their_type(tmp_path):
    """Expedition rewards sort by the expedition they came from and group by type (the Aeron
    parts are all Corvette modules, from the Breach expedition): From names the expedition ("39: Breach"), Group the
    type (a corvette part is a Corvette module; else what the game shows under its name)."""
    tables = _tables()
    tables["rewards.season"] = {
        "B_HULL_A": {"expeditions": [{"expedition": 20, "name_id": "S39", "season_number": 39}],
                     "game": {"ID": "B_HULL_A"}, "item_table": "items.basepart"},
        "CASING": {"expeditions": [{"expedition": 2, "name_id": "S2", "season_number": 2},
                                   {"expedition": 5, "name_id": "S10", "season_number": 10}],
                   "game": {"ID": "CASING"}, "item_table": "items.product"}}
    tables["text.english"].update(S39="Breach", S2="Beachhead", S10="The Blighted")
    data = gamedata.GameData(_write(tmp_path / "nmsdata", tables), "200")
    rows = {r.id: r for r in rewards.rewards_of(data, None, None) if r.kind == "season"}
    # the expedition's own number ("Our Journey Continues" is expedition 23, season 47)
    assert rows["B_HULL_A"].source == "20: Breach" and rows["B_HULL_A"].group == "Corvette module"
    assert rows["CASING"].source == "2: Beachhead, 5: The Blighted"
    assert rows["CASING"].group == "Alloy Metal"


def test_a_number_before_a_colon_sorts_as_a_number():
    """So expedition 2 comes before expedition 10, as the game numbers them."""
    from nms_savecraft.gui.widgets import Sorter
    assert Sorter._key("2: Beachhead") < Sorter._key("10: The Blighted") < Sorter._key("39: Breach")


def _write(root: Path, tables: dict) -> Path:
    for build, release, bases in (("100", "7.12", [4232]), ("200", "7.13", [4233])):
        meta = {}
        for name, records in tables.items():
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


# --- rotations, forbidden ids and the tab order ----------------------------------------------------

def test_a_part_s_rotations_are_one_row_whatever_category_each_names(tmp_path):
    """Rotations were merged by name and category; the Thunderbird-Class Landing Bay's
    two ids name "Access" and "Hab, Access", so it was two rows of one name."""
    tables = _tables()
    tables["items.basepart"]["B_HULL_C"]["game"]["CorvettePartCategory"] = "Hull, Wing"
    data = gamedata.GameData(_write(tmp_path / "nmsdata", tables), "200")
    hulls = [r for r in rewards.rewards_of(data, None, None) if r.kind == "corvette"]
    assert len(hulls) == 1 and {hulls[0].id, *hulls[0].more} == set(HULLS)


def test_a_row_s_other_ids_are_checked_as_its_own(data):
    """learn() checked only a row's first id against what the game data forbids."""
    from nms_savecraft.edits import EditError
    bad = rewards.Reward("corvette", "B_HULL_A", "Hull Plate", False, None, list="KnownProducts",
                         more=("STORY_T",))                     # not learnable (a story's)
    with pytest.raises(EditError, match="does not write that one"):
        rewards.learn(base._root(_psd()), [bad], data)


def test_clear_sort_comes_after_the_page_s_buttons_in_the_tab_order(tmp_path):
    """Clear sort was made before the buttons, so Tab reached it first."""
    from tkinter import ttk

    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        window = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "c",
                          history=False, watch=False, vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            page = window.show("saves")
            todo, found = [page], []
            while todo:
                w = todo.pop()
                todo.extend(w.winfo_children())
                if isinstance(w, ttk.Button) and str(w.cget("text")) == "Clear sort":
                    found.append(w)
            (clear,) = found
            names = []

            def walk(w):
                names.append(w)
                for c in w.winfo_children():
                    walk(c)
            walk(page)
            assert names.index(page.pilot_btn) < names.index(clear)
        finally:
            close(window)
