"""Runtime: draw a corvette picture from its save objects, as RGBA. Python 3.12 standard library only.

Kept in step with the game data (the full NMSP3 set); imports made relative.

Reads corvettes.json + corvettes.bin + corvette_textures.json/.bin from a picture set folder
(made by the game-data export).

    from corvette import CorvetteSet
    cs = CorvetteSet("<game data>/pictures/<build>")
    base = <PersistentPlayerBases entry with BaseType PlayerShipBase and UserData == ship slot>
    rgba, size = cs.render(base["Objects"])

How the game builds a corvette (7.14, from the game data):
- Every save object (ObjectID ^B_..., Position, Up, At, UserData) is a corvette module. Its
  placement scene has snap points; each snap point carries sockets named X_Out_ / X_In_. Two
  modules join where one's X_Out_ and the other's X_In_ sit at the same place.
- The module's placement rules (GcBasePlacementComponentData) then add parts: a rule's
  conditions test whether a snap point (or one out socket) is joined, optionally to a given
  object id; the part goes at the rule's locator. A part id names one scene per style; the
  module's style (BIGGS_A, BIGGS_STR_C, ...) picks it.
- UserData: low byte = palette (an index into the base-building palette list; BIGGS0-15 are
  99-114), bits 24-31 = the material (BIGGS_A-D = 0-3) = the layer of the corvette texture arrays.
- Paint (ubershader, flags _F53_COLOURISABLE + _F55_MULTITEXTURE): colour = diffuse layer at the
  pixel, multiplied by palette colour k where k = 4 - round(4 * colourise mask); k = 4 is no paint.

Each part is drawn from a pre-rendered sprite (orthographic, same camera as the ship pictures),
one per part scene and orientation; the corvette is put together at a fixed scale (px per metre)
and then resized to the picture size.
"""

from __future__ import annotations

import json
import lzma
import math
import re
import zlib
from pathlib import Path

SNAP_EPS = 0.05
_SOCK = re.compile(r"^(.*)_(Out|In)_(\d*)$")


def _sock(name: str) -> tuple[str, str]:
    m = _SOCK.match(name)
    return (m.group(1), m.group(2)) if m else (name, "")


def _norm(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v], n


def object_matrix(o: dict) -> list:
    """3x4 matrix of a save object: columns right (Up x At), Up, At; translation Position."""
    up, su = _norm(o["Up"])
    at, sa = _norm(o["At"])
    x = [up[1] * at[2] - up[2] * at[1], up[2] * at[0] - up[0] * at[2], up[0] * at[1] - up[1] * at[0]]
    p = o["Position"]
    return [[x[0] * su, up[0] * su, at[0] * sa, p[0]],
            [x[1] * su, up[1] * su, at[1] * sa, p[1]],
            [x[2] * su, up[2] * su, at[2] * sa, p[2]]]


def mul(a, b):
    return [[a[r][0] * b[0][c] + a[r][1] * b[1][c] + a[r][2] * b[2][c] + (a[r][3] if c == 3 else 0.0)
             for c in range(4)] for r in range(3)]


def apply(m, p):
    return [m[r][0] * p[0] + m[r][1] * p[1] + m[r][2] * p[2] + m[r][3] for r in range(3)]


def rot_key(m) -> tuple[str, float]:
    """(key of the nearest axis-aligned rotation, uniform scale) of a 3x4 matrix."""
    cols = []
    scale = 1.0
    for c in range(3):
        v = [m[r][c] for r in range(3)]
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        if c == 1:
            scale = n
        i = max(range(3), key=lambda r: abs(v[r]))
        cols.append([0, 0, 0])
        cols[-1][i] = 1 if v[i] > 0 else -1
    return ",".join(str(cols[c][r]) for r in range(3) for c in range(3)), scale


#: Most parts and canvas pixels a picture is drawn from (report 0.1.3.t1 F6): a real corvette
#: has a few hundred parts at most and fits a few thousand pixels a side; a save past either
#: (damaged or made up) gets no picture rather than minutes of drawing or all the memory.
MAX_PARTS = 2000
MAX_PIXELS = 4096 * 4096


class CorvetteSet:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.data = json.loads((self.folder / "corvettes.json").read_text(encoding="utf-8"))
        self.blob = (self.folder / "corvettes.bin").read_bytes()
        self.tex_index = json.loads((self.folder / "corvette_textures.json").read_text(encoding="utf-8"))
        self.tex_blob = (self.folder / "corvette_textures.bin").read_bytes()
        self._tex: dict[str, tuple] = {}
        self._unpack = lzma.decompress if self.data.get("codec") == "lzma" else zlib.decompress
        self._top = (1 << self.data.get("depth_bits", 16)) - 1

    # ---- assembly ------------------------------------------------------------------------------
    def assemble(self, objects: list) -> list:
        """[(scene index, 3x4 world matrix, object index)] for every part the game adds."""
        D = self.data
        placed: list = []
        sockets: dict = {}
        for i, o in enumerate(objects):
            oid = str(o.get("ObjectID", "")).lstrip("^")
            info = D["objects"].get(oid)
            if info is None:
                placed.append(None)
                continue
            pl = D["placements"][info["p"]]
            m = object_matrix(o)
            snaps = []
            for name, pos, socks in pl["snaps"]:
                k = tuple(round(x / SNAP_EPS) for x in apply(m, pos))
                snaps.append((name, k, socks))
                for s in socks:
                    b, d = _sock(s)
                    sockets.setdefault(k, []).append((i, b, d))
            placed.append((oid, m, pl, info, snaps))

        def partners(i, k, base, direction):
            want = "In" if direction == "Out" else "Out"
            return [j for j, b, d in sockets.get(k, ()) if j != i and b == base and d == want]

        def test(i, snaps, c):
            if c["k"] == "g":
                vals = [test(i, snaps, x) for x in c["c"]]
                return any(vals) if c["or"] else all(vals)
            hits = [s for s in snaps if s[0] == c["sp"]]
            sp = hits[c.get("spi", 0)] if c.get("spi", 0) < len(hits) else None
            if sp is None:
                joined = []
            elif c["k"] == "s":
                joined = [j for s in sp[2] for j in partners(i, sp[1], *_sock(s))]
            else:
                joined = partners(i, sp[1], *_sock(c["sock"])) if c["sock"] in sp[2] else []
            want = c.get("obj", "").lstrip("^")
            hit = any(placed[j] and placed[j][0] == want for j in joined) if want else bool(joined)
            return hit if c["snapped"] else not hit

        out = []
        for i, pe in enumerate(placed):
            if pe is None:
                continue
            _oid, m, pl, info, snaps = pe
            for r in pl["rules"]:
                vals = [test(i, snaps, c) for c in r["c"]]
                if vals and not (any(vals) if r["or"] else all(vals)):
                    continue
                styles = D["parts"].get(r["part"])
                if not styles:
                    continue
                si = styles.get(info["s"], styles.get("None", next(iter(styles.values()))))
                if si is None or si < 0:
                    continue              # an interior part: never seen from outside
                loc = pl["loc"].get(r["loc"]) if r["loc"] else None
                out.append((si, mul(m, loc) if loc else m, i))
        return out

    # ---- textures --------------------------------------------------------------------------------
    def texture(self, tid: str) -> tuple:
        if tid not in self._tex:
            r = self.tex_index[tid]
            self._tex[tid] = (r["w"], r["h"], r["c"], self._unpack(self.tex_blob[r["o"]:r["o"] + r["n"]]))
        return self._tex[tid]

    def sample(self, tid: str, u: float, v: float) -> tuple:
        w, h, ch, px = self.texture(tid)
        o = ((int(v * h) % h) * w + int(u * w) % w) * ch
        return tuple(px[o:o + ch])

    def palette(self, user_data: int, oid: str) -> tuple[list, int]:
        """(4 paint colours, material layer) of an object from its UserData."""
        D = self.data
        pi = user_data & 0xFF
        info = D["objects"].get(oid.lstrip("^"), {})
        group = D["palette_groups"].get(info.get("pg", ""), [])
        if pi not in group:
            pi = info.get("dp", group[0] if group else 0)
        mat = (user_data >> 24) & 0xFF
        return D["palettes"][pi], mat

    # ---- drawing ---------------------------------------------------------------------------------
    def sprite(self, si: int, key: str):
        sprites = self.data["scenes"][si]["sp"]
        if key in sprites:
            return sprites[key]
        if not sprites:
            return None
        want = [int(x) for x in key.split(",")]
        best = max(sprites, key=lambda k: sum(a * int(b) for a, b in zip(want, k.split(","))))
        return sprites[best]

    def render(self, objects: list, size: int = 420, margin: float = 0.03) -> tuple[bytearray, int]:
        D = self.data
        S = D["px_per_m"]
        yaw, pitch = D["view"]
        cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        cp, sp_ = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))

        def view(p):
            x, y, z = p
            x, z = cy * x + sy * z, -sy * x + cy * z
            return x, cp * y - sp_ * z, sp_ * y + cp * z

        blank = bytearray(size * size * 4), size
        if len(objects) > MAX_PARTS:            # a damaged or made-up save: no picture
            return blank
        parts = self.assemble(objects)
        draws = []
        for si, m, oi in parts:
            key, scale = rot_key(m)
            spr = self.sprite(si, key)
            if spr is None:
                continue
            ox, oy, oz = view((m[0][3], m[1][3], m[2][3]))
            draws.append((spr, ox * S, -oy * S, oz, scale, oi))
        if not draws:
            return bytearray(size * size * 4), size
        # canvas bounds at S px per metre
        x0 = min(dx + s[0] * sc for s, dx, _dy, _z, sc, _o in draws)
        y0 = min(dy + s[1] * sc for s, _dx, dy, _z, sc, _o in draws)
        x1 = max(dx + (s[0] + s[2]) * sc for s, dx, _dy, _z, sc, _o in draws)
        y1 = max(dy + (s[1] + s[3]) * sc for s, _dx, dy, _z, sc, _o in draws)
        if not all(map(math.isfinite, (x0, y0, x1, y1))) or \
                (x1 - x0 + 2) * (y1 - y0 + 2) > MAX_PIXELS:
            return blank                        # parts placed absurdly far apart
        W, H = int(x1 - x0) + 2, int(y1 - y0) + 2
        zbuf = [math.inf] * (W * H)
        pix = [None] * (W * H)
        for (bx, by, w, h, zmax, zr, off, ln, surfs), dx, dy, oz, sc, oi in draws:
            raw = self._unpack(self.blob[off:off + ln])
            n = w * h
            hi, lo = raw[:n], raw[n:2 * n]
            sp, up, vp, hp = raw[2 * n:3 * n], raw[3 * n:4 * n], raw[4 * n:5 * n], raw[5 * n:6 * n]
            depth = [0] * n
            for y in range(h):
                acc = 0
                for i in range(y * w, y * w + w):
                    acc = (acc + ((hi[i] << 8) | lo[i])) & 0xFFFF
                    depth[i] = acc
            ow = int(round(dx + bx * sc - x0))
            oh = int(round(dy + by * sc - y0))
            zk = zr * sc / self._top
            zb = oz + zmax * sc
            if abs(sc - 1.0) < 1e-3:
                for y in range(h):
                    row = (oh + y) * W + ow
                    if oh + y < 0 or oh + y >= H:
                        continue
                    for x in range(w):
                        o = y * w + x
                        d = depth[o]
                        if d == 0:
                            continue
                        z = zb - d * zk
                        k = row + x
                        if 0 <= ow + x < W and z < zbuf[k]:
                            zbuf[k] = z
                            pix[k] = (surfs[sp[o] - 1] if sp[o] else -1, up[o], vp[o], hp[o], oi)
            else:
                sw, shh = int(w * sc), int(h * sc)
                for y in range(shh):
                    yy = oh + y
                    if yy < 0 or yy >= H:
                        continue
                    srow = min(h - 1, int(y / sc)) * w
                    for x in range(sw):
                        o = srow + min(w - 1, int(x / sc))
                        d = depth[o]
                        if d == 0:
                            continue
                        z = zb - d * zk
                        k = yy * W + ow + x
                        if 0 <= ow + x < W and z < zbuf[k]:
                            zbuf[k] = z
                            pix[k] = (surfs[sp[o] - 1] if sp[o] else -1, up[o], vp[o], hp[o], oi)
        # colour the visible pixels
        steps = float(D["uv_steps"])
        surfaces = D["surfaces"]
        memo: dict = {}
        canvas = bytearray(W * H * 4)
        for k, p in enumerate(pix):
            if p is None:
                continue
            gs, u8, v8, shade, oi = p
            o = objects[oi]
            key = (gs, u8, v8, oi)
            col = memo.get(key)
            if col is None:
                col = self._colour(surfaces[gs] if gs >= 0 else None, (u8 + 0.5) / steps, (v8 + 0.5) / steps,
                                   int(o.get("UserData", 0) or 0), str(o.get("ObjectID", "")))
                memo[key] = col
            s = shade / 255.0
            j = k * 4
            canvas[j] = min(255, int(col[0] * s + 0.5))
            canvas[j + 1] = min(255, int(col[1] * s + 0.5))
            canvas[j + 2] = min(255, int(col[2] * s + 0.5))
            canvas[j + 3] = 255
        return fit(canvas, W, H, size, margin), size

    def _colour(self, surf, u, v, user_data, oid):
        if surf is None:
            return (150, 150, 150)
        if "k" in surf:                       # a material without a texture: its own colour
            return tuple(c * 255 for c in surf["k"])
        pal, layer = self.palette(user_data, oid)
        tex = surf["t"]
        layer = layer if layer < len(tex) else 0
        r, g, b = self.sample(tex[layer], u, v)[:3]
        masks = surf.get("c")
        if masks:
            m = self.sample(masks[layer if layer < len(masks) else 0], u, v)[0] / 255.0
            k = 4 - int(m * 4 + 0.5)
            if k < 4:
                c = pal[k]
                r = _l2s(_s2l(r / 255.0) * c[0]) * 255
                g = _l2s(_s2l(g / 255.0) * c[1]) * 255
                b = _l2s(_s2l(b / 255.0) * c[2]) * 255
        return (r, g, b)


def _s2l(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _l2s(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def fit(canvas: bytearray, W: int, H: int, size: int, margin: float) -> bytearray:
    """Resize the canvas (W x H RGBA) to fit size x size with a margin, centred; box filter down,
    bilinear up. Colours are averaged with alpha weights so the edges stay clean."""
    inner = size * (1 - 2 * margin)
    k = min(inner / W, inner / H)
    tw, th = max(1, int(W * k)), max(1, int(H * k))
    ox, oy = (size - tw) // 2, (size - th) // 2
    out = bytearray(size * size * 4)
    for ty in range(th):
        sy0, sy1 = ty / k, (ty + 1) / k
        for tx in range(tw):
            sx0, sx1 = tx / k, (tx + 1) / k
            acc = [0.0, 0.0, 0.0, 0.0]
            wsum = 0.0
            if k >= 1:                                   # upscale: nearest 2x2, bilinear
                fx, fy = (tx + 0.5) / k - 0.5, (ty + 0.5) / k - 0.5
                ix, iy = int(math.floor(fx)), int(math.floor(fy))
                ax, ay = fx - ix, fy - iy
                taps = ((ix, iy, (1 - ax) * (1 - ay)), (ix + 1, iy, ax * (1 - ay)),
                        (ix, iy + 1, (1 - ax) * ay), (ix + 1, iy + 1, ax * ay))
            else:
                taps = [(x, y, 1.0) for y in range(int(sy0), max(int(sy0) + 1, int(math.ceil(sy1))))
                        for x in range(int(sx0), max(int(sx0) + 1, int(math.ceil(sx1))))]
            for x, y, wt in taps:
                if 0 <= x < W and 0 <= y < H:
                    j = (y * W + x) * 4
                    a = canvas[j + 3] / 255.0 * wt
                    acc[0] += canvas[j] * a
                    acc[1] += canvas[j + 1] * a
                    acc[2] += canvas[j + 2] * a
                    acc[3] += a
                    wsum += wt
            if acc[3] <= 0:
                continue
            j = ((oy + ty) * size + ox + tx) * 4
            out[j] = int(acc[0] / acc[3] + 0.5)
            out[j + 1] = int(acc[1] / acc[3] + 0.5)
            out[j + 2] = int(acc[2] / acc[3] + 0.5)
            out[j + 3] = min(255, int(255 * acc[3] / (wsum or 1) + 0.5))
    return out
