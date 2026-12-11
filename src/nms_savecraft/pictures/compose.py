"""Runtime: draw a ship or multi-tool picture in the game's colours from its seed, as PNG.
Kept in step with the game data (with fit_box); imports made relative.

Python 3.12 standard library only (json, zlib, lzma, struct). Reads a picture set made by
the game-data export (index.json + palettes.json + recipes.json + textures.json/.bin + *.parts).

    from compose import PictureSet, png_bytes
    pics = PictureSet("<game data>/pictures/<build>")
    rgba, size = pics.render("MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN", seed)
    open("ship.png", "wb").write(png_bytes(rgba, size, size))
    # parts: nms_descriptor.resolve(); colours: nms_colour (palette table, option pick, combine)

A layer is drawn when every node name in its gate passes node_on(). Per pixel the nearest layer
wins (larger depth = nearer). The pixel's colour = its surface's colour texture at (u, v), times
the pixel's shade. A surface is a texture recipe (coloured from the seed), a plain texture, or a
flat material colour.
"""

from __future__ import annotations

import json
import lzma
import re
import struct
import zlib
from pathlib import Path

from . import colour as nc
from . import descriptor as nd

BACKGROUND = (0, 0, 0, 0)

#: CharacterCustomisationData place -> customisation palette (customisationcolourpalettes.mbin)
#: used when the entry's PaletteID is empty. Places: from the game data.
PLACE_PALETTE = {0: "PLAYER", 1: "VEHICLE", 9: "BIKE", 10: "TRUCK", 11: "WHEELEDBIKE", 12: "HOVERCRAFT",
                 13: "SUBMARINE", 14: "MECH", 15: "FREIGHTER", 16: "PET", 23: "PIRATEFREIGHTER", 24: "SKIFF",
                 **{i: "SHIP" for i in (3, 4, 5, 6, 7, 8, 17, 18, 19, 20, 21, 22)}}


class Parts:
    def __init__(self, header: dict, blob: bytes):
        self.header = header
        self.blob = blob
        self.size = header["size"]
        self.layers = header["layers"]
        self.materials = header.get("materials", [])
        self.uses = header.get("uses")
        self.surfaces = header.get("surfaces", [{}])

    def shown_materials(self, ids: set[str]) -> list:
        """Recipe ids of the materials the game builds the option groups from: those of the shown
        parts only, each material once, in the game's order (checked against the game)."""
        if self.uses is None:                     # older header: every material
            return list(self.materials)
        out: list[int] = []
        for mi, gate in self.uses:
            if mi not in out and all(node_on(g, ids) for g in gate):
                out.append(mi)
        return [self.materials[mi] for mi in out]

    @classmethod
    def load(cls, path: str | Path) -> "Parts":
        data = Path(path).read_bytes()
        if not (data.startswith(b"NMSP3\n") or data.startswith(b"NMSP2\n")):
            raise ValueError("not an NMSP3 (or NMSP2) .parts file")
        n = struct.unpack_from("<I", data, 6)[0]
        header = json.loads(data[10:10 + n].decode("utf-8"))
        return cls(header, data[10 + n:])

    def pixels(self, layer: dict) -> tuple[list, bytes, bytes, bytes, bytes]:
        """(depth list, surface, u, v, shade planes) of one layer's cropped box."""
        raw = unpack(self.header.get("codec", "zlib"), self.blob[layer["off"]:layer["off"] + layer["len"]])
        w, h = layer["box"][2], layer["box"][3]
        n = w * h
        hi, lo = raw[:n], raw[n:2 * n]
        depth = [0] * n
        for y in range(h):
            acc = 0
            for i in range(y * w, y * w + w):
                acc = (acc + ((hi[i] << 8) | lo[i])) & 0xFFFF
                depth[i] = acc
        return depth, raw[2 * n:3 * n], raw[3 * n:4 * n], raw[4 * n:5 * n], raw[5 * n:6 * n]


def unpack(codec: str, blob: bytes) -> bytes:
    """A layer or texture blob: lzma (NMSP3, index "codec": "lzma") or zlib (NMSP2)."""
    return lzma.decompress(blob) if codec == "lzma" else zlib.decompress(blob)


def node_on(name: str, ids: set[str]) -> bool:
    """A gating node (its name is stored upper-cased, LODn removed) is on when the
    name cut to 31 characters, or its first 15 characters, is one of the resolved ids (some
    authored ids were cut to 15 characters, e.g. _SCLASSSHIP_ROY for node _SClassShip_Royal)."""
    return name[:31] in ids or name[:15] in ids


def visible(layer: dict, ids: set[str]) -> bool:
    return all(node_on(g, ids) for g in layer["gate"])


class PictureSet:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.index = json.loads((self.folder / "index.json").read_text(encoding="utf-8"))
        self.palettes = json.loads((self.folder / self.index.get("palettes", "palettes.json")).read_text(encoding="utf-8"))
        self.recipes = json.loads((self.folder / self.index.get("recipes", "recipes.json")).read_text(encoding="utf-8"))
        self.tex_index = json.loads((self.folder / self.index.get("textures", "textures.json")).read_text(encoding="utf-8"))
        self.tex_blob = (self.folder / self.index.get("textures", "textures.json").replace(".json", ".bin")).read_bytes()
        self.tables = nd.load_tables(self.folder / self.index.get("descriptors", "descriptors.json"))
        self._parts: dict[str, Parts] = {}
        self._tex: dict[str, tuple] = {}

    def parts(self, scene: str) -> Parts:
        scene = scene.upper()
        if scene not in self._parts:
            self._parts[scene] = Parts.load(self.folder / self.index["models"][scene]["parts"])
        return self._parts[scene]

    def texture(self, tid: str) -> tuple:
        """(w, h, RGBA bytes) of a stored texture."""
        if tid not in self._tex:
            r = self.tex_index[tid]
            self._tex[tid] = (r["w"], r["h"], unpack(self.index.get("codec", "zlib"),
                                                     self.tex_blob[r["o"]:r["o"] + r["n"]]))
        return self._tex[tid]

    def sample(self, tid: str, u: float, v: float) -> tuple:
        w, h, px = self.texture(tid)
        x = int(u * w) % w
        y = int(v * h) % h
        o = (y * w + x) * 4
        return px[o] / 255.0, px[o + 1] / 255.0, px[o + 2] / 255.0, px[o + 3] / 255.0

    def average(self, tex: dict) -> tuple:
        """The shader's average colour: the recipe's when OverrideAverageColour, else the texture's."""
        if tex.get("o"):
            return tuple(tex.get("v", (0.5, 0.5, 0.5, 1.0)))
        r = self.tex_index.get(tex.get("f") or "")
        return tuple(r["a"]) if r else (0.5, 0.5, 0.5, 1.0)

    def colours(self, scene: str, seed: int | None, legacy: bool = False, custom: dict | None = None,
                ids=None, ctx: str = "", table_seed: int | None = None) -> dict:
        """Everything that decides the colours: palette table, groups, picks.

        ids: the shown parts (computed when None). ctx: the texture context name; "" for a
        player's ship or multi-tool (NPC police ships use "POLICE").

        legacy: the save's UseLegacyColours (multi-tool) / ShipUsesLegacyColours[slot] (ship).
        custom: the save's CustomData of a customised (fabricator-built) asset, or None. Its
        Colours give an explicit palette table; its TextureOptions pre-pick options (no draws)."""
        parts = self.parts(scene)
        cdata = self.custom_data()
        if custom and custom.get("Colours"):
            seeded = (nc.palette_table(self.palettes["base"], table_seed) if table_seed is not None else None)
            table = nc.custom_table(custom, cdata.get("palettes", {}), base=seeded)
        else:
            table = nc.palette_table(self.palettes["legacy" if legacy else "base"],
                                     seed if table_seed is None else table_seed, legacy)
        if ids is None:
            ids = self.ids(scene, seed, custom)
        recs = [self.recipes.get(r) if r else None for r in parts.shown_materials(set(ids))]
        groups = nc.build_groups(recs, ctx)
        presets = nc.custom_presets(custom, cdata.get("options", {})) if custom else []
        if presets:
            picks = nc.pick_reuse(groups, presets, table, recs, ctx=ctx)
        else:
            picks = nc.pick(groups, seed, table, recs, ctx=ctx)
        return {"table": table, "groups": groups, "picks": picks}

    def customisation(self, entry: dict, place: int | None = None, stored: list | None = None) -> dict | None:
        """The look a CharacterCustomisationData[place] entry stands for: its CustomData when that
        holds parts, colours or texture options, else the Data of its SelectedPreset, else None (the
        seeded look). SelectedPreset is either a built-in preset of the picture set (DEFAULT_* for an
        exocraft, pet or rod never customised, e.g. ^DEFAULT_VEHICLE; START_*, GEK_3, BUI_DEFAULT, ...
        for the player) or ^OUTFITn = stored[n-1], n clamped to 1-6 (as the game resolves it).

        stored: the save's stored looks for this place: PlayerStateData.Outfits for place 0,
        CustomTruckPresets for place 10. Without it an ^OUTFITn entry gives None.

        An empty PaletteID takes the place's own customisation palette (PLACE_PALETTE), which the
        colours snap to (checked in the game: the Nomad's preset orange 0.518 shows as 0.52)."""
        cd = (entry or {}).get("CustomData") or {}
        if not (cd.get("DescriptorGroups") or cd.get("Colours") or cd.get("TextureOptions")):
            name = str((entry or {}).get("SelectedPreset", "")).lstrip("^")
            m = re.fullmatch(r"OUTFIT(-?\d+)", name)
            if m:
                k = min(max(int(m.group(1)) - 1, 0), 5)
                cd = (stored or [])[k] if k < len(stored or []) else None
                if not any((cd or {}).get(f) for f in ("DescriptorGroups", "Colours", "TextureOptions")):
                    return None                     # an empty slot, as for CustomData
            else:
                cd = self.custom_data().get("presets", {}).get(name)
            if cd is None:
                return None
        if place in PLACE_PALETTE and not str(cd.get("PaletteID", "")).lstrip("^"):
            cd = dict(cd, PaletteID=PLACE_PALETTE[place])
        return cd

    def custom_data(self) -> dict:
        if not hasattr(self, "_custom"):
            p = self.folder / self.index.get("custom", "custom.json")
            self._custom = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        return self._custom

    def ids(self, scene: str, seed: int | None, custom: dict | None = None) -> list[str]:
        """The parts: a customised asset's DescriptorGroups (expanded), else the seed."""
        scene = scene.upper()
        groups = [str(g).lstrip("^") for g in (custom or {}).get("DescriptorGroups", [])]
        if groups:
            table = self.custom_data().get("groups", {})
            selected = [i for g in groups for i in table.get(g, [])]
            return nd.resolve_selected(self.tables, scene, selected)
        return nd.resolve(self.tables, scene, seed) if scene in self.tables else []

    def render(self, scene: str, seed: int | None, ids=None, legacy: bool = False, custom: dict | None = None,
               background=BACKGROUND, table_seed: int | None = None) -> tuple[bytearray, int]:
        """RGBA bytes (size*size*4) and size. ids: computed when None (a model without a descriptor
        shows only its always-on parts). custom: the save's CustomData for a fabricator-built ship
        (CharacterCustomisationData[slot + (3 if slot < 6 else 11)].CustomData), else None.

        Companion (Pets[i]): scene from the creature filename table, ids = Pets[i].Descriptors
        (without '^'), seed = CreatureSeed, table_seed = ColourBaseSeed when its valid flag is
        set, else CreatureSeed (checked in the game 2026-11-18: 16 of 17 pets)."""
        parts = self.parts(scene)
        if ids is None:
            ids = self.ids(scene, seed, custom)
        want = set(ids)
        picks = self.colours(scene, seed, legacy, custom, ids=want, table_seed=table_seed)["picks"]
        size = parts.size
        surf_fn = []
        for s in parts.surfaces:
            if s.get("r") and s["r"] in self.recipes:
                stack = nc.layer_stack(self.recipes[s["r"]], picks)
                fn = nc.combine(stack, self.sample, self.average) if stack else None
            elif s.get("k") is not None:                  # a material without a texture: its colour
                fn = (lambda c: (lambda u, v: (c[0], c[1], c[2], 1.0)))(s["k"])
            elif s.get("t") and s["t"] in self.tex_index:
                tid = s["t"]
                fn = (lambda t: (lambda u, v: self.sample(t, u, v)))(tid)
            else:
                fn = None
            surf_fn.append(fn)
        memo: dict[int, tuple] = {}
        steps = float(parts.header.get("uv_steps", 256))
        rgba = bytearray(bytes(background) * (size * size))
        depth = [0] * (size * size)
        for layer in parts.layers:
            if not visible(layer, want):
                continue
            x0, y0, w, h = layer["box"]
            dl, sp, up, vp, hp = parts.pixels(layer)
            for y in range(h):
                row = (y0 + y) * size + x0
                src = y * w
                for x in range(w):
                    o = src + x
                    d = dl[o]
                    if d == 0:
                        continue
                    i = row + x
                    if d <= depth[i]:
                        continue
                    depth[i] = d
                    surf, u8, v8, shade = sp[o], up[o], vp[o], hp[o]
                    key = (surf << 16) | (u8 << 8) | v8
                    col = memo.get(key)
                    if col is None:
                        fn = surf_fn[surf] if surf < len(surf_fn) else None
                        if fn is None:
                            col = (0.6, 0.6, 0.6)
                        else:
                            c = fn((u8 + 0.5) / steps, (v8 + 0.5) / steps)
                            col = (c[0], c[1], c[2])
                        memo[key] = col
                    k = shade / 255.0
                    j = i * 4
                    rgba[j] = min(255, int(col[0] * k * 255 + 0.5))
                    rgba[j + 1] = min(255, int(col[1] * k * 255 + 0.5))
                    rgba[j + 2] = min(255, int(col[2] * k * 255 + 0.5))
                    rgba[j + 3] = 255
        return rgba, size


def crop(rgba: bytes, size: int, margin: int = 4) -> tuple[bytes, int, int]:
    """The drawn part of a picture plus a margin: (RGBA bytes, width, height)."""
    xs, ys = [], []
    for y in range(size):
        row = rgba[y * size * 4:(y + 1) * size * 4]
        alpha = row[3::4]
        if any(alpha):
            ys.append(y)
            first = next(i for i, a in enumerate(alpha) if a)
            last = size - 1 - next(i for i, a in enumerate(reversed(alpha)) if a)
            xs += [first, last]
    if not ys:
        return bytes(rgba), size, size
    x0, x1 = max(0, min(xs) - margin), min(size - 1, max(xs) + margin)
    y0, y1 = max(0, ys[0] - margin), min(size - 1, ys[-1] + margin)
    w, h = x1 - x0 + 1, y1 - y0 + 1
    out = bytearray()
    for y in range(y0, y1 + 1):
        out += rgba[(y * size + x0) * 4:(y * size + x1 + 1) * 4]
    return bytes(out), w, h


def fit_box(rgba: bytes, width: int, height: int, box_w: int, box_h: int) -> tuple[bytes, int, int]:
    """Scale a picture (width x height RGBA) to the largest size that fits box_w x box_h, keeping its
    shape: (RGBA bytes, w, h). Area average down, bilinear up; colours weighted by alpha so the
    edges stay clean.

    Show every picture this way, after crop(), into the same box. Pictures differ in
    pixel size (a long ship's crop is 402 x 184, a Starborn ship's 402 x 242, a procedural ship's
    can be 226 x 117), so a whole-number shrink (Tk's subsample(ceil(h / box_h))) halves some and
    not others."""
    k = min(box_w / width, box_h / height)
    tw, th = max(1, int(width * k + 1e-9)), max(1, int(height * k + 1e-9))
    out = bytearray(tw * th * 4)
    for ty in range(th):
        sy0, sy1 = ty / k, (ty + 1) / k
        for tx in range(tw):
            if k >= 1:
                fx, fy = (tx + 0.5) / k - 0.5, (ty + 0.5) / k - 0.5
                ix, iy = int(fx // 1), int(fy // 1)
                ax, ay = fx - ix, fy - iy
                taps = ((ix, iy, (1 - ax) * (1 - ay)), (ix + 1, iy, ax * (1 - ay)),
                        (ix, iy + 1, (1 - ax) * ay), (ix + 1, iy + 1, ax * ay))
            else:
                sx0, sx1 = tx / k, (tx + 1) / k
                taps = [(x, y, 1.0) for y in range(int(sy0), max(int(sy0) + 1, -int(-sy1 // 1)))
                        for x in range(int(sx0), max(int(sx0) + 1, -int(-sx1 // 1)))]
            r = g = b = a = wsum = 0.0
            for x, y, wt in taps:
                x, y = min(max(x, 0), width - 1), min(max(y, 0), height - 1)
                j = (y * width + x) * 4
                al = rgba[j + 3] / 255.0 * wt
                r += rgba[j] * al
                g += rgba[j + 1] * al
                b += rgba[j + 2] * al
                a += al
                wsum += wt
            if a <= 0:
                continue
            j = (ty * tw + tx) * 4
            out[j] = min(255, int(r / a + 0.5))
            out[j + 1] = min(255, int(g / a + 0.5))
            out[j + 2] = min(255, int(b / a + 0.5))
            out[j + 3] = min(255, int(255 * a / (wsum or 1) + 0.5))
    return bytes(out), tw, th


def png_bytes(rgba: bytes, width: int, height: int) -> bytes:
    """An RGBA8 PNG (filter 0 on every row), stdlib only."""
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
    stride = width * 4
    raw = b"".join(b"\x00" + bytes(rgba[y * stride:(y + 1) * stride]) for y in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            # level 1: a picture shown at once, kept in memory; 9 took several times longer for
            # a few percent smaller (responsiveness, 2026-11-23)
            + chunk(b"IDAT", zlib.compress(raw, 1))
            + chunk(b"IEND", b""))


def read_png_rgba(data: bytes) -> tuple[int, int, bytes]:
    """Decoder for the PNGs png_bytes writes (RGBA8, filter 0), used by the tests."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat = 8, b""
    w = h = 0
    while pos < len(data):
        n = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h = struct.unpack_from(">II", body, 0)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    stride = w * 4
    out = bytearray()
    for y in range(h):
        row = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        if row[0] != 0:
            raise ValueError("only filter 0 is supported")
        out += row[1:]
    return w, h, bytes(out)
