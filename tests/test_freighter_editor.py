"""Edit freighter... (a tester's idea): its name, its class and its two base stats, as the game
keeps them: the class
on its three inventories, the stats its seed rolls for the class (an old value kept only inside
the new range and above the roll), the supercharged slots above a lower class's count
kept and said, the slot cap of the class said. Made-up saves and game data in temp folders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import freightereditor as fe
from nms_savecraft import gamedata, upgrades
from nms_savecraft.edits import EditError

FREIGHTER = "MODELS/COMMON/SPACECRAFT/FREIGHTERS/CAPITALFREIGHTER/CAPITALFREIGHTER_PROC.SCENE.MBIN"
#: The default save's freighter seed, and its known rolls.
SEED = 0xF589FBA8
ROLLS = {"C": (11.275782585144043, 6.0628204345703125),
         "B": (14.81025505065918, 15.62535572052002),
         "A": (50.689456939697266, 31.25071144104004),
         "S": (70.689453125, 51.250709533691406)}
#: ShipBaseStatsData.Freighter, its stat ranges.
RANGES = {"C": ((7.0, 15.0), (1.0, 10.0)), "B": ((10.0, 19.0), (10.0, 20.0)),
          "A": ((40.0, 60.0), (20.0, 40.0)), "S": ((60.0, 80.0), (40.0, 60.0))}
CAPS = {"C": (60, 30), "B": (80, 40), "A": (100, 50), "S": (120, 60)}
PSD = ("BaseContext", "PlayerStateData")


def tables(limits: bool = True) -> dict:
    per = {c: {"BaseStats": [
        {"BaseStatID": "FREI_HYPERDRIVE", "Min": h[0], "Max": h[1], "MinFixedAdd": 0.0,
         "MaxFixedAdd": 0.0},
        {"BaseStatID": "FREI_FLEET", "Min": f[0], "Max": f[1], "MinFixedAdd": 0.0,
         "MaxFixedAdd": 0.0}]} for c, (h, f) in RANGES.items()}
    out = {"rules.inventory": {
        "ShipBaseStatsData": {"game": {"Freighter": {"BaseStatsPerClass": per}}},
        "ShipInventoryMaxUpgradeSize": {"game": {"Freighter": {
            "MaxInventoryCapacity": {c: g for c, (g, _t) in CAPS.items()},
            "MaxTechInventoryCapacity": {c: t for c, (_g, t) in CAPS.items()},
            "MaxCargoInventoryCapacity": {c: 0 for c in CAPS}}}}}}
    if limits:
        out["rules.inventory_limits"] = {
            f"Freighter.{c}.{f}": {"max_width": 10,
                                   "max_height": 12 if f == "FreighterInventory" else 6,
                                   "max_slots": n, "size_type": None, "confidence": "confirmed"}
            for c, caps in CAPS.items()
            for f, n in zip(("FreighterInventory", "FreighterInventory_TechOnly"), caps)}
    return out


def game_data(root: Path, limits: bool = True) -> gamedata.GameData:
    shards = {}
    for name, records in tables(limits).items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return game_data(tmp_path / "nmsdata")


def inventory(cls, values, slots=0, bonus=0, other=0):
    special = [{"Type": {"InventorySpecialSlotType": "TechBonus"}, "Index": {"X": i, "Y": 0}}
               for i in range(bonus)]
    special += [{"Type": {"InventorySpecialSlotType": "BlockedByBrokenTech"},
                 "Index": {"X": i, "Y": 1}} for i in range(other)]
    return {"Slots": [], "ValidSlotIndices": [{"X": i % 10, "Y": i // 10} for i in range(slots)],
            "Class": {"InventoryClass": cls},
            "BaseStatValues": [{"BaseStatID": f"^{sid}", "Value": v} for sid, v in values],
            "SpecialSlots": special, "Width": 10, "Height": 12}


S_VALUES = (("FREI_HYPERDRIVE", 75.0), ("FREI_FLEET", 55.0))


def plain_save(cls="S", values=S_VALUES, name="Ark", slots=(120, 60), bonus=4, seed=SEED,
               cargo=None):
    psd = {"CurrentFreighter": {"Filename": FREIGHTER, "Seed": [True, f"0x{seed:016X}"]},
           "PlayerFreighterName": name,
           "FreighterInventory": inventory(cls, values, slots[0]),
           "FreighterInventory_TechOnly": inventory(cls, values, slots[1], bonus, other=1),
           "FreighterInventory_Cargo": inventory(cls, values if cargo is None else cargo),
           "ShipOwnership": [], "PrimaryShip": 0}
    return {"CommonStateData": {"SaveName": "Run"}, "BaseContext": {"PlayerStateData": psd}}


def save(**kw):
    return testing.obfuscated(plain_save(**kw))


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def node(root, *path):
    out = root
    for step in path:
        out = api.get(out, step) if isinstance(step, str) else out[step]
    return out


def stats_of(root, field):
    return [(str(api.get(r, "BaseStatID")).lstrip("^"), api.get(r, "Value"))
            for r in api.items(node(root, *PSD, field), "BaseStatValues")]


def bonus_of(root):
    return [(api.get(s, "Index", "X"), api.get(s, "Index", "Y"))
            for s in api.items(node(root, *PSD, "FreighterInventory_TechOnly"), "SpecialSlots")
            if api.get(s, "Type", "InventorySpecialSlotType") == "TechBonus"]


# --- what it reads ------------------------------------------------------------------------------

def test_it_reads_the_freighter_s_name_class_stats_slots_and_supercharged_slots(data):
    fr = fe.read(save(), "base", data)
    assert (fr.model, fr.seed, fr.name, fr.cls) == (FREIGHTER, SEED, "Ark", "S")
    assert [(s.sid, s.words, s.value, s.low, s.high) for s in fr.stats] == [
        ("FREI_HYPERDRIVE", "Hyperdrive", 75.0, 60.0, 80.0),
        ("FREI_FLEET", "Fleet coordination", 55.0, 40.0, 60.0)]
    assert fr.slots == {"FreighterInventory": 120, "FreighterInventory_TechOnly": 60}
    assert fr.supercharged == 4


def test_the_roll_is_the_known_one(data):
    fr = fe.read(save(), "base", data)
    for cls, (hyper, fleet) in ROLLS.items():
        assert [s.value for s in fe.rolled(fr, cls, data)] == [hyper, fleet], cls


def test_a_save_with_no_freighter_says_so(data):
    root = plain_save()
    root["BaseContext"]["PlayerStateData"]["CurrentFreighter"]["Filename"] = ""
    with pytest.raises(EditError, match="no freighter"):
        fe.read(testing.obfuscated(root), "base", data)


# --- the class ------------------------------------------------------------------------------------

def test_a_lower_class_is_written_on_all_three_its_roll_and_supercharged_slots_kept(data):
    """The game takes the supercharged slots above a lower class's count away; Savecraft keeps
    them (the game's count is only a warning)."""
    root = save()
    fr = fe.read(root, "base", data)
    edit = fe.edit(root, fr, fe.Wanted(cls="C"), data=data)
    after = applied(root, edit)
    for f in fe.FIELDS:
        assert node(after, *PSD, f, "Class", "InventoryClass") == "C"
        # the old values are above C's range: the roll
        assert stats_of(after, f) == [("FREI_HYPERDRIVE", ROLLS["C"][0]),
                                      ("FREI_FLEET", ROLLS["C"][1])]
    assert bonus_of(after) == [(0, 0), (1, 0), (2, 0), (3, 0)]     # all 4 kept
    other = api.items(node(after, *PSD, "FreighterInventory_TechOnly"), "SpecialSlots")
    assert len(other) == 5                                  # the broken-tech mark stays
    assert edit.what == "edit freighter 'Ark': class C"
    # the action first, its button names it (not "Put it in?")
    assert edit.ask.startswith("Make it C class? " + fe.UNTESTED)
    assert fe.action(fr, fe.Wanted(cls="C")) == "Make it C class"
    assert ("The game itself gives a C-class freighter 1 supercharged slot; it keeps its 4."
            in edit.ask)
    assert "become ordinary" not in edit.ask
    assert ("Its general inventory has 120 slots, more than the 60 the game sells a C-class "
            "freighter") in edit.ask
    assert "Its technology inventory has 60 slots, more than the 30" in edit.ask
    assert "Put it in?" not in edit.ask


def test_a_higher_class_rolls_its_stats_and_leaves_its_new_supercharged_slots_to_the_game(data):
    root = save(cls="C", values=(("FREI_HYPERDRIVE", 12.0), ("FREI_FLEET", 9.0)),
                slots=(60, 30), bonus=1)
    fr = fe.read(root, "base", data)
    edit = fe.edit(root, fr, fe.Wanted(cls="S"), data=data)
    after = applied(root, edit)
    assert stats_of(after, "FreighterInventory_Cargo") == [
        ("FREI_HYPERDRIVE", ROLLS["S"][0]), ("FREI_FLEET", ROLLS["S"][1])]
    assert bonus_of(after) == [(0, 0)]                      # the game adds them at its load
    assert "supercharged" not in edit.ask and "more than" not in edit.ask


def test_an_old_value_inside_the_new_range_and_above_the_roll_is_kept(data):
    """max(old, roll) inside the new range; above its Max, the roll."""
    root = save(values=(("FREI_HYPERDRIVE", 55.0), ("FREI_FLEET", 45.0)))
    fr = fe.read(root, "base", data)
    chosen = fe.as_chosen(fr, fe.Wanted(cls="A"), data)
    assert [s.value for s in chosen.stats] == [55.0, ROLLS["A"][1]]
    assert [(s.low, s.high) for s in chosen.stats] == list(RANGES["A"])
    after = applied(root, fe.edit(root, fr, fe.Wanted(cls="A"), data=data))
    assert stats_of(after, "FreighterInventory") == [("FREI_HYPERDRIVE", 55.0),
                                                     ("FREI_FLEET", ROLLS["A"][1])]


def test_a_stat_typed_over_a_new_class_is_laid_into_all_three(data):
    root = save()
    fr = fe.read(root, "base", data)
    edit = fe.edit(root, fr, fe.Wanted(cls="A", stats={"FREI_FLEET": 39.0}), data=data)
    for f in fe.FIELDS:
        assert stats_of(applied(root, edit), f)[1] == ("FREI_FLEET", 39.0)
    assert edit.what == "edit freighter 'Ark': class A, fleet coordination 39"


def test_the_slot_cap_comes_from_the_game_data_s_older_table_too(tmp_path):
    data = game_data(tmp_path / "older", limits=False)
    assert fe.caps(data, "B") == {"FreighterInventory": 80, "FreighterInventory_TechOnly": 40}
    assert fe.caps(None, "B") == {}


def test_no_class_without_the_game_data_s_stats():
    root = save()
    fr = fe.read(root, "base", None)
    assert fe.class_why(fr, None)
    with pytest.raises(EditError, match="class cannot be changed"):
        fe.edit(root, fr, fe.Wanted(cls="C"), data=None)


# --- stats ----------------------------------------------------------------------------------------

def test_a_stat_typed_goes_into_all_three_and_is_asked_about(data):
    root = save()
    fr = fe.read(root, "base", data)
    edit = fe.edit(root, fr, fe.Wanted(stats={"FREI_HYPERDRIVE": 78.0}), data=data)
    after = applied(root, edit)
    for f in fe.FIELDS:
        assert stats_of(after, f) == [("FREI_HYPERDRIVE", 78.0), ("FREI_FLEET", 55.0)]
    assert edit.ask == "Set these stats? " + fe.UNTESTED
    assert fe.action(fr, fe.Wanted(stats={"FREI_HYPERDRIVE": 78.0})) == "Set these stats"
    assert node(after, *PSD, "FreighterInventory", "Class", "InventoryClass") == "S"


def test_a_stat_below_its_roll_or_outside_its_range_is_warned(data):
    root = save()
    fr = fe.read(root, "base", data)
    low = fe.edit(root, fr, fe.Wanted(stats={"FREI_HYPERDRIVE": 65.0}), data=data).ask
    assert "Hyperdrive 65 is below 70.7, what its seed rolls: the game raises it to that " \
           "when it loads the save" in low
    high = fe.edit(root, fr, fe.Wanted(stats={"FREI_FLEET": 999.0}), data=data).ask
    assert ("Fleet coordination 999 is outside 40 to 60: the range the game rolls for an "
            "S-class freighter (a value above it is kept)") in high


def test_a_stat_missing_from_one_inventory_is_added_to_it(data):
    root = save(cargo=(("FREI_HYPERDRIVE", 75.0),))
    fr = fe.read(root, "base", data)
    after = applied(root, fe.edit(root, fr, fe.Wanted(stats={"FREI_FLEET": 50.0}), data=data))
    assert stats_of(after, "FreighterInventory_Cargo") == [("FREI_HYPERDRIVE", 75.0),
                                                           ("FREI_FLEET", 50.0)]


# --- the name -------------------------------------------------------------------------------------

def test_a_name_is_set_as_rename_sets_it_and_asks_nothing(data):
    root = save()
    fr = fe.read(root, "base", data)
    edit = fe.edit(root, fr, fe.Wanted(name=" Haven "), data=data)
    assert node(applied(root, edit), *PSD, "PlayerFreighterName") == "Haven" and not edit.ask
    assert edit.what == "edit freighter 'Ark': the name 'Haven'"
    cleared = fe.edit(root, fr, fe.Wanted(name=""), data=data)
    assert node(applied(root, cleared), *PSD, "PlayerFreighterName") == ""
    with pytest.raises(EditError, match="at most 31"):
        fe.edit(root, fr, fe.Wanted(name="x" * 40), data=data)
    assert not fe.changed(fr, fe.Wanted(name="Ark", cls="S"))


# --- refusals -------------------------------------------------------------------------------------

def test_nothing_chosen_changes_nothing_and_another_freighter_is_refused(data):
    root = save()
    fr = fe.read(root, "base", data)
    with pytest.raises(EditError, match="Nothing"):
        fe.edit(root, fr, fe.Wanted(name="Ark"), data=data)
    with pytest.raises(EditError, match="changed since the list was read"):
        fe.edit(save(seed=0x1234), fr, fe.Wanted(cls="C"), data=data)


def test_the_roll_follows_the_upgrades_roll(data):
    fr = fe.read(save(), "base", data)
    rows = upgrades._stats(data, "ShipBaseStatsData", "Freighter", "B")
    assert [v for _s, v in upgrades.roll(upgrades.Rng(SEED), rows)] == [
        s.value for s in fe.rolled(fr, "B", data)]
