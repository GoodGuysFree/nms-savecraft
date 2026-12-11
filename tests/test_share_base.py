"""Share a planet or space base as a file, ``.scb``: its record
with every ownership field left out, its teleporter, and its planet's terrain buffers
(they go in as a base copy's do). Put into a save, it is added as a base copy is
(S41), made the target player's in the core (``api.owned``). Made-up saves only."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, share
from nms_savecraft.edits import EditError

from .test_base_copy import HOME_GA, MINE, THEIRS, K, P, applied, base, endpoint, home, save
from .test_base_copy import target


def exported(src=None):
    src = src or save([base("HomePlanetBase", THEIRS)], ports=[endpoint(HOME_GA, (10.0, 20.0, 30.0))])
    return share.export_asset(src, home(src), 4234)


def test_a_base_goes_to_a_file_with_its_teleporter_and_no_ownership_data():
    data = exported()
    doc = json.loads(data)
    # format 5 brought bases (6, outfits, is newer: a base file still says 5)
    assert (doc["kind"], doc["version"], doc["name"]) == ("base", 5, "Home")
    assert share.SUFFIXES["base"] == ".scb" and doc["terrain"] == []
    for name in ("Owner", "LastEditedById", "LastEditedByUsername", "RID"):
        assert K(name) not in doc["entry"]
    assert "1001" not in data.decode("ascii") and "L1" not in data.decode("ascii")
    assert doc["teleporter"][K("TeleporterType")] == "Base"
    src = save([base("HomePlanetBase", THEIRS)])
    assert share.file_name(home(src)) == "base-Home.scb"


def test_a_base_file_goes_into_a_save_owned_there_with_its_teleporter():
    shared = share.read_shared(exported())
    dst = target()
    edit = share.import_asset(shared, dst)
    assert edit.what == "put base 'Home' in from a file"
    assert edit.ask == f"{copies.UPLOADED_COPY_WARNING} Put it in?"      # only the uploaded-copy warning
    after = P(applied(dst, edit))
    bases = api.items(after, "PersistentPlayerBases")
    assert [api.get(b, "Name") for b in bases] == ["Mine", "Home"]
    owner = bases[1][K("Owner")]
    assert (owner[K("UID")], owner[K("LID")]) == (MINE["UID"], MINE["LID"])
    assert [api.get(p, "Name") for p in api.items(after, "TeleportEndpoints")] == ["Home"]


def test_a_base_file_brings_its_terrain_buffers():
    src = save([base("HomePlanetBase", THEIRS)], terrain=[HOME_GA])
    shared = share.read_shared(exported(src))
    edit = share.import_asset(shared, target())
    assert "terrain" not in (edit.ask or "")
    store = api.get(P(applied(target(), edit)), "TerrainEditData")
    assert HOME_GA in api.get(store, "GalacticAddresses")


def test_a_base_file_near_a_base_of_the_save_is_refused():
    shared = share.read_shared(exported())
    near = target(base("HomePlanetBase", MINE, "Near", pos=(110.0, 20.0, 30.0)))
    with pytest.raises(EditError, match="300"):
        share.import_asset(shared, near)


@pytest.mark.parametrize("damage, match", [
    (lambda d: d["entry"][K("BaseType")].update({K("PersistentBaseTypes"): "FreighterBase"}),
     "damaged"),
    (lambda d: d["entry"].update({K("Owner"): {K("UID"): "1001"}}), "ownership"),
    (lambda d: d["entry"].update({K("Objects"): []}), "base computer|damaged"),
    (lambda d: d.update(terrain="yes"), "damaged"),
])
def test_a_damaged_base_file_is_refused(damage, match):
    doc = json.loads(exported())
    damage(doc)
    with pytest.raises(EditError, match=match):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_a_freighter_s_base_is_not_shared_alone():
    src = save([base("FreighterBase", THEIRS, "Deck")])
    with pytest.raises(EditError, match="freighter"):
        share.export_asset(src, home(src, "Deck"), 4234)


def test_a_save_with_no_base_of_its_player_takes_no_base_file():
    shared = share.read_shared(exported())
    with pytest.raises(EditError, match="no base of yours"):
        share.import_asset(shared, testing.obfuscated({"BaseContext": {"PlayerStateData": {
            "PersistentPlayerBases": [], "TeleportEndpoints": []}}}))
