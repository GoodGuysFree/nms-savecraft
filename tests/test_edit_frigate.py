"""Edit frigate... (a tester asked to view or adjust a frigate's stats or crew race): one window for
a frigate's name, crew race (the races the game gives frigates only), traits (stats move by the
difference, the class letter follows), each stat (any whole number, one the game uses less of asked
about) and a repair (not on an expedition). The numbers come from the game data's rules.frigates
(nmsdata 1.25.0), else built-in values. Untested in game: its question says so. Made-up saves and
game data; no real dialog waits."""
from __future__ import annotations

import json
import tkinter as tk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import frigates, gamedata
from nms_savecraft.edits import EditError

from .test_frigate_traits import _open, data, frigate, the_frigate, window_world  # noqa: F401

PSD = ("BaseContext", "PlayerStateData")


def save(*fleet, trips=()):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"CurrentFreighter": {"Filename": "F.SCENE.MBIN",
                                                 "Seed": [True, "0x9"]},
                            "FleetFrigates": list(fleet), "FleetExpeditions": list(trips)}}})


def entry(root, edit, n=0):
    out = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    return api.items(out, *PSD, "FleetFrigates")[n]


def wanted(f, **changes):
    have = tuple(t.id for t in f.traits) if f.traits is not None else ()
    base = dict(name=f.name, traits=have, stats=f.stats, race=f.race, repair=False)
    base.update(changes)
    return frigates.Wanted(**base)


def stats_with(f, **values):
    out = list(f.stats)
    for stat, value in values.items():
        out[frigates.STATS.index(stat)] = value
    return tuple(out)


# --- the rules from the game data ----------------------------------------------------------------

def _rules_table():
    g = {"stat_types": list(frigates.STATS), "strengths": list(frigates.STRENGTHS),
         "stat_alteration": {s: list(v) for s, v in frigates.VALUES.items()},
         "stat_bounds": {"frigate": [-20, 40], "expedition": [-10, 150],
                         "unclamped": ["FuelCapacity"]},
         "beneficial_min_strength": "TertiarySmall",
         "class_formula": {"offset": 2, "min": 0, "max": 3}, "max_traits": 5,
         "name_max_bytes": 31, "name_ignored_classes": ["Normandy"],
         "race_ignored_classes": ["Normandy", "DeepSpace", "DeepSpaceCommon", "GhostShip"],
         "races": list(frigates.RACES), "safe_races": ["Traders", "Warriors", "Explorers"],
         "stat_text_ids": {"Combat": "FLEET_TRAIT_COMBAT_NAME",
                           "Stealth": "UI_NORMANDY_STEALTH"},
         "stat_displays_positive": {"Speed": False, "FuelCapacity": False},
         "damage_mask_bits": 8}
    table = {"globals": g,
             "class.Combat": {"primary_traits": ["COMBAT_PRI"], "fixed_traits": None},
             "class.Normandy": {"primary_traits": ["NORMANDY_1"],
                                "fixed_traits": ["NORMANDY_1"]},
             "class.Swarm": {"primary_traits": [], "fixed_traits": None},
             "race.Traders": {"captain_term_id": "FLEET_CAP_NAME_TRA"},
             "race.Warriors": {"captain_term_id": "FLEET_CAP_NAME_WAR"},
             "trait.COMBAT_PRI": {"stat": "Combat", "strength": "Primary", "value": 15,
                                  "beneficial": True, "name_id": "N_PRI", "weights": {}},
             "trait.COMBAT_SEC_1": {"stat": "Combat", "strength": "SecondarySmall",
                                    "value": 2, "beneficial": True, "name_id": "N_SEC",
                                    "weights": {"Combat": 5}}}
    return table


@pytest.fixture
def ruled(tmp_path):
    texts = {"FLEET_TRAIT_COMBAT_NAME": "%AMOUNT% Combat", "FLEET_CAP_NAME_WAR":
             "Interloper-Captain", "UI_NORMANDY_STEALTH": "Silent Running Capability Enabled"}
    shards = {}
    for name, recs in (("rules.frigates", _rules_table()), ("text.english", texts)):
        shard = f"tables/{name}/t.json"
        (tmp_path / shard).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / shard).write_text(json.dumps({"format": 1, "table": name, "records": recs}),
                                      encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (tmp_path / "sets" / "300").mkdir(parents=True)
    (tmp_path / "sets" / "300" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "300", "game": {"release": "7.16", "base_versions": [4236]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(tmp_path, "300")


def test_the_rules_come_from_the_game_data_else_the_built_in_values(ruled, data):
    r = frigates.rules(ruled)
    assert r.bounds == (-20, 40) and r.expedition == (-10, 150)       # read, not assumed
    assert r.unclamped == {"FuelCapacity"} and r.safe_races[:3] == ("Traders", "Warriors",
                                                                     "Explorers")
    assert {"Normandy", "Swarm"} <= r.fixed and "Combat" not in r.fixed
    assert frigates.known(ruled)["COMBAT_SEC_1"].value == 2
    assert frigates.stat_words("Combat", r, ruled) == "Combat"         # "%AMOUNT% Combat"
    assert frigates.stat_words("Stealth", r, ruled) == "Stealth"       # no amount: own words
    assert frigates.rules(data) is frigates.FALLBACK                   # a set before 1.25.0
    assert frigates.rules(None) is frigates.FALLBACK


# --- the change ---------------------------------------------------------------------------------

def test_name_race_a_stat_and_a_repair_are_one_change_that_asks_first(data):
    damaged = dict(frigate(["COMBAT_PRI", "FUEL_BAD_1"]), DamageTaken=0b101)
    root = save(damaged)
    f = frigates.read(root, the_frigate(root), data)
    assert f.damage == 2 and not f.on_expedition and frigates.repair_why(f) == ""
    edit = frigates.edit(root, f, wanted(f, name="Steady", race="Warriors",
                                         stats=stats_with(f, Combat=80), repair=True), data)
    after = entry(root, edit)
    assert api.get(after, "CustomName") == "Steady"
    assert api.get(after, "Race", "AlienRace") == "Warriors"
    assert api.get(after, "Stats")[0] == 80
    assert api.get(after, "DamageTaken") == 0
    assert api.get(after, "TraitIDs") == damaged["TraitIDs"]               # untouched
    assert "Untested in game" in edit.ask and "Combat" in edit.ask        # 80: past 50, said
    assert edit.ask.startswith("Change the frigate?")               # the action first
    assert "Bold" in edit.what


def test_traits_move_their_class_letter_and_keep_the_stats_typed(data):
    root = save(frigate(["COMBAT_PRI"], inv="C"))
    f = frigates.read(root, the_frigate(root), data)
    new = ("COMBAT_PRI", "COMBAT_SEC_1", "SPEED_TER_1", "MINING_SEC_1")
    stats = tuple(frigates._moved(list(f.stats), f.traits,
                                  [frigates.known(data)[t] for t in new]))  # as the window does
    after = entry(root, frigates.edit(root, f, wanted(f, traits=new, stats=stats), data))
    assert api.get(after, "TraitIDs") == ["^COMBAT_PRI", "^COMBAT_SEC_1", "^SPEED_TER_1",
                                          "^MINING_SEC_1", "^"]
    assert api.get(after, "InventoryClass", "InventoryClass") == "A"      # 4 good: 4-2
    assert api.get(after, "Stats") == list(stats)


def test_a_fed_living_frigate_keeps_its_class_letter(data):
    root = save(frigate(["COMBAT_PRI"], inv="S", forced=True))
    f = frigates.read(root, the_frigate(root), data)
    assert f.forced and frigates.class_of(f, f.traits, frigates.rules(data)) == "S"


@pytest.mark.parametrize("change, match", [
    (dict(race="Robots"), "race"),                          # not a race the game gives crews
    (dict(repair=True), "not damaged"),
    (dict(traits=("COMBAT_PRI", "COMBAT_PRI")), "twice"),
    (dict(stats=(1 << 31,) + (0,) * 10), "whole number"),
    (dict(name="x" * 32), "31"),
    ({}, "Nothing"),
])
def test_what_the_game_never_holds_is_refused(data, change, match):
    root = save(frigate(["COMBAT_PRI"]))
    f = frigates.read(root, the_frigate(root), data)
    with pytest.raises(EditError, match=match):
        frigates.edit(root, f, wanted(f, **change), data)


def test_on_an_expedition_its_speed_stays_and_it_is_not_repaired(data):
    trip = {"AllFrigateIndices": [0], "ActiveFrigateIndices": [0]}
    root = save(dict(frigate(["COMBAT_PRI"]), DamageTaken=1), trips=[trip])
    f = frigates.read(root, the_frigate(root), data)
    assert f.on_expedition and frigates.repair_why(f) == "it is on an expedition"
    with pytest.raises(EditError, match="Speed"):
        frigates.edit(root, f, wanted(f, stats=stats_with(f, Speed=9)), data)
    with pytest.raises(EditError, match="expedition"):
        frigates.edit(root, f, wanted(f, repair=True), data)
    assert entry(root, frigates.edit(root, f, wanted(f, stats=stats_with(f, Combat=30)),
                                     data))                 # another stat: fine


def test_a_normandy_keeps_its_name_race_and_traits(data):
    root = save(frigate(["NORMANDY_1"], cls="Normandy"))
    f = frigates.read(root, the_frigate(root), data)
    r = frigates.rules(data)
    assert frigates.name_why(f, r) and frigates.race_why(f, r) and frigates.traits_why(f, r)
    with pytest.raises(EditError, match="race"):
        frigates.edit(root, f, wanted(f, race="Warriors"), data)
    with pytest.raises(EditError, match="name"):
        frigates.edit(root, f, wanted(f, name="Mine"), data)


def test_a_stat_the_game_uses_less_of_is_said_and_any_number_is_kept():
    r = frigates.FALLBACK
    assert frigates.outside("Combat", 51, r) and frigates.outside("Combat", -11, r)
    assert not frigates.outside("Combat", 50, r) and not frigates.outside("Combat", -10, r)
    assert not frigates.outside("FuelCapacity", 9999, r)     # used as it is
    assert frigates.outside("FuelCapacity", -1, r)


# --- in the window -------------------------------------------------------------------------------

def test_a_frigate_s_menu_opens_with_its_editor_first(window_world):
    from nms_savecraft.gui import itemactions

    from .test_gui import close
    live, settings, tmp_path = window_world
    with testing.game_closed():
        window = _open(live, settings, tmp_path)
        try:
            bold = next(c for c in window.snapshot.index.copies if c.asset.kind == "frigate")
            groups = window.pages["assets"].actions_of(bold)
            texts = [a.text for g in groups for a in g]
            assert itemactions.EDIT_FRIGATE in [a.text for a in groups[0]] or \
                groups[1][0].text == itemactions.EDIT_FRIGATE   # after Copy location's group
            assert "Traits..." not in texts and "Rename..." not in texts   # in the editor
        finally:
            close(window)


def test_the_window_moves_stats_with_traits_and_holds_one_change(window_world, monkeypatch):
    from nms_savecraft.gui import actions, editfrigate

    from .test_gui import applied, close
    live, settings, tmp_path = window_world
    seen = {}

    def answer(win, *_a):
        parts = win.parts
        speed_var = parts["stats"]["Speed"][0]
        seen["speed_before"] = speed_var.get()
        box = parts["traits"][1]                        # the third slot, empty
        label = next(v for v in box.cget("values") if v.startswith("Speed Ter 1"))
        box.set(label)
        box.event_generate("<<ComboboxSelected>>")
        win.update()
        seen["speed_after"] = speed_var.get()           # +3, as the game's trait does
        seen["class"] = parts["class"].cget("text")
        parts["stats"]["Combat"][0].set("70")
        win.update()
        seen["warn"] = parts["stats"]["Combat"][1].cget("text")
        race = parts["race"]
        race.set(next(v for v in race.cget("values") if "Warriors" in v))
        race.event_generate("<<ComboboxSelected>>")
        parts["change"].invoke()

    asked = []
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    monkeypatch.setattr(tk.Toplevel, "wait_window", answer)
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append((text, k.get("yes"))) or True)
    with testing.game_closed():
        window = _open(live, settings, tmp_path)
        try:
            bold = next(c for c in window.snapshot.index.copies if c.asset.kind == "frigate")
            assert editfrigate.edit_frigate(window, bold) is not None
            assert seen["speed_before"] == "3" and seen["speed_after"] == "6"
            assert seen["class"] == "C class"           # 2 good, 1 bad: 3 - 1 - 2... C
            assert "less" in seen["warn"]
            assert asked and "Untested in game" in asked[0][0]
            assert asked[0][1] == "Change the frigate"     # the button: the action
            assert window.held.changes[-1].what == "edit frigate 'Bold'"
            applied(window)
            root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
            after = api.items(root, *PSD, "FleetFrigates")[0]
            assert api.get(after, "TraitIDs")[:3] == ["^COMBAT_PRI", "^FUEL_BAD_1",
                                                      "^SPEED_TER_1"]
            assert api.get(after, "Stats")[0] == 70 and api.get(after, "Stats")[6] == 6
            assert api.get(after, "Race", "AlienRace") == "Warriors"
        finally:
            close(window)


def test_cancel_changes_nothing_and_a_double_click_opens_it(window_world, monkeypatch):
    from nms_savecraft.gui import editfrigate

    from .test_gui import close
    live, settings, tmp_path = window_world
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    monkeypatch.setattr(tk.Toplevel, "wait_window",
                        lambda win, *_a: win.parts["cancel"].invoke())
    with testing.game_closed():
        window = _open(live, settings, tmp_path)
        try:
            bold = next(c for c in window.snapshot.index.copies if c.asset.kind == "frigate")
            assert editfrigate.edit_frigate(window, bold) is None and not window.held
            opened = []
            monkeypatch.setattr(editfrigate, "edit_frigate", lambda app, c: opened.append(c))
            window.pages["assets"]._open(bold)
            assert opened == [bold]
        finally:
            close(window)


def test_change_is_greyed_until_something_differs(window_world, monkeypatch):
    """GGF 2026-12-29: greyed when it cannot do anything."""
    from nms_savecraft.gui import editfrigate

    from .test_gui import close
    live, settings, tmp_path = window_world
    seen = {}

    def answer(win, *_a):
        parts = win.parts
        seen["start"] = parts["change"].instate(["disabled"])
        parts["stats"]["Combat"][0].set("71")
        seen["stat"] = parts["change"].instate(["disabled"])
        parts["stats"]["Combat"][0].set("lots")         # no number: on, to say why
        seen["typo"] = parts["change"].instate(["disabled"])
        parts["cancel"].invoke()
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    monkeypatch.setattr(tk.Toplevel, "wait_window", answer)
    with testing.game_closed():
        window = _open(live, settings, tmp_path)
        try:
            bold = next(c for c in window.snapshot.index.copies if c.asset.kind == "frigate")
            assert editfrigate.edit_frigate(window, bold) is None
        finally:
            close(window)
    assert seen == {"start": True, "stat": False, "typo": False}


def test_without_game_data_change_is_greyed_and_its_traits_stay(window_world, monkeypatch):
    """Review 2026-12-30: with no game data the traits can't be chosen, so they are its own:
    Change stays greyed until something else differs, and a change keeps every trait."""
    from nms_savecraft.gui import editfrigate

    from .test_gui import close
    live, settings, tmp_path = window_world
    seen = {}

    def answer(win, *_a):
        seen["start"] = win.parts["change"].instate(["disabled"])
        win.parts["cancel"].invoke()
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    monkeypatch.setattr(tk.Toplevel, "wait_window", answer)
    with testing.game_closed():
        window = _open(live, settings, tmp_path)
        try:
            import dataclasses
            bold = next(c for c in window.snapshot.index.copies if c.asset.kind == "frigate")
            window.snapshot = dataclasses.replace(window.snapshot, data=None)
            editfrigate.edit_frigate(window, bold)
        finally:
            close(window)
    assert seen == {"start": True}
