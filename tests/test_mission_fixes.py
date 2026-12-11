"""Mission fixes, each test-first. Made-up saves and game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, missions
from nms_savecraft.edits import EditError

from .test_missions import MISSIONS, applied, entry, progress, psd, record, stage

MORE = {
    "EGG": record("Guide", "AllModes", [
        stage("Wait"), stage("StartScanEventSpecific", scan_event="SE_EGG"),
        stage("GetToScanEvent", scan_event="SE_EGG"), stage("Reward")]),
    "GIFT": record(stages=[stage("Wait"), stage("Reward", reward="R",
                                                 reward_kinds=["GcRewardScanEvent"]),
                           stage("WaitForConditions"), stage("Reward")]),
    "GROUPED": {**record(stages=[stage("Wait")] * 6),
                "groups": [{"first": 2, "end": 5, "repeat": "None", "conditions_empty": False,
                            "debug": "skip all this if"}]},
    "SIGNAL": record(stages=[stage("Wait"), stage("BroadcastMessage", debug="send done"),
                             stage("Wait")]),
    "IDLE": record("Guide", "AllModes", [stage("Wait"), stage("Wait")]),
}


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "nmsdata"
    shard = "tables/missions/a.json"
    (root / shard).parent.mkdir(parents=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": "missions",
                                          "records": {**MISSIONS, **MORE}}), encoding="utf-8")
    (root / "sets" / "1").mkdir(parents=True)
    (root / "sets" / "1" / "set.json").write_text(json.dumps({
        "format": 1, "set": "1", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": {"missions": {"key": "id", "shards": [shard], "status": "complete"}}}),
        encoding="utf-8")
    return gamedata.GameData(root, "1")


def save(*entries, current="EGG", previous="IDLE"):
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "MissionVersion": 41, "CurrentMissionID": f"^{current}", "CurrentMissionSeed": 0,
        "PreviousMissionID": f"^{previous}", "PreviousMissionSeed": 0,
        "MissionProgress": list(entries) + [entry("OTHER", -1)]}}})


def mission(root, data, mid):
    return next(m for m in missions.missions(root, data) if m.id == mid)


def test_no_skip_past_a_specific_marker_a_later_stage_waits_for(data):
    root = save(entry("EGG", 0))
    with pytest.raises(EditError, match="stage 1 instead"):
        missions.step_to(root, mission(root, data, "EGG"), 2)    # stage 2 waits for it


def test_at_a_specific_marker_the_refusal_never_names_the_stage_it_is_at(data):
    root = save(entry("EGG", 1))
    with pytest.raises(EditError) as no:
        missions.step_to(root, mission(root, data, "EGG"), 2)
    said = str(no.value)
    assert "stage 1 instead" not in said and "where it is now" in said


def test_no_skip_past_a_reward_that_starts_a_marker(data):
    root = save(entry("GIFT", 0))
    with pytest.raises(EditError, match="stage 1 instead"):
        missions.step_to(root, mission(root, data, "GIFT"), 3)


def test_finish_is_never_refused_for_a_marker_no_stage_after_it_waits_for(data):
    for at in (0, 1, 2):
        root = save(entry("GIFT", at))
        edit = missions.step_to(root, mission(root, data, "GIFT"), 4)
        assert api.get(progress(applied(root, edit), "GIFT"), "Progress") == 4


def test_stuck_at_a_reward_that_starts_a_marker_it_moves_on_one_stage(data):
    root = save(entry("GIFT", 1))
    edit = missions.step_to(root, mission(root, data, "GIFT"), 2)
    assert api.get(progress(applied(root, edit), "GIFT"), "Progress") == 2


def test_stuck_at_a_reward_marker_a_longer_skip_names_the_next_stage(data):
    root = save(entry("GIFT", 1))
    with pytest.raises(EditError) as no:
        missions.step_to(root, mission(root, data, "GIFT"), 3)
    said = str(no.value)
    assert "stage 2" in said and "stage 1 instead" not in said


def test_tracking_never_moves_to_a_mission_that_does_not_run(data):
    root = save(entry("EGG", 3), entry("IDLE", -1), entry("SIGNAL", 1))
    edit = missions.step_to(root, mission(root, data, "EGG"), 4)        # finish
    after = psd(applied(root, edit))
    assert api.get(after, "CurrentMissionID") == "^SIGNAL"              # one that runs


def test_with_nothing_else_running_the_question_says_the_log_still_points_at_it(data):
    root = save(entry("EGG", 3), current="EGG", previous="EGG")
    edit = missions.step_to(root, mission(root, data, "EGG"), 4)
    assert "log" in edit.ask and api.get(psd(applied(root, edit)), "CurrentMissionID") == "^EGG"


def test_a_mission_moved_since_it_was_shown_is_not_changed_from_the_window(data):
    from nms_savecraft.gui import actions
    root = save(entry("GROUPED", 3))
    shown = mission(root, data, "GROUPED")
    now = save(entry("GROUPED", 0))
    build = actions._mission_edit(shown, data, lambda r, m: missions.step_to(r, m, 1))
    with pytest.raises(EditError, match="moved"):
        build(now)


def test_the_group_note_is_said_only_where_a_group_has_conditions(data):
    root = save(entry("GROUPED", 5), entry("SIGNAL", 2))
    inside = missions.step_to(root, mission(root, data, "GROUPED"), 3)
    assert "stage 5" in inside.ask                     # the game may move on to its end
    back = missions.step_to(root, mission(root, data, "SIGNAL"), 0)
    assert "conditions" not in back.ask


def test_a_skip_into_a_group_with_conditions_says_so(data):
    root = save(entry("GROUPED", 0))
    edit = missions.step_to(root, mission(root, data, "GROUPED"), 3)
    assert "stage 5" in edit.ask


def test_a_broadcast_message_is_not_skipped_quietly(data):
    root = save(entry("SIGNAL", 1))
    edit = missions.step_to(root, mission(root, data, "SIGNAL"), 2)
    assert "Broadcast message" in edit.ask
