"""A frigate's traits set, as the game does it: the game adds
a trait's value to Stats when the trait goes on and takes it off when it comes off, recomputes
InventoryClass from the traits on load (clamp(good - bad - 2, 0, 3)), treats the first empty
slot as the end of the list, and never gives one trait twice. Made-up saves and game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import frigates, gamedata
from nms_savecraft.edits import EditError

TRAITS = {
    "COMBAT_PRI": ("Combat", "Primary", {"Combat": 0}),
    "COMBAT_SEC_1": ("Combat", "SecondarySmall", {"Combat": 5, "Mining": 5}),
    "SPEED_TER_1": ("Speed", "TertiaryLarge", {"Combat": 5}),
    "COMBAT_BAD_2": ("Combat", "NegativeMedium", {"Combat": 0, "Mining": 5}),
    "FUEL_BAD_1": ("FuelBurnRate", "NegativeSmall", {"Combat": 5}),
    "MINING_SEC_1": ("Mining", "SecondaryMedium", {"Combat": 5}),
    "NORMANDY_1": ("Stealth", "TertiaryMedium", {"Normandy": 5}),
}


@pytest.fixture
def data(tmp_path):
    records = {tid: {"beneficial": "Negative" not in strength, "game": {
        "ID": tid, "DisplayName": f"NAME_{tid}", "FrigateStatType": stat, "Strength": strength,
        "ChanceOfBeingOffered": chances}} for tid, (stat, strength, chances) in TRAITS.items()}
    texts = {f"NAME_{t}": t.replace("_", " ").title() for t in TRAITS}
    texts.update({"FLEET_TRAIT_COMBAT_NAME": "Combat", "FLEET_TRAIT_SPEED_NAME": "Speed",
                  "FLEET_TRAIT_FUEL_NAME": "Fuel burn rate", "FLEET_TRAIT_MINING_NAME": "Mining"})
    shards = {}
    for name, recs in (("assets.frigate_traits", records), ("text.english", texts)):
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


def frigate(traits, stats=None, cls="Combat", inv="B", forced=False):
    return {"CustomName": "Bold", "DamageTaken": 0,
            "ForcedTraitsSeed": [forced, "0x1" if forced else "0x0"],
            "FrigateClass": {"FrigateClass": cls}, "HomeSystemSeed": [True, "0x2"],
            "InventoryClass": {"InventoryClass": inv}, "NumberOfTimesDamaged": 0,
            "Race": {"AlienRace": "Traders"}, "RepairsMade": 0, "ResourceSeed": [True, "0x3"],
            "Stats": stats or [20, 1, 2, 0, 10, 0, 3, 0, 0, 0, 0],
            "TimeOfLastIncomeCollection": 0, "TotalNumberOfExpeditions": 9,
            "TotalNumberOfFailedEvents": 0, "TotalNumberOfSuccessfulEvents": 0,
            "TraitIDs": [f"^{t}" for t in traits] + ["^"] * (5 - len(traits))}


def save(*fleet):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"CurrentFreighter": {"Filename": "F.SCENE.MBIN",
                                                 "Seed": [True, "0x9"]},
                            "FleetFrigates": list(fleet), "FleetExpeditions": []}}})


def the_frigate(root):
    return next(a for a in api.assets_of(root) if a.kind == "frigate")


def after(root, edit):
    out = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    return api.items(out, "BaseContext", "PlayerStateData", "FleetFrigates")[0]


def test_a_trait_swap_moves_stats_by_the_difference_and_the_class_follows(data):
    root = save(frigate(["COMBAT_PRI", "COMBAT_SEC_1", "FUEL_BAD_1"]))
    edit = frigates.set_traits(root, the_frigate(root),
                               ["COMBAT_PRI", "COMBAT_SEC_1", "SPEED_TER_1", "MINING_SEC_1"], data)
    entry = after(root, edit)
    assert api.get(entry, "TraitIDs") == ["^COMBAT_PRI", "^COMBAT_SEC_1", "^SPEED_TER_1",
                                          "^MINING_SEC_1", "^"]
    stats = api.get(entry, "Stats")
    # FUEL_BAD_1 off (burn rate -1), SPEED_TER_1 on (speed +3), MINING_SEC_1 on (mining +4)
    assert stats == [20, 1, 6, 0, 9, 0, 6, 0, 0, 0, 0]
    assert api.get(entry, "InventoryClass", "InventoryClass") == "A"     # 4 good, 0 bad
    assert "Bold" in edit.what


def test_the_class_counts_a_bad_trait_against_the_good_ones(data):
    root = save(frigate(["COMBAT_PRI"], inv="C"))
    edit = frigates.set_traits(root, the_frigate(root), [
        "COMBAT_PRI", "COMBAT_SEC_1", "SPEED_TER_1", "MINING_SEC_1", "FUEL_BAD_1"], data)
    assert api.get(after(root, edit), "InventoryClass", "InventoryClass") == "B"   # 4-1-2 = 1


@pytest.mark.parametrize("wanted, match", [
    (["COMBAT_PRI", "COMBAT_SEC_1", "COMBAT_SEC_1"], "twice"),
    (["COMBAT_SEC_1"], "first"),                                    # the primary stays first
    (["COMBAT_PRI", "NOT_A_TRAIT"], "know"),
    (["COMBAT_PRI", "COMBAT_SEC_1", "SPEED_TER_1", "MINING_SEC_1", "FUEL_BAD_1",
      "COMBAT_BAD_2"], "five"),
    (["COMBAT_PRI", "COMBAT_SEC_1"], "already"),                    # nothing changes
])
def test_what_the_game_never_holds_is_refused(data, wanted, match):
    root = save(frigate(["COMBAT_PRI", "COMBAT_SEC_1"]))
    with pytest.raises(EditError, match=match):
        frigates.set_traits(root, the_frigate(root), wanted, data)


def test_a_frigate_of_a_class_with_fixed_traits_is_not_changed(data):
    root = save(frigate(["NORMANDY_1"], cls="Normandy"))
    with pytest.raises(EditError, match="fixed"):
        frigates.set_traits(root, the_frigate(root), ["NORMANDY_1", "SPEED_TER_1"], data)


def test_the_choices_are_what_the_game_offers_its_class_and_what_it_has(data):
    root = save(frigate(["COMBAT_PRI", "COMBAT_BAD_2"]))
    now = frigates.traits_now(root, the_frigate(root), data)
    assert [t.id for t in now.traits] == ["COMBAT_PRI", "COMBAT_BAD_2"]
    ids = [t.id for t in now.choices]
    assert set(ids) == {"COMBAT_SEC_1", "SPEED_TER_1", "FUEL_BAD_1", "MINING_SEC_1",
                        "COMBAT_BAD_2"}                     # it has the bad one: kept choosable
    assert "COMBAT_PRI" not in ids and "NORMANDY_1" not in ids
    speed = next(t for t in now.choices if t.id == "SPEED_TER_1")
    assert frigates.label(speed, data) == "Speed Ter 1 (-3 expedition time)"
    fuel = next(t for t in now.choices if t.id == "FUEL_BAD_1")
    assert frigates.label(fuel, data) == "Fuel Bad 1 (+1 fuel used)"
    # the game's word: a mining trait shows "+4 Industry", its stat "Industrial" (as the
    # game's fleet screen shows it)
    mining = next(t for t in now.choices if t.id == "MINING_SEC_1")
    assert frigates.label(mining, data).endswith("(+4 industry)")


def test_empty_slots_in_the_middle_are_closed_up(data):
    root = save(frigate(["COMBAT_PRI"]))
    edit = frigates.set_traits(root, the_frigate(root),
                               ["COMBAT_PRI", "", "SPEED_TER_1", ""], data)
    assert api.get(after(root, edit), "TraitIDs")[:3] == ["^COMBAT_PRI", "^SPEED_TER_1", "^"]


@pytest.fixture
def window_world(tmp_path, data):
    """A live folder with one save holding a frigate, and game data with the traits, of the
    tests' game version."""
    import shutil
    from nms_savecraft import config
    root = tmp_path / "nmsdata"
    shutil.copytree(data.root, root)
    meta = root / "sets" / "200" / "set.json"
    set_json = json.loads(meta.read_text(encoding="utf-8"))
    set_json["game"]["base_versions"] = [4233]
    meta.write_text(json.dumps(set_json), encoding="utf-8")
    live = tmp_path / "st_76561198000000001"
    plain = {"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "CurrentFreighter": {"Filename": "F.SCENE.MBIN", "Seed": [True, "0x9"]},
        "FleetFrigates": [frigate(["COMBAT_PRI", "FUEL_BAD_1"])], "FleetExpeditions": []}}}
    testing.write_steam_save(live, 1, plain, name="S", saved_at=1_790_000_001)
    api.create_vault(tmp_path / "vault")
    return live, config.Settings(game_data=str(root)), tmp_path


def _open(live, settings, tmp_path):
    from .test_gui import open_app, pump
    window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                      history=False, watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def writer_root(window, copy):
    from nms_savecraft import writer
    return writer.root_now(window.held, copy.place)
