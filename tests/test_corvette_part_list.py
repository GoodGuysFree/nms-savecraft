"""A corvette's parts as text, by name and count (a viewer's wish, GGF 2026-12-29): Ship slots'
Copy part list puts them on the clipboard."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.edits import EditError

from .test_corvette_foreign_parts import _obj
from .test_corvettes import CORVETTE, MINE, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1


def _built():
    design = base("PlayerShipBase", MINE, 1, parts=3, ts=T1)          # 3 x S_PART
    design["Objects"] += [_obj("^B_HUL_A", 10), _obj("^B_HUL_A", 11)]
    return testing.obfuscated(save("Built", [
        ship("Swift", FIGHTER), ship("Hall", CORVETTE, T1), empty_ship()],
        [base("HomePlanetBase", MINE), design]))


def test_the_part_list_names_each_part_with_its_count_most_first():
    text = shipslots.part_list(_built(), 1, name="Hall")
    lines = text.splitlines()
    assert lines[0] == "Hall: 5 parts"
    assert lines[1].startswith("3 x ") and lines[2].startswith("2 x ")
    assert len(lines) == 3


def test_a_ship_with_no_design_has_no_part_list():
    with pytest.raises(EditError, match="no design linked"):
        shipslots.part_list(_built(), 0)


def test_copies_of_a_part_are_one_line():
    """Review 2026-12-30: "STA_50.001" counts with "STA_50", not as a line of its own."""
    from .test_corvette_foreign_parts import _griefed
    text = shipslots.part_list(_griefed(), 1, name="Hall")
    assert text.splitlines()[0] == "Hall: 7 parts"
    sta = [line for line in text.splitlines() if "STA_50" in line or "3 x" in line]
    assert not any(".00" in line or ".04" in line for line in text.splitlines())
    assert sta
