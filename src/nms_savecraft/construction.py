"""The game's construction limit: "Cannot Build / Construction Limit Reached" once the parts of
a save's own bases come to 21,000 (from 7.16 on, without the corvette workshop's build grid). Savecraft warns before any operation would push a save to
21,000 base parts or more, and it counts everything the game counts.

How the game counts (7.14; re-checked at every game update): its placement test sums the part
counts of every base of the counted types and refuses at 21,000 or more, a number fixed in the
game's program, not in its data. A base's part count is rebuilt on load from its objects:
every object whose ``Timestamp`` is not 0, whatever it is (the base
computer, wires and free parts too). Nothing in the save keeps the total.

From 7.16 on the game keeps two sums over the same bases and refuses at either: 21,000 for every
part but the corvette workshop's build grid (``BIGGSCONNECTOR``, 169 in a draft), 25,000 for all
of them with it. Up to 7.15 there is the one sum, the grid in it. A save is counted by the game
version that wrote it; one that does not say is counted as a save of today's game.
(From the game's program, 2026-12-19; not tried in the game.)
"""
from __future__ import annotations

from nms_save_vault.core import api

from .edits import EditError, psd_path

#: The total at which the game refuses to build (the placement test's 0x5208).
LIMIT = 21_000
#: From this save version on (7.16) the build grid is left out of that sum, and this is the most
#: for every part, the grid with them.
GRID_APART_FROM = 4236
LIMIT_WITH_GRID = 25_000
GRID = "^BIGGSCONNECTOR"
#: The bases whose parts count: the player's own, a corvette (every one, claimed by a
#: corvette or not), the corvette workshop's drafts and claimed space stations. Not counted:
#: other players' bases a save keeps (External*, Friends*), settlements, generated bases.
COUNTED = frozenset({"HomePlanetBase", "FreighterBase", "PlayerSpaceBase", "PlayerShipBase",
                     "ShipBaseScratch", "UITempShipBase", "PlayerSpaceStationBase"})
#: The contexts a save may hold, each with its own bases and its own total.
CONTEXTS = ("base", "expedition")
BASES = "PersistentPlayerBases"
#: What counts, said where the user is asked.
WHAT_COUNTS = ("planet bases, the freighter, space bases, every corvette, the corvette "
               "workshop's drafts and claimed space stations")


#: The corvette workshop's drafts, its work in progress (need 50): the scratch layout's types,
#: and a corvette layout on the workshop's own slot number (the game's own rules).
DRAFTS = frozenset({"ShipBaseScratch", "UITempShipBase"})
WORKSHOP_SCRATCH = 4444444444
#: What counts, by kind, as the Saves page splits Base parts (need 50): id, words, base types.
KINDS = (("planet", "Planet bases", ("HomePlanetBase",)),
         ("space", "Space bases", ("PlayerSpaceBase",)),
         ("freighter", "The freighter", ("FreighterBase",)),
         ("corvettes", "Corvettes", ("PlayerShipBase",)),
         ("drafts", "Workshop drafts", tuple(sorted(DRAFTS))),
         ("stations", "Space stations", ("PlayerSpaceStationBase",)))
_KIND_OF = {t: kind for kind, _words, types in KINDS for t in types}
#: Said of drafts wherever they are listed.
DRAFT_NOTE = "finish or cancel them at the corvette workshop"


def _stamped(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value != 0


def grid_apart(root: object) -> bool:
    """Whether the game that wrote the save ``root`` leaves the workshop's build grid out of the
    21,000 (7.16 on). The save's ``Version`` is its save version plus 512 for each step of its
    game mode, and the save versions of 4.x to 7.x lie between 4096 and 4607."""
    version = api.get(root, "Version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 4096:
        return True
    return 4096 + version % 512 >= GRID_APART_FROM


def base_parts(base: object, apart: bool = True) -> int:
    """The parts the game counts in ``base`` toward :data:`LIMIT`: its objects with a Timestamp,
    without the workshop's build grid when it is ``apart`` (:func:`grid_apart`)."""
    return sum(1 for o in api.items(base, "Objects")
               if isinstance(o, dict) and _stamped(api.get(o, "Timestamp"))
               and not (apart and api.get(o, "ObjectID") == GRID))


#: The corvette workshop's own parts in a draft (the game's own rules, confirmed): its build grid (a
#: 13x13 of snap points from the game's default layout) and the hidden Auto-Power part. The game
#: never shows them as parts of the design; Auto-Power counts toward the 21,000 limit, the grid
#: only up to 7.15.
WORKSHOP_OWN = frozenset({GRID, "^U_PARAGON"})


def shown_parts(base: object) -> int:
    """The parts of a draft as the game shows them: all it counts less the workshop's own
    (:data:`WORKSHOP_OWN`; the game's own "is there a draft" test leaves them out)."""
    return sum(1 for o in api.items(base, "Objects")
               if isinstance(o, dict) and _stamped(api.get(o, "Timestamp"))
               and api.get(o, "ObjectID") not in WORKSHOP_OWN)


def total(psd: object, apart: bool = True) -> int:
    """The parts the game counts against its limit in one context's player state. With the
    grid ``apart`` there are two limits: the sum nearer its own is what counts, said as a
    number out of :data:`LIMIT` (the two are :data:`LIMIT_WITH_GRID` less LIMIT apart), so that
    it reaches LIMIT when the game refuses and what is left to it may still be built."""
    counted = [b for b in api.items(psd, BASES)
               if isinstance(b, dict) and api.get(b, "BaseType", "PersistentBaseTypes") in COUNTED]
    parts = sum(base_parts(b, apart) for b in counted)
    if not apart:
        return parts
    return max(parts, sum(base_parts(b, False) for b in counted) - (LIMIT_WITH_GRID - LIMIT))


def is_draft(base: object) -> bool:
    """Whether ``base`` is one of the corvette workshop's drafts (need 50)."""
    kind = api.get(base, "BaseType", "PersistentBaseTypes")
    return kind in DRAFTS or (kind == "PlayerShipBase"
                              and api.get(base, "UserData") == WORKSHOP_SCRATCH)


def split(psd: object, apart: bool = True) -> dict[str, int]:
    """One context's counted parts by kind (:data:`KINDS` ids), in that order; a kind with no
    part is left out (need 50)."""
    found: dict[str, int] = {}
    for b in api.items(psd, BASES):
        kind = _KIND_OF.get(api.get(b, "BaseType", "PersistentBaseTypes")) \
            if isinstance(b, dict) else None
        if kind is None:
            continue
        kind = "drafts" if is_draft(b) else kind
        found[kind] = found.get(kind, 0) + base_parts(b, apart)
    return {k: found[k] for k, _w, _t in KINDS if found.get(k)}


def parts_text(count: int, kinds: dict[str, int]) -> str:
    """A save's Base parts as the Saves page shows them, a draft standing out: "740 (draft
    173)" (need 50)."""
    drafts = kinds.get("drafts", 0)
    return f"{count:,} (draft {drafts:,})" if drafts else f"{count:,}"


def parts_left(count: int) -> int:
    """How many more base parts a save of ``count`` may build before the limit (none past it;
    need 49: a precise number is useful)."""
    return max(0, LIMIT - count)


def split_text(kinds: dict[str, int]) -> str:
    """Each kind on a line, "Planet bases: 400" (the Base parts cell's tooltip)."""
    return "\n".join(f"{words}: {kinds[k]:,}" + (
        f" (they count toward the limit; {DRAFT_NOTE})" if k == "drafts" else "")
        for k, words, _t in KINDS if kinds.get(k))


def _contexts(root: dict):
    for context in CONTEXTS:
        try:
            where = psd_path(root, context)
        except EditError:
            continue
        node: object = root
        for step in where:
            node = api.get(node, step)
        if isinstance(node, dict):
            yield context, node


def totals(root: dict) -> dict[str, int]:
    """Each context's total, for the contexts ``root`` holds."""
    apart = grid_apart(root)
    return {context: total(psd, apart) for context, psd in _contexts(root)}


def splits(root: dict) -> dict[str, dict[str, int]]:
    """Each context's :func:`split`, for the contexts ``root`` holds."""
    apart = grid_apart(root)
    return {context: split(psd, apart) for context, psd in _contexts(root)}


def reached(before: dict[str, int], after: dict[str, int]) -> list[tuple[str, int, int]]:
    """The contexts a change brings to the limit or past it: (context, total before, total
    after). A change that adds no parts is never one, even in a save over it already."""
    return [(context, before.get(context, 0), now) for context, now in after.items()
            if now >= LIMIT and now > before.get(context, 0)]


#: The names above a context's bases: a change of one of them replaces the bases too.
_ABOVE = frozenset({"", "BaseContext", "ExpeditionContext", "PlayerStateData"})


def touches(edit) -> bool:
    """Whether ``edit`` changes a save's bases, or what holds them (cheap: its paths)."""
    for change in edit.changes:
        steps = tuple(getattr(change, "where", ()) or ()) + (getattr(change, "name", ""),)
        if BASES in steps or all(isinstance(s, str) and s in _ABOVE for s in steps):
            return True
    return False
