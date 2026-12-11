"""Learn from another save (user job 5, "unlock tech and recipes"): a save learns the
technologies, products and base parts, and refiner recipes another of the user's saves knows.
Every id comes from a save the game wrote, so nothing the game would not teach is taught.
Quicksilver items (KnownSpecials) are not copied: they are bought, not learned."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import knowledge
from nms_savecraft.edits import EditError


def save(tech=(), products=(), refiner=(), specials=(), expedition=None):
    psd = {"KnownTech": [f"^{t}" for t in tech], "KnownProducts": [f"^{p}" for p in products],
           "KnownRefinerRecipes": [f"^{r}" for r in refiner],
           "KnownSpecials": [f"^{s}" for s in specials]}
    root = {"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": psd}}
    if expedition is not None:
        root["ExpeditionContext"] = {"PlayerStateData": expedition}
    return testing.obfuscated(root)


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def test_a_save_learns_what_another_knows_and_it_lacks_in_the_other_s_order():
    source = save(tech=["JET1", "SHIELD", "LASER"], products=["CASING", "BP_WALL"], refiner=["R1"],
                  specials=["BANNER_AF"])
    target = save(tech=["LASER"], products=["CASING"])
    found = knowledge.missing(source, target)
    assert found == {"KnownTech": ["^JET1", "^SHIELD"], "KnownProducts": ["^BP_WALL"],
                     "KnownRefinerRecipes": ["^R1"]}
    edit = knowledge.learn_from(source, target, "Main")
    assert "2 technologies" in edit.ask and "1 product or base part" in edit.ask
    assert "1 refiner recipe" in edit.ask and "'Main'" in edit.what
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownTech") == ["^LASER", "^JET1", "^SHIELD"]
    assert api.items(psd, "KnownProducts") == ["^CASING", "^BP_WALL"]
    assert api.items(psd, "KnownSpecials") == []                      # bought, never taught


def test_a_save_that_knows_everything_already_learns_nothing():
    same = save(tech=["JET1"], products=["CASING"])
    with pytest.raises(EditError, match="knows everything"):
        knowledge.learn_from(same, save(tech=["JET1", "X"], products=["CASING"]), "Main")


def test_a_save_s_expedition_learns_when_it_is_the_game_chosen():
    source = save(tech=["A", "B"])                      # what its main game knows
    target = save(expedition={"KnownTech": ["^A"], "KnownProducts": [], "KnownRefinerRecipes": []})
    after = applied(target, knowledge.learn_from(source, target, "Main", context="expedition"))
    assert api.items(after, "ExpeditionContext", "PlayerStateData", "KnownTech") == ["^A", "^B"]
    assert api.items(after, "BaseContext", "PlayerStateData", "KnownTech") == []


def test_portal_glyphs_and_words_are_learned_too():
    """Portal glyphs: the 16 bits of KnownPortalRunes; words: KnownWordGroups, each a group
    and the races (9) that know it (the real saves' shape, 2026-11-10)."""
    race = lambda *on: [i in on for i in range(9)]          # noqa: E731
    src = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [], "KnownPortalRunes": 0b1011,
        "KnownWordGroups": [{"Group": "^HELLO", "Races": race(0, 2)}, {"Group": "^SHIP", "Races": race(1)}]}}})
    dst = testing.obfuscated({"CommonStateData": {"SaveName": "T"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [], "KnownPortalRunes": 0b0001,
        "KnownWordGroups": [{"Group": "^HELLO", "Races": race(0)}]}}})
    edit = knowledge.learn_from(src, dst, "Main")
    assert "2 portal glyphs" in edit.ask and "2 words" in edit.ask
    psd = api.get(applied(dst, edit), "BaseContext", "PlayerStateData")
    assert api.get(psd, "KnownPortalRunes") == 0b1011
    groups = {api.get(g, "Group"): api.items(g, "Races") for g in api.items(psd, "KnownWordGroups")}
    assert groups == {"^HELLO": race(0, 2), "^SHIP": race(1)}


def test_a_save_with_every_glyph_and_word_learns_none():
    full = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [], "KnownPortalRunes": 0xFFFF,
        "KnownWordGroups": []}}})
    with pytest.raises(EditError, match="knows everything"):
        knowledge.learn_from(full, full, "Main")


def test_a_save_learns_what_all_the_other_saves_know_in_one_change():
    """'All my other saves': the union of what every other save knows, taught at once."""
    one = save(tech=["JET1"], products=["CASING"])
    two = save(tech=["SHIELD", "JET1"], refiner=["R1"])
    target = save(tech=["LASER"])
    edit = knowledge.learn_from_all([(one, "base"), (two, "base")], target)
    assert "my other saves" in edit.what and "those saves know" in edit.ask
    assert "2 technologies" in edit.ask
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownTech") == ["^LASER", "^JET1", "^SHIELD"]
    assert api.items(psd, "KnownProducts") == ["^CASING"]
    assert api.items(psd, "KnownRefinerRecipes") == ["^R1"]
    with pytest.raises(EditError, match="knows everything"):
        knowledge.learn_from_all([(save(tech=["LASER"]), "base")], target)


# --- by kind (not everything at once): the user picks which kinds of what the other save knows
# are learned ------------------------------------------------------------------------------------

def _kinds_save(tech=(), products=(), refiner=(), runes=0, words=()):
    race = lambda *on: [i in on for i in range(3)]          # noqa: E731
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [f"^{t}" for t in tech], "KnownProducts": [f"^{p}" for p in products],
        "KnownRefinerRecipes": [f"^{r}" for r in refiner], "KnownPortalRunes": runes,
        "KnownWordGroups": [{"Group": f"^{w}", "Races": race(*on)} for w, on in words]}}})


def _part(raw):
    return raw.lstrip("^").startswith("BUILD")            # the game data's base parts, here


def _rich():
    source = _kinds_save(tech=["JET1", "SHIELD"], products=["BUILDWALL", "CASING", "BUILDDOOR"],
                         refiner=["R1"], runes=0b111, words=[("HELLO", (0, 1))])
    target = _kinds_save(runes=0b001, words=[("HELLO", (0,))])
    return source, target


def test_what_is_new_is_counted_by_kind_with_base_parts_apart_when_the_game_data_says():
    source, target = _rich()
    assert knowledge.news(source, target, part=_part) == {
        "tech": 2, "products": 1, "parts": 2, "recipes": 1, "glyphs": 2, "words": 1}
    # no game data: products and base parts are one kind
    assert knowledge.news(source, target) == {
        "tech": 2, "products": 3, "recipes": 1, "glyphs": 2, "words": 1}
    assert knowledge.news(target, target) == {}
    assert list(knowledge.kinds(True)) == ["tech", "products", "parts", "recipes", "glyphs", "words"]
    assert knowledge.kinds(False)["products"] == "Products and base parts"
    assert "parts" not in knowledge.kinds(False)


def test_only_the_kinds_chosen_are_learned():
    source, target = _rich()
    edit = knowledge.learn_from(source, target, "Main", only={"tech", "glyphs"}, part=_part)
    assert "2 technologies" in edit.ask and "2 portal glyphs" in edit.ask
    assert "product" not in edit.ask and "word" not in edit.ask
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownTech") == ["^JET1", "^SHIELD"]
    assert api.get(psd, "KnownPortalRunes") == 0b111
    assert api.items(psd, "KnownProducts") == [] and api.items(psd, "KnownRefinerRecipes") == []
    assert [api.items(g, "Races") for g in api.items(psd, "KnownWordGroups")] == [[True, False, False]]


def test_base_parts_alone_are_learned_in_the_other_save_s_order():
    source, target = _rich()
    edit = knowledge.learn_from(source, target, "Main", only={"parts"}, part=_part)
    assert "2 base parts" in edit.ask and "technolog" not in edit.ask
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownProducts") == ["^BUILDWALL", "^BUILDDOOR"]
    both = knowledge.learn_from(source, target, "Main", only={"products", "parts"}, part=_part)
    assert "1 product" in both.ask and "2 base parts" in both.ask
    psd = api.get(applied(target, both), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownProducts") == ["^BUILDWALL", "^CASING", "^BUILDDOOR"]


def test_kinds_with_nothing_new_teach_nothing():
    source, target = _rich()
    learned = applied(target, knowledge.learn_from(source, target, "Main", only={"tech"}))
    with pytest.raises(EditError, match="knows everything"):
        knowledge.learn_from(source, learned, "Main", only={"tech"})
    assert not knowledge.has_news(source, learned, only={"tech"})
    assert knowledge.has_news(source, learned, only={"tech", "recipes"})


def test_all_the_other_saves_by_kind():
    one = _kinds_save(tech=["JET1"], products=["BUILDWALL"])
    two = _kinds_save(tech=["SHIELD", "JET1"], refiner=["R1"], runes=0b11)
    target = _kinds_save(tech=["LASER"])
    sources = [(one, "base"), (two, "base")]
    assert knowledge.news_all(sources, target, part=_part) == {
        "tech": 2, "parts": 1, "recipes": 1, "glyphs": 2}
    edit = knowledge.learn_from_all(sources, target, only={"recipes", "parts"}, part=_part)
    assert "those saves know" in edit.ask
    psd = api.get(applied(target, edit), "BaseContext", "PlayerStateData")
    assert api.items(psd, "KnownTech") == ["^LASER"]
    assert api.items(psd, "KnownProducts") == ["^BUILDWALL"]
    assert api.items(psd, "KnownRefinerRecipes") == ["^R1"] and api.get(psd, "KnownPortalRunes") == 0


class _Data:
    """A game data stand-in: base parts in items.basepart, or products of Type BuildingPart."""
    def item(self, raw, kind=None):
        from types import SimpleNamespace
        table = {"BUILDBED": "items.basepart", "BASE_PLANT": "items.product",
                 "CASING": "items.product"}.get(raw)
        return SimpleNamespace(id=raw, table=table) if table else None

    def table(self, name):
        return {"items.product": {"BASE_PLANT": {"game": {"Type": "BuildingPart"}},
                                  "CASING": {"game": {"Type": "Component"}}}}.get(name, {})


def test_the_game_data_tells_a_base_part_from_a_product():
    part = knowledge.part_test(_Data())
    assert part("^BUILDBED") and part("^BASE_PLANT")
    assert not part("^CASING") and not part("^NOT_IN_THE_DATA")
    assert knowledge.part_test(None) is None


def test_words_learned_from_another_save_set_the_save_s_word_counts():
    """The game's learn function sets GLOBAL_STATS' word counts with each word:
    WORDS_LEARNT every entry, and a race's stat its entries; words
    learned from another save set them too, PLANET_STATS untouched."""
    race = lambda *on: [i in on for i in range(9)]          # noqa: E731

    def stat(name, n):
        return {"Id": f"^{name}", "Value": {"IntValue": n} if n else {}}
    src = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [],
        "KnownWordGroups": [{"Group": "^TRA_HELLO", "Races": race(0)},
                            {"Group": "^WAR_SHIP", "Races": race(1)},
                            {"Group": "^EXP_SUN", "Races": race(2)}]}}})
    dst = testing.obfuscated({"CommonStateData": {"SaveName": "T"}, "BaseContext": {"PlayerStateData": {
        "KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [],
        "KnownWordGroups": [{"Group": "^TRA_HELLO", "Races": race(0)}],
        "Stats": [{"GroupId": "^GLOBAL_STATS", "Stats": [stat("WORDS_LEARNT", 1),
                                                          stat("TWORDS_LEARNT", 1),
                                                          stat("WWORDS_LEARNT", 0)]},
                  {"GroupId": "^PLANET_STATS", "Stats": [stat("WORDS_LEARNT", 9)]}]}}})
    psd = api.get(applied(dst, knowledge.learn_from(src, dst, "Main")), "BaseContext",
                  "PlayerStateData")

    def counts(group):
        found = next(g for g in api.items(psd, "Stats") if api.get(g, "GroupId") == group)
        return {api.get(s, "Id"): api.get(s, "Value", "IntValue") or 0
                for s in api.items(found, "Stats")}
    assert counts("^GLOBAL_STATS") == {"^WORDS_LEARNT": 3, "^TWORDS_LEARNT": 1,
                                       "^WWORDS_LEARNT": 1, "^EWORDS_LEARNT": 1}
    assert counts("^PLANET_STATS") == {"^WORDS_LEARNT": 9}
