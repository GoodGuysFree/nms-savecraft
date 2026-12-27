"""How full a save's store of terrain edits is, and what Savecraft can free in it (the Terrain
page). One store per part of a save (``TerrainEditData`` of the main game's and of an
expedition's ``PlayerStateData``), each with the game's own limits:

- 256 buffers ("terrain areas") share 30,000 edits; at 30,000 the game drops the least used
  edits outside base areas each time it saves;
- new base parts flatten the ground only while fewer than 128 buffers are protected ("base
  areas") and they hold fewer than 23,000 edits (the 128 tested in game; the 23,000 not yet).

An edit's ``Position`` is a point in its buffer's box: ``anchor + 0.05 * (x, y, z)`` with
``x = p & 0x7FF``, ``y = (p >> 11) & 0x3FF``, ``z = p >> 21`` (``p`` read unsigned). Anchors lie
in the direction of a base's ``Position`` from the planet's centre but not at its distance, so
places are compared by their direction from the centre (the angle times the base's distance),
as :func:`terrain.base_buffers` does.

What can be freed, in the order it always runs (:data:`ORDER`):

1. ``repeats``: an earlier dig or base edit with an identical later twin in the same buffer
   and no edit that adds ground between them is dropped (the later one makes the same ground).
2. ``orphans``: protected buffers far from every base of yours on their planet (more than
   :data:`AREA` from each) lose the flag: digs left protected by Delete Base. The ground stays;
   it stops counting toward the 128 (tested in game).
3. ``merge``: protected buffers of one planet whose edits fit in one buffer's box become one.
4. ``far``: buffers not protected whose every edit lies more than :data:`FAR` from every base
   of yours on that planet (and every one on a planet with none) are cleared: those digs grow
   back.
5. ``repack``: buffers not protected of one planet that fit in one box become one.
6. ``near``: buffers not protected with an edit within :data:`NEAR` of a base of yours, or of
   one of its parts, become protected; refused when that would reach the game's 128.

Other players' bases a save keeps (``ExternalPlanetBase``, ``FriendsPlanetBase``) come with the
terrain the game copied from them into the player's own store. Clearing that terrain alone made
it grow back into their buildings (tested in game), so Savecraft never touches it apart from its
base: :func:`remove_others` takes a base's record and its terrain together, and the game fetches
both again on the next visit online (tested in game). ``far`` and ``repack`` leave it alone.

Digs a base keeps away from its buildings (:meth:`Planner.digs`, the page's list, for a player
who wants to undo them with the Terrain Manipulator's Restore mode before deleting the base:
Delete Base leaves them kept for good, tested in game): the edits of protected buffers that are
not a base part's own (type 7), more than :data:`FROM_PARTS` from every part of every base of
yours on the planet (nearer, they are in plain sight by the buildings), grouped into digs: edits
less than :data:`LINK` apart, across buffers too, are one dig. Each belongs to the nearest base
of yours within :data:`AREA`; one with none is ground left by a deleted base (the game keeps no
name for it). Distances go along the ground, as everywhere here: the angle from the planet's
centre times the base's distance from it (anchors are kept at another scale than bases'
positions, so only directions compare). North is the game's: +Y is the north pole
(goto.latlong).

Merging keeps every edit; only edits of the buffers joined to the largest one move, by at most
half a step (0.025 u) on each axis, to the largest one's grid. Buffers are joined only when the
order of their edits cannot matter: all of them take ground away, or their boxes lie apart.

No Tk here.
"""
from __future__ import annotations

import copy as _copy
import json
import math
from dataclasses import dataclass, field

from nms_save_vault.core import api

from . import terrain
from .edits import Edit, EditError, psd_path

#: The game's limits for one store.
BUFFERS, EDITS = 256, 30_000
GATE_BUFFERS, GATE_EDITS = terrain.CAP, 23_000
#: From here a gate's meter says Close.
CLOSE_BUFFERS, CLOSE_EDITS = 120, 21_000
#: A dig this far from every base part (u along the ground) is listed as away from the
#: buildings; nearer, it is by them, in plain sight.
FROM_PARTS = 20.0
#: Edits nearer each other than this (u) are one dig.
LINK = 10.0
#: The eight points of the compass, from north clockwise.
COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west",
           "north-west")
#: Distances along the ground, in u.
AREA = terrain.AREA              # a base's area (1,000 u) and the 50 u the game adds
FAR = 200.0
NEAR = 50.0
#: One position step, and the most steps a buffer's box holds on each axis.
STEP = 0.05
SPAN = (0x7FF, 0x3FF, 0x7FF)
#: Room kept between the boxes of two buffers joined although their edits add ground: more
#: than the largest edit reaches (a base part's cube, 6.3 u x 1.6).
MARGIN = 12.0

ORDER = ("repeats", "orphans", "merge", "far", "repack", "near")
#: The ones "Tick recommended" ticks: they fix the base-part limit and change no ground.
RECOMMENDED = ("repeats", "orphans", "merge")
TITLES = {"repeats": "Remove repeated terrain edits",
          "orphans": "Free base areas left by deleted bases",
          "merge": "Merge base areas",
          "far": "Clear digs far from your bases",
          "repack": "Repack terrain areas, planet by planet",
          "near": "Keep digs near your bases for good"}
OWN_PLANET = "HomePlanetBase"
OTHERS = frozenset({"ExternalPlanetBase", "FriendsPlanetBase"})
CONTEXTS = {"base": "BaseContext", "expedition": "ExpeditionContext"}

SHAPE = ("This part's terrain edits are not kept the way Savecraft knows, so Savecraft "
         "changes nothing in them.")
NEAR_FULL = ("Keeping the digs near your bases would use {n} base areas: {after} in all, and "
             "new base parts stop flattening the ground at 128. Free more base areas first.")
NOTHING = "Nothing to free: the changes ticked find nothing in this part."
#: Why nothing that needs to know where your bases are runs (review 3 F4).
LOST = "a base of yours has no planet Savecraft can read, so it can't tell what is near it"
FAR_ASK = ("{edits:,} changes to the ground far from your bases will be forgotten: holes you "
           "dug there fill back in the next time you go there. Go ahead?")


@dataclass
class Buf:
    index: int
    address: int | None
    anchor: list
    edits: list
    protected: bool


@dataclass(frozen=True)
class Readout:
    edits: int
    buffers: int
    protected: int
    protected_edits: int

    @property
    def state(self) -> str:
        """"over" when new base parts no longer flatten the ground, "close" near it, else
        "fine"."""
        if self.protected >= GATE_BUFFERS or self.protected_edits >= GATE_EDITS:
            return "over"
        if self.protected >= CLOSE_BUFFERS or self.protected_edits >= CLOSE_EDITS:
            return "close"
        return "fine"

    @property
    def left(self) -> int:
        """Base areas still free before new parts stop flattening the ground."""
        return max(0, GATE_BUFFERS - self.protected)


@dataclass(frozen=True)
class Item:
    key: str
    buffers: int                # buffers it changes
    edits: int                  # edits it removes (repeats, far) or moves (orphans, near)
    after: Readout              # the store after it alone
    note: str = ""              # why it is greyed ("" when it can run)


@dataclass(frozen=True)
class Other:
    """Another player's base the save keeps, with the terrain copied from it."""
    at: int                     # where in PersistentPlayerBases
    name: str
    address: int
    buffers: tuple              # buffer indices of its terrain
    edits: int
    repeats: int
    blocked: str = ""           # why it cannot be removed here ("" when it can)


@dataclass(frozen=True)
class Dig:
    """A dig a base keeps away from its buildings (:meth:`Planner.digs`)."""
    address: int                # the planet (a GalacticAddress number)
    base: str                   # the base it belongs to; "" for one left by a deleted base
    base_at: int | None         # that base's place in PersistentPlayerBases
    edits: int
    middle: tuple               # its middle's direction from the planet's centre (planet-local)
    radius: float | None        # that base's distance from the planet's centre (its ground)
    distance: float | None      # u along the ground from the base (the nearest base of yours
    bearing: float | None       # for a deleted base's), and degrees clockwise from north
    near: str                   # that base's name ("" for none on the planet)
    buffers: tuple
    # the kept areas that hold nothing but this dig: restored whole, it frees them (a base area
    # emptied this way is no longer kept: tried in the game, 2026-12-26)
    frees: int = 0

    @property
    def latlong(self) -> tuple[float, float]:
        """The latitude and longitude the game shows there (+Y the north pole, longitude 0 the
        +Z half-plane)."""
        x, y, z = self.middle
        return math.degrees(math.atan2(y, math.hypot(x, z))), math.degrees(math.atan2(x, z))

    @property
    def direction(self) -> str:
        """The bearing as a point of the compass ("" when there is none)."""
        if self.bearing is None:
            return ""
        return COMPASS[int((self.bearing + 22.5) // 45) % 8]


@dataclass(frozen=True)
class Planet:
    address: int
    bases: int                  # your bases there
    protected: int
    orphans: int
    buffers: int
    edits: int


# --- reading -------------------------------------------------------------------------------------

def _num(value: object) -> int | None:
    return terrain._number(value)


def _vec(v: object) -> list[float] | None:
    if not (isinstance(v, list) and len(v) == 3 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
            for x in v)):
        return None
    return [float(x) for x in v]


def _unit(v: list[float]) -> list[float] | None:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else None


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _angle(a, b) -> float:
    return math.acos(max(-1.0, min(1.0, _dot(a, b))))


def _kind(edit: object) -> int | None:
    return terrain._kind(edit)


def _sig(edit: object) -> tuple:
    return (_num(api.get(edit, "Data")), _num(api.get(edit, "Position")))


def _steps(edit: object) -> tuple[int, int, int] | None:
    p = _num(api.get(edit, "Position"))
    if p is None:
        return None
    p &= 0xFFFFFFFF
    return p & 0x7FF, (p >> 11) & 0x3FF, p >> 21


def _packed(x: int, y: int, z: int) -> int:
    p = x | (y << 11) | (z << 21)
    return p - (1 << 32) if p >= 1 << 31 else p


_POSITION_KEYS: tuple[str, ...] | None = None


def _with_position(edit: dict, value: int) -> dict:
    """A copy of ``edit`` at another ``Position``, in the save's own spelling."""
    global _POSITION_KEYS
    if _POSITION_KEYS is None:
        _POSITION_KEYS = (next(iter(json.loads(api.dumps_named({"Position": 0})))), "Position")
    out = _copy.deepcopy(edit)
    key = next((k for k in _POSITION_KEYS if k in out), None)
    if key is None:
        raise EditError(SHAPE)
    out[key] = value
    return out


@dataclass
class _Geo:
    """A buffer's edits as directions from the planet's centre, and the smallest cone round
    them (its middle and its half-angle)."""
    dirs: list
    middle: list
    spread: float


def _geo(b: Buf) -> _Geo | None:
    anchor = _vec(b.anchor)
    if anchor is None:
        return None
    dirs = []
    for e in b.edits:
        s = _steps(e)
        if s is None:
            return None
        u = _unit([anchor[0] + STEP * s[0], anchor[1] + STEP * s[1], anchor[2] + STEP * s[2]])
        if u is None:
            return None
        dirs.append(u)
    if not dirs:
        return None
    middle = _unit([sum(d[i] for d in dirs) for i in range(3)]) or dirs[0]
    return _Geo(dirs, middle, max(_angle(middle, d) for d in dirs))


def _within(g: _Geo, target: list, radius: float, reach: float) -> bool:
    """Whether an edit of ``g`` lies within ``reach`` u of ``target`` (a direction) on a planet
    of ``radius``."""
    centre = _angle(g.middle, target) * radius
    spread = g.spread * radius
    if centre - spread > reach:
        return False
    if centre + spread <= reach:
        return True
    limit = math.cos(min(math.pi, reach / radius))
    return any(_dot(d, target) >= limit for d in g.dirs)


@dataclass
class _Site:
    """A base of yours on a planet: its direction, its distance from the centre, its parts."""
    at: int
    up: list
    radius: float
    parts: list


@dataclass
class _World:
    own: dict = field(default_factory=dict)        # address -> [_Site]
    unsure: set = field(default_factory=set)       # addresses with a base Savecraft cannot place
    others: dict = field(default_factory=dict)     # address -> [_Site] (at: list index)
    names: dict = field(default_factory=dict)      # list index -> name
    lost: bool = False          # a base of yours with no readable planet: every planet unsure

    def doubt(self, address: int | None) -> bool:
        """Whether Savecraft cannot tell where your bases are on that planet."""
        return self.lost or address is None or address in self.unsure


def _parts(base: object, pos: list[float]) -> list:
    """The directions of ``base``'s parts: Position + x right + y up + z forward."""
    up = _unit(pos)
    forward = _vec(api.get(base, "Forward"))
    if up is None or forward is None:
        return []
    f = [forward[i] - _dot(forward, up) * up[i] for i in range(3)]
    f = _unit(f)
    if f is None:
        return []
    right = [up[1] * f[2] - up[2] * f[1], up[2] * f[0] - up[0] * f[2],
             up[0] * f[1] - up[1] * f[0]]
    out = []
    for o in api.items(base, "Objects"):
        local = _vec(api.get(o, "Position"))
        if local is None:
            continue
        w = [pos[i] + local[0] * right[i] + local[1] * up[i] + local[2] * f[i] for i in range(3)]
        u = _unit(w)
        if u is not None:
            out.append(u)
    return out


def _world(psd: object) -> _World:
    w = _World()
    for i, base in enumerate(api.items(psd, "PersistentPlayerBases")):
        kind = api.get(base, "BaseType", "PersistentBaseTypes")
        if kind != OWN_PLANET and kind not in OTHERS:
            continue
        address = _num(api.get(base, "GalacticAddress"))
        pos = _vec(api.get(base, "Position"))
        up = _unit(pos) if pos is not None else None
        if kind == OWN_PLANET:
            if address is None:
                w.lost = True           # which planet it is on is not known (review 2 A6)
                continue
            if up is None:
                w.unsure.add(address)
                continue
            w.own.setdefault(address, []).append(
                _Site(i, up, math.sqrt(_dot(pos, pos)), _parts(base, pos)))
            name = api.get(base, "Name")
            w.names[i] = name if isinstance(name, str) and name.strip() else "unnamed"
        elif address is not None and up is not None:
            w.others.setdefault(address, []).append(_Site(i, up, math.sqrt(_dot(pos, pos)), []))
            name = api.get(base, "Name")
            w.names[i] = name if isinstance(name, str) else ""
    return w


class Store:
    """A store's buffers, changed in memory, written back as the game keeps them."""

    def __init__(self, ted: object):
        lists = terrain._lists(ted)
        if lists is None:
            raise EditError(SHAPE)
        self.lists = lists
        self.pool = len(lists["Edits"])
        self.blank = terrain._blank(lists["Edits"], sum(lists["BufferSizes"]))
        self.bufs: list[Buf] = []
        at = 0
        for i, size in enumerate(lists["BufferSizes"]):
            self.bufs.append(Buf(i, _num(lists["GalacticAddresses"][i]),
                                 lists["BufferAnchors"][i], list(lists["Edits"][at:at + size]),
                                 lists["BufferProtected"][i] is True))
            at += size
        self.rank = {i: n for n, i in enumerate(lists["BufferAges"])}
        # buffers "orphans" took the protection off in this run: "far" leaves them, as the
        # orphans change promises the ground stays (review 2 A2)
        self.freed: set[int] = set()

    def copy(self) -> Store:
        out = Store.__new__(Store)
        out.lists, out.pool, out.blank = self.lists, self.pool, self.blank
        out.bufs = [Buf(b.index, b.address, b.anchor, list(b.edits), b.protected)
                    for b in self.bufs]
        out.rank = dict(self.rank)
        out.freed = set(self.freed)
        return out

    def used(self) -> list[Buf]:
        return [b for b in self.bufs if b.edits]

    def readout(self) -> Readout:
        used = self.used()
        prot = [b for b in used if b.protected]
        return Readout(sum(len(b.edits) for b in used), len(used), len(prot),
                       sum(len(b.edits) for b in prot))

    def changes(self, path: tuple) -> list:
        """The changes that write this store at ``path`` (``TerrainEditData``): only the lists
        that changed."""
        old = self.lists
        sizes = [len(b.edits) for b in self.bufs]
        if sum(sizes) > self.pool or any(len(b.edits) and _vec(b.anchor) is None
                                         for b in self.bufs):
            raise EditError(SHAPE)
        # a buffer emptied is not protected (as the game clears one); the flag of one left
        # free as it was stays as it was
        flags = [b.protected if b.edits else (False if old["BufferSizes"][b.index] else
                                              old["BufferProtected"][b.index])
                 for b in self.bufs]
        edits = [e for b in self.bufs for e in b.edits]
        edits += [_copy.deepcopy(self.blank) for _ in range(self.pool - len(edits))]
        new = {"BufferSizes": sizes, "BufferProtected": flags,
               "BufferAnchors": [b.anchor for b in self.bufs], "Edits": edits}
        out = [api.Replace(path + (name,), api.dumps(value)) for name, value in new.items()
               if api.dumps(value) != api.dumps(old[name])]
        emptied = any(old["BufferSizes"][b.index] and not b.edits for b in self.bufs)
        moved = any(self.rank[i] != n for n, i in enumerate(old["BufferAges"])
                    if self.bufs[i].edits)
        if emptied or moved:
            # the ones in use first, most recently used first, then the free ones
            order = sorted(range(len(self.bufs)), key=lambda i: (not self.bufs[i].edits,
                                                                 self.rank[i]))
            if order != list(old["BufferAges"]):
                out.append(api.Replace(path + ("BufferAges",), api.dumps(order)))
        return out


# --- the steps -----------------------------------------------------------------------------------

def deduped(edits: list) -> list:
    """``edits`` without an earlier dig or base edit that has an identical later twin with no
    edit that adds ground between them (an edit Savecraft cannot read counts as one that
    adds)."""
    seen: set = set()
    keep = [True] * len(edits)
    for n in range(len(edits) - 1, -1, -1):
        e = edits[n]
        kind = _kind(e)
        if kind not in (0, 7):
            seen.clear()
            continue
        s = _sig(e)
        if s in seen:
            keep[n] = False
        else:
            seen.add(s)
    return [e for n, e in enumerate(edits) if keep[n]]


def _near_any(g: _Geo, sites: list, reach: float, parts: bool = False) -> bool:
    for s in sites:
        if _within(g, s.up, s.radius, reach):
            return True
        if parts and any(_within(g, p, s.radius, reach) for p in s.parts):
            return True
    return False


def _cached_near(w: _World, b: Buf, g: _Geo) -> bool:
    return _near_any(g, w.others.get(b.address, []), AREA)


def _owner_of(w: _World, b: Buf, g: _Geo | None) -> int | None:
    """The other player's base whose terrain ``b`` is: the nearest of that planet within
    :data:`AREA`; None for none."""
    if g is None:
        return None
    best = None
    for s in w.others.get(b.address, []):
        if _within(g, s.up, s.radius, AREA):
            d = _angle(g.middle, s.up) * s.radius
            if best is None or d < best[0]:
                best = (d, s.at)
    return None if best is None else best[1]


def _repeats(store: Store, w: _World) -> None:
    for b in store.used():
        b.edits = deduped(b.edits)


def _orphan_list(store: Store, w: _World) -> list[Buf]:
    out = []
    for b in store.used():
        if not b.protected or w.doubt(b.address):
            continue
        g = _geo(b)
        if g is None:
            continue
        if not _near_any(g, w.own.get(b.address, []), AREA, parts=True):
            out.append(b)
    return out


def _orphans(store: Store, w: _World) -> None:
    for b in _orphan_list(store, w):
        b.protected = False
        store.freed.add(b.index)


def _subtracts(b: Buf) -> bool:
    return all(_kind(e) in (0, 7) for e in b.edits)


def _box(b: Buf) -> tuple | None:
    """The world box of ``b``'s edits, with :data:`MARGIN` round it."""
    anchor = _vec(b.anchor)
    if anchor is None:
        return None
    steps = [_steps(e) for e in b.edits]
    if any(s is None for s in steps):
        return None
    lo = [anchor[i] + STEP * min(s[i] for s in steps) - MARGIN for i in range(3)]
    hi = [anchor[i] + STEP * max(s[i] for s in steps) + MARGIN for i in range(3)]
    return lo, hi


def _apart(a: tuple, b: tuple) -> bool:
    return any(a[1][i] < b[0][i] or b[1][i] < a[0][i] for i in range(3))


def _merge(store: Store, w: _World, protected: bool) -> None:
    """Join buffers of one planet (protected ones, or the others of one owner) into as few as
    fit in a box, largest first. A buffer moved into another must, like the members of its
    group, lie apart from every other buffer of the planet or only remove ground with it: the
    order the game applies overlapping buffers in is not known (review 2 A4)."""
    every: dict = {}
    for b in store.used():
        every.setdefault(b.address, []).append((b, _subtracts(b), _box(b)))
    classes: dict = {}
    for b in store.used():
        if b.protected != protected or b.address is None or _vec(b.anchor) is None:
            continue
        if any(_steps(e) is None for e in b.edits):
            continue
        owner = None if protected else _owner_of(w, b, _geo(b))
        classes.setdefault((b.address, owner), []).append(b)
    for members in classes.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda b: (-len(b.edits), store.rank[b.index]))
        groups: list[dict] = []
        for b in members:
            sub, box = _subtracts(b), _box(b)
            steps = [_steps(e) for e in b.edits]
            lo_b = [min(s[i] for s in steps) for i in range(3)]
            hi_b = [max(s[i] for s in steps) for i in range(3)]
            placed = False
            for grp in groups:
                lead = _vec(grp["lead"].anchor)
                mine = _vec(b.anchor)
                shift = [round((mine[i] - lead[i]) / STEP) for i in range(3)]
                lo = [min(grp["lo"][i], lo_b[i] + shift[i]) for i in range(3)]
                hi = [max(grp["hi"][i], hi_b[i] + shift[i]) for i in range(3)]
                if any(hi[i] - lo[i] > SPAN[i] for i in range(3)):
                    continue
                if box is None or not all((sub and m_sub) or _apart(box, m_box)
                                          for m_sub, m_box in grp["boxes"]):
                    continue
                inside = {id(grp["lead"]), id(b), *(id(m) for m, _s in grp["rest"])}
                if not all((sub and o_sub) or (o_box is not None and _apart(box, o_box))
                           for o, o_sub, o_box in every.get(b.address, [])
                           if id(o) not in inside):
                    continue
                grp["lo"], grp["hi"] = lo, hi
                grp["boxes"].append((sub, box))
                grp["rest"].append((b, shift))
                placed = True
                break
            if not placed:
                groups.append({"lead": b, "lo": lo_b, "hi": hi_b, "boxes": [(sub, box)],
                               "rest": []})
        for grp in groups:
            if grp["rest"]:
                _join(store, grp)


def _join(store: Store, grp: dict) -> None:
    lead: Buf = grp["lead"]
    # the lead's anchor moves only where an edit lies below it, or the box needs it
    low = [min(grp["lo"][i], 0) if grp["hi"][i] - min(grp["lo"][i], 0) <= SPAN[i]
           else grp["lo"][i] for i in range(3)]
    base = [-low[i] for i in range(3)]           # how far the lead's own steps move
    out = []
    for b, shift in [(lead, [0, 0, 0])] + sorted(
            grp["rest"], key=lambda pair: -store.rank[pair[0].index]):
        for e in b.edits:
            s = _steps(e)
            n = [s[i] + shift[i] + base[i] for i in range(3)]
            if n == list(s):
                out.append(e)
            else:
                out.append(_with_position(e, _packed(*n)))
    if any(low):
        anchor = _vec(lead.anchor)
        lead.anchor = [anchor[i] + STEP * low[i] for i in range(3)]
    lead.edits = out
    store.rank[lead.index] = min(store.rank[b.index] for b in [lead] + [b for b, _s in grp["rest"]])
    for b, _shift in grp["rest"]:
        b.edits = []
        b.protected = False


def _far_list(store: Store, w: _World) -> list[Buf]:
    out = []
    for b in store.used():
        if b.protected or w.doubt(b.address) or b.index in store.freed:
            continue
        g = _geo(b)
        if g is None or _cached_near(w, b, g):
            continue
        if not _near_any(g, w.own.get(b.address, []), FAR, parts=True):
            out.append(b)
    return out


def _far(store: Store, w: _World) -> None:
    for b in _far_list(store, w):
        b.edits = []


def _near_list(store: Store, w: _World) -> list[Buf]:
    out = []
    for b in store.used():
        if b.protected or w.doubt(b.address) or b.address not in w.own:
            continue
        g = _geo(b)
        if g is None or _cached_near(w, b, g):
            continue
        if _near_any(g, w.own[b.address], NEAR, parts=True):
            out.append(b)
    return out


def _near(store: Store, w: _World) -> None:
    found = _near_list(store, w)
    now = store.readout()
    after_bufs = now.protected + len(found)
    after_edits = now.protected_edits + sum(len(b.edits) for b in found)
    if after_bufs >= GATE_BUFFERS or after_edits >= GATE_EDITS:
        raise EditError(NEAR_FULL.format(n=len(found), after=after_bufs))
    for b in found:
        b.protected = True


STEPS = {"repeats": _repeats, "orphans": _orphans, "merge": lambda s, w: _merge(s, w, True),
         "far": _far, "repack": lambda s, w: _merge(s, w, False), "near": _near}


# --- digs away from the buildings ----------------------------------------------------------------

def bearing(frm: list, to: list) -> float | None:
    """Degrees clockwise from north of the way from the direction ``frm`` to ``to`` along the
    ground (+Y the north pole); None at a pole or for the same place."""
    north = [0.0 - frm[1] * frm[0], 1.0 - frm[1] * frm[1], 0.0 - frm[1] * frm[2]]
    north = _unit(north) if math.sqrt(_dot(north, north)) > 1e-9 else None
    if north is None:
        return None
    east = [north[1] * frm[2] - north[2] * frm[1], north[2] * frm[0] - north[0] * frm[2],
            north[0] * frm[1] - north[1] * frm[0]]
    way = [to[i] - _dot(to, frm) * frm[i] for i in range(3)]
    if math.sqrt(_dot(way, way)) < 1e-12:
        return None
    return math.degrees(math.atan2(_dot(way, east), _dot(way, north))) % 360.0


def _clusters(points: list, link: float) -> list[list[int]]:
    """The groups of ``points`` (3-vectors) whose members lie less than ``link`` from another
    member, by a grid of ``link``-sized cells."""
    parent = list(range(len(points)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    cells: dict[tuple, list[int]] = {}
    for i, p in enumerate(points):
        cells.setdefault(tuple(math.floor(c / link) for c in p), []).append(i)
    limit = link * link
    for (cx, cy, cz), members in cells.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in cells.get((cx + dx, cy + dy, cz + dz), ()):
                        for i in members:
                            if i < j:
                                a, b = points[i], points[j]
                                if sum((a[k] - b[k]) ** 2 for k in range(3)) < limit:
                                    ra, rb = find(i), find(j)
                                    if ra != rb:
                                        parent[ra] = rb
    groups: dict[int, list[int]] = {}
    for i in range(len(points)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _digs(store: Store, w: _World) -> list[Dig]:
    by_planet: dict[int, list] = {}
    for b in store.used():
        if not b.protected or b.address is None or w.doubt(b.address):
            continue
        anchor = _vec(b.anchor)
        if anchor is None:
            continue
        for e in b.edits:
            kind, s = _kind(e), _steps(e)
            if kind is None or kind == 7 or s is None:
                continue        # a base part's own edit goes with the part
            point = [anchor[i] + STEP * s[i] for i in range(3)]
            u = _unit(point)
            if u is not None:
                by_planet.setdefault(b.address, []).append((u, b.index,
                                                            math.sqrt(_dot(point, point))))
    out = []
    for address, found in by_planet.items():
        sites = w.own.get(address, [])
        keep: dict = {}         # owner (a list place, or None) -> [(direction, buffer)]
        for u, index, far in found:
            if any(_angle(u, p) * s.radius <= FROM_PARTS for s in sites
                   for p in (s.up, *s.parts)):
                continue        # by the buildings
            near = min(sites, key=lambda s: _angle(u, s.up) * s.radius, default=None)
            owner = near if near is not None and _angle(u, near.up) * near.radius <= AREA \
                else None
            keep.setdefault(None if owner is None else owner.at, []).append((u, index, far))
        for at, members in keep.items():
            owner = next((s for s in sites if s.at == at), None)
            # u along the ground: the base's distance from the centre; on a planet with no base
            # of yours, the edits' own (kept at another scale, near enough to group them)
            scale = owner.radius if owner is not None else sites[0].radius if sites else \
                sum(m[2] for m in members) / len(members)
            groups = _clusters([[c * scale for c in m[0]] for m in members], LINK)
            sizes = {b.index: len(b.edits) for b in store.used()}
            for group in groups:
                held: dict[int, int] = {}
                for i in group:
                    held[members[i][1]] = held.get(members[i][1], 0) + 1
                dirs = [members[i][0] for i in group]
                middle = _unit([sum(d[k] for d in dirs) for k in range(3)]) or dirs[0]
                base = owner or min(sites, key=lambda s: _angle(middle, s.up) * s.radius,
                                    default=None)
                out.append(Dig(
                    address, w.names.get(at, "") if owner is not None else "", at,
                    len(group), tuple(middle), owner.radius if owner is not None else None,
                    _angle(middle, base.up) * base.radius if base is not None else None,
                    bearing(base.up, middle) if base is not None else None,
                    w.names.get(base.at, "") if base is not None else "",
                    tuple(sorted({members[i][1] for i in group})),
                    sum(1 for b, n in held.items() if n == sizes.get(b))))
    return sorted(out, key=lambda d: (d.base == "", d.base.casefold(), d.address,
                                      -(d.distance or 0.0), -d.edits))


# --- the page's view of a part -------------------------------------------------------------------

class Planner:
    """One part of a save (``context``: "base" or "expedition"): its store as it is, and what
    each change does to it."""

    def __init__(self, root: dict, context: str = "base"):
        self.context = context
        self.path = psd_path(root, context)
        psd = api.get(root, *self.path)
        self.store = Store(api.get(psd, "TerrainEditData"))
        self.world = _world(psd)
        self._runs: dict = {}

    def readout(self) -> Readout:
        return self.store.readout()

    def run(self, keys) -> Store:
        """The store after the changes ``keys``, in :data:`ORDER`. ``EditError`` when ``near``
        would reach the game's limit."""
        store = self.store.copy()
        for key in ORDER:
            if key in keys:
                STEPS[key](store, self.world)
        return store

    @property
    def lost(self) -> bool:
        """Whether a base of yours has no readable planet (then orphans, far and near find
        nothing, and no other player's base can be removed)."""
        return self.world.lost

    def far_cleared(self, keys) -> int:
        """The terrain edits "far" clears when ``keys`` run together: counted after the
        changes that run before it (review 2 A1)."""
        store = self.store.copy()
        for key in ORDER:
            if key == "far":
                break
            if key in keys:
                STEPS[key](store, self.world)
        return sum(len(b.edits) for b in _far_list(store, self.world))

    def after(self, keys) -> Readout | None:
        """The readout after ``keys``; None when they cannot run together."""
        key = frozenset(keys)
        if key not in self._runs:
            try:
                self._runs[key] = self.run(key).readout()
            except EditError:
                self._runs[key] = None
        return self._runs[key]

    def items(self) -> list[Item]:
        """Each change alone, in :data:`ORDER`, with what it does to the store as it is."""
        now = self.readout()
        out = []
        for key in ORDER:
            store = self.store.copy()
            if key == "orphans":
                changed = _orphan_list(store, self.world)
                moved = sum(len(b.edits) for b in changed)
            elif key == "far":
                changed = _far_list(store, self.world)
                moved = sum(len(b.edits) for b in changed)
            elif key == "near":
                changed = _near_list(store, self.world)
                moved = sum(len(b.edits) for b in changed)
            else:
                changed, moved = [], 0
            try:
                STEPS[key](store, self.world)
                after, note = store.readout(), ""
            except EditError:
                after = Readout(now.edits, now.buffers, now.protected + len(changed),
                                now.protected_edits + moved)
                note = "full"
            if key == "repeats":
                moved = now.edits - after.edits
                changed = [b for b, o in zip(store.bufs, self.store.bufs)
                           if len(b.edits) != len(o.edits)]
            elif key in ("merge", "repack"):
                changed = [b for b, o in zip(store.bufs, self.store.bufs)
                           if len(b.edits) != len(o.edits)]
                moved = 0
            out.append(Item(key, len(changed), moved, after, note))
        return out

    def others(self) -> list[Other]:
        """Other players' bases on a planet, with the terrain the game copied from each."""
        w, store = self.world, self.store
        found: dict[int, list[int]] = {}
        blocked: set[int] = set()
        why: dict[int, str] = {}
        for b in store.used():
            if b.address not in w.others:
                continue
            g = _geo(b)
            owner = _owner_of(w, b, g)
            if owner is None:
                continue
            near = [s.at for s in w.others[b.address] if _within(g, s.up, s.radius, AREA)]
            if len(near) > 1:           # ground two bases may use: neither goes alone (A3)
                for at in near:
                    blocked.add(at)
                    why.setdefault(at, "shares copied ground with another player's base")
                continue
            if b.protected:             # kept for good: never left without its base (A5)
                blocked.add(owner)
                why.setdefault(owner, "some of its ground is kept for good")
                continue
            if w.doubt(b.address):
                blocked.add(owner)
                why.setdefault(owner, LOST if w.lost else "a base of yours on this planet "
                                                          "cannot be placed")
                continue
            if _near_any(g, w.own.get(b.address, []), AREA, parts=True):
                blocked.add(owner)
                why.setdefault(owner, "next to a base of yours")
                continue
            found.setdefault(owner, []).append(b.index)
        out = []
        for address, sites in w.others.items():
            for s in sites:
                mine = found.get(s.at, [])
                edits = sum(len(store.bufs[i].edits) for i in mine)
                repeats = sum(len(store.bufs[i].edits) - len(deduped(store.bufs[i].edits))
                              for i in mine)
                said = (why.get(s.at, "next to a base of yours") if s.at in blocked else
                        "no terrain copied from it here" if not mine else "")
                out.append(Other(s.at, w.names.get(s.at, ""), address, tuple(mine), edits,
                                 repeats, said))
        return sorted(out, key=lambda o: (-o.edits, o.name.casefold()))

    def digs(self) -> list[Dig]:
        """The digs your bases keep away from their buildings, and those deleted bases left:
        by base, the farthest first (see the module's words)."""
        return _digs(self.store, self.world)

    def planets(self) -> list[Planet]:
        """Each planet with terrain edits or a base of yours, most edits first."""
        rows: dict[int, list] = {}
        orphans = {b.index for b in _orphan_list(self.store, self.world)}
        for b in self.store.used():
            if b.address is None:
                continue
            r = rows.setdefault(b.address, [0, 0, 0, 0])
            r[0] += int(b.protected)
            r[1] += int(b.index in orphans)
            r[2] += 1
            r[3] += len(b.edits)
        for address in self.world.own:
            rows.setdefault(address, [0, 0, 0, 0])
        out = [Planet(a, len(self.world.own.get(a, [])), *r) for a, r in rows.items()]
        return sorted(out, key=lambda p: (-p.edits, -p.bases, p.address))


def has_part(root: dict, context: str) -> bool:
    try:
        path = psd_path(root, context)
    except EditError:
        return False
    return isinstance(api.get(api.get(root, *path), "TerrainEditData"), dict)


# --- the held changes ----------------------------------------------------------------------------

def _part_words(context: str) -> str:
    return " in the expedition" if context == "expedition" else ""


def free_room(root: dict, context: str, keys) -> Edit:
    """One change: the changes ``keys`` of the part ``context``, run in :data:`ORDER`."""
    keys = [k for k in ORDER if k in set(keys)]
    if not keys:
        raise EditError(NOTHING)
    planner = Planner(root, context)
    before = planner.readout()
    cleared = planner.far_cleared(keys) if "far" in keys else 0
    store = planner.run(keys)
    changes = store.changes(planner.path + ("TerrainEditData",))
    if not changes:
        raise EditError(NOTHING)
    after = store.readout()
    what = (f"free room in the terrain store{_part_words(context)}: "
            + ", ".join(TITLES[k][0].lower() + TITLES[k][1:] for k in keys)
            + f" (base areas {before.protected} -> {after.protected}, terrain edits "
              f"{before.edits:,} -> {after.edits:,})")
    ask = FAR_ASK.format(edits=cleared) if cleared else ""
    return Edit(what, tuple(changes), ask=ask)


def remove_others(root: dict, context: str, chosen) -> Edit:
    """One change: the other players' bases at ``chosen`` (where in PersistentPlayerBases)
    with the terrain copied from them, both together. Refused for one Savecraft cannot take
    with its terrain."""
    chosen = sorted(set(chosen))
    if not chosen:
        raise EditError("Tick a base first.")
    planner = Planner(root, context)
    by_at = {o.at: o for o in planner.others()}
    store = planner.store.copy()
    names, edits = [], 0
    for at in chosen:
        o = by_at.get(at)
        if o is None:
            raise EditError("That base is not another player's base on a planet any more.")
        if o.blocked:
            raise EditError(f"'{o.name}' cannot be removed here: {o.blocked}.")
        for i in o.buffers:
            store.bufs[i].edits = []
        names.append(o.name or "unnamed")
        edits += o.edits
    changes = store.changes(planner.path + ("TerrainEditData",))
    changes += [api.Remove(planner.path + ("PersistentPlayerBases", at)) for at in chosen]
    n = len(chosen)
    what = (f"remove {n} other players' bases" if n != 1 else "remove another player's base")
    what += (f" with the terrain copied from {'them' if n != 1 else 'it'}{_part_words(context)}: "
            + ", ".join(f"'{x}'" for x in names) + f" ({edits:,} terrain edits)")
    return Edit(what, tuple(changes))
