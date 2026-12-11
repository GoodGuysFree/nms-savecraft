"""Core, data and picture edge cases, each kept as a test. Made-up saves; the real picture set
in the unpacked game data folder (set NMS_SAVECRAFT_TEST_GAMEDATA; read-only) where a drawing needs
the game's data."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, held, pictures, saveindex, writer
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import dots

from .test_held import save
from .test_slot_dots import SUIT, _suited, place  # noqa: F401 - the fixture

from .conftest import newest_build  # noqa: E402
from .gamedata_env import GAMEDATA

REAL = GAMEDATA
BUILD = newest_build(REAL) if REAL is not None else ""
FREIGHTER = "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/CAPITALFREIGHTER_PROC.SCENE.MBIN"
FIGHTER = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"

needs_real = pytest.mark.skipif(REAL is None
                                or not (REAL / "pictures" / BUILD / "index.json").exists(),
                                reason="the real picture set is not on this machine")


def _real():
    pictures.forget()
    return gamedata.GameData(REAL, BUILD)


# --- a stack taken out is dotted (a regression) --------------------------------------

def test_a_stack_taken_out_dots_its_cell_and_its_inventory(place):
    at = place(_suited(special=[]))
    store = held.Held()
    _edit, made = writer.make_held(store, at, lambda r: ie.delete(
        r, ie.SlotRef(SUIT, 0, "OXYGEN", 0, 0)))
    store.hold(made)
    newest, _older = store.marks()
    cells = {m[-2:] for _p, m in newest if m[:1] == (held.CELL,)}
    marks = dots.Marks(store)
    assert cells == {(0, 0)}
    assert marks.of(at, SUIT) == dots.NEW                       # its inventory's row
    assert marks.of(at, SUIT[:2]) is None               # the player's state holds every list


def test_a_location_taken_off_the_list_still_dots_no_other_location():
    """The rule stands: the row that moves up into a removed one's place is not marked."""
    where = ("BaseContext", "PlayerStateData", "TeleportEndpoints", 0)
    found = dots.Marks.__new__(dots.Marks)
    found.newest, found.older = {("place", (held.GONE, *where))}, set()
    assert found.of("place", where) is None
    assert found.of("place", where[:-1] + (1,)) is None
    assert found.of("place") == dots.NEW


# --- one save's odd data stops no other save being read -----------------------------

def test_one_save_s_odd_base_part_does_not_stop_every_save_being_read(tmp_path):
    odd = save("Odd")
    odd["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"] = [
        {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Owner": {"TS": 5},
         "Name": "Home", "Objects": [{"ObjectID": ["^GARAGE_M"], "Timestamp": 1,
                                       "Position": [0.0, 0.0, 0.0]}]}]
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Main"), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, odd, name="Odd", saved_at=1_790_000_100)
    found = saveindex.read_live([live], cache_dir=tmp_path / "cache")
    assert [s.place.slot for s in found.saves] == [1, 2]


def test_a_save_whose_facts_cannot_be_made_is_unreadable_not_every_save(tmp_path, monkeypatch):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Main"), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Odd"), name="Odd", saved_at=1_790_000_100)
    real = saveindex.root_facts

    def facts(root):
        if api.get(root, "CommonStateData", "SaveName") == "Odd":
            raise TypeError("an odd shape")
        return real(root)
    monkeypatch.setattr(saveindex, "root_facts", facts)
    found = saveindex.read_live([live], cache_dir=tmp_path / "cache")
    assert [s.place.slot for s in found.saves] == [1]
    assert [p.slot for p in found.unreadable] == [2]


# --- a corvette's parts out of range draw nothing, quickly -------------------------

def _part(x, up=(0.0, 1.0, 0.0), user=0):
    return {"ObjectID": "^B_COK_A", "Position": [x, 0.0, 0.0], "Up": list(up),
            "At": [0.0, 0.0, 1.0], "UserData": user}


@needs_real
@pytest.mark.parametrize("parts", [
    [_part(0.0), _part(1_000_000.0)],                       # 1000 km apart
    [_part(0.0), _part(1_000.0)],                           # 1 km: the window froze 6.9 s
    [_part(0.0, up=(0.0, 1000.0, 0.0))],                    # scaled 1000 times
    [_part(0.0), _part(math.inf)], [_part(0.0), _part(1e300)], [_part(math.nan)],
    [_part(0.0, user=math.inf)], [_part(0.0, user=-1)], [_part(0.0, user=1 << 64)],
    [{"ObjectID": "^B_COK_A"}], [_part(0.0) | {"Position": "here"}], ["junk"],
], ids=["1000 km", "1 km", "scaled", "infinity", "1e300", "nan", "user inf", "user -1",
        "user 2^64", "no place", "odd place", "not a part"])
def test_a_corvette_with_parts_out_of_range_draws_nothing_quickly(parts):
    data = _real()
    began = time.perf_counter()
    assert pictures.corvette_picture(data, parts) is None
    assert time.perf_counter() - began < 1.0


@needs_real
def test_a_real_sized_corvette_is_still_drawn():
    """Real corvettes: within 33 m of their centre, 60 m across, scaled up to 3 times."""
    data = _real()
    parts = [_part(-30.0, up=(0.0, 3.0, 0.0)), _part(30.0, user=4294967296000000)]
    png = pictures.corvette_picture(data, parts)
    assert png is not None and png.startswith(b"\x89PNG")


def _custom(value):
    return {"PaletteID": "^", "DescriptorGroups": [], "TextureOptions": [], "BoneScales": [],
            "Scale": 1.0, "Colours": [{"Palette": {"Palette": "Paint", "ColourAlt": "Primary"},
                                       "Colour": [value, 0.0, 0.0, 1.0]}]}


@needs_real
@pytest.mark.parametrize("kind", ["freighter", "ship"])
def test_a_customised_colour_out_of_range_gives_no_picture_not_an_error(kind):
    data = _real()
    if kind == "freighter":
        asset = SimpleNamespace(kind="freighter", index=None, model=FREIGHTER, facts={
            "seed": "0x0000000000001234", "home_seed": "0x0000000000005678"})
        look = {"entry": {"SelectedPreset": "^", "CustomData": _custom(1e200)}}
    else:
        asset = SimpleNamespace(kind="ship", index=0, model=FIGHTER,
                                facts={"seed": "0x0000000000001234"})
        look = {"custom": dict(_custom(1e200), PaletteID="^SHIP")}
    png = pictures.of_asset(data, asset, look)
    assert png is None or png.startswith(b"\x89PNG")


def test_a_truncated_parts_file_gives_no_picture_not_an_error(tmp_path):
    from .test_pictures import _data
    data = _data(tmp_path)
    (tmp_path / "nmsdata" / "pictures" / "200" / "fighter_proc.parts").write_bytes(b"NMSP3\n\x01")
    pictures.forget()
    assert pictures.picture(data, FIGHTER, 7) is None


def test_the_card_is_whole_whatever_its_picture_raises(monkeypatch):
    """A fault in drawing a picture never leaves the card half made (it stopped after the
    asset's name: no facts, no buttons)."""
    from nms_savecraft.gui import pages_assets

    def broken(*_a, **_k):
        raise RuntimeError("a picture's fault")
    monkeypatch.setattr(pages_assets.pictures, "of_asset", broken)
    page = SimpleNamespace(snap=SimpleNamespace(live=SimpleNamespace(saves=(), others=()),
                                                data=None))
    c = SimpleNamespace(load="", place=None, asset=SimpleNamespace(kind="ship", context="base",
                                                                     index=0))
    assert pages_assets.AssetsPage._picture(page, c, None) is None


# --- a cached look of another shape, or from an older build, is read again ----------

def _pet_save():
    root = save()
    root["BaseContext"]["PlayerStateData"]["Pets"] = [
        {"CreatureID": "^ANTELOPE", "CreatureSeed": [True, "0x7"], "BirthTime": 5,
         "ColourBaseSeed": [False, "0x0"], "Descriptors": ["^_BODY_A"]}]
    return root


def _cached(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _pet_save(), name="Main", saved_at=1_790_000_000)
    raw = Path(api.scan_save_dir(live).slots[1].newest.data_path).read_bytes()
    cache = tmp_path / "cache"
    first = saveindex.facts_of(raw, cache_dir=cache)
    (file,) = cache.glob("*.json")
    return raw, cache, file, first


@pytest.mark.parametrize("field, value", [
    ("ids", [["^_BODY_A"]]), ("ids", "^_BODY_A"), ("seed", 7), ("table", ["0x7"]),
    ("legacy", "yes"), ("custom", [1]), ("objects", {"a": 1}), ("objects", [1]),
    ("entry", "x")])
def test_a_cached_look_of_another_shape_is_read_again_not_trusted(tmp_path, field, value):
    raw, cache, file, first = _cached(tmp_path)
    key = "base|companion|0"
    kept = json.loads(file.read_text(encoding="utf-8"))
    kept["looks"][key][field] = value
    file.write_text(json.dumps(kept), encoding="ascii")
    again = saveindex.facts_of(raw, cache_dir=cache)
    assert again.looks == first.looks


def test_an_empty_looks_map_cached_by_an_older_build_is_read_again(tmp_path):
    raw, cache, file, first = _cached(tmp_path)
    assert "base|companion|0" in first.looks
    older = json.loads(file.read_text(encoding="utf-8"))
    older["looks"] = {}                 # what older builds wrote for this save
    older.pop("looks_v", None)
    file.write_text(json.dumps(older), encoding="ascii")
    assert "base|companion|0" in saveindex.facts_of(raw, cache_dir=cache).looks


def test_a_companion_s_odd_parts_list_draws_no_error(monkeypatch):
    asked = []
    monkeypatch.setattr(pictures, "_pets", lambda data: {"ANTELOPE": "SCENE"})
    monkeypatch.setattr(pictures, "picture", lambda data, scene, seed, **k: asked.append(k))
    pet = SimpleNamespace(kind="companion", index=0, model="ANTELOPE", facts={})
    pictures.of_asset(None, pet, {"seed": "0x7", "ids": [["^_BODY_A"], "^_HEAD", 5]})
    assert asked[-1]["ids"] == ["^_HEAD"]


# --- two corvette bases naming one ship -----------------------------------------------

def test_two_corvette_bases_naming_one_ship_draw_none_as_its_copy_refuses():
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    base = {"BaseType": {"PersistentBaseTypes": "PlayerShipBase"}, "UserData": 1,
            "Objects": [_part(0.0)]}
    psd["PersistentPlayerBases"] = [base, dict(base, Objects=[_part(5.0)])]
    corvette = SimpleNamespace(kind="corvette", context="base", index=1,
                               where=("BaseContext", "PlayerStateData", "ShipOwnership", 1))
    assert saveindex.looks_of(root, [corvette]) == {}
