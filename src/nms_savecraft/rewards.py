"""Account rewards: what the account has unlocked and what a save has claimed.

The game's reward vendors decide it this way (the game's own rules, ``confirmed``):

- Expedition, Twitch and platform rewards are free to claim when the account's ``Unlocked*``
  list (the account file, ``UserSettingsData``) has the id and the save's ``Redeemed*`` list
  does not. Claiming adds the id to the save's list.
- A Quicksilver item is owned when the save's ``KnownSpecials`` has it, and free to claim when
  only the account's ``UnlockedSpecials`` does.
- Titles are the account's alone.

The names come from the game data's ``rewards.*`` tables and the items they give. Read only
for now: unlocking needs account-file writes in the core. No Tk here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from nms_save_vault.core import api

from .edits import Edit, EditError
from .gamedata import GameData, GameDataError, leftovers


@dataclass(frozen=True)
class Kind:
    title: str
    unlocked: str              # the account's list
    claimed: str | None        # the save's list (None: the account's alone)
    table: str


KINDS = {
    "season": Kind("Expedition rewards", "UnlockedSeasonRewards", "RedeemedSeasonRewards",
                   "rewards.season"),
    "twitch": Kind("Twitch drops", "UnlockedTwitchRewards", "RedeemedTwitchRewards",
                   "rewards.twitch"),
    "platform": Kind("Platform rewards", "UnlockedPlatformRewards", "RedeemedPlatformRewards",
                     "rewards.platform"),
    "specials": Kind("Quicksilver items", "UnlockedSpecials", "KnownSpecials",
                     "rewards.specials"),
    "titles": Kind("Titles", "UnlockedTitles", None, "rewards.titles"),
}

#: Unlocks earned in play, not rewards (game data 1.9.0 ``rules.unlocks``; the same page,
#: new kinds): each save knows its own, in the
#: context the game plays, never the account.
PLAY_KINDS = {"appearance": "Appearance parts", "autophage": "Autophage parts",
              "colossus": "Colossus parts", "floats": "Fishing floats", "banners": "Banners",
              "colours": "Freighter colours", "glyphs": "Portal glyphs"}
#: What a save learns besides: the blueprints and refiner
#: recipes it knows, and the words of each race; in the context the game plays, as the in-play
#: unlocks are.
RECIPE_KINDS = {"tech": "Technology", "products": "Products", "parts": "Base parts",
                "legacy": "Legacy base parts", "corvette": "Corvette parts",
                "recipes": "Refiner recipes", "cooking": "Cooking recipes"}
#: Legacy base parts (freighter and planetary bases, all unlocked at once): the game data's two
#: legacy groups, by the words the page's Group column gives them (None: the subgroup's own,
#: Wood, Concrete, Metal). No player can get them in 7.16; the build menu shows one the played
#: part's KnownProducts holds (on the planet: its current Timber, Stone or Alloy twin comes with
#: it at the next load).
LEGACY_GROUPS = {"BASIC_LEGACY": None, "FREIGHT_LEGACY": "Freighter"}
#: Of those, the ones the build menu never shows (no build flag) and the pipes the game drops
#: on load: never written.
LEGACY_NEVER = frozenset({"CORSTAIRS_SPACE", "GARAGE_FREIGHT", "NPCFRIGTERM",
                          *(f"S_CONTAINER{i}" for i in range(10)), "PIPESHAPE",
                          "CURVEPIPESHAPE"})
LEGACY_SOURCE = "no longer in the game"
#: A line the Unlocks page adds under a kind picked (what Learn all brings
#: besides, said before it is pressed).
KIND_NOTES = {"legacy": "At the next load the game adds each planet part's current Timber, "
                        "Stone or Alloy twin too: the Anomaly then shows it bought."}

def player_name(root: dict, place, platform: str) -> str | None:
    """The name of the player of the save ``root`` at ``place`` (``platform``: "steam", "gog"
    or "xbox"), for a title's %NAME%: the one its own records carry (core api.player_name),
    else the one another save of its folder carries (a folder is one account: one player). A
    save where nothing yet carries the player's name (every discovery and base in it someone
    else's) shows it too (the titles of a GOG save once stopped showing the
    character's name). Who owns what is the core's to read (it refuses ownership data), so
    the saves are not compared. Shown only, kept nowhere; None when no save names them."""
    try:
        name = api.player_name(root, platform)
    except (ValueError, TypeError):
        return None
    if name:
        return name
    try:
        slots = api.scan_save_dir(place.folder).slots
    except (OSError, ValueError):
        return None
    for number, slot in sorted(slots.items()):
        if number == place.slot or slot.newest is None:
            continue
        try:
            name = api.player_name(api.read_member(slot.newest).root, platform)
        except (OSError, ValueError, TypeError, api.SaveDecodeError):
            continue
        if name:
            return name
    return None


def _twins(data: GameData | None) -> dict[str, set[str]]:
    """Each current part a retired one brings back at every load (items.retired: ConvertID
    with AddNewRecipe), by the current part's id: the retired ids."""
    if data is None:
        return {}
    try:
        retired = data.table("items.retired")
    except GameDataError:
        return {}
    out: dict[str, set[str]] = {}
    for rid, record in retired.items():
        game = (record or {}).get("game") if isinstance(record, dict) else None
        if isinstance(game, dict) and game.get("AddNewRecipe") and game.get("ConvertID"):
            out.setdefault(str(game["ConvertID"]), set()).add(rid)
    return out
#: What a technology fits, by its game Category, as the page groups them (all Minotaur
#: tech together, all spaceship tech together, all suit tech together).
TECH_TARGETS = {"Suit": "Exosuit", "Weapon": "Multi-tool", "Ship": "Starship",
                "AllShips": "Starship", "AllShipsExceptAlien": "Starship",
                "AlienShip": "Living ship", "RobotShip": "Sentinel ship",
                "Exocraft": "Exocraft", "AllVehicles": "Exocraft", "Mech": "Minotaur",
                "Submarine": "Nautilon", "Colossus": "Colossus", "Freighter": "Freighter",
                "Corvette": "Corvette", "Maintenance": "Maintenance"}
#: The races that have words, as the page lists them (from the game data).
WORD_KINDS = {"words/gek": "Gek words", "words/korvax": "Korvax words",
              "words/vykeen": "Vy'keen words", "words/atlas": "Atlas words",
              "words/autophage": "Autophage words"}
#: The game data's race of a word group (``rules.words`` ``race``) -> its kind.
WORD_RACES = {"Traders": "words/gek", "Explorers": "words/korvax", "Warriors": "words/vykeen",
              "Atlas": "words/atlas", "Builders": "words/autophage"}
#: A kind's flag in a KnownWordGroups entry's ``Races`` (the game's GcAlienRace order, response
#: 66: 0 Gek, 1 Vy'keen, 2 Korvax, 4 Atlas, 8 Autophage), of :data:`RACES` flags.
WORD_FLAG = {"words/gek": 0, "words/vykeen": 1, "words/korvax": 2, "words/atlas": 4,
             "words/autophage": 8}
RACES = 9
WORD_LIST = "KnownWordGroups"
#: The game's word counts in the save's GLOBAL_STATS, as its learn function sets them (response
#: 66 1.1): every entry, and the entries of a race's flag (Atlas has none).
WORDS_STAT = "WORDS_LEARNT"
WORD_STATS = {0: "TWORDS_LEARNT", 1: "WWORDS_LEARNT", 2: "EWORDS_LEARNT", 8: "BWORDS_LEARNT"}
#: The lists a recipe kind is learned into, and ``rules.learnable``'s kinds by the page's.
LEARN_LISTS = ("KnownTech", "KnownProducts", "KnownRefinerRecipes")
_LEARN_KIND = {"technology": "tech", "product": "products", "customisation": "products",
               "basepart": "parts", "refiner": "recipes", "cooking": "cooking"}
#: The page's groups of kinds, in its order (the Unlocks page, reorganised):
#: (key, as listed, its kinds). Only the first is the account's.
GROUPS = (("account", "Rewards (account)", tuple(KINDS)),
          ("play", "In play (this save)", tuple(PLAY_KINDS)),
          ("recipes", "Recipes (this save)", tuple(RECIPE_KINDS)),
          ("words", "Words (this save)", tuple(WORD_KINDS)))


def in_save(kind: str) -> bool:
    """Whether an unlock of ``kind`` is learned in the save (not the account's reward)."""
    return kind not in KINDS


def learned(kind: str) -> bool:
    """Whether the game learns ``kind`` (a blueprint, a recipe, a word, a portal glyph) rather
    than unlocks it (a reward, an in-play part): the page says "Learn" for it."""
    return kind in RECIPE_KINDS or kind in WORD_KINDS or kind == "glyphs"


#: The 16 portal glyphs, among the unlocks:
#: the bits of the save's KnownPortalRunes in the context the game plays, glyph n in bit n-1.
#: They come from the save, whatever the game data; known words come later.
GLYPHS = 16
GLYPH_LIST = "KnownPortalRunes"
#: Whether an in-play unlock may be written: yes since an in-game check of one: Casing of the
#: Hunt added to a save's KnownSpecials was offered in the appearance modifier, and the game
#: kept it when it saved.
IN_PLAY_WRITES = True

CLAIMABLE = "Free to claim in the game"
CLAIMED = "Claimed in this save"
OWNED = "Owned in this save"
UNLOCKED = "Unlocked for the account"
LOCKED = "Not unlocked"
#: In the save's Redeemed* list, though the account never unlocked it: the game adds a Twitch
#: drop's id there itself when the save owns the same item from elsewhere (a Quicksilver item,
#: an expedition reward), and an expedition or platform reward can be listed so too.
CLAIMED_NOT_UNLOCKED = "Not unlocked; listed as claimed in this save"
#: A Quicksilver item in the save's KnownSpecials the account's UnlockedSpecials lacks.
OWNED_NOT_UNLOCKED = "Not unlocked; owned in this save"
#: Not unlocked, with an unlock held: written by Apply All Changes.
PENDING = "Unlock pending"
#: Known, with a Forget held: written by Apply All Changes.
FORGET_PENDING = "Forget pending"
KNOWN = "Known in this save"
#: The title the save uses, in the part of it the game plays.
IN_USE = "This save's title"
#: A title the account holds whose items the save's played part was never given (the game
#: gives them only with its own unlock).
ITEMS_MISSING = "Unlocked; its items not in this save"
ITEMS_MISSING_IN_USE = "This save's title; its items not in this save"
UNKNOWN = "Not known in this save"


@dataclass(frozen=True)
class Reward:
    kind: str
    id: str
    name: str
    unlocked: bool             # the account has it; an in-play unlock: the save knows it
    claimed: bool | None       # the save has it (None: no save, or the account's alone)
    list: str | None = None    # an in-play unlock: the save's list that records it
    source: str = ""           # an in-play unlock: where the game hands it out
    # its item's icon (a glyph: its tablet); None for a title or an item without one
    icon: Path | None = field(default=None, compare=False)
    # the page's Group column: what a technology fits, a product's or a base part's subtitle,
    # a corvette part's category, a word's topics
    group: str = field(default="", compare=False)
    # the same unlock's other ids, learned with it: a corvette part's other rotations
    # (unlocking or learning them is always one step for all rotations)
    more: tuple = field(default=(), compare=False)
    # its name without the player's, for what is kept (a change's words, the changes log, the
    # vault's journal): the player's name is shown, never kept (core api.player_name); empty:
    # its name
    plain: str = field(default="", compare=False)
    # an in-play special the account's UnlockedSpecials holds: the game offers it in every
    # save of the account
    account: bool = field(default=False, compare=False)
    # on an expedition, an id its milestones name or its missions test: listed, and learned
    # only after the strongest warning (GGF 2026-12-25, in place of P41's hiding it)
    milestone: bool = field(default=False, compare=False)

    @property
    def claimable(self) -> bool:
        return self.unlocked and self.claimed is False

    @property
    def status(self) -> str:
        if in_save(self.kind):                  # every kind a save learns
            return KNOWN if self.unlocked else UNKNOWN
        if self.claimed:
            if self.kind == "specials":
                return OWNED if self.unlocked else OWNED_NOT_UNLOCKED
            return CLAIMED if self.unlocked else CLAIMED_NOT_UNLOCKED
        if not self.unlocked:
            return LOCKED
        return CLAIMABLE if self.claimed is False else UNLOCKED


def kind_title(kind: str) -> str:
    """A kind's name as the page lists it."""
    if kind in KINDS:
        return KINDS[kind].title
    return {**PLAY_KINDS, **RECIPE_KINDS, **WORD_KINDS}.get(kind, kind)


def kind_titles() -> list[str]:
    return [kind_title(k) for _key, _title, kinds in GROUPS for k in kinds]


def _ids(node: object, name: str) -> set[str]:
    return {v.lstrip("^") for v in api.items(node, name) if isinstance(v, str)}


def with_name(text: str, player: str | None) -> str:
    """A title's words with its %NAME% the player's (the player's name in the selected save),
    the first, as the game fills it; with no name the token goes, and the comma before what is
    left (as the game does), but in the middle of the words "..." marks where it goes (not
    "The of Glass")."""
    if "%NAME%" not in text:
        return text
    if player:
        return text.replace("%NAME%", player, 1)
    head, _token, tail = text.partition("%NAME%")
    if head.strip() and tail.strip(" ,"):
        return f"{head.rstrip()} ... {tail.lstrip()}"
    return " ".join((head + tail).split()).strip(" ,") or text


def title_words(data: GameData, rid: str, record: dict, player: str | None = None) -> str:
    """A title's words, the player's name in them (none: as :func:`with_name` leaves them)."""
    return with_name(data.text(record.get("name_id")) or rid, player)


def _named(data: GameData, kind: str, rid: str, record: dict,
           player: str | None = None) -> tuple[str, Path | None]:
    """A reward's name and its item's icon (a title: its words, the player's name in them, no
    icon)."""
    if kind == "titles":
        return title_words(data, rid, record, player), None
    found = data.item(str(record.get("item") or rid))
    return (found.name, found.icon) if found is not None else (rid, None)


def titles_of(data: GameData, account: dict | None, player: str | None = None) -> list[Reward]:
    """Every title of the game data, in its order, with whether ``account`` (the decoded
    account file; None: not read) unlocked it, its words with ``player``'s name."""
    kind = KINDS["titles"]
    try:
        records = data.table(kind.table)
    except GameDataError:
        return []
    settings = api.get(account, "UserSettingsData") if account is not None else None
    unlocked = _ids(settings, kind.unlocked)
    out = []
    for rid, record in records.items():
        record = record if isinstance(record, dict) else {}
        name = title_words(data, rid, record, player)
        plain = title_words(data, rid, record) if player else ""
        out.append(Reward("titles", rid, name, rid in unlocked, None,
                          source=_expeditions(data, record), plain=plain if plain != name else ""))
    return out


#: The account's list a platform's special is unlocked in, and the save's it is claimed in
#: (never UnlockedPlatformRewards, whose loader keeps only
#: the platform table's ids).
SPECIALS_UNLOCKED, SPECIALS_KNOWN = "UnlockedSpecials", "KnownSpecials"


def _platform_specials(data: GameData, settings: object) -> list[Reward]:
    """A platform's specials, each once (Platform rewards shows the Xbox
    helmet): what an entitlement gives into KnownSpecials (the X.O. Suit), unlocked
    for the account in its UnlockedSpecials, which offers it in every save (nothing to claim);
    with ``list`` naming that account list. A technology one has no account list: not
    listed."""
    try:
        records = data.table("rewards.entitlement")
    except GameDataError:
        return []
    unlocked = _ids(settings, SPECIALS_UNLOCKED)
    out, seen = [], set()
    for record in records.values():
        item = record.get("item") if isinstance(record, dict) else None
        if record.get("list") != SPECIALS_KNOWN or not isinstance(item, str) or item in seen \
                or record.get("pc"):
            continue
        seen.add(item)
        found = data.item(item)
        lists = " ".join(str(x) for x in record.get("lists") or ())
        # the account's alone: nothing sells it, the account's set offers it in every save
        # (it once read "Free to claim in the game")
        out.append(Reward("platform", item, found.name if found is not None else item,
                          item in unlocked, None,
                          list=SPECIALS_UNLOCKED, source="Xbox" if "xbox" in lists else "",
                          icon=found.icon if found is not None else None,
                          group=_reward_type(data, found)))
    return out


def _expeditions(data: GameData, record: dict) -> str:
    """The expeditions a reward comes from, as the game numbers and names them ("20: Breach");
    "" for none."""
    out = []
    for e in record.get("expeditions") or ():
        # the expedition's own number, not its season's ("Our Journey Continues" is
        # expedition number 23, season 47)
        n = e.get("expedition") if isinstance(e, dict) else None
        if not isinstance(n, int) or isinstance(n, bool):
            n = e.get("season_number") if isinstance(e, dict) else None
        if isinstance(n, int) and not isinstance(n, bool):
            name = data.text(e.get("name_id")) if e.get("name_id") else ""
            out.append(f"{n}: {name}" if name and name != e.get("name_id") else str(n))
    return ", ".join(out)


def expedition_words(data: GameData, season: object) -> str:
    """The expedition of the season ``season`` as the game numbers and names it ("21
    (Remnant)": the expedition's own number, not its season's); "of season
    N" when the game data does not say."""
    try:
        table = data.table(KINDS["season"].table)
    except GameDataError:
        table = {}
    for record in table.values():
        for e in (record.get("expeditions") or ()) if isinstance(record, dict) else ():
            n = e.get("expedition") if isinstance(e, dict) else None
            if e.get("season_number") == season and isinstance(n, int)                     and not isinstance(n, bool):
                name = data.text(e.get("name_id")) if e.get("name_id") else ""
                return f"{n} ({name})" if name and name != e.get("name_id") else str(n)
    return f"of season {season}"


def _reward_type(data: GameData, found) -> str:
    """What a reward is, to group by: a corvette part is a Corvette module; else what the game
    shows under its name ("Decoration", "Unlockable Helmet")."""
    if found is None:
        return ""
    if str(_game(data, found).get("CorvettePartCategory") or "None") != "None":
        return "Corvette module"
    return _subtitle(data, found)


def rewards_of(data: GameData, account: dict | None, psd: object | None, *,
               play_psd: object | None = None, expedition: bool = False,
               player: str | None = None, season: frozenset = frozenset(),
               drops: frozenset = frozenset()) -> list[Reward]:
    """Every reward the game data names, with whether ``account`` (the decoded account file,
    :func:`api.read_account`) unlocked it and ``psd`` (a save's PlayerStateData; None: no
    save) claimed it, in the game data's order by kind; then every unlock earned in play
    (:data:`PLAY_KINDS`), with whether ``play_psd`` (the PlayerStateData of the context the
    game plays; default ``psd``) knows it; then what a save learns (:data:`RECIPE_KINDS`, on
    an ``expedition`` what its missions test and what its ``season``'s milestones name
    (knowledge.season_milestone_ids) marked ``milestone``, and what the season ``drops`` on
    every load left out; and :data:`WORD_KINDS`)."""
    settings = api.get(account, "UserSettingsData") if account is not None else None
    out = []
    dropped = leftovers(data)
    for kind, k in KINDS.items():
        try:
            records = data.table(k.table)
        except GameDataError:
            continue
        unlocked = _ids(settings, k.unlocked)
        claimed = _ids(psd, k.claimed) if (psd is not None and k.claimed) else None
        for rid, record in records.items():
            record = record if isinstance(record, dict) else {}
            if kind != "titles" and str(record.get("item") or rid).lstrip("^") in dropped:
                continue                    # a developer leftover: never listed
            name, icon = _named(data, kind, rid, record, player)
            plain = _named(data, kind, rid, record)[0] if player and kind == "titles" else ""
            # its expedition and its type, to sort by (the expedition they came from, and
            # the type: the Aeron parts are all Corvette modules, from the Breach expedition)
            found = None if kind == "titles" else data.item(str(record.get("item") or rid))
            out.append(Reward(kind, rid, name, rid in unlocked,
                              None if claimed is None else rid in claimed, icon=icon,
                              source=_expeditions(data, record), group=_reward_type(data, found),
                              plain=plain if plain != name else ""))
        if kind == "platform":
            out += _platform_specials(data, settings)
    play = play_psd if play_psd is not None else psd
    found = in_play(data, play, account=_ids(settings, SPECIALS_UNLOCKED))
    # an in-play unlock is listed once, in its own kind
    skip = {r.id for r in found} | (set(drops) if expedition else set())
    return out + found + learnables(data, play, expedition=expedition, skip=skip,
                                    milestones=season if expedition else frozenset()) \
        + words_of(data, play)


def _unlock_records(data: GameData) -> dict:
    try:
        records = data.table("rules.unlocks")
    except GameDataError:
        return {}
    return records if isinstance(records, dict) else {}


def never_written(data: GameData | None) -> set[str]:
    """The ids the game data says never to write (no source in the game, or hidden and an
    entitlement's alone)."""
    if data is None:
        return set()
    return {rid for rid, r in _unlock_records(data).items()
            if isinstance(r, dict) and r.get("never_write")}


def _play_kind(record: dict) -> str:
    """Which of :data:`PLAY_KINDS` an unlock is, from what it unlocks and where it comes from."""
    unlocks = [u for u in record.get("unlocks") or () if isinstance(u, dict)]
    kinds = {u.get("kind") for u in unlocks}
    places = {p for u in unlocks for p in (u.get("places") or ()) if isinstance(p, str)}
    if "banner" in kinds:
        return "banners"
    if "colour" in kinds:
        return "colours"
    if "Vehicle_Truck" in places or any("VEHICLE" in str(u.get("texture_options") or "")
                                        for u in unlocks):
        return "colossus"
    if "FishingRod" in places:
        return "floats"
    if any(isinstance(s, dict) and s.get("type") == "shop" and s.get("id") == "BuilderShop"
           for s in record.get("sources") or ()):
        return "autophage"
    return "appearance"


#: The shops that sell an unlock, by the game's name for them.
_SHOPS = {"BuilderShop": "Autophage trader", "Scrap": "Scrap dealer"}


def _source_text(data: GameData, sources: object) -> str:
    """Where the game hands an unlock out, in a few words: a shop, a title, the Anomaly, a
    mission, a reward."""
    sources = [s for s in sources or () if isinstance(s, dict)] if isinstance(sources, list) else []
    for wanted in ("shop", "title", "tree", "mission", "reward"):
        found = next((s for s in sources if s.get("type") == wanted), None)
        if found is None:
            continue
        if wanted == "shop":
            return _SHOPS.get(str(found.get("id")), "A shop")
        if wanted == "title":
            try:
                title = (data.table("rewards.titles").get(str(found.get("id"))) or {})
            except GameDataError:
                title = {}
            name = data.text(title.get("name_id")) if title.get("name_id") else ""
            # the game puts the player's name in for %NAME%: the title's own words here
            words = " ".join(name.replace("%NAME%", " ").split()).strip(" ,")
            return f"Title: {words or found.get('id')}"
        if wanted == "tree":
            return "The Anomaly"
        return "A mission" if wanted == "mission" else "A reward"
    return ""


def in_play(data: GameData, psd: object | None,
            account: set[str] | frozenset = frozenset()) -> list[Reward]:
    """The unlocks earned in play (``rules.unlocks``: not on a reward list, never one never to
    write), each with whether ``psd`` knows it, by kind then name. None with older data."""
    out = []
    for rid, record in _unlock_records(data).items():
        if not isinstance(record, dict) or record.get("rewards_page") or record.get("never_write"):
            continue
        name = record.get("list")
        if name not in ("KnownSpecials", "KnownProducts", "KnownTech"):
            continue
        found = data.item(rid)
        out.append(Reward(_play_kind(record), rid, found.name if found is not None else rid,
                          rid in _ids(psd, name) if psd is not None else False, None,
                          list=name, source=_source_text(data, record.get("sources")),
                          icon=found.icon if found is not None else None,
                          account=name == SPECIALS_KNOWN and rid in account))
    order = list(PLAY_KINDS)
    return sorted(out, key=lambda r: (order.index(r.kind), r.name.casefold())) + \
        glyphs_of(psd, data)


_SOURCES = (("tree", "The Anomaly"), ("reward", "A reward"), ("mission", "A mission"),
            ("season", "An expedition"), ("default", "Known from the start"))


def _legacy(data: GameData, rid: str, record: dict) -> str | None:
    """A legacy base part's Group words ("Wood", "Freighter"), or None for any other record."""
    if rid in LEGACY_NEVER or record.get("kind") != "basepart" \
            or record.get("list") != "KnownProducts":
        return None
    for g in record.get("groups") or [record.get("group") or {}]:
        if isinstance(g, dict) and g.get("id") in LEGACY_GROUPS:
            words = LEGACY_GROUPS[g["id"]]
            if words is None:
                name = data.text(g.get("subgroup_name")) if g.get("subgroup_name") else ""
                words = name.title() if name and name != g.get("subgroup_name") else "Legacy"
            return words
    return None


def _learn_source(record: dict) -> str:
    sources = record.get("sources") or ()
    return next((words for key, words in _SOURCES if key in sources), "")


def _learnable(data: GameData) -> dict:
    try:
        records = data.table("rules.learnable")
    except GameDataError:
        return {}
    return records if isinstance(records, dict) else {}


def learnables(data: GameData, psd: object | None, *, expedition: bool = False,
               skip: set[str] | frozenset = frozenset(),
               milestones: set[str] | frozenset = frozenset()) -> list[Reward]:
    """What a save may learn (``rules.learnable``, learnable; and the legacy base parts), by
    :data:`RECIPE_KINDS`, each with whether ``psd`` knows it: technology and products
    by their names, a base part (of items.basepart, or a product of Type BuildingPart) apart, a
    recipe by what it makes. On an ``expedition`` one an expedition mission tests, or one of
    ``milestones``, is marked ``milestone``; none of ``skip``, and never a developer leftover (:func:`gamedata.leftovers`), a rotation of a
    listed part either. None with older game data."""
    from .knowledge import part_test
    part = part_test(data)
    skip = set(skip) | leftovers(data)
    known: dict[str, set[str]] = {}
    out = []
    rotations: dict[str, list] = {}                     # a part's, by its head (or name)
    for rid, record in _learnable(data).items():
        if not isinstance(record, dict) or rid.startswith("_") or rid in skip:
            continue
        old = _legacy(data, rid, record)
        if old is not None:                 # a legacy base part: its own kind
            if "KnownProducts" not in known:
                known["KnownProducts"] = _ids(psd, "KnownProducts") if psd is not None else set()
            found = data.item(rid, "Product")
            out.append(Reward("legacy", rid, found.name if found is not None else rid,
                              rid in known["KnownProducts"], None, list="KnownProducts",
                              source=LEGACY_SOURCE,
                              icon=found.icon if found is not None else None, group=old))
            continue
        if not record.get("learnable"):
            continue
        kind, name = _LEARN_KIND.get(record.get("kind")), record.get("list")
        if kind is None or name not in LEARN_LISTS:
            continue
        marked = rid in milestones or bool(expedition and record.get("season_missions"))
        if kind == "products" and part is not None and part(rid):
            kind = "parts"
        if kind in ("recipes", "cooking"):
            found = data.item(str(record.get("result") or ""))
            called, source = _recipe_words(data, record, kind,
                                           found.name if found is not None else rid)
            group = _subtitle(data, found)              # by what it makes
        else:
            found = data.item(rid, "Technology" if kind == "tech" else "Product")
            called = found.name if found is not None else rid
            source = _learn_source(record)
            game = _game(data, found)
            corvette = str(game.get("CorvettePartCategory") or "None")
            if kind == "tech":
                category = str(game.get("Category") or "")
                group = TECH_TARGETS.get(category, category)
            elif kind == "parts" and corvette != "None":   # their own kind
                kind, group = "corvette", corvette
            else:
                group = _subtitle(data, found)
        if name not in known:
            known[name] = _ids(psd, name) if psd is not None else set()
        row = Reward(kind, rid, called, rid in known[name], None, list=name, source=source,
                     icon=found.icon if found is not None else None, group=group,
                     milestone=marked)
        if (kind == "parts" and "variant_of" in record) or kind == "corvette":
            # its rotations and flips: one row
            rotations.setdefault(_variant_key(rid, record, called), []).append(row)
        else:
            out.append(row)
    for key, rows in rotations.items():
        rows.sort(key=lambda r: _head_first(key, r.id))
        first = rows[0]
        groups = list(dict.fromkeys(g.strip() for r in rows for g in r.group.split(",")
                                    if g.strip()))
        out.append(replace(first, unlocked=all(r.unlocked for r in rows),
                           more=tuple(r.id for r in rows[1:]), group=", ".join(groups),
                           milestone=any(r.milestone for r in rows)))
    order = list(RECIPE_KINDS)
    return sorted(out, key=lambda r: (order.index(r.kind), r.name.casefold(), r.id))


def _variant_key(rid: str, record: dict, name: str) -> str:
    """What ties a base part's rotations and flips into one: the game's own tie (the head and
    its variants; a GroupID alone ties nothing); with older game data, the name alone."""
    if "variant_of" in record:
        return record.get("variant_of") or rid
    return name


def _head_first(key: str, rid: str) -> tuple:
    return rid != key, rid


#: Ways the game places a corvette part without it being known: a rotation or flip of an
#: obtainable head, and the mirror twin it places for the other side.
_PLACED_BY_GAME = frozenset({"variant", "mirror"})


def _obtainable(record: dict) -> bool:
    """Whether a player can place a corvette part by a path of its own (the game data's
    ``obtainable`` and ``obtain_via``; withdrawn and unreleased parts have none). Without
    those fields (older game data): every part."""
    if record.get("obtainable") is None:
        return True
    return record["obtainable"] is True and bool(set(record.get("obtain_via") or ())
                                                 - _PLACED_BY_GAME)


def one_per_part(data: GameData, ids) -> list[str]:
    """Of corvette part ``ids``, the ones a player can obtain (:func:`_obtainable`), one per
    part, the one the Unlocks page lists it by: its learnable row's (:func:`learnables`), else
    the head of its rotations and flips."""
    listed = {r.id for r in learnables(data, None) if r.kind == "corvette"}
    table = _learnable(data)
    groups: dict[str, list[str]] = {}
    for rid in ids:
        record = table.get(rid)
        record = record if isinstance(record, dict) else {}
        if not _obtainable(record):
            continue
        found = data.item(rid, "Product")
        name = found.name if found is not None else rid
        groups.setdefault(_variant_key(rid, record, name), []).append(rid)
    out = []
    for key, members in groups.items():
        members.sort(key=lambda rid: (rid not in listed, _head_first(key, rid)))
        out.append(members[0])
    return out


def _game(data: GameData, found) -> dict:
    """An item's record as the game has it (its table's ``game``); {} without one."""
    if found is None:
        return {}
    try:
        record = data.table(found.table).get(found.id) or {}
    except GameDataError:
        return {}
    game = record.get("game") if isinstance(record, dict) else None
    return game if isinstance(game, dict) else {}


def _subtitle(data: GameData, found) -> str:
    """What the game shows under an item's name ("Alloy Metal", "Decoration"); "" for none."""
    sub = _game(data, found).get("Subtitle")
    text = data.text(sub) if isinstance(sub, str) and sub else ""
    return "" if text == sub else text


def _recipe_words(data: GameData, record: dict, kind: str, made: str) -> tuple[str, str]:
    """A recipe's name and its From words: what it makes, then its own name (names alone
    repeat, 26 refiner recipes make Sodium Nitrate); its
    ingredients ("2 Oxygen + 1 Metal Plating"), which no two recipes of a kind share. With
    older game data: what it makes, and where and how many ingredients."""
    own = record.get("name")
    text = data.text(own) if isinstance(own, str) and own else ""
    name = f"{made} ({text})" if text and text not in (own, made) else made
    parts = []
    for got in record.get("ingredients") or ():
        if isinstance(got, dict) and isinstance(got.get("id"), str):
            item = data.item(got["id"])
            parts.append(f"{got.get('amount', 1)} {item.name if item is not None else got['id']}")
    if parts:
        return name, " + ".join(parts)
    n = record.get("inputs")
    where = "Refiner" if kind == "recipes" else "Nutrient processor"
    return name, f"{where}, {n} input{'s' if n != 1 else ''}" if isinstance(n, int) else where


def _words_table(data: GameData) -> dict:
    try:
        records = data.table("rules.words")
    except GameDataError:
        return {}
    return records if isinstance(records, dict) else {}


def _word_flags(psd: object | None) -> dict[str, list]:
    """The save's KnownWordGroups: each group (without its ``^``) -> its Races flags, of
    every entry of it."""
    out: dict[str, list] = {}
    for entry in api.items(psd, WORD_LIST) if psd is not None else ():
        group, races = api.get(entry, "Group"), api.items(entry, "Races")
        if not isinstance(group, str):
            continue
        had = out.get(group.lstrip("^"), [])
        out[group.lstrip("^")] = [a is True or b is True for a, b in
                                  zip(had + [False] * len(races), races + [False] * len(had))]
    return out


def words_of(data: GameData, psd: object | None) -> list[Reward]:
    """Every word group the game's rewards can teach (``rules.words``, learnable: response
    66), by race (:data:`WORD_KINDS`), named by its first word, each with whether ``psd`` knows
    it: its entry has the race's flag. None with older game data."""
    known = _word_flags(psd)
    out = []
    for gid, record in _words_table(data).items():
        if not isinstance(record, dict) or gid.startswith("_") or not record.get("learnable"):
            continue
        kind = WORD_RACES.get(record.get("race"))
        if kind is None:
            continue
        words = (record.get("words") or {}).get(record.get("race")) or []
        first = words[0].get("text") if words and isinstance(words[0], dict) else None
        text = data.text(first) if isinstance(first, str) else gid
        flags = known.get(gid, [])
        flag = WORD_FLAG[kind]
        topics = ", ".join(str(c).capitalize() for c in record.get("categories") or ())
        out.append(Reward(kind, gid, text[:1].upper() + text[1:],
                          flag < len(flags) and flags[flag], None, list=WORD_LIST, group=topics))
    order = list(WORD_KINDS)
    return sorted(out, key=lambda r: (order.index(r.kind), r.name.casefold(), r.id))


def _bits(psd: object) -> int:
    held = api.get(psd, GLYPH_LIST) if psd is not None else None
    return held if isinstance(held, int) and not isinstance(held, bool) and held >= 0 else 0


def glyph_index(rid: str) -> int | None:
    """The bit of KnownPortalRunes a glyph's id names (``GLYPH1`` is bit 0); None for any
    other id."""
    if rid.startswith("GLYPH") and rid[5:].isascii() and rid[5:].isdigit() and 1 <= int(rid[5:]) <= GLYPHS:
        return int(rid[5:]) - 1
    return None


#: The game data's glyph table (game data 1.11.0): key "0".."15", the bit.
GLYPH_TABLE = "assets.portal_glyphs"


def glyph_icon(data: GameData | None, rid: str) -> Path | None:
    """The stone tablet the game's dial pad shows for the glyph ``rid`` (``alt_icon``; the
    plain glyph is thin white lines on nothing, unseen on a light page); None without one."""
    n = glyph_index(rid)
    if data is None or n is None:
        return None
    try:
        record = data.table(GLYPH_TABLE).get(str(n))
    except (OSError, ValueError):               # GameDataError too
        return None
    icon = record.get("alt_icon") if isinstance(record, dict) else None
    if not isinstance(icon, str) or not icon:
        return None
    path = data.root / "icons" / "128" / f"{icon}.png"
    return path if path.is_file() else None


def glyphs_of(psd: object | None, data: GameData | None = None) -> list[Reward]:
    """The 16 portal glyphs, in order, each with whether ``psd`` knows it (and its tablet, from
    ``data``)."""
    bits = _bits(psd)
    return [Reward("glyphs", f"GLYPH{n + 1}", f"Glyph {n + 1}", bool(bits >> n & 1), None,
                   list=GLYPH_LIST, icon=glyph_icon(data, f"GLYPH{n + 1}"))
            for n in range(GLYPHS)]


def learn(root: dict, chosen: list[Reward], data: GameData | None = None, *,
          milestones_ok: bool = False) -> Edit:
    """The edit that unlocks the in-play ``chosen`` in the save ``root``: each id once, into
    its list of the context the game plays. Into an expedition: never an id the season drops
    on every load; an id its milestones name only when ``milestones_ok`` (the user ticked the
    strongest warning, GGF 2026-12-25), else left out; no word counts written, and the
    warning asked first. Raises :class:`EditError` for one never to write, or when the save
    knows every one already."""
    from . import knowledge, travel
    never = never_written(data)
    # every kind a save learns, not only the in-play unlocks; a recipe or a word
    # only as the game data allows
    # every id of a row, a corvette part's other rotations too
    if any(i in never or not in_save(r.kind) or not r.list or not _may_learn(data, r, i)
           for r in chosen for i in (r.id, *r.more)):
        raise EditError("Savecraft does not write that one: the game hands it out outside the "
                        "game data, or only through an entitlement.")
    away = travel.active_context(root) == "expedition"
    outer = "ExpeditionContext" if away else "BaseContext"
    psd = api.get(root, outer, "PlayerStateData")
    if not isinstance(psd, dict):
        raise EditError("This save has no player state to unlock in.")
    season = (knowledge.season_drop_ids(root) | (frozenset() if milestones_ok
                                                 else knowledge.season_milestone_ids(root))) \
        if away else frozenset()
    left_out = False
    added: dict[str, list[str]] = {}
    names = []
    bits = new_bits = _bits(psd)
    words: list[tuple[str, int]] = []
    have: dict[str, set[str]] = {}
    flags = _word_flags(psd) if any(r.list == WORD_LIST for r in chosen) else {}   # read once
    for r in chosen:
        if r.list == WORD_LIST:                     # a word: its race's flag
            flag = WORD_FLAG[r.kind]
            has = flags.get(r.id, [])
            if not (flag < len(has) and has[flag]) and (r.id, flag) not in words:
                words.append((r.id, flag))
                names.append(r.name)
            continue
        if r.list == GLYPH_LIST:                    # a portal glyph: its bit
            n = glyph_index(r.id)
            if n is None:
                raise EditError("That is not one of the 16 portal glyphs.")
            if not new_bits >> n & 1:
                new_bits |= 1 << n
                names.append(r.name)
            continue
        if r.list not in have:                      # each list read once
            have[r.list] = _ids(psd, r.list)
        # the unlock's ids, a corvette part's every rotation
        ids = [i for i in dict.fromkeys((r.id, *r.more))
               if i not in have[r.list] and i not in added.get(r.list, ())]
        if season and any(i in season for i in ids):    # the expedition's own
            ids, left_out = [i for i in ids if i not in season], True
        if not ids:
            continue
        added.setdefault(r.list, []).extend(ids)
        names.append(r.name)
    if not names:
        if left_out:
            raise EditError(SEASON_LEFT_OUT)
        raise EditError("This save knows those already.")
    changes = []
    if new_bits != bits:
        if isinstance(api.get(psd, GLYPH_LIST), int):
            changes.append(api.Replace((outer, "PlayerStateData", GLYPH_LIST), api.dumps(new_bits)))
        else:
            changes.append(api.AddMember((outer, "PlayerStateData"), GLYPH_LIST,
                                         api.dumps(new_bits)))
    for name, ids in added.items():
        held = api.get(psd, name)
        new = [f"^{i}" for i in ids]
        if isinstance(held, list):
            changes.append(api.Replace((outer, "PlayerStateData", name),
                                       api.dumps(list(held) + new)))
        else:
            changes.append(api.AddMember((outer, "PlayerStateData"), name, api.dumps(new)))
    if words:
        # never an expedition's word counts (its word milestones and end bonus at once)
        changes += _learn_words(psd, (outer, "PlayerStateData"), words, stats=not away)
    n = len(names)
    shown = ", ".join(names[:5]) + (f" and {n - 5} more" if n > 5 else "")
    noun = "word" if all(r.list == WORD_LIST for r in chosen) else "item"
    # what Learn teaches here comes from the game data, not from a main game
    warning = knowledge.expedition_warning(_learn_kinds(chosen), from_main=False) \
        if away else ""
    return Edit(f"unlock {n} {noun}{'s' if n != 1 else ''} in this save ({shown})", tuple(changes),
                f"{warning}\n\nGo ahead?" if warning else "")


#: Said when all chosen are the expedition's own.
SEASON_LEFT_OUT = ("Savecraft leaves those out of an expedition: its milestones ask you to "
                   "learn them, or it forgets them on every load.")


def _learn_kinds(chosen: list[Reward]) -> set[str]:
    """The Learn window's kinds (knowledge.KINDS) of what ``chosen`` teaches: the expedition
    warning's lines; an in-play unlock is none of them."""
    out = set()
    for r in chosen:
        if r.kind == "tech":
            out.add("tech")
        elif r.kind in ("products", "parts", "corvette", "legacy"):
            out.add("products")
        elif r.kind in ("recipes", "cooking"):
            out.add("recipes")
        elif r.kind in WORD_KINDS:
            out.add("words")
        elif r.kind == "glyphs":
            out.add("glyphs")
    return out


def _may_learn(data: GameData | None, r: Reward, rid: str | None = None) -> bool:
    """Whether the game data lets a save learn ``r`` (its id ``rid``, default its own: a
    recipe or a word); with no game data, or an in-play unlock, yes."""
    if data is None:
        return True
    if r.kind == "legacy":                  # what no player can get in 7.16
        record = _learnable(data).get(rid or r.id)
        return isinstance(record, dict) and _legacy(data, rid or r.id, record) is not None
    if r.kind in RECIPE_KINDS:
        record = _learnable(data).get(rid or r.id)
        return isinstance(record, dict) and bool(record.get("learnable"))
    if r.kind in WORD_KINDS:
        record = _words_table(data).get(r.id)
        return isinstance(record, dict) and bool(record.get("learnable")) \
            and WORD_RACES.get(record.get("race")) == r.kind
    return True


def _named_keys(*names: str) -> list[str]:
    """The keys the save holds the readable field ``names`` by, in order."""
    return list(json.loads(api.dumps_named({n: 0 for n in names})))


def _learn_words(psd: dict, where: tuple, words: list[tuple[str, int]], *,
                 stats: bool = True) -> list:
    """The changes that teach the save (its PlayerStateData ``psd`` at ``where``) the word
    groups ``words`` ((group, race flag)), as the game's learn function does: the flag set on
    the group's entry, or a new entry with that flag alone; then, with ``stats``, its word
    counts in GLOBAL_STATS. Every other entry is kept, a group the game data no longer has
    too."""
    group_key, races_key = _named_keys("Group", "Races")
    held = api.get(psd, WORD_LIST)
    entries = [dict(e) if isinstance(e, dict) else e for e in held] \
        if isinstance(held, list) else []
    at = {}
    for i, e in enumerate(entries):
        group = api.get(e, "Group") if isinstance(e, dict) else None
        if isinstance(group, str):
            at.setdefault(group.lstrip("^"), i)
    for group, flag in words:
        if group in at:
            e = entries[at[group]]
            races = list(api.items(e, "Races"))
            races += [False] * (RACES - len(races))
            races[flag] = True
            entries[at[group]] = {**{k: v for k, v in e.items()
                                     if k != races_key}, races_key: races}
        else:
            races = [False] * RACES
            races[flag] = True
            entries.append({group_key: f"^{group}", races_key: races})
            at[group] = len(entries) - 1
    changes = [api.Replace(where + (WORD_LIST,), api.dumps(entries)) if isinstance(held, list)
               else api.AddMember(where, WORD_LIST, api.dumps(entries))]
    return changes + (_word_stats(psd, where, entries) if stats else [])


def _word_stats(psd: dict, where: tuple, entries: list) -> list:
    """The changes that set the game's word counts of GLOBAL_STATS to ``entries`` (the
    KnownWordGroups as written): WORDS_LEARNT every entry, each race's stat the entries with
    its flag; a stat the group lacks added in its stats' shape; PLANET_STATS never touched.
    None when the save has no GLOBAL_STATS."""
    def flags(e) -> list:
        return api.items(e, "Races") if isinstance(e, dict) else []
    counts = {WORDS_STAT: len(entries)}
    for flag, stat in WORD_STATS.items():
        counts[stat] = sum(1 for e in entries if flag < len(flags(e)) and flags(e)[flag] is True)
    groups = api.items(psd, "Stats")
    gi = next((i for i, g in enumerate(groups) if api.get(g, "GroupId") == "^GLOBAL_STATS"), None)
    if gi is None:
        return []
    stats = api.items(groups[gi], "Stats")
    at = where + ("Stats", gi, "Stats")
    have = {api.get(s, "Id"): i for i, s in enumerate(stats)}
    value_key = _named_keys("Value")[0]
    changes, made, missing = [], list(stats), []
    for stat, n in counts.items():
        value = api.dumps_named({"IntValue": n}) if n else api.dumps({})
        i = have.get(f"^{stat}")
        if i is None:
            if n:
                missing.append(json.loads(api.dumps_named(
                    {"Id": f"^{stat}", "Value": {"IntValue": n}})))
            continue
        if (api.get(stats[i], "Value", "IntValue") or 0) != n:
            changes.append(api.Replace(at + (i, "Value"), value))
            made[i] = {**stats[i], value_key: json.loads(value)}
    if missing:
        # a stat the group lacks: the list made again, in one change (each
        # insert names its place in the list as it was, so only the first could go at its end)
        return [api.Replace(at, api.dumps(made + missing))]
    return changes


def is_creative(psd: object) -> bool:
    """Whether the save (its PlayerStateData ``psd``) plays the Creative preset, whose known
    things every load teaches again."""
    return api.get(psd, "DifficultyState", "Preset", "DifficultyPresetType") == "Creative" \
        if isinstance(psd, dict) else False


def _special_techs(data: GameData) -> dict[str, str]:
    """Each technology a special's unlock teaches (a ship trail, a bobblehead) -> the
    special: the game drops the special at load when the save no longer knows it."""
    out = {}
    for sid, record in _unlock_records(data).items():
        for u in (record.get("unlocks") or ()) if isinstance(record, dict) else ():
            if isinstance(u, dict) and isinstance(u.get("tech"), str):
                out.setdefault(u["tech"].lstrip("^"), sid)
    return out


def forget_refused(r: Reward, data: GameData | None, expedition: bool = False,
                   creative: bool = False, known: set[str] | None = None) -> str:
    """Why ``r`` is not forgotten in a save; "" when it can be (right-click offers to forget
    what can be learned): never a reward of the account, nor what every load teaches again (the
    difficulty preset's), nor what its freighter terminal teaches again, nor what a mission
    looks for (on an ``expedition``, an expedition's too), nor a Quicksilver shop part, nor
    (``known``: the ids the played part's KnownProducts holds) a part a known legacy part
    teaches again at every load."""
    if not in_save(r.kind):
        return "A reward is the account's: it is not forgotten in a save."
    if not r.unlocked:
        return "This save does not know it."
    if r.account:
        return "Your account has it: the game offers it in every save."
    if r.list == "KnownTech" and data is not None:
        special = _special_techs(data).get(r.id)
        if special is not None:
            found = data.item(special)
            return (f"Forgetting it takes {found.name if found is not None else special} away "
                    "at the next load.")
    if known and r.list == "KnownProducts":
        twins = _twins(data)
        if any(twins.get(i, set()) & known for i in (r.id, *r.more)):
            return "Its legacy part teaches it again at the next load."
    if r.list in LEARN_LISTS and data is not None:
        learnable = _learnable(data)
        for rid in (r.id, *r.more):
            record = learnable.get(rid)
            if not isinstance(record, dict):
                continue
            sources = record.get("sources") or ()
            if "default" in sources or (creative and "all-known" in sources):
                return "Every load teaches it again."
            if "paired" in sources:
                return "Its freighter terminal teaches it again."
            if record.get("missions") or (expedition and record.get("season_missions")):
                return "A mission looks for it."
            if record.get("reason") == "shop":
                return "The Quicksilver shop sold it: forgotten, it could be neither built nor bought."
    return ""


def forget(root: dict, chosen: list[Reward], data: GameData | None = None) -> Edit:
    """The edit that makes the save ``root`` forget ``chosen`` (in the context the game plays):
    each id out of its list (a part with every rotation), a portal glyph's bit cleared, a
    word's race flag cleared (its entry gone when no flag is left) and the save's word counts
    set again. Raises :class:`EditError` for one :func:`forget_refused` refuses."""
    from . import travel
    outer = "ExpeditionContext" if travel.active_context(root) == "expedition" else "BaseContext"
    psd = api.get(root, outer, "PlayerStateData")
    known = _ids(psd, "KnownProducts") if isinstance(psd, dict) else set()
    for r in chosen:
        why = forget_refused(r, data, outer == "ExpeditionContext", is_creative(psd), known)
        if why:
            raise EditError(why)
    if not isinstance(psd, dict):
        raise EditError("This save has no player state to forget in.")
    where = (outer, "PlayerStateData")
    gone: dict[str, set[str]] = {}
    words: list[tuple[str, int]] = []
    names = []
    bits = new_bits = _bits(psd)
    for r in chosen:
        if r.list == GLYPH_LIST:
            n = glyph_index(r.id)
            if n is not None and new_bits >> n & 1:
                new_bits &= ~(1 << n)
                names.append(r.name)
        elif r.list == WORD_LIST:
            words.append((r.id, WORD_FLAG[r.kind]))
            names.append(r.name)
        elif r.list:
            gone.setdefault(r.list, set()).update((r.id, *r.more))
            names.append(r.name)
    changes = []
    if new_bits != bits:
        changes.append(api.Replace(where + (GLYPH_LIST,), api.dumps(new_bits)))
    for name, ids in gone.items():
        held = api.get(psd, name)
        if isinstance(held, list):
            kept = [v for v in held if not (isinstance(v, str) and v.lstrip("^") in ids)]
            if len(kept) != len(held):
                changes.append(api.Replace(where + (name,), api.dumps(kept)))
    if words:
        changes += _forget_words(psd, where, words)
    if not changes:
        raise EditError("This save does not know those.")
    n = len(names)
    shown = ", ".join(names[:5]) + (f" and {n - 5} more" if n > 5 else "")
    noun = "word" if all(r.list == WORD_LIST for r in chosen) else "item"
    return Edit(f"forget {n} {noun}{'s' if n != 1 else ''} in this save ({shown})",
                tuple(changes))


def _forget_words(psd: dict, where: tuple, words: list[tuple[str, int]]) -> list:
    """The changes that clear each word group's race flag of ``words`` ((group, flag)), an
    entry with no flag left gone, and the save's word counts set again."""
    held = api.get(psd, WORD_LIST)
    if not isinstance(held, list):
        return []
    _group_key, races_key = _named_keys("Group", "Races")
    drop = {}
    for group, flag in words:
        drop.setdefault(group, set()).add(flag)
    entries, changed = [], False
    for e in held:
        group = api.get(e, "Group") if isinstance(e, dict) else None
        flags = drop.get(group.lstrip("^")) if isinstance(group, str) else None
        if not flags:
            entries.append(e)
            continue
        races = [on is True and i not in flags for i, on in enumerate(api.items(e, "Races"))]
        changed = True
        if any(races):
            entries.append({**{k: v for k, v in e.items() if k != races_key}, races_key: races})
    if not changed:
        return []
    return [api.Replace(where + (WORD_LIST,), api.dumps(entries))] + \
        _word_stats(psd, where, entries)


def summary(found: list[Reward]) -> str:
    """What a save can claim and what the account has, in a line."""
    free = sum(r.claimable for r in found)
    have = sum(r.unlocked for r in found if not in_save(r.kind))
    play = [r for r in found if in_save(r.kind)]       # every kind a save learns
    known = sum(r.unlocked for r in play)
    return (f"{free:,} reward{'s' if free != 1 else ''} to claim in the game, "
            f"{have:,} unlocked for the account"
            + (f", {known:,} of {len(play):,} unlocks known in this save" if play else ""))
