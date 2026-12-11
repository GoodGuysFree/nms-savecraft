"""A readable mission list (not internal ids, guide and lore entries, %SETTLEMENT% unfilled; nmsdata
1.10.0 has each stage's objective text): only missions the game's log names, each stage in the
game's words. Made-up data."""
from __future__ import annotations

from nms_savecraft import missions

from .test_missions import data, entry, record, stage  # noqa: F401 - fixture
from .test_missions import MISSIONS, mission, save


def test_only_a_mission_with_a_title_is_listed_and_never_a_guide(data):
    root = save()
    assert missions.listed(mission(root, data, "STORY1"))         # titled (see test_missions)
    assert not missions.listed(mission(root, data, "CHAIN"))      # no title: an internal id
    assert not missions.listed(mission(root, data, "GUIDE1"))     # a guide, titled or not


def test_a_stage_reads_as_the_game_s_objective(data):
    m = mission(save(), data, "STORY1")
    assert missions.stage_label(m, 1) == "1: Find the beacon"                    # objective_id
    assert missions.stage_label(m, 2) == "2: Look for signs of ..."              # its tip
    assert missions.stage_label(m, 0) == "0: Wait for conditions"     # none: as before
    assert missions.stage_label(m, 5) == "5: finished"


def test_a_value_the_game_fills_is_never_shown_as_its_token_nor_guessed(data):
    m = mission(save(), data, "STORY1")
    assert "%" not in missions.stage_label(m, 2) and "settlement" not in missions.stage_label(m, 2)


def test_the_game_s_own_repair_is_named_by_what_it_mends(data):
    fix = mission(save(), data, "FIX1")
    assert missions.repair_name(fix) == "Give the stone back"
    assert MISSIONS["FIX1"]["self_repair"]["case"] == "give the stone back"
