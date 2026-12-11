"""Pictures of a save's assets: the
parts a model shows for its seed (the game's descriptor resolver, ported), pre-rendered part
layers composited by depth and coloured as the game colours them, standard
library only. The game data carries them in
``pictures/<set>/`` (index.json, descriptors.json, *.parts); a picture is drawn only where the
data says its colours are right ("colours": true) and knows the model: a picture
must be accurate. Made-up data."""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest

from nms_savecraft import gamedata, pictures
from nms_savecraft.pictures import compose as c
from nms_savecraft.pictures import descriptor as nd

FIGHTER = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
FIXED = "MODELS/COMMON/SPACECRAFT/FIGHTERS/VRSPEEDER.SCENE.MBIN"


def desc(i, n=None, refs=(), children=()):
    return {"i": i, "n": n if n is not None else i, "r": list(refs),
            "c": [list(ch) for ch in children]}


def group(t, *ds):
    return {"t": t, "d": list(ds)}


# --- the resolver, ported -------------------------------------------------------------------

def test_the_generator_is_seeded_as_the_game_seeds_it():
    r = nd.Rng(0x0123456789ABCDEF)
    assert (r.lo, r.hi) == (0x89ABCDEF, 0x45670123)
    assert [r.step() for _ in range(3)] == [0xEEBE9CFA, 0xC7E062B1, 0xE0AA6AAC]
    assert (nd.Rng(0).lo, nd.Rng(0).hi) == (1, 0) == (nd.Rng(None).lo, nd.Rng(None).hi)
    assert nd.mix(0x0123456789ABCDEF) == 0xF7F5055F4AB92AC3


def test_a_rare_part_is_picked_one_time_in_twenty_one_and_a_never_part_never():
    g = group("_X_", desc("_A"), desc("_B", "_BxRARE"), desc("_C", "_CxNEVER"))
    counts = {"_A": 0, "_B": 0, "_C": 0}
    for seed in range(1, 4201):
        counts[nd.pick(g, [], nd.Rng(seed))["i"]] += 1
    assert counts["_C"] == 0 and counts["_A"] > 15 * counts["_B"] > 0


def test_a_reference_without_a_descriptor_still_spends_its_draws():
    with_ref = {"M": [group("_A_", desc("_A1", refs=["NOPE.SCENE.MBIN"])),
                      group("_B_", desc("_B1"), desc("_B2"))]}
    without = {"M": [group("_A_", desc("_A1")), group("_B_", desc("_B1"), desc("_B2"))]}
    assert any(nd.resolve(with_ref, "M", s) != nd.resolve(without, "M", s) for s in range(1, 200))


def test_a_model_without_a_descriptor_shows_every_part():
    assert nd.resolve({}, FIXED, 1) == []
    assert nd.resolve({"M": [group("_A_", desc("_PART_ALOD0"))]}, "M", 1) == ["_PART_A"]


def test_a_save_seed_is_read_as_the_game_reads_it():
    assert nd.parse_save_seed([True, "0x1A2B"]) == 0x1A2B
    assert nd.parse_save_seed([False, "0x1A2B"]) is None
    assert pictures.seed_of("0x0000000000001A2B") == 0x1A2B
    assert pictures.seed_of(None) is None



# --- layers composited by depth (NMSP2) ------------------------------------------------------

def _layer(surface: int, depth: int, box) -> bytes:
    """One layer's planes: depth (row-delta coded: the first pixel of a row carries it),
    surface, u, v, shade."""
    _x0, _y0, w, h = box
    n = w * h
    hi, lo = bytearray(n), bytearray(n)
    for y in range(h):
        hi[y * w], lo[y * w] = depth >> 8, depth & 255
    return zlib.compress(bytes(hi) + bytes(lo) + bytes((surface,)) * n + bytes(n) + bytes(n)
                         + bytes((255,)) * n)


def _parts_file(gate="_WING_A") -> bytes:
    a = _layer(1, 100, (0, 0, 4, 4))                   # far, red, always drawn
    b = _layer(2, 200, (2, 2, 4, 4))                   # near, blue, shown by its part
    header = {"size": 8, "uv_steps": 64, "materials": [], "uses": [],
              "surfaces": [{}, {"t": "RED"}, {"t": "BLUE"}], "layers": [
                  {"gate": [], "box": [0, 0, 4, 4], "off": 0, "len": len(a)},
                  {"gate": [gate], "box": [2, 2, 4, 4], "off": len(a), "len": len(b)}]}
    raw = json.dumps(header).encode()
    return b"NMSP2\n" + struct.pack("<I", len(raw)) + raw + a + b


def _palettes() -> list:
    return [{"n": 5, "c": [[p / 66.0, i / 64.0, 0.5, 1.0] for i in range(64)]} for p in range(66)]


def _picture_set(there: Path, colours: bool = True) -> None:
    there.mkdir(parents=True, exist_ok=True)
    (there / "fighter_proc.parts").write_bytes(_parts_file())
    (there / "vrspeeder.parts").write_bytes(_parts_file())
    (there / "descriptors.json").write_text(json.dumps({"models": {FIGHTER: [
        group("_WINGS_", desc("_WING_A"), desc("_WING_B"))]}}), encoding="utf-8")
    red, blue = zlib.compress(bytes((255, 0, 0, 255))), zlib.compress(bytes((0, 0, 255, 255)))
    (there / "textures.bin").write_bytes(red + blue)
    (there / "textures.json").write_text(json.dumps({
        "RED": {"w": 1, "h": 1, "o": 0, "n": len(red), "a": [1, 0, 0, 1]},
        "BLUE": {"w": 1, "h": 1, "o": len(red), "n": len(blue), "a": [0, 0, 1, 1]}}),
        encoding="utf-8")
    (there / "palettes.json").write_text(json.dumps({"base": _palettes(), "legacy": _palettes()}),
                                         encoding="utf-8")
    (there / "recipes.json").write_text("{}", encoding="utf-8")
    (there / "index.json").write_text(json.dumps({
        "format": 2, "set": "200", "colours": colours, "descriptors": "descriptors.json",
        "palettes": "palettes.json", "recipes": "recipes.json", "textures": "textures.json",
        "models": {FIGHTER: {"parts": "fighter_proc.parts", "kind": "ship", "fixed": False,
                             "name": "Fighter"},
                   FIXED: {"parts": "vrspeeder.parts", "kind": "ship", "fixed": True,
                           "name": "Utopia Speeder"}}}), encoding="utf-8")


def test_the_nearest_part_shown_wins_and_a_hidden_one_is_not_drawn(tmp_path):
    _picture_set(tmp_path)
    pics = c.PictureSet(tmp_path)
    rgba, size = pics.render(FIGHTER, 1, ids=[])
    assert rgba[(3 * 8 + 3) * 4:(3 * 8 + 3) * 4 + 3] == bytes((255, 0, 0))
    rgba, size = pics.render(FIGHTER, 1, ids=["_WING_A"])
    assert rgba[(3 * 8 + 3) * 4:(3 * 8 + 3) * 4 + 3] == bytes((0, 0, 255))
    assert rgba[(7 * 8 + 7) * 4 + 3] == 0                   # nothing there
    w, h, back = c.read_png_rgba(c.png_bytes(rgba, size, size))
    assert (w, h, back) == (8, 8, bytes(rgba))


def test_an_older_parts_file_is_not_read(tmp_path):
    path = tmp_path / "old.parts"
    path.write_bytes(b"NMSP1\n" + _parts_file()[6:])
    with pytest.raises(ValueError, match="NMSP2"):
        c.Parts.load(path)


# --- the game data's pictures, and when one is drawn ----------------------------------------

#: A save key and its readable name, as the game data's save.keys table gives them
KEYS = {"a1B": "DescriptorGroups", "c2D": "Colours"}


def _data(tmp_path: Path, colours: bool = True) -> gamedata.GameData:
    root = tmp_path / "nmsdata"
    (root / "sets" / "200").mkdir(parents=True)
    (root / "tables").mkdir()
    (root / "tables" / "save.keys.json").write_text(json.dumps(
        {"format": gamedata.FORMAT, "records": {k: {"names": [v]} for k, v in KEYS.items()}}),
        encoding="utf-8")
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.14", "base_versions": [4233]},
         "tables": {"save.keys": {"shards": ["tables/save.keys.json"]}}}), encoding="utf-8")
    _picture_set(root / "pictures" / "200", colours)
    pictures.forget()
    return gamedata.GameData(root, "200")


def test_a_ship_s_picture_is_its_seed_s_parts_as_a_png(tmp_path):
    data = _data(tmp_path)
    png = pictures.picture(data, FIGHTER.lower(), 0x1234)        # a save's path in any case
    assert png is not None and png.startswith(b"\x89PNG")
    wing = nd.resolve(nd.load_tables(tmp_path / "nmsdata" / "pictures" / "200" /
                                     "descriptors.json"), FIGHTER, 0x1234)
    w, h, rgba = c.read_png_rgba(png)
    blue = rgba[(3 * w + 3) * 4:(3 * w + 3) * 4 + 3] == bytes((0, 0, 255))
    assert blue == ("_WING_A" in wing)


def test_a_fixed_model_is_one_picture_for_every_seed(tmp_path):
    data = _data(tmp_path)
    assert pictures.picture(data, FIXED, 1) == pictures.picture(data, FIXED, 99)


def test_no_picture_until_the_data_says_its_colours_are_right(tmp_path):
    """A picture is drawn only when it is accurate."""
    data = _data(tmp_path, colours=False)
    assert pictures.picture(data, FIGHTER, 0x1234) is None


def test_no_picture_from_a_picture_set_of_another_format(tmp_path):
    data = _data(tmp_path)
    index = tmp_path / "nmsdata" / "pictures" / "200" / "index.json"
    index.write_text(index.read_text(encoding="utf-8").replace('"format": 2', '"format": 1'),
                     encoding="utf-8")
    pictures.forget()
    assert pictures.picture(data, FIGHTER, 0x1234) is None


def test_no_picture_for_a_model_the_data_does_not_draw_or_without_the_data(tmp_path):
    data = _data(tmp_path)
    assert pictures.picture(data, "MODELS/OTHER.SCENE.MBIN", 1) is None
    assert pictures.picture(None, FIGHTER, 1) is None
    bare = tmp_path / "bare"
    (bare / "sets" / "200").mkdir(parents=True)
    (bare / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.14", "base_versions": [4233]},
         "tables": {}}), encoding="utf-8")
    assert pictures.picture(gamedata.GameData(bare, "200"), FIGHTER, 1) is None


def test_a_broken_parts_file_gives_no_picture_not_an_error(tmp_path):
    data = _data(tmp_path)
    (tmp_path / "nmsdata" / "pictures" / "200" / "fighter_proc.parts").write_bytes(b"junk")
    pictures.forget()
    assert pictures.picture(data, FIGHTER, 7) is None


def test_a_picture_drawn_once_is_kept(tmp_path, monkeypatch):
    data = _data(tmp_path)
    first = pictures.picture(data, FIGHTER, 5)
    monkeypatch.setattr(c.PictureSet, "render", lambda *a, **k: pytest.fail("drawn again"))
    assert pictures.picture(data, FIGHTER, 5) is first


def test_an_asset_s_picture_comes_from_its_model_and_seed(tmp_path):
    from types import SimpleNamespace
    data = _data(tmp_path)
    ship = SimpleNamespace(kind="ship", model=FIGHTER, facts={"seed": "0x0000000000001234"})
    assert pictures.of_asset(data, ship) == pictures.picture(data, FIGHTER, 0x1234)
    pilot = SimpleNamespace(kind="frigate", model=FIGHTER, facts={})
    assert pictures.of_asset(data, pilot) is None


def test_its_save_s_legacy_flag_and_customisation_go_to_the_drawing_by_name(tmp_path, monkeypatch):
    """A ship's ShipUsesLegacyColours, a multi-tool's UseLegacyColours, and a
    fabricator build's CustomData, read by its fields' names (the save keeps them
    obfuscated)."""
    from types import SimpleNamespace
    data = _data(tmp_path)
    asked = []
    real = c.PictureSet.render

    def render(self, scene, seed, ids=None, legacy=False, custom=None, **k):
        asked.append((seed, legacy, custom))
        return real(self, scene, seed, ids, legacy, custom)
    monkeypatch.setattr(c.PictureSet, "render", render)
    ship = SimpleNamespace(kind="ship", model=FIGHTER, facts={"seed": "0x0000000000000009"})
    custom = {"a1B": ["^DROPS_COCKS13"], "c2D": [], "zZz": 1}
    assert pictures.of_asset(data, ship, {"legacy": True})
    assert pictures.of_asset(data, ship, {"custom": custom})
    assert pictures.of_asset(data, ship)
    assert asked == [(9, True, None),
                     (9, False, {"DescriptorGroups": ["^DROPS_COCKS13"], "Colours": [], "zZz": 1}),
                     (9, False, None)]


# --- the asset card ---------------------------------------------------------------------------

from .test_gui import app, world  # noqa: E402,F401 - the fixtures


def _card_pictures(page):
    return [w for w in page.detail.winfo_children() if getattr(w, "picture", None) is not None]


def test_the_card_shows_an_asset_s_picture_only_when_there_is_one(app, monkeypatch):
    from nms_savecraft.gui import pages_assets
    rgba = bytearray(b"\x00\x80\xff\xff" * (8 * 8))
    png = c.png_bytes(rgba, 8, 8)
    shown = []
    monkeypatch.setattr(pages_assets.pictures, "of_asset",
                        lambda data, asset, look=None: shown.append((asset.kind, look)) or png)
    page = app.show("assets")
    app.update()
    ship = next(i for i in page.tree.get_children() if page.rows.get(i) is not None
                and page.rows[i].asset.kind == "ship")
    page.tree.selection_set([ship])
    app.update()
    (label,) = _card_pictures(page)
    assert label.picture.width() <= 8 and shown == [("ship", None)]   # plain colours
    monkeypatch.setattr(pages_assets.pictures, "of_asset", lambda data, asset, look=None: None)
    page.tree.selection_set([])
    page.tree.selection_set([ship])
    app.update()
    assert _card_pictures(page) == []                       # none: no empty frame either


def test_a_picture_too_wide_for_the_card_is_shrunk_only_as_much_as_needed(app):
    """The ship is drawn about 20% larger: the card holds a picture up to
    PICTURE_ROOM across as it is; a wider one is shrunk by a fraction, not halved."""
    import tkinter as tk

    from nms_savecraft.gui import pages_assets
    for width, room, low in ((300, 320, 300), (460, 400, 300), (460, 320, 230), (2000, 320, 200)):
        image = tk.PhotoImage(master=app, width=width, height=10)
        shown = pages_assets.fitted(image, room).width()
        assert low <= shown <= room, (width, room, shown)
    assert pages_assets.PICTURE_ROOM * 1.5 >= 460            # 460 px fits at 150% text scale


def _as_nmsp3(there: Path) -> None:
    """The made-up set packed as NMSP3 is: lzma, the same planes and header."""
    import lzma
    for path in there.glob("*.parts"):
        data = path.read_bytes()
        n = struct.unpack_from("<I", data, 6)[0]
        header = json.loads(data[10:10 + n])
        blob, out = data[10 + n:], b""
        for layer in header["layers"]:
            packed = lzma.compress(zlib.decompress(blob[layer["off"]:layer["off"] + layer["len"]]))
            layer["off"], layer["len"] = len(out), len(packed)
            out += packed
        header.update(codec="lzma", depth_bits=10)
        raw = json.dumps(header).encode()
        path.write_bytes(b"NMSP3\n" + struct.pack("<I", len(raw)) + raw + out)
    textures = json.loads((there / "textures.json").read_text(encoding="utf-8"))
    blob, out = (there / "textures.bin").read_bytes(), b""
    for record in textures.values():
        packed = lzma.compress(zlib.decompress(blob[record["o"]:record["o"] + record["n"]]))
        record["o"], record["n"] = len(out), len(packed)
        out += packed
    (there / "textures.bin").write_bytes(out)
    (there / "textures.json").write_text(json.dumps(textures), encoding="utf-8")
    index = json.loads((there / "index.json").read_text(encoding="utf-8"))
    index.update(format=3, codec="lzma")
    (there / "index.json").write_text(json.dumps(index), encoding="utf-8")


def test_an_nmsp3_set_draws_the_same_picture(tmp_path):
    """The sprites come in a format that compresses better: NMSP3, lzma."""
    data = _data(tmp_path)
    before = pictures.picture(data, FIGHTER, 0x1234)
    _as_nmsp3(tmp_path / "nmsdata" / "pictures" / "200")
    pictures.forget()
    after = pictures.picture(data, FIGHTER, 0x1234)
    assert before is not None and after == before


def test_a_broken_lzma_blob_gives_no_picture_not_an_error(tmp_path):
    data = _data(tmp_path)
    there = tmp_path / "nmsdata" / "pictures" / "200"
    _as_nmsp3(there)
    (there / "textures.bin").write_bytes(b"\x00" * 64)
    pictures.forget()
    assert pictures.picture(data, FIGHTER, 0x1234) is None
