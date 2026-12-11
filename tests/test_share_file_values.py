"""A file's seeds, names and base parts are checked by value, not only by layout: a damaged or
hand-edited file whose seed is null or not a seed, whose name is not text, or whose base part
has no ObjectID or no place (Position, Up, At) is refused, naming the field and what holds
it; before, null and empty text stood for anything and such a file was written into the save.
Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_base_copy import MINE, THEIRS, K, base, home, save, target
from .test_copies import root_of, ship, world  # noqa: F401 - the fixture
from .test_share import _k, exported, import_into_target


@pytest.fixture
def readable(monkeypatch):
    names = {_k(n): n for n in ("Seed", "Name", "Position")}
    monkeypatch.setattr(share, "FIELD_NAMES", lambda key: names.get(key, key))


def _ship_doc(live, change):
    doc = json.loads(exported(live, "ship", "Old"))
    change(doc["entry"])
    return json.dumps(doc).encode()


def _set_seed(value):
    return lambda entry: entry[_k("Resource")].__setitem__(_k("Seed"), value)


@pytest.mark.parametrize("seed", [[None, ""], [None, None], None, "", [True, 5],
                                  [1, "0x60"], [True, "0x60", 1]],
                         ids=["null-empty", "null-null", "null", "empty-text", "number",
                              "flag-not-bool", "three"])
def test_a_ship_file_whose_seed_is_not_a_seed_is_refused(world, readable, seed):
    live, _vault = world
    data = _ship_doc(live, _set_seed(seed))
    with pytest.raises(EditError, match=r"^That file's ship holds its Seed in a form the game "
                                        r"never writes"):
        share.import_asset(share.read_shared(data), root_of(live, 2))


def test_a_multitool_file_whose_seed_is_null_is_refused(world, readable):
    live, _vault = world
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["entry"][_k("Seed")] = [None, ""]
    with pytest.raises(EditError, match="multi-tool holds its Seed in a form"):
        share.import_asset(share.read_shared(json.dumps(doc).encode()), root_of(live, 2))


def test_another_editor_s_ship_whose_seed_is_null_is_refused(world, readable):
    live, _vault = world
    hashed = testing.obfuscated(ship("Kite", seed=0x91))
    hashed[_k("Resource")][_k("Seed")] = [None, None]
    data = json.dumps({"Data": {"Ship": hashed, "UseLegacyColours": True}, "FileVersion": 2})
    with pytest.raises(EditError, match="ship holds its Seed in a form"):
        share.import_foreign(share.read_foreign(data.encode(), "Kite.shp"), root_of(live, 2))


def test_a_ship_file_whose_name_is_null_is_refused(world, readable):
    live, _vault = world
    data = _ship_doc(live, lambda entry: entry.__setitem__(_k("Name"), None))
    with pytest.raises(EditError, match=r"^That file's ship holds its Name as something other "
                                        r"than text"):
        share.import_asset(share.read_shared(data), root_of(live, 2))


def test_a_sound_ship_file_and_an_unnamed_one_still_go_in(world):
    live, vault = world
    with testing.game_closed():
        import_into_target(live, vault, exported(live, "ship", "Old"))
        import_into_target(live, vault, _ship_doc(live, lambda e: e.__setitem__(_k("Name"), "")))


def test_a_seed_is_its_own_kind_and_still_fits_where_the_save_holds_lists():
    assert share._kind_of([True, "0x1F"]) == "seed"
    assert share._kind_of([False, "0x0"]) == "seed"
    assert share._kind_of([None, ""]) == "list"
    assert share._kind_fits("seed", {"list"}) and share._kind_fits("list", {"seed"})


# --- a base file's parts ---------------------------------------------------------------------

def _base_doc(change=None):
    src = save([(base("HomePlanetBase", THEIRS))])
    doc = json.loads(share.export_asset(src, home(src), 4234))
    if change is not None:
        change(doc["entry"][K("Objects")][1])
    return share.read_shared(json.dumps(doc).encode("ascii"))


def _dst():
    return save([(base("HomePlanetBase", MINE, "Mine", ga=99))])


def test_a_sound_base_file_still_goes_in():
    edit = share.import_asset(_base_doc(), _dst())
    assert edit.changes


def _drop(field):
    return lambda o: o.pop(K(field))


def _put(field, value):
    return lambda o: o.__setitem__(K(field), value)


@pytest.mark.parametrize("change", [_drop("ObjectID"), _put("ObjectID", None),
                                    _put("ObjectID", "")],
                         ids=["no-objectid", "null-objectid", "empty-objectid"])
def test_a_base_file_part_without_an_objectid_is_refused(change):
    with pytest.raises(EditError, match=r"^That file's base holds a part \(the 2nd\) with no "
                                        r"ObjectID"):
        share.import_asset(_base_doc(change), _dst())


@pytest.mark.parametrize("field", ["Position", "Up", "At"])
@pytest.mark.parametrize("make", [_drop, lambda f: _put(f, None), lambda f: _put(f, [1.0]),
                                  lambda f: _put(f, [1.0, 2.0, 3.0, 4.0, 5.0]),
                                  lambda f: _put(f, [None, "", None])],
                         ids=["missing", "null", "one", "five", "null-text-null"])
def test_a_base_file_part_without_its_place_is_refused(field, make):
    with pytest.raises(EditError, match=rf"^That file's base holds a part \(the 2nd\) whose "
                                        rf"{field} is not three numbers"):
        share.import_asset(_base_doc(make(field)), _dst())


def test_a_base_file_whose_name_is_null_is_refused():
    src = save([(base("HomePlanetBase", THEIRS))])
    doc = json.loads(share.export_asset(src, home(src), 4234))
    doc["entry"][K("Name")] = None
    with pytest.raises(EditError, match="base holds its Name as something other than text"):
        share.import_asset(share.read_shared(json.dumps(doc).encode("ascii")), _dst())


def test_a_part_check_does_not_need_the_target_to_hold_bases():
    """The parts are checked against what every real part holds, not the save's own."""
    with pytest.raises(EditError, match="ObjectID"):
        share.import_asset(_base_doc(_put("ObjectID", "")), target())


def test_a_seed_of_digits_and_a_place_of_flags_are_refused_by_their_kind(world, readable):
    """Text where the save keeps 0x text, a flag where it keeps numbers: the kind check names
    them first."""
    live, _vault = world
    with pytest.raises(EditError, match="Seed"):
        share.import_asset(share.read_shared(_ship_doc(live, _set_seed([True, "60"]))),
                           root_of(live, 2))
    with pytest.raises(EditError, match="Position"):
        share.import_asset(_base_doc(_put("Position", [True, 0.0, 0.0])), _dst())
