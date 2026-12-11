"""The colours a procedural NMS model (ship, multi-tool, ...) gets from its seed.

Kept in step with the game data (the full NMSP3 set); imports made relative.

Python 3.12 standard library only. A port of the game's procedural texture code (game 7.14).
The steps, as the game takes them:

    palette table: 66 palettes x 5 colours filled from the seed (base palettes)
    one palette's 5 colour picks (two draws per colour, duplicates stepped over)
    colour lookup: the index rounded to the palette's NumColours
    option groups: every material's texture recipe layers merged by (Name, Group)
    one layer merged into the groups (probabilities summed, counted)
    option pick: layer on/off and one option per group, colour from the table
    per material: recipe layer i -> combine slot 7 - i, with the picked option
    combine: shader texture_frag_combine_diffuse_0.spv does the blend
    a texture's average colour = texel 0 of its smallest mip level

Data (game-data export): palettes.json {"base": [palette...], "legacy": [...]} with
palette = {"n": NumColours (0 Inactive, 1 _1, 2 _4, 3 _8, 4 _16, 5 All), "c": [[r,g,b,a] x 64]};
a recipe = {"u": AlwaysEnableUnnamedTextureLayers, "l": [layer x 8]} with
layer = {"n": Name, "g": Group, "p": Probability, "m": SelectToMatchBase, "t": [texture...]} and
texture = {"n": Name, "a": ColourAlt, "q": Palette, "p": Probability, "x": Multiply,
           "o": OverrideAverageColour, "v": AverageColour [r,g,b,a], "u": TextureGameplayUse,
           "f": texture file id}.

    table = palette_table(palettes["base"], seed)
    groups = build_groups([recipes[r] for r in model_recipe_ids])
    picks = pick(groups, seed, table)
    stack = layer_stack(recipe, picks)          # [(slot, texture, recolour rgba, multiply)]
    rgba = combine(stack, textures, avg_colours) # the material's colour texture

Status: follows the game's code and its shader; NOT yet compared with the game.
"""

from __future__ import annotations

import colorsys  # noqa: F401  (kept for readers comparing with the shader's own HSV)
import math

M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
MWC_A = 0x5A76F899
MIX_1 = 0x64DD81482CBD31D7
MIX_2 = 0xE36AA5C613612997
INV32 = 2.3283064365386963e-10  # 2**-32, as the game's double constant

# ColourAlt (TkPaletteTexture): Primary 0, Alternative1..4 = 1..4, Unique 5, MatchGround 6, None 7
ALT_MATCH, ALT_NONE = 6, 7
# TextureGameplayUse: IgnoreName 0, MatchName 1, DoNotMatchName 2
USE_IGNORE, USE_MATCH, USE_NOT_MATCH = 0, 1, 2
N_PALETTES = 66
#: TkPaletteTexture enums (libMBIN; checked against the game's use)
PALETTE_NAMES = ["Grass", "Plant", "Leaf", "Wood", "Rock", "Stone", "Crystal", "Sand", "Dirt", "Metal", "Paint",
                 "Plastic", "Fur", "Scale", "Feather", "Water", "Cloud", "Sky", "Space", "Underbelly", "Undercoat",
                 "Snow", "SkyHorizon", "SkyFog", "SkyHeightFog", "SkySunset", "SkyNight", "WaterNear", "SpaceCloud",
                 "SpaceBottom", "SpaceSolar", "SpaceLight", "Warrior", "Scientific", "Trader", "WarriorAlt",
                 "ScientificAlt", "TraderAlt", "RockSaturated", "RockLight", "RockDark", "PlanetRing", "Custom_Head",
                 "Custom_Torso", "Custom_Chest_Armour", "Custom_Backpack", "Custom_Arms", "Custom_Hands",
                 "Custom_Legs", "Custom_Feet", "Cave", "GrassAlt", "BioShip_Body", "BioShip_Underbelly",
                 "BioShip_Cockpit", "SailShip_Sails", "Freighter", "FreighterPaint", "PirateBase", "PirateAlt",
                 "SpaceStationBase", "SpaceStationAlt", "SpaceStationLights", "DeepWaterBioLum", "Slime", "Hulk"]
COLOUR_ALT_NAMES = ["Primary", "Alternative1", "Alternative2", "Alternative3", "Alternative4", "Unique",
                    "MatchGround", "None"]


def f32(x: float) -> float:
    """Round to IEEE single precision (the game does its sums in floats)."""
    import struct
    return struct.unpack("<f", struct.pack("<f", x))[0]


def mix(x: int) -> int:
    x &= M64
    x ^= x >> 33
    x = (x * MIX_1) & M64
    x ^= x >> 33
    x = (x * MIX_2) & M64
    x ^= x >> 33
    return x


class Rng:
    """The game's multiply-with-carry generator (same seeding as the descriptor resolver)."""

    __slots__ = ("lo", "hi")

    def __init__(self, seed: int | None):
        if seed is None:
            self.lo, self.hi = 1, 0
            return
        s = seed & M64
        s32 = s & M32
        self.lo = (s32 + (1 if s32 == 0 else 0)) & M32
        self.hi = (((s32 >> 16) | (s32 << 16)) & M32) ^ (s >> 32) ^ s32

    def copy(self) -> "Rng":
        r = Rng(None)
        r.lo, r.hi = self.lo, self.hi
        return r

    def step(self) -> int:
        x = MWC_A * self.lo + self.hi
        self.lo, self.hi = x & M32, x >> 32
        return self.lo

    def unit(self) -> float:
        """One draw as the pick uses it: float(lo * 2**-32) (double, then rounded to float)."""
        return f32(self.step() * INV32)

    def child_seed(self) -> int:
        lo1 = self.step()
        lo2 = self.step()
        return mix((lo2 << 32) | lo1)


# ---- palette table --------------------------------------------------------------------------------

def quantise(index: int, num_colours: int) -> int:
    """The colour index actually read for a palette with NumColours num_colours."""
    c = index % 8 if index >= 0 else -((-index) % 8)
    if num_colours == 1:
        return 0
    if num_colours == 2:   # _4
        return (c // 4 + int(index / 32) * 8) * 4
    if num_colours == 3:   # _8
        return c
    if num_colours == 4:   # _16
        return (c // 2 + int(index / 16) * 8) * 2
    return index


def _pick_colours(palettes: list, pal: int, rng: Rng, n: int = 5) -> tuple[list, list]:
    """One palette's picks for group 16 (base palettes), set 0: n colours and their raw indices."""
    p = palettes[pal]
    num = p["n"]
    colours, indices = [], []
    for _ in range(n):
        x1 = MWC_A * rng.lo + rng.hi
        x1lo = x1 & M32
        x2 = MWC_A * x1lo + (x1 >> 32)
        rng.lo, rng.hi = x2 & M32, x2 >> 32
        a, b = x1lo >> 29, (x2 & M32) >> 29
        if num == 1:
            idx = 0
        elif num == 2:
            idx = ((b >> 2) + (a >> 2) * 8) << 2
        elif num == 3:
            idx = b
        elif num == 4:
            idx = ((b >> 1) + (a >> 1) * 8) * 2
        else:
            idx = b + a * 8
        col = p["c"][quantise(idx, num)]
        for _try in range(64):
            if not any((col[0] - q[0]) ** 2 + (col[1] - q[1]) ** 2 + (col[2] - q[2]) ** 2 < INV32 for q in colours):
                break
            idx = (idx + 1) % 64
            col = p["c"][quantise(idx, num)]
        colours.append(list(col))
        indices.append(idx)
    return colours, indices


#: GcEnvironmentGlobals.DuplicateColourThreshold (+0x5B0, 1.0 in 7.14): legacy colours closer than
#: this (Euclidean RGB) to an earlier colour of the same palette are drawn again
DUPLICATE_COLOUR_THRESHOLD = 1.0


def _pick_colours_legacy(palettes: list, pal: int, rng: Rng, n: int = 5) -> tuple[list, list]:
    """Legacy palettes: up to 64 fresh draws per colour until it is far enough from
    the earlier ones; _8 palettes use the column only, every other palette all 64 entries."""
    p = palettes[pal]
    colours, indices = [], []
    for _ in range(n):
        for _attempt in range(64):
            x1 = MWC_A * rng.lo + rng.hi
            x1lo = x1 & M32
            x2 = MWC_A * x1lo + (x1 >> 32)
            rng.lo, rng.hi = x2 & M32, x2 >> 32
            a, b = x1lo >> 29, (x2 & M32) >> 29
            idx = b if p["n"] == 3 else b + a * 8
            col = p["c"][idx]
            if not any(math.sqrt((col[0] - q[0]) ** 2 + (col[1] - q[1]) ** 2 + (col[2] - q[2]) ** 2)
                       < DUPLICATE_COLOUR_THRESHOLD for q in colours):
                break
        colours.append(list(col))
        indices.append(idx)
    return colours, indices


def palette_table(palettes: list, seed: int | None, legacy: bool = False) -> list[tuple[list, list]]:
    """[(5 colours, 5 indices)] for the 66 palettes.

    legacy False: the palette table with group 16 (base palettes), set 0 (pass palettes["base"]);
    legacy True: the legacy table (pass palettes["legacy"]), used when the save marks the asset
    UseLegacyColours / ShipUsesLegacyColours."""
    table: list = [None] * N_PALETTES
    if legacy:
        rng = Rng(seed)
        for i in range(N_PALETTES):
            table[i] = _pick_colours_legacy(palettes, i, rng)
        seed1 = rng.copy().child_seed()
        for i in (32, 35, 34, 37, 33, 36):
            table[i] = _pick_colours_legacy(palettes, i, Rng(seed1))
        return table
    rng = Rng(seed)
    saved10 = None
    for i in range(0, 52):
        if i == 10:
            saved10 = rng.copy()
        table[i] = _pick_colours(palettes, i, rng)
    seed1 = rng.copy().child_seed()      # the game computes these in registers: the stream itself
    tmp = rng.copy()
    tmp.child_seed()
    seed2 = tmp.child_seed()
    for i in (32, 35, 34, 37, 33, 36):    # warrior / scientific / trader (+alts): same draws each
        table[i] = _pick_colours(palettes, i, Rng(seed1))
    table[0] = _pick_colours(palettes, 0, Rng(seed2))
    r2 = Rng(seed2)                       # the stream is set back to seed2 for palette 51
    table[51] = _pick_colours(palettes, 51, r2)
    r3 = Rng(r2.child_seed())
    for i in range(52, 66):
        table[i] = _pick_colours(palettes, i, saved10 if i == 56 else r3)
    return table


def table_hex(table: list) -> str:
    """A 'pal=' text form for comparison: 66 x 5 raw indices, two hex digits each."""
    return "".join(f"{i & 0xFF:02x}" for _cols, idx in table for i in idx)


def table_colour(table: list, palette: int, alt: int, match: list | None = None, force: bool = False) -> list:
    """The pick's colour for an option: ColourAlt 0-3 -> that colour, 4-5 -> colour 3,
    MatchGround (or force) -> the match colour, None -> (0, 0, 0, 0)."""
    if alt == ALT_MATCH or force:
        return list(match or [0.0, 0.0, 0.0, 0.0])
    if alt == ALT_NONE:
        return [0.0, 0.0, 0.0, 0.0]
    cols = table[palette][0]
    return list(cols[alt if alt <= 3 else 3])


# ---- option groups -----------------------------------------------------------------------------------

def _usable(tex: dict, ctx: str) -> bool:
    use = tex.get("u", 0)
    if use == USE_MATCH:
        return tex.get("n", "") == ctx
    if use == USE_NOT_MATCH:
        return ctx == ""
    return True


def build_groups(recipes: list, ctx: str = "") -> list[dict]:
    """Option groups for one model and one sampler slot.

    recipes: the texture recipe of each material, in the order the model lists its materials
    (None for a material without a recipe). Every layer with at least one texture is merged into
    the group with the same (Name, Group); its probability is summed and counted, its textures
    merged into options by (Name, ColourAlt, Palette)."""
    groups: list[dict] = []
    for rec in recipes:
        if not rec:
            continue
        always = rec.get("u", False)
        for layer in rec["l"]:
            texs = layer.get("t") or []
            if not texs:
                continue
            key = (layer.get("n", ""), layer.get("g", ""))
            g = None
            if not (always and len(texs) <= 1 and key[0] == ""):
                g = next((x for x in groups if x["key"] == key), None)
            if g is not None:
                g["count"] += 1
                g["prob"] = f32(g["prob"] + layer.get("p", 0.0))
                g["stmb"] = g["stmb"] or bool(layer.get("m"))
                for t in texs:
                    if not _usable(t, ctx):
                        continue
                    okey = (t.get("n", ""), t.get("a", 0), t.get("q", 0))
                    o = next((x for x in g["options"] if x["key"] == okey), None)
                    if o is not None:
                        o["count"] += 1
                        o["prob"] = f32(o["prob"] + t.get("p", 0.0))
                    else:
                        g["options"].append({"key": okey, "count": 1, "prob": f32(t.get("p", 0.0))})
                continue
            opts = [{"key": (t.get("n", ""), t.get("a", 0), t.get("q", 0)), "count": 1, "prob": f32(t.get("p", 0.0))}
                    for t in texs if _usable(t, ctx)]
            if opts:
                groups.append({"key": key, "count": 1, "prob": f32(layer.get("p", 0.0)),
                               "stmb": bool(layer.get("m")), "options": opts})
    return groups


def groups_text(groups: list) -> str:
    """A 'groups=' text form for comparison."""
    out = []
    for g in groups:
        opts = ";".join(f"{o['key'][0]}:{o['key'][1]}:{o['key'][2]}:{o['prob']:.4f}/{o['count']}"
                        for o in g["options"])
        out.append(f"{g['key'][0]}/{g['key'][1]}:{g['prob']:.4f}/{g['count']}:{int(g['stmb'])}[{opts}]")
    return "|".join(out)


# ---- the pick -----------------------------------------------------------------------------------------

#: an entry the pick leaves unset: option "", Primary, Rock, white.
#: The game keeps no on/off flag, so such an entry still matches a texture named "" that is
#: Rock / Primary (the game compares name, palette and ColourAlt only).
DEFAULT_ALT, DEFAULT_PALETTE, DEFAULT_COLOUR = 0, 4, (1.0, 1.0, 1.0, 1.0)


def _entry(layer: str, group: str) -> dict:
    return {"layer": layer, "group": group, "option": "", "alt": DEFAULT_ALT, "palette": DEFAULT_PALETTE,
            "colour": list(DEFAULT_COLOUR), "on": False}


def pick(groups: list, seed: int | None, table: list, recipes: list | None = None, match: list | None = None,
         force: bool = False, ctx: str = "") -> list[dict]:
    """Picked entries: one per group in group order, then per-material base fallbacks.

    entry = {"layer", "group", "option", "alt", "palette", "colour", "on"} ("on" is ours, for
    reading only: the game does not keep it)."""
    rng = Rng(seed)
    entries: list[dict] = []
    # pass 1: per group, one draw for on/off (only if its probability is above 0), one for the option
    for g in groups:
        e = _entry(g["key"][0], g["key"][1])
        p = f32(g["prob"] / g["count"])
        on = p > 0.0 and p > rng.unit()
        if on and not g["stmb"]:
            weights = [f32(o["prob"] / o["count"]) for o in g["options"]]
            total = 0.0
            for w in weights:
                total = f32(total + w)
            r2 = f32(rng.unit() * total)
            cum = 0.0
            for o, w in zip(g["options"], weights):
                cum = f32(cum + w)
                if cum > r2:
                    name, alt, pal = o["key"]
                    e.update(option=name, alt=alt, palette=pal, colour=table_colour(table, pal, alt, match, force),
                             on=True)
                    break
        entries.append(e)
    _base_fallbacks(entries, recipes, table, match, force, ctx)
    # pass 3: one draw per group, always; select-to-match-base groups take the option name of the
    # first entry whose layer Name is BASE or "" and whose Group is the group's Group
    for gi, g in enumerate(groups):
        r = rng.unit()
        p = f32(g["prob"] / g["count"])
        if p > r and g["stmb"]:
            _match_base(gi, g, entries, table, match, force)
    return entries


def _base_fallbacks(entries: list, recipes: list | None, table: list, match, force: bool, ctx: str) -> None:
    """Pass 2 of pick() / pick_reuse() (no draws): every material's first layer named BASE (or
    unnamed) that has textures must match an entry exactly, else an entry is added for it."""
    for rec in recipes or []:
        if not rec:
            continue
        layer = next((L for L in rec["l"] if L.get("n", "") in ("BASE", "") and L.get("t")), None)
        if layer is None:
            continue
        texs = layer["t"]
        exact, by_name = False, -1
        for e in list(entries):
            if e["layer"] != layer.get("n", "") or e["group"] != layer.get("g", ""):
                continue
            for j, t in enumerate(texs):
                if t.get("n", "") != e["option"]:
                    continue
                by_name = j
                if t.get("q", 0) == e["palette"] and t.get("a", 0) == e["alt"]:
                    exact = True
        if exact:
            continue
        chosen = texs[by_name] if by_name >= 0 and _usable(texs[by_name], ctx) else next(
            (t for t in texs if _usable(t, ctx)), None)
        if chosen is None:
            continue
        e = _entry(layer.get("n", ""), layer.get("g", ""))
        e.update(option=chosen.get("n", ""), alt=chosen.get("a", 0), palette=chosen.get("q", 0),
                 colour=table_colour(table, chosen.get("q", 0), chosen.get("a", 0), match, force), on=True)
        entries.append(e)


def _match_base(gi: int, g: dict, entries: list, table: list, match, force: bool) -> None:
    """Pass 3 for one select-to-match-base group: the option name of the first entry whose layer
    Name is BASE or "" and whose Group is the group's Group, if the group has that option."""
    for base in entries:
        if base["layer"] not in ("BASE", "") or base["group"] != g["key"][1]:
            continue
        o = next((o for o in g["options"] if o["key"][0] == base["option"]), None)
        if o is None:
            continue
        name, alt, pal = o["key"]
        entries[gi].update(option=name, alt=alt, palette=pal, colour=table_colour(table, pal, alt, match, force),
                           on=True)
        return


# ---- fabricator-built (customised) assets ---------------------------------------------------------

def snap_colour(colour: list, palette: dict) -> list:
    """A customisation colour snapped to its PaletteID palette: the first of the
    palette's NumColours entries within 1/256 on every channel, else the nearest (squared RGBA)."""
    count = (0, 1, 4, 8, 16, 64)[palette["n"]] if palette else 0
    best, best_d = list(colour), 3.4028234663852886e38
    for p in (palette["c"][:count] if palette else []):
        if all(abs(p[k] - colour[k]) <= 1.0 / 256.0 for k in range(4)):
            return list(p)
        d = sum((p[k] - colour[k]) ** 2 for k in range(4))
        if best_d > d:
            best, best_d = list(p), d
    return best


def custom_table(custom: dict, cpalettes: dict, base: list | None = None) -> list:
    """The explicit palette table a customised asset hands its colour task.

    custom: the save's CustomData ({"PaletteID", "Colours": [{"Palette": {"Palette", "ColourAlt"},
    "Colour"}]}); cpalettes: customisation palettes by ID (customisationcolourpalettes.mbin).
    Unset colours have alpha 0 (no recolour). Palettes whose colour k is unset take palette 43
    (Custom_Torso)'s colour k.

    base: a seeded palette table the custom colours are laid over (a player freighter: the fill
    seeded with CurrentFreighterHomeSystemSeed; checked in the game). Unset colours then keep
    base's."""
    unset = [1.0, 1.0, 1.0, 0.0]
    tab = [[list(unset) for _ in range(5)] for _ in range(N_PALETTES)]
    pal = cpalettes.get(str(custom.get("PaletteID", "")).lstrip("^"))
    for c in custom.get("Colours", []):
        p = c.get("Palette", {})
        try:
            pi = PALETTE_NAMES.index(p.get("Palette", "Rock"))
            ai = COLOUR_ALT_NAMES.index(p.get("ColourAlt", "Primary"))
        except ValueError:
            continue
        if ai <= 4:
            tab[pi][ai] = snap_colour(c.get("Colour", unset), pal)
    out = []
    for i in range(N_PALETTES):
        if base is not None:
            cols = [list(tab[i][k]) if tab[i][k][3] == 1.0 else list(base[i][0][k]) for k in range(5)]
        else:
            cols = [list(tab[i][k]) if tab[i][k][3] == 1.0 else list(tab[43][k]) for k in range(5)]
        out.append((cols, [0] * 5))
    return out


def custom_presets(custom: dict, texture_options: dict) -> list[dict]:
    """The save's TextureOptions as pre-picked entries, through
    charactercustomisationtextureoptiondata ({group id: {option id: [[layer, group, option], ...]}})."""
    out = []
    for t in custom.get("TextureOptions", []):
        grp = texture_options.get(str(t.get("TextureOptionGroupName", "")).lstrip("^"), {})
        for layer, group, option in grp.get(str(t.get("TextureOptionName", "")).lstrip("^"), []):
            e = _entry(layer, group)
            e.update(option=option, on=True)
            out.append(e)
    return out


def pick_reuse(groups: list, presets: list, table: list, recipes: list | None = None, match: list | None = None,
               ctx: str = "") -> list[dict]:
    """A task with pre-picked entries (a fabricator-built ship, say): no draws. Each group
    takes the option a preset names (exact name, palette and ColourAlt first, else the first
    option whose name a preset has), otherwise its first option. Then passes 2 and 3 as pick()."""
    entries: list[dict] = []
    for g in groups:
        e = _entry(g["key"][0], g["key"][1])
        exact, by_name, found = -1, 0, None
        for j, o in enumerate(g["options"]):
            name, alt, pal = o["key"]
            for pe in presets:
                if pe["layer"] != g["key"][0] or pe["group"] != g["key"][1] or pe["option"] != name:
                    continue
                if pe["palette"] == pal and pe["alt"] == alt:
                    exact, found = j, pe
                    break
                if found is None:
                    found, by_name = pe, j
            if exact != -1:
                break
        o = g["options"][exact if exact != -1 else by_name]
        name, alt, pal = o["key"]
        if alt == ALT_MATCH:
            colour = list(found["colour"]) if found else list(match or [0.0, 0.0, 0.0, 0.0])
        else:
            colour = table_colour(table, pal, alt, match, False)
        e.update(option=name, alt=alt, palette=pal, colour=colour, on=True)
        entries.append(e)
    _base_fallbacks(entries, recipes, table, match, False, ctx)
    for gi, g in enumerate(groups):
        if g["stmb"]:
            _match_base(gi, g, entries, table, match, False)
    return entries


def picks_text(entries: list) -> str:
    """A 'picked=' text form for comparison (colours to 4 decimals)."""
    out = []
    for e in entries:
        col = e["colour"] or [0.0, 0.0, 0.0, 0.0]
        out.append(f"{e['layer']}/{e['group']}={e['option'] or ''}:{e['alt']}:{e['palette']}:"
                   + ",".join(f"{v:.4f}" for v in col))
    return "|".join(out)


# ---- per material stack ----------------------------------------------------------------------------

def layer_stack(recipe: dict, entries: list) -> list[tuple]:
    """[(slot, texture dict, recolour [r,g,b,a])] for one material: recipe layer i goes to slot
    7 - i, using the last picked entry with the same (Name, Group) whose option this layer has."""
    out = []
    for i, layer in enumerate(recipe["l"]):
        texs = layer.get("t") or []
        if not texs:
            continue
        found = None
        for e in reversed(entries):
            if e["layer"] != layer.get("n", "") or e["group"] != layer.get("g", ""):
                continue
            t = next((t for t in texs if t.get("n", "") == e["option"] and t.get("q", 0) == e["palette"]
                      and t.get("a", 0) == e["alt"]), None)
            if t is not None:
                found = (t, e["colour"])
                break
        if found is not None:
            out.append((7 - i, found[0], found[1]))
    out.sort(key=lambda s: s[0])
    return out


# ---- the combine shader (texture_frag_combine_diffuse_0.spv) -------------------------------------

def _lin(v: float) -> float:
    """Shader's gamma-in: sign * (|v|>1 ? |v|^2.4 : |v|^2.2)."""
    s = -1.0 if v < 0 else 1.0
    a = v * s
    if a > 1:
        return s * a ** 2.4
    if a > 0:
        return s * a ** 2.2
    return s * a


def _gam(v: float) -> float:
    """Shader's gamma-out: sign * (|v|<1 ? |v|^(1/2.2) : |v|^(1/2.4))."""
    s = -1.0 if v < 0 else 1.0
    a = v * s
    if a < 1:
        return s * max(a, 0.0) ** 0.454545
    if a > 0:
        return s * a ** 0.416667
    return s * a


def _hsv(r: float, g: float, b: float) -> tuple[float, float, float]:
    """The shader's RGB -> HSV (K = (0, -1/3, 2/3, -1), eps 1e-10)."""
    if g < b:
        p = (b, g, -1.0, 2.0 / 3.0)
    else:
        p = (g, b, 0.0, -1.0 / 3.0)
    if r < p[0]:
        q = (p[0], p[1], p[3], r)
    else:
        q = (r, p[1], p[2], p[0])
    d = q[0] - min(q[3], q[1])
    h = abs(q[2] + (q[3] - q[1]) / (6.0 * d + 1e-10))
    return h, d / (q[0] + 1e-10), q[0]


def _rgb(h: float, s: float, v: float) -> tuple[float, float, float]:
    out = []
    for k in (1.0, 2.0 / 3.0, 1.0 / 3.0):
        x = abs(((h + k) % 1.0) * 6.0 - 3.0) - 1.0
        x = min(max(x, 0.0), 1.0)
        out.append(min(max(v * (1.0 + (x - 1.0) * s), 0.0), 1.0))
    return out[0], out[1], out[2]


def recolour_texel(t: tuple, avg: tuple, rec: tuple, multiply: bool) -> tuple[float, float, float]:
    """One layer texel (gamma space 0..1) recoloured, linear space, before the alpha blend."""
    tl = (_lin(t[0]), _lin(t[1]), _lin(t[2]))
    w = rec[3]
    if w == 0.0:
        return tl
    ht, st, vt = _hsv(t[0], t[1], t[2])
    ha, _sa, va = _hsv(avg[0], avg[1], avg[2])
    hr, sr, vr = _hsv(rec[0], rec[1], rec[2])
    h = (ht - ha + hr) % 1.0
    s = min(st, sr)
    v = vt + 0.476627 * 10.0 ** (-10.0 * (vt - 0.5) ** 2) * (vr - va)
    rc = _rgb(h, s, v)
    rc = (_lin(rc[0]), _lin(rc[1]), _lin(rc[2]))
    if multiply:
        rl = (_lin(rec[0]), _lin(rec[1]), _lin(rec[2]))
        mixed = (tl[0] * rl[0], tl[1] * rl[1], tl[2] * rl[2])
    else:
        mixed = rc
    return (tl[0] + (mixed[0] - tl[0]) * w, tl[1] + (mixed[1] - tl[1]) * w, tl[2] + (mixed[2] - tl[2]) * w)


def combine(stack: list, sample, average) -> callable:
    """A function texel(u, v) -> (r, g, b, a) in gamma space for one material.

    stack: layer_stack() output; sample(texture_id, u, v) -> (r, g, b, a) 0..1 (gamma space);
    average(texture dict) -> (r, g, b, a) average colour used by the shader."""
    layers = [(t, rec, average(t), bool(t.get("x"))) for _slot, t, rec in stack]

    def texel(u: float, v: float) -> tuple:
        acc = [0.0, 0.0, 0.0, 0.0]
        first = True
        for t, rec, avg, mul in layers:
            s = sample(t["f"], u, v)
            rgb = recolour_texel(s, avg, rec, mul)
            a = min(max(s[3] - 0.004, 0.0), 1.0) * 1.00402
            if first:
                acc = [rgb[0], rgb[1], rgb[2], a]
                first = False
            else:
                acc[0] += (rgb[0] - acc[0]) * a
                acc[1] += (rgb[1] - acc[1]) * a
                acc[2] += (rgb[2] - acc[2]) * a
        return _gam(acc[0]), _gam(acc[1]), _gam(acc[2]), acc[3]

    return texel
