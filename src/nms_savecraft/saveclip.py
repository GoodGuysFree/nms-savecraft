"""Clips of a whole save: what the clipboard takes from one save and pastes into one or more
other saves, not into a slot or an inventory. No Tk here.

A clip of this kind holds parts (:data:`PARTS`), each a few fields of the ``PlayerStateData``
of the part of the save the game plays (its expedition while one is played, else its main
game: ``travel.active_context``), as titles.use_title picks it. It is copied from that part of
one save and pasted into that part of each save, every field of a part replaced as a whole.
:data:`PARTS` is the one place that names a part's fields.

The parts are the player's title (titles.py) and banner. What the game does with the banner
(from the game's data and code; not yet tried in the game):

- Its fields: ``BannerIcon`` (an index into the game's banner images, 0 to 78 in 7.16: the
  highest the game data's ``rules.unlocks`` names, the first 20 free),
  ``BannerMainColour`` and ``BannerBackgroundColour`` (0 to 19: the game draws and rolls only
  the first 20 colours of each palette). The game keeps their low byte, re-rolls all three
  when one is 255, and clamps a value out of range only when it draws it: Savecraft never
  writes one out of range.
- An icon of a gate (``rules.unlocks`` kind ``banner``) is shown, kept and saved whether the
  gate is held or not; the game's banner list shows it with a padlock when the gate is
  neither in the part's ``KnownSpecials`` nor in the account's ``UnlockedSpecials``, and once
  another icon is picked it cannot be picked again there.
- Saves of game 7.13 (save version 4233) and older number the icons otherwise: the game
  shifts ``BannerIcon`` when it loads one. Savecraft does not convert them: a banner is pasted
  only between saves of newer versions.
"""
from __future__ import annotations

import copy as _copy
from dataclasses import dataclass

from nms_save_vault.core import api

from . import clipboard, rewards, titles, travel
from .edits import Edit, EditError, _set, psd_path
from .gamedata import GameData, GameDataError

#: The clipboard's kind of a whole save's clip.
KIND = "save"


@dataclass(frozen=True)
class Part:
    key: str                            # its key in a clip's payload
    words: str                          # what it is called: "title"
    fields: tuple[str, ...]             # its fields in PlayerStateData, copied together


ICON, MAIN, BACKGROUND = "BannerIcon", "BannerMainColour", "BannerBackgroundColour"
PARTS: tuple[Part, ...] = (
    Part("title", "title", (titles.FIELD,)),
    Part("banner", "banner", (ICON, MAIN, BACKGROUND)),
)

#: What a clip of this kind holds, in words: "title and banner".
WHAT = " and ".join(p.words for p in PARTS)
#: Where it goes, as the windows say it.
WHERE = ("It goes into the part of each save the game loads: its expedition while one is "
         "played, else its main game.")
#: Why a save that has it already is left out.
HAS_IT = f"it has this {WHAT} already"
#: The colours the game draws of each banner palette: 0 to COLOURS - 1.
COLOURS = 20
#: The newest save version whose banner icons the game numbers otherwise (game 7.13).
OLD_ICONS = 4233
#: Why a banner of such a save, or into one, is not pasted.
OLD_ICONS_WHY = ("a save of game 7.13 or older numbers banner icons otherwise, and Savecraft "
                 "does not convert them; load and save it in the game first")
#: Said once in the question when an icon would be locked in a save.
LOCKED_WORDS = ("The game shows a banner icon whose unlock a save lacks with a padlock in its "
                "banner list; once another icon is picked there, it cannot be picked again.")


def _played(root: dict) -> tuple[tuple[str, ...], dict]:
    where = psd_path(root, travel.active_context(root))
    psd = api.get(root, *where)
    if not isinstance(psd, dict):
        raise EditError("This save's player state is not as the game writes it.")
    return where, psd


def title_words(data: GameData | None, value: object) -> str:
    """A title's words (its %NAME% kept, never a player's name) for a field's value
    ``"^T_..."``; its id when the game data does not know it."""
    rid = value.lstrip("^") if isinstance(value, str) else ""
    try:
        record = data.table(titles.TABLE).get(rid) if data is not None else None
    except GameDataError:
        record = None
    return rewards.title_words(data, rid, record) if isinstance(record, dict) else rid


def icon_gates(data: GameData | None) -> dict[int, set[str]]:
    """Each banner icon of a gate (its index): the ids that unlock it (``rules.unlocks`` kind
    ``banner``); an icon not listed is free."""
    try:
        records = data.table("rules.unlocks") if data is not None else {}
    except GameDataError:
        records = {}
    out: dict[int, set[str]] = {}
    for gid, record in (records or {}).items():
        for u in (record.get("unlocks") or ()) if isinstance(record, dict) else ():
            if isinstance(u, dict) and u.get("kind") == "banner" and _int(u.get("index")):
                out.setdefault(u["index"], set()).add(str(gid))
    return out


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def banner_why(values: dict, data: GameData | None) -> str:
    """Why a banner's ``values`` are not written ("" when they may be): a value that is no
    whole number or out of the game's range (the icons from the game data)."""
    gates = icon_gates(data)
    if not gates:
        return "the game data does not say which banner icons there are"
    icon, main, back = (values.get(f) for f in (ICON, MAIN, BACKGROUND))
    if not (_int(icon) and 0 <= icon <= max(gates)):
        return f"its banner icon ({icon}) is not one of the game's 0 to {max(gates)}"
    for name, value in (("icon colour", main), ("background colour", back)):
        if not (_int(value) and 0 <= value < COLOURS):
            return f"its banner {name} ({value}) is not one of the game's 0 to {COLOURS - 1}"
    return ""


def _parts_of(root: dict) -> dict[str, dict]:
    """Each part the played part of ``root`` holds, {key: {field: value}}: a part with one of
    its fields missing is not held (a title: none chosen)."""
    _where, psd = _played(root)
    out = {}
    for part in PARTS:
        values = {f: api.get(psd, f) for f in part.fields}
        if all(v is not None and v != "" and v != "^" for v in values.values()):
            out[part.key] = _copy.deepcopy(values)
    return out


def label(payload: dict, data: GameData | None) -> str:
    """What a clip of ``payload`` holds, as the status line says it: "the title 'the First'
    and the banner (icon 40, colours 3 and 7)"."""
    said = []
    title = payload.get("title")
    if title is not None:
        said.append(f"the title '{title_words(data, title[titles.FIELD])}'")
    banner = payload.get("banner")
    if banner is not None:
        said.append(f"the banner (icon {banner[ICON]}, colours {banner[MAIN]} and "
                    f"{banner[BACKGROUND]})")
    return " and ".join(said)


def copy_save(root: dict, data: GameData | None, source: str, base_version: int | None, *,
              place=None) -> clipboard.Clip:
    """The clip of the save ``root`` (its played part): every part it holds. ``source``: the
    save's label. A banner out of the game's range stays behind, the title is copied all the
    same (review 2 C4); raises ``EditError`` when nothing is left to copy."""
    payload = _parts_of(root)
    if not payload:
        raise EditError(f"This save has no {WHAT} chosen: there is nothing to copy.")
    note = ""
    if "banner" in payload:
        why = banner_why(payload["banner"], data)
        if why:
            del payload["banner"]
            if not payload:
                raise EditError(f"Not copied: {why}.")
            note = f"Its banner stays behind: {why}."    # said on copy (review 3 F9)
    context = travel.active_context(root)
    where = " (expedition)" if context == "expedition" else ""
    return clipboard.Clip(KIND, payload, label(payload, data), source + where,
                          base_version=base_version, place=place, note=note)


def check_clip(clip: clipboard.Clip, data: GameData | None) -> None:
    """What ``paste`` refuses whatever the save: a clip of another kind, a title the game data
    does not know, a banner out of the game's range. Checked once before pasting into several
    saves (review 2 C3); ``EditError`` says why."""
    if clip.kind != KIND or not isinstance(clip.payload, dict):
        raise EditError("That cannot be pasted into a save.")
    title = clip.payload.get("title")
    if title is not None:
        rid = str(title.get(titles.FIELD) or "").lstrip("^")
        try:
            known = data is not None and data.table(titles.TABLE).get(rid) is not None
        except GameDataError:
            known = False
        if not known:
            raise EditError("That title is not one the game knows.")
    banner = clip.payload.get("banner")
    if banner is not None:
        why = banner_why(banner, data)
        if why:
            raise EditError(f"Not pasted: {why}.")


def paste(clip: clipboard.Clip, root: dict, data: GameData | None,
          target_base: int | None, *, checked: bool = False) -> Edit:
    """The edit that gives the save ``root`` (its played part; of save version
    ``target_base``) every part of ``clip``. Raises ``EditError`` when the save has them all
    already, for a title the game data does not know or a banner out of the game's range
    (never written), and for a banner from or into a save of game 7.13 or older."""
    if not checked:                     # ``checked``: check_clip ran once for every save
        check_clip(clip, data)
    where, psd = _played(root)
    changes = []
    for part in PARTS:
        values = clip.payload.get(part.key)
        if values is None:
            continue
        if part.key == "banner":
            if not (clip.base_version and target_base and clip.base_version > OLD_ICONS
                    and target_base > OLD_ICONS):
                raise EditError(f"Not pasted: {OLD_ICONS_WHY}.")
        for field in part.fields:
            if api.get(psd, field) != values.get(field):
                changes.append(_set(root, where, field, values.get(field)))
    if not changes:
        raise EditError(f"This save has this {WHAT} already.")
    return Edit(f"paste {clip.label}, from {clip.source}", tuple(changes))


def icon_locked(clip: clipboard.Clip, root: dict, data: GameData | None,
                account: set[str] | None) -> bool | None:
    """Whether the clip's banner icon would show a padlock in the save ``root``'s banner list:
    of a gate neither in its played part's KnownSpecials nor in ``account`` (the ids of the
    account's UnlockedSpecials). None when that cannot be told (the account not read)."""
    banner = clip.payload.get("banner") if isinstance(clip.payload, dict) else None
    if banner is None:
        return False
    gates = icon_gates(data).get(banner.get(ICON))
    if not gates:
        return False
    _where, psd = _played(root)
    known = {v.lstrip("^") for v in api.items(psd, titles.SPECIALS) if isinstance(v, str)}
    if gates & known:
        return False
    if account is None:
        return None
    return not gates & account
