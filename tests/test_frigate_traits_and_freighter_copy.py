"""Frigate traits and the freighter copy, each a test that failed before its fix. Made-up saves and game data only."""
from __future__ import annotations

import json

from nms_save_vault.core import api

from nms_savecraft import copies, frigates, gamedata
from nms_savecraft.edits import EditError

from . import test_freighter_copy as fc
from . import test_frigate_traits as ft


def _data(tmp_path, texts):
    """Game data with the traits of test_frigate_traits and the text ``texts`` (plus the
    traits' own names)."""
    records = {tid: {"beneficial": "Negative" not in strength, "game": {
        "ID": tid, "DisplayName": f"NAME_{tid}", "FrigateStatType": stat, "Strength": strength,
        "ChanceOfBeingOffered": chances}} for tid, (stat, strength, chances) in ft.TRAITS.items()}
    all_texts = {f"NAME_{t}": t.replace("_", " ").title() for t in ft.TRAITS}
    all_texts.update(texts)
    shards = {}
    for name, recs in (("assets.frigate_traits", records), ("text.english", all_texts)):
        shard = f"tables/{name}/t.json"
        (tmp_path / shard).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / shard).write_text(json.dumps({"format": 1, "table": name, "records": recs}),
                                      encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (tmp_path / "sets" / "200").mkdir(parents=True)
    (tmp_path / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.14", "base_versions": [4234]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(tmp_path, "200")


def _speed(data):
    return frigates.known(data)["SPEED_TER_1"]


# --- frigate traits -------------------------------------------------------------------------

def test_trait_label_shows_the_raw_stat_text_id_when_the_text_is_missing(tmp_path):
    """frigates.label falls back to ``trait.stat`` only when data.text is empty, but data.text
    gives the bare id for a missing text. The unpacked game data (set
    26540391) has none of the FLEET_TRAIT_*_NAME texts, so every trait in the window reads
    "Local Time Dilator (+1 FLEET_TRAIT_SPEED_NAME)"."""
    data = _data(tmp_path, {})                      # as the real export: no stat-name texts
    shown = frigates.label(_speed(data), data)
    assert "FLEET_TRAIT_SPEED_NAME" not in shown, shown


def test_trait_label_shows_the_game_s_template_and_the_wrong_sign(tmp_path):
    """The game's stat texts are templates ("%AMOUNT%% Expedition Duration", nms_loc4_english),
    and Speed / FuelCapacity have StatDisplaysPositive false: a speed
    trait is shown as a cut in expedition duration. Savecraft shows the literal template and
    "+3"."""
    data = _data(tmp_path, {"FLEET_TRAIT_SPEED_NAME": "%AMOUNT%% Expedition Duration"})
    shown = frigates.label(_speed(data), data)
    assert "%AMOUNT%" not in shown, shown
    assert "+3" not in shown, shown


def test_a_trait_after_an_empty_slot_is_dropped_but_its_stats_value_stays(tmp_path):
    """The game's loader fills every slot i < min(5, len(TraitIDs)), also after an empty one
    (this matches the game's own behaviour); an unknown id loads empty and is saved empty, so a trait
    after a gap is still on the frigate with its value in Stats. traits_now/set_traits read only
    up to the first gap, then write the list packed without it: COMBAT_SEC_1 (+2 Combat) is gone
    and its +2 stays in Stats."""
    data = _data(tmp_path, {"FLEET_TRAIT_SPEED_NAME": "Speed"})
    node = ft.frigate(["COMBAT_PRI"], stats=[22, 1, 2, 0, 10, 0, 3, 0, 0, 0, 0])
    node["TraitIDs"] = ["^COMBAT_PRI", "^", "^COMBAT_SEC_1", "^", "^"]   # +2 combat in 22
    root = ft.save(node)
    try:
        edit = frigates.set_traits(root, ft.the_frigate(root), ["COMBAT_PRI", "SPEED_TER_1"],
                                   data)
    except EditError:
        return                                      # refusing it would be right too
    entry = ft.after(root, edit)
    ids = api.get(entry, "TraitIDs")
    if "^COMBAT_SEC_1" not in ids:
        assert api.get(entry, "Stats")[0] == 20, (ids, api.get(entry, "Stats"))


# --- freighter copy ---------------------------------------------------------------------------

def test_freighter_copy_deletes_the_target_s_egg_item_and_orphans_its_egg():
    """The freighter is an egg home (copies._EGG_HOMES; Savecraft itself puts eggs there).
    copy_freighter checks only the source for egg items, then replaces the target's three
    freighter inventories: the target's ^EGG1 is deleted while Eggs[0] stays filled, an orphan
    that holds one of the 18 egg slots forever."""
    target_psd = fc.psd(fc.FREIGHTER, "Home", 7, fc.MINE)
    target_psd["FreighterInventory"]["Slots"].append(
        {"Id": "^EGG1", "Amount": 1, "Index": {"X": 1, "Y": 0},
         "Type": {"InventoryType": "Product"}, "MaxAmount": 1})
    target_psd["Eggs"] = [{"CustomName": "Pip", "SpeciesSeed": 5, "GenusSeed": 6,
                           "BirthTime": 9, "HasBeenSummoned": False}]
    source, target = fc.save(fc.psd(fc.CAPITAL, "Ark", 40, fc.THEIRS)), fc.save(target_psd)
    try:
        edit = copies.copy_asset(source, fc.freighter(source), target)
    except EditError:
        return                                      # refusing it would be right
    after = fc.applied(target, edit)
    assert 1 in copies._egg_items(after), "the target's egg item ^EGG1 is gone, Eggs[0] stays"


def test_freighter_copy_leaves_the_target_s_freighter_workers_on_no_base():
    """A hired freighter worker names its base by BaseUA = that base's GalacticAddress.
    The copy moves the target's FreighterBase to the source
    freighter's packed address and leaves NPCWorkers alone: the worker names no base."""
    worker = {"HiredWorker": True, "FreighterBase": True, "BaseUA": 1,      # its FreighterBase ga
              "BaseOffset": [0, 0, 0, 0]}
    target = fc.save(fc.psd(fc.FREIGHTER, "Home", 7, fc.MINE, workers=[worker]))
    source = fc.save(fc.psd(fc.CAPITAL, "Ark", 40, fc.THEIRS))
    after = fc.P(fc.applied(target, copies.copy_asset(source, fc.freighter(source), target)))
    base = next(b for b in api.items(after, "PersistentPlayerBases")
                if api.get(b, "BaseType", "PersistentBaseTypes") == "FreighterBase")
    ga = api.get(base, "GalacticAddress")
    for w in api.items(after, "NPCWorkers"):
        if api.get(w, "FreighterBase") is True and api.get(w, "HiredWorker") is True:
            assert api.get(w, "BaseUA") == ga, (api.get(w, "BaseUA"), ga)


def test_freighter_copy_takes_whatever_freighter_the_source_has_now():
    """Every other copy finds the asset as listed (edits.find) and refuses when the save no
    longer holds it. copy_freighter never does: when the source's freighter changed since the
    list was read (a held freighter copy into it, or the game bought another), the copy
    silently takes the other freighter."""
    p = fc.psd(fc.FREIGHTER, "Ark", 40, fc.THEIRS)
    listed = fc.freighter(fc.save(p))               # the one the user picked
    p["CurrentFreighter"] = {"Filename": fc.CAPITAL, "Seed": [True, "0x77"]}
    p["PlayerFreighterName"] = "Other"
    source, target = fc.save(p), fc.save(fc.psd(fc.FREIGHTER, "Home", 7, fc.MINE))
    try:
        edit = copies.copy_asset(source, listed, target)
    except EditError:
        return
    after = fc.P(fc.applied(target, edit))
    raise AssertionError(f"copied {api.get(after, 'PlayerFreighterName')!r} "
                         f"({api.get(after, 'CurrentFreighter', 'Filename')}) for the listed 'Ark'")
