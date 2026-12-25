"""Learn from another save (user job 5, "unlock tech and recipes"). No Tk here.

A save learns what another of the user's saves knows and it lacks: technologies
(``KnownTech``), products and base parts (``KnownProducts``: blueprints) and refiner recipes
(``KnownRefinerRecipes``). Every id comes from a save the game itself wrote, so nothing the
game would not teach is taught. Quicksilver items (``KnownSpecials``) are not copied: they are
bought or claimed, not learned (the Rewards page shows them).

The user picks which kinds are learned (everything at once was too coarse): technologies,
products, base parts (apart from products when the game data tells them apart), refiner
recipes, portal glyphs and words.

With the game data, it teaches only what Learn all would (it had upset a beta tester's Artemis
story): a save's lists also hold every item
it ever held, and the ids a story mission looks for or hands out, which end, skip or stall a
mission when known early. Those come only behind "story items too", and then only once every
mission that looks for them is finished in that save. While the Artemis word step is open, no
Gek, Vy'keen or Korvax word is taught (the step waits for words of those races learned in play).

Into an expedition it is a warning, not a
refusal: the running season's milestone items and the ids the season drops are left out, and
the save's word counts are not written there.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from nms_save_vault.core import api

from .edits import Edit, EditError, psd_path

#: What is learned, and how one of each is called.
LISTS = {"KnownTech": ("technology", "technologies"),
         "KnownProducts": ("product or base part", "products and base parts"),
         "KnownRefinerRecipes": ("refiner recipe", "refiner recipes")}


#: The kinds learned, in the order the window lists them, as it names them.
KINDS = {"tech": "Technologies", "products": "Products", "parts": "Base parts",
         "recipes": "Refiner recipes", "glyphs": "Portal glyphs", "words": "Words"}
_KIND_OF_LIST = {"KnownTech": "tech", "KnownRefinerRecipes": "recipes"}
_LIST_OF_KIND = {"tech": "KnownTech", "products": "KnownProducts", "parts": "KnownProducts",
                 "recipes": "KnownRefinerRecipes"}
#: How one and several of a kind are called in the change's question.
_NOUNS = {"tech": ("technology", "technologies"), "products": ("product", "products"),
          "parts": ("base part", "base parts"), "recipes": ("refiner recipe", "refiner recipes"),
          "glyphs": ("portal glyph", "portal glyphs"), "words": ("word", "words")}
#: A base part's test, from the game data: ``part("^BUILDBED")``.
PartTest = Callable[[str], bool]

#: Learning into an expedition is warned about, never refused (nothing breaks and nothing goes
#: back): the window's warning, a line for each kind ticked.
EXPEDITION_HEAD = "Learning into an expedition:"
_BLUEPRINTS = ("tech", "products", "parts")
_EXPEDITION_LINES = (
    (_BLUEPRINTS, "The expedition starts without your main-game blueprints on purpose; this "
                  "gives them back, so its tech progression is skipped."),
    (_BLUEPRINTS, "Milestone steps that say \"learn the blueprint\" will finish at once; you "
                  "still have to build or install the item."),
    (_BLUEPRINTS, "The Space Anomaly's research nodes for these items will show as already "
                  "bought in this expedition."),
    (("words",), "Words: once you learn one more word in game, the word milestones complete "
                 "and the end-of-expedition bonus pays 45 nanites for every word copied."),
    (("glyphs",), "Glyphs: portals work right away, and the expedition's glyph rewards will "
                  "give nothing new."),
    ((), "None of this goes back to your main save when the expedition ends."),
)
#: The lines that name a main game, as they read when what is learned comes from the game data
#: (the Unlocks page's Learn), not from a main game.
_FROM_DATA = {_EXPEDITION_LINES[0][1]: "The expedition starts without blueprints on purpose; "
                                       "learning them here skips its tech progression.",
              _EXPEDITION_LINES[3][1]: _EXPEDITION_LINES[3][1].replace("every word copied",
                                                                       "every word learned here")}


def expedition_warning(chosen: Iterable[str], head: str = EXPEDITION_HEAD, *,
                       from_main: bool = True) -> str:
    """The warning before the kinds ``chosen`` are learned into an expedition: ``head``, then a
    line for each of them that changes something there, then that nothing goes back; "" when
    none is chosen. ``from_main``: what is learned comes from a main game (Learn from another
    save; the warning is only then), else from the game data (the Unlocks page)."""
    chosen = set(chosen)
    if not chosen:
        return ""
    lines = [line if from_main else _FROM_DATA.get(line, line)
             for kinds_, line in _EXPEDITION_LINES if not kinds_ or chosen & set(kinds_)]
    return "\n".join([head, *(f"- {line}" for line in lines)])


#: Artemis's word step: it waits, up to four times, for a word learned in play,
#: and never ends in a save that has no Gek, Vy'keen or Korvax word left to learn.
WORD_STEP = "ACT1_STEP6"
#: Its races: their flag in a KnownWordGroups entry's ``Races`` (Gek, Vy'keen, Korvax).
STORY_RACES = (0, 1, 2)
#: A mission kept as finished, by its id only.
KEPT = 0x7FFFFFFF


@dataclass(frozen=True)
class Rules:
    """What a save may learn in one of its contexts, by the game data.
    Technologies and products: what Learn all teaches (``rules.learnable`` learnable, and the
    legacy base parts), in an expedition none an expedition mission tests; with ``story`` also
    what a story mission looks for or hands out, once every mission that looks for it is
    finished there (``done``). ``words_open``: the Artemis word step is not finished, so no word
    of its races is taught. Refiner recipes and portal glyphs: anything."""
    learnable: dict
    expedition: bool = False
    story: bool = False
    done: frozenset = frozenset()
    words_open: bool = False
    data: object = field(default=None, compare=False, repr=False)

    def takes(self, raw: str) -> bool:
        """Whether the technology or product ``raw`` (``^`` or not) may be learned."""
        rid = raw.lstrip("^")
        record = self.learnable.get(rid)
        if not isinstance(record, dict) or rid.startswith("_"):
            return False
        if self.data is not None:
            from .rewards import _legacy
            try:
                if _legacy(self.data, rid, record) is not None:     # as Learn all teaches them
                    return True
            except (OSError, ValueError):   # GameDataError: its words unread; not a legacy part
                pass
        if self.expedition and record.get("season_missions"):
            return False
        if record.get("learnable"):
            return True
        if self.story and record.get("reason") in ("mission", "story"):
            return all(str(m) in self.done for m in record.get("missions") or ())
        return False


def finished_missions(root: dict, context: str, data) -> frozenset:
    """The ids of the missions finished in ``root``'s ``context``: kept as
    finished, or at their finished stage where the context numbers its missions as the game
    data does (a withheld one never counts)."""
    from .missions import numbers_alike
    try:
        node = _node(root, psd_path(root, context))
        table = data.table("missions")
    except (EditError, OSError, ValueError, AttributeError):
        return frozenset()
    table = table if isinstance(table, dict) else {}
    numbered = api.get(node, "MissionVersion")
    out = set()
    for e in api.items(node, "MissionProgress"):
        progress, mid = api.get(e, "Progress"), api.get(e, "Mission")
        if not isinstance(progress, int) or isinstance(progress, bool) or not isinstance(mid, str):
            continue
        mid = mid.lstrip("^")
        if progress == KEPT:
            out.add(mid)
            continue
        record = table.get(mid)
        if not isinstance(record, dict) or record.get("stage_numbers") == "withheld" \
                or not numbers_alike(data, numbered, mid):
            continue
        end = record.get("finished")
        if isinstance(end, int) and not isinstance(end, bool) and progress >= end:
            out.add(mid)
    return frozenset(out)


def rules_for(target: dict, context: str, data, *, story: bool = False) -> Rules | None:
    """The :class:`Rules` of ``target``'s ``context``; None without game data that tells
    (then the other save's lists are learned as they are)."""
    if data is None:
        return None
    try:
        learnable = data.table("rules.learnable")
    except (OSError, ValueError):                   # GameDataError too
        return None
    if not isinstance(learnable, dict) or not learnable:
        return None
    done = finished_missions(target, context, data)
    return Rules(learnable, expedition=context != "base", story=story, done=done,
                 words_open=WORD_STEP not in done, data=data)


def kinds(split: bool) -> dict[str, str]:
    """The kinds offered, as named: with no game data (``split`` False) products and base
    parts are one kind, "products"."""
    if split:
        return dict(KINDS)
    return {k: ("Products and base parts" if k == "products" else name)
            for k, name in KINDS.items() if k != "parts"}


def part_test(data) -> PartTest | None:
    """Whether a KnownProducts id is a base part, by the game data ``data`` (a record of
    items.basepart, or a product of Type BuildingPart); None without game data."""
    if data is None:
        return None

    def part(raw: str) -> bool:
        try:
            found = data.item(raw.lstrip("^"), "Product")
            if found is None:
                return False
            if found.table == "items.basepart":
                return True
            game = (data.table(found.table).get(found.id) or {}).get("game") or {}
        except (OSError, ValueError):               # GameDataError too: a product, then
            return False
        return isinstance(game, dict) and game.get("Type") == "BuildingPart"
    return part


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        node = api.get(node, step)
    return node


def _ids(psd: object, name: str) -> list[str]:
    return [v for v in api.items(psd, name) if isinstance(v, str) and v.strip("^ ")]


#: What a season drops from what its expedition knows on every load.
SEASON_DROPS = ("ForgottenTech", "ForgottenProducts", "NeverLearnableTech")


def season_milestone_ids(root: dict) -> frozenset[str]:
    """The ids (without ``^``) the running season's milestones name (a milestone's "learn it"
    step waits for them): the Unlocks page lists them, marked, and learns them only after its
    strongest warning (GGF 2026-12-25)."""
    season = api.get(root, "CommonStateData", "SeasonData")
    found = [api.get(m, "IdToUseInMissionData") for stage in api.items(season, "Stages")
             for m in api.items(stage, "Milestones") if isinstance(m, dict)]
    return frozenset(i.strip("^ ") for i in found if isinstance(i, str) and i.strip("^ "))


def season_drop_ids(root: dict) -> frozenset[str]:
    """The ids (without ``^``) the running season drops on every load: never offered, as the
    game takes them away again."""
    season = api.get(root, "CommonStateData", "SeasonData")
    found = [i for name in SEASON_DROPS for i in api.items(season, name)]
    return frozenset(i.strip("^ ") for i in found if isinstance(i, str) and i.strip("^ "))


def season_ids(root: dict) -> frozenset[str]:
    """The ids (without ``^``) an expedition of ``root`` never learns from another save:
    what the running season's milestones name
    (``CommonStateData.SeasonData.Stages[].Milestones[].IdToUseInMissionData``, which a
    milestone's "learn it" step waits for), and what the season drops on every load
    (its ``ForgottenTech``, ``ForgottenProducts`` and ``NeverLearnableTech``)."""
    season = api.get(root, "CommonStateData", "SeasonData")
    found = [api.get(m, "IdToUseInMissionData") for stage in api.items(season, "Stages")
             for m in api.items(stage, "Milestones") if isinstance(m, dict)]
    for name in SEASON_DROPS:
        found += api.items(season, name)
    return frozenset(i.strip("^ ") for i in found if isinstance(i, str) and i.strip("^ "))


def season_kept(source: dict, target: dict, *, context: str = "base",
                source_context: str = "base") -> bool:
    """Whether ``source`` (in its ``source_context``) knows an id ``target``'s expedition
    (``context``) lacks and its season names (:func:`season_ids`): left out, so "nothing new"
    is not "knows everything"."""
    if context == "base":
        return False
    season = season_ids(target)
    if not season:
        return False
    have = _node(source, psd_path(source, source_context))
    want = _node(target, psd_path(target, context))
    for name in LISTS:
        known = set(_ids(want, name))
        if any(i.strip("^ ") in season and i not in known for i in _ids(have, name)):
            return True
    return False


def missing(source: dict, target: dict, *, context: str = "base",
            source_context: str = "base", rules: Rules | None = None) -> dict[str, list[str]]:
    """What the decoded save ``source`` knows (in its ``source_context``) and ``target`` (in
    its ``context``) does not, by list, in the source's order, as ``rules`` let it learn
    technologies and products; into an expedition never what its season names
    (:func:`season_ids`). Lists with nothing to learn are left out."""
    have = _node(source, psd_path(source, source_context))
    want = _node(target, psd_path(target, context))
    season = season_ids(target) if context != "base" else frozenset()
    out = {}
    for name in LISTS:
        known = set(_ids(want, name))
        new = [i for i in dict.fromkeys(_ids(have, name)) if i not in known
               and i.strip("^ ") not in season
               and (rules is None or name == "KnownRefinerRecipes" or rules.takes(i))]
        if new:
            out[name] = new
    return out


#: How many portal glyphs there are (the bits of KnownPortalRunes).
GLYPHS = 16


def _glyphs(have: object, want: object) -> int | None:
    """The target's glyphs with the source's learned too; None when nothing is new."""
    a, b = api.get(have, "KnownPortalRunes"), api.get(want, "KnownPortalRunes")
    if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 1 << GLYPHS
               for v in (a, b)):
        return None
    merged = a | b
    return merged if merged != b else None


def _words(have: object, want: object) -> tuple[list, int] | None:
    """The target's word groups with the source's learned too (a group's races OR-ed; a group
    it lacks added), and how many words (a group for one race) are new; None when none."""
    def well(g) -> bool:
        races = api.items(g, "Races")
        return isinstance(g, dict) and isinstance(api.get(g, "Group"), str) and bool(races) \
            and all(isinstance(r, bool) for r in races)

    def groups(psd):
        """Each group's name -> (its first entry, the races any entry of that name knows):
        a group named twice loses none of its words."""
        out = {}
        for g in api.items(psd, "KnownWordGroups"):
            if not well(g):
                continue
            name, races = api.get(g, "Group"), list(api.items(g, "Races"))
            if name not in out:
                out[name] = (g, races)
            elif len(out[name][1]) == len(races):
                out[name] = (out[name][0], [x or y for x, y in zip(out[name][1], races)])
        return out
    if not isinstance(api.get(want, "KnownWordGroups"), list):
        return None
    theirs, mine = groups(have), groups(want)
    named = {api.get(g, "Group") for g in api.items(want, "KnownWordGroups") if isinstance(g, dict)}
    new, merged = 0, []
    race_key = next(iter(json.loads(api.dumps_named({"Races": 0}))))
    for name, (_g, races) in theirs.items():        # each name counted once
        known = mine.get(name)
        if known is not None and len(known[1]) == len(races):
            new += sum(1 for x, y in zip(known[1], races) if y and not x)
    for g in api.items(want, "KnownWordGroups"):
        other = theirs.get(api.get(g, "Group")) if well(g) else None
        races = api.items(g, "Races")
        if other is not None and len(other[1]) == len(races):
            g = {**g, race_key: [x or y for x, y in zip(races, other[1])]}
        merged.append(g)
    for name, (g, races) in theirs.items():
        if name not in named:        # a group it lacks (one of another shape is not added)
            merged.append({**g, race_key: races})
            new += sum(1 for r in races if r)
    return (merged, new) if new else None


def _group(entry: object) -> str | None:
    group = api.get(entry, "Group") if isinstance(entry, dict) else None
    return group.lstrip("^") if isinstance(group, str) else None


def _flags(entries) -> dict[str, list[bool]]:
    """Each word group (no ``^``) -> its Races flags, of every entry of it."""
    out: dict[str, list[bool]] = {}
    for entry in entries:
        group, races = _group(entry), api.items(entry, "Races")
        if group is None:
            continue
        had = out.get(group, [])
        out[group] = [a is True or b is True for a, b in
                      zip(had + [False] * len(races), races + [False] * len(had))]
    return out


def _held_back(words: tuple[list, int] | None, want: object,
               rules: Rules | None) -> tuple[list, int] | None:
    """``_words``' merge without the Gek, Vy'keen and Korvax words it would teach while the
    Artemis word step is open (the step waits, up to four times, for a word of those
    races learned in play, and never ends when none is left to learn); None when nothing is left
    to learn. A word the save knew stays."""
    if words is None or rules is None or not rules.words_open:
        return words
    merged, new = words
    before = _flags(api.items(want, "KnownWordGroups"))
    race_key = next(iter(json.loads(api.dumps_named({"Races": 0}))))
    taken: set[tuple[str, int]] = set()             # each word counted once (a group twice)
    out = []
    for e in merged:
        group = _group(e)
        if group is None:
            out.append(e)
            continue
        races, had = list(api.items(e, "Races")), before.get(group, [])
        held = [f for f in STORY_RACES if f < len(races) and races[f] is True
                and not (f < len(had) and had[f])]
        if not held:
            out.append(e)
            continue
        for f in held:
            races[f] = False
            if (group, f) not in taken:
                taken.add((group, f))
                new -= 1
        if not any(r is True for r in races) and group not in before:
            continue                    # a group it lacked, added for those words alone
        out.append({k: v for k, v in e.items() if k != race_key} | {race_key: races})
    return (out, new) if new > 0 else None


def _by_kind(found: dict[str, list[str]], part: PartTest | None) -> dict[str, list[str]]:
    """``missing``'s lists by kind; KnownProducts split by ``part`` when given."""
    out: dict[str, list[str]] = {}
    for name, new in found.items():
        if name != "KnownProducts":
            out[_KIND_OF_LIST[name]] = new
            continue
        parts = {i for i in new if part is not None and part(i)}
        for kind, ids in (("products", [i for i in new if i not in parts]),
                          ("parts", [i for i in new if i in parts])):
            if ids:
                out[kind] = ids
    return out


def _count(glyphs: int, node: object) -> int:
    return bin(glyphs).count("1") - bin(api.get(node, "KnownPortalRunes")).count("1")


def news(source: dict, target: dict, *, context: str = "base", source_context: str = "base",
         part: PartTest | None = None, rules: Rules | None = None) -> dict[str, int]:
    """How many of each kind ``target`` (in ``context``) would learn from ``source`` (in its
    ``source_context``) as ``rules`` let it, in :data:`KINDS` order; kinds with nothing new are
    left out."""
    have = _node(source, psd_path(source, source_context))
    want = _node(target, psd_path(target, context))
    out = {k: len(v) for k, v in _by_kind(missing(source, target, context=context,
                                                   source_context=source_context, rules=rules),
                                          part).items()}
    glyphs, words = _glyphs(have, want), _held_back(_words(have, want), want, rules)
    if glyphs is not None:
        out["glyphs"] = _count(glyphs, want)
    if words is not None:
        out["words"] = words[1]
    return {k: out[k] for k in KINDS if out.get(k)}


def has_news(source: dict, target: dict, *, context: str = "base",
             source_context: str = "base", only: Iterable[str] | None = None,
             part: PartTest | None = None, rules: Rules | None = None) -> bool:
    """Whether `target` has anything (of the kinds ``only``, every kind when None) to learn
    from `source`."""
    found = news(source, target, context=context, source_context=source_context, part=part,
                 rules=rules)
    return bool(set(found) & set(KINDS if only is None else only))


def _applied(root: dict, edit: Edit) -> dict:
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def _merged(sources: list[tuple[dict, str]], target: dict, context: str,
            rules: Rules | None = None) -> dict:
    """``target`` as it would be once it learned what any of ``sources`` knows (in memory), as
    ``rules`` let it."""
    learned = target
    for source, source_context in sources:
        try:
            learned = _applied(learned, learn_from(source, learned, "", context=context,
                                                   source_context=source_context, rules=rules))
        except EditError as exc:
            if "knows everything" not in str(exc):
                raise
    return learned


def news_all(sources: list[tuple[dict, str]], target: dict, *, context: str = "base",
             part: PartTest | None = None, rules: Rules | None = None) -> dict[str, int]:
    """:func:`news` for what any of ``sources`` knows."""
    return news(_merged(sources, target, context, rules), target, context=context,
                source_context=context, part=part, rules=rules)


def news_all_both(sources: list[tuple[dict, str]], target: dict, rules: Rules,
                  story_rules: Rules, *, context: str = "base",
                  part: PartTest | None = None) -> tuple[dict[str, int], dict[str, int]]:
    """:func:`news_all` by ``rules`` and by ``story_rules`` at once: one merge (with the story
    items, which take nothing the other rules would not), counted both ways."""
    merged = _merged(sources, target, context, story_rules)
    return tuple(news(merged, target, context=context, source_context=context, part=part,
                      rules=r) for r in (rules, story_rules))


def learn_from_all(sources: list[tuple[dict, str]], target: dict, *,
                   context: str = "base", only: Iterable[str] | None = None,
                   part: PartTest | None = None, rules: Rules | None = None) -> Edit:
    """The edit that teaches ``target`` (in ``context``) what any of ``sources`` (each a
    decoded save and the context it loads) knows and it lacks, of the kinds ``only`` (every
    kind when None), as one change: each source is learned in turn in memory, and what all of
    them taught is then asked for at once."""
    return learn_from(_merged(sources, target, context, rules), target, "", context=context,
                      source_context=context, of_all=True, only=only, part=part, rules=rules)


def learn_from(source: dict, target: dict, source_name: str, *, context: str = "base",
               source_context: str = "base", of_all: bool = False,
               only: Iterable[str] | None = None, part: PartTest | None = None,
               rules: Rules | None = None) -> Edit:
    """The edit that teaches ``target`` (in ``context``) what ``source`` knows and it lacks,
    of the kinds ``only`` (:data:`KINDS`; every kind when None): its lists, portal glyphs and
    words, asking first; ``part`` tells base parts from products (with none, "products" is
    both). ``source_name`` names the source in the change's wording (``of_all``: the source
    stands for all the user's other saves); ``rules``: what it may learn (:func:`rules_for`).
    Raises ``EditError`` when there is nothing (of those kinds) to learn or the target keeps a
    list in another shape."""
    want = set(KINDS if only is None else only)
    found = missing(source, target, context=context, source_context=source_context, rules=rules)
    lists = {k: v for k, v in _by_kind(found, part).items() if k in want}
    have = _node(source, psd_path(source, source_context))
    psd = psd_path(target, context)
    node = _node(target, psd)
    glyphs = _glyphs(have, node) if "glyphs" in want else None
    words = _held_back(_words(have, node), node, rules) if "words" in want else None
    if not lists and glyphs is None and words is None:
        known = "those saves know" if of_all else "that save knows"
        kind = "" if only is None else " of those kinds"
        raise EditError(f"This save knows everything{kind} {known} already.")
    changes, parts = [], []
    for name, new in found.items():
        taught = {i for k, ids in lists.items() if _LIST_OF_KIND[k] == name for i in ids}
        new = [i for i in new if i in taught]          # in the other save's order
        if not new:
            continue
        held = api.get(node, name)
        if not isinstance(held, list):
            raise EditError("This save keeps what it knows in another shape; nothing is taught.")
        changes.append(api.Replace(psd + (name,), api.dumps(list(held) + new)))
    for kind, ids in lists.items():
        mixed = kind == "products" and part is None
        one, many = LISTS["KnownProducts"] if mixed else _NOUNS[kind]
        parts.append(f"{len(ids):,} {one if len(ids) == 1 else many}")
    if glyphs is not None:
        changes.append(api.Replace(psd + ("KnownPortalRunes",), api.dumps(glyphs)))
        n = _count(glyphs, node)
        parts.append(f"{n} portal glyph{'s' if n != 1 else ''}")
    if words is not None:
        merged, n = words
        changes.append(api.Replace(psd + ("KnownWordGroups",), api.dumps(merged)))
        # the save's word counts, as the game's learn function sets them;
        # never an expedition's (they would finish its word
        # milestones and raise its end bonus, 45 nanites a word, at once)
        if context == "base":
            from .rewards import _word_stats
            changes += _word_stats(node, psd, merged)
        parts.append(f"{n:,} word{'s' if n != 1 else ''}")
    said = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    if of_all:
        return Edit("learn what my other saves know", tuple(changes),
                    f"This save learns {said} those saves know. Go ahead?")
    return Edit(f"learn what '{source_name}' knows", tuple(changes),
                f"This save learns {said} that save knows. Go ahead?")
