"""Who may change a player's bases in multiplayer: the game's own two settings "Can add base
parts" and "Can delete base parts" (P97: protect my bases).

A save keeps them per game part in ``PlayerStateData.MultiplayerPrivileges``, two bits per
privilege (``(value >> 2 * i) & 3``): "Can add base parts" is privilege 2, "Can delete base
parts" privilege 3. Their values: 0 No one, 1 Friends only, 2 Group & Friends, 3 Anyone. A new
save (and a new expedition) starts at add = Anyone, delete = Group & Friends (the game data's
default save). Savecraft writing them has not been tried in the game yet: it changes only those
four bits. No Tk.
"""
from __future__ import annotations

from nms_save_vault.core import api

from .edits import Edit, EditError, psd_path

FIELD = "MultiplayerPrivileges"
#: The privileges' places in the field (NMS-Unpack docs/multiplayer-base-permissions.md, "All
#: multiplayer privileges and the PvP setting": PVP is "Allow PVP with").
PVP, ADD, DELETE = 1, 2, 3
NO_ONE, ANYONE = 0, 3
#: Each value as the game's settings name it.
NAMES = {0: "No one", 1: "Friends only", 2: "Group & Friends", 3: "Anyone"}
#: Each setting as the game names it.
SETTINGS = {ADD: "Can add base parts", DELETE: "Can delete base parts"}


def _part(context: str) -> str:
    return "the expedition" if context == "expedition" else "the main game"


def contexts(root: dict) -> list[str]:
    """The game parts of ``root`` that keep a PlayerStateData: "base", then "expedition"."""
    out = []
    for context in ("base", "expedition"):
        try:
            psd_path(root, context)
        except EditError:
            continue
        out.append(context)
    return out


def value(root: dict, context: str) -> int | None:
    """The field of ``context``; None when the save does not keep it as a whole number."""
    try:
        v = api.get(root, *psd_path(root, context), FIELD)
    except EditError:
        return None
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def privileges(root: dict, context: str) -> dict[int, int] | None:
    """{ADD: value, DELETE: value} of ``context``; None when the save does not keep them."""
    v = value(root, context)
    if v is None:
        return None
    return {p: (v >> (2 * p)) & 3 for p in (ADD, DELETE)}


def open_to_anyone(root: dict) -> dict[str, dict[int, int]]:
    """{context: its privileges} of every game part where anyone may add or delete parts."""
    out = {}
    for context in contexts(root):
        priv = privileges(root, context)
        if priv is not None and ANYONE in priv.values():
            out[context] = priv
    return out


def said(priv: dict[int, int]) -> str:
    """"Can add base parts: Anyone; Can delete base parts: Group & Friends"."""
    return "; ".join(f"{SETTINGS[p]}: {NAMES[priv[p]]}" for p in (ADD, DELETE))


def parts_changed(root: dict) -> str:
    """The game parts :func:`protect` would change, in words: "the main game", "the
    expedition" or "the main game and the expedition"."""
    parts = [_part(c) for c in contexts(root)
             if (priv := privileges(root, c)) is not None and any(priv.values())]
    return " and ".join(parts) or "this save"


def pvp_open(root: dict) -> list[str]:
    """The game parts of ``root`` whose "Allow PVP with" is Anyone (a new save's default)."""
    out = []
    for context in contexts(root):
        v = value(root, context)
        if v is not None and (v >> (2 * PVP)) & 3 == ANYONE:
            out.append(context)
    return out


def pvp_off(root: dict) -> Edit:
    """"Allow PVP with" at No one in every game part of ``root`` where it is Anyone, in one
    change; every other privilege in the field stays as it is."""
    changes, parts = [], []
    for context in pvp_open(root):
        v = value(root, context)
        changes.append(api.Replace(psd_path(root, context) + (FIELD,),
                                   api.dumps(v & ~(3 << (2 * PVP)))))
        parts.append(_part(context))
    if not changes:
        raise EditError("Allow PVP with is not Anyone in this save.")
    return Edit(f"no other player can damage you in PvP ({' and '.join(parts)})", tuple(changes))


def protect(root: dict) -> Edit:
    """Both settings at No one in every game part of ``root`` that keeps them, in one change;
    every other privilege in the field stays as it is."""
    changes, parts = [], []
    keep = ~((3 << (2 * ADD)) | (3 << (2 * DELETE)))
    for context in contexts(root):
        v = value(root, context)
        if v is None:
            continue
        new = v & keep
        if new != v:
            changes.append(api.Replace(psd_path(root, context) + (FIELD,), api.dumps(new)))
            parts.append(_part(context))
    if not changes:
        raise EditError("Both settings are No one already.")
    return Edit(f"other players can add or delete no base parts ({' and '.join(parts)})",
                tuple(changes))
