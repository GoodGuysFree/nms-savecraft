"""Corvette workshop drafts made visible (user need 50: base parts counted from a corvette
design still in progress): the Saves page's Base parts split by
what counts, a draft standing out ("740 (draft 173)"), and the Ship slots page listing a draft
beside Designs no ship uses. The count included drafts already; Savecraft leaves them alone."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, construction, saveindex, shipslots

from .test_construction import base, plain_root, root_with
from .test_gui import close, open_app, pump

#: A Hatchery Run save: 740 parts, 173 of them the workshop's draft.
EGG_GIFTING = (base("HomePlanetBase", 400), base("FreighterBase", 23),
               base("PlayerShipBase", 144), base("UITempShipBase", 173))


def _psd(root):
    return api.get(root, "BaseContext", "PlayerStateData")


def test_base_parts_split_by_what_counts_and_a_draft_stands_out():
    split = construction.split(_psd(root_with(*EGG_GIFTING)))
    assert split == {"planet": 400, "freighter": 23, "corvettes": 144, "drafts": 173}
    assert construction.parts_text(740, split) == "740 (draft 173)"
    assert construction.parts_text(567, {"planet": 567}) == "567"
    assert construction.parts_text(21_400, {"drafts": 1_200}) == "21,400 (draft 1,200)"
    assert construction.split_text(split) == (
        "Planet bases: 400\nThe freighter: 23\nCorvettes: 144\nWorkshop drafts: 173 (they count "
        "toward the limit; finish or cancel them at the corvette workshop)")


def test_every_kind_the_game_counts_is_named_and_nothing_else():
    kinds = ("HomePlanetBase", "PlayerSpaceBase", "FreighterBase", "PlayerShipBase",
             "ShipBaseScratch", "UITempShipBase", "PlayerSpaceStationBase")
    assert set(kinds) == construction.COUNTED
    split = construction.split(_psd(root_with(*(base(k, 2) for k in kinds),
                                              base("ExternalPlanetBase", 50))))
    assert split == {"planet": 2, "space": 2, "freighter": 2, "corvettes": 2, "drafts": 4,
                     "stations": 2}
    assert sum(split.values()) == construction.total(_psd(root_with(*(base(k, 2) for k in kinds))))


def test_a_corvette_layout_on_the_workshop_s_slot_number_is_a_draft():
    scratch = dict(base("PlayerShipBase", 9), UserData=construction.WORKSHOP_SCRATCH)
    assert construction.split(_psd(root_with(scratch, base("PlayerShipBase", 5)))) == {
        "corvettes": 5, "drafts": 9}


def test_the_facts_of_a_save_keep_the_split_of_each_context():
    root = root_with(*EGG_GIFTING, expedition=(base("HomePlanetBase", 3),))
    assert saveindex.root_facts(root).parts_by == {
        "base": {"planet": 400, "freighter": 23, "corvettes": 144, "drafts": 173},
        "expedition": {"planet": 3}}


def test_a_cached_save_without_its_split_is_read_again(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_root(base("UITempShipBase", 4)),
                             name="First", saved_at=1_790_000_000)
    cache = tmp_path / "cache"
    assert saveindex.read_live([live], cache_dir=cache).saves[0].facts.parts_by == {
        "base": {"drafts": 4}}
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held.pop("parts_by")
    held.pop("parts_by_v")
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached).parts_by is None
    assert saveindex.read_live([live], cache_dir=cache).saves[0].facts.parts_by == {
        "base": {"drafts": 4}}


@pytest.mark.parametrize("bad", [{"base": 4}, {"base": {"drafts": "4"}}, ["base"]])
def test_a_split_of_another_shape_in_the_cache_is_read_again(tmp_path, bad):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_root(base("UITempShipBase", 4)),
                             name="First", saved_at=1_790_000_000)
    cache = tmp_path / "cache"
    saveindex.read_live([live], cache_dir=cache)
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held["parts_by"] = bad
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached) is None


# --- the Ship slots page's side panel --------------------------------------------------------

def test_the_ship_slots_of_a_save_name_its_draft_and_the_corvette_it_is_for():
    from .test_shipslots_page import egg_gifting
    root = egg_gifting()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["PersistentPlayerBases"].append(dict(base("UITempShipBase", 173),
                                             UserData=construction.WORKSHOP_SCRATCH))
    (draft,) = shipslots.slots_of(testing.obfuscated(root)).drafts
    assert (draft.parts, draft.for_slot) == (173, None)
    psd["CorvetteEditAssociatedShipIndex"] = 2           # The Hammer of the Deep, a corvette
    (draft,) = shipslots.slots_of(testing.obfuscated(root)).drafts
    assert draft.for_slot == 2
    psd["CorvetteEditAssociatedShipIndex"] = 0           # a fighter: no corvette's
    assert shipslots.slots_of(testing.obfuscated(root)).drafts[0].for_slot is None
    assert not shipslots.slots_of(testing.obfuscated(egg_gifting())).drafts


@pytest.fixture
def window(tmp_path):
    from .test_play_unlocks import data_root
    from .test_shipslots_page import egg_gifting
    live = tmp_path / "st_76561198000000001"
    root = egg_gifting()
    root["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"].append(
        dict(base("UITempShipBase", 173), UserData=construction.WORKSHOP_SCRATCH))
    root["BaseContext"]["PlayerStateData"]["CorvetteEditAssociatedShipIndex"] = 2
    testing.write_steam_save(live, 1, root, name="Hatchery Run", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def test_the_saves_page_shows_the_draft_beside_the_count_and_the_split_over_it(window):
    page = window.show("saves")
    (iid,) = page.tree.get_children()
    values = dict(zip(page.tree["columns"], page.tree.item(iid, "values")))
    # egg_gifting's own bases have no stamped part (test_corvettes.base): the draft's 173 only
    assert values["parts"] == "173 (draft 173)"
    assert "Workshop drafts: 173" in page.parts_tip(iid)
    assert "corvette workshop" in page.note.cget("text")


def test_the_ship_slots_page_lists_the_draft_beside_designs_no_ship_uses(window):
    from .test_shipslots_page import _page, _texts
    page = _page(window)
    side = " ".join(_texts(page.side))
    # its big heading 'DRAFT'
    assert "DRAFT" in side and "corvette workshop" in side
    assert "173 parts, for slot 3: The Hammer of the Deep" in side
    assert "an unfinished build at the corvette workshop, not a ship" in side
    assert "Clear draft... removes it here" in side
    assert len(page.rows) == 2                  # the designs no ship uses: the draft is none


def _real_draft() -> dict:
    """As a real Hatchery Run save's draft: the workshop's build grid (169
    BIGGSCONNECTOR), the hidden Auto-Power part (U_PARAGON) and the 3 parts the game shows."""
    ids = ["^BIGGSCONNECTOR"] * 169 + ["^U_PARAGON", "^B_ALK_C", "^B_LND_C", "^B_HAB1_C"]
    return {"BaseType": {"PersistentBaseTypes": "UITempShipBase"}, "Name": "Default",
            "UserData": construction.WORKSHOP_SCRATCH,
            "Objects": [{"ObjectID": i, "Timestamp": 1_790_000_000 + n} for n, i in enumerate(ids)]}


def test_a_draft_shows_the_parts_the_game_shows_and_what_counts_toward_the_limit():
    """"Workshop draft: 173 parts" used to be said where the game's "Resume previous design"
    shows 3: all but BIGGSCONNECTOR and U_PARAGON are shown; up to 7.15 all 173 count toward
    21,000, from 7.16 on 4: the grid does not."""
    root = root_with(_real_draft())
    (draft,) = api.items(_psd(root), "PersistentPlayerBases")
    assert construction.base_parts(draft) == 4
    assert construction.base_parts(draft, apart=False) == 173
    assert construction.shown_parts(draft) == 3
    (d,) = shipslots.slots_of(root, "base").drafts
    assert (d.parts, d.shown) == (4, 3)


def test_draft_words_say_the_parts_shown_and_what_counts():
    from nms_savecraft.gui.pages_shipslots import draft_words
    assert draft_words(shipslots.Draft(8, 4, None, 3)) == (
        "3 parts (4 count toward the limit, with the workshop's own hidden parts).")
    assert draft_words(shipslots.Draft(8, 9, None, 9)) == "9 parts."


# --- parts left (user need 49) -------------------------------------------------------------

def test_parts_left_is_the_limit_less_the_count_never_below_none():
    assert construction.parts_left(740) == 20_260
    assert construction.parts_left(0) == construction.LIMIT
    assert construction.parts_left(construction.LIMIT) == 0
    assert construction.parts_left(21_400) == 0                 # past the limit: none left


def test_the_saves_page_shows_the_parts_left_beside_the_count(window):
    page = window.show("saves")
    (iid,) = page.tree.get_children()
    columns = list(page.tree["columns"])
    assert columns.index("left") == columns.index("parts") + 1
    assert page.tree.heading("left", "text") == "Parts left"
    values = dict(zip(columns, page.tree.item(iid, "values")))
    assert values["left"] == f"{construction.LIMIT - 173:,}"
    assert "Parts left" in page.note.cget("text")


def test_parts_left_sort_as_numbers(window):
    page = window.show("saves")
    assert page.sorter._key("20,827") > page.sorter._key("9,000")


# --- a draft for a new corvette (the save's CorvetteEditAssociatedShipIndex -1 is a new
# corvette, LIKELY) --------------------------------------------------------------------------

def test_a_draft_whose_save_says_minus_one_is_for_a_new_corvette():
    from .test_shipslots_page import egg_gifting
    root = egg_gifting()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["PersistentPlayerBases"].append(dict(base("UITempShipBase", 173),
                                             UserData=construction.WORKSHOP_SCRATCH))
    psd["CorvetteEditAssociatedShipIndex"] = -1
    (draft,) = shipslots.slots_of(testing.obfuscated(root)).drafts
    assert draft.for_slot is None and draft.new
    psd["CorvetteEditAssociatedShipIndex"] = 2
    (draft,) = shipslots.slots_of(testing.obfuscated(root)).drafts
    assert draft.for_slot == 2 and not draft.new


def test_the_side_panel_says_a_new_corvette(window):
    from .test_shipslots_page import _page
    page = _page(window)
    import dataclasses
    s = page.slots
    page.slots = dataclasses.replace(s, drafts=tuple(
        dataclasses.replace(d, for_slot=None, new=True) for d in s.drafts))
    page._draft_text()
    assert "for a new corvette" in page.draft_note.cget("text")
