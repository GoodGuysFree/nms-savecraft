"""An Exotic's, Living or Sentinel ship's look picked part by part, with Savecraft searching for
a seed that has that look (nmsdata 1.30.0 rules.ship_model_looks). Only looks
the table holds can be picked; the look's seed goes into the Seed box; a Sentinel steps through
its seeds. Made-up tables in the 1.30.0 shape in temp folders, and one check of the real table
when the unpacked game data folder is set (NMS_SAVECRAFT_TEST_GAMEDATA; read only)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata, shipeditor, shiplooks
from nms_savecraft.gui import editship
from nms_savecraft.pictures import descriptor

from .gamedata_env import GAMEDATA
from .test_gui import fire
from .test_ship_editor import FIGHTER, _rows, plain_save, ship, wanted
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture

EXOTIC = "MODELS/COMMON/SPACECRAFT/S-CLASS/S-CLASS_PROC.SCENE.MBIN"
SENTINEL = "MODELS/COMMON/SPACECRAFT/SENTINELSHIP/SENTINELSHIP_PROC.SCENE.MBIN"
STATS = [("SHIP_DAMAGE", 70.0, 90.0), ("SHIP_SHIELD", 24.0, 38.0),
         ("SHIP_HYPERDRIVE", 0.0, 0.0), ("SHIP_AGILE", 35.0, 45.0)]
REAL = GAMEDATA


def node(name, children=()):
    return {"i": name.upper(), "n": name, "r": [], "c": [list(c) for c in children]}


def group(t, *nodes):
    return {"t": t, "d": list(nodes)}


#: An Exotic in the table's form: a Royal body (engine, wings) or a rare Squid.
ENGINES = group("_ENGINE_", node("_Engine_A"), node("_Engine_B"))
WINGS = group("_WINGS_", node("_Wings_A"), node("_Wings_B"))
EXOTIC_TREE = [group("_SCLASSSHIP_", node("_Royal", [[ENGINES], [WINGS]]),
                     {"i": "_SQUID", "n": "_SquidxRARE", "r": [], "c": []})]
#: A Sentinel's two main slots.
SENTINEL_TREE = [group("_PIT_", node("_Pit_A"), node("_Pit_B")),
                 group("_SKIRT_", node("_Skirt_A"), node("_Skirt_B"))]


def option(n, label=None, rotating=False, weight="normal"):
    return {"id": n["i"], "name": n["n"], "label": label, "weight": weight, "share": 0.5,
            "rotating": rotating}


def slots_of_exotic():
    royal, squid = EXOTIC_TREE[0]["d"]
    return [
        {"slot": "#0", "parent": None, "depth": 0, "label": "body",
         "options": [option(royal, "body Royal"), option(squid, "body Squid", True, "rare")]},
        {"slot": "#0/_Royal#0", "parent": "#0", "depth": 1, "label": "engine",
         "options": [option(n, f"engine {n['n'][-1]}") for n in ENGINES["d"]]},
        {"slot": "#0/_Royal#1", "parent": "#0", "depth": 1, "label": None,
         "options": [option(WINGS["d"][0], "wings A"), option(WINGS["d"][1], None, True)]}]


def slots_of_sentinel():
    return [{"slot": f"#{k}", "parent": None, "depth": 0, "label": g["t"].strip("_").lower(),
             "options": [option(n, n["n"].strip("_").replace("_", " ").lower())
                         for n in g["d"]]}
            for k, g in enumerate(SENTINEL_TREE)]


def seeds_by_look(model, tree, top=None, most=1):
    """Each look's seeds, found as the table's search finds them: seeds resolved by the
    picture set's resolver over the tree (``top``: the ids a key keeps)."""
    tables = {model.upper(): tree}
    out: dict = {}
    for seed in range(1, 4000):
        ids = {i.upper() for i in descriptor.resolve(tables, model.upper(), seed)}
        if top is not None:
            ids &= top
        key = ",".join(sorted(ids))
        if len(out.setdefault(key, [])) < most:
            out[key].append(f"0x{seed:016X}")
    return out


def tables() -> dict:
    exotic = seeds_by_look(EXOTIC, EXOTIC_TREE)
    top = {n["i"] for g in SENTINEL_TREE for n in g["d"]}
    sentinel = seeds_by_look(SENTINEL, SENTINEL_TREE, top, most=3)
    return {
        "assets.ships": {FIGHTER: {"ship_class": "Fighter"}, EXOTIC: {"ship_class": "Royal"},
                         SENTINEL: {"ship_class": "Robot"}},
        "rules.inventory": {"ShipBaseStatsData": {"game": {
            t: {"BaseStatsPerClass": {"S": _rows(STATS)}} for t in ("Fighter", "Royal",
                                                                    "Robot")}}},
        shiplooks.TABLE: {
            EXOTIC: {"ship_class": "Royal", "tree": EXOTIC_TREE, "refs": {},
                     "slots": slots_of_exotic(), "looks": {k: v[0] for k, v in exotic.items()},
                     "look_count": len(exotic)},
            SENTINEL: {"ship_class": "Robot", "tree": SENTINEL_TREE, "refs": {},
                       "slots": slots_of_sentinel(), "top_looks": sentinel,
                       "top_look_count": len(sentinel), "look_count": None},
            "globals": {"follows_seed": "colours, name, handling"}},
        "text.english": {},
    }


def game_data(root: Path) -> gamedata.GameData:
    shards = {}
    for name, records in tables().items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    shiplooks._CACHE.clear()
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return game_data(tmp_path / "looks")


def seeded(model=EXOTIC, seed=0x51):
    s = ship(model=model, seed=seed)
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s[f]["Class"] = {"InventoryClass": "S"}
    return testing.obfuscated(plain_save([s]))


# --- the table ----------------------------------------------------------------------------------

def test_only_looks_the_table_holds_are_offered(data):
    m = shiplooks.model_of(data, EXOTIC.lower())           # matched as the data looks it up
    assert m is not None and len(m.looks) == 5             # Royal 2 x 2, and the Squid
    shown, left = shiplooks.narrow(m, {"#0": "_SQUID"})
    assert [s.slot for s, _o, _p in shown] == ["#0"] and len(left) == 1   # nothing under it
    shown, left = shiplooks.narrow(m, {"#0": "_ROYAL", "#0/_Royal#1": "_WINGS_B"})
    assert [s.words for s, _o, _p in shown] == ["body", "engine", "part of royal"]
    wings = shown[2][1]
    assert [(o.words, o.rotating) for o in wings] == [("wings A", False), ("wings b", True)]
    assert shown[2][2] == "_WINGS_B" and len(left) == 1
    assert shiplooks.narrow(m, {"#0": "_NOTHING"})[0][0][2] == "_ROYAL"   # first offered


def test_a_seed_s_own_look_is_read_and_each_look_s_seed_gives_it(data):
    m = shiplooks.model_of(data, EXOTIC)
    for lk in m.looks:
        assert shiplooks.found(m, shiplooks.picks_of_seed(m, lk.seeds[0])) == lk


def test_a_sentinel_has_its_main_parts_and_several_seeds_each(data):
    m = shiplooks.model_of(data, SENTINEL)
    assert m.top_only and len(m.looks) == 4
    assert all(len(lk.seeds) == 3 for lk in m.looks)
    assert shiplooks.model_of(data, FIGHTER) is None


# --- the edit -----------------------------------------------------------------------------------

def test_the_question_leads_with_the_look_and_says_what_the_seed_brings(data):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    m = shiplooks.model_of(data, EXOTIC)
    lk = next(x for x in m.looks if x.seeds[0] != s.seed)
    w = wanted(s, seed=lk.seeds[0], look=lk.key)
    edit = shipeditor.edit(root, s, w, data=data)
    assert edit.ask.startswith("Give this Royal the look chosen?")
    assert shiplooks.FOLLOWS in edit.ask
    assert shipeditor.action(s, w, data) == "Change its look"


# --- the window ---------------------------------------------------------------------------------

def test_picking_parts_puts_that_look_s_seed_in_the_seed_box(editor, data, monkeypatch):
    monkeypatch.setattr(editship, "SHOW_LOOK", True)    # hidden for now; its code kept
    s = shipeditor.read(seeded(), "base", 0, data)
    m = shiplooks.model_of(data, EXOTIC)
    seen = {}

    def steps(win):
        p = win.parts
        seen["slots"] = list(p["look"])
        box, opts = p["look"]["#0"]
        box.current(next(i for i, o in enumerate(opts) if o.value == "_ROYAL"))
        fire(box, "<<ComboboxSelected>>")
        box, opts = p["look"]["#0/_Royal#1"]
        box.current(next(i for i, o in enumerate(opts) if o.value == "_WINGS_B"))
        fire(box, "<<ComboboxSelected>>")
        seen["seed"] = p["seed"].get()
        seen["values"] = list(box.cget("values"))
        seen["note"] = p["look_note"].cget("text")
        seen["another"] = bool(p["another_seed"].winfo_manager())
        p["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    lk = next(x for x in m.looks if x.key == got.look)
    assert "_WINGS_B" in lk.key.split(",")
    assert seen["slots"][0] == "#0"
    assert "wings b (spins)" in seen["values"]
    assert got.look == lk.key and got.seed in lk.seeds
    assert seen["seed"] == shipeditor.seed_text(got.seed)
    assert "gives this look" in seen["note"] and shiplooks.FOLLOWS in seen["note"]
    assert not seen["another"]


def test_a_sentinel_steps_through_the_seeds_of_its_look(editor, data, monkeypatch):
    monkeypatch.setattr(editship, "SHOW_LOOK", True)    # hidden for now; its code kept
    s = shipeditor.read(seeded(SENTINEL), "base", 0, data)
    m = shiplooks.model_of(data, SENTINEL)
    seen = {"seeds": []}

    def steps(win):
        p = win.parts
        box, opts = p["look"]["#1"]
        box.current(1 - box.current())                       # the other skirt
        fire(box, "<<ComboboxSelected>>")
        for _ in range(3):
            seen["seeds"].append(p["seed"].get())
            p["another_seed"].invoke()
        seen["note"] = p["look_note"].cget("text")
        p["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Keel", data)
    lk = next(x for x in m.looks if x.key == got.look)
    assert seen["seeds"] == [shipeditor.seed_text(x) for x in lk.seeds]
    assert got.seed == lk.seeds[0]                            # round again to the first
    assert shiplooks.TOP_ONLY in seen["note"] and "Seed 1 of 3" in seen["note"]


def test_a_fighter_has_no_look_section_until_its_type_is_an_exotic(editor, data, monkeypatch):
    monkeypatch.setattr(editship, "SHOW_LOOK", True)    # hidden for now; its code kept
    s = shipeditor.read(seeded(FIGHTER), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["before"] = bool(p["look_frame"].winfo_manager())
        box = p["type"]
        values = list(box.cget("values"))
        box.current(next(i for i, v in enumerate(values) if v.startswith("Royal")))
        fire(box, "<<ComboboxSelected>>")
        seen["after"] = bool(p["look_frame"].winfo_manager())
        seen["slots"] = list(p["look"])
        p["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", data)
    assert seen["before"] is False and seen["after"] is True and seen["slots"]


# --- the real table (read only; skipped where the game data is not) -----------------------------

def test_the_real_table_round_trips_every_look():
    sets = sorted((REAL / "sets").glob("*/set.json")) if REAL is not None and REAL.exists() else []
    real = None
    for found in reversed(sets):
        meta = json.loads(found.read_text(encoding="utf-8"))
        if shiplooks.TABLE in meta.get("tables", {}):
            real = gamedata.GameData(REAL, found.parent.name)
            break
    if real is None:
        pytest.skip("no game data with rules.ship_model_looks here")
    shiplooks._CACHE.clear()
    counts = {}
    for model in (EXOTIC, SENTINEL, "MODELS/COMMON/SPACECRAFT/S-CLASS/BIOPARTS/"
                                     "BIOSHIP_PROC.SCENE.MBIN"):
        m = shiplooks.model_of(real, model)
        counts[m.kind] = len(m.looks)
        for lk in m.looks[:200]:
            assert shiplooks.found(m, lk.picks) == lk
            assert shiplooks.found(m, shiplooks.picks_of_seed(m, lk.seeds[0])).key == lk.key
    assert counts == {"Royal": 133, "Robot": 36, "Alien": 1620}
    shiplooks._CACHE.clear()


def test_the_look_section_is_hidden_for_now(editor, data):
    """The look builder is too unstable for now: not shown; its code stays."""
    s = shipeditor.read(seeded(), "base", 0, data)
    seen = {}

    def steps(win):
        seen["shown"] = bool(win.parts["look_frame"].winfo_manager())
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", data)
    assert seen["shown"] is False
