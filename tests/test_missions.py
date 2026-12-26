"""A stuck mission moved on, back or restarted (user need 14; as the game does it; the
game data's missions table). Made-up saves and game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, missions
from nms_savecraft.edits import EditError

TYPES = ["None", "MissionGiver", "MissionGiverReference", "Primary"] + [
    f"Secondary{i}" for i in range(1, 10)]


def stage(kind, **more):
    return {"type": f"GcMissionSequence{kind}", **more}


def record(cls="Secondary", auto="None", stages=(), **more):
    stages = list(stages)
    return {"class": cls, "auto_start": auto, "stage_numbers": "matches_table_v40",
            "prefix": 0, "finished": len(stages), "stages": stages, "groups": [],
            "table": "coremissiontable", **more}


MISSIONS = {
    "STORY1": record("Primary", stages=[stage("WaitForConditions"),
                                        stage("Reward", reward="R1", objective_id="OBJ_BEACON"),
                                        stage("StartScanEvent", scan_event="SE1",
                                              objective_id="OBJ_NO_TEXT",
                                              objective_tip_id="TIP_SETTLE"),
                                        stage("WaitForScanEvent", scan_event="SE1"),
                                        stage("ShowMessage")], title_id="STORY_T"),
    "CHAIN": record(stages=[stage("Wait"), stage("StartScanEvent", scan_event="SE2"),
                            stage("WaitForScanEvent", scan_event="SE2"), stage("Reward")]),
    "GUIDE1": record("Guide", "AllModes", [stage("Wait"), stage("ShowMessage"),
                                           stage("Reward", reward="R2")], title_id="GUIDE_T"),
    "FIX1": record("Guide", "AllModes", [stage("WaitForConditions"), stage("Reward")],
                   self_repair={"case": "give the stone back"}),
    "SEASON1": record("Seasonal", "Seasonal", [stage("Wait"), stage("Wait")]),
    "COMM1": record(stages=[stage("Wait"), stage("Wait")], community=True),
    "WITHHELD": {"class": "Secondary", "stage_numbers": "withheld"},
}


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "nmsdata"
    tables = {}
    for name, records in (("missions", MISSIONS),
                          ("text.english", {"GUIDE_T": "First Steps", "STORY_T": "The Story",
                                           "OBJ_BEACON": "Find the beacon",
                                           "TIP_SETTLE": "Look for signs of %SETTLEMENT%"})):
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


def people(ua):
    return [{"UA": ua if i == 1 else 0, "BuildingSeed": [False, "0x0"],
             "BuildingLocation": [0.0, 0.0, 0.0], "ParticipantType": {"ParticipantType": t}}
            for i, t in enumerate(TYPES)]


def entry(mid, progress, data=0, stat=0, ua=0, seed=0):
    return {"Mission": f"^{mid}", "Progress": progress, "Seed": seed, "Data": data,
            "Stat": stat, "Participants": people(ua)}


def save(version=41):
    psd = {"MissionVersion": version, "CurrentMissionID": "^GUIDE1", "CurrentMissionSeed": 0,
           "PreviousMissionID": "^STORY1", "PreviousMissionSeed": 0,
           "MissionProgress": [entry("STORY1", 3, data=5), entry("CHAIN", 0),
                               entry("GUIDE1", 1, stat=3, ua=77), entry("FIX1", 2),
                               entry("OTHER", -1), entry("SEASON1", 1), entry("COMM1", 1),
                               entry("WITHHELD", 1), entry("NOPE", 1)]}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd},
                               "ExpeditionContext": {"PlayerStateData": {
                                   "MissionVersion": 38,
                                   "MissionProgress": [entry("GUIDE1", 1)]}}})


def mission(root, data, mid, context="BaseContext"):
    return next(m for m in missions.missions(root, data) if m.id == mid and m.context == context)


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def psd(root):
    return api.get(root, "BaseContext", "PlayerStateData")


def progress(root, mid):
    e = next(e for e in api.items(psd(root), "MissionProgress") if api.get(e, "Mission") == f"^{mid}")
    return e


def test_the_missions_are_listed_with_their_stages_and_titles(data):
    root = save()
    m = mission(root, data, "GUIDE1")
    assert (m.title, m.progress, m.finished, m.running) == ("First Steps", 1, 3, True)
    assert missions.stage_label(m, 2) == "2: Reward" and missions.stage_label(m, 3) == "3: finished"
    assert mission(root, data, "STORY1").title == "The Story"
    assert mission(root, data, "CHAIN").title == "CHAIN"            # no title: its id


@pytest.mark.parametrize("mid, context, why", [
    ("GUIDE1", "ExpeditionContext", "numbers this mission"),   # MissionVersion 38
    ("SEASON1", "BaseContext", "expedition milestone"),
    ("COMM1", "BaseContext", "community"),
    ("WITHHELD", "BaseContext", "cannot tell"),
    ("NOPE", "BaseContext", "does not know"),
])
def test_what_savecraft_never_changes_is_said(data, mid, context, why):
    root = save()
    m = mission(root, data, mid, context)
    assert why in missions.why_not(root, m)
    with pytest.raises(EditError, match="does not change this mission"):
        missions.step_to(root, m, 0)


def test_a_step_back_says_its_rewards_come_again(data):
    root = save()
    m = mission(root, data, "STORY1")
    edit = missions.step_to(root, m, 1)
    assert "runs again" in edit.ask and "1 of them give a reward" in edit.ask
    assert "main story" in edit.ask
    e = progress(applied(root, edit), "STORY1")
    assert (api.get(e, "Progress"), api.get(e, "Data")) == (1, 0)


def test_a_skip_says_what_is_lost(data):
    root = save()
    edit = missions.step_to(root, mission(root, data, "STORY1"), 4)
    assert "Wait for scan event" in edit.ask
    assert api.get(progress(applied(root, edit), "STORY1"), "Progress") == 4


def test_a_skip_never_passes_a_marker_a_later_stage_waits_for(data):
    root = save()
    m = mission(root, data, "CHAIN")
    with pytest.raises(EditError, match="stage 1 instead"):
        missions.step_to(root, m, 2)
    quiet = missions.step_to(root, m, 1)               # over a wait only: nothing lost
    assert quiet.ask == "" and quiet.what == "move mission 'CHAIN' on to stage 1"


def test_finishing_a_tracked_mission_tracks_the_one_before(data):
    root = save()
    edit = missions.step_to(root, mission(root, data, "GUIDE1"), 3)
    after = applied(root, edit)
    assert edit.what == "finish mission 'First Steps'"
    assert api.get(progress(after, "GUIDE1"), "Progress") == 3
    assert api.get(psd(after), "CurrentMissionID") == "^STORY1"


def test_a_restart_is_the_game_s_own_reset(data):
    root = save()
    edit = missions.restart(root, mission(root, data, "GUIDE1"))
    e = progress(applied(root, edit), "GUIDE1")
    assert (api.get(e, "Progress"), api.get(e, "Data"), api.get(e, "Stat")) == (-1, 0, 0)
    parts = api.items(e, "Participants")
    assert len(parts) == 13 and all(api.get(p, "UA") == 0 for p in parts)
    assert [api.get(p, "ParticipantType", "ParticipantType") for p in parts] == TYPES
    assert "starts again" in edit.ask


def test_a_mission_the_game_does_not_start_by_itself_is_not_reset(data):
    root = save()
    with pytest.raises(EditError, match="by itself"):
        missions.restart(root, mission(root, data, "STORY1"))


def test_the_game_s_own_repairs_are_offered_and_run_again(data):
    root = save()
    (fix,) = missions.repairs(root, data)
    edit = missions.restart(root, fix)
    assert edit.what == "run the game's repair mission 'FIX1' again"
    assert "give the stone back" in edit.ask
    assert api.get(progress(applied(root, edit), "FIX1"), "Progress") == -1


def test_a_mission_moved_on_since_it_was_read_is_not_changed(data):
    root = save()
    m = mission(root, data, "STORY1")
    progress(root, "STORY1")[next(k for k in progress(root, "STORY1")
                                  if progress(root, "STORY1")[k] == 3)] = 4
    with pytest.raises(EditError, match="moved on"):
        missions.step_to(root, m, 1)


def test_the_saves_page_moves_a_mission_back_after_its_question(data, tmp_path, monkeypatch):
    """Fix a mission: the mission picked in the window, a step picked in its steps, Move
    mission here; the change asks first."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, {"CommonStateData": {"SaveName": "First"}, "BaseContext": {
        "PlayerStateData": {"MissionVersion": 41, "CurrentMissionID": "^GUIDE1",
                            "CurrentMissionSeed": 0, "PreviousMissionID": "^STORY1",
                            "PreviousMissionSeed": 0, "UniverseAddress": {"RealityIndex": 0},
                            "MissionProgress": [entry("STORY1", 3, data=5),
                                                entry("OTHER", -1)]}}}, name="First",
                             base_version=4234)
    asked, seen = [], {}
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a[1]) or True)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(data.root)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        window.withdraw()
        try:
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("saves")
            row = next(i for i in page.tree.get_children() if page.tree.set(i, "name") == "First")
            page.tree.selection_set([row])

            def steps(win):
                p = win.parts
                seen["missions"] = [p["missions"].set(i, "mission") for i in p["rows"]]
                seen["steps"] = [(s.state, s.words) for s in p["shown"].values()]
                seen["said"] = str(p["said"].cget("text"))
                beacon = next(i for i, s in p["shown"].items() if s.words == "Find the beacon")
                p["steps"].selection_set(beacon)
                win.update()
                p["buttons"]["Move mission here"].invoke()
            _drive_fix(window, steps)
            change = page._mission()
            assert change is not None and change.what == "move mission 'The Story' back to stage 1"
            assert seen["missions"] == ["The Story: Wait for scan event"]
            assert seen["steps"][0] == ("done", "Find the beacon")
            assert seen["steps"][-1][0] == "now" and "log does not show" in seen["steps"][-1][1]
            assert "marker" in seen["said"]
            assert asked and "runs again" in asked[0]
        finally:
            close(window)


def _drive_fix(app, steps, every=60, most=150):
    """Run ``steps(win)`` on the Fix a mission window once it is open."""
    tries = {"n": 0}

    def go():
        tries["n"] += 1
        win = next((w for w in app.winfo_children() if hasattr(w, "parts")
                    and "steps" in w.parts), None)
        if win is None:
            if tries["n"] < most:
                app.after(every, go)
            return
        steps(win)
    app.after(every, go)


def test_a_mission_waiting_at_a_marker_is_shown_with_the_stage_that_makes_it_again(data):
    """The most common shape of a stuck mission."""
    root = save()
    hint = missions.stuck(mission(root, data, "STORY1"))          # at 3, waits for SE1
    assert hint is not None and hint.stage == 2 and "marker" in hint.text
    assert missions.stuck(mission(root, data, "GUIDE1")) is None


def test_a_log_tracking_a_mission_that_does_not_run_is_told(data):
    root = save()
    assert missions.tracking_note(root, data, "BaseContext") == ""
    api.get(root, "BaseContext", "PlayerStateData")[next(
        k for k in psd(root) if api.get(psd(root), "CurrentMissionID") == psd(root)[k])] = "^FIX1"      # finished
    assert "FIX1" in missions.tracking_note(root, data, "BaseContext")


# --- NMS 7.16: MissionVersion 42 ---


def _version(data, n):
    """The set ``data`` as one whose game data says its MissionVersion is ``n`` (nmsdata
    1.24.0: set.json game.mission_version)."""
    data.info["game"]["mission_version"] = n
    return data


def test_the_mission_version_comes_from_the_game_data(data):
    assert data.mission_version == 41               # a set from before 1.24.0: 7.14-7.15.1
    assert _version(data, 42).mission_version == 42


def test_a_7_16_save_s_missions_are_changed_with_7_16_game_data(data):
    _version(data, 42)
    root = save(version=42)
    assert missions.why_not(root, mission(root, data, "GUIDE1")) == ""


def _older(data, missions_, version=41, build="0"):
    """An older set beside ``data``'s, of MissionVersion ``version``, whose missions table is
    ``missions_`` (the game data before an update)."""
    shard = f"tables/missions/{build}.json"
    (data.root / shard).write_text(json.dumps({"format": 1, "table": "missions",
                                               "records": missions_}), encoding="utf-8")
    (data.root / "sets" / build).mkdir(parents=True)
    (data.root / "sets" / build / "set.json").write_text(json.dumps({
        "format": 1, "set": build, "game": {"release": "7.13", "base_versions": [4233],
                                            "mission_version": version},
        "tables": {"missions": {"key": "id", "shards": [shard], "status": "complete"}}}),
        encoding="utf-8")


def test_a_7_15_save_s_missions_are_changed_with_7_16_game_data_in_its_own_numbering(data):
    """A mission whose stage list 7.16 (42) left as 7.15.1's (41) is changed in a 7.15 save;
    progress is written in the save's own MissionVersion."""
    _version(data, 42)
    _older(data, MISSIONS)
    root = save(version=41)
    m = mission(root, data, "GUIDE1")
    assert missions.why_not(root, m) == ""
    after = applied(root, missions.step_to(root, m, 2))
    assert api.get(after, "BaseContext", "PlayerStateData", "MissionVersion") == 41


def test_a_save_numbering_missions_otherwise_than_the_game_data_is_not_changed(data):
    _version(data, 42)
    root = save(version=40)                         # older than 7.14, 7.16 game data
    why = missions.why_not(root, mission(root, data, "GUIDE1"))
    assert "numbers this mission" in why and "7.14" not in why


def test_patch_day_refuses_only_the_missions_the_update_changed(data):
    """P25: a save of the older MissionVersion keeps every mission the update left numbered
    alike; one whose stages changed, or that the older data withheld, is refused."""
    _version(data, 42)
    before = json.loads(json.dumps(MISSIONS))
    before["CHAIN"]["stages"].insert(1, stage("Wait"))          # renumbered by the update
    before["CHAIN"]["finished"] += 1
    before["STORY1"]["stages"][1]["reward"] = "R_OLD"           # same steps, other reward
    before["GUIDE1"] = {"class": "Guide", "stage_numbers": "withheld"}
    _older(data, before)
    root = save(version=41)
    assert missions.why_not(root, mission(root, data, "STORY1")) == ""
    for mid in ("CHAIN", "GUIDE1"):
        why = missions.why_not(root, mission(root, data, mid))
        assert "a game update changed it" in why


def test_a_save_of_a_newer_game_waits_for_a_newer_savecraft(data):
    _version(data, 42)
    _older(data, MISSIONS)
    root = save(version=43)
    why = missions.why_not(root, mission(root, data, "STORY1"))
    assert "newer game" in why and "newer Savecraft" in why


def test_the_kit_s_list_of_missions_numbered_alike_is_read_not_worked_out(data):
    """A kit has no older set's tables: the bundled missions_alike.json says which."""
    _version(data, 42)
    (data.root / "sets" / "1" / "missions_alike.json").write_text(
        json.dumps({"41": ["STORY1"]}), encoding="utf-8")
    assert data.missions_alike(41) == {"STORY1"}
    assert data.missions_alike(40) == frozenset() and data.missions_alike(42) == set(MISSIONS)
    root = save(version=41)
    assert missions.why_not(root, mission(root, data, "STORY1")) == ""
    assert missions.why_not(root, mission(root, data, "CHAIN")) != ""


def test_a_mission_a_game_update_renumbered_has_no_known_state():
    """Review 2 D1: in a save of an older MissionVersion, a mission whose stages the update
    numbered otherwise is "unknown", not done or running by the newer table; one the game
    keeps finished is still done; a repair whose condition names it is not judged."""
    from nms_savecraft import missions as ms

    class Data:
        mission_version = 42

        def missions_alike(self, version):
            return frozenset({"SAME"})
    from nms_save_vault.core import testing
    psd = testing.obfuscated({"MissionVersion": 41, "MissionProgress": [
        {"Mission": "^SAME", "Progress": 5}, {"Mission": "^MOVED", "Progress": 5},
        {"Mission": "^KEPTDONE", "Progress": ms.KEPT}]})
    table = {"SAME": {"finished": 5}, "MOVED": {"finished": 5}, "KEPTDONE": {"finished": 9}}
    st = ms._states(psd, table, Data())
    assert st == {"SAME": "done", "MOVED": "unknown", "KEPTDONE": "done"}
