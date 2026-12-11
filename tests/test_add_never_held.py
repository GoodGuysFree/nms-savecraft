"""Add item offers only what the game can hold in a slot, from the game's data: a BuildingPart whose
rules.slot_sources row says it is never held (posters and signs that are built, never carried), and
a vendor token (game.GiveRewardOnSpecialPurchase: claiming it runs its reward, the token itself is
never added). The real 7.15.1 data, read only."""
from __future__ import annotations

import pytest

from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie

from .conftest import newest_build  # noqa: E402

from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL)


@pytest.fixture(scope="module")
def data():
    if not BUILD or not (REAL / "sets" / BUILD).is_dir():
        pytest.skip("no unpacked game data here")
    found = gamedata.GameData(REAL, BUILD)
    if not found.table("rules.slot_sources"):
        pytest.skip("game data older than nmsdata 1.15.0")
    return found


@pytest.mark.parametrize("item", ["EXPD_POSTER19B", "S_SIGN_BAR1", "S_SIGN_BAR2", "S_SIGN_BAR3"])
def test_a_building_part_the_game_never_holds_is_not_added(data, item):
    assert "never" in ie.add_refused(None, item, "Product", data)


def test_a_vendor_token_is_not_added(data):
    assert ie.add_refused(None, "EXPD_EGG_14", "Product", data)


def test_a_building_part_the_game_does_hold_is_still_added(data):
    held = next(k for k, v in data.table("rules.slot_sources").items()
                if v.get("held") and v.get("item_table") == "items.product")
    assert ie.add_refused(None, held, "Product", data) is None


def test_the_add_item_list_leaves_them_out(data):
    from nms_savecraft.gui.pages_inventory import catalog
    ids = {row[1] for row in catalog(data)}
    assert not ids & {"EXPD_POSTER19B", "S_SIGN_BAR1", "EXPD_EGG_14"}
    assert "FUEL1" in ids


@pytest.mark.parametrize("item", ["EGG1", "EGG10", "EGG18"])
def test_a_bare_egg_item_is_not_added(data, item):
    """Add item used to list "Companion Egg" x18. ^EGG<n> names Eggs[n-1] of its save; a
    bare one would hatch nothing (copies.copy_egg makes them with their record)."""
    assert ie.add_refused(None, item, "Product", data)


@pytest.mark.parametrize("item", ["U_TECHBOX_ALIEN", "U_TECHPACK_ALIE", "U_TECHPACK_CORE",
                                  "U_TECHBOX_CORE"])
def test_a_template_named_after_its_technology_is_not_added(data, item):
    """Add item used to list "%NAME% Implant": the game fills the name from the
    technology the box carries; a bare one carries none."""
    assert ie.add_refused(None, item, "Product", data)


@pytest.mark.parametrize("item, kind", [("BUI_STANDING_DN", "Substance"), ("UNITS", "Substance"),
                                        ("QUICKSILVER", "Substance"), ("S23_PRISMS_EGG", "Product"),
                                        ("CHART_BUILDER", "Product")])
def test_an_id_the_game_only_shows_is_not_added(data, item, kind):
    """The game's data (nmsdata 1.18.0 rules.never_held): popup and currency tokens,
    message icons and cut content are never held."""
    if not data.table("rules.never_held"):
        pytest.skip("game data older than nmsdata 1.18.0")
    assert ie.add_refused(None, item, kind, data)


@pytest.mark.parametrize("item", ["BLD_SHIPBREAK4", "BIOSHIP_COMP5_0"])
def test_what_the_game_does_hold_stays_addable(data, item):
    assert ie.add_refused(None, item, "Product", data) is None
