"""What fills a save, and what can go (the Optimize page). No Tk here.

- **Size:** a save's data split into blocks (your bases, other players' bases the game keeps,
  missions, planet stats, terrain edits, the ended expedition, discoveries, everything else),
  each measured as the written size of its part of the save. The blocks add up to the whole.
- **Base parts:** the parts the game counts against its construction limit
  (:mod:`construction`), and the claimed space stations among them. In the game, Manage Station
  > Delete Base frees all of a station's parts and the station stays claimed for the alliance
  (tested in game); Savecraft only lists the stations, it never removes one.
- **Duplicate base parts:** a part sitting exactly on another copy of itself (the same part,
  position and orientation) in one of your bases. Removing the later copies leaves the base
  looking the same.
- **An ended expedition:** the expedition part (``ExpeditionContext``) of a main save that
  played one, kept by the game after the expedition ended. Removed whole only when the game
  loads the main game, the expedition is over and its end rewards are collected; the
  expedition's definition and progress (``CommonStateData``) stay. Account expedition rewards
  are kept; anything left inside the expedition is lost.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from nms_save_vault.core import api

from . import construction
from .edits import Edit, EditError, psd_path

#: A megabyte as the page says sizes.
MB = 1_000_000

#: The block groups, in the order the bar shows them.
MAIN, EXPEDITION, DISCOVERIES, REST = "main", "expedition", "discoveries", "rest"
GROUP_WORDS = {MAIN: "Main game", EXPEDITION: "Expedition part", DISCOVERIES: "Discoveries",
               REST: "Everything else"}
#: The fields of a context's player state measured on their own: (key, words).
_FIELDS = (("missions", "Missions", "MissionProgress"),
           ("stats", "Planet stats", "Stats"),
           ("terrain", "Terrain edits", "TerrainEditData"))
#: The bases a duplicate part is looked for in: your own, never a corvette or a draft (a
#: corvette's layout is checked by the corvette workshop).
DUPLICATE_BASES = frozenset({"HomePlanetBase", "FreighterBase", "PlayerSpaceBase",
                             "PlayerSpaceStationBase"})
#: Parts the game places itself (snap points), never taken for duplicates.
HIDDEN_PARTS = frozenset({construction.GRID, "^STACONNECT"})
STATION = "PlayerSpaceStationBase"
#: What the page says of claimed stations (tested in game).
STATION_HINT = ("In the game, Manage Station > Delete Base frees all of a station's parts; the "
                "station stays claimed for your alliance.")
#: The question asked before an expedition part is removed.
FINISHED_QUESTION = "Have you finished copying everything you wanted out of this expedition?"


def size_of(value: object) -> int:
    """The written size of ``value`` in bytes: compact JSON, as a save keeps it."""
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False)
               .encode("utf-8", "surrogatepass"))


@dataclass(frozen=True)
class Block:
    key: str
    words: str
    size: int
    group: str


def _context_node(root: dict, context: str) -> tuple[object, object] | None:
    """(the context's whole node, its player state) in ``root``; None when it has none."""
    try:
        where = psd_path(root, context)
    except EditError:
        return None
    psd = api.get(root, *where)
    whole = psd if len(where) == 1 else api.get(root, where[0])
    return whole, psd


def _context_blocks(root: dict, context: str, group: str, prefix: str) -> list[Block]:
    found = _context_node(root, context)
    if found is None:
        return []
    whole, psd = found
    own, others = 0, 0
    for b in api.items(psd, construction.BASES):
        if api.get(b, "BaseType", "PersistentBaseTypes") in construction.COUNTED:
            own += size_of(b)
        else:
            others += size_of(b)
    blocks = [Block(f"{group}.own_bases", prefix + "your bases", own, group),
              Block(f"{group}.others_bases", prefix + "other players' bases", others, group)]
    if group == MAIN:
        for key, words, name in _FIELDS:
            value = api.get(psd, name)
            blocks.append(Block(f"{group}.{key}", words, size_of(value) if value is not None
                                else 0, group))
    rest = size_of(whole) - sum(b.size for b in blocks)
    words = "Other main game data" if group == MAIN else prefix + "the rest"
    blocks.append(Block(f"{group}.rest", words, max(0, rest), group))
    return blocks


def sizes(root: dict) -> tuple[int, list[Block]]:
    """(the save's whole size, its blocks in bar order); blocks of size 0 left out. The
    blocks add up to the whole."""
    total = size_of(root)
    blocks = _context_blocks(root, "base", MAIN, "")
    blocks[0:2] = [Block(b.key, b.words[:1].upper() + b.words[1:], b.size, b.group)
                   for b in blocks[0:2]]
    if isinstance(api.get(root, "ExpeditionContext"), dict) and \
            isinstance(api.get(root, "BaseContext"), dict):
        blocks += _context_blocks(root, "expedition", EXPEDITION, "Expedition: ")
    discoveries = api.get(root, "DiscoveryManagerData")
    if discoveries is not None:
        blocks.append(Block(f"{DISCOVERIES}.all", "Discoveries", size_of(discoveries),
                            DISCOVERIES))
    blocks.append(Block(f"{REST}.all", "Everything else (shared by the whole save)",
                        max(0, total - sum(b.size for b in blocks)), REST))
    return total, [b for b in blocks if b.size > 0]


def group_sizes(blocks: list[Block]) -> dict[str, int]:
    """Each group's size, in bar order (groups with nothing left out)."""
    out: dict[str, int] = {}
    for b in blocks:
        out[b.group] = out.get(b.group, 0) + b.size
    return out


def mb(size: int) -> str:
    """``size`` in MB as the page says it: "19.0 MB" ("0.05 MB" for a small one)."""
    value = size / MB
    if 0 < value < 0.01:
        return "under 0.01 MB"
    return f"{value:.1f} MB" if value >= 0.1 or value == 0 else f"{value:.2f} MB"


# --- base parts -----------------------------------------------------------------------------

def loaded(root: dict) -> str:
    """The context the game loads: "expedition" while one is played, else "base"."""
    if api.get(root, "ActiveContext") == "Season" and _context_node(root, "expedition"):
        return "expedition"
    return "base" if _context_node(root, "base") else "expedition"


@dataclass(frozen=True)
class Station:
    name: str
    parts: int


def stations(root: dict, context: str) -> list[Station]:
    """The claimed space stations of ``context`` with the parts each counts, most first."""
    found = _context_node(root, context)
    if found is None:
        return []
    apart = construction.grid_apart(root)
    out = [Station(str(api.get(b, "Name") or "") or "Unnamed station",
                   construction.base_parts(b, apart))
           for b in api.items(found[1], construction.BASES)
           if api.get(b, "BaseType", "PersistentBaseTypes") == STATION]
    return sorted(out, key=lambda s: (-s.parts, s.name.casefold()))


# --- duplicate base parts -------------------------------------------------------------------

@dataclass(frozen=True)
class Duplicates:
    """The later copies of parts sitting exactly on another, in one base."""
    at: int                             # the base's place in PersistentPlayerBases
    name: str
    objects: tuple[int, ...]            # the places of the copies in its Objects


def _part_key(o: dict) -> str | None:
    ident = api.get(o, "ObjectID")
    if not isinstance(ident, str) or ident in HIDDEN_PARTS:
        return None
    where = [api.get(o, name) for name in ("Position", "Up", "At")]
    if any(not isinstance(v, list) for v in where):
        return None
    return json.dumps([ident, *where])


def duplicates(root: dict, context: str) -> list[Duplicates]:
    """Every base of ``context`` holding a part twice or more in the same place and
    orientation, with its later copies (the first one stays)."""
    found = _context_node(root, context)
    if found is None:
        return []
    out = []
    for at, b in enumerate(api.items(found[1], construction.BASES)):
        if api.get(b, "BaseType", "PersistentBaseTypes") not in DUPLICATE_BASES:
            continue
        seen: set[str] = set()
        copies = []
        for n, o in enumerate(api.items(b, "Objects")):
            key = _part_key(o) if isinstance(o, dict) else None
            if key is None:
                continue
            if key in seen:
                copies.append(n)
            seen.add(key)
        if copies:
            out.append(Duplicates(at, str(api.get(b, "Name") or "") or "Unnamed base",
                                  tuple(copies)))
    return out


def remove_duplicates(root: dict, context: str) -> Edit:
    """The edit removing every later copy :func:`duplicates` finds in ``context``."""
    found = duplicates(root, context)
    if not found:
        raise EditError("This save has no duplicate base parts.")
    at = psd_path(root, context) + (construction.BASES,)
    changes = tuple(api.Remove(at + (d.at, "Objects", n)) for d in found for n in d.objects)
    count = len(changes)
    names = ", ".join(f"'{d.name}'" for d in found[:3]) + (" and more" if len(found) > 3 else "")
    return Edit(f"remove {count:,} duplicate base part{'s' if count != 1 else ''} (in {names})",
                changes)


# --- an ended expedition --------------------------------------------------------------------

@dataclass(frozen=True)
class Expedition:
    """The expedition part of a save, and whether Savecraft may remove it."""
    size: int
    season: int | None
    why: str                            # why it may not be removed; "" when it may
    assets: dict = field(default_factory=dict)      # words -> count, its major assets
    unclaimed: int = 0                  # completed milestones whose reward was never claimed

    @property
    def removable(self) -> bool:
        return not self.why


#: The kinds of assets listed before a removal, as said: (asset kind, one, many).
_ASSET_WORDS = (("ship", "ship", "ships"), ("corvette", "corvette", "corvettes"),
                ("multitool", "multi-tool", "multi-tools"),
                ("companion", "companion", "companions"), ("egg", "egg", "eggs"),
                ("frigate", "frigate", "frigates"), ("freighter", "freighter", "freighters"),
                ("exocraft", "exocraft", "exocraft"))


def _state_word(value: object) -> str | None:
    """An enum field as the save keeps it ({"...": "Redeemed"} or "Redeemed")."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and len(value) == 1:
        inner = next(iter(value.values()))
        return inner if isinstance(inner, str) else None
    return None


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _unclaimed(season: object, state: object) -> int:
    """Completed milestones whose reward bit is not set: their rewards that are not cosmetic
    go with the expedition."""
    values = api.get(state, "MilestoneValues")
    collected = api.get(state, "RewardCollected")
    if not isinstance(values, list) or not isinstance(collected, list):
        return 0
    n, at = 0, 0
    for stage_i, stage in enumerate(api.items(season, "Stages")):
        for m_i, milestone in enumerate(api.items(stage, "Milestones")):
            amount = api.get(milestone, "Amount")
            value = values[at] if at < len(values) else None
            at += 1
            if not isinstance(amount, (int, float)) or not isinstance(value, (int, float)) \
                    or amount <= 0 or value < amount:
                continue
            bits = collected[stage_i] if stage_i < len(collected) else 0
            if not isinstance(bits, int) or not bits >> m_i & 1:
                n += 1
    return n


def _major_assets(root: dict, psd: object) -> dict[str, int]:
    counts: dict[str, int] = {}
    for a in api.assets_of(root):
        if a.context == "expedition":
            counts[a.kind] = counts.get(a.kind, 0) + 1
    out = {}
    for kind, one, many in _ASSET_WORDS:
        if counts.get(kind):
            out[one if counts[kind] == 1 else many] = counts[kind]
    bases = sum(1 for b in api.items(psd, construction.BASES)
                if api.get(b, "BaseType", "PersistentBaseTypes") == "HomePlanetBase")
    if bases:
        out["base" if bases == 1 else "bases"] = bases
    stored = 0
    for inv in api.inventories_of(root):
        if inv.context == "expedition" and inv.owner == "storage":
            stored += sum(1 for s in inv.slots if _filled(s))
    if stored:
        out["stack in storage" if stored == 1 else "stacks in storage"] = stored
    return out


def _filled(slot: object) -> bool:
    amount = getattr(slot, "amount", None)
    if amount is None and isinstance(slot, dict):
        amount = api.get(slot, "Amount")
    return not isinstance(amount, (int, float)) or amount > 0


def expedition(root: dict, now: float | None = None) -> Expedition | None:
    """The expedition part of a main save, None when it has none (a save that never played
    one, or an expedition of its own, a save with no main game)."""
    whole = api.get(root, "ExpeditionContext")
    if not isinstance(whole, dict) or not isinstance(api.get(root, "BaseContext"), dict):
        return None
    psd = api.get(whole, "PlayerStateData")
    now = time.time() if now is None else now
    season = api.get(root, "CommonStateData", "SeasonData")
    state = api.get(root, "CommonStateData", "SeasonState")
    number = _number(api.get(season, "SeasonId")) if isinstance(season, dict) else None
    why = _why_kept(root, season, state, now)
    return Expedition(size_of(whole), number, why,
                      _major_assets(root, psd) if isinstance(psd, dict) else {},
                      _unclaimed(season, state) if isinstance(season, dict) else 0)


def _why_kept(root: dict, season: object, state: object, now: float) -> str:
    """Why the expedition part may not be removed ("" when it may)."""
    if api.get(root, "ActiveContext") != "Main":
        return ("The game loads this expedition now. Finish it in the game and return to the "
                "main game first.")
    if not isinstance(season, dict) or not isinstance(state, dict):
        return "Savecraft cannot tell from this save whether the expedition has ended."
    converted = api.get(season, "HasBeenConverted") is True
    ends = _number(api.get(season, "EndTimeUTC"))
    if not converted and (ends is None or ends > now):
        when = time.strftime("%Y-%m-%d", time.localtime(ends)) if ends else ""
        return "This expedition has not ended yet" + (f" (it ends {when})." if when else ".")
    redeemed = _state_word(api.get(state, "EndRewardsRedemptionState"))
    if redeemed is None:
        return "Savecraft cannot tell from this save whether the end rewards were collected."
    if redeemed == "Available":
        return ("Its end rewards are still waiting. Collect them in the game first (Collect "
                "Rewards, in the main game's expedition menu).")
    return ""


def remove_expedition(root: dict, now: float | None = None) -> Edit:
    """The edit removing the ended expedition part whole; refused, with why, when
    :func:`expedition` says it may not go."""
    found = expedition(root, now)
    if found is None:
        raise EditError("This save has no expedition part to remove.")
    if found.why:
        raise EditError(found.why)
    season = f" (expedition {found.season})" if found.season is not None else ""
    return Edit(f"remove the ended expedition part{season}, {mb(found.size)}",
                (api.Remove(("ExpeditionContext",)),))


def assets_words(assets: dict[str, int]) -> str:
    """"2 ships, 3 multi-tools, 1 frigate" ("" for none)."""
    return ", ".join(f"{n:,} {words}" for words, n in assets.items())


# --- workshop drafts and designs no ship uses -----------------------------------------------

def workshop(root: dict, context: str) -> tuple[int, int]:
    """(the corvette workshop drafts, the corvette designs no ship uses) of ``context``."""
    from . import shipslots
    slots = shipslots.slots_of(root, context)
    return len(slots.drafts), len(slots.orphans)
