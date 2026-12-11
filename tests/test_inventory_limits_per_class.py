"""The Inventories page's limits for a freighter follow its class, as the freighter editor's do
(rules.inventory_limits ``Freighter.<class>.<inventory>``), not the class-free record (the
S-class most). Made-up game data, and the real data when NMS_SAVECRAFT_TEST_GAMEDATA is set
(read only)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import freightereditor as fe
from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_freighter_editor import game_data


def _freighter(field: str, cls: str | None, slots: int = 0) -> api.Inventory:
    valid = tuple((n % 10, n // 10) for n in range(slots))
    return api.Inventory("base", "freighter", None, field, ("BaseContext", "PlayerStateData", field),
                         10, max(1, -(-slots // 10)), valid, (), cls, None, ())


@pytest.mark.parametrize("cls", ["C", "B", "A", "S"])
def test_a_freighter_s_limits_are_its_class_s(tmp_path, cls):
    data = game_data(tmp_path / "d")
    for field in fe.CAPPED:
        got = ie.limits(_freighter(field, cls), data)
        assert got is not None and got["max_slots"] == fe.caps(data, cls)[field], (cls, field)


def test_a_c_class_freighter_has_no_slot_left_to_open_at_its_class_s_most(tmp_path):
    data = game_data(tmp_path / "d")
    most = fe.caps(data, "C")["FreighterInventory"]
    assert not ie.closed_slots(_freighter("FreighterInventory", "C", most), data)
    assert ie.closed_slots(_freighter("FreighterInventory", "S", most), data)


def test_a_freighter_of_no_known_class_has_no_limits(tmp_path):
    data = game_data(tmp_path / "d")
    assert ie.limits(_freighter("FreighterInventory", None), data) is None


@needs_gamedata
def test_the_real_data_gives_each_class_its_own_most():
    sets = sorted((GAMEDATA / "sets").glob("*/set.json"))
    data = gamedata.GameData(GAMEDATA, sets[-1].parent.name)
    most = {c: ie.limits(_freighter("FreighterInventory", c), data)["max_slots"]
            for c in ("C", "B", "A", "S")}
    assert most["C"] < most["B"] < most["A"] < most["S"]
    assert most == {c: fe.caps(data, c)["FreighterInventory"] for c in most}
