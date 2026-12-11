"""Products the game never puts in an inventory slot (user need 39: some are buildable but
can't appear in an inventory; the game data's ``rules.slot_sources``, nmsdata 1.15.0): they
are hidden. Real game data only (the unpacked game data folder, set NMS_SAVECRAFT_TEST_GAMEDATA);
skipped without it."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import gamedata, inventory_edits as ie, writer

from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA


@pytest.fixture(scope="module")
def data():
    if REAL is None or not (REAL / "sets").is_dir():
        pytest.skip("no unpacked game data here")
    found = gamedata.GameData(REAL, writer.newest_set(REAL).build)
    try:
        if not found.table("rules.slot_sources"):
            pytest.skip("this game data has no rules.slot_sources (nmsdata older than 1.15.0)")
    except gamedata.GameDataError:
        pytest.skip("this game data has no rules.slot_sources (nmsdata older than 1.15.0)")
    return found


EXOSUIT = SimpleNamespace(owner="exosuit", field="Inventory", slots=[], index=None,
                          context="base", valid=[])


@pytest.mark.parametrize("item", ["EXPD_POSTER19B", "S_SIGN_BAR1", "S_SIGN_BAR2", "S_SIGN_BAR3"])
def test_a_building_part_the_game_only_teaches_is_never_added(data, item):
    """The four: CONFIRMED in the game data; every path that hands them out
    learns them only."""
    assert ie.add_refused(EXOSUIT, item, "Product", data)


def test_no_building_part_marked_never_held_is_added(data):
    """(rules.slot_sources, held, false) -> refuse: CONFIRMED in the game data."""
    never = [k for k, r in data.table("rules.slot_sources").items()
             if r.get("item_table") == "items.product" and r.get("held") is False]
    assert never and all(ie.add_refused(EXOSUIT, k, "Product", data) for k in never)


def test_a_vendor_token_is_never_added(data):
    """A product with GiveRewardOnSpecialPurchase set is claimed, never held (PLAUSIBLE)."""
    tokens = [k for k, r in data.table("items.product").items()
              if (r.get("game") or {}).get("GiveRewardOnSpecialPurchase")]
    assert tokens and all(ie.add_refused(EXOSUIT, k, "Product", data) for k in tokens)


def test_a_building_part_the_game_does_put_in_a_slot_stays_allowed(data):
    """Fireworks, pick-up parts and the expedition rewards BLD_SKULL and SLIME_MED reach a slot
    in the game: allowed now, and after the rule (the game data: 27 of 438)."""
    held = [k for k, r in data.table("rules.slot_sources").items()
            if r.get("item_table") == "items.product" and r.get("held") is True]
    assert "BLD_SKULL" in held and "SLIME_MED" in held
    refused = {k: why for k in held if (why := ie.add_refused(EXOSUIT, k, "Product", data))}
    assert refused == {}
