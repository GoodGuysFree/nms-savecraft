"""Which parts a procedural NMS model (ship, multi-tool, exocraft) shows for a given seed.

Kept in step with the game data; imports made relative.

Python 3.12 standard library only. A port of the game's descriptor resolver (game 7.14):

    single-seed entry (a save's Resource with Seed and no secondary seed)
    recursive resolver: one random stream per call
    picks one descriptor of one group (weighted)
    weight class from the descriptor's Name: xRARE / xNEVER / xWEIRD
    context filter (empty context: every descriptor is allowed)
    "every descriptor in this list is xNEVER"

Data: descriptors.json from the game-data export (one tree per *.descriptor.mbin).

    tables = load_tables("descriptors.json")
    ids = resolve(tables, "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN", 0x1234ABCD)
    # ids: ['_COCKPIT_A', '_ANOSE_C', ...] - scene nodes whose Name starts with '_' are shown
    # when Name.upper() is in ids, hidden otherwise.

Status: the algorithm follows the game's own; the output has NOT yet been compared with what
the game shows.

The two-seed variant (used when an entity carries a valid secondary
seed, e.g. some network-created entities) is not implemented here.
"""

from __future__ import annotations

import json
from pathlib import Path

M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
MWC_A = 0x5A76F899
MIX_1 = 0x64DD81482CBD31D7
MIX_2 = 0xE36AA5C613612997

#: weight class -> weight in the pick
_WEIGHT = {0: 20, 1: 1, 2: 0, 3: 20}


class Rng:
    """The game's multiply-with-carry generator, seeded as the resolver seeds it."""

    __slots__ = ("lo", "hi")

    def __init__(self, seed: int | None):
        if seed is None:          # GcSeed with UseSeedValue false
            self.lo, self.hi = 1, 0
            return
        s = seed & M64
        s32 = s & M32
        self.lo = (s32 + (1 if s32 == 0 else 0)) & M32
        self.hi = (((s32 >> 16) | (s32 << 16)) & M32) ^ (s >> 32) ^ s32

    def step(self) -> int:
        x = MWC_A * self.lo + self.hi
        self.lo, self.hi = x & M32, x >> 32
        return self.lo

    def below(self, n: int) -> int:
        """One draw scaled to 0..n-1, as the pick does: (lo * n) >> 32."""
        return (self.step() * n) >> 32

    def child_seed(self) -> int:
        """Two draws mixed into the seed of a child list or a referenced model."""
        lo1 = self.step()
        lo2 = self.step()
        return mix((lo2 << 32) | lo1)


def mix(x: int) -> int:
    x &= M64
    x ^= x >> 33
    x = (x * MIX_1) & M64
    x ^= x >> 33
    x = (x * MIX_2) & M64
    x ^= x >> 33
    return x


def weight_class(name: str) -> int:
    if "xRARE" in name:
        return 1
    if "xNEVER" in name:
        return 2
    if "xWEIRD" in name:
        return 3
    return 0


def allowed(desc_id: str, context: list[str]) -> bool:
    """The context filter. With an empty context (ships, tools, exocraft) everything is allowed."""
    if not context:
        return True
    p = desc_id.rfind("_")
    if p >= 0 and desc_id[p:].startswith("_X"):
        return desc_id[p:] in context
    p = desc_id.rfind("X")
    if p < 0:
        return True
    tail = desc_id[p:]
    return any(c == tail or (c.startswith("_") and c[1:] == tail) for c in context)


def all_never(groups: list[dict]) -> bool:
    """True only if the list has groups and every descriptor in it is xNEVER."""
    if not groups:
        return False
    for g in groups:
        if not g["d"]:
            return False
        for d in g["d"]:
            if weight_class(d["n"]) != 2:
                return False
    return True


def normalise(desc_id: str) -> str:
    """Strip a trailing 'LODn' (as the resolver does before storing the id) and upper-case it."""
    p = desc_id.find("LOD")
    if p >= 0 and len(desc_id) - p == 4 and desc_id[p + 3].isdigit():
        return desc_id[:p][:31].upper()
    return desc_id


def pick(group: dict, chosen: list[str], rng: Rng, forced: str = "", exclude: tuple = (),
         context: tuple = ()) -> dict | None:
    """One descriptor of a group, or None. Advances rng only when it draws."""
    descs = group["d"]
    usable = []
    for d in descs:
        if any(s and s in d["i"] for s in exclude):
            continue
        if not allowed(d["i"], list(context)):
            continue
        usable.append((d, _WEIGHT[weight_class(d["n"])]))
    total = sum(w for _, w in usable)
    if total == 0:
        return None
    if any(d["i"] in chosen for d in descs):
        return None
    if forced:
        cands = [d for d, _ in usable if forced in d["i"]]
        if len(cands) > 1:
            return cands[rng.below(len(cands))]
        if len(cands) == 1:
            return cands[0]
    r = rng.below(total)
    cum = 0
    for d, w in usable:
        if cum <= r < cum + w:
            return d
        cum += w
    return None


def _resolve_into(tables: dict, groups: list[dict], seed: int | None, out: list[str],
                  forced: str, exclude: tuple, context: tuple) -> None:
    rng = Rng(seed)
    for group in groups:
        d = pick(group, out, rng, forced, exclude, context)
        if d is None:
            continue
        nid = normalise(d["i"])
        if nid not in out:
            out.append(nid)
        player = group["t"] == "_PLAYER_"
        for child in d["c"]:
            # an empty child list still costs two draws: only an all-xNEVER list is skipped
            if all_never(child):
                continue
            # _PLAYER_ children start again from this call's own seed; others get a derived one
            _resolve_into(tables, child, seed if player else rng.child_seed(), out, forced, exclude, context)
        for ref in d["r"]:
            sub = tables.get(ref.upper())
            if sub is not None and all_never(sub):
                continue
            ref_seed = rng.child_seed()          # consumed even when the reference has no descriptor
            if sub is not None:
                _resolve_into(tables, sub, ref_seed, out, "", (), context)


def resolve(tables: dict, scene: str, seed: int | None, forced: str = "", exclude: tuple = (),
            context: tuple = ()) -> list[str]:
    """Descriptor ids the game turns on for `scene` (uppercase game path) with `seed`.

    seed: the save's Resource.Seed value (UseSeedValue true), or None when it is false.
    Returns [] for a model without a descriptor (a fixed model such as most special ships).
    """
    groups = tables.get(scene.upper())
    out: list[str] = []
    if groups is not None:
        _resolve_into(tables, groups, seed, out, forced, exclude, context)
    return out


def resolve_selected(tables: dict, scene: str, selected, context: tuple = ()) -> list[str]:
    """The ids of a customised (fabricator-built) asset. No draws: in every
    group the first descriptor whose Id is selected, else the group's first descriptor; children
    and references always followed.

    selected: the descriptor ids of the save's CustomData.DescriptorGroups, each group expanded
    through charactercustomisationdescriptorgroupsdata (e.g. FIGHT_COCKAA -> _COCKPIT_A, _ANOSE_A).
    Compared without case: that table names e.g. _ENGINES_S13xNEVER for the part _ENGINES_S13XNEVER,
    and the game picks it (checked in the game: a fabricator-built hauler)."""
    chosen = {s.upper() for s in selected}
    out: list[str] = []

    def walk(groups: list) -> None:
        for g in groups:
            descs = g["d"]
            if not descs:
                continue
            d = next((d for d in descs if d["i"].upper() in chosen), descs[0])
            if not allowed(d["i"], list(context)):
                continue
            nid = normalise(d["i"])
            if nid not in out:
                out.append(nid)
            for child in d.get("c", []):
                walk(child)
            for ref in d.get("r", []):
                sub = tables.get(ref.upper())
                if sub:
                    walk(sub)

    walk(tables.get(scene.upper()) or [])
    return out


def load_tables(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))["models"]


def parse_save_seed(value) -> int | None:
    """A save's GcSeed: [true, "0x1A2B..."] -> int, [false, ...] -> None."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        use, text = value
        if not use:
            return None
        return int(text, 16) if isinstance(text, str) else int(text)
    raise ValueError(f"not a GcSeed: {value!r}")
