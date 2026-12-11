"""A planet's terrain edits (``TerrainEditData``), copied with a base (the game's own
rules).

- 256 buffers, each a box of edits on one planet (``GalacticAddresses``, ``BufferAnchors``);
  buffer i's edits are ``Edits[sum(BufferSizes[:i]) : sum(BufferSizes[:i+1])]``, in index
  order; a free buffer has size 0 (its address and anchor are left over, never read).
- ``BufferAges`` is the most-recently-used order of the buffer indices (a permutation, the
  ones in use first); ``BufferProtected`` keeps a buffer from being reused or trimmed first.
- ``Edits`` stays as long as it is (30,000 in the game), padded with empty edits; the sizes
  never add up to more (the loader does not check: more reads garbage).
- A buffer belongs to a planet, not to a base: a copy takes every buffer of the base's
  address, protected and first in the order, into free buffers of the target, and never adds
  them on top of the target's own buffers of that planet (doubled edits were not tested).
- A base parked takes only its own: the protected buffers in its area, which the game's
  Delete Base clears; fetched back, they go into free buffers again.

No Tk here.
"""
from __future__ import annotations

import copy as _copy
import math
from dataclasses import dataclass

from nms_save_vault.core import api

FIELDS = ("BufferAnchors", "GalacticAddresses", "Edits", "BufferSizes", "BufferAges",
          "BufferProtected")


@dataclass(frozen=True)
class Buffer:
    index: int
    address: int
    anchor: object
    edits: tuple
    protected: bool


def _number(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 16) if value.lower().startswith("0x") else int(value)
        except ValueError:
            return None
    return None


def _lists(ted: object, *, order: bool = True) -> dict | None:
    """The six lists of ``ted``, or None when they are not as the game keeps them.
    ``order``: ``BufferAges`` must be a permutation too (a store written to; one only read
    may have a list the game's loader repairs)."""
    out = {name: api.items(ted, name) for name in FIELDS}
    n = len(out["BufferSizes"])
    if not n or any(len(out[name]) != n for name in FIELDS if name != "Edits"):
        return None
    sizes = out["BufferSizes"]
    if not all(isinstance(s, int) and not isinstance(s, bool) and s >= 0 for s in sizes):
        return None
    if sum(sizes) > len(out["Edits"]) or (order and sorted(out["BufferAges"]) != list(range(n))):
        return None
    return out


def buffers_at(ted: object, address: int) -> list[Buffer] | None:
    """The buffers in use of ``ted`` on the planet ``address``, in index order; None when the
    store cannot be read and names that planet (its edits cannot come)."""
    lists = _lists(ted, order=False)
    if lists is None:
        named = any(_number(g) == address for g in api.items(ted, "GalacticAddresses"))
        return None if named else []
    out, at = [], 0
    for i, size in enumerate(lists["BufferSizes"]):
        if size and _number(lists["GalacticAddresses"][i]) == address:
            out.append(Buffer(i, address, lists["BufferAnchors"][i],
                              tuple(lists["Edits"][at:at + size]),
                              lists["BufferProtected"][i] is True))
        at += size
    return out


def address_value(address: int) -> int | str:
    """An address as the game writes one: a number up to 2^53-1, else "0x" and hex digits."""
    return address if address < 1 << 53 else f"0x{address:X}"


FULL = "that save has no room for them (its store of terrain edits is full of protected ones)"
TOO_MANY = "they are more than that save's store of terrain edits holds"
SHAPE = "this save keeps its terrain edits in another shape"
CAP = 128            # protected buffers the game keeps at load, the first by index (s5)


@dataclass(frozen=True)
class Added:
    changes: list               # the changes; [] when nothing goes in
    why: str                    # why they stay behind; "" when they go in, or are there
    dropped: int = 0            # the target's edits that make way for them
    bare: int = 0               # copied buffers left unprotected (the game's cap of 128)
    protected: int = 0          # the target's own protected buffers


def added(ted: object, path: tuple, buffers: list, address: int) -> Added:
    """The changes that put ``buffers`` (a base's, of the planet ``address``: Buffer, or
    dicts of a file's) into the target's ``ted`` at ``path`` — or no changes and why they
    stay behind (no room, the target's own edits on that planet, a store not as the game
    keeps it). Buffers the target holds already (the same planet copied before) need none.

    Protection: the game keeps the flag on the first 128 protected buffers by index only, so
    copied buffers are protected only while the target's own and theirs stay within 128: the
    target's own never lose it.

    Room is made as the game makes it when its store is full (the
    first pass only): from the least recently used buffer that is not protected, a whole
    buffer when it is no bigger than what is still over, else its oldest edits that are not a
    base's (type 7) first. Protected buffers are never trimmed: then the copy has no room."""
    if not buffers:
        return Added([], "")
    lists = _lists(ted)
    if lists is None or not _like(lists["Edits"], buffers):
        return Added([], SHAPE)
    sizes = lists["BufferSizes"]
    own = buffers_at(ted, address) or []
    if own:
        mine = {_same(b) for b in own}
        if all(_same(b) in mine for b in buffers):        # copied before: all there
            return Added([], "")
        return Added([], "that save has terrain edits of its own on that planet")
    pool = len(lists["Edits"])
    per, at = [], 0
    for size in sizes:
        per.append(list(lists["Edits"][at:at + size]))
        at += size
    count = sum(len(b.edits) for b in buffers)
    if len(buffers) > len(sizes) or count > pool:
        return Added([], TOO_MANY)
    free = [i for i, size in enumerate(sizes) if not size]
    over = sum(sizes) + count - pool
    lru = [i for i in reversed(lists["BufferAges"])
           if sizes[i] and lists["BufferProtected"][i] is not True]
    dropped = 0
    emptied: list = []
    for i in lru:
        if over <= 0 and len(free) + len(emptied) >= len(buffers):
            break
        if over >= len(per[i]) or len(free) + len(emptied) < len(buffers):
            over -= len(per[i])
            dropped += len(per[i])
            per[i] = []
            emptied.append(i)
            continue
        while over > 0:
            j = next((n for n, e in enumerate(per[i]) if _kind(e) != 7), 0)
            del per[i][j]
            over -= 1
            dropped += 1
    if over > 0 or len(free) + len(emptied) < len(buffers):
        return Added([], FULL)
    blank = _blank(lists["Edits"], sum(sizes))
    new = {name: list(lists[name]) for name in FIELDS if name != "Edits"}
    used = (free + emptied)[:len(buffers)]
    kept = sum(1 for i, part in enumerate(per) if part and lists["BufferProtected"][i] is True)
    room = max(0, CAP - kept)
    # the ones protected in their own save first, then in their order
    flagged = set(sorted(range(len(buffers)), key=lambda n: not buffers[n].protected)[:room])
    for n, (i, b) in enumerate(zip(used, buffers)):
        new["GalacticAddresses"][i] = address_value(address)
        new["BufferAnchors"][i] = _copy.deepcopy(b.anchor)
        new["BufferProtected"][i] = n in flagged
        per[i] = [_copy.deepcopy(e) for e in b.edits]
    for i, part in enumerate(per):
        new["BufferSizes"][i] = len(part)
    # the copied buffers first in the order, then the others in use, then the free ones
    rest = [i for i in lists["BufferAges"] if i not in used]
    new["BufferAges"] = (used + [i for i in rest if per[i]] + [i for i in rest if not per[i]])
    edits = [e for part in per for e in part]
    if len(edits) > pool:                                 # never past the pool
        return Added([], FULL)
    edits += [_copy.deepcopy(blank) for _ in range(pool - len(edits))]
    changes = [api.Replace(path + (name,), api.dumps(new[name]))
               for name in FIELDS if name != "Edits"]
    changes.append(api.Replace(path + ("Edits",), api.dumps(edits)))
    return Added(changes, "", dropped, len(buffers) - len(flagged), kept)


def _same(b: Buffer) -> str:
    """What makes two buffers the same one: its anchor and edits (never its index)."""
    return api.dumps([b.anchor, list(b.edits)]).decode("utf-8")


def _like(edits: list, buffers: list) -> bool:
    """Whether every edit of ``buffers`` is shaped as the target's own (the same two keys,
    whole numbers in the game's ranges) and every anchor is three finite numbers in reach
    (a file's edits are never trusted)."""
    model = next((e for e in edits if isinstance(e, dict)), None)
    keys = set(model) if model is not None else None
    for b in buffers:
        if not (isinstance(b.anchor, list) and len(b.anchor) == 3 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= REACH
                for v in b.anchor)):
            return False
        for e in b.edits:
            if not isinstance(e, dict) or (keys is not None and set(e) != keys) or len(e) != 2:
                return False
            pos, data = api.get(e, "Position"), api.get(e, "Data")
            if not (_whole(pos) and -(1 << 31) <= pos < 1 << 32
                    and _whole(data) and 0 <= data <= 255):
                return False
    return True


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


#: How far from a planet's centre an anchor can be: far past any planet (its radius is a few
#: thousand u), never 1e300.
REACH = 10_000_000.0


def _kind(edit: object) -> int | None:
    """An edit's type, the low 3 bits of its ``Data`` (7: a base's edit)."""
    data = _number(api.get(edit, "Data"))
    return None if data is None else data & 7


def _blank(edits: list, used: int) -> object:
    """An empty edit (``Position`` 0, ``Data`` 0) in the save's own spelling."""
    if used < len(edits):
        return _copy.deepcopy(edits[used])
    model = edits[0] if edits and isinstance(edits[0], dict) else {}
    return {k: 0 for k in model}


def from_file(entries: object, address: int) -> list[Buffer] | None:
    """A base file's terrain buffers (``[{"anchor", "edits", "protected"}]``) as Buffers;
    None when they are not as Savecraft writes them."""
    if not isinstance(entries, list):
        return None
    out = []
    for n, e in enumerate(entries):
        if not (isinstance(e, dict) and isinstance(e.get("edits"), list) and e["edits"]
                and all(isinstance(x, dict) for x in e["edits"])
                and isinstance(e.get("anchor"), list) and len(e["anchor"]) == 3
                and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                        for v in e["anchor"])
                and isinstance(e.get("protected"), bool)):
            return None
        out.append(Buffer(n, address, e["anchor"], tuple(e["edits"]), e["protected"]))
    if len(out) > 256 or not _like([], out):            # shaped as a save's
        return None
    return out


def to_file(buffers: list[Buffer]) -> list[dict]:
    """A base's terrain buffers as its file keeps them."""
    return [{"anchor": b.anchor, "edits": list(b.edits), "protected": b.protected}
            for b in buffers]


# --- one base's own buffers: taken with it when it is parked, put back when it is fetched ----
# (read in the game's code, untested in game)

#: How far from a base its protected buffers lie: its radius, 1,000 u, and the 50 u the game
#: adds, along the ground.
AREA = 1050.0


def _unit(v: object) -> tuple[list[float], float] | None:
    """``v`` (three numbers) as a direction from the planet's centre and its length; None for
    what is not one."""
    if not (isinstance(v, list) and len(v) == 3 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
            for x in v)):
        return None
    n = math.sqrt(sum(x * x for x in v))
    return ([x / n for x in v], n) if n else None


def _angle(a: list[float], b: list[float]) -> float:
    return math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)))))


def base_buffers(ted: object, address: int, at: object, others: list) -> list[Buffer] | None:
    """The protected buffers in use of ``ted`` that belong to a planet base standing at ``at``
    on the planet ``address``: on that planet, in its area (the angle between
    the anchor and the base, from the planet's centre, times the base's distance from it, at
    most :data:`AREA`) and nearer it by that angle than to any of ``others`` (the places of the
    player's other bases on that planet). A buffer's anchor lies on the base's line from the
    planet's centre but not at its distance, so directions are compared, not places. The most
    recently used first (``BufferAges``). None when the store cannot be read and names that
    planet."""
    found = buffers_at(ted, address)
    here = _unit(at)
    if found is None or here is None:
        return None if found is None else []
    there = [u for u, _n in (x for x in (_unit(o) for o in others) if x is not None)]
    out = []
    for b in found:
        anchor = _unit(b.anchor)
        if not b.protected or anchor is None:
            continue
        angle = _angle(anchor[0], here[0])
        if angle * here[1] > AREA or any(_angle(anchor[0], u) <= angle for u in there):
            continue
        out.append(b)
    ages = api.items(ted, "BufferAges")
    rank = {i: n for n, i in enumerate(ages) if isinstance(i, int)}
    return sorted(out, key=lambda b: rank.get(b.index, len(ages)))


def cleared(ted: object, path: tuple, buffers: list[Buffer]) -> list:
    """The changes that clear ``buffers`` of ``ted`` at ``path`` as the game clears a deleted
    base's: their edits taken out of ``Edits`` (the later ones move down and
    empty edits fill its end, so it keeps its length), size 0, not protected; their address,
    anchor and place in ``BufferAges`` left as they are (the game leaves them)."""
    lists = _lists(ted, order=False)
    if not buffers or lists is None:
        return []
    gone = {b.index for b in buffers}
    sizes, edits = lists["BufferSizes"], lists["Edits"]
    kept, at = [], 0
    for i, size in enumerate(sizes):
        if i not in gone:
            kept += edits[at:at + size]
        at += size
    blank = _blank(edits, sum(sizes))
    kept += [_copy.deepcopy(blank) for _ in range(len(edits) - len(kept))]
    new_sizes = [0 if i in gone else s for i, s in enumerate(sizes)]
    new_flags = [False if i in gone else p for i, p in enumerate(lists["BufferProtected"])]
    return [api.Replace(path + ("BufferSizes",), api.dumps(new_sizes)),
            api.Replace(path + ("BufferProtected",), api.dumps(new_flags)),
            api.Replace(path + ("Edits",), api.dumps(kept))]


NO_FREE = "that save has no free terrain buffer left for them"
NO_ROOM = "that save's store of terrain edits is too full for them"


def _anchor_key(anchor: object) -> tuple | None:
    return tuple(float(v) for v in anchor) if _unit(anchor) is not None else None


def ordered(ted: object) -> bool:
    """Whether :func:`put_back` can put buffers into ``ted``: its lists as the game keeps
    them, ``BufferAges`` a permutation (the game's loader repairs one that is not,
    a repair not to rely on). Parking a base asks first when its ground could not come back."""
    return _lists(ted) is not None


def put_back(ted: object, path: tuple, buffers: list[Buffer], address: int) -> Added:
    """The changes that put a parked base's ``buffers`` (of the planet ``address``) back into
    ``ted`` at ``path`` — or none, and why they stay out. One whose anchor
    has edits on that planet already is left out: the player has edited there since, and the
    live one stays. The rest go into free buffers: the one each was cleared from when it is
    still free, else one never used (address 0), else another cleared one; never over a
    buffer in use, never past the store's edits (all or none). Protected while the save's own
    and theirs stay within the game's 128 (:data:`CAP`; the save's own never lose it), and
    first in the order of use, as the game puts a buffer just edited."""
    if not buffers:
        return Added([], "")
    lists = _lists(ted)                 # the rule of :func:`ordered`
    if lists is None or not _like(lists["Edits"], buffers):
        return Added([], SHAPE)
    sizes, places, anchors = (lists["BufferSizes"], lists["GalacticAddresses"],
                              lists["BufferAnchors"])
    live = {_anchor_key(anchors[i]) for i, size in enumerate(sizes)
            if size and _number(places[i]) == address}
    going = [b for b in buffers if _anchor_key(b.anchor) not in live]
    if not going:
        return Added([], "")
    pool = len(lists["Edits"])
    if sum(sizes) + sum(len(b.edits) for b in going) > pool:
        return Added([], NO_ROOM)
    free = [i for i, size in enumerate(sizes) if not size]
    used: list[int | None] = [None] * len(going)
    for n, b in enumerate(going):           # the very buffer it was cleared from
        used[n] = next((i for i in free if i not in used and _number(places[i]) == address
                        and _anchor_key(anchors[i]) == _anchor_key(b.anchor)), None)
    rest = sorted((i for i in free if i not in used), key=lambda i: _number(places[i]) != 0)
    for n in range(len(going)):
        if used[n] is None:
            if not rest:
                return Added([], NO_FREE)
            used[n] = rest.pop(0)
    per, at = [], 0
    for size in sizes:
        per.append(list(lists["Edits"][at:at + size]))
        at += size
    new = {name: list(lists[name]) for name in FIELDS if name != "Edits"}
    kept = sum(1 for i, part in enumerate(per) if part and lists["BufferProtected"][i] is True)
    room = max(0, CAP - kept)
    flagged = set(sorted(range(len(going)), key=lambda n: not going[n].protected)[:room])
    for n, (i, b) in enumerate(zip(used, going)):
        new["GalacticAddresses"][i] = address_value(address)
        new["BufferAnchors"][i] = _copy.deepcopy(b.anchor)
        new["BufferProtected"][i] = n in flagged
        per[i] = [_copy.deepcopy(e) for e in b.edits]
    for i, part in enumerate(per):
        new["BufferSizes"][i] = len(part)
    others = [i for i in lists["BufferAges"] if i not in used]
    new["BufferAges"] = (list(used) + [i for i in others if per[i]]
                         + [i for i in others if not per[i]])
    blank = _blank(lists["Edits"], sum(sizes))
    edits = [e for part in per for e in part]
    edits += [_copy.deepcopy(blank) for _ in range(pool - len(edits))]
    changes = [api.Replace(path + (name,), api.dumps(new[name]))
               for name in FIELDS if name != "Edits"]
    changes.append(api.Replace(path + ("Edits",), api.dumps(edits)))
    return Added(changes, "", 0, len(going) - len(flagged), kept)
