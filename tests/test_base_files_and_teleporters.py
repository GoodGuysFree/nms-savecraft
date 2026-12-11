"""Base copies and .scb base files with their teleporters, each a test that failed before
its fix. Made-up saves only; no dialog opens."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, share
from nms_savecraft.edits import EditError, unwarned

from .test_base_copy import HOME_GA, MINE, THEIRS, K, P, applied, base, endpoint, home, save
from .test_base_copy import target

OTHER_GA = (1 << 52) | (9 << 40) | (3 << 32) | (4 << 24) | (5 << 12) | 6   # another system


def exported(src=None) -> dict:
    src = src or save([base("HomePlanetBase", THEIRS)],
                      ports=[endpoint(HOME_GA, (10.0, 20.0, 30.0))])
    return json.loads(share.export_asset(src, home(src), 4234))


def read(doc: dict) -> share.Shared:
    return share.read_shared(json.dumps(doc).encode("ascii"))


@pytest.mark.parametrize("port", [
    endpoint(OTHER_GA, (10.0, 20.0, 30.0), name="Elsewhere"),          # another address
    endpoint(HOME_GA, (900.0, 20.0, 30.0), name="Elsewhere"),          # another place
    endpoint(HOME_GA, (10.0, 20.0, 30.0), kind="Spacestation"),        # not a base's
], ids=["another-address", "another-place", "not-a-base-teleporter"])
def test_a_base_file_s_teleporter_is_put_in_whatever_it_points_at(port):
    """read_shared takes any plain dict as a base file's teleporter, and place_base inserts
    it as it is (its dedupe looks only for one at the base's own address and place). A file
    is not trusted (S18): its teleporter may point at another system, another spot or be
    no Base teleporter at all, and that goes into the save as the base's teleporter."""
    doc = exported()
    doc["teleporter"] = testing.obfuscated(port)
    dst = target()
    try:
        edit = share.import_asset(read(doc), dst)
    except EditError:
        return                                  # refused: fine
    after = P(applied(dst, edit))
    for p in api.items(after, "TeleportEndpoints"):
        assert (api.get(p, "TeleporterType"), copies.packed_address(api.get(p, "UniverseAddress")),
                api.get(p, "Position")) == ("Base", HOME_GA, [10.0, 20.0, 30.0]), \
            "the file's teleporter went in pointing somewhere other than its base"


def test_a_base_file_s_teleporter_of_another_shape_goes_in_unchecked():
    """The base record of a file is checked against the save's bases (_misplaced, _layout),
    its teleporter against nothing: one with a field the save keeps nowhere under
    TeleportEndpoints (or with fields missing) is inserted as it is."""
    doc = exported()
    doc["teleporter"][K("Objects")] = []         # a field no teleporter of the save has
    dst = save([base("HomePlanetBase", MINE, "Mine", ga=99)],
               ports=[endpoint(55, (3.0, 3.0, 3.0), name="Station", kind="Spacestation")])
    try:
        edit = share.import_asset(read(doc), dst)
    except EditError:
        return
    after = P(applied(dst, edit))
    shapes = {frozenset(p) for p in api.items(after, "TeleportEndpoints")}
    assert len(shapes) == 1, "a teleporter not of the save's shape went in from the file"


def test_a_copied_base_keeps_the_server_id_of_its_upload():
    """RID is the server id of an uploaded base, copied to the
    runtime base and back on save; a copy should set it empty (empty on all 336 own bases).
    place_base clears UserData, IsReported and IsFeatured; api.rehomed clears only the
    LastEditedBy fields, so a copy of an uploaded base carries the original's server id."""
    uploaded = base("HomePlanetBase", THEIRS)
    uploaded["RID"] = "5f2c9a0d17e34b61"
    src = save([uploaded], ports=[endpoint(HOME_GA, (10.0, 20.0, 30.0))])
    dst = target()
    after = P(applied(dst, copies.copy_asset(src, home(src), dst)))
    copied = api.items(after, "PersistentPlayerBases")[1]
    assert copied[K("RID")] == "", "the copy keeps the uploaded base's server id"


def test_a_built_teleporter_takes_the_source_s_alliance_over_the_target_s():
    """A built teleporter has "AllianceId as in the target
    save's other endpoints" (the docstring: the target's first, then the source's).
    _built_teleporter looks for a Base endpoint across the target's and the source's ports
    before any of the target's, so a target whose endpoints are none of them Base gets the
    source's (another base's) alliance."""
    def port(ga, pos, kind, alliance):
        return {**endpoint(ga, pos, name="X", kind=kind), "AllianceId": alliance}
    src = save([base("HomePlanetBase", THEIRS), base("HomePlanetBase", THEIRS, "Other", ga=77)],
               ports=[port(77, (1.0, 1.0, 1.0), "Base", "SOURCE")])   # none for Home
    dst = save([base("HomePlanetBase", MINE, "Mine", ga=99)],
               ports=[port(55, (3.0, 3.0, 3.0), "Spacestation", "TARGET")])
    after = P(applied(dst, copies.copy_asset(src, home(src), dst)))
    built = [p for p in api.items(after, "TeleportEndpoints") if api.get(p, "Name") == "Home"]
    assert len(built) == 1
    assert built[0][K("AllianceId")] == "TARGET", "the built teleporter has the source's alliance"


def test_an_older_game_version_s_base_file_is_never_upgraded():
    """S18: "An older file is always read: a file of an older game version is upgraded to
    the target save's shape (... a field the target keeps nowhere under that name is
    dropped ...), after a question". import_asset returns _import_base for a base before
    ``upgrade`` is looked at, so an older base file with a field this game version dropped
    is refused as "not made by the same game version, or it was changed"."""
    doc = exported()
    doc["game"]["base_version"] = 4000                      # an older game version
    doc["entry"][K("Facing")] = [0.0, 0.0, 1.0]             # a field the newer bases dropped
    try:
        edit = share.import_asset(read(doc), target(), upgrade=True)
    except EditError as exc:
        pytest.fail(f"an older game version's base file is refused, not upgraded: {exc}")
    # its own question, besides every copied base's warning
    assert unwarned(edit.ask, {copies.UPLOADED_COPY_WARNING})[0]


@pytest.mark.parametrize("field, value", [
    ("GalacticAddress", "here"),
    ("GalacticAddress", None),
    ("GalacticAddress", -1),
    ("Position", [10.0, 20.0]),
    ("Position", ["x", 20.0, 30.0]),
])
def test_a_base_file_s_damaged_address_or_place_slips_past_the_300_u_refusal(field, value):
    """The record of a base file is checked for its fields' names, not their values; its
    address and place only by place_base: an address that is no packed address (text, none,
    below zero) gives where = None, a place of two numbers or with text gives _distance inf.
    Either way the claim test weighs no base, and the base goes in as the game cannot read
    it, here 100 u from a base of the target's that a sound file is refused for."""
    doc = exported()
    doc["entry"][K(field)] = value
    near = target(base("HomePlanetBase", MINE, "Near", pos=(110.0, 20.0, 30.0)))
    with pytest.raises(EditError):
        share.import_asset(read(doc), near)
