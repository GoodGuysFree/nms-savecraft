"""A save's title. No Tk here.

What the game does (from the game data; not yet tried in the game):

- The title the player chose is ``BannerTitleId`` of the ``PlayerStateData`` of each part of
  the save (main game, expedition), a title-table id written ``"^T_..."``; the account file
  holds only which titles are unlocked (``UnlockedTitles``). The words' ``%NAME%`` is filled
  in as the game shows them, never kept.
- The game checks no unlock on load: a title not unlocked is kept, shown, saved and shown to
  other players. Only the game's own list of titles offers just the unlocked ones. So every
  title of the table may be used (all titles are offered); an id not in the table
  is never written.
"""
from __future__ import annotations

from nms_save_vault.core import api

from . import rewards, travel
from .edits import Edit, EditError, _set, psd_path
from .gamedata import GameData, GameDataError

FIELD = "BannerTitleId"
#: The Unlocks page's entry for a title row, and greyed for the save's own.
USE = "Use as this save's title"
IN_USE_ALREADY = "This save's title already"
#: After the save's own title in the title window.
THIS_SAVES = "this save's title"
#: The Unlocks page's entry for a title held without its items (a repair).
GIVE_ITEMS = "Give its items in this save"
TABLE = rewards.KINDS["titles"].table


def title_of(root: dict) -> str | None:
    """The id of the title the save uses in the part of it the game plays; None when it has
    chosen none."""
    try:
        where = psd_path(root, travel.active_context(root))
    except EditError:
        return None
    value = api.get(root, *where, FIELD)
    if not isinstance(value, str):
        return None
    return value.lstrip("^") or None


def use_title(root: dict, data: GameData, rid: str, plain: str = "") -> Edit:
    """The edit that makes ``rid`` (a title-table id) the title of the part of the save the
    game plays. ``plain``: its words without the player's name, for the change's words (the
    name is shown, never kept); default the table's. Raises ``EditError``."""
    try:
        record = data.table(TABLE).get(rid)
    except GameDataError:
        record = None
    if record is None:
        raise EditError("That is not a title the game knows.")
    if title_of(root) == rid:
        raise EditError("That is this save's title already.")
    words = plain or rewards.title_words(data, rid, record)
    where = psd_path(root, travel.active_context(root))
    return Edit(f"use the title '{words}'", (_set(root, where, FIELD, f"^{rid}"),))


# --- a title's items ---
#
# Some titles give items when the game unlocks them in play (fishing helmets and floats,
# Colossus parts, an emote): each one the part of the save the game plays does not know goes
# into its KnownSpecials and into the account's UnlockedSpecials; one that is an expedition
# reward also into that part's RedeemedSeasonRewards. The game never gives them later. So
# Savecraft gives them with its own unlock of such a title, and to a title the account holds
# without them (a repair).

SPECIALS = "KnownSpecials"
SEASON_CLAIMED = "RedeemedSeasonRewards"


def _record(data: GameData, rid: str) -> dict:
    try:
        record = data.table(TABLE).get(rid)
    except GameDataError:
        record = None
    return record if isinstance(record, dict) else {}


def items_of(data: GameData, rid: str) -> list[str]:
    """The ids of the items the title ``rid`` gives (its TitleUnlocksSpecials)."""
    found = (_record(data, rid).get("game") or {}).get("TitleUnlocksSpecials") or []
    return [str(i).lstrip("^") for i in found if i]


def _season(root: dict) -> int | None:
    value = api.get(root, "CommonStateData", "SeasonData", "SeasonId")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def blocked_seasons(data: GameData, rid: str) -> list:
    """The expeditions (season numbers) the game refuses to unlock the title ``rid`` in."""
    return list((_record(data, rid).get("game") or {}).get("BlockedInSeasons") or [])


def blocked(root: dict, data: GameData, rid: str) -> str:
    """Why the game would not unlock the title ``rid`` in the save ``root`` now ("" when it
    would): it refuses some while their expedition is played (BlockedInSeasons), named as
    the game numbers and names it."""
    season = _season(root)
    if travel.active_context(root) == "expedition" and season in blocked_seasons(data, rid):
        return (f"The game does not unlock this title while expedition "
                f"{rewards.expedition_words(data, season)} is played. Finish or leave the "
                "expedition first.")
    return ""


def _played(root: dict) -> tuple[tuple[str, ...], dict]:
    where = psd_path(root, travel.active_context(root))
    psd = api.get(root, *where)
    return where, psd if isinstance(psd, dict) else {}


def _ids(psd: dict, name: str) -> list[str]:
    return [v.lstrip("^") for v in api.items(psd, name) if isinstance(v, str)]


def _season_rewards(data: GameData) -> dict:
    try:
        return data.table(rewards.KINDS["season"].table)
    except GameDataError:
        return {}


def missing_items(root: dict, data: GameData, rid: str,
                  account: set[str] | None = None) -> list[str]:
    """The items of the title ``rid`` the part of the save the game plays lacks: not in its
    KnownSpecials, nor in ``account`` (the ids of the account's UnlockedSpecials, which
    offers them in every save), but for an expedition reward, which is the
    save's alone. Without ``account``: what the played part lacks."""
    items = items_of(data, rid)
    if not items:
        return []
    try:
        _where, psd = _played(root)
    except EditError:
        return []
    have, account = set(_ids(psd, SPECIALS)), account or set()
    season = _season_rewards(data)
    return [i for i in items if i not in have and (i not in account or i in season)]


def give_items(root: dict, data: GameData, rids, *, blocks: bool = True,
               only: set[str] | None = None) -> tuple[Edit, list[str]]:
    """The edit that gives the save ``root`` the items of the titles ``rids`` its played part
    does not know (``only``: of those, these ids), as the game's own unlock does; and the
    ids it gives. ``blocks``: refuse a title the played expedition blocks (an unlock, not a
    repair). Raises ``EditError`` then, when the save has the items already,
    or for a save that keeps neither list."""
    if blocks:
        for rid in rids:
            why = blocked(root, data, rid)
            if why:
                raise EditError(why)
    where, psd = _played(root)
    have = _ids(psd, SPECIALS)
    given = [i for rid in rids for i in items_of(data, rid)
             if i not in have and (only is None or i in only)]
    given = list(dict.fromkeys(given))
    if not given:
        raise EditError("This save has the items of that title already.")
    season = _season_rewards(data)
    claimed = [i for i in given if i in season and i not in _ids(psd, SEASON_CLAIMED)]
    if claimed and api.get(psd, SPECIALS) is None and api.get(psd, SEASON_CLAIMED) is None:
        raise EditError("This save's player state is not as the game writes it: Savecraft "
                        "does not give these items in it.")
    changes = [_set(root, where, SPECIALS, [*api.items(psd, SPECIALS), *(f"^{i}" for i in given)])]
    if claimed:
        changes.append(_set(root, where, SEASON_CLAIMED,
                            [*api.items(psd, SEASON_CLAIMED), *(f"^{i}" for i in claimed)]))
    named = [f"'{rewards.title_words(data, r, _record(data, r))}'" for r in rids
             if any(i in given for i in items_of(data, r))]
    whose = f"the title {named[0]}" if len(named) == 1 else f"{len(named)} titles"
    return Edit(f"give the items of {whose} ({len(given)})", tuple(changes)), given
