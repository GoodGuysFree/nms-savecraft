"""A save's outfits and a copy of one into another save. No Tk here.

What the player wears is ``CharacterCustomisationData[0]`` of the context the game plays: its
``CustomData`` when that holds parts, colours or texture options, else its ``SelectedPreset``:
``^OUTFITn`` is the stored outfit n (``Outfits[n-1]``, n clamped to 1-6), another name a look
built into the game (``^START_04``, ``^GEK_1``), ``^`` the seeded
default. ``Outfits`` and ``OutfitNames`` are the six outfits stored at an appearance modifier,
each context its own.

A copy writes into the context the target save plays, and keeps a name with its outfit. When
the target wears the slot a copy replaces (``^OUTFITn`` and nothing of its own), it is given
what it wore first, so its look stays. A part the target save has not unlocked is named
(:func:`missing_unlocks`: assumed not unlocked, and the user is asked whether to unlock
them in the target save) and, when the user says so, unlocked in the same change.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import re
from dataclasses import dataclass

from nms_save_vault.core import api

from . import travel
from .edits import Edit, EditError, psd_path
from .gates import Missing  # an unlock a save lacks: one kind for every change

PLAYER = 0
SLOTS = 6
_LOOK = ("DescriptorGroups", "Colours", "TextureOptions")
_STORED = re.compile(r"\^?OUTFIT(-?\d+)")


@dataclass(frozen=True)
class Outfit:
    """One of a save's outfits: what the player wears (``slot`` None) or stored outfit
    ``slot`` (0-5). ``look``: its CustomData as the save keeps it (None: none); ``preset``:
    the look built into the game it wears (none of its own); ``worn_slot``: the stored outfit
    it wears; ``entry``: what it wears, whole, as the save keeps it."""

    slot: int | None
    name: str
    look: dict | None
    preset: str = ""
    worn_slot: int | None = None
    entry: dict | None = None

    @property
    def empty(self) -> bool:
        return self.look is None and not self.preset

    @property
    def title(self) -> str:
        return "Wearing now" if self.slot is None else f"Outfit {self.slot + 1}"


_TEXT_ID = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")


def shown_name(name: str, data=None) -> str:
    """An outfit's name as the page shows it: a game text id (``CUST_PRESETS_NAME``, the name
    the game gives a saved outfit) in words when the game data has them, else "" (unnamed)."""
    if not _TEXT_ID.fullmatch(name or ""):
        return name or ""
    words = data.text(name) if data is not None else name
    return words if words and words != name else ""


#: The name the game gives an outfit stored from a look built into it ("Unnamed Outfit").
PRESET_NAME = "CUST_PRESETS_NAME"


def preset_look(data, preset: str) -> dict | None:
    """The look built into the game ``preset`` (``SelectedPreset`` without "^") as the game
    stores it in an outfit slot, in the save's keys (a plain copy of
    ``rules.look_presets``' ``outfit``, nmsdata 1.19.0); None when the game data has none, or
    for a BUI_ look (it borrows parts by a fallback of the game's store that is not known)."""
    if data is None or not preset or preset.upper().startswith("BUI_"):
        return None
    from .gamedata import GameDataError
    try:   # older game data has no such table: {} (GameData.table)
        record = (data.table("rules.look_presets") or {}).get(f"^{preset.lstrip('^')}") or {}
    except GameDataError as exc:        # a table that cannot be read: none, said
        logging.getLogger(__name__).warning("rules.look_presets: %s", exc)
        return None
    outfit = record.get("outfit")
    if not isinstance(outfit, dict):
        return None
    look = json.loads(api.dumps_named(outfit))
    return look if has_look(look) else None


def with_preset(outfit: Outfit, data) -> Outfit:
    """``outfit`` with the look of the game's own it wears filled in, so it can be stored in an
    outfit slot as the game stores one (a built-in look can be stored
    in an outfit slot); as it is when that look is not known."""
    if not isinstance(outfit, Outfit) or outfit.look is not None or not outfit.preset:
        return outfit
    look = preset_look(data, outfit.preset)
    return outfit if look is None else dataclasses.replace(outfit, look=look)


def has_look(cd: object) -> bool:
    """Whether a CustomData holds parts, colours or texture options (else the seeded look)."""
    return isinstance(cd, dict) and any(api.items(cd, f) for f in _LOOK)


def parts(look: object) -> list[str]:
    """A look's parts (DescriptorGroups ids, without the ``^``)."""
    return [str(g).lstrip("^") for g in api.items(look, "DescriptorGroups") if isinstance(g, str)]


def context_of(root: dict) -> str:
    """The context whose outfits are shown and written: the one the game plays."""
    return travel.active_context(root)


def _psd(root: dict) -> tuple[tuple[str, ...], dict]:
    where = psd_path(root, context_of(root))
    node: object = root
    for step in where:
        node = api.get(node, step)
    if not isinstance(node, dict):
        raise EditError("This save has no player state.")
    return where, node


def outfits_of(root: dict) -> list[Outfit]:
    """What the player wears, then the six stored outfits (fewer when the save keeps fewer),
    in the context the game plays."""
    _where, psd = _psd(root)
    stored, names = api.items(psd, "Outfits"), api.items(psd, "OutfitNames")
    out = [_worn(psd, stored, names)]
    for k, cd in enumerate(stored[:SLOTS]):
        name = names[k] if k < len(names) and isinstance(names[k], str) else ""
        out.append(Outfit(k, name, cd if has_look(cd) else None))
    return out


def _worn(psd: dict, stored: list, names: list = ()) -> Outfit:
    looks = api.items(psd, "CharacterCustomisationData")
    entry = looks[PLAYER] if looks and isinstance(looks[PLAYER], dict) else None
    cd = api.get(entry, "CustomData")
    if has_look(cd):
        return Outfit(None, "", cd, entry=entry)
    chosen = str(api.get(entry, "SelectedPreset") or "")
    m = _STORED.fullmatch(chosen)
    if m:
        k = min(max(int(m.group(1)) - 1, 0), SLOTS - 1)
        held = stored[k] if k < len(stored) else None
        name = names[k] if k < len(names) and isinstance(names[k], str) else ""
        return Outfit(None, name, held if has_look(held) else None, worn_slot=k, entry=entry)
    return Outfit(None, "", None, preset=chosen.lstrip("^"), entry=entry)


def to_keep(target: dict, *, besides: int | None = None) -> tuple[str, int | None]:
    """What becomes of what ``target``'s player wears when another outfit is worn (the
    user is asked whether to move it to an empty slot, unless an outfit slot holds it already,
    and then no copy is needed):

    - ("kept", None): nothing is lost - a look built into the game, none of its own, or a look
      an outfit slot holds already (not slot ``besides``, which the copy fills);
    - ("empty", k): the first empty outfit slot (not ``besides``) to keep it in;
    - ("lost", None): no slot is free, so it is replaced and kept nowhere."""
    have = outfits_of(target)
    worn, stored = have[0], have[1:]
    if worn.look is None:
        return "kept", None
    if any(o.look == worn.look and o.slot != besides for o in stored):
        return "kept", None
    free = next((o.slot for o in stored if o.empty and o.slot != besides), None)
    return ("empty", free) if free is not None else ("lost", None)


def copy_outfit(target: dict, outfit: Outfit, source_name: str, *, slot: int | None,
                wear: bool | None = None, keep: int | None = None,
                unlock: list[Missing] | tuple = (), from_file: bool = False) -> Edit:
    """The edit that puts ``outfit`` into the save ``target``: as stored outfit ``slot`` (0-5)
    with its name, worn (``wear``; by default when ``slot`` is None), or both in one change
    (ctrl-click 'wear it now' and another slot). Worn, what the
    player wore is kept in the empty outfit slot ``keep`` (:func:`to_keep`). With ``unlock``,
    those unlocks too. ``from_file``: it comes from an outfit's file, and the
    change says so. Raises ``EditError`` when there is nothing to copy, nothing would
    change, or the save keeps its outfits in another shape."""
    wear = slot is None if wear is None else wear
    if outfit.empty:
        raise EditError("That outfit slot is empty: there is nothing to copy.")
    if slot is None and not wear:
        raise EditError("Nothing to do: neither worn nor kept in a slot.")
    where, psd = _psd(target)
    if outfit.look is not None:         # every level as the save keeps it
        from . import share
        odd = share.odd_field(outfit.look, share._key("Outfits"), share.kinds(target))
        if odd is not None:
            raise EditError(f"That outfit holds its {share.field_words(odd)} as another kind of "
                            f"value than this save keeps; nothing is changed.")
    looks = api.items(psd, "CharacterCustomisationData")
    worn = looks[PLAYER] if looks and isinstance(looks[PLAYER], dict) else None
    if worn is None or not {"SelectedPreset", "CustomData"} <= _names(worn):
        raise EditError("This save keeps the player's look in another shape; nothing is changed.")
    at = where + ("CharacterCustomisationData", PLAYER)
    changes: list = []
    whats: list[str] = []
    # a file's outfit with no name is not "the outfit 'Wearing now'"
    called = "an outfit" if from_file and not outfit.name else _called(outfit)
    if slot is not None:
        changes += _stored(where, psd, at, outfit, slot, keep_worn=not wear)
        whats.append(f"put {called} in from a file, into outfit {slot + 1}" if from_file
                     else f"copy {called} of '{source_name}' into outfit {slot + 1}")
    if wear:
        changes += _worn_now(at, worn, outfit, quiet=slot is not None)
        whats.append("wear it" if slot is not None
                     else f"wear {called}, put in from a file" if from_file
                     else f"wear {called} of '{source_name}'")
    if keep is not None:
        changes += _keep(where, psd, keep, slot, wear)
    what = " and ".join(whats)
    if keep is not None:
        what += f", keeping what it wore in outfit {keep + 1}"
    extra, n = _unlocks(where, psd, unlock)
    if n:                               # as many as it adds (one the save knows: none)
        changes += extra
        what += f" and unlock {n} part{'s' if n != 1 else ''} it needs"
    return Edit(what, tuple(changes), orb_note(target))


def orb_note(target: dict) -> str:
    """The question before an outfit goes into a save whose player is an orb:
    the outfit is kept, but not seen until the player is a person again; ""
    for any other save."""
    from . import orb
    context = context_of(target)
    if not orb.is_orb(target, context):
        return ""
    if orb.running(target):
        return ("This save's player is an orb: its expedition starts you as one until a "
                "milestone. The outfit is kept, and shows once you are a person again. Copy it?")
    return ("This save's player is stuck as an orb, so the outfit does not show and the "
            "Appearance Modifier stays locked. Fix it on the Problems page (Stuck as an orb). "
            "Copy the outfit anyway?")


#: An outfit slot as the game keeps an empty one (all 103 empty slots of the test saves, 7.15.1).
EMPTY_LOOK = {"DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
              "BoneScales": [], "Scale": 1.0}


def clear_outfit(root: dict, slot: int) -> Edit:
    """The edit that empties stored outfit ``slot`` (0-5) of the context the game plays,
    as the game keeps an empty slot, without a name. When
    the player wears that slot, it is given the look first, so what it wears stays. Asked."""
    where, psd = _psd(root)
    stored, names = api.items(psd, "Outfits"), api.items(psd, "OutfitNames")
    if not (isinstance(slot, int) and 0 <= slot < SLOTS) or len(stored) != SLOTS             or len(names) != SLOTS:
        raise EditError("This save keeps its stored outfits in another shape; nothing is "
                        "changed.")
    found = outfits_of(root)[slot + 1]
    if found.empty:
        raise EditError(f"Outfit {slot + 1} of this save is empty: there is nothing to clear.")
    empty = api.parse_text(api.dumps_named(EMPTY_LOOK))
    if not isinstance(stored[slot], dict) or set(stored[slot]) != set(empty):
        raise EditError("This save keeps its outfits in another shape; nothing is changed.")
    changes = []
    looks = api.items(psd, "CharacterCustomisationData")
    worn = looks[PLAYER] if looks and isinstance(looks[PLAYER], dict) else None
    if _worn(psd, stored).worn_slot == slot:            # it wears that slot: its look stays
        if worn is None or not {"SelectedPreset", "CustomData"} <= _names(worn):
            raise EditError("This save keeps the player's look in another shape; nothing is "
                            "changed.")
        at = where + ("CharacterCustomisationData", PLAYER)
        changes += [api.Replace(at + ("SelectedPreset",), api.dumps("^")),
                    api.Replace(at + ("CustomData",), api.dumps(stored[slot]))]
    changes += [api.Replace(where + ("Outfits", slot), api.dumps_named(EMPTY_LOOK)),
                api.Replace(where + ("OutfitNames", slot), api.dumps(""))]
    called = _called(found)
    ask = (f"Clear {called} from outfit slot {slot + 1}? The slot is left empty. The Vault "
           f"keeps the save as it was before, and Undo puts it back.")
    return Edit(f"clear outfit {slot + 1}, {called}", tuple(changes), ask)


def _keep(where: tuple, psd: dict, keep: int, slot: int | None, wear: bool) -> list:
    """What the player wears, into the empty outfit slot ``keep``, with the name of the slot
    it wears when it wears one (it once lost that name)."""
    stored, names = api.items(psd, "Outfits"), api.items(psd, "OutfitNames")
    mine = _worn(psd, stored, names)
    if not wear or keep == slot or mine.look is None:
        raise EditError("There is nothing worn of its own to keep in an outfit slot.")
    if not (0 <= keep < SLOTS) or len(stored) != SLOTS or len(names) != SLOTS:
        raise EditError("This save keeps its stored outfits in another shape; nothing is changed.")
    if has_look(stored[keep]):
        raise EditError(f"Outfit {keep + 1} of this save is not empty; nothing is changed.")
    if not isinstance(stored[keep], dict) or set(stored[keep]) != set(mine.look):
        raise EditError("One of the saves keeps its outfits in another shape; nothing is changed.")
    return [api.Replace(where + ("Outfits", keep), api.dumps(mine.look)),
            api.Replace(where + ("OutfitNames", keep), api.dumps(mine.name or ""))]


def _worn_now(at: tuple, worn: dict, outfit: Outfit, *, quiet: bool) -> list:
    """The changes that make the player wear ``outfit``; none when it wears it already and
    ``quiet`` (a copy into a slot goes on), else that raises."""
    if outfit.look is not None and outfit.worn_slot is None and outfit.entry is not None:
        whole = outfit.entry                            # what it wears of its own, whole
    elif outfit.look is None and outfit.entry is not None:
        whole = outfit.entry                            # a look built into the game, by name
    else:
        whole = None
    if whole is not None:
        if set(whole) != set(worn):
            raise EditError("One of the saves keeps the player's look in another shape; "
                            "nothing is changed.")
        if whole == worn:
            if quiet:
                return []
            raise EditError("This save's player wears that already.")
        return [api.Replace(at, api.dumps(whole))]
    mine = api.get(worn, "CustomData")                  # a stored outfit, worn of its own
    if not isinstance(mine, dict) or set(mine) != set(outfit.look):
        raise EditError("One of the saves keeps its outfits in another shape; nothing is changed.")
    if mine == outfit.look and api.get(worn, "SelectedPreset") == "^":
        if quiet:
            return []
        raise EditError("This save's player wears that already.")
    return [api.Replace(at + ("SelectedPreset",), api.dumps("^")),
            api.Replace(at + ("CustomData",), api.dumps(outfit.look))]


def _stored(where: tuple, psd: dict, at: tuple, outfit: Outfit, slot: int, *,
            keep_worn: bool) -> list:
    """The changes that put ``outfit`` into outfit slot ``slot`` with its name; when the player
    wears that slot and ``keep_worn``, it is given what it wore first, so its look stays."""
    if outfit.look is None:
        raise EditError("That is a look built into the game: it can be worn in another "
                        "save, not stored in an outfit slot.")
    stored, names = api.items(psd, "Outfits"), api.items(psd, "OutfitNames")
    if not (0 <= slot < SLOTS) or len(stored) != SLOTS or len(names) != SLOTS:
        raise EditError("This save keeps its stored outfits in another shape; nothing is "
                        "changed.")
    if not isinstance(stored[slot], dict) or set(stored[slot]) != set(outfit.look):
        raise EditError("One of the saves keeps its outfits in another shape; nothing is changed.")
    if stored[slot] == outfit.look and names[slot] == outfit.name:
        raise EditError(f"Outfit {slot + 1} of this save is that outfit already.")
    changes = []
    if keep_worn and _worn(psd, stored).worn_slot == slot:   # it wears that slot: its look stays
        changes += [api.Replace(at + ("SelectedPreset",), api.dumps("^")),
                    api.Replace(at + ("CustomData",), api.dumps(stored[slot]))]
    # a look built into the game is stored under the name the game gives it
    name = outfit.name or (PRESET_NAME if outfit.preset else "")
    return changes + [api.Replace(where + ("Outfits", slot), api.dumps(outfit.look)),
                      api.Replace(where + ("OutfitNames", slot), api.dumps(name))]


def _names(entry: dict) -> set[str]:
    """The readable names of the fields ``entry`` holds, of the two a look is read by."""
    return {n for n in ("SelectedPreset", "CustomData") if api.get(entry, n) is not None}


def _called(outfit: Outfit) -> str:
    """How a change names ``outfit``: "the outfit '<name>'" (a game text id as the game shows
    an unnamed one), "the built-in look <id>" (the Changes page once showed
    'CUST_PRESETS_NAME' and 'START_04')."""
    if outfit.name:
        name = "Unnamed Outfit" if outfit.name == PRESET_NAME else outfit.name
        return f"the outfit '{name}'"
    if outfit.preset:
        return f"the built-in look {outfit.preset}"
    return f"the outfit '{outfit.title}'"


def _unlocks(where: tuple, psd: dict, unlock) -> tuple[list, int]:
    """The changes that add ``unlock``'s ids to their lists, and how many ids they add; one
    only an entitlement unlocks is never written."""
    added: dict[str, list[str]] = {}
    for m in unlock:
        if not m.writable:
            continue
        if f"^{m.id}" not in api.items(psd, m.list) and f"^{m.id}" not in added.get(m.list, []):
            added.setdefault(m.list, []).append(f"^{m.id}")
    out = []
    for name, ids in added.items():
        held = api.get(psd, name)
        if isinstance(held, list):
            out.append(api.Replace(where + (name,), api.dumps(list(held) + ids)))
        else:
            out.append(api.AddMember(where, name, api.dumps(ids)))
    return out, sum(len(ids) for ids in added.values())


def missing_unlocks(data, outfit: Outfit, target: dict, account: dict | None) -> list[Missing]:
    """The unlocks ``outfit``'s parts and textures need that the save ``target`` (in the context
    the game plays) and its account (``account``: the decoded account file, or None) have none
    of (gates.needed). A look built into the game is checked by its parts as the picture set
    keeps them."""
    from . import gates, pictures
    if data is None:
        return []
    if outfit.look is not None:
        refs = gates.look_refs(outfit.look)
    else:
        refs = {("part", g) for g in pictures.preset_parts(data, outfit.preset)} \
            if outfit.preset else set()
    _where, psd = _psd(target)
    return gates.needed(data, refs, psd, account, context_of(target))
