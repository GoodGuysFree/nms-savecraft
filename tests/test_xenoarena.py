"""A companion's Xeno Arena classes and Edit companion... (asked for by a beta tester): the
classes are rolled from SpeciesSeed and GenusSeed with XXH3-64 unless the save holds
three of its own (PetBattlerUseCoreStatClassOverrides); every value of the roll comes from the
game data's rules.pet_battle. The window shows them and sets them, or gives the species' own
back. Made-up saves and game data in temp folders; the window is answered here."""
from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, xenoarena, xxh3
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, editcompanion, itemactions

from .test_companions import accessories, pet
from .test_corvettes import K, applied
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root

#: rules.pet_battle's globals as nmsdata 1.25.0 writes them for 7.16 (section 10.19).
GLOBALS = {
    "slots": ["MaxHealth", "Speed", "CombatPotential"],
    "slot_text_ids": ["UI_PB_GENES_STRENGTH", "UI_PB_GENES_SPEED", "UI_PB_GENES_COMBAT"],
    "classes": ["C", "B", "A", "S"],
    "class_weights": {s: [30, 30, 25, 15] for s in ("MaxHealth", "Speed", "CombatPotential")},
    "class_ranges": {"MaxHealth": [[425.0, 525.0], [475.0, 625.0], [550.0, 650.0],
                                   [575.0, 725.0]],
                     "Speed": [[20.0, 50.0], [40.0, 60.0], [50.0, 80.0], [60.0, 100.0]],
                     "CombatPotential": [[100.0, 120.0], [120.0, 140.0], [160.0, 180.0],
                                         [180.0, 200.0]]},
    "class_per_level": {"MaxHealth": [175, 225, 275, 325], "Speed": [13, 22, 25, 30],
                        "CombatPotential": [41, 48, 63, 70]},
    "max_level": 10, "scale_variance_mul": 0.2, "agility_scale_range": [0.4, 4.0],
    "exe": {"seed_mix": {"high": "SpeciesSeed", "low": "GenusSeed",
                         "multiplier": "0x9DDFEA08EB382D69"},
            "hash": {"algorithm": "XXH3-64", "secret": "default", "seed": 0},
            "class_roll_string": "CORE_STAT_CLASSES", "base_value_string": "CORE_STAT_BASE_VALUES",
            "slot_salts": ["434f4d42415400000000000000000000", "53504545440000000000000000000000",
                           "4845414c544800000000000000000000"],
            "step_multiplier": 1517746329, "companion_roll_window": [0, 3],
            "main_class_thresholds": [0, 1, 4, 7]}}
TEXTS = {"UI_PB_GENES_STRENGTH": "<TITLE>HEALTH<>", "UI_PB_GENES_SPEED": "AGILITY",
         "UI_PB_GENES_COMBAT": "COMBAT"}
#: Known values: (SpeciesSeed, GenusSeed, the mixed seed, the classes, the main letter).
VECTORS = [(0x1, 0x2, 0xD1AA4377FBB56312, (0, 1, 1), 1),
           (0x123456789ABCDEF0, 0x0FEDCBA987654321, 0xE7561272BCD8924A, (2, 3, 2), 3),
           (0xDEADBEEFCAFEF00D, 0x0, 0xDBFEA355850D9C33, (1, 1, 3), 2)]


def pet_data(root: Path, globals_: dict | None = GLOBALS) -> Path:
    """The test game data (test_play_unlocks') with rules.pet_battle (``globals_``; None for
    none) and the stats' names added to every set."""
    data_root(root)
    extra = {"text.english": TEXTS}
    if globals_ is not None:
        extra["rules.pet_battle"] = {"globals": globals_}
    for set_json in (root / "sets").glob("*/set.json"):
        meta = json.loads(set_json.read_text(encoding="utf-8"))
        build = set_json.parent.name
        for name, records in extra.items():
            shard = f"tables/{name}/{build}pb{name.replace('.', '')[:6]}.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": records}), encoding="utf-8")
            table = meta["tables"].setdefault(name, {"key": "id", "count": 0,
                                                     "status": "complete", "shards": []})
            table["shards"].append(shard)
        set_json.write_text(json.dumps(meta), encoding="utf-8")
    return root


@pytest.fixture
def rules(tmp_path):
    return xenoarena.rules_of(gamedata.GameData(pet_data(tmp_path / "nmsdata"), "200"))


def _pet(creature, name, seeds=None, held=None, levels=None):
    p = pet(creature, name)
    if seeds is not None:
        p["SpeciesSeed"], p["GenusSeed"] = f"0x{seeds[0]:016X}", seeds[1]
        p["Scale"] = 1.0
    if held is not None:            # a record of the Xeno Arena's time (6.30 on)
        p[xenoarena.FLAG] = held != "CCC"
        p[xenoarena.OVERRIDES] = [{"InventoryClass": x} for x in held]
        p[xenoarena.LEVELS] = list(levels or (0, 0, 0))
    return p


def _root():
    """Tom: its species' classes (A/S/A, main S); Rex: S/S/S set in the save; Old: a record
    from before the Xeno Arena (no battle fields), its species' C/B/B."""
    pets = [_pet("CAT", "Tom", VECTORS[1][:2], "CCC", (3, 0, 10)),
            _pet("DOG", "Rex", VECTORS[2][:2], "SSS"),
            _pet("BIRD", "Old", VECTORS[0][:2])] + [pet() for _ in range(27)]
    psd = {"Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(30)],
           "UnlockedPetSlots": [i < 6 for i in range(30)], "Eggs": [pet() for _ in range(18)],
           "PetBattleTeam": {"TeamMembers": [{"PetIndex": 0}, {"PetIndex": -1},
                                             {"PetIndex": -1}]},
           "PrimaryShip": 0, "ShipOwnership": [], "ShipUsesLegacyColours": []}
    return {"CommonStateData": {"SaveName": "Arena"}, "BaseContext": {"PlayerStateData": psd}}


def _asset(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "companion" and a.name == name)


def _record(root, n):
    return root[K("BaseContext")][K("PlayerStateData")][K("Pets")][n]


# --- XXH3 ------------------------------------------------------------------------------------

def _sanity_buffer(n: int) -> bytes:
    """xxHash's own test buffer (its sanity tests: PRIME32 stepped by PRIME64)."""
    out, g = bytearray(), 2654435761
    for _ in range(n):
        out.append(g >> 56)
        g = (g * 11400714785074694797) & ((1 << 64) - 1)
    return bytes(out)


@pytest.mark.parametrize("data,expected", [
    (b"", 0x2D06800538D394C2), (b"a", 0xE6C632B61E964E1F), (b"abc", 0x78AF5F94892F3950),
    (bytes(range(17)), 0x9EF341A99DE37328), (bytes(range(24)), 0xEB173B2AA3B5397A),
    (bytes(range(25)), 0xDB40D95E77FD686A), (bytes(range(45)), 0x2305FA2165467DF5),
    (_sanity_buffer(1), 0xC44BDFF4074EECDB), (_sanity_buffer(6), 0x27B56A84CD2D7325),
    (_sanity_buffer(12), 0xA713DAF0DFBB77E7), (_sanity_buffer(24), 0xA3FE70BF9D3510EB),
    (_sanity_buffer(48), 0x397DA259ECBA1F11), (_sanity_buffer(80), 0xBCDEFBBB2C47C90A)])
def test_xxh3_gives_the_published_values(data, expected):
    assert xxh3.xxh3_64(data) == expected


def test_xxh3_takes_only_its_short_inputs():
    with pytest.raises(ValueError):
        xxh3.xxh3_64(bytes(xxh3.LONGEST + 1))


# --- the rules and the roll -------------------------------------------------------------------

def test_the_rules_come_from_the_game_data_named_as_the_game_names_them(rules):
    assert rules.words == ("Health", "Agility", "Combat")
    assert rules.classes == ("C", "B", "A", "S") and rules.window == (0, 3)
    assert rules.ranges[0][3] == (575.0, 725.0) and rules.max_level == 10


def test_without_the_table_or_with_another_shape_there_are_no_rules(tmp_path):
    assert xenoarena.rules_of(None) is None
    assert xenoarena.rules_of(gamedata.GameData(pet_data(tmp_path / "a", None), "200")) is None
    broken = dict(GLOBALS, main_class_thresholds=[0, 1])
    broken["exe"] = dict(GLOBALS["exe"], main_class_thresholds=[0, 1])
    assert xenoarena.rules_of(gamedata.GameData(pet_data(tmp_path / "b", broken), "200")) is None


@pytest.mark.parametrize("species,genus,mixed,classes,main", VECTORS)
def test_the_classes_rolled_match_the_known_vectors(rules, species, genus, mixed, classes,
                                                    main):
    assert xenoarena.mixed(rules, species, genus) == mixed
    assert xenoarena.rolled(rules, species, genus) == classes
    assert rules.main(classes) == main


def test_a_seed_is_read_as_the_save_keeps_it():
    assert xenoarena.seed_value("0x00000000000000FF") == 255
    assert xenoarena.seed_value(7) == 7 and xenoarena.seed_value(-1) == (1 << 64) - 1
    assert xenoarena.seed_value(True) is None and xenoarena.seed_value("cat") is None


# --- reading and the edit -----------------------------------------------------------------------

def test_a_companion_shows_its_species_classes_or_the_ones_set_in_the_save(rules):
    root = testing.obfuscated(_root())
    tom = xenoarena.read(root, _asset(root, "Tom"), rules)
    assert not tom.set_here and tom.classes == (2, 3, 2) and tom.levels == (3, 0, 10)
    rex = xenoarena.read(root, _asset(root, "Rex"), rules)
    assert rex.set_here and rex.classes == (3, 3, 3) and rex.own == (1, 1, 3)
    old = xenoarena.read(root, _asset(root, "Old"), rules)       # before the Xeno Arena
    assert not old.set_here and old.classes == (0, 1, 1) and old.levels == ()


def test_setting_classes_writes_the_three_and_the_flag_after_a_question(rules):
    root = testing.obfuscated(_root())
    tom = xenoarena.read(root, _asset(root, "Tom"), rules)
    edit = xenoarena.edit(root, tom, xenoarena.Wanted("Tom", (3, 0, 2)), rules)
    assert edit.what == "set companion 'Tom''s Xeno Arena classes to S/C/A"
    assert edit.ask == xenoarena.SET_ASK and "Untested in game" in edit.ask
    assert edit.ask.startswith("Set its Xeno Arena classes?")       # the action first
    after = _record(applied(root, edit), 0)
    assert after[K(xenoarena.FLAG)] is True
    assert [o[K("InventoryClass")] for o in after[K(xenoarena.OVERRIDES)]] == ["S", "C", "A"]


def test_its_species_own_again_is_the_flag_off_and_c_c_c(rules):
    root = testing.obfuscated(_root())
    rex = xenoarena.read(root, _asset(root, "Rex"), rules)
    edit = xenoarena.edit(root, rex, xenoarena.Wanted("Rex", own=True), rules)
    assert edit.what == "give companion 'Rex' its species' Xeno Arena classes again"
    assert not edit.ask
    after = _record(applied(root, edit), 1)
    assert after[K(xenoarena.FLAG)] is False
    assert [o[K("InventoryClass")] for o in after[K(xenoarena.OVERRIDES)]] == ["C", "C", "C"]


def test_a_record_from_before_the_xeno_arena_gets_the_fields(rules):
    root = testing.obfuscated(_root())
    old = xenoarena.read(root, _asset(root, "Old"), rules)
    edit = xenoarena.edit(root, old, xenoarena.Wanted("Old", (1, 1, 1)), rules)
    after = _record(applied(root, edit), 2)
    assert after[K(xenoarena.FLAG)] is True and len(after[K(xenoarena.OVERRIDES)]) == 3


def test_a_name_alone_is_renamed_without_a_question_and_empty_gives_the_species_name(rules):
    root = testing.obfuscated(_root())
    tom = xenoarena.read(root, _asset(root, "Tom"), rules)
    edit = xenoarena.edit(root, tom, xenoarena.Wanted("Whiskers"), rules)
    assert edit.what == "rename companion 'Tom' to 'Whiskers'" and not edit.ask
    assert _record(applied(root, edit), 0)[K("CustomName")] == "Whiskers"
    edit = xenoarena.edit(root, tom, xenoarena.Wanted(""), rules)
    assert _record(applied(root, edit), 0)[K("CustomName")] == ""
    with pytest.raises(EditError):
        xenoarena.edit(root, tom, xenoarena.Wanted("x" * 40), rules)


def test_nothing_chosen_changes_nothing(rules):
    root = testing.obfuscated(_root())
    tom = xenoarena.read(root, _asset(root, "Tom"), rules)
    same = xenoarena.Wanted("Tom", (2, 3, 2))                  # its species' own, as it is
    assert not xenoarena.changed(tom, xenoarena.Wanted("Tom"))
    assert xenoarena.changed(tom, same)                        # set here: kept as set
    with pytest.raises(EditError):
        xenoarena.edit(root, tom, xenoarena.Wanted("Tom"), rules)


# --- the window and where it is offered -----------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root(), name="Arena", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(pet_data(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _companions(window):
    page = window.show("companions")
    page.save_box.current(0)
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _editor(app) -> tk.Toplevel:
    return next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel)
                and hasattr(w, "parts") and "classes" in w.parts)


def _drive(app, steps, every=60):
    """Run ``steps(win)`` on the editor's window once it is open."""
    def go():
        try:
            win = _editor(app)
        except StopIteration:
            app.after(every, go)
            return
        steps(win)
    app.after(every, go)


def test_edit_companion_is_first_on_its_menus_and_rename_is_in_it(window):
    page = _companions(window)
    entries = {label: on for label, _c, on in page.menu_entries(("pet", 0))}
    assert entries[itemactions.EDIT_COMPANION] is True
    assert "Rename..." not in entries and "Traits..." in entries
    assets = window.show("assets")
    assets.refresh()
    tom = next(c for c in assets.rows.values() if c.asset.name == "Tom")
    groups = assets.actions_of(tom)
    assert groups[0][0].text == itemactions.EDIT_COMPANION
    assert not any(a.text == "Rename..." for g in groups for a in g)


def test_the_window_shows_the_classes_and_holds_the_ones_chosen(window, monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    page = _companions(window)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["classes"] = [b.get() for b in parts["classes"]]
        seen["ranges"] = [r.cget("text") for r in parts["ranges"]]
        seen["main"] = parts["main"].cget("text")
        seen["whose"] = parts["whose"].cget("text")
        seen["note"] = parts["note"].cget("text")
        parts["classes"][0].current(3)                      # Health S
        parts["classes"][0].event_generate("<<ComboboxSelected>>")
        seen["main_after"] = parts["main"].cget("text")
        parts["change"].invoke()
    _drive(window, steps)
    with testing.game_closed():
        page.edit(("pet", 0))                               # a double-click on Tom
    assert seen["classes"] == ["A", "S", "A"] and seen["main"] == "Main class: S"
    assert seen["ranges"][0] == "base 550 to 650"
    assert seen["whose"].startswith("Its species' own") and "Untested in game" in seen["note"]
    assert seen["main_after"] == "Main class: S"
    assert asked and "Untested in game" in asked[0]
    assert len(window.held.changes) == 1
    assert window.held.changes[0].what == "set companion 'Tom''s Xeno Arena classes to S/S/A"


def test_max_sets_every_class_to_s_and_undo_takes_it_back(window, monkeypatch):
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    page = _companions(window)
    seen = {}

    def steps(win):
        parts = win.parts
        parts["max"].invoke()
        seen["classes"] = [b.get() for b in parts["classes"]]
        seen["ranges"] = [r.cget("text") for r in parts["ranges"]]
        seen["main"] = parts["main"].cget("text")
        seen["greyed"] = parts["max"].instate(["disabled"])
        parts["change"].invoke()
    _drive(window, steps)
    with testing.game_closed():
        page.edit(("pet", 0))                               # Tom, A/S/A its species' own
        assert seen["classes"] == ["S", "S", "S"] and seen["main"] == "Main class: S"
        assert seen["ranges"] == ["base 575 to 725", "base 60 to 100", "base 180 to 200"]
        assert seen["greyed"]
        assert window.held.changes[-1].what == \
            "set companion 'Tom''s Xeno Arena classes to S/S/S"
        actions.undo_held(window)
    assert not window.held


def test_its_species_own_brings_back_the_rolled_classes(window):
    page = _companions(window)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["before"] = [b.get() for b in parts["classes"]]
        parts["own"].invoke()
        seen["after"] = [b.get() for b in parts["classes"]]
        seen["whose"] = parts["whose"].cget("text")
        parts["change"].invoke()
    _drive(window, steps)
    with testing.game_closed():
        page.edit(("pet", 1))                               # Rex, S/S/S set in the save
    assert seen["before"] == ["S", "S", "S"] and seen["after"] == ["B", "B", "S"]
    assert seen["whose"].startswith("Its species' own")
    assert window.held.changes[0].what == \
        "give companion 'Rex' its species' Xeno Arena classes again"


def test_cancel_changes_nothing_and_no_rules_greys_the_classes(window, monkeypatch):
    page = _companions(window)
    _drive(window, lambda win: win.parts["cancel"].invoke())
    with testing.game_closed():
        page.edit(("pet", 0))
    assert not window.held
    monkeypatch.setattr(xenoarena, "rules_of", lambda data: None)
    seen = {}

    def steps(win):
        seen["whose"] = win.parts["whose"].cget("text")
        seen["boxes"] = len(win.parts["classes"])
        win.parts["name_box"].delete(0, "end")
        win.parts["name_box"].insert(0, "Whiskers")
        win.parts["change"].invoke()
    _drive(window, steps)
    with testing.game_closed():
        page.edit(("pet", 0))
    assert seen["whose"] == editcompanion.NO_RULES and seen["boxes"] == 0
    assert window.held.changes[0].what == "rename companion 'Tom' to 'Whiskers'"


def test_change_is_greyed_until_a_class_or_the_name_differs(window, monkeypatch):
    """GGF 2026-12-29: greyed when it cannot do anything."""
    page = _companions(window)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["start"] = parts["change"].instate(["disabled"])
        parts["name_box"].insert("end", "x")
        seen["named"] = parts["change"].instate(["disabled"])
        parts["name_box"].delete(len(parts["name_box"].get()) - 1, "end")
        seen["back"] = parts["change"].instate(["disabled"])
        parts["classes"][0].current(3)
        parts["classes"][0].event_generate("<<ComboboxSelected>>")
        seen["classed"] = parts["change"].instate(["disabled"])
        parts["cancel"].invoke()
    _drive(window, steps)
    with testing.game_closed():
        page.edit(("pet", 0))
    assert seen == {"start": True, "named": False, "back": True, "classed": False}
