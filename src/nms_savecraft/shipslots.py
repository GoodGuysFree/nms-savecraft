"""A save's ship slots and its corvettes' designs, for the Ship slots page
(docs/ship-slots-design.md §2).

A corvette's design is a ``PlayerShipBase`` record in ``PersistentPlayerBases`` whose
``UserData`` is the corvette's ship slot. Its ``Owner.TS`` is when it was made
(read only as a time, :func:`api.owner_time`); in the test saves that is the corvette's seed, or a
second after it, so a design left behind on the wrong slot can be matched to the ship it was
made for.

Problems, by code:

- P1: a corvette no design names (the game does not offer it);
- P2: a design naming an empty, missing or non-corvette slot (an orphan);
- P3: two or more designs naming one corvette;
- P4: a design made for a corvette that sits on another slot (or among the orphans).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from nms_save_vault.core import api

from . import construction, copies
from .edits import Edit, EditError, psd_path

#: What a corvette is: its ship's model.
CORVETTE_MODEL = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"
#: A design's base type.
DESIGN = "PlayerShipBase"
#: A design was made for a corvette when its time is the corvette's seed (its low 32 bits) or
#: up to this many seconds after it (TS or TS - 1). Only a hint: the game
#: links by UserData alone.
MADE_WITHIN = 1
#: When the game's temporary corvette layout was made (``emergencyshipbase.mbin``, "Temporary
#: Appearance"): the game gives it to a corvette it finds no design for, on its first spawn, and
#: the next save keeps it.
TEMPORARY_MADE = 1756123341
#: A design put aside names a slot number from here on: no ship has it, so the game ignores the
#: design and the side panel keeps it.
ASIDE_FROM = copies.ASIDE_FROM
#: The workshop's scratch layout's UserData: left alone; listed as the
#: workshop's draft, never as a design (need 50).
WORKSHOP_SCRATCH = construction.WORKSHOP_SCRATCH
#: Where the player is aboard their ship: its design and record stay.
ABOARD = frozenset({"OnFootInCorvette", "OnFootInCorvetteLanded", "InShip", "InShipLanded"})


@dataclass(frozen=True)
class Design:
    at: int                             # its place in PersistentPlayerBases
    slot: object                        # the ship slot it names (UserData), as the save has it
    parts: int
    made: int | None                    # Owner.TS, unix seconds
    made_for: int | None = None         # the slot of the corvette it was made for, when known

    @property
    def aside(self) -> bool:
        """Put aside by Savecraft (a slot number no ship has, :data:`ASIDE_FROM` on)."""
        return isinstance(self.slot, int) and ASIDE_FROM <= self.slot < WORKSHOP_SCRATCH

    @property
    def temporary(self) -> bool:
        """The game's temporary layout (or one built on it), not a design the player made."""
        return self.made == TEMPORARY_MADE


@dataclass(frozen=True)
class Draft:
    """The corvette workshop's draft, its work in progress (need 50): its parts count toward
    the limit until it is finished or cancelled there, or cleared here
    (:func:`clear_draft`)."""
    at: int                             # its place in PersistentPlayerBases
    parts: int                          # as the limit counts them
    for_slot: int | None                # the corvette being edited, when the save says
    shown: int | None = None            # as the game shows them; None: = parts
    new: bool = False                   # for a new corvette: the save's index is -1
                                        # (LIKELY)


@dataclass(frozen=True)
class Card:
    slot: int
    asset: api.Asset | None             # None: an empty slot
    corvette: bool
    designs: tuple[Design, ...] = ()    # the designs naming this slot (a corvette's only)
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Slots:
    context: str
    cards: tuple[Card, ...]
    orphans: tuple[Design, ...]
    primary: int | None
    drafts: tuple[Draft, ...] = ()

    def problems(self) -> list[tuple[str, object]]:
        """Every problem as (code, ship slot): a card's by its slot, an orphan's (P2) by the
        slot it names; a design kept aside on purpose is none."""
        out = [(code, c.slot) for c in self.cards for code in c.problems]
        return out + [("P2", d.slot) for d in self.orphans if not d.aside]


def _seed(entry: object) -> int | None:
    seed = api.get(entry, "Resource", "Seed")
    value = seed[1] if isinstance(seed, list) and len(seed) == 2 else seed
    try:
        return int(value, 16) if isinstance(value, str) else (
            value if isinstance(value, int) and not isinstance(value, bool) else None)
    except ValueError:
        return None


def _is_corvette(entry: object) -> bool:
    model = api.get(entry, "Resource", "Filename")
    return isinstance(model, str) and model.strip().upper() == CORVETTE_MODEL


def slots_of(root: dict, context: str = "base") -> Slots:
    """The ship slots of ``root``'s ``context`` with their designs and problems. A save with
    no such context reads as no slots."""
    try:
        psd = copies._node(root, psd_path(root, context))
    except EditError:
        return Slots(context, (), (), None)
    entries = api.items(psd, "ShipOwnership")
    assets = {a.index: a for a in api.assets_of(root)
              if a.context == context and a.kind in ("ship", "corvette")}
    corvettes = {i for i, e in enumerate(entries)
                 if not copies.is_empty(e) and _is_corvette(e)}
    seeds = {i: _seed(entries[i]) for i in corvettes}

    def made_for(made: int | None, slot: object) -> int | None:
        """The corvette a design made at ``made`` was made for: the one on its own slot when
        that one matches (a copied corvette keeps its seed: two can match), else the first."""
        if made is None:
            return None
        found = [i for i, s in sorted(seeds.items())
                 if s is not None and 0 <= made - (s & 0xFFFFFFFF) <= MADE_WITHIN]
        return slot if slot in found else (found[0] if found else None)

    designs: list[Design] = []
    index = api.get(psd, "CorvetteEditAssociatedShipIndex")
    editing = index if type(index) is int and index in corvettes else None
    apart = construction.grid_apart(root)
    drafts = tuple(Draft(at, construction.base_parts(b, apart), editing, construction.shown_parts(b),
                         new=type(index) is int and index == -1)
                   for at, b in enumerate(api.items(psd, "PersistentPlayerBases"))
                   if construction.is_draft(b))
    for at, b in enumerate(api.items(psd, "PersistentPlayerBases")):
        if api.get(b, "BaseType", "PersistentBaseTypes") != DESIGN:
            continue
        made, slot = api.owner_time(b), api.get(b, "UserData")
        if slot == WORKSHOP_SCRATCH:
            continue
        designs.append(Design(at, slot, len(api.items(b, "Objects")), made,
                              made_for(made, slot)))
    on = {i: [d for d in designs if d.slot == i] for i in corvettes}
    orphans = tuple(d for d in designs if not (isinstance(d.slot, int) and d.slot in corvettes))
    cards = []
    for i, entry in enumerate(entries):
        empty = copies.is_empty(entry)
        mine = tuple(on.get(i, ()))
        problems = []
        if i in corvettes:
            if not mine:
                problems.append("P1")
            if len(mine) > 1:
                problems.append("P3")
            if any(d.made_for == i and d.slot != i for d in designs):
                problems.append("P4")
        cards.append(Card(i, None if empty else assets.get(i), i in corvettes, mine,
                          tuple(problems)))
    primary = api.get(psd, "PrimaryShip")
    return Slots(context, tuple(cards), orphans,
                 primary if isinstance(primary, int) and not isinstance(primary, bool) else None,
                 drafts)


def has_problems(root: dict) -> bool:
    """Whether any game of ``root`` (its main game, its expedition) has a corvette problem
    (the "(!)" of the save lists): the Ship slots page shows and fixes each."""
    _save, contexts = api.contexts_of(root)
    return any(slots_of(root, context).problems() for context in contexts)


# --- fixes ------------------------------------------------------------------------------------

def flies(entry: object) -> bool:
    """Whether a ship slot's entry holds a ship the game loads: a model and a seed marked
    valid."""
    model = api.get(entry, "Resource", "Filename")
    seed = api.get(entry, "Resource", "Seed")
    return isinstance(model, str) and bool(model.strip()) and isinstance(seed, list) \
        and bool(seed) and seed[0] is True


def draft_slot(psd: object) -> object:
    """The ship slot the corvette workshop holds a draft for, or None. The index stays after
    the workshop is done, so it counts only while a draft is there (a leftover index without a
    draft is the normal state)."""
    if not any(construction.is_draft(b) for b in api.items(psd, "PersistentPlayerBases")):
        return None
    return api.get(psd, "CorvetteEditAssociatedShipIndex")


def others_flying(root: dict, slot: int, context: str = "base",
                  s: Slots | None = None) -> list[int]:
    """The ship slots other than ``slot`` holding a ship the game loads: one with a model and a
    valid seed, a corvette only with its design. The game keeps at least one. ``s``: the
    slots of ``root``'s ``context`` when already read."""
    s = s if s is not None else slots_of(root, context)
    entries = api.items(copies._node(root, _psd_at(root, context)), "ShipOwnership")
    return [c.slot for c in s.cards if c.asset is not None and c.slot != slot
            and (not c.corvette or c.designs) and c.slot < len(entries)
            and flies(entries[c.slot])]


def _psd_at(root: dict, context: str) -> tuple:
    return psd_path(root, context)


def refusal(root: dict, slot: int, context: str = "base") -> str | None:
    """Why the design or record of ship slot ``slot`` must not change now, or None: the workshop
    holds a draft for it, or the player is aboard it."""
    at = _psd_at(root, context)
    psd = copies._node(root, at)
    if draft_slot(psd) == slot:
        return ("This corvette is being edited at the workshop: finish or cancel that in the "
                "game first.")
    spawn = copies._node(root, at[:-1] + ("SpawnStateData",))
    if api.get(psd, "PrimaryShip") == slot and api.get(spawn, "LastKnownPlayerState") in ABOARD:
        return ("You are aboard this ship in that save: its design can't change while you are. "
                "Leave it in the game and save first.")
    return None


def _design(root: dict, at: int, context: str) -> object:
    bases = api.items(copies._node(root, _psd_at(root, context)), "PersistentPlayerBases")
    record = bases[at] if isinstance(at, int) and 0 <= at < len(bases) else None
    if api.get(record, "BaseType", "PersistentBaseTypes") != DESIGN or (
            api.get(record, "UserData") == WORKSHOP_SCRATCH):
        raise EditError("That is not a corvette's design.")
    return record


def shown_name(card: Card, name_of=None) -> str:
    """A ship as the Changes list names it: as the page shows it (``name_of``: the name the
    game gives an unnamed one), else its own name, else "the corvette / ship in slot N"
    (never "corvette 'slot 2'")."""
    if name_of is not None:
        try:
            shown = name_of(card)
        except Exception:  # noqa: BLE001 - a name is words only
            shown = ""
        if shown:
            return shown
    if card.asset is not None and card.asset.name:
        return card.asset.name
    return f"the {'corvette' if card.corvette else 'ship'} in slot {card.slot + 1}"


def _quoted(card: Card, name_of=None) -> str:
    name = shown_name(card, name_of)
    return name if name.startswith("the ") and name.endswith(f"slot {card.slot + 1}") \
        else f"'{name}'"


def link(root: dict, at: int, slot: int, context: str = "base", *, name_of=None) -> Edit:
    """The edit that makes the design at ``at`` (its place in PersistentPlayerBases) the design
    of the corvette in ship slot ``slot``; any design it had is put aside, never two on one
    slot (the first would win)."""
    record = _design(root, at, context)
    s = slots_of(root, context)
    card = s.cards[slot] if isinstance(slot, int) and 0 <= slot < len(s.cards) else None
    if card is None:
        raise EditError("That save has no such ship slot.")
    if not card.corvette:
        raise EditError("A design goes only on a corvette for now: a new corvette in an empty "
                        "slot, or turning a ship into one, comes later.")
    if api.get(record, "UserData") == slot:
        raise EditError("That design is already this corvette's.")
    why = refusal(root, slot, context)
    # nor taken from a corvette that may not change now (Put it back once took the design
    # of a corvette the player was aboard)
    held_by = api.get(record, "UserData")
    if not why and isinstance(held_by, int) and 0 <= held_by < len(s.cards) and (
            s.cards[held_by].corvette):
        why = refusal(root, held_by, context)
    if why:
        raise EditError(why)
    base_at = _psd_at(root, context) + ("PersistentPlayerBases",)
    changes = [api.Replace(base_at + (at, "UserData"), api.dumps(slot))]
    spare = copies.spare_numbers(copies._node(root, _psd_at(root, context)))
    put_aside = 0
    for d in card.designs:
        changes.append(api.Replace(base_at + (d.at, "UserData"), api.dumps(next(spare))))
        put_aside += 1
    what = f"link a {s_parts(record)}-part design to {_quoted(card, name_of)}"
    if put_aside:
        what += f" (its design kept aside)" if put_aside == 1 else " (its designs kept aside)"
    return Edit(what, tuple(changes))


def s_parts(record: object) -> int:
    return len(api.items(record, "Objects"))


def remove(root: dict, at: int, context: str = "base") -> Edit:
    """The edit that deletes the design at ``at``. A corvette's own design: refused as
    :func:`refusal` says."""
    record = _design(root, at, context)
    slot = api.get(record, "UserData")
    s = slots_of(root, context)
    if isinstance(slot, int) and 0 <= slot < len(s.cards) and s.cards[slot].corvette:
        why = refusal(root, slot, context)
        if why:
            raise EditError(why)
    path = _psd_at(root, context) + ("PersistentPlayerBases", at)
    parts = s_parts(record)
    return Edit(f"remove a {parts}-part corvette design", (api.Remove(path),),
                ask=f"Delete this {parts}-part corvette design from the save? The Vault keeps "
                    "the save as it was before.")


#: The words of the Ship slots action that takes another player's station parts out of a
#: corvette (P97, NMS-Unpack docs/corvette-griefing.md).
#: A corvette's parts, by name and count, on the clipboard (a viewer's wish, GGF 2026-12-29).
PART_LIST_ACTION = "Copy part list"
NO_DESIGN = "it has no design linked"


def part_list(root: dict, slot: int, context: str = "base", data=None,
              name: str = "") -> str:
    """The parts a corvette's design holds, one line each, most first: "4 x Alkali Hull"
    (the build grid and Auto-Power left out, as the workshop never shows them); the first line
    names the corvette and the total. Refused, saying why, when no design is linked."""
    from .inventory_edits import _label
    s = slots_of(root, context)
    card = s.cards[slot] if 0 <= slot < len(s.cards) else None
    if card is None or not card.corvette or not card.designs:
        raise EditError(f"This corvette's parts can't be listed: {NO_DESIGN}.")
    bases = api.items(copies._node(root, _psd_at(root, context)), "PersistentPlayerBases")
    counts: dict[str, int] = {}
    for d in card.designs:              # every design naming it, a copy number left off
        for oid, n in _ids(bases[d.at]).items():
            key = re.sub(r"\.\d+$", "", oid)
            counts[key] = counts.get(key, 0) + n
    total = sum(counts.values())
    lines = [f"{name or 'Corvette'}: {total} part{'s' if total != 1 else ''}"]
    for item, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"{n} x {_label(data, item, 'Product')}")
    return "\n".join(lines)


FOREIGN_ACTION = "Remove foreign parts..."
#: Why it is greyed when the corvette's design holds none.
NO_FOREIGN = "its design holds no station parts"
#: A part id's copy number, as a tool outside the game names copies ("STA_50.001"); the game's
#: own ids never hold a dot (game 7.16: none of its 2,372 base objects).
_COPY_SUFFIX = re.compile(r"\.\d+$")


def foreign_part(object_id: object) -> bool:
    """Whether ``object_id`` is a space station's exterior part (``STA_`` and a name, or a copy
    of one: ``STA_50.001``). The game builds those only on a space station's outside, never in
    a corvette (game 7.16: all 99 ``STA_`` parts; no corvette part's id starts with ``STA_``),
    so one in a corvette's design did not come from the game's own building. Only these:
    a part a corvette may hold (``SHIELDSTATION`` is one, and the game deletes it in the ship)
    is never one, whatever its size."""
    if not isinstance(object_id, str):
        return False
    bare = _COPY_SUFFIX.sub("", object_id.lstrip("^"))
    return bare.upper().startswith("STA_") and len(bare) > 4


def foreign_parts(root: dict, slot: int, context: str = "base") -> list[tuple[int, list[str]]]:
    """The station parts (:func:`foreign_part`) in the designs naming the corvette in ``slot``:
    (design's place, its foreign part ids in order), designs with none left out."""
    try:
        psd = copies._node(root, psd_path(root, context))
    except EditError:
        return []
    out = []
    for at, b in enumerate(api.items(psd, "PersistentPlayerBases")):
        if api.get(b, "BaseType", "PersistentBaseTypes") != DESIGN or \
                api.get(b, "UserData") != slot:
            continue
        ids = [api.get(o, "ObjectID") for o in api.items(b, "Objects")]
        found = [i.lstrip("^") for i in ids if foreign_part(i)]
        if found:
            out.append((at, found))
    return out


def foreign_words(ids: list[str]) -> str:
    """The parts ``ids`` in a few words: "42 parts: STA_50 (42)"."""
    counts: dict[str, int] = {}
    for i in ids:
        bare = _COPY_SUFFIX.sub("", i)
        counts[bare] = counts.get(bare, 0) + 1
    named = ", ".join(f"{k} ({n})" if n > 1 else k for k, n in list(counts.items())[:LISTED])
    more = f" and {len(counts) - LISTED} more kinds" if len(counts) > LISTED else ""
    return f"{len(ids)} part{'s' if len(ids) != 1 else ''}: {named}{more}"


#: The most kinds of part one question names before "and N more kinds".
LISTED = 4


def remove_foreign_parts(root: dict, slot: int, context: str = "base") -> Edit:
    """The edit that takes the station parts (:func:`foreign_part`) out of the designs naming
    the corvette in ``slot``; every other part stays as it is. Asked first. Refused when there
    are none."""
    found = foreign_parts(root, slot, context)
    if not found:
        raise EditError("That corvette's design holds no station parts.")
    why = refusal(root, slot, context)      # the workshop's draft of it, or the player aboard
    if why:
        raise EditError(why)
    base_at = _psd_at(root, context) + ("PersistentPlayerBases",)
    psd = copies._node(root, psd_path(root, context))
    bases = api.items(psd, "PersistentPlayerBases")
    changes, ids = [], []
    for at, gone in found:
        kept = [o for o in api.items(bases[at], "Objects")
                if not foreign_part(api.get(o, "ObjectID"))]
        changes.append(api.Replace(base_at + (at, "Objects"), api.dumps(kept)))
        ids += gone
    words = foreign_words(ids)
    return Edit(f"remove {len(ids)} station part{'s' if len(ids) != 1 else ''} from the corvette "
                f"in slot {slot + 1}", tuple(changes),
                ask=f"Remove the space-station parts from this corvette's design ({words})? "
                    "The game builds them only on a station's outside, never in a corvette, "
                    "and won't delete them in the ship. Every other part stays. "
                    "This has not been tried in the game yet. The Vault "
                    "keeps the save as it was before.")


#: An empty inventory of an empty ship slot, as the game writes it once the save is loaded
#: again (415 of 641 empty slots in the test saves).
EMPTY_INVENTORY = {"Slots": [], "ValidSlotIndices": [], "Class": {"InventoryClass": "C"},
                   "StackSizeGroup": {"InventoryStackSizeGroup": "Default"}, "BaseStatValues": [],
                   "SpecialSlots": [], "Width": 1, "Height": 1, "IsCool": False, "Name": "",
                   "Version": 1, "NumSlotsFromTech": 0}
#: An empty ship slot as the game writes it (game 7.16; not tried in the game yet): built from
#: no other slot, so a slot is freed with every slot full, a corvette's too (a slot must be
#: freed by parking its ship in storage when all slots are full).
EMPTY_SHIP = {"Name": "",
              "Resource": {"Filename": "", "Seed": [False, "0x0"],
                           "ProceduralTexture": {"Samplers": []}, "AltId": ""},
              "Inventory": EMPTY_INVENTORY, "Inventory_Cargo": EMPTY_INVENTORY,
              "Inventory_TechOnly": EMPTY_INVENTORY,
              "InventoryLayout": {"Slots": 10, "Seed": [True, "0x1"], "Level": 1},
              "Location": 0, "Position": [0.0, 0.0, 0.0, -1.0],
              "Direction": [0.0, 0.0, 0.0, -1.0], "VehicleCargo": []}
#: An empty slot's look (the game's look reset).
EMPTY_LOOK = {"SelectedPreset": "^", "CustomData": {"DescriptorGroups": [], "PaletteID": "^",
                                                    "Colours": [], "TextureOptions": [],
                                                    "BoneScales": [], "Scale": 1.0}}


def empty_entry(current: object) -> dict:
    """:data:`EMPTY_SHIP` in the save's spelling, in the shape of ``current`` (the slot's own
    entry: an older save keeps fewer fields)."""
    return copies.shaped(json.loads(api.dumps_named(EMPTY_SHIP)), current)


def empty_look(current: object) -> dict:
    """:data:`EMPTY_LOOK` in the save's spelling, in the shape of ``current``."""
    return copies.shaped(json.loads(api.dumps_named(EMPTY_LOOK)), current)


def emptied(root: dict, slot: int, context: str = "base") -> list:
    """The changes that free ship slot ``slot`` in place, as the game's own clear does:
    its entry and its look as the game writes an empty slot's, and every
    design naming the slot taken out with it when it holds a corvette (its interior: no part
    refunded); its colour flag left (every way a ship comes into a slot writes it). Nothing is
    read from another slot. The caller refuses what must be refused first."""
    s = slots_of(root, context)
    card = s.cards[slot]
    at = _psd_at(root, context)
    psd = copies._node(root, at)
    entries = api.items(psd, "ShipOwnership")
    changes = [api.Replace(at + ("ShipOwnership", slot), api.dumps(empty_entry(entries[slot])))]
    looks = api.items(psd, "CharacterCustomisationData")
    mine = copies.look_index(slot)
    if mine < len(looks):
        look = empty_look(looks[mine])
        if looks[mine] != look:
            changes.append(api.Replace(at + ("CharacterCustomisationData", mine), api.dumps(look)))
    # its designs, the last first: each removal moves the later ones up
    for d in sorted(card.designs, key=lambda d: -d.at):
        changes.append(api.Remove(at + ("PersistentPlayerBases", d.at)))
    return changes


def delete(root: dict, slot: int, context: str = "base", *, name_of=None) -> Edit:
    """The edit that deletes the ship or corvette in ship slot ``slot``:
    the slot freed as the game frees one (:func:`emptied`), with every slot full
    too, a corvette's included. Refused for the ship in use,
    the only ship of the save, one being edited at the workshop and one holding an egg (taken
    out first: its record would be left behind). Asked every time."""
    s = slots_of(root, context)
    card = s.cards[slot] if isinstance(slot, int) and not isinstance(slot, bool) \
        and 0 <= slot < len(s.cards) else None
    if card is None:
        raise EditError("That save has no such ship slot.")
    if card.asset is None:
        raise EditError("That slot is empty: there is nothing to delete.")
    at = _psd_at(root, context)
    psd = copies._node(root, at)
    if api.get(psd, "PrimaryShip") == slot:
        raise EditError("This is the ship you fly in that save: make another one current "
                        "first, then delete it.")
    if not others_flying(root, slot, context, s):
        raise EditError("This is the only ship in that save: the game keeps at least one.")
    why = refusal(root, slot, context)
    if why:
        raise EditError(why)
    if copies.eggs_held(root, card.asset):
        raise EditError("This ship holds an egg's item: take the egg out first (Egg out, on "
                        "the Assets page), or its egg's record is left behind.")
    changes = emptied(root, slot, context)
    name = _quoted(card, name_of)
    kind = "corvette" if card.corvette else "ship"
    ask = (f"Delete the {kind} {name} from this save? Everything in its inventories goes with "
           f"it{', and its interior too' if card.corvette else ''}. The Vault keeps the save as "
           f"it was before, and Undo puts it back.")
    return Edit(f"delete the {kind} {name}", tuple(changes), ask)


def _aboard(root: dict, slots: tuple, context: str) -> bool:
    at = _psd_at(root, context)
    psd = copies._node(root, at)
    spawn = copies._node(root, at[:-1] + ("SpawnStateData",))
    return (api.get(psd, "PrimaryShip") in slots
            and api.get(spawn, "LastKnownPlayerState") in ABOARD)


def move(root: dict, a: int, b: int, context: str = "base", *, name_of=None) -> Edit:
    """The edit that moves the ship in slot ``a`` to slot ``b``, swapping it with the ship
    there. All six things that name a ship slot follow: the entry, its
    colour flag, its look, a corvette's design, PrimaryShip and the workshop draft's index. A
    design on neither ship (an orphan on an empty slot or a non-corvette) is kept aside, so no
    ship adopts it. Refused while the player is aboard either ship."""
    s = slots_of(root, context)
    n = len(s.cards)
    if not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < n for x in (a, b)):
        raise EditError("That save has no such ship slot.")
    if a == b:
        raise EditError("The ship is already in that slot.")
    if s.cards[a].asset is None:
        raise EditError("That slot is empty: there is no ship to move.")
    if _aboard(root, (a, b), context):
        raise EditError("You are aboard one of these ships in that save: they can't move while "
                        "you are. Leave it in the game and save first.")
    at = _psd_at(root, context)
    psd = copies._node(root, at)
    entries = api.items(psd, "ShipOwnership")
    changes = [api.Replace(at + ("ShipOwnership", a), api.dumps(entries[b])),
               api.Replace(at + ("ShipOwnership", b), api.dumps(entries[a]))]
    flags = api.items(psd, "ShipUsesLegacyColours")
    if a < len(flags) and b < len(flags) and flags[a] != flags[b]:
        changes += [api.Replace(at + ("ShipUsesLegacyColours", a), api.dumps(flags[b])),
                    api.Replace(at + ("ShipUsesLegacyColours", b), api.dumps(flags[a]))]
    looks = api.items(psd, "CharacterCustomisationData")
    la, lb = copies.look_index(a), copies.look_index(b)
    if la < len(looks) and lb < len(looks):
        changes += [api.Replace(at + ("CharacterCustomisationData", la), api.dumps(looks[lb])),
                    api.Replace(at + ("CharacterCustomisationData", lb), api.dumps(looks[la]))]
    swap = {a: b, b: a}
    spare = copies.spare_numbers(psd)
    for card in (s.cards[a], s.cards[b]):
        for d in card.designs:
            changes.append(api.Replace(at + ("PersistentPlayerBases", d.at, "UserData"),
                                       api.dumps(swap[card.slot])))
    for d in s.orphans:
        if d.slot in (a, b):
            changes.append(api.Replace(at + ("PersistentPlayerBases", d.at, "UserData"),
                                       api.dumps(next(spare))))
    for name in ("PrimaryShip", "CorvetteEditAssociatedShipIndex"):
        value = api.get(psd, name)
        if value in swap and not isinstance(value, bool):
            changes.append(api.Replace(at + (name,), api.dumps(swap[value])))
    name = _quoted(s.cards[a], name_of)
    what = (f"move {name} to slot {b + 1}" if s.cards[b].asset is None else
            f"swap {name} (slot {a + 1}) with {_quoted(s.cards[b], name_of)} (slot {b + 1})")
    return Edit(what, tuple(changes))


# --- the workshop's draft ------------------------------------------------------------------

#: The draft the workshop's own clear removes (the base of type 14).
WORKSHOP_DRAFT = "UITempShipBase"
#: Where the game puts a cleared draft's parts back: the Corvette Workshop Cache.
CACHE = "CorvetteStorageInventory"
CACHE_NAME = "Corvette Workshop Cache"
CACHE_WORDS = f"the {CACHE_NAME}"
#: The draft's own fields in the player state, and the values the game's clear leaves
#: ("Start fresh design" sets the index to -1, the name to "" and the seed to 0).
DRAFT_INDEX, DRAFT_NAME, DRAFT_SEED = ("CorvetteEditAssociatedShipIndex", "CorvetteEditShipName",
                                       "CorvetteDraftShipSeed")


def _ids(base: object) -> dict[str, int]:
    """The parts of ``base`` the player placed, by id without its ``^``, in their order: every
    object but the workshop's own build grid and Auto-Power part (construction.WORKSHOP_OWN)."""
    out: dict[str, int] = {}
    for o in api.items(base, "Objects"):
        oid = api.get(o, "ObjectID") if isinstance(o, dict) else None
        if isinstance(oid, str) and oid not in construction.WORKSHOP_OWN and oid.lstrip("^"):
            out[oid.lstrip("^")] = out.get(oid.lstrip("^"), 0) + 1
    return out


def _zero_seed(value: object) -> object:
    """The draft seed's 0 in the form the save keeps it (the clear sets it to the
    default {0}); None for a form Savecraft does not know (left as it is)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return 0
    if isinstance(value, str):
        return "0x0"
    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], bool) \
            and isinstance(value[1], str):
        return [False, "0x0"]
    return None


def _named_parts(refund: dict[str, int], data) -> str:
    """"3 Alkali Hull, Landing Gear and 2 more"."""
    from .inventory_edits import _label
    names = [(f"{n} " if n > 1 else "") + _label(data, item, "Product")
             for item, n in refund.items()]
    shown = ", ".join(names[:3])
    return shown + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def clear_draft(root: dict, context: str = "base", data=None) -> Edit:
    """The edit that clears the corvette workshop's draft as the game's "Start fresh design"
    does (the draft's parts go back into the Corvette Workshop Cache, then the draft is
    removed): the parts the
    player placed in it go back into the cache (a new corvette's draft: all of them; a draft of
    a corvette: those beyond its design, LIKELY), stacked onto that part's stacks there first;
    then the draft's base is removed and the workshop's index, name and seed are reset (-1,
    "", 0). Refused, saying why, when a part cannot be put back (not a corvette part the game
    data knows, or the cache has no room): nothing is lost. Asked first."""
    from . import inventory_edits as ie
    at = psd_path(root, context)
    psd = copies._node(root, at)
    bases = api.items(psd, "PersistentPlayerBases")
    drafts = [n for n, b in enumerate(bases)
              if api.get(b, "BaseType", "PersistentBaseTypes") == WORKSHOP_DRAFT]
    if not drafts:
        if any(construction.is_draft(b) for b in bases):
            raise EditError("This draft is not of the kind the workshop keeps now: finish or "
                            "cancel it at the corvette workshop.")
        raise EditError("This save has no workshop draft.")
    if len(drafts) > 1:
        raise EditError(f"This save holds {len(drafts)} workshop drafts, where the game keeps "
                        f"one: finish or cancel them at the corvette workshop.")
    draft = bases[drafts[0]]
    placed = _ids(draft)
    index = api.get(psd, DRAFT_INDEX)
    design: dict[str, int] = {}
    if type(index) is int and index >= 0:
        # a draft of a corvette: the parts beyond its design go back (LIKELY:
        # the game's per-part tally of the draft against the design)
        s = slots_of(root, context)
        card = s.cards[index] if index < len(s.cards) else None
        if card is not None and card.corvette and card.designs:
            design = _ids(bases[card.designs[0].at])
    refund = {item: n - design.get(item, 0) for item, n in placed.items()
              if n > design.get(item, 0)}
    changes: list = []
    if refund:
        cache = next((inv for inv in api.inventories_of(root)
                      if inv.context == context and inv.field == CACHE), None)
        if cache is None:
            raise EditError(f"This save has no {CACHE_NAME}, so the draft's parts have "
                            f"nowhere to go back to: finish or cancel it at the corvette "
                            f"workshop.")
        if data is None:
            raise EditError("Savecraft needs its game data to put the draft's parts back in "
                            f"{CACHE_WORDS}.")
        slots = copies._node(root, tuple(cache.where) + ("Slots",))
        if not isinstance(slots, list):
            raise EditError(f"Savecraft could not find the {CACHE_NAME} where it "
                            "expected it in the save, so nothing was changed.")
        slots = json.loads(json.dumps(slots))
        free = ie.free_slots(cache)
        added: list = []
        for item, n in refund.items():
            why = ie.add_refused(cache, item, "Product", data)
            if why:
                raise EditError(f"{ie._label(data, item, 'Product')} can't go back into "
                                f"{CACHE_WORDS}: {why} Finish or cancel the draft at the "
                                f"corvette workshop.")
            most = ie.known_max(root, cache, item, "Product", data)
            if most is None:
                raise EditError(f"The game data does not say how many "
                                f"{ie._label(data, item, 'Product')} fit in a stack in "
                                f"{CACHE_WORDS}.")
            left = n
            for s in cache.slots:       # onto its stacks there first, as far as each holds
                if left and s.item == item and s.kind == "Product" \
                        and isinstance(s.amount, int) and s.amount < most:
                    more = min(left, most - s.amount)
                    slots[s.number][copies._key("Amount")] = s.amount + more
                    left -= more
            while left:
                if not free:
                    raise EditError(f"The {CACHE_NAME} has no room "
                                    f"for the draft's parts: make room there (Inventories "
                                    f"page), then clear the draft.")
                x, y = free.pop(0)
                put = min(left, most)
                added.append(json.loads(api.dumps_named({
                    "Type": {"InventoryType": "Product"}, "Id": "^" + item, "Amount": put,
                    "MaxAmount": most, "DamageFactor": 0.0, "FullyInstalled": True,
                    "AddedAutomatically": False, "Index": {"X": x, "Y": y}})))
                left -= put
        # as the save keeps its product stacks (a field a newer game adds to stacks was once
        # missing on the ones put back)
        from .itemclip import shaped_stacks
        added = shaped_stacks(root, added, "Product")
        # the slots list set whole: the core puts no two new elements at one point of a list
        # in one change (as a paste of several stacks does)
        changes.append(api.Replace(tuple(cache.where) + ("Slots",),
                                   api.dumps(slots + added)))
    changes.append(api.Remove(at + ("PersistentPlayerBases", drafts[0])))
    for name, value in ((DRAFT_INDEX, -1), (DRAFT_NAME, ""),
                        (DRAFT_SEED, _zero_seed(api.get(psd, DRAFT_SEED)))):
        now = api.get(psd, name)
        if now is None or value is None or now == value or isinstance(now, bool):
            continue
        changes.append(api.Replace(at + (name,), api.dumps(value)))
    count = sum(refund.values())
    shown = construction.shown_parts(draft)
    if count:
        # which parts the game itself refunds is not known (a flag not mapped): every part
        # placed goes back, said so
        back = (f"Its {count} part{'' if count == 1 else 's'} ({_named_parts(refund, data)}) go "
                f"back into {CACHE_WORDS}" + (", those beyond the corvette's design"
                                              if design else "") + ", as the game's Start fresh "
                f"design does; then the draft is removed. Which parts the game itself puts "
                f"back is not known, so Savecraft puts back every part you placed"
                + (" beyond the design." if design else "."))
    else:
        back = ("It holds no part beyond " + ("the corvette's design" if design
                                               else "the workshop's own build grid")
                + ", so nothing goes back into the cache; the draft is removed.")
    # the parts the limit counts, said as the side panel says them (draft_words), never a second
    # "Its N parts" beside the parts that go back (two counts read as a mistake)
    counted = construction.base_parts(draft, construction.grid_apart(root))
    limit = (f"{counted:,} with the workshop's own hidden parts" if counted != shown
             else f"{counted:,} part{'' if counted == 1 else 's'}")
    ask = (f"Clear the corvette workshop's draft?\n\n{back} It stops counting toward the base "
           f"part limit ({limit}). Undo takes it back.")
    what = f"clear the corvette workshop's draft ({shown:,} parts)" + (
        f", {count} back into {CACHE_WORDS}" if count else "")
    return Edit(what, tuple(changes), ask)


def _free_seed(entries: list, now: int) -> int:
    """Now, +1 while another ship has it (corvette seeds are creation
    times)."""
    used = set()
    for e in entries:
        seed = _seed(e)
        if seed is not None:
            used.add(seed)
    while now in used:
        now += 1
    return now


def new_corvette(root: dict, at: int, slot: int, template: dict, context: str = "base",
                 now: int | None = None) -> Edit:
    """The edit that makes a new corvette in the empty ship slot ``slot`` with the design at
    ``at`` (its place in PersistentPlayerBases): the game's own corvette record (``template``:
    the game data's ``rules.corvette_template``) with a seed of now, an
    empty name, the legacy colour flag false and the empty customisation entry; the design
    linked to it, any other on that slot kept aside. Fields this save's ships leave out are left
    out; a save whose ships keep fields the template lacks is refused."""
    import time as _time
    ship = (template.get("ShipOwnership") or {}).get("save") if isinstance(template, dict) else None
    look = (template.get("CharacterCustomisationData") or {}).get("save") \
        if isinstance(template, dict) else None
    if not isinstance(ship, dict) or not isinstance(look, dict):
        raise EditError("The game data this Savecraft carries has no corvette template, so a "
                        "new corvette cannot be made. A newer Savecraft carries one.")
    record = _design(root, at, context)
    s = slots_of(root, context)
    card = s.cards[slot] if isinstance(slot, int) and 0 <= slot < len(s.cards) else None
    if card is None:
        raise EditError("That save has no such ship slot.")
    if card.asset is not None:
        raise EditError("That slot holds a ship: a new corvette goes into an empty slot.")
    psd_at = _psd_at(root, context)
    psd = copies._node(root, psd_at)
    entries = api.items(psd, "ShipOwnership")
    named = json.loads(api.dumps_named(ship))
    held = next((e for e in entries if isinstance(e, dict) and not copies.is_empty(e)), None)
    if held is None:
        held = entries[slot] if isinstance(entries[slot], dict) else {}
    keys = set(held)
    if keys - set(named):
        raise EditError("This save's ships keep fields the game data's corvette template does "
                        "not have; it was made by another game version.")
    entry = {k: v for k, v in named.items() if k in keys}
    seed = _free_seed(entries, int(now if now is not None else _time.time()))
    entry[copies._key("Resource")][copies._key("Seed")] = [True, f"0x{seed:X}"]
    entry[copies._key("Name")] = ""
    changes = [api.Replace(psd_at + ("ShipOwnership", slot), json.dumps(entry).encode("utf-8"))]
    flags = api.items(psd, "ShipUsesLegacyColours")
    if slot < len(flags) and flags[slot] is not False:
        changes.append(api.Replace(psd_at + ("ShipUsesLegacyColours", slot), api.dumps(False)))
    looks = api.items(psd, "CharacterCustomisationData")
    place = copies.look_index(slot)
    if place < len(looks):
        changes.append(api.Replace(psd_at + ("CharacterCustomisationData", place),
                                   api.dumps_named(look)))
    base_at = psd_at + ("PersistentPlayerBases",)
    changes.append(api.Replace(base_at + (at, "UserData"), api.dumps(slot)))
    spare = copies.spare_numbers(psd)
    for d in s.orphans:
        if d.slot == slot and d.at != at:
            changes.append(api.Replace(base_at + (d.at, "UserData"), api.dumps(next(spare))))
    return Edit(f"make a new corvette in slot {slot + 1} with a {s_parts(record)}-part design",
                tuple(changes))
