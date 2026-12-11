"""What a change brings into a save that the save has not unlocked: the game is assumed not
to accept an outfit with parts the save has not unlocked, so the user is asked whether to
unlock them in the target save; the same is offered wherever a move or copy to another save
might fail for want of an unlock.
No Tk here.

The gates are the game data's ``rules.unlocks``:

- a **part**: a ``DescriptorGroups`` id in any look (``CustomData``) - the player's, the stored
  outfits, a ship's, an exocraft's, the freighter's, the Colossus presets, a companion's
  accessories; matched on its group alone;
- a **texture**: a look's ``TextureOptions`` entry (group and option);
- a **freighter engine**: ``FreighterEngineEffect``;
- a **ship trail or bobblehead**: the technology installed in a ship (``Inventory_TechOnly``);
  its real gate is that technology in the save's ``KnownTech``, and unlocking writes both.

A look built into the game that the player wears by name (``SelectedPreset``) is read by its
parts as the picture set keeps them. Not read: freighter colours (how the game checks them is
not known), banners, jetpack trails and emotes (no copy carries them).

The game counts a gate as unlocked when its id is in the save's list for it (in the context
that holds the thing), in the rewards the save claimed, or, for a Quicksilver special (list
``KnownSpecials``), in the account's ``UnlockedSpecials`` or its season, Twitch or platform
rewards.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from nms_save_vault.core import api

from . import rewards
from .edits import Edit, EditError, psd_path

#: The fields a change must touch to bring anything gated.
CARRIERS = frozenset({"CharacterCustomisationData", "Outfits", "CustomTruckPresets",
                      "PetAccessoryCustomisation", "ShipOwnership", "FreighterEngineEffect"})
#: Where else the game counts a gate as unlocked: the rewards the save claimed.
_CLAIMED = ("RedeemedSeasonRewards", "RedeemedTwitchRewards")
#: The account's lists that count for a Quicksilver special.
_ACCOUNT = ("UnlockedSpecials", "UnlockedSeasonRewards", "UnlockedTwitchRewards",
            "UnlockedPlatformRewards")
_STORED = re.compile(r"\^?OUTFIT-?\d+")
_LISTS = ("KnownSpecials", "KnownProducts")


@dataclass(frozen=True)
class Missing:
    """An unlock a save lacks: its id, its name, the save's list for it, whether Savecraft may
    write it (False: only an entitlement unlocks it), the technology that comes with it (a
    ship trail or bobblehead) and its list, and the context that needs it."""

    id: str
    name: str
    list: str
    writable: bool = True
    tech: str = ""
    tech_list: str = ""
    context: str = "base"


def _bare(value: object) -> str:
    return value.lstrip("^") if isinstance(value, str) else ""


def look_refs(look: object) -> set[tuple]:
    """What a look (a ``CustomData``) holds that a gate may hold back: its parts and textures."""
    refs = {("part", _bare(g)) for g in api.items(look, "DescriptorGroups") if _bare(g)}
    for t in api.items(look, "TextureOptions"):
        group = _bare(api.get(t, "TextureOptionGroupName"))
        option = _bare(api.get(t, "TextureOptionName"))
        if group and option:
            refs.add(("texture", (group, option)))
    return refs


def _has_look(cd: object) -> bool:
    return isinstance(cd, dict) and any(api.items(cd, f) for f in
                                        ("DescriptorGroups", "Colours", "TextureOptions"))


def referenced(psd: object, data=None) -> set[tuple]:
    """Everything gated a player state uses: every look's parts and textures, the look the
    player wears by name, the freighter's engine and each ship's installed technology."""
    from . import pictures
    refs: set[tuple] = set()
    for n, entry in enumerate(api.items(psd, "CharacterCustomisationData")):
        cd = api.get(entry, "CustomData")
        refs |= look_refs(cd)
        chosen = str(api.get(entry, "SelectedPreset") or "")
        if n == 0 and data is not None and not _has_look(cd) and _bare(chosen) \
                and not _STORED.fullmatch(chosen):
            refs |= {("part", g) for g in pictures.preset_parts(data, _bare(chosen))}
    for look in (*api.items(psd, "Outfits"), *api.items(psd, "CustomTruckPresets")):
        refs |= look_refs(look)
    for pet in api.items(psd, "PetAccessoryCustomisation"):
        for d in api.items(pet, "Data"):
            refs |= look_refs(api.get(d, "CustomData"))
    for ship in api.items(psd, "ShipOwnership"):
        for s in api.items(ship, "Inventory_TechOnly", "Slots"):
            tech = _bare(api.get(s, "Id"))
            if tech:
                refs.add(("tech", tech))
    engine = _bare(api.get(psd, "FreighterEngineEffect"))
    if engine:
        refs.add(("engine", engine))
    return refs


@dataclass(frozen=True)
class _Index:
    records: dict
    gates: dict                         # a reference -> the ids of the records that gate it
    techs: dict                         # a technology -> its list


def _index(data) -> _Index:
    held = getattr(data, "_gates_index", None)
    if held is not None:
        return held
    records = rewards._unlock_records(data)
    gates: dict = {}
    techs: dict = {}
    for rid, record in records.items():
        if not isinstance(record, dict):
            continue
        for u in record.get("unlocks") or ():
            if not isinstance(u, dict):
                continue
            kind, ref = u.get("kind"), None
            if kind == "part" and isinstance(u.get("group"), str):
                ref = ("part", u["group"].lstrip("^"))
            elif kind == "texture" and u.get("option") is not None:
                group = u.get("texture_options") or u.get("multi_texture_options")
                if isinstance(group, str):
                    ref = ("texture", (group.lstrip("^"), str(u["option"]).lstrip("^")))
            elif kind == "freighter-engine" and isinstance(u.get("effect"), str):
                ref = ("engine", u["effect"].lstrip("^"))
            elif kind in ("ship-trail", "bobblehead") and isinstance(u.get("tech"), str):
                ref = ("tech", u["tech"].lstrip("^"))
                techs[ref[1]] = str(u.get("tech_list") or "KnownTech")
            if ref is not None:
                gates.setdefault(ref, []).append(rid)
    out = _Index(records, gates, techs)
    try:
        data._gates_index = out         # once per game data
    except AttributeError:
        pass
    return out


def needed(data, refs: Iterable[tuple], psd: object, account: dict | None,
           context: str = "base") -> list[Missing]:
    """The unlocks ``refs`` need that the player state ``psd`` (one context of a save) and its
    account (``account``: the decoded account file, or None) have none of: one per thing, the
    first record Savecraft may write; one only an entitlement unlocks is named, not writable.
    A thing no gate holds is free."""
    if data is None:
        return []
    idx = _index(data)
    settings = api.get(account, "UserSettingsData") if account is not None else None
    on_account: set[str] = set()
    for name in _ACCOUNT:
        on_account |= rewards._ids(settings, name)
    claimed: set[str] = set()
    for name in _CLAIMED:
        claimed |= rewards._ids(psd, name)
    out: list[Missing] = []
    for ref in sorted(refs, key=repr):
        held = [r for r in idx.gates.get(ref, ()) if isinstance(idx.records.get(r), dict)]
        if not held:
            continue
        if ref[0] == "tech":            # its real gate: the technology the save knows
            if ref[1] in rewards._ids(psd, idx.techs.get(ref[1], "KnownTech")):
                continue
        elif any(r in claimed or r in rewards._ids(psd, str(idx.records[r].get("list") or ""))
                 or (r in on_account and idx.records[r].get("list") == "KnownSpecials")
                 for r in held):
            continue
        rid = next((r for r in held if not idx.records[r].get("never_write")
                    and idx.records[r].get("list") in _LISTS), None)
        writable = rid is not None
        rid = rid or held[0]
        if any(m.id == rid and m.context == context for m in out):
            continue
        found = data.item(rid)
        tech = ref[1] if ref[0] == "tech" else ""
        out.append(Missing(rid, found.name if found is not None else rid,
                           str(idx.records[rid].get("list") or "KnownSpecials"), writable,
                           tech, idx.techs.get(tech, "") if tech else "", context))
    return out


CONTEXTS = ("base", "expedition")


def _psd_of(root: dict, context: str) -> tuple[tuple, object] | None:
    try:
        where = psd_path(root, context)
    except EditError:
        return None
    node: object = root
    for step in where:
        node = api.get(node, step)
    return (where, node) if isinstance(node, dict) else None


def touches(edit: Edit) -> bool:
    """Whether ``edit`` changes a field that can bring something gated (cheap: its paths)."""
    for change in edit.changes:
        steps = tuple(getattr(change, "where", ()) or ()) + (getattr(change, "name", ""),)
        if any(isinstance(s, str) and s in CARRIERS for s in steps):
            return True
    return False


def brought(data, before: dict, after: dict, account: dict | None) -> list[Missing]:
    """The unlocks a change needs in the save it makes (``before`` -> ``after``): what each
    context uses after it and did not before, that the save and its account lack."""
    out: list[Missing] = []
    for context in CONTEXTS:
        now = _psd_of(after, context)
        if now is None:
            continue
        was = _psd_of(before, context)
        new = referenced(now[1], data) - (referenced(was[1], data) if was is not None else set())
        if new:
            out += needed(data, new, now[1], account, context)
    return out


def unlock(root: dict, missing: Iterable[Missing]) -> Edit:
    """The edit that unlocks ``missing`` in the save ``root``, each in its context's list (a
    ship trail's or bobblehead's technology in its list too). Raises ``EditError`` when there
    is nothing Savecraft may write."""
    added: dict[tuple, list[str]] = {}
    names: list[str] = []
    for m in missing:
        if not m.writable:
            continue
        found = _psd_of(root, m.context)
        if found is None:
            continue
        where, psd = found
        for name, rid in ((m.list, m.id), (m.tech_list, m.tech)):
            if not name or not rid:
                continue
            ids = added.setdefault((where, name), [])
            if f"^{rid}" not in api.items(psd, name) and f"^{rid}" not in ids:
                ids.append(f"^{rid}")
        names.append(m.name)
    changes = []
    for (where, name), ids in added.items():
        if not ids:
            continue
        held = None
        node: object = root
        for step in where:
            node = api.get(node, step)
        held = api.get(node, name)
        if isinstance(held, list):
            changes.append(api.Replace(where + (name,), api.dumps(list(held) + ids)))
        else:
            changes.append(api.AddMember(where, name, api.dumps(ids)))
    if not changes:
        raise EditError("This save has those unlocked already.")
    n = len(names)
    shown = ", ".join(names[:5]) + (f" and {n - 5} more" if n > 5 else "")
    return Edit(f"unlock {n} item{'s' if n != 1 else ''} the change brings in ({shown})",
                tuple(changes))
