"""A save's multi-tools kept as the game reads them: the others shift to fill a gap (matches the
game's own behaviour).

The game counts its multi-tools from the first entry while each one loads and holds at least one
item in its Store. The quick menu, the swap and scrap rewards, the add and the save
writer use that count, and the writer saves only the tools before it: a tool past an empty
entry, or past a tool whose Store holds nothing, is dropped when the game next saves (three
multi-tools were lost that way in testing).

So after a change, the tools the game counts come first, in their order; a filled tool it does
not count goes after them (the game drops it when it next saves: the user is asked first when
the change did that); the empty entries last. ``ActiveMultioolIndex`` follows its tool. The
tool in use is never one the game would drop: such a change is refused. No Tk here.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from nms_save_vault.core import api

from .edits import Edit, EditError, _set, find, psd_path

LIST, ACTIVE = "Multitools", "ActiveMultioolIndex"
#: The loader skips an NPC's staff.
NPC_STAFF = "STAFFNPCMULTITOOL"
#: The Voltaic Staff: the one staff whose head, core and pole each have a see-through
#: hologram part (from the game data; the Atlas Sceptre, Basilisk Crown
#: and Pillar of Titan are scenes of their own without one).
VOLTAIC = "MODELS/COMMON/WEAPONS/MULTITOOL/STAFFMULTITOOL.SCENE.MBIN"
#: Its parts as the staff builder shows an empty one, one of each set (head, core, pole): the
#: orange hologram. Never an empty list: the game then picks the parts from the seed.
HOLOGRAM = ("^STAFF_HEAD_NULL", "^STAFF_CORE_NULL", "^STAFF_POLE_NULL")
#: What Make translucent asks before it is held, with a note that it is untested in game.
TRANSLUCENT_ASK = (
    "This makes the Voltaic Staff see-through: its head, core and pole become the orange "
    "hologram the staff builder shows for an empty part, as an old glitch of the builder did. "
    "Its stats and class stay as they are.\n\n"
    "Untested in game: Savecraft follows what the game's code does with these parts, but "
    "nobody has seen the result in play yet. Undo on the Changes page takes it back before "
    "Apply All Changes.\n\nMake it translucent?")


def filled(entry: object) -> bool:
    """A multi-tool is there: the entry names a model."""
    model = api.get(entry, "Resource", "Filename")
    return isinstance(model, str) and bool(model.strip())


def counted(entry: object) -> bool:
    """The game counts it: it loads (a valid seed, a model, not an NPC's staff) and its Store
    holds an item (the index is the list's, kept below 6)."""
    seed = api.get(entry, "Seed")
    if not (isinstance(seed, list) and seed and seed[0] is True) or not filled(entry):
        return False
    if NPC_STAFF in str(api.get(entry, "Resource", "Filename")).upper():
        return False
    return bool(api.items(api.get(entry, "Store"), "Slots"))


def _name(entry: object) -> str:
    name = api.get(entry, "Name")
    return name if isinstance(name, str) and name.strip() else "a multi-tool with no name"


@dataclass(frozen=True)
class Kept:
    tools: list                     # the list as the game reads it
    active: int | None              # ActiveMultioolIndex now, None when it does not change
    dropped: tuple[str, ...]        # the tools the change leaves for the game to drop
    moved: bool = True              # the list is in another order (else only ``dropped``)
    dropped_at: tuple[int, ...] = ()    # where those are in the list the change made
    moves: dict = field(default_factory=dict)     # each tool that moved: its place, from: to


def keep_together(after: object, before: object = None) -> Kept | None:
    """How the multi-tools of the player state ``after`` (a change made) are kept together;
    None when they are already. ``before``: the player state the change was made from, to tell
    the tools this change leaves for the game to drop from ones it dropped already. Raises
    EditError when the tool in use would be one of them."""
    tools = list(api.items(after, LIST))
    if not tools:
        return None
    held_before = {_key(t) for t in api.items(before, LIST) if counted(t)} if before is not None \
        else set()
    lost = [t for t in tools if filled(t) and not counted(t)]
    dropped = tuple(_name(t) for t in lost if _key(t) in held_before)
    dropped_at = tuple(i for i, t in enumerate(tools)
                       if any(t is d for d in lost) and _key(t) in held_before)
    active = api.get(after, ACTIVE)
    in_use = tools[active] if isinstance(active, int) and not isinstance(active, bool) \
        and 0 <= active < len(tools) else None
    if in_use is not None and any(t is in_use for t in lost) and _key(in_use) in held_before:
        raise EditError(f"That leaves the multi-tool in use ({_name(in_use)}) with nothing in its "
                        f"Store, and the game drops a multi-tool with nothing in it. Keep an item "
                        f"in it, or make another multi-tool the one in use first.")
    order = [t for t in tools if counted(t)] + lost + [t for t in tools if not filled(t)]
    moved = any(a is not b for a, b in zip(order, tools))
    if not moved and not dropped:
        return None
    new_active = None
    if moved and in_use is not None:
        at = next(i for i, t in enumerate(order) if t is in_use)
        new_active = at if at != active else None
    moves = {}
    if moved:
        for to, t in enumerate(order):
            was = next(i for i, u in enumerate(tools) if u is t)
            if was != to and filled(t):
                moves[was] = to
    return Kept(order if moved else tools, new_active, dropped, moved, dropped_at, moves)


def _key(entry: object) -> tuple:
    """A multi-tool's identity across a change: its seed and model."""
    return (str(api.get(entry, "Seed")), str(api.get(entry, "Resource", "Filename")),
            str(api.get(entry, "Resource", "Seed")))


def touches(changes) -> bool:
    """Whether ``changes`` (one save's) reach a player state's multi-tools."""
    for c in changes:
        where = tuple(getattr(c, "where", ()) or ())
        if LIST in where or ACTIVE in where or getattr(c, "name", None) in (LIST, ACTIVE):
            return True
    return False


def ask(dropped: list[str]) -> str:
    """The question asked before a change that leaves tools for the game to drop."""
    which = ", ".join(dropped)
    return (f"This leaves nothing in the Store of {which}. The game drops a multi-tool with "
            f"nothing in its Store when it next saves, and every multi-tool after it. Savecraft "
            f"puts {'it' if len(dropped) == 1 else 'them'} after the others, so they stay; the "
            f"game will drop {'it' if len(dropped) == 1 else 'them'}.\n\nMake the change anyway?")


# --- a translucent Voltaic Staff ---------------------------------------------------------------

def voltaic(model: object) -> bool:
    """Whether ``model`` (a multi-tool's ``Resource.Filename``) is the Voltaic Staff's."""
    return isinstance(model, str) and model.strip().upper() == VOLTAIC


def translucent(entry: object) -> bool:
    """Whether the multi-tool ``entry`` is a Voltaic Staff of the hologram parts only."""
    groups = api.items(api.get(entry, "CustomisationData"), "DescriptorGroups")
    return voltaic(api.get(entry, "Resource", "Filename")) and \
        sorted(str(g).upper() for g in groups) == sorted(HOLOGRAM)


def make_translucent(root: dict, asset: api.Asset) -> Edit:
    """The Voltaic Staff ``asset`` made see-through (as the game's code
    does it, untested in game): its ``CustomisationData.DescriptorGroups`` become
    the three hologram parts, and nothing else changes. The game loads them as they are,
    builds the hologram from them and saves them back. For the tool in use, the save's copy of
    its look (``CharacterCustomisationData[2]``, which Make it my current multi-tool fills)
    follows while it is that tool's."""
    now = find(root, asset)
    if now.kind != "multitool" or now.index is None:
        raise EditError("Only a carried Voltaic Staff can be made translucent.")
    psd = psd_path(root, now.context)
    node = root
    for step in psd:
        node = api.get(node, step)
    tools = api.items(node, LIST)
    tool = tools[now.index] if now.index < len(tools) else None
    if not voltaic(api.get(tool, "Resource", "Filename")):
        raise EditError("Only a Voltaic Staff has see-through parts; this multi-tool is not one.")
    if translucent(tool):
        raise EditError("This Voltaic Staff is translucent already.")
    look = api.get(tool, "CustomisationData")
    if not isinstance(look, dict):
        raise EditError("Savecraft could not find this staff's parts in the save, so nothing "
                        "was changed.")
    changes = [_set(root, tuple(now.where) + ("CustomisationData",), "DescriptorGroups",
                    list(HOLOGRAM))]
    looks = api.items(node, "CharacterCustomisationData")
    if api.get(node, ACTIVE) == now.index and len(looks) > 2 \
            and api.get(looks[2], "CustomData") == look:
        changes.append(_set(root, psd + ("CharacterCustomisationData", 2, "CustomData"),
                            "DescriptorGroups", list(HOLOGRAM)))
    # an unnamed one as "multi-tool #2", which the window names as it shows it ("the
    # multi-tool #2" would read "'Gleaming Staff' #2")
    what = f"the multi-tool '{now.name}'" if now.name else f"multi-tool #{now.index + 1}"
    return Edit(f"make {what} translucent", tuple(changes), ask=TRANSLUCENT_ASK)
