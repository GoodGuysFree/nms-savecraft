"""Tests of the colour port and the NMSP2 compositor, ported from the reference
implementation's tests: package imports, and the tests of its own private tools left out. Set
NMS_PICTURES to a picture set folder for the real-data tests."""

import os
import time
import unittest
from pathlib import Path

from nms_savecraft.pictures import colour as nc
from nms_savecraft.pictures import compose
from nms_savecraft.pictures import descriptor as nd

PICS = os.environ.get("NMS_PICTURES")


def palettes(n_colours: int = 5) -> list:
    """66 synthetic palettes: colour i of palette p = (p/66, i/64, 0.5)."""
    return [{"n": n_colours, "c": [[p / 66.0, i / 64.0, 0.5, 1.0] for i in range(64)]} for p in range(66)]


def recipe(layers: list) -> dict:
    full = layers + [{"n": "", "g": "", "p": 1.0, "m": False, "t": []}] * (8 - len(layers))
    return {"u": False, "l": full}


def tex(name, alt=0, pal=10, p=1.0, f="t.dds", use=0):
    return {"n": name, "a": alt, "q": pal, "p": p, "x": False, "o": False, "v": [0, 0, 0, 0], "u": use, "f": f}


class Quantise(unittest.TestCase):
    def test_rounding_by_num_colours(self):
        self.assertEqual(nc.quantise(37, 1), 0)
        self.assertEqual(nc.quantise(37, 2), 36)   # _4: {0, 4, 32, 36}
        self.assertEqual(nc.quantise(37, 3), 5)    # _8: column only
        self.assertEqual(nc.quantise(37, 4), 36)   # _16
        self.assertEqual(nc.quantise(37, 5), 37)   # All


class PaletteTable(unittest.TestCase):
    def test_shape_and_determinism(self):
        t1 = nc.palette_table(palettes(), 0x1234ABCD9876)
        t2 = nc.palette_table(palettes(), 0x1234ABCD9876)
        self.assertEqual(len(t1), 66)
        self.assertTrue(all(len(c) == 5 and len(i) == 5 for c, i in t1))
        self.assertEqual(nc.table_hex(t1), nc.table_hex(t2))
        self.assertEqual(len(nc.table_hex(t1)), 660)

    def test_warrior_family_share_draws(self):
        t = nc.palette_table(palettes(), 42)
        self.assertEqual(t[32][1], t[35][1])     # same seed1 draws, same palette size -> same indices
        self.assertEqual(t[33][1], t[37][1])

    def test_no_duplicate_colours_in_a_palette(self):
        t = nc.palette_table(palettes(), 7)
        for cols, _idx in t:
            keys = {tuple(c[:3]) for c in cols}
            self.assertEqual(len(keys), 5)

    def test_legacy_differs_and_is_deterministic(self):
        a = nc.palette_table(palettes(), 99, legacy=True)
        b = nc.palette_table(palettes(), 99, legacy=True)
        self.assertEqual(nc.table_hex(a), nc.table_hex(b))
        self.assertNotEqual(nc.table_hex(a), nc.table_hex(nc.palette_table(palettes(), 99)))


class Groups(unittest.TestCase):
    def test_merge_by_name_and_group(self):
        r1 = recipe([{"n": "PAINT", "g": "", "p": 1.0, "m": False, "t": [tex("A"), tex("B")]}])
        r2 = recipe([{"n": "PAINT", "g": "", "p": 0.5, "m": False, "t": [tex("A")]}])
        g = nc.build_groups([r1, r2, None])
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["count"], 2)
        self.assertAlmostEqual(g[0]["prob"], 1.5)
        self.assertEqual([(o["key"][0], o["count"]) for o in g[0]["options"]], [("A", 2), ("B", 1)])

    def test_gameplay_use_filter(self):
        r = recipe([{"n": "X", "g": "", "p": 1.0, "m": False,
                     "t": [tex("A", use=nc.USE_MATCH), tex("B", use=nc.USE_NOT_MATCH)]}])
        self.assertEqual([o["key"][0] for o in nc.build_groups([r])[0]["options"]], ["B"])
        self.assertEqual([o["key"][0] for o in nc.build_groups([r], ctx="A")[0]["options"]], ["A"])


class Pick(unittest.TestCase):
    def test_always_on_layer_and_colour(self):
        r = recipe([{"n": "BASE", "g": "", "p": 1.0, "m": False, "t": [tex("ONLY", alt=2, pal=10)]}])
        t = nc.palette_table(palettes(), 5)
        e = nc.pick(nc.build_groups([r]), 5, t, [r])
        self.assertEqual(e[0]["option"], "ONLY")
        self.assertEqual(e[0]["colour"], t[10][0][2])

    def test_off_layer_keeps_the_default_entry(self):
        r = recipe([{"n": "DECAL", "g": "X", "p": 0.0, "m": False, "t": [tex("", alt=0, pal=4)]}])
        e = nc.pick(nc.build_groups([r]), 5, nc.palette_table(palettes(), 5), [r])
        self.assertEqual((e[0]["option"], e[0]["alt"], e[0]["palette"]), ("", 0, 4))
        # the game has no on/off flag: the default entry still matches a ""/Rock/Primary texture
        self.assertEqual(len(nc.layer_stack(r, e)), 1)

    def test_none_colour_is_zero(self):
        t = nc.palette_table(palettes(), 1)
        self.assertEqual(nc.table_colour(t, 4, nc.ALT_NONE), [0.0, 0.0, 0.0, 0.0])
        self.assertEqual(nc.table_colour(t, 4, 5), t[4][0][3])   # Unique -> colour 3

    def test_slot_is_seven_minus_layer(self):
        r = recipe([{"n": "TOP", "g": "", "p": 1.0, "m": False, "t": [tex("T")]},
                    {"n": "BASE", "g": "", "p": 1.0, "m": False, "t": [tex("B")]}])
        e = nc.pick(nc.build_groups([r]), 3, nc.palette_table(palettes(), 3), [r])
        self.assertEqual([s for s, _t, _c in nc.layer_stack(r, e)], [6, 7])


class Shader(unittest.TestCase):
    def test_no_recolour_keeps_the_texel(self):
        out = nc.recolour_texel((0.5, 0.25, 0.75, 1.0), (0.5, 0.5, 0.5, 1), (0, 0, 0, 0), False)
        self.assertAlmostEqual(nc._gam(out[0]), 0.5, places=4)

    def test_recolour_to_palette_hue(self):
        # a grey texel whose average is grey, recoloured to pure red: saturation stays 0 (min rule)
        out = nc.recolour_texel((0.5, 0.5, 0.5, 1.0), (0.5, 0.5, 0.5, 1.0), (1.0, 0.0, 0.0, 1.0), False)
        self.assertAlmostEqual(out[0], out[1], places=6)

    def test_first_layer_is_the_base(self):
        stack = [(0, {"f": "a", "x": False}, [0, 0, 0, 0]), (1, {"f": "b", "x": False}, [0, 0, 0, 0])]
        def sample(f, u, v):
            return (1.0, 0.0, 0.0, 1.0) if f == "a" else (0.0, 0.0, 1.0, 0.0)   # b fully transparent
        texel = nc.combine(stack, sample, lambda t: (0.5, 0.5, 0.5, 1.0))
        r, g, b, a = texel(0.5, 0.5)
        self.assertGreater(r, 0.99)
        self.assertLess(b, 0.01)


@unittest.skipUnless(PICS, "set NMS_PICTURES to a pictures folder")
class RealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pics = compose.PictureSet(PICS)

    def test_every_model_renders_quickly(self):
        for scene, info in self.pics.index["models"].items():
            ids = None
            if info["kind"] == "pet":        # a companion's parts are its save's Descriptors: show all
                ids = {g for L in self.pics.parts(scene).layers for g in L["gate"]}
            t = time.time()
            rgba, size = self.pics.render(scene, 0x1234ABCD9876, ids=ids)
            self.assertLess(time.time() - t, 2.0, scene)
            self.assertTrue(any(rgba[3::4]), scene)

    def test_exocraft_empty_customisation_takes_its_preset(self):
        """An exocraft never customised: CustomData empty, SelectedPreset ^DEFAULT_VEHICLE -> the
        preset's parts and white / orange paint, snapped to the place's palette."""
        entry = {"SelectedPreset": "^DEFAULT_VEHICLE", "CustomData": {"DescriptorGroups": [], "PaletteID": "^",
                                                                       "Colours": [], "TextureOptions": []}}
        cd = self.pics.customisation(entry, 9)
        self.assertEqual(cd["PaletteID"], "BIKE")
        self.assertTrue(cd["DescriptorGroups"])
        table = nc.custom_table(cd, self.pics.custom_data()["palettes"])
        self.assertEqual([round(c, 2) for c in table[10][0][1]], [1.0, 0.52, 0.0, 1.0])

    def test_index_names_each_exocraft_and_the_freighter_place(self):
        """index.json maps every VehicleOwnership index to a drawn scene and its customisation place,
        so Savecraft hard-codes neither."""
        import json
        index = json.loads((Path(PICS) / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["freighter_place"], 15)
        self.assertEqual({k: v["place"] for k, v in index["exocraft"].items()},
                         {"0": 1, "1": 9, "2": 10, "3": 11, "5": 13, "6": 14})
        for v in index["exocraft"].values():
            self.assertIn(v["scene"], index["models"])

    def test_corvette_set_loads_and_draws(self):
        """Two joined hab modules: the corvette set assembles parts for both and draws them."""
        from nms_savecraft.pictures import corvette
        cs = corvette.CorvetteSet(PICS)
        objs = [{"ObjectID": "^B_HAB_A", "Position": [0.0, 0.0, 0.0], "Up": [0.0, 1.0, 0.0], "At": [0.0, 0.0, 1.0],
                 "UserData": 99},
                {"ObjectID": "^B_HAB_A", "Position": [0.0, 0.0, 12.0], "Up": [0.0, 1.0, 0.0], "At": [0.0, 0.0, 1.0],
                 "UserData": 100}]
        parts = cs.assemble(objs)
        self.assertEqual({p[2] for p in parts}, {0, 1})
        rgba, size = cs.render(objs, size=200)
        self.assertEqual(size, 200)
        self.assertTrue(any(rgba[3::4]))

    def test_png_round_trip(self):
        scene = next(iter(self.pics.index["models"]))
        rgba, size = self.pics.render(scene, 1)
        data, w, h = compose.crop(rgba, size)
        ww, hh, back = compose.read_png_rgba(compose.png_bytes(data, w, h))
        self.assertEqual((ww, hh, back), (w, h, bytes(data)))


class Fixes18Nov(unittest.TestCase):
    """What the first check against the game corrected."""

    def test_palette_51_restarts_from_seed2(self):
        pals = [{"n": 5, "c": [[i / 64, 1 - i / 64, (i * 7 % 64) / 64, 1.0] for i in range(64)]}] * nc.N_PALETTES
        t = nc.palette_table(pals, 0x1234ABCD)
        # palettes 0 and 51 use identical palette data here, so a fresh seed2 stream gives the same picks
        self.assertEqual(t[0], t[51])

    def test_base_fallback_uses_the_layer_name(self):
        tex = {"n": "A", "a": 0, "q": 10, "p": 1.0, "x": False, "o": False, "v": [0, 0, 0, 1], "u": 0, "f": None}
        rec = {"u": False, "l": [{"n": "PAINT", "g": "", "p": 1.0, "m": False, "t": [dict(tex, n="P")]},
                                 {"n": "BASE", "g": "X", "p": 0.0, "m": False, "t": [tex]}]}
        table = nc.palette_table([{"n": 5, "c": [[0.5, 0.5, 0.5, 1.0]] * 64}] * nc.N_PALETTES, 1)
        groups = nc.build_groups([rec])
        picks = nc.pick(groups, 1, table, [rec])
        # BASE is never switched on (probability 0); pass 2 adds an entry for the layer NAMED BASE
        # (group "X"); the old rule (Group BASE or "") took the PAINT layer and added nothing
        self.assertTrue(any(e["layer"] == "BASE" and e["group"] == "X" and e["option"] == "A" for e in picks))

    def test_selected_parts_ignore_case(self):
        """Run 2: a hauler's customisation group names _ENGINES_S13xNEVER for the part _ENGINES_S13XNEVER."""
        tables = {"S": [{"t": "_ENGINES_", "d": [{"i": "_ENGINES_A", "n": "_Engines_A", "c": [], "r": []},
                                                 {"i": "_ENGINES_S13XNEVER", "n": "_Engines_S13xNEVER", "c": [],
                                                  "r": []}]}]}
        self.assertEqual(nd.resolve_selected(tables, "S", ["_ENGINES_S13xNEVER"]), ["_ENGINES_S13XNEVER"])

    def test_shown_materials_follow_the_parts(self):
        parts = compose.Parts({"size": 1, "layers": [], "materials": ["a", "b", "c"],
                               "uses": [[0, ["_X_1"]], [1, []], [0, []], [2, ["_X_2"]]]}, b"")
        self.assertEqual(parts.shown_materials({"_X_2"}), ["b", "a", "c"])
        self.assertEqual(parts.shown_materials({"_X_1"}), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
