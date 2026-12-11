"""Forget in this save (a right-click offers to un-learn what can be learned), as the game
data allows:

- a blueprint, a recipe, an in-play unlock, a word (its race's flag; its entry when none is
  left, the word counts set again) and a portal glyph's bit can be forgotten;
- never what every load teaches again (the difficulty preset's: sources "default"), nor what
  its freighter terminal teaches again ("paired"), nor what a mission looks for ("missions";
  on an expedition "season_missions" too), nor a Quicksilver shop part;
- a part is forgotten with every one of its rotations.

Made-up saves and game data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards
from nms_savecraft.edits import EditError

from . import test_unlocks_groups as groups
from . import test_unlocks_learn as base
from . import test_unlocks_more as more
from .test_gui import close, open_app, pump, save


def _tables() -> dict:
    tables = more._tables()
    learnable = tables["rules.learnable"]
    learnable["CASING"]["sources"] = ["default", "tree"]        # every load teaches it again
    learnable["LAUNCHER"]["missions"] = ["MISSION_1"]             # a mission looks for it
    tables["rules.unlocks"]["SPEC_FISH"] = {
        "list": "KnownSpecials", "item_table": "items.product", "rewards_page": False,
        "unlocks": [{"kind": "part", "places": ["Player"], "set": "HEAD", "group": "B"}],
        "sources": [{"type": "title", "id": "T_FISH"}]}
    tables["items.product"]["SPEC_FISH"] = {"kind": "product", "icon": None, "retired": False,
                                            "game": {"NameLower": "FISH_L"}}
    tables["text.english"]["FISH_L"] = "Fish Hat"
    return tables


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(groups._write(tmp_path / "nmsdata", _tables()), "200")


def _psd():
    psd = base._plain_psd()
    psd["KnownTech"] = ["^JET1", "^LAUNCHER"]
    psd["KnownProducts"] = ["^CASING", "^B_HULL_A", "^B_HULL_B", "^B_HULL_C"]
    psd["KnownSpecials"] = ["^SPEC_FISH"]
    psd["KnownPortalRunes"] = 0b101
    return psd


def _rows(data, psd=None):
    return {(r.kind, r.id): r for r in rewards.rewards_of(
        data, None, None, play_psd=testing.obfuscated(psd or _psd()))}


def _forget(data, *keys, psd=None):
    rows = _rows(data, psd)
    root = base._root(psd or _psd())
    return root, rewards.forget(root, [rows[k] for k in keys], data)


def test_a_blueprint_a_recipe_and_an_in_play_unlock_are_forgotten(data):
    root, edit = _forget(data, ("tech", "JET1"), ("recipes", "REFINERECIPE_14"),
                         ("appearance", "SPEC_FISH"))
    after = base._after(root, edit)
    assert api.items(after, "KnownTech") == ["^LAUNCHER"]
    assert api.items(after, "KnownRefinerRecipes") == []
    assert api.items(after, "KnownSpecials") == []
    assert edit.what.startswith("forget 3 items in this save")


def test_a_part_is_forgotten_with_every_rotation(data):
    root, edit = _forget(data, ("corvette", "B_HULL_A"))
    assert api.items(base._after(root, edit), "KnownProducts") == ["^CASING"]


def test_a_word_loses_its_race_s_flag_its_entry_and_the_counts_follow(data):
    root, edit = _forget(data, ("words/gek", "TRA_GEK"))
    after = base._after(root, edit)
    groups_ = [api.get(g, "Group") for g in api.items(after, "KnownWordGroups")]
    assert groups_ == ["^EXP_GONE"]                     # the entry gone, the other kept
    stats = base._stats(after)
    assert stats["^WORDS_LEARNT"] == 1 and stats["^TWORDS_LEARNT"] == 0
    assert base._stats(after, "^PLANET_STATS") == {"^WORDS_LEARNT": 7}


def test_a_portal_glyph_s_bit_is_cleared(data):
    root, edit = _forget(data, ("glyphs", "GLYPH3"))
    assert api.get(base._after(root, edit), "KnownPortalRunes") == 0b001


@pytest.mark.parametrize("key, why", [(("products", "CASING"), "Every load teaches it again"),
                                      (("tech", "LAUNCHER"), "A mission looks for it")])
def test_what_the_game_teaches_again_or_a_mission_looks_for_is_refused(data, key, why):
    row = _rows(data)[key]
    assert why in rewards.forget_refused(row, data)
    with pytest.raises(EditError, match=why):
        rewards.forget(base._root(_psd()), [row], data)


def test_what_the_save_does_not_know_is_not_forgotten(data):
    row = _rows(data)["tech", "TREE_T"]
    assert "does not know" in rewards.forget_refused(row, data)


def test_the_page_offers_forget_and_shows_it_pending(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(_psd())
    testing.write_steam_save(live, 1, raw, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    root = groups._write(tmp_path / "nmsdata", _tables())
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            page.kinds.selection_set("tech")
            page.update()

            def row(name):
                return next(i for i in page.tree.get_children()
                            if page.tree.set(i, "name") == name)

            def entries(iid):
                menu = page.row_menu(iid, "name")
                return {str(menu.entrycget(i, "label")): str(menu.entrycget(i, "state"))
                        for i in range(menu.index("end") + 1) if menu.type(i) == "command"}
            launcher = entries(row("Launch Thruster"))
            assert launcher.get("Forget: a mission looks for it") == "disabled"
            jet = entries(row("Jetpack"))
            assert jet.get("Forget in this save") == "normal"
            menu = page.row_menu(row("Jetpack"), "name")
            menu.invoke(next(i for i in range(menu.index("end") + 1) if menu.type(i) == "command"
                             and menu.entrycget(i, "label") == "Forget in this save"))
            assert pump(window, lambda: window.held.changes and not window._loading)
            assert window.held.changes[-1].forgets[1] == ("JET1",)
            page.update()
            assert page.tree.set(row("Jetpack"), "status") == rewards.FORGET_PENDING
        finally:
            close(window)


# --- creative saves, specials and the account's set ------------------------------------------------

def _creative(psd):
    psd = dict(psd)
    psd["DifficultyState"] = {"Preset": {"DifficultyPresetType": "Creative"}}
    return psd


def test_in_a_creative_save_what_creative_teaches_at_every_load_is_not_forgotten(tmp_path):
    """A Creative save is taught the Creative preset ("all-known") at every load."""
    tables = _tables()
    tables["rules.learnable"]["JET1"]["sources"] = ["all-known", "tree"]
    data = gamedata.GameData(groups._write(tmp_path / "nmsdata", tables), "200")
    jet = _rows(data)["tech", "JET1"]
    assert rewards.forget_refused(jet, data) == ""                  # a normal save may
    with pytest.raises(EditError, match="Every load teaches it again"):
        rewards.forget(base._root(_creative(_psd())), [jet], data)
    assert "Every load" in rewards.forget_refused(jet, data, creative=True)


def test_a_technology_a_special_came_with_is_not_forgotten(tmp_path):
    """The game drops a special at load whose reward teaches a technology the save no
    longer knows (ship trails, bobbleheads)."""
    tables = _tables()
    tables["rules.unlocks"]["SHIP_TRAIL"] = {
        "list": "KnownSpecials", "item_table": "items.product", "rewards_page": True,
        "unlocks": [{"kind": "ship-trail", "tech": "JET1", "tech_list": "KnownTech"}],
        "sources": [{"type": "rewards.specials"}]}
    tables["items.product"]["SHIP_TRAIL"] = {"kind": "product", "icon": None, "retired": False,
                                             "game": {"NameLower": "TRAIL_L"}}
    tables["text.english"]["TRAIL_L"] = "Red Trail"
    data = gamedata.GameData(groups._write(tmp_path / "nmsdata", tables), "200")
    jet = _rows(data)["tech", "JET1"]
    assert "Red Trail" in rewards.forget_refused(jet, data)


def test_an_in_play_unlock_the_account_has_is_not_forgotten(data):
    """A special the account's UnlockedSpecials holds is offered in every save."""
    account = testing.obfuscated({"UserSettingsData": {"UnlockedSpecials": ["^SPEC_FISH"]}})
    rows = {(r.kind, r.id): r for r in rewards.rewards_of(
        data, account, None, play_psd=testing.obfuscated(_psd()))}
    assert "account" in rewards.forget_refused(rows["appearance", "SPEC_FISH"], data)


def test_the_helmet_the_account_has_is_not_free_to_claim(data):
    """Nothing sells the X.O. Suit; the account's set offers it in every save."""
    account = testing.obfuscated({"UserSettingsData": {"UnlockedSpecials": ["^SPEC_XOHELMET"]}})
    (helmet,) = [r for r in rewards.rewards_of(data, account, testing.obfuscated({}))
                 if r.id == "SPEC_XOHELMET"]
    assert helmet.status == rewards.UNLOCKED and not helmet.claimable


def test_a_held_forget_is_not_learned_again_by_unlock_selected(tmp_path):
    """Unlock selected over a row with a Forget held learned it again."""
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"].update(_psd())        # glyphs 1 and 3 known
    testing.write_steam_save(live, 1, raw, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSeasonRewards": []}})
    api.create_vault(tmp_path / "vault")
    root = groups._write(tmp_path / "nmsdata", _tables())
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            page.kinds.selection_set("glyphs")
            page.update()

            def row(name):
                return next(i for i in page.tree.get_children()
                            if page.tree.set(i, "name") == name)
            page.tree.selection_set([row("Glyph 3")])
            page._forget()
            assert pump(window, lambda: window.held.changes and not window._loading)
            page.read()                                 # the save as held: Glyph 3 forgotten
            assert not next(r for r in page.found if r.id == "GLYPH3").unlocked
            page.tree.selection_set([row("Glyph 3"), row("Glyph 2")])
            made = page._unlock()
            assert pump(window, lambda: len(window.held.changes) == 2 and not window._loading)
            assert window.held.changes[-1].learns[1] == ("GLYPH2",)
        finally:
            close(window)
