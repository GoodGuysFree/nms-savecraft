"""A save's companions and eggs, for the Companions & Eggs page (from the
game's own rules, game 7.16).

Per game: 30 companion slots (``Pets``, ``PetAccessoryCustomisation`` beside them, and
``UnlockedPetSlots``; older saves 18), 18 egg records (``Eggs``) and the battle team
(``PetBattleTeam.TeamMembers[3].PetIndex``, -1 = none), the only field that names a companion
slot. The game never shifts either list: a companion keeps its slot, and gaps are normal. A
slot is locked when its flag is false and it is not one of the first two (the game opens those
at every load); a companion in a locked slot still loads. An egg record is the creature it
hatches; its item ``^EGG<n>`` in an inventory points at ``Eggs[n-1]``. It hatches 86,400
seconds after its ``BirthTime``, when a free unlocked companion slot is there. No Tk here.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

from nms_save_vault.core import api

from . import copies
from .edits import Edit, EditError, psd_path

PETS, ACCESSORIES, UNLOCKED, EGGS = "Pets", "PetAccessoryCustomisation", "UnlockedPetSlots", "Eggs"
#: The first slots the game opens at every load (gccreatureglobals PetSlotsUnlockedByDefault).
ALWAYS_OPEN = 2
#: How long an egg takes to hatch (PetIncubationTime), seconds.
INCUBATION = 86_400


@dataclass(frozen=True)
class Slot:
    index: int
    filled: bool
    locked: bool                # not unlocked (the game sells it); a companion may sit in one
    team: int | None            # its place in the battle team (0-2), None when not in it
    name: str                   # CustomName ("" when none)
    creature: str               # CreatureID, without its "^"


@dataclass(frozen=True)
class Egg:
    index: int                  # Eggs[index]: its item is ^EGG<index + 1>
    filled: bool
    name: str
    creature: str
    born: int | None            # BirthTime, unix seconds

    def ready_in(self, now: float) -> int | None:
        """Seconds until it can hatch (0: it can now); None when it has no time laid (the
        game never hatches it). A time laid after now hatches at once: the game compares
        unsigned."""
        if not self.born:
            return None
        if self.born > now:
            return 0
        return max(0, int(self.born + INCUBATION - now))


def _psd(root: dict, context: str) -> tuple[tuple, object]:
    at = psd_path(root, context)
    return at, copies._node(root, at)


def _creature(entry: object) -> str:
    creature = api.get(entry, "CreatureID")
    return creature.strip().lstrip("^") if isinstance(creature, str) else ""


def _name(entry: object) -> str:
    name = api.get(entry, "CustomName")
    return name if isinstance(name, str) else ""


def team_of(psd: object) -> list[int]:
    """The battle team's companion slots, -1 for an empty place ([] for an older save)."""
    out = []
    for member in api.items(api.get(psd, "PetBattleTeam"), "TeamMembers"):
        n = api.get(member, "PetIndex")
        out.append(n if isinstance(n, int) and not isinstance(n, bool) else -1)
    return out


def slots_of(root: dict, context: str = "base") -> list[Slot]:
    """The companion slots of ``root``'s ``context``, in order; [] when it has no such game."""
    try:
        _at, psd = _psd(root, context)
    except EditError:
        return []
    flags = api.items(psd, UNLOCKED)
    team = team_of(psd)
    out = []
    for i, pet in enumerate(api.items(psd, PETS)):
        filled = not copies._no_creature(pet)
        # a slot the lock list does not reach has no lock to show
        open_ = i < ALWAYS_OPEN or i >= len(flags) or flags[i] is True
        out.append(Slot(i, filled, not open_,
                        team.index(i) if filled and i in team else None,
                        _name(pet) if filled else "", _creature(pet) if filled else ""))
    return out


def eggs_of(root: dict, context: str = "base") -> list[Egg]:
    """The egg records of ``root``'s ``context``, in order; [] when it has no such game."""
    try:
        _at, psd = _psd(root, context)
    except EditError:
        return []
    out = []
    for i, egg in enumerate(api.items(psd, EGGS)):
        filled = not copies._no_creature(egg)
        born = api.get(egg, "BirthTime")
        out.append(Egg(i, filled, _name(egg) if filled else "",
                       _creature(egg) if filled else "",
                       born if isinstance(born, int) and not isinstance(born, bool) and born > 0
                       else None))
    return out


def _quoted(name: str, fallback: str) -> str:
    return f"'{name}'" if name else fallback


def _slot(slots: list[Slot], i: object) -> Slot:
    if not (isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(slots)):
        raise EditError("That save has no such companion slot.")
    return slots[i]


def move(root: dict, i: int, j: int, context: str = "base", *, name_of=None) -> Edit:
    """The edit that moves the companion in slot ``i`` to slot ``j``: its
    accessories with it, the battle team pointed at its new slot; a companion in ``j`` swaps
    places with it. A locked slot it goes into is unlocked (the game would sell it: asked
    first). ``name_of(slot)``: its name as the page shows it."""
    at, psd = _psd(root, context)
    slots = slots_of(root, context)
    a, b = _slot(slots, i), _slot(slots, j)
    if i == j:
        raise EditError("It is in that slot already.")
    if not a.filled:
        raise EditError("That slot is empty: there is no companion to move.")
    pets = api.items(psd, PETS)
    changes = [api.Replace(at + (PETS, j), api.dumps(pets[i])),
               api.Replace(at + (PETS, i), api.dumps(pets[j]))]
    held = api.items(psd, ACCESSORIES)
    if i < len(held) and j < len(held) and held[i] != held[j]:
        changes += [api.Replace(at + (ACCESSORIES, j), api.dumps(held[i])),
                    api.Replace(at + (ACCESSORIES, i), api.dumps(held[j]))]
    for k, n in enumerate(team_of(psd)):
        if n in (i, j):
            changes.append(api.Replace(at + ("PetBattleTeam", "TeamMembers", k, "PetIndex"),
                                       api.dumps(j if n == i else i)))
    flags = api.items(psd, UNLOCKED)
    opened = []
    for slot, other in ((j, a), (i, b)):
        if other.filled and slot >= ALWAYS_OPEN and slot < len(flags) and flags[slot] is not True:
            changes.append(api.Replace(at + (UNLOCKED, slot), api.dumps(True)))
            opened.append(slot + 1)
    opened.sort()
    ask = "" if not opened else (
        f"Companion slot {opened[0]} is locked in that save. Unlock it, as the game would sell "
        f"it, and put the companion there?" if len(opened) == 1 else
        f"Companion slots {opened[0]} and {opened[1]} are locked in that save. Unlock them, as "
        f"the game would sell them, and put the companions there?")
    said = _quoted(name_of(i) if name_of else a.name, f"the companion in slot {i + 1}")
    what = (f"swap companion {said} (slot {i + 1}) with slot {j + 1}" if b.filled else
            f"move companion {said} to slot {j + 1}")
    return Edit(what, tuple(changes), ask)


#: An empty companion record as the game's release writes it (game 7.16;
#: not tried in the game yet): the one shape of all 2,121 empty
#: companions in the test saves and of the game's default save. Its PetBattler* fields go only
#: where the save's records keep them (older saves lack them).
_MOVE = {"MoveTemplateID": "^", "Cooldown": 0, "ScoreBoost": 0.0}
EMPTY_PET = {
    "Scale": 1.0, "CreatureID": "^", "Descriptors": [], "CreatureSeed": [False, "0x0"],
    "CreatureSecondarySeed": [False, "0x0"], "SpeciesSeed": 0, "GenusSeed": 0,
    "CustomSpeciesName": "^", "Predator": False, "UA": 0, "AllowUnmodifiedReroll": True,
    "ColourBaseSeed": [False, "0x0"], "BoneScaleSeed": [False, "0x0"], "HasFur": False,
    "Biome": {"Biome": "Lush"}, "CreatureType": {"CreatureType": "None"}, "BirthTime": 0,
    "LastEggTime": 0, "LastTrustIncreaseTime": 0, "LastTrustDecreaseTime": 0,
    "EggModified": False, "HasBeenSummoned": True, "CustomName": "", "Trust": 0.0,
    "SenderData": {"LID": "", "UID": "", "USN": "", "PTK": "", "TS": 0},
    "Traits": [0.0, 0.0, 0.0], "Moods": [0.0, 0.0],
    "PetBattlerUseCoreStatClassOverrides": False,
    "PetBattlerCoreStatClassOverrides": [{"InventoryClass": "C"}] * 3,
    "PetBattlerTreatsEaten": [0, 0, 0], "PetBattlerTreatsAvailable": 0,
    "PetBattleProgressToTreat": 0.0, "PetBattlerVictories": 0,
    "PetBattlerMoveList": [_MOVE] * 5, "PetBattlerMoves": ["^"] * 5}
#: A released slot's accessories (132 of 132 released slots).
_PET_LOOK = {"SelectedPreset": "^DEFAULT_PET",
             "CustomData": {"DescriptorGroups": [], "PaletteID": "^", "Colours": [],
                            "TextureOptions": [], "BoneScales": [], "Scale": 1.0}}
EMPTY_ACCESSORIES = {"Data": [_PET_LOOK] * 3}


def release(root: dict, i: int, context: str = "base", *, name_of=None) -> Edit:
    """The edit that releases the companion in slot ``i``, as the game's release does:
    its record and accessories as the game writes a released slot's, built from no other
    slot, so it works with every slot full; the battle team's place naming it emptied; the
    slot stays unlocked, its eggs stay. Asked every time."""
    at, psd = _psd(root, context)
    s = _slot(slots_of(root, context), i)
    if not s.filled:
        raise EditError("That slot is empty: there is no companion to release.")
    pets, held = api.items(psd, PETS), api.items(psd, ACCESSORIES)
    pet = copies.shaped(json.loads(api.dumps_named(EMPTY_PET)), pets[i])
    changes = [api.Replace(at + (PETS, i), api.dumps(pet))]
    if i < len(held):
        accessories = copies.shaped(json.loads(api.dumps_named(EMPTY_ACCESSORIES)), held[i])
        if held[i] != accessories:
            changes.append(api.Replace(at + (ACCESSORIES, i), api.dumps(accessories)))
    for k, n in enumerate(team_of(psd)):
        if n == i:
            changes.append(api.Replace(at + ("PetBattleTeam", "TeamMembers", k, "PetIndex"),
                                       api.dumps(-1)))
    said = _quoted(name_of(i) if name_of else s.name, f"the companion in slot {i + 1}")
    ask = (f"Release {said}? It leaves this save, as when the game releases a companion. The "
           f"Vault keeps the save as it was before, and Undo puts it back.")
    return Edit(f"release companion {said}", tuple(changes), ask)


def unlock(root: dict, i: int, context: str = "base") -> Edit:
    """The edit that unlocks companion slot ``i`` on its own, as the game sells it."""
    at, psd = _psd(root, context)
    s = _slot(slots_of(root, context), i)
    flags = api.items(psd, UNLOCKED)
    if i >= len(flags):
        raise EditError("This save keeps no lock for that companion slot.")
    if not s.locked:
        raise EditError("That companion slot is unlocked already.")
    return Edit(f"unlock companion slot {i + 1}", (api.Replace(at + (UNLOCKED, i),
                                                               api.dumps(True)),))


def hatch_ready(root: dict, n: int, context: str = "base", *, now: float | None = None,
                name_of=None) -> Edit:
    """The edit that makes the egg of ``Eggs[n]`` ready to hatch: its
    ``BirthTime`` a day before now, as the game's own hatch-at-once rewards write it; its
    ``EggModified`` set, so what it is now (its size and traits) is what hatches."""
    at, psd = _psd(root, context)
    eggs = eggs_of(root, context)
    if not (isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(eggs)):
        raise EditError("That save has no such egg.")
    egg = eggs[n]
    if not egg.filled:
        raise EditError("That egg record is empty.")
    now = time.time() if now is None else now
    if egg.ready_in(now) == 0:
        raise EditError("It is ready to hatch already.")
    changes = [api.Replace(at + (EGGS, n, "BirthTime"), api.dumps(int(now) - INCUBATION))]
    record = api.items(psd, EGGS)[n]
    if isinstance(record, dict) and copies._key("EggModified") in record \
            and api.get(record, "EggModified") is not True:
        changes.append(api.Replace(at + (EGGS, n, "EggModified"), api.dumps(True)))
    said = _quoted(name_of(n) if name_of else egg.name, f"egg {n + 1}")
    return Edit(f"make {said} ready to hatch", tuple(changes))


def json_of(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)
