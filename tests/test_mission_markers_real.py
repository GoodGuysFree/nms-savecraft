"""Moving a mission past a stage that starts a marker, on the real game data's missions (the
unpacked game data folder, set NMS_SAVECRAFT_TEST_GAMEDATA; read only): finishing is never
refused for it, a mission at a reward that starts a marker moves on one stage, and no refusal
names the stage the mission is at."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata, missions
from nms_savecraft.edits import EditError

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_missions import entry

pytestmark = needs_gamedata


def _eventless_reward_marker(s: dict) -> bool:
    return missions.SCAN_REWARD in (s.get("reward_kinds") or []) and not s.get("scan_event")


@pytest.fixture(scope="module")
def data():
    newest = gamedata.sets(GAMEDATA)[-1]
    return gamedata.GameData(GAMEDATA, newest.build)


def _mission(data, mid, at):
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "MissionVersion": data.mission_version, "CurrentMissionID": f"^{mid}",
        "CurrentMissionSeed": 0, "PreviousMissionID": f"^{mid}", "PreviousMissionSeed": 0,
        "MissionProgress": [entry(mid, at)]}}})
    return root, next(m for m in missions.missions(root, data) if m.id == mid)


@pytest.fixture(scope="module")
def marked(data):
    """The missions Savecraft changes that hold a reward starting a marker the data names no
    scan event for."""
    found = []
    for mid, rec in data.table("missions").items():
        stages = [s for s in rec.get("stages") or [] if isinstance(s, dict)]
        if isinstance(rec.get("finished"), int) and any(map(_eventless_reward_marker, stages)):
            root, m = _mission(data, mid, 0)
            if not missions.why_not(root, m):
                found.append(mid)
    assert found
    return found


def test_finish_is_never_refused_at_any_stage(data, marked):
    for mid in marked:
        _root, m = _mission(data, mid, 0)
        for at in range(m.finished):
            root, m = _mission(data, mid, at)
            missions.step_to(root, m, m.finished)


def test_at_a_reward_that_starts_a_marker_it_moves_on_one_stage(data, marked):
    for mid in marked:
        _root, m = _mission(data, mid, 0)
        for at, s in enumerate(m.stages[:m.finished]):
            if _eventless_reward_marker(s):
                root, m = _mission(data, mid, at)
                missions.step_to(root, m, at + 1)


def test_no_refusal_names_the_stage_the_mission_is_at(data, marked):
    for mid in marked:
        _root, m = _mission(data, mid, 0)
        for at in range(m.finished):
            root, m = _mission(data, mid, at)
            for k in range(at + 1, m.finished):
                try:
                    missions.step_to(root, m, k)
                except EditError as no:
                    assert f"stage {at} instead" not in str(no), (mid, at, k, str(no))
