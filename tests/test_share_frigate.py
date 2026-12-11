"""Share a frigate as a file (roadmap phase 9): exported from one save, imported onto the end
of another save's fleet, which needs a freighter for it to join. A frigate's entry holds no
ownership data (60 real frigates, 2026-11-10)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError


def frigate(name, cls="Combat"):
    return {"CustomName": name, "DamageTaken": 0, "ForcedTraitsSeed": [True, "0x1"],
            "FrigateClass": {"FrigateClass": cls}, "HomeSystemSeed": [True, "0x2"],
            "InventoryClass": {"InventoryClass": "C"}, "NumberOfTimesDamaged": 0,
            "Race": {"AlienRace": "Traders"}, "RepairsMade": 0, "ResourceSeed": [True, "0x3"],
            "Stats": [1] * 11, "TimeOfLastIncomeCollection": 0, "TotalNumberOfExpeditions": 0,
            "TotalNumberOfFailedEvents": 0, "TotalNumberOfSuccessfulEvents": 0,
            "TraitIDs": ["^COMBAT_GOOD_1", "^", "^", "^", "^"]}


def save(fleet, freighter="MODELS/FREIGHTER_PROC.SCENE.MBIN"):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"CurrentFreighter": {"Filename": freighter, "Seed": [True, "0x9"]},
                            "FleetFrigates": fleet, "FleetExpeditions": []}}})


def the_frigate(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "frigate" and a.name == name)


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def test_a_frigate_goes_to_a_file_and_onto_the_end_of_another_fleet():
    source, target = save([frigate("Bold")]), save([frigate("Mine", "Mining")])
    data = share.export_asset(source, the_frigate(source, "Bold"), 4234)
    assert json.loads(data)["kind"] == "frigate" and json.loads(data)["version"] == 3
    shared = share.read_shared(data)
    after = applied(target, share.import_asset(shared, target))
    fleet = api.items(after, "BaseContext", "PlayerStateData", "FleetFrigates")
    assert [api.get(f, "CustomName") for f in fleet] == ["Mine", "Bold"]
    assert share.file_name(the_frigate(source, "Bold")) == "frigate-Bold.scf"


def test_a_frigate_file_needs_a_freighter_to_join():
    source = save([frigate("Bold")])
    shared = share.read_shared(share.export_asset(source, the_frigate(source, "Bold"), 4234))
    with pytest.raises(EditError, match="no freighter"):
        share.import_asset(shared, save([frigate("Mine")], freighter=""))


def test_a_frigate_file_of_another_shape_is_refused():
    source = save([frigate("Bold")])
    doc = json.loads(share.export_asset(source, the_frigate(source, "Bold"), 4234))
    doc["entry"][next(iter(testing.obfuscated({"Extra": 0})))] = 1
    shared = share.read_shared(json.dumps(doc).encode("ascii"))
    with pytest.raises(EditError, match="shape|field"):
        share.import_asset(shared, save([frigate("Mine")]))
