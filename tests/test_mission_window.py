"""Fix a mission as the log shows it (P35, GGF 2026-12-23): the missions named as the game's
log names them (title, subtitle, current objective; a settlement's name filled in), their steps
grouped by objective, each done, now or still to do, with what it gives; Move mission here,
with "Move anyway" past a marker a later step waits for; and only the game's own repairs the
save shows a need for, named by what they give. Made-up saves and game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, missions
from nms_savecraft.edits import EditError

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_missions import applied, entry, progress, record, stage

TABLE = {
    "TUT": {**record("Primary", "AllModes", [
        stage("Wait"),
        stage("Reward", reward="R_CATCHUP", reward_kinds=["GcRewardSpecificProductRecipe"]),
        stage("Wait", objective_group=1, objective_id="OBJ1"),
        stage("Wait", objective_group=1, objective_id="OBJ1"),
        stage("StartScanEvent", scan_event="SE", objective_group=2, objective_id="OBJ2"),
        stage("WaitForScanEvent", scan_event="SE", objective_group=2, objective_id="OBJ2"),
        stage("Reward", reward="R_TECH", reward_kinds=["GcRewardSpecificTech"],
              objective_group=3, objective_id="OBJ3"),
        stage("Wait", objective_group=3, objective_id="OBJ3")]),
        "title_id": "T_TITLE", "subtitle_id": "T_SUB"},
    "SETTLE": {**record("Settlement", "None", [stage("Wait", objective_group=1,
                                                     objective_id="S_OBJ")]),
               "title_id": "S_TITLE"},
    "STORAGE_FIX": record("Guide", "AllModes", [stage("Wait"), stage("Reward")],
                          self_repair={"case": "small wait"}),
    "BOOST_FIX": record("Guide", "AllModes", [stage("Wait"), stage("Reward")],
                        self_repair={"case": "wait"}),
    "S17_HYP_RECOVER": record("Guide", "AllModes", [stage("Reward")],
                              self_repair={"case": "learn warp drive"}),
    "EXOTUT4": record(stages=[stage("Wait")]),
}
WORDS = {"T_TITLE": "Awakenings", "T_SUB": "Find Us, Hear Us", "OBJ1": "Find the Cache",
         "OBJ2": "Look at the base computer", "OBJ3": "Explore the planet",
         "S_TITLE": "The Settlers: %SETTLEMENT%", "S_OBJ": "Build %ITEM%"}


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "nmsdata"
    tables = {}
    for name, records in (("missions", TABLE), ("text.english", WORDS)):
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


def save(at=3, known=("FRE_ROOM_STORE0",), tech=(), extra=()):
    psd = {"MissionVersion": 41, "CurrentMissionID": "^TUT", "CurrentMissionSeed": 0,
           "PreviousMissionID": "^TUT", "PreviousMissionSeed": 0,
           "KnownProducts": [f"^{k}" for k in known], "KnownTech": [f"^{t}" for t in tech],
           "SettlementStatesV2": [{"Name": "Giqenro Colony", "SeedValue": 77}],
           "MissionProgress": [entry("TUT", at), entry("SETTLE", 0, seed=77),
                               entry("STORAGE_FIX", 2), entry("BOOST_FIX", 2),
                               entry("S17_HYP_RECOVER", 1), *extra]}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": psd}})


def mission(root, data, mid):
    return next(m for m in missions.missions(root, data) if m.id == mid)


def test_a_mission_is_named_as_the_log_names_it(data):
    root = save()
    assert missions.log_line(mission(root, data, "TUT"), root) == (
        "Awakenings - Find Us, Hear Us: Find the Cache")
    settle = mission(root, data, "SETTLE")
    assert missions.log_title(settle, root) == "The Settlers: Giqenro Colony"
    assert missions.objective(settle, 0, root) == "Build ..."      # not from the save


def test_steps_are_grouped_by_objective_each_done_now_or_to_do(data):
    root = save(at=5)
    found = missions.steps(mission(root, data, "TUT"), root)
    assert [(s.state, s.words, s.gives) for s in found] == [
        ("done", "Find the Cache", ""),
        ("now", "Look at the base computer", ""),
        ("to do", "Explore the planet", "a technology")]
    assert (found[1].first, found[1].last) == (4, 5)


def test_show_all_steps_lists_every_stage_and_a_hidden_current_one_is_said(data):
    root = save(at=1)
    m = mission(root, data, "TUT")
    assert len(missions.steps(m, root, every=True)) == 8
    first = missions.steps(m, root)[0]
    assert first.state == "now" and "log does not show" in first.words
    assert first.gives == "a recipe"


def test_move_mission_here_goes_to_the_step_s_first_stage(data):
    root = save(at=7)
    m = mission(root, data, "TUT")
    found = missions.steps(m, root)
    assert missions.move_target(m, found[-1]) == 6                 # back within its step
    assert missions.move_target(m, found[0]) == 2
    after = applied(root, missions.step_to(root, m, 2))
    assert api.get(progress(after, "TUT"), "Progress") == 2


def test_past_a_marker_a_later_step_waits_for_it_moves_only_when_forced(data):
    root = save(at=3)
    m = mission(root, data, "TUT")
    assert missions.skip_refusal(m, 5)
    with pytest.raises(EditError):
        missions.step_to(root, m, 5)
    edit = missions.step_to(root, m, 5, force=True)
    assert "never there" in edit.ask and api.get(progress(applied(root, edit), "TUT"), "Progress") == 5


def test_only_repairs_the_save_shows_a_need_for_are_offered(data):
    root = save(known=())                       # the storage rooms not known
    assert [(m.id, gives) for m, gives in missions.needed_repairs(root, data)] == [
        ("STORAGE_FIX", "teaches the freighter's Storage Rooms")]
    assert missions.needed_repairs(save(), data) == []                  # all known
    boost = save(extra=[entry("EXOTUT4", 1)])                           # EXOTUT4 done
    assert [m.id for m, _g in missions.needed_repairs(boost, data)] == ["BOOST_FIX"]
    assert missions.needed_repairs(save(tech=("VEHICLE_BOOST",), extra=[entry("EXOTUT4", 1)]),
                                   data) == []


def test_the_window_offers_repairs_by_what_they_give_and_returns_the_pick(data, app):
    from nms_savecraft.gui import missionfix
    root = save(known=())
    running = [m for m in missions.missions(root, data) if m.running and missions.listed(m)]
    repairs = missions.needed_repairs(root, data)
    seen, errors = {}, []

    def go(win):
        p = win.parts
        seen["lines"] = [p["missions"].set(i, "mission") for i in p["rows"]]
        fix = next(i for i, r in p["rows"].items() if r[0] == "repairs")
        p["missions"].selection_set(fix)
        win.update()
        seen["head"] = str(p["head"].cget("text"))
        p["buttons"]["Run this repair again"].invoke()
    _drive(app, go, errors)
    picked = missionfix.window(app, root, running, repairs)
    assert not errors, errors
    assert seen["lines"] == ["Awakenings - Find Us, Hear Us: Find the Cache",
                             "The Settlers: Giqenro Colony: Build ...",
                             "Teaches the freighter's Storage Rooms"]
    assert seen["head"] == "Teaches the freighter's Storage Rooms"
    assert picked[0] == "repair" and picked[1].id == "STORAGE_FIX"


def test_a_skip_past_a_marker_asks_and_moves_anyway(data, app, monkeypatch):
    from nms_savecraft.gui import missionfix
    root = save(at=3)
    running = [mission(root, data, "TUT")]
    asked, errors = [], []
    monkeypatch.setattr(missionfix.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a[1]) or True)

    def go(win):
        p = win.parts
        p["every"].set(True)                    # every stage: the one after the marker's start
        p["show"]()
        later = next(i for i, s in p["shown"].items() if s.first == 5)
        p["steps"].selection_set(later)
        win.update()
        p["buttons"]["Move mission here"].invoke()
    _drive(app, go, errors)
    picked = missionfix.window(app, root, running, [])
    assert not errors, errors
    assert asked and "anyway" in asked[0]
    assert picked[0] == "move" and picked[2] == 5 and picked[3] is True


def _drive(app, steps, errors):
    """Run ``steps(win)`` on the Fix a mission window once it is open; an error closes it."""
    def go():
        win = next((w for w in app.winfo_children() if hasattr(w, "parts")
                    and "steps" in w.parts), None)
        if win is None:
            app.after(60, go)
            return
        try:
            steps(win)
        except Exception as exc:  # noqa: BLE001 - said by the test, the window closed
            errors.append(exc)
            win.destroy()
    app.after(60, go)


def test_an_inventory_repaired_is_said_as_what_a_step_gives():
    assert missions.REWARD_WORDS["GcRewardRepairWholeInventory"] == "an inventory repaired"


@pytest.mark.parametrize("seed, number", [("0x47CD1DE8F4EEDA55", 2), (0xF022B6C8F9C93040, 4),
                                          ("0x19F04C5E2F817F3A", 1)])
def test_a_numbered_title_is_picked_from_the_seed_as_the_game_picks_it(seed, number):
    """Response 108's vectors: a roll, then the number."""
    record = {"title_id": "UI_SO_COLLECT_TITLE_%d", "title_count": 5}
    assert missions.numbered(record, "title", seed) == f"UI_SO_COLLECT_TITLE_{number}"


def test_a_mission_board_title_shown_procedurally_is_not_guessed():
    record = {"title_id": "T_%d", "title_count": 5, "title_procedural": True}
    assert missions.numbered(record, "title", "0x47CD1DE8F4EEDA55") is None   # roll 70
    assert missions.numbered({"title_id": "PLAIN"}, "title", 5) == "PLAIN"
