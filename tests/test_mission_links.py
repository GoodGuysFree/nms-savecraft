"""Fix a mission says what a step does to other missions (GGF 2026-12-24, response 109,
nmsdata 1.38.0 stages[].links): each step names the missions the log shows that it starts,
finishes, cancels or lets go on; moving on past such a step says what is lost, and moving
back (or Restart) says loudly which finished missions start again from their beginning.
Made-up saves and game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, missions

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_missions import applied, entry, progress, record, stage


def start(target, **more):
    return {"kind": "start", "source": "stage", "target": target,
            "type": "GcMissionSequenceStartMission", **more}


def given(target, **more):
    return {"kind": "start", "source": "reward", "reward": "R_X", "target": target,
            "type": "GcRewardMission", **more}


TABLE = {
    "CHAIN": {**record("Primary", "AllModes", [
        stage("Wait"),
        stage("StartMission", links=[start("NEWQ"), start("HID"), start("DONE2")]),
        stage("Reward", reward="R_X", links=[given("DONEQ")]),
        stage("Wait", objective_group=1, objective_id="OBJ1"),
        stage("BroadcastMessage", links=[{"kind": "message", "source": "stage",
                                          "target": "MSG", "type": "x"}]),
        stage("CompleteMission", links=[{"kind": "complete", "source": "stage",
                                         "target": "RUNQ", "type": "x"},
                                        {"kind": "set_current", "source": "stage",
                                         "target": "RUNQ", "type": "x"}]),
        stage("Reward", reward="R_PICK", links=[
            given("P1", pick={"chance": 1.0, "choice": "Random"}),
            given("P2", pick={"chance": 1.0, "choice": "Random"})]),
        stage("Wait", objective_group=2, objective_id="OBJ2")]),
        "title_id": "C_TITLE"},
    "NEWQ": {**record(stages=[stage("Wait")]), "title_id": "N_TITLE"},
    "DONEQ": {**record(stages=[stage("Wait")]), "title_id": "D_TITLE"},
    "DONE2": {**record(stages=[stage("Wait")]), "title_id": "D2_TITLE"},
    "RUNQ": {**record(stages=[stage("Wait"), stage("Wait")]), "title_id": "R_TITLE"},
    "P1": {**record(stages=[stage("Wait")]), "title_id": "P1_TITLE"},
    "P2": {**record(stages=[stage("Wait")]), "title_id": "P2_TITLE"},
    "HID": record(stages=[stage("Wait")]),
}
WORDS = {"C_TITLE": "The Chain", "N_TITLE": "New Quest", "D_TITLE": "Done Quest",
         "D2_TITLE": "Done Too", "R_TITLE": "Run Quest", "P1_TITLE": "Pick One",
         "P2_TITLE": "Pick Two", "OBJ1": "Find it", "OBJ2": "Go home"}
MESSAGES = {"MSG": {"listeners": [{"as": "stage", "mission": "RUNQ", "stage": 0}],
                    "senders": [{"mission": "CHAIN", "source": "stage", "stage": 4}]}}


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "nmsdata"
    tables = {}
    for name, records in (("missions", TABLE), ("text.english", WORDS),
                          ("rules.mission_messages", MESSAGES)):
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        tables[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "1").mkdir(parents=True)
    (root / "sets" / "1" / "set.json").write_text(json.dumps({
        "format": 1, "set": "1", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": tables}), encoding="utf-8")
    return gamedata.GameData(root, "1")


def save(at=0):
    psd = {"MissionVersion": 41, "CurrentMissionID": "^CHAIN", "CurrentMissionSeed": 0,
           "PreviousMissionID": "^CHAIN", "PreviousMissionSeed": 0,
           "MissionProgress": [entry("CHAIN", at), entry("DONEQ", 1),
                               entry("DONE2", 0x7FFFFFFF), entry("RUNQ", 0),
                               entry("IDLE", -1)]}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": psd}})


def chain(root, data):
    return next(m for m in missions.missions(root, data) if m.id == "CHAIN")


def test_a_step_names_what_it_does_to_missions_the_log_shows(data):
    m = chain(save(), data)
    said = {k: missions.link_words(m, k) for k in range(len(m.stages))}
    assert said[1] == ["starts New Quest and Done Too"]         # the hidden one left out
    assert said[2] == ["starts Done Quest"]
    assert said[4] == ["lets Run Quest go on"]
    assert said[5] == ["finishes Run Quest"]                    # tracking is not said
    assert said[6] == ["starts one of: Pick One or Pick Two"]
    assert said[0] == said[3] == said[7] == []


def test_steps_carry_their_links(data):
    root = save()
    m = chain(root, data)
    every = missions.steps(m, root, every=True)
    assert every[1].links == "starts New Quest and Done Too"
    assert every[0].links == ""


def test_moving_on_says_what_the_skipped_steps_would_have_done(data):
    root = save(at=0)
    m = chain(root, data)
    lost = missions.skipped_links(root, m, 7)
    assert lost == ["New Quest and a hidden mission: will not start",
                    "Pick One or Pick Two: may not start",
                    "Run Quest: will not be finished",
                    "Run Quest: will not be told to go on"]
    edit = missions.step_to(root, m, 7)
    assert "Other missions: New Quest and a hidden mission: will not start" in edit.ask
    assert "The game does not do it later." in edit.ask
    after = applied(root, edit)
    assert api.get(progress(after, "CHAIN"), "Progress") == 7


def test_a_finished_or_running_target_is_not_lost_by_a_skip(data):
    root = save(at=2)                               # past the starts of New Quest and others
    m = chain(root, data)
    lost = missions.skipped_links(root, m, 3)       # skips only the start of Done Quest
    assert lost == []                               # it is finished: nothing to lose
    assert "Other missions" not in missions.step_to(root, m, 3).ask


def test_moving_back_warns_first_which_finished_missions_start_again(data):
    root = save(at=7)
    m = chain(root, data)
    edit = missions.step_to(root, m, 0)
    # the reward's start resets a finished mission; a start stage without Restart does not
    assert edit.ask.startswith("Careful: when these steps run again, finished missions start "
                               "again from their beginning: Done Quest.")
    assert "Done Too" not in edit.ask


def test_moving_back_short_of_the_start_says_nothing_of_it(data):
    root = save(at=7)
    m = chain(root, data)
    assert "Careful" not in missions.step_to(root, m, 3).ask


def test_a_start_stage_that_restarts_resets_a_finished_mission(data):
    m = chain(save(at=7), data)
    m.stages[1]["links"][2] = start("DONE2", restart=True)
    try:
        assert missions.restarted_links(save(at=7), m, 0, 6) == "Done Too and Done Quest"
    finally:
        m.stages[1]["links"][2] = start("DONE2")


def test_restart_warns_which_finished_missions_start_again(data):
    root = save(at=7)
    m = chain(root, data)
    edit = missions.restart(root, m)
    assert edit.ask.startswith("Careful: when its steps run again, finished missions start "
                               "again from their beginning: Done Quest.")


def test_the_steps_list_shows_other_missions(data, app):
    from nms_savecraft.gui import missionfix
    from .test_mission_window import _drive
    root = save(at=6)                       # the current step is shown though the log hides it
    running = [chain(root, data)]
    seen, errors = {}, []

    def go(win):
        p = win.parts
        win.update()
        seen["links"] = [p["steps"].set(i, "links") for i in p["steps"].get_children()]
        win.destroy()
    _drive(app, go, errors)
    missionfix.window(app, root, running, [])
    assert not errors, errors
    assert "starts one of: Pick One or Pick Two" in seen["links"]
