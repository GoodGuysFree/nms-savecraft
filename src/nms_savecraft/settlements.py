"""A claimed settlement copied to another save of the same user (the game's own
rules).

- A settlement's identity is its ``SeedValue``; its planet its ``UniverseAddress`` (packed).
  Both mean the same in every save: a copy keeps them, its ``UniqueId`` and its ``Position``.
- It is the player's by its owner block: the core makes it the target player's
  (``api.rehomed``), as for a base.
- On load the game keeps at most 4 owned settlements (a fifth is reset), one owned per
  planet unless it has local data, and the ring buffer index (``SettlementStateRingBuffer
  IndexV2``) names the state the next visit overwrites.
- What goes together: the ``SettlementStatesV2`` entry (over a cached copy of the same seed,
  else an empty or unowned entry, never at the ring index), its ``SettlementHistory`` entry
  (into a free one of the 4), its ``SettlementLocalSaveData`` entry when it has one, and its
  ``Settlement`` teleporter.

Main game only; a claimed settlement is one whose history entry has a ``PlayerClaimedTime``.
No Tk here.
"""
from __future__ import annotations

import copy as _copy
from dataclasses import dataclass

from nms_save_vault.core import api

from .copies import packed_address
from .edits import Edit, EditError, psd_path

STATES, HISTORY, LOCAL = "SettlementStatesV2", "SettlementHistory", "SettlementLocalSaveData"
RING = "SettlementStateRingBufferIndexV2"
MOST = 4                                # owned settlements the game keeps


@dataclass(frozen=True)
class Settlement:
    context: str
    seed: int
    name: str
    state: int                          # where in SettlementStatesV2
    history: int                        # where in SettlementHistory
    local: int | None                   # where in SettlementLocalSaveData, when it has one
    endpoint: int | None                # where in TeleportEndpoints, when it has one


def number(value: object) -> int | None:
    """A seed or a packed address as a number: saves write a long one as "0x" hex text."""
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


def _node(root: dict, path: tuple) -> object:
    node: object = root
    for step in path:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    return node


def _claimed_time(entry: object) -> float:
    t = api.get(entry, "PlayerClaimedTime")
    return float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else 0.0


def _distance(a: object, b: object) -> float:
    if not (isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in (*a, *b))):
        return float("inf")
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _endpoint(psd: object, state: object) -> int | None:
    """Its teleporter: the settlement one at its address (one on every claimed settlement of
    the real saves, 8 of 8, 2026-11-10; its position is the teleporter's, not the state's),
    the nearest when a planet has several."""
    where, at = number(api.get(state, "UniverseAddress")), api.get(state, "Position")
    found = [(i, e) for i, e in enumerate(api.items(psd, "TeleportEndpoints"))
             if api.get(e, "TeleporterType") == "Settlement"
             and packed_address(api.get(e, "UniverseAddress")) == where]
    if not found:
        return None
    return min(found, key=lambda pair: _distance(api.get(pair[1], "Position"), at))[0]


def _same_spot(psd: object, port: object) -> int | None:
    """A settlement teleporter of ``psd`` at the address and the very place of ``port``."""
    where, at = packed_address(api.get(port, "UniverseAddress")), api.get(port, "Position")
    return next((i for i, e in enumerate(api.items(psd, "TeleportEndpoints"))
                 if api.get(e, "TeleporterType") == "Settlement"
                 and packed_address(api.get(e, "UniverseAddress")) == where
                 and _distance(api.get(e, "Position"), at) < 1.0), None)


def claimed(root: dict, context: str = "base") -> list[Settlement]:
    """The settlements the save ``root`` has claimed in ``context``, in its history's order."""
    psd = _node(root, psd_path(root, context))
    states = api.items(psd, STATES)
    local = api.items(psd, LOCAL)
    out = []
    for h, entry in enumerate(api.items(psd, HISTORY)):
        seed = number(api.get(entry, "SeedValue"))
        if not seed or _claimed_time(entry) <= 0:
            continue
        at = next((i for i, s in enumerate(states) if number(api.get(s, "SeedValue")) == seed),
                  None)
        if at is None:
            continue
        name = api.get(states[at], "Name")
        here = next((i for i, x in enumerate(local) if number(api.get(x, "Seed")) == seed), None)
        out.append(Settlement(context, seed, name if isinstance(name, str) else "", at, h, here,
                              _endpoint(psd, states[at])))
    return out


def _slot(states: list, ring: int, taken: set, seed: int) -> int | None:
    """Where in the target's states a settlement goes: over a cached copy of its seed, else
    an empty entry, else one no settlement of the save is, the one the ring buffer reaches
    last first; never at the ring index unless a cached copy is there (the ring
    then moves on past it: :func:`_ring_after`)."""
    same = [i for i, s in enumerate(states) if number(api.get(s, "SeedValue")) == seed]
    if same:
        return same[0]
    n = len(states)
    order = [(ring - k) % n for k in range(1, n + 1)] if n else []
    free = [i for i in order if i != ring and i not in taken]
    empty = [i for i in free if not number(api.get(states[i], "SeedValue"))]
    return (empty or free or [None])[0]


def _ring_after(n: int, ring: int, owned: set) -> int:
    """The ring buffer index moved on past ``ring`` and every owned entry, as the game moves
    it."""
    for k in range(1, n + 1):
        i = (ring + k) % n
        if i not in owned:
            return i
    return ring


def copy_settlement(source: dict, settlement: Settlement, target: dict, context: str = "base",
                    *, whence: str = "in from another save") -> Edit:
    """The edit that gives ``target`` the settlement ``settlement`` of ``source``, claimed by
    the target's player, with its history entry, local data and teleporter (4.1)."""
    now = next((s for s in claimed(source, settlement.context) if s.seed == settlement.seed),
               None)
    if now is None:
        raise EditError("That save no longer has that settlement; the list was read again.")
    s_psd = _node(source, psd_path(source, settlement.context))
    t_path = psd_path(target, context)
    t_psd = _node(target, t_path)
    s_states, t_states = api.items(s_psd, STATES), api.items(t_psd, STATES)
    record = s_states[now.state]
    mine = claimed(target, context)
    if any(s.seed == now.seed for s in mine):
        raise EditError("That save has that settlement already.")
    t_history = api.items(t_psd, HISTORY)
    # a history entry of its seed whose state the game overwrote since is the one it takes
    # back: one settlement never has two
    own = next((i for i, h in enumerate(t_history) if number(api.get(h, "SeedValue")) == now.seed),
               None)
    free = own if own is not None else next(
        (i for i, h in enumerate(t_history) if _claimed_time(h) <= 0), None)
    if len(mine) >= MOST:
        raise EditError(f"That save has {MOST} settlements already, the most the game keeps (it "
                        f"resets a fifth when the save loads).")
    if free is None:                    # left-over entries of others fill it
        raise EditError(f"That save's settlement history is full (it keeps {MOST} entries, "
                        f"some of settlements it no longer has), so the game would not keep "
                        f"another.")
    planet = number(api.get(record, "UniverseAddress"))
    neighbours = [s for s in mine if number(api.get(t_states[s.state], "UniverseAddress")) == planet]
    if neighbours and (now.local is None or any(s.local is None for s in neighbours)):
        # two on one planet stay only when each has its local data (the game's own rule)
        raise EditError("That save already has a settlement on that planet; the game keeps a "
                        "second one there only when both have their local data, and one has "
                        "none.")
    if not t_states or not any(isinstance(s, dict) and set(s) == set(record) for s in t_states):
        raise EditError("That save keeps its settlements with other fields; it was written by "
                        "another game version.")
    ring = number(api.get(t_psd, RING)) or 0
    at = _slot(t_states, ring, {s.state for s in mine}, now.seed)
    if at is None:
        raise EditError("That save has no place for another settlement.")
    try:
        from .copies import TARGET_PLATFORM
        raw = api.rehomed(_copy.deepcopy(record), target, context,
                          platform=TARGET_PLATFORM.get())
    except api.EditRefused as exc:
        if "no base" in str(exc):
            raise EditError("That save has no base of yours yet, so the settlement cannot be "
                            "made yours there.") from None
        # a core before NMS Save Vault 0.3.10 rehomes bases only
        raise EditError("Savecraft cannot make this settlement yours here. Nothing was "
                        "changed.") from None
    changes: list = [api.Replace(t_path + (STATES, at), raw),
                     api.Replace(t_path + (HISTORY, free),
                                 api.dumps(api.items(s_psd, HISTORY)[now.history]))]
    if at == ring:                      # never left where the next visit writes
        changes.append(api.Replace(t_path + (RING,), api.dumps(_ring_after(
            len(t_states), ring, {s.state for s in mine} | {at}))))
    if now.local is not None:
        entry = api.items(s_psd, LOCAL)[now.local]
        t_local = api.items(t_psd, LOCAL)
        same = next((i for i, x in enumerate(t_local) if number(api.get(x, "Seed")) == now.seed),
                    None)
        if not isinstance(api.get(t_psd, LOCAL), list):
            raise EditError("That save keeps no settlement data list.")
        changes.append(api.Replace(t_path + (LOCAL, same), api.dumps(entry)) if same is not None
                       else api.Insert(t_path + (LOCAL,), len(t_local), api.dumps(entry)))
    if now.endpoint is not None and isinstance(api.get(t_psd, "TeleportEndpoints"), list):
        port = api.items(s_psd, "TeleportEndpoints")[now.endpoint]
        # over a left-over one at its address, never over a neighbour's teleporter:
        # with a neighbour there, only over its own, where it stands
        there = _same_spot(t_psd, port) if neighbours else _endpoint(t_psd, record)
        ports = api.items(t_psd, "TeleportEndpoints")
        changes.append(api.Replace(t_path + ("TeleportEndpoints", there), api.dumps(port))
                       if there is not None else
                       api.Insert(t_path + ("TeleportEndpoints",), len(ports), api.dumps(port)))
    label = f"'{now.name}'" if now.name else "a settlement"
    return Edit(f"copy settlement {label} {whence}", tuple(changes), COPY_NOTE + " Copy it?")


#: Said before a settlement is copied into another save (the game never
#: loads a settlement it owns back from the servers, so the copies never meet again).
COPY_NOTE = ("This copies the settlement as it is now. From here on the two saves play it "
             "separately: requests, construction, production and timers do not carry over. "
             "Citizen requests can differ between the saves. Abandoning it in one save may make "
             "it look unclaimed to other players until the other save is saved after a change "
             "there.")
