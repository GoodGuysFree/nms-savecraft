"""A player's base parked in storage, and fetched back (the game's own rules on 7.16; not
tested in the game yet).

Parking does to the save what the game's Delete Base does, without its refund (the parked base
keeps its parts) and without its last upload. The base's record leaves
``PersistentPlayerBases``: no save field holds a base's index, so nothing is renumbered. Its own
``Base`` teleporter entries go with it (the same system, within 1 u of it). For a planet base,
so do the protected terrain buffers in its area, which are cleared as the game clears them
(:func:`terrain.base_buffers`). Everything else stays: hired workers, other players' bases,
settlements, missions, inventories.

Fetching it back puts it where it stood:

- the record as it was parked, made the save's player's in the core (the game stamps the owner
  again on load anyway);
- its teleporter entry, by the game's own rule;
- its terrain buffers, into free ones (:func:`terrain.put_back`).

It is refused within 300 u of a base of the player's there, and asked first between 300 and
1,050 u. A copy of it from the game's servers there (``External*``) goes, as the game drops one
at its next save. The construction limit is asked about by the window for every change
of bases.

Only planet and space bases: a freighter's, a corvette's or a station's is never parked.
No Tk here.
"""
from __future__ import annotations

import copy as _copy
import time

from nms_save_vault.core import api

from . import copies, share, terrain
from .edits import Edit, EditError, find, psd_path

#: The bases parked (storage.PARKED_BASES).
PARKED = frozenset({"HomePlanetBase", "PlayerSpaceBase"})
PLANET = "HomePlanetBase"
NOT_THIS_KIND = ("Only a planet base or a space base is parked: a freighter's base goes with "
                 "its freighter, a corvette's with its corvette, and a space station stays.")
#: How near a base of the player's the game refuses one, and how near it still overlaps
#: (the game's own distances).
TOO_NEAR, NEAR = 300.0, 1050.0
#: How many Base entries the teleporter's list keeps.
PORTS_CAP = 500


def _type(record: object) -> object:
    return api.get(record, "BaseType", "PersistentBaseTypes")


def _place(at: object) -> bool:
    return isinstance(at, list) and len(at) == 3 and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in at) and any(at)


def _system(ua: object) -> int | None:
    packed = copies.packed_address(ua)
    return None if packed is None else copies.system_of(packed)


def _own_ports(ports: list, where: int, at: object) -> list[int]:
    """Where ``ports`` holds the base's own entries, as the game's Delete Base finds them:
    Base, the same galaxy and system (any planet), within 1 u of it."""
    here = copies.system_of(where)
    return [i for i, e in enumerate(ports) if isinstance(e, dict)
            and api.get(e, "TeleporterType") == "Base" and _system(api.get(e, "UniverseAddress"))
            == here and copies._distance(api.get(e, "Position"), at) <= 1.0]


def park(root: dict, asset: api.Asset, label: str, base_version: int
         ) -> tuple[bytes, Edit, dict]:
    """(the parked base's file, the edit that takes it out of the decoded save ``root``, what
    its file says of it besides): the base ``asset`` (``label``: how the change names it), with
    its own teleporter entries and, for a planet base, its own protected terrain buffers. Its
    ownership fields are never kept (Savecraft keeps no ownership data); it is made the player's
    again by the core when it is put back (:func:`put_back`). Refused when it has not one base
    computer (put back could not take it). Asked first when hired workers live at it (what the
    game does with one whose base is gone is not known), and when its ground could not be put
    back into this save (its terrain edits are not in the order the game writes them). Refused,
    saying why, for another kind of base, one with no place, and terrain edits Savecraft cannot
    read."""
    now = find(root, asset)
    if now.kind != "base" or now.model not in PARKED:
        raise EditError(NOT_THIS_KIND)
    record = copies._node(root, now.where)
    if not isinstance(record, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    where, at = copies.number(api.get(record, "GalacticAddress")), api.get(record, "Position")
    if where is None or not 0 <= where < 1 << 64 or not _place(at):
        raise EditError("The base has no place the game reads (it drops it when it loads), so "
                        "it is not parked.")
    computers = sum(1 for o in api.items(record, "Objects")
                    if api.get(o, "ObjectID") in copies.BASE_COMPUTERS)
    if computers != 1:                  # what put_back needs: never parked to stay out
        raise EditError("The base has " + ("no base computer" if not computers else
                        "two base computers") + ", which the game finds it by; it could not "
                        "be put back, so it is not parked.")
    path = now.where[:-2]
    psd = copies._node(root, path)
    bases = api.items(psd, "PersistentPlayerBases")
    ports = api.items(psd, "TeleportEndpoints")
    mine = _own_ports(ports, where, at)
    changes: list = [api.Remove(now.where)]
    changes += [api.Remove(path + ("TeleportEndpoints", i)) for i in mine]
    neighbours = [api.get(b, "Position") for n, b in enumerate(bases)
                  if n != now.index and isinstance(b, dict) and _type(b) == PLANET
                  and copies.number(api.get(b, "GalacticAddress")) == where]
    ground: list = []
    asks = []
    if now.model == PLANET:
        ted = api.get(psd, "TerrainEditData")
        found = terrain.base_buffers(ted, where, at, neighbours)
        if found is None:
            raise EditError("That save's terrain edits are not kept the way Savecraft knows, so "
                            "the ground under the base could not go with it; it is not parked.")
        ground = found
        changes += terrain.cleared(ted, path + ("TerrainEditData",), ground)
        if ground and not terrain.ordered(ted):
            # fetching back needs the order the game writes (terrain.put_back): never park
            # ground that cannot come back without saying so
            asks.append("That save's terrain edits are not in the order the game writes them, "
                        "so the ground under this base can't be put back into this save, only "
                        "into another one.")
    # the newest of its entries, at its very planet first: the one the game lists for it
    # and keeps when it adds them again
    exact = [i for i in mine
             if copies.packed_address(api.get(ports[i], "UniverseAddress")) == where]
    port = _copy.deepcopy(ports[(exact or mine)[-1]]) if mine else None
    data = share.export_asset(root, now, base_version, parked=(port, ground))
    # a hired worker names its base by its planet only: said only when no
    # other base of the player's is on that planet
    workers = 0 if neighbours or now.model != PLANET else sum(
        1 for w in api.items(psd, "NPCWorkers") if isinstance(w, dict)
        and api.get(w, "HiredWorker") is True and api.get(w, "FreighterBase") is not True
        and copies.number(api.get(w, "BaseUA")) == where)
    if workers:
        asks.append(f"{'A worker' if workers == 1 else f'{workers} workers'} you hired at this "
                    f"base stay{'s' if workers == 1 else ''} in the save while it is parked; "
                    f"what the game does with a worker whose base is gone is not known yet.")
    # never its ownership fields (its owner block, server id, last editor): the core makes it
    # the player's again when it is put back (Savecraft keeps no ownership data)
    details = {"owner_time": api.owner_time(record), "teleporters": len(mine),
               "terrain": len(ground), "workers": workers}
    return data, Edit(f"park {label} in storage", tuple(changes),
                      " ".join(asks) + " Go ahead?" if asks else ""), details


#: Said when a parked base goes into a save of another account: there it is a copy, never
#: uploaded from that account.
OTHER_ACCOUNT = ("That save is of another account than the one it was parked from, so there "
                 "it is a copy: if you uploaded the base, don't upload it from that save too.")
#: Why a base does not go into an Xbox or GOG save with no base of the player's: the core makes
#: it theirs from another base of theirs there, or (core 0.7.0.1) from the player's own record
#: of a Steam save only, as a base's owner cannot be told from an Xbox or GOG one. What to do.
NO_BASE_THERE = ("{a_save} needs a base of yours in it first to make this base yours there: "
                 "claim any base or a freighter in that save, save in the game, then fetch "
                 "this one back.")
#: The same for a Steam save the core could not make it the player's in (no record of its
#: player, or an older core).
NO_OWNER_THERE = ("That save has no base of yours (not even a freighter) to make this base "
                  "yours there. Claim any base or a freighter in that save, save in the game, "
                  "then fetch this one back.")
#: How the refusal names a save of a platform whose player's record gives no owner.
_A_SAVE = {"xbox": "An Xbox save", "gog": "A GOG save"}


def no_base_there(platform: str | None) -> str:
    """Why a parked base does not go into a save of ``platform`` with no base of the player's
    (the core refused to make it theirs there), and what to do."""
    a_save = _A_SAVE.get(platform or "")
    return NO_BASE_THERE.format(a_save=a_save) if a_save else NO_OWNER_THERE


def put_back(shared: share.Shared, target: dict, context: str, *, upgrade: bool = False,
             newer: bool | None = False, other_account: bool = False,
             made: int | None = None) -> Edit:
    """The edit that puts the parked base of ``shared`` back where it stood, into the game
    ``context`` of the decoded save ``target``. ``upgrade``/``newer``:
    a file of another game version, fitted as Import from a file fits one; ``other_account``:
    the save is of another account (a copy there: asked first); ``made``: when its owner block
    was made, kept from when it was parked. It is made the player's in the core (``api.owned``,
    the only way: Savecraft keeps no ownership data), from another base of theirs there or, in
    a Steam save with none (core 0.7.0.1), from the save's own player record; an Xbox or GOG
    save with none is refused, saying what to do. Refused, saying why, within
    300 u of a base of the player's on that planet (in space: in that system), and for one
    the game would drop; asked first between 300 and 1,050 u, at the game's claim limit, when
    its terrain edits cannot go back, and when the save holds a copy of it from the game's
    servers (which goes)."""
    entry, port, fitted = share.fitted_base(shared, target, context, upgrade, newer)
    kind = _type(entry)
    if kind not in PARKED:
        raise EditError(NOT_THIS_KIND)
    where, at = copies.number(api.get(entry, "GalacticAddress")), api.get(entry, "Position")
    if where is None or not 0 <= where < 1 << 64 or not _place(at):
        raise EditError("The base has no place the game reads, so the game would drop it.")
    computers = sum(1 for o in api.items(entry, "Objects")
                    if api.get(o, "ObjectID") in copies.BASE_COMPUTERS)
    if computers != 1:
        raise EditError("The base has " + ("no base computer" if not computers else
                        "two base computers") + ", which the game finds it by; it is not put "
                        "back.")
    path = psd_path(target, context)
    psd = copies._node(target, path)
    bases = api.get(psd, "PersistentPlayerBases")
    if not isinstance(bases, list):
        raise EditError("That save keeps no bases.")
    asks = [fitted] if fitted else []
    if other_account:
        asks.append(OTHER_ACCOUNT)
    mine = [b for b in bases if isinstance(b, dict) and _type(b) in PARKED
            and copies._same_ground(kind, _type(b))
            and copies.number(api.get(b, "GalacticAddress")) == where]
    near = sorted(copies._distance(api.get(b, "Position"), at) for b in mine)
    if near and near[0] < 1.0:
        raise EditError("That save has a base of yours at the very spot this one stood (most "
                        "likely this base, from before it was parked).")
    if near and near[0] < TOO_NEAR:
        raise EditError(f"That save has a base of yours {int(near[0])} u from where this one "
                        f"stood; the game refuses a base closer than {int(TOO_NEAR)} u.")
    if near and near[0] < NEAR:
        asks.append(f"That save has a base of yours {int(near[0])} u from where this one "
                    f"stood; the two overlap.")
    same_kind = sum(1 for b in bases if isinstance(b, dict) and _type(b) == kind)
    if same_kind >= copies.BASE_LIMITS[kind]:
        asks.append(f"That save has {same_kind} bases of this kind, the most the game lets you "
                    f"claim: it loads, but no new one can be claimed there.")
    # a copy of it from the game's servers: within 1 u, or of its name there
    name = api.get(entry, "Name")
    servers = [i for i, b in enumerate(bases) if isinstance(b, dict)
               and str(_type(b)).startswith("External")
               and copies.number(api.get(b, "GalacticAddress")) == where
               and (copies._distance(api.get(b, "Position"), at) <= 1.0
                    or (isinstance(name, str) and name and api.get(b, "Name") == name))]
    if servers:
        asks.append("That save holds a copy of this base from the game's servers (listed as "
                    "another player's); it goes, as the game itself drops it at its next save.")
    copied = _copy.deepcopy(entry)
    for field, value in (("IsReported", False), ("IsFeatured", False)):
        if copies._key(field) in copied:
            copied[copies._key(field)] = value
    stamp = made if isinstance(made, int) and not isinstance(made, bool) and made >= 0 \
        else int(time.time())
    platform = copies.TARGET_PLATFORM.get()     # the save's: which player record is its own
    try:
        raw = api.owned(copied, target, context, made=stamp, platform=platform)
    except api.EditRefused as exc:
        if "no base" not in str(exc):
            raise EditError("That base cannot be made yours there.") from None
        raise EditError(no_base_there(platform)) from None
    listed = path + ("PersistentPlayerBases",)
    # in the place of the servers' copy when there is one (where it stands in the list does
    # not matter: the game writes its own bases first at every save), else at the end
    changes: list = [api.Replace(listed + (servers[0],), raw)] if servers else [
        api.Insert(listed, len(bases), raw)]
    changes += [api.Remove(listed + (i,)) for i in servers[1:]]
    ports = api.get(psd, "TeleportEndpoints")
    if isinstance(ports, list):
        if port is None:
            port = copies._built_teleporter(entry, where, list(ports))
        if port is not None:
            changes += _teleporter(path + ("TeleportEndpoints",), ports, port, asks)
    if kind == PLANET:
        changes += _ground(shared, psd, path, where, asks)
    label = f"'{shared.name}'" if shared.name else "a base"
    return Edit(f"put base {label} back where it stood", tuple(changes),
                " ".join(asks) + " Put it in?" if asks else "")


def _teleporter(at: tuple, ports: list, port: dict, asks: list) -> list:
    """The changes that add the base's teleporter entry ``port`` to ``ports`` (at ``at``) as
    the game adds one: an entry of the same destination (Base, the same
    system, within 1 u or of the same name) goes, the new one goes at the end (shown first),
    and at the game's cap of Base entries the oldest goes (asked)."""
    here, spot, name = (_system(api.get(port, "UniverseAddress")), api.get(port, "Position"),
                        api.get(port, "Name"))
    drop = [i for i, e in enumerate(ports) if isinstance(e, dict)
            and api.get(e, "TeleporterType") == "Base"
            and _system(api.get(e, "UniverseAddress")) == here
            and (copies._distance(api.get(e, "Position"), spot) <= 1.0
                 or (isinstance(name, str) and name and api.get(e, "Name") == name))]
    left = [i for i, e in enumerate(ports) if i not in drop
            and api.get(e, "TeleporterType") == "Base"]
    if len(left) >= PORTS_CAP:
        oldest = api.get(ports[left[0]], "Name")
        drop.append(left[0])
        called = f"'{oldest}'" if isinstance(oldest, str) and oldest.strip() else "an unnamed one"
        asks.append(f"That save's teleporter keeps {PORTS_CAP} bases; {called}, the oldest, "
                    f"goes to make room.")
    if drop and max(drop) == len(ports) - 1:        # one edit, as the core needs it
        kept = [e for i, e in enumerate(ports) if i not in drop]
        return [api.Replace(at, api.dumps([*kept, port]))]
    return [*(api.Remove(at + (i,)) for i in sorted(drop)),
            api.Insert(at, len(ports), api.dumps(port))]


def _ground(shared: share.Shared, psd: object, path: tuple, where: int, asks: list) -> list:
    """The changes that put a planet base's terrain buffers back; what to
    ask when they cannot go back, or not all protected, added to ``asks``."""
    stays = ("Its terrain edits (the ground dug or flattened under it) cannot go back: {why}. "
             "Some parts may float or sink into the ground.")
    ground = shared.terrain
    if ground is True:
        asks.append(stays.format(why="they could not be read when it was taken"))
        return []
    if not isinstance(ground, list) or not ground:
        return []                       # it had none (False: a file that carries none)
    buffers = terrain.from_file(ground, where)
    if not buffers:                     # never put back bare without a word
        asks.append(stays.format(why="its file's terrain edits cannot be read"))
        return []
    put = terrain.put_back(api.get(psd, "TerrainEditData"), path + ("TerrainEditData",),
                           buffers, where)
    if put.why:
        asks.append(stays.format(why=put.why))
    if put.bare:
        asks.append(f"That save has {put.protected} protected terrain buffers, and the game "
                    f"protects {terrain.CAP} at most: {put.bare} of this base's are not "
                    f"protected, so the game may reuse them for new edits elsewhere.")
    return put.changes
