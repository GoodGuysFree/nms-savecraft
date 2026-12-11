"""NMS Model IO Tool's ship files (.nmsship, a ZIP of so.json: the ship's entry, ccd.json: its
look, objects.json: a corvette's parts; as NMSE reads them): read by their shape, as the other
editors' files are; a corvette gets an interior built on the layout the target's own bases
have, made the target player's in the core. Made-up files only."""
from __future__ import annotations

import io
import json
import zipfile

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, SEED, K, applied, interiors, owner, part, psd, ship
from .test_corvettes import target_save


def nmsship(so, ccd=None, objects=None, extra=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("so.json", json.dumps(so))
        if ccd is not None:
            z.writestr("ccd.json", json.dumps(ccd))
        if objects is not None:
            z.writestr("objects.json", json.dumps(objects))
        for name, text in extra:
            z.writestr(name, text)
    return out.getvalue()


def test_a_ship_from_nms_model_io_tool_goes_into_a_free_slot():
    foreign = share.read_foreign(nmsship(ship("Kestrel")), "Kestrel.nmsship")
    assert (foreign.kind, foreign.made_by, foreign.name) == ("ship", "NMS Model IO Tool",
                                                            "Kestrel")
    target = testing.obfuscated(target_save())
    after = applied(target, share.import_foreign(foreign, target))
    names = [api.get(s, "Name") for s in api.items(psd(after), "ShipOwnership")]
    assert names[:2] == ["Home", "Kestrel"]


def test_a_corvette_from_nms_model_io_tool_comes_with_its_interior_owned_there():
    parts = [part(n) for n in range(5)]
    foreign = share.read_foreign(nmsship(ship("Hall", CORVETTE, SEED), objects=parts),
                                 "Hall.nmsship")
    target = testing.obfuscated(target_save())
    edit = share.import_foreign(foreign, target)
    after = applied(target, edit)
    assert [a.name for a in api.assets_of(after) if a.kind == "corvette"] == ["Hall"]
    (inside,) = interiors(after)
    assert inside[K("UserData")] == 1 and len(inside[K("Objects")]) == 5
    made = owner(inside)
    assert {k: made[k] for k in ("UID", "LID", "USN", "PTK")} == MINE


def test_a_corvette_without_its_parts_is_refused():
    foreign = share.read_foreign(nmsship(ship("Hall", CORVETTE, SEED)), "Hall.nmsship")
    with pytest.raises(EditError, match="interior"):
        share.import_foreign(foreign, testing.obfuscated(target_save()))


@pytest.mark.parametrize("data, match", [
    (b"PK\x03\x04not a zip at all", "cannot be read"),
    (nmsship(ship("A"), extra=()).replace(b"so.json", b"xx.json"), "no ship"),
    (nmsship([1, 2]), "no ship"),
    (nmsship(ship("A"), objects={"not": "a list"}), "damaged"),
])
def test_a_damaged_nmsship_file_is_refused(data, match):
    with pytest.raises(EditError, match=match):
        share.read_foreign(data, "x.nmsship")


def test_a_huge_part_of_an_nmsship_file_is_refused_unread(monkeypatch):
    monkeypatch.setattr(share, "MAX_BYTES", 200)
    with pytest.raises(EditError, match="too large"):
        share.read_foreign(nmsship(ship("A"), objects=[{"Part": "x" * 400}]), "x.nmsship")
