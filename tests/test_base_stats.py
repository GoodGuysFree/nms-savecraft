"""A ship's and a multi-tool's base stats on its asset card (need 35): the save's
``BaseStatValues``, named as the game names them, in the game's order; the living ship's and the
Sentinel ship's markers are not stats. Made-up saves."""
from __future__ import annotations

import time

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config, present, saveindex

from .test_gui import SHIP, build_root, close, inventory, open_app, slot


def _stats(*pairs):
    return [{"BaseStatID": f"^{sid}", "Value": value} for sid, value in pairs]


SHIP_STATS = (("SHIP_DAMAGE", 47.26), ("SHIP_SHIELD", 63.0), ("ALIEN_SHIP", 1.0),
              ("SHIP_HYPERDRIVE", 112.5), ("SHIP_AGILE", 18.0))
TOOL_STATS = (("WEAPON_DAMAGE", 12.5), ("WEAPON_MINING", 30.0), ("WEAPON_SCAN", 8.76))


def _root():
    ship_inv = dict(inventory(slot("OXYGEN", 900, 2)), BaseStatValues=_stats(*SHIP_STATS),
                    Class={"InventoryClass": "S"})
    tool = dict(inventory(slot("OXYGEN", 1, 0)), BaseStatValues=_stats(*TOOL_STATS),
                Class={"InventoryClass": "A"})
    return {"CommonStateData": {"SaveName": "Stats"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0)),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": ship_inv,
                           "Inventory_TechOnly": dict(inventory(),
                                                      BaseStatValues=_stats(("SHIP_DAMAGE", 1.0)))}],
        "Multitools": [{"Name": "Zap", "Resource": {"Filename": "MODELS/WEAPON.SCENE.MBIN",
                                                    "Seed": [True, "0x7"]},
                        "Seed": [True, "0x7"], "Store": tool}],
    }}}


def _asset(facts, kind):
    return next(a for a, _s in facts.assets if a.kind == kind and a.index is not None)


def test_the_index_keeps_each_ship_s_and_multi_tool_s_stats():
    root = testing.obfuscated(_root())
    facts = saveindex.root_facts(root)
    ship = _asset(facts, "ship")
    assert facts.stats[saveindex.name_key(ship)] == [list(p) for p in SHIP_STATS]  # its Inventory's
    tool = _asset(facts, "multitool")
    assert facts.stats[saveindex.name_key(tool)] == [list(p) for p in TOOL_STATS]


def test_the_card_names_the_stats_in_the_game_s_order_without_the_markers():
    rows = present.stat_rows("ship", [list(p) for p in SHIP_STATS])
    assert rows == [("Base damage", "47.3"), ("Base shield", "63.0"),
                    ("Base hyperdrive", "112.5"), ("Base maneuverability", "18.0")]
    assert present.stat_rows("multitool", [list(p) for p in TOOL_STATS]) == [
        ("Base damage", "12.5"), ("Base mining", "30.0"), ("Base scanning", "8.8")]
    assert present.stat_rows("ship", None) == [] and present.stat_rows("ship", []) == []
    assert present.stat_rows("freighter", [["SHIP_DAMAGE", 1.0]]) == []      # not a ship's card
    # one the game adds later: its id, readable, so nothing is hidden
    assert present.stat_rows("ship", [["SHIP_NEWTHING", 2.0]]) == [("Base newthing", "2.0")]


def test_the_cache_keeps_the_stats_and_one_without_them_is_read_again(tmp_path):
    import json
    where = tmp_path / "st_76561198000000001"
    testing.write_steam_save(where, 1, _root(), name="Stats")
    data = (where / "save.hg").read_bytes()
    cache = tmp_path / "cache"
    facts = saveindex.facts_of(data, cache_dir=cache)
    cached = saveindex.facts_of(data, cache_dir=cache)
    assert cached.stats == facts.stats and cached.stats
    (path,) = cache.glob("*.json")
    held = json.loads(path.read_text(encoding="utf-8"))
    held["stats_v"] = 0                             # an older build's: not trusted
    path.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(path).stats is None
    assert saveindex.facts_of(data, cache_dir=cache).stats == facts.stats
    held["stats_v"] = saveindex.STATS_VERSION
    held["stats"] = {"base|ship|0": [["SHIP_DAMAGE", "lots"]]}    # damaged: read again
    path.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(path) is None


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root(), name="Stats", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with testing.game_closed():
        win = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                       history=False, watch=False)
        win.withdraw()
        deadline = time.time() + 30
        while win.snapshot is None and time.time() < deadline:
            win.update()
            time.sleep(0.02)
        try:
            yield win
        finally:
            close(win)


def _card_texts(widget):
    out, todo = [], [widget]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        try:
            out.append(str(w.cget("text")))
        except Exception:
            pass
    return out


def test_a_ship_s_card_shows_its_base_stats(window):
    page = window.show("assets")
    ship = next(c for c in window.snapshot.index.copies if c.asset.kind == "ship")
    page.show_copy(ship)
    window.update()
    texts = " | ".join(_card_texts(page.detail))
    assert "Base damage" in texts and "47.3" in texts and "Base maneuverability" in texts
    assert "Alien" not in texts


# --- the range of each stat for the ship's type and class (need 36; overnight 2026-11-29,
# item 50: beside its base stat on the card) ------------------------------------------------

def _range_data():
    from types import SimpleNamespace
    tables = {
        "rules.inventory": {"ShipBaseStatsData": {"game": {"Fighter": {"BaseStatsPerClass": {
            "S": {"BaseStats": [
                {"BaseStatID": "SHIP_DAMAGE", "Min": 50.0, "Max": 75.0},
                {"BaseStatID": "SHIP_SHIELD", "Min": 15.0, "Max": 38.0},
                {"BaseStatID": "SHIP_HYPERDRIVE", "Min": 75.0, "Max": 95.0},
                {"BaseStatID": "ALIEN_SHIP", "Min": 1.0, "Max": 1.0},
                {"BaseStatID": "SHIP_AGILE", "Min": 10.0, "Max": 15.0}]}}}}}},
        "assets.ships": {SHIP: {"ship_class": "Fighter"}},
    }
    return SimpleNamespace(table=lambda name: tables.get(name, {}))


def test_a_ship_s_stat_ranges_come_from_its_type_and_class():
    from nms_savecraft import upgrades
    ranges = upgrades.stat_ranges(_range_data(), "ship", SHIP, "S")
    assert ranges["SHIP_DAMAGE"] == (50.0, 75.0) and ranges["SHIP_AGILE"] == (10.0, 15.0)
    assert upgrades.stat_ranges(_range_data(), "ship", SHIP, "C") == {}     # no such class here
    assert upgrades.stat_ranges(_range_data(), "ship", "OTHER.MBIN", "S") == {}
    assert upgrades.stat_ranges(_range_data(), "multitool", SHIP, "S") == {}  # type not saved
    assert upgrades.stat_ranges(None, "ship", SHIP, "S") == {}


def test_the_range_is_a_tip_not_beside_the_stat():
    """The range only on hover; the row has the value alone."""
    stats = [list(p) for p in SHIP_STATS]
    ranges = {"SHIP_DAMAGE": (50.0, 75.0), "SHIP_AGILE": (10.0, 15.0)}
    rows = present.stat_rows("ship", stats)
    assert rows[0] == ("Base damage", "47.3") and rows[3] == ("Base maneuverability", "18.0")
    tips = present.stat_tips("ship", stats, ranges, "S")
    assert tips == {"Base damage": "S class: 50 to 75", "Base maneuverability": "S class: 10 to 15"}
    assert "Base shield" not in tips                                       # no range known
    assert present.stat_tips("ship", stats, ranges, None) == {}            # no class: none
    assert present.stat_tips("ship", stats, {}, "S") == {}


def test_a_ship_s_card_shows_the_ranges_of_its_class(window, monkeypatch):
    from nms_savecraft import upgrades
    monkeypatch.setattr(upgrades, "stat_ranges", lambda data, kind, model, cls, *_a: {
        "SHIP_DAMAGE": (40.0, 60.0)} if kind == "ship" else {})
    page = window.show("assets")
    ship = next(c for c in window.snapshot.index.copies if c.asset.kind == "ship")
    page.show_copy(ship)
    window.update()
    texts = " | ".join(_card_texts(page.detail))
    assert "40 to 60" not in texts                  # on hover only
    from nms_savecraft.gui.itemactions import tip_of
    tipped = {str(w.cget("text")): tip_of(w) for w in _widgets(page.detail) if tip_of(w)}
    assert any(v == "S class: 40 to 60" or v.endswith("class: 40 to 60") for v in tipped.values()), tipped
    assert "Base damage" in tipped                  # the label says it too


def _widgets(widget):
    out, todo = [], [widget]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        out.append(w)
    return out


def test_a_range_of_one_value_says_so():
    """A fighter's base hyperdrive is 0 in every class: "0 for fighters", not
    "0 to 0" nor "always 0"."""
    tips = present.stat_tips("ship", [["SHIP_HYPERDRIVE", 0.0]], {"SHIP_HYPERDRIVE": (0.0, 0.0)},
                             "S", who="fighters", fixed={"SHIP_HYPERDRIVE"})
    assert tips == {"Base hyperdrive": "0 for fighters"}


# --- a multi-tool's ranges too; "0 for fighters", not "always 0" -----------------------------

def _tool_rows(damage, mining):
    return [{"BaseStatID": "WEAPON_DAMAGE", "Min": damage[0], "Max": damage[1]},
            {"BaseStatID": "WEAPON_MINING", "Min": mining[0], "Max": mining[1]}]


def _tool_data():
    """Two made-up multi-tool types that roll differently: a pistol's damage is 0 in every
    class, a rifle's mining 0 in class C only."""
    from types import SimpleNamespace
    pistol = {c: {"BaseStats": _tool_rows((0.0, 0.0), (20.0, 40.0))} for c in "CBAS"}
    rifle = {c: {"BaseStats": _tool_rows((30.0, 60.0), (0.0, 0.0) if c == "C" else (5.0, 9.0))}
             for c in "CBAS"}
    tables = {"rules.inventory": {"WeaponBaseStatsData": {"game": {
        "Pistol": {"BaseStatsPerClass": pistol}, "Rifle": {"BaseStatsPerClass": rifle}}}}}
    return SimpleNamespace(table=lambda name: tables.get(name, {}))


def _rolled(data, kind, cls, seed):
    from nms_savecraft import upgrades
    rows = upgrades._stats(data, "WeaponBaseStatsData", kind, cls)
    return [list(r) for r in upgrades.roll(upgrades.Rng(seed), rows)]


def test_a_multi_tool_s_ranges_come_from_the_type_its_stats_were_rolled_for():
    from nms_savecraft import upgrades
    data, seed = _tool_data(), 0x51F00D
    saved = _rolled(data, "Pistol", "S", seed)
    assert upgrades.stat_types(data, "multitool", None, "S", saved, (12345, seed)) == ("Pistol",)
    assert upgrades.stat_ranges(data, "multitool", None, "S", saved, (seed,)) == {
        "WEAPON_DAMAGE": (0.0, 0.0), "WEAPON_MINING": (20.0, 40.0)}
    assert upgrades.fixed_stats(data, "multitool", ("Pistol",)) == {"WEAPON_DAMAGE"}
    rifle = _rolled(data, "Rifle", "C", seed)
    assert upgrades.stat_types(data, "multitool", None, "C", rifle, (seed,)) == ("Rifle",)
    assert upgrades.fixed_stats(data, "multitool", ("Rifle",)) == set()     # C class only
    # stats no type rolls from its seeds (another editor's): no range, no guess
    assert upgrades.stat_ranges(data, "multitool", None, "S", [["WEAPON_DAMAGE", 7.0],
                                                               ["WEAPON_MINING", 7.0]],
                                (seed,)) == {}
    assert upgrades.stat_ranges(data, "multitool", None, "S", saved, ()) == {}


def test_a_value_the_game_never_varies_is_said_for_the_type():
    """Just "0 for fighters"; in one class only, that class is said."""
    tips = present.stat_tips("ship", [["SHIP_HYPERDRIVE", 0.0], ["SHIP_SHIELD", 0.0]],
                             {"SHIP_HYPERDRIVE": (0.0, 0.0), "SHIP_SHIELD": (0.0, 0.0)}, "C",
                             who="fighters", fixed={"SHIP_HYPERDRIVE"})
    assert tips == {"Base hyperdrive": "0 for fighters", "Base shield": "0 for C class fighters"}
    assert present.stat_type_words("ship", ("Fighter",)) == "fighters"
    assert present.stat_type_words("ship", ("Dropship",)) == "haulers"
    assert present.stat_type_words("multitool", ("Pistol",)) == "pistols"
    assert present.stat_type_words("multitool", ("Atlas", "AtlasBlue")) == \
        "multi-tools like this one"


def test_the_index_keeps_a_multi_tool_s_seeds_beside_its_stats():
    root = testing.obfuscated(_root())
    facts = saveindex.root_facts(root)
    tool = _asset(facts, "multitool")
    assert facts.stats[saveindex.name_key(tool) + saveindex.SEEDS] == [["own", 7], ["resource", 7]]
    ship = _asset(facts, "ship")
    assert saveindex.name_key(ship) + saveindex.SEEDS not in facts.stats


def test_a_multi_tool_s_card_gives_its_ranges_on_hover(window, monkeypatch):
    from nms_savecraft import upgrades
    from nms_savecraft.gui.itemactions import tip_of
    seen = {}

    def ranges(data, kind, model, cls, saved=None, seeds=()):
        seen[kind] = (saved, tuple(seeds))
        return {"WEAPON_MINING": (20.0, 40.0)} if kind == "multitool" else {}
    monkeypatch.setattr(upgrades, "stat_ranges", ranges)
    page = window.show("assets")
    tool = next(c for c in window.snapshot.index.copies if c.asset.kind == "multitool")
    page.show_copy(tool)
    window.update()
    tipped = {str(w.cget("text")): tip_of(w) for w in _widgets(page.detail) if tip_of(w)}
    assert tipped.get("Base mining", "").endswith("20 to 40"), tipped
    assert seen["multitool"][1] == (7, 7) or seen["multitool"][1] == (7,)  # its own and resource
    assert seen["multitool"][0] == [list(p) for p in TOOL_STATS]


# --- the game's own rule: a multi-tool's type from its built
# model's parts (rules.multitool_stat_types), not only from a roll that matches ---------------

def _typed_data(stat_type=None, parts=()):
    from types import SimpleNamespace
    base = _tool_data()
    tables = {"rules.multitool_stat_types": {"MODELS/TOOL.SCENE.MBIN": {
        "stat_type": stat_type, "parts": list(parts)}}}
    return SimpleNamespace(table=lambda name: tables.get(name) or base.table(name))


def test_a_model_s_fixed_type_is_its_type(monkeypatch):
    from nms_savecraft import upgrades
    data = _typed_data("Rifle")
    assert upgrades.tool_type(data, "models/tool.scene.mbin", 7) == "Rifle"
    # its range at its class, whatever its values (a seed the save does not keep)
    saved = [["WEAPON_DAMAGE", 41.0], ["WEAPON_MINING", 6.0]]
    assert upgrades.stat_ranges(data, "multitool", "MODELS/TOOL.SCENE.MBIN", "B", saved,
                                (12345,)) == {"WEAPON_DAMAGE": (30.0, 60.0),
                                              "WEAPON_MINING": (5.0, 9.0)}


def test_a_seeded_model_s_type_comes_from_the_parts_its_seed_turns_on(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import pictures, upgrades
    from nms_savecraft.pictures import descriptor
    parts = [{"gate": ["_BODY_RIFLE"], "stat_type": "Rifle"},
             {"gate": ["_BODY_RIFLE", "_TIP_ALIEN"], "stat_type": "Alien"},
             {"gate": ["_GRIP_SMALL"], "stat_type": None}]
    data = _typed_data(None, parts)
    monkeypatch.setattr(pictures, "_set", lambda d: (SimpleNamespace(tables={}), {}))
    turned_on = {}
    monkeypatch.setattr(descriptor, "resolve", lambda tables, scene, seed: turned_on[seed])
    turned_on.update({1: ["_GRIP_SMALL"], 2: ["_BODY_RIFLE"], 3: ["_BODY_RIFLE", "_TIP_ALIEN"]})
    assert upgrades.tool_type(data, "MODELS/TOOL.SCENE.MBIN", 1) == "Pistol"     # none counted
    assert upgrades.tool_type(data, "MODELS/TOOL.SCENE.MBIN", 2) == "Rifle"
    assert upgrades.tool_type(data, "MODELS/TOOL.SCENE.MBIN", 3) == "Alien"      # replaces
    monkeypatch.setattr(pictures, "_set", lambda d: None)                       # no pictures
    assert upgrades.tool_type(data, "MODELS/TOOL.SCENE.MBIN", 3) is None


def test_a_reward_tool_rolled_from_the_rifle_row_shows_the_rifle_range():
    """A reward multi-tool is rolled from the Rifle row whatever its model (the game's own rule):
    values that roll from its Seed on the Rifle row are shown with the Rifle range."""
    from nms_savecraft import upgrades
    data, seed = _typed_data("Pistol"), 0xBEEF
    saved = _rolled(data, "Rifle", "A", seed)
    assert upgrades.stat_types(data, "multitool", "MODELS/TOOL.SCENE.MBIN", "A", saved,
                               (seed,)) == ("Rifle",)
    other = _rolled(data, "Pistol", "A", seed)
    assert upgrades.stat_types(data, "multitool", "MODELS/TOOL.SCENE.MBIN", "A", other,
                               (seed,)) == ("Pistol",)


def test_the_real_game_data_types_the_fixed_models():
    from pathlib import Path

    from nms_savecraft import gamedata, upgrades, writer
    from .gamedata_env import GAMEDATA as real
    found = writer.newest_set(real) if real is not None else None
    if found is None:
        pytest.skip("no game data here")
    data = gamedata.GameData(real, found.build)
    try:
        table = data.table("rules.multitool_stat_types")
    except Exception:
        pytest.skip("game data older than 1.20.0")
    if not table:
        pytest.skip("game data older than 1.20.0")
    staff = next(k for k in table if "STAFFMULTITOOL" in k)
    sentinel = next(k for k in table if "SENTINELMULTITOOL" in k)
    assert upgrades.tool_type(data, staff, 1) == "Staff"
    assert upgrades.tool_type(data, sentinel, 1) == "Robot"
