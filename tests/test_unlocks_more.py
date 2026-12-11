"""More of the Unlocks page (nmsdata 1.23.2 and 1.23.3):

- Platform rewards show the Xbox helmet: the X.O. Suit (SPEC_XOHELMET, the
  Xbox pre-order's special) is listed with the platform rewards; it is unlocked for the account
  in its UnlockedSpecials (never UnlockedPlatformRewards: the game drops what is not a platform
  reward there) and claimed in a save's KnownSpecials, as a Quicksilver item is.
- A part's rotations and flips are one row by the game's own tie (``variant_of``: 643 variants
  of 100 heads), a non-corvette pair too; parts that share only a GroupID stay apart.

Made-up saves, account files and game data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards

from . import test_unlocks_groups as groups
from . import test_unlocks_learn as base
from .test_gui import close, open_app, pump, save

HELMET = {"reward_type": "GcRewardSpecificSpecial", "item": "SPEC_XOHELMET",
          "item_table": "items.product", "list": "KnownSpecials", "pc": False,
          "game": {"EntitlementId": "PREORD_ADD_RET", "RewardId": "ENT_XO_HELMET"}}


def _tables() -> dict:
    tables = groups._tables()
    tables["rewards.platform"] = {"SW_PREORDER": {"item": "FUEL1", "item_table": "items.product",
                                                  "game": {"RewardId": "SW_PREORDER"}}}
    tables["rewards.entitlement"] = {
        "ENT_XO_HELMET": HELMET,
        "ENT_XO_HELMET@gcentitlementrewardtablexbox": dict(HELMET),      # the same, twice
        "ENT_BOLTCASTER": {"reward_type": "GcRewardSpecificTech", "item": "JET1",
                           "item_table": "items.technology", "list": "KnownTech", "pc": False},
        "ENT_UNITS": {"reward_type": "GcRewardMoney", "item": None, "list": None, "pc": False}}
    tables["items.product"]["SPEC_XOHELMET"] = {"kind": "product", "icon": None, "retired": False,
                                                "game": {"NameLower": "XO_L"}}
    tables["text.english"]["XO_L"] = "X.O. Suit"
    # the game's own ties: a head and its rotations; a non-corvette pair; two parts that share
    # only a GroupID
    learnable = tables["rules.learnable"]
    for h in groups.HULLS:
        learnable[h]["variant_of"] = None if h == "B_HULL_A" else "B_HULL_A"
    learnable["B_HULL_A"]["variants"] = ["B_HULL_B", "B_HULL_C"]
    parts = tables["items.basepart"]
    for pid, name, tie in (("B_ALK_D", "BAY_L", None), ("B_ALK_Z_D", "BAY_Z_L", "B_ALK_D"),
                           ("FRE_ROOM_NPC1", "ROOM1_L", None), ("FRE_ROOM_NPC2", "ROOM2_L", None)):
        parts[pid] = {"kind": "basepart", "icon": None, "retired": False,
                      "game": {"NameLower": name, "Type": "BuildingPart", "GroupID": "FRE_ROOM",
                               "CorvettePartCategory": "None", "Subtitle": "SUB_DECOR"}}
        learnable[pid] = dict(base._rec("basepart", "KnownProducts"), variant_of=tie)
    tables["text.english"].update(BAY_L="Landing Bay", BAY_Z_L="Landing Bay Z",
                                  ROOM1_L="Room One", ROOM2_L="Room Two")
    return tables


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(groups._write(tmp_path / "nmsdata", _tables()), "200")


def _account(*specials, plain=False):
    account = {"UserSettingsData": {"UnlockedPlatformRewards": [],
                                    "UnlockedSpecials": [f"^{s}" for s in specials]}}
    return account if plain else testing.obfuscated(account)


def test_the_xbox_helmet_is_listed_with_the_platform_rewards_once(data):
    rows = [r for r in rewards.rewards_of(data, _account(), None) if r.kind == "platform"]
    helmet = [r for r in rows if r.id == "SPEC_XOHELMET"]
    assert len(helmet) == 1 and helmet[0].name == "X.O. Suit"
    assert helmet[0].list == "UnlockedSpecials" and not helmet[0].unlocked
    assert not any(r.id == "JET1" for r in rows)       # a technology: no account list holds it


def test_the_helmet_is_unlocked_by_the_account_s_specials_and_claimed_by_the_save_s(data):
    psd = testing.obfuscated({"KnownSpecials": ["^SPEC_XOHELMET"]})
    (helmet,) = [r for r in rewards.rewards_of(data, _account("SPEC_XOHELMET"), psd)
                 if r.id == "SPEC_XOHELMET"]
    # the account's alone, as a title (nothing sells it)
    assert helmet.unlocked and helmet.claimed is None and helmet.status == rewards.UNLOCKED


def test_unlocking_the_helmet_writes_the_account_s_specials_never_its_platform_rewards(
        data, tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, _account(plain=True))
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(data.root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            row = next(i for i in page.tree.get_children()
                       if page.tree.set(i, "name") == "X.O. Suit")
            assert page.tree.set(row, "kind") == "Platform rewards"
            page.tree.selection_set([row])
            made = page._unlock()
            assert made is not None
            assert made.unlock[1] == (("UnlockedSpecials", "^SPEC_XOHELMET"),)
        finally:
            close(window)


def test_rotations_are_one_row_by_the_game_s_tie_a_true_pair_too(data):
    rows = [r for r in rewards.rewards_of(data, None, None)
            if r.kind in ("parts", "corvette")]
    (hull,) = [r for r in rows if r.kind == "corvette"]
    assert hull.id == "B_HULL_A" and set(hull.more) == {"B_HULL_B", "B_HULL_C"}
    (bay,) = [r for r in rows if "B_ALK_D" in (r.id, *r.more)]
    assert bay.id == "B_ALK_D" and bay.more == ("B_ALK_Z_D",) and bay.name == "Landing Bay"
    rooms = sorted(r.id for r in rows if r.id.startswith("FRE_ROOM"))
    assert rooms == ["FRE_ROOM_NPC1", "FRE_ROOM_NPC2"]   # a GroupID alone ties nothing


# --- a title's %NAME%: the save's player ------------------------------------------------------------

def _named_tables() -> dict:
    tables = _tables()
    tables["rewards.titles"]["T_FISH"] = {"game": {"ID": "T_FISH"}, "name_id": "T_FISH_NAME"}
    tables["text.english"]["T_FISH_NAME"] = "%NAME%, Fishmonger"
    return tables


def _player(raw: dict, name: str = "Tester") -> dict:
    """A made-up player of UID 123 on Steam, who discovered one thing."""
    raw["CommonStateData"]["UsedDiscoveryOwnersV2"] = [
        {"LID": "", "UID": "123", "USN": "", "PTK": "ST", "TS": 0}]
    raw["DiscoveryManagerData"] = {"DiscoveryData-v1": {"Store": {"Record": [
        {"OWS": {"LID": "", "UID": "123", "USN": name, "PTK": "ST", "TS": 1_790_000_000}}]}}}
    return raw


def test_a_title_says_the_player_s_name_or_drops_the_token(tmp_path):
    """A title on the Unlocks page says the player's name of the selected save for %NAME%;
    with no name, the token goes, as the game does."""
    data = gamedata.GameData(groups._write(tmp_path / "nmsdata", _named_tables()), "200")
    titles = {r.id: r.name for r in rewards.rewards_of(data, None, None, player="Tester")
              if r.kind == "titles"}
    assert titles["T_FISH"] == "Tester, Fishmonger"
    nameless = {r.id: r.name for r in rewards.rewards_of(data, None, None) if r.kind == "titles"}
    assert nameless["T_FISH"] == "Fishmonger"


def test_the_page_names_the_chosen_save_s_player(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _player(save("First")), name="First",
                             saved_at=1_790_000_000)
    testing.write_account(live, _account(plain=True))
    api.create_vault(tmp_path / "vault")
    root = groups._write(tmp_path / "nmsdata", _named_tables())
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("rewards")
            names = {page.tree.set(i, "name") for i in page.tree.get_children()}
            assert "Tester, Fishmonger" in names
            # shown only, never kept: the change held (its words and names, which the
            # changes log and the vault's journal keep) says the title without the player
            row = next(i for i in page.tree.get_children()
                       if page.tree.set(i, "name") == "Tester, Fishmonger")
            page.tree.selection_set([row])
            made = page._unlock()
            assert made is not None and made.unlock[1] == (("UnlockedTitles", "^T_FISH"),)
            assert made.unlock[2] == ("Fishmonger",)
            assert "Tester" not in made.what and "Fishmonger" in made.what
        finally:
            close(window)


def test_with_no_name_a_name_in_the_middle_leaves_a_mark():
    """With no player (Find items) "The %NAME% of Glass" read "The of Glass"."""
    assert rewards.with_name("The %NAME% of Glass", None) == "The ... of Glass"
    assert rewards.with_name("Director %NAME%", None) == "Director"
    assert rewards.with_name("%NAME%, Fishmonger", None) == "Fishmonger"
    assert rewards.with_name("The %NAME% of Glass", "Tester") == "The Tester of Glass"
