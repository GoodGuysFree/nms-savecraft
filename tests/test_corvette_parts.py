"""A corvette's parts are checked against the game data as a stack's item is (a corvette from a save
before 7.00 used to be refused at paste, and one from a newer save had its parts unchecked against
this game). Pasted, imported, or copied or moved from a save of another game version, a corvette
whose design holds a part the game data does not know is refused, naming it: an older game removes
such a part when it loads the save, and what the design is then is not known. Its interior is fitted
as a base file is: fields the save keeps nowhere dropped, after the question; one the save's bases
hold and it lacks refuses it. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import clipboard, copies, share
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions

from .test_corvettes import (
    CORVETTE,
    MINE,
    PLACE,
    SEED,
    THEIRS,
    K,
    applied,
    empty_ship,
    hall,
    interiors,
    save,
    ship,
)


class _Data:
    """Game data that knows the items ``known``, and the base objects ``objects`` (the whole
    export's assets.base_objects; None: a kit's, which leaves it out)."""

    def __init__(self, known=(), objects=None):
        self.known, self.objects = set(known), objects

    def item(self, raw, kind=None):
        return object() if raw in self.known else None

    def table(self, name):
        return self.objects if name == "assets.base_objects" and self.objects else {}


#: A design: the workshop's own grid (no item names it), a cockpit and a habitat.
PARTS = ("^BIGGSCONNECTOR", "^B_COK_C7", "^B_HAB_A")
KNOWN = _Data({"B_COK_C7", "B_HAB_A"})
NEW = "^B_NEWER_PART"                   # a part of a newer game than the game data's


def _base(kind, owner, user_data=0, parts=PARTS, **more):
    return {"BaseType": {"PersistentBaseTypes": kind}, "UserData": user_data,
            "Owner": {**owner, "TS": SEED},
            "Objects": [{"ObjectID": p, "Part": n, **PLACE} for n, p in enumerate(parts)],
            "Name": "", "LastEditedById": "", "LastEditedByUsername": "", "RID": "", **more}


def _source(parts=PARTS, **more):
    return testing.obfuscated(save("Source", [ship("Swift"), ship("Hall", CORVETTE, SEED)],
                                   [_base("HomePlanetBase", THEIRS),
                                    _base("PlayerShipBase", THEIRS, 1, parts, **more)]))


def _target():
    return testing.obfuscated(save("Target", [ship("Home", seed=0x70), empty_ship(),
                                              empty_ship()],
                                   [_base("HomePlanetBase", MINE), _base("FreighterBase", MINE)]))


def _interior(root):
    return next(b for b in root[K("BaseContext")][K("PlayerStateData")][
        K("PersistentPlayerBases")] if b[K("UserData")] == 1)


def test_the_parts_the_game_data_does_not_know_are_named():
    record = _interior(_source(PARTS + (NEW, NEW)))
    assert copies.unknown_parts(record, KNOWN) == ["B_NEWER_PART"]     # once; the grid known
    assert copies.unknown_parts(record, None) == []                    # no game data
    # the whole export's base objects name every part the game has
    assert copies.unknown_parts(record, _Data({"B_COK_C7", "B_HAB_A"},
                                              {"B_NEWER_PART": {}})) == []
    with pytest.raises(EditError, match=r"design holds parts this game version does not know "
                                        r"\(B_NEWER_PART\); nothing was changed"):
        copies.parts_refused(record, KNOWN)


def test_a_copy_or_a_move_from_a_save_of_another_version_checks_them():
    source, target = _source(PARTS + (NEW,)), _target()
    with pytest.raises(EditError, match="does not know .B_NEWER_PART."):
        copies.copy_asset(source, hall(source), target, data=KNOWN)
    with pytest.raises(EditError, match="does not know .B_NEWER_PART."):
        copies.move_asset(source, hall(source), target, data=KNOWN)
    copies.copy_asset(source, hall(source), target)         # one game's: not checked
    known = _source()
    assert copies.copy_asset(known, hall(known), target, data=KNOWN).changes


def test_the_window_checks_them_only_between_two_game_versions(monkeypatch):
    class _App:
        snapshot = type("Snap", (), {"data": KNOWN})()

    class _Copy:
        def __init__(self, kind):
            self.asset, self.place = type("A", (), {"kind": kind})(), "from"
    versions = {"from": 4236, "to": 4236}
    monkeypatch.setattr(actions, "_base_of", lambda app, place: versions[place])
    assert actions._parts_data(_App(), _Copy("corvette"), "to") is None
    versions["from"] = 4237                                 # a newer save's corvette
    assert actions._parts_data(_App(), _Copy("corvette"), "to") is KNOWN
    versions["from"] = None                                 # a save that cannot be read
    assert actions._parts_data(_App(), _Copy("corvette"), "to") is KNOWN
    assert actions._parts_data(_App(), _Copy("ship"), "to") is None


def _file(source):
    return share.export_asset(source, hall(source), 4237)       # a newer game's file


def test_an_imported_or_pasted_corvette_of_another_version_has_them_checked():
    shared = share.read_shared(_file(_source(PARTS + (NEW,))))
    with pytest.raises(EditError, match="does not know .B_NEWER_PART."):
        share.import_asset(shared, _target(), upgrade=True, data=KNOWN)
    share.import_asset(shared, _target())                   # of the save's own version
    clip = clipboard.Clip("corvette", _file(_source(PARTS + (NEW,))), "Hall", "Source, live",
                          base_version=4237)
    with pytest.raises(EditError, match="does not know .B_NEWER_PART."):
        clipboard.paste(clip, _target(), 1, upgrade=True, newer=True, data=KNOWN)
    fine = clipboard.Clip("corvette", _file(_source()), "Hall", "Source, live",
                          base_version=4237)
    assert clipboard.paste(fine, _target(), 1, upgrade=True, newer=True, data=KNOWN).changes


def test_a_design_pasted_from_another_version_has_them_checked():
    source = _source(PARTS + (NEW,))
    design = clipboard.copy_design(source, 1, "Source, live", base_version=4237)
    root = _source()
    with pytest.raises(EditError, match="does not know .B_NEWER_PART."):
        clipboard.paste(design, root, 1, upgrade=True, data=KNOWN)
    assert clipboard.paste(design, root, 1).changes        # of the save's own version


def test_its_interior_is_fitted_as_a_base_file_is():
    """A newer game's field the save keeps nowhere is dropped, after the question; a field
    the save's bases hold and an older game's interior lacks refuses it (none is filled in
    from another base, which would give it that base's state)."""
    shared = share.read_shared(_file(_source(Zq9=1)))
    assert K("Zq9") in shared.interior
    target = _target()
    edit = share.import_asset(shared, target, upgrade=True, newer=True, data=KNOWN)
    assert "newer game version" in edit.ask and "1 dropped" in edit.ask
    (inside,) = interiors(applied(target, edit))
    assert K("Zq9") not in inside and len(inside[K("Objects")]) == len(PARTS)
    older = _source()
    del _interior(older)[K("Name")]
    shared = share.read_shared(share.export_asset(older, hall(older), 4100))
    with pytest.raises(EditError, match="kept fewer fields than this save's bases"):
        share.import_asset(shared, _target(), upgrade=True, data=KNOWN)
