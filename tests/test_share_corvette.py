"""Share a corvette as a file, ``.scv``: its ship entry, colour flag and look,
and its interior (the base record naming its ship slot) without any ownership data. Put into
a save, it takes a free ship slot; its interior names that slot and is made the target
player's own in the core (``api.owned``: the ids never reach Savecraft), made at import."""
from __future__ import annotations

import json
import time

import pytest
from nms_save_vault.core import testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_corvettes import (
    CORVETTE,
    MINE,
    SEED,
    THEIRS,
    K,
    applied,
    base,
    hall,
    interiors,
    owner,
    psd,
    save,
    ship,
    source_save,
    target_save,
)


def exported(source=None):
    source = source or testing.obfuscated(source_save())
    return share.export_asset(source, hall(source), 4234)


def test_a_corvette_goes_to_a_file_with_its_interior_and_no_ownership_data():
    data = exported()
    doc = json.loads(data)
    assert (doc["kind"], doc["version"], doc["name"]) == ("corvette", 4, "Hall")
    assert share.VERSION >= 4 and share.SUFFIXES["corvette"] == ".scv"
    inside = doc["interior"]
    assert len(inside[K("Objects")]) == 7 and inside[K("UserData")] == 1
    for name in ("Owner", "LastEditedById", "LastEditedByUsername", "RID"):
        assert K(name) not in inside
    for word in ("1001", "L1"):                     # the source player's ids, nowhere
        assert word not in data.decode("ascii")
    source = testing.obfuscated(source_save())
    assert share.file_name(hall(source)) == "corvette-Hall.scv"


def test_a_corvette_file_puts_the_corvette_and_its_interior_into_a_free_slot_owned_there():
    shared = share.read_shared(exported())
    target = testing.obfuscated(target_save())
    before = int(time.time())
    edit = share.import_asset(shared, target)
    assert edit.what == "put 'Hall' in from a file"
    after = applied(target, edit)
    assert hall(after).index == 1
    (inside,) = interiors(after)
    assert inside[K("UserData")] == 1 and len(inside[K("Objects")]) == 7
    made = owner(inside)
    assert {k: made[k] for k in ("UID", "LID", "USN", "PTK")} == MINE
    assert before <= made["TS"] <= int(time.time()) + 1       # made now, in this save
    assert (inside[K("LastEditedById")], inside[K("RID")]) == ("", "")
    assert len(psd(after)[K("PersistentPlayerBases")]) == 3


def test_an_interior_left_behind_on_the_free_slot_is_replaced_not_doubled():
    shared = share.read_shared(exported())
    target = testing.obfuscated(target_save([base("HomePlanetBase", MINE),
                                             base("PlayerShipBase", MINE, 1, parts=2)]))
    after = applied(target, share.import_asset(shared, target))
    (inside,) = interiors(after)
    assert len(inside[K("Objects")]) == 7 and len(psd(after)[K("PersistentPlayerBases")]) == 2


def test_a_save_with_no_base_of_its_player_takes_no_corvette_file():
    shared = share.read_shared(exported())
    with pytest.raises(EditError, match="no base of yours"):
        share.import_asset(shared, testing.obfuscated(target_save([])))


def test_an_interior_of_another_shape_than_the_save_keeps_bases_in_is_refused():
    doc = json.loads(exported())
    doc["interior"][K("Extra")] = 1
    shared = share.read_shared(json.dumps(doc).encode("ascii"))
    with pytest.raises(EditError, match="interior"):
        share.import_asset(shared, testing.obfuscated(target_save()))


@pytest.mark.parametrize("damage", [
    lambda d: d.pop("interior"),
    lambda d: d.update(interior=[]),
    lambda d: d["interior"].pop(K("BaseType")),
    lambda d: d["interior"][K("BaseType")].update({K("PersistentBaseTypes"): "HomePlanetBase"}),
])
def test_a_corvette_file_without_a_sound_interior_is_refused(damage):
    doc = json.loads(exported())
    damage(doc)
    with pytest.raises(EditError, match="damaged|interior"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_a_corvette_file_with_ownership_data_is_refused():
    doc = json.loads(exported())
    doc["interior"][K("Owner")] = {K("UID"): "1001"}
    with pytest.raises(EditError, match="ownership"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_only_a_corvette_file_carries_an_interior():
    source = testing.obfuscated(save("S", [ship("Swift"), ship("Hall", CORVETTE, SEED)],
                                     [base("PlayerShipBase", THEIRS, 1)]))
    swift = next(a for a in __import__("nms_save_vault.core.api", fromlist=["x"]).assets_of(source)
                 if a.kind == "ship")
    doc = json.loads(share.export_asset(source, swift, 4234))
    assert "interior" not in doc and doc["version"] == 1
    doc["interior"] = json.loads(exported())["interior"]
    with pytest.raises(EditError, match="damaged"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_an_object_that_carries_a_message_goes_in_though_the_save_has_none_yet():
    """A sign or message module in a base keeps its text in
    `Message`, a field only such objects have; a save with none of them still takes it."""
    source = testing.obfuscated(source_save())
    hall_ = next(b for b in psd(source)[K("PersistentPlayerBases")]
                 if b[K("BaseType")][K("PersistentBaseTypes")] == "PlayerShipBase")
    hall_[K("Objects")][1][K("Message")] = "Welcome aboard"
    shared = share.read_shared(exported(source))
    target = testing.obfuscated(target_save())
    after = applied(target, share.import_asset(shared, target))
    (inside,) = interiors(after)
    assert inside[K("Objects")][1][K("Message")] == "Welcome aboard"
