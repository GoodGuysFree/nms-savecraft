"""Writing an edit to a live save and undoing it, through the core, on made-up saves in a temp
folder with a vault started there (CL9), and the checks before any write (S10, S11)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, writer
from nms_savecraft.saveindex import Place

from .test_gamedata import build_root

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def save(name="Main", ship_name="Swift"):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "PrimaryShip": 0,
        "ShipOwnership": [{"Name": ship_name, "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]}}],
    }}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield live, vault, Place(live, "steam", 1, "A"), build_root(tmp_path / "nmsdata")


def ship_name(live):
    root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
    return api.get(api.items(root, "BaseContext", "PlayerStateData", "ShipOwnership")[0], "Name")


def test_a_rename_is_written_and_undone(world):
    live, vault, place, _data = world
    before = (live / "save.hg").read_bytes()
    ship = next(a for a in api.assets_of(api.read_member(writer.current_member(place)).root)
                if a.kind == "ship")
    ready = writer.prepare(place, lambda root: edits.rename(root, ship, "Heron"),
                           vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    assert ship_name(live) == "Heron"
    (change,) = writer.changes()
    assert (change["what"], change["slot"], change["save"], change["undone"]) == (
        "rename ship 'Swift' to 'Heron'", 1, "Main", False)

    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert not plan.blocked, writer.notices(plan)
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert ship_name(live) == "Swift" and (live / "save.hg").read_bytes() == before
    undo, done = writer.changes()
    assert undo["what"] == "undo: rename ship 'Swift' to 'Heron'" and done["undone"]


def test_without_a_vault_the_writer_says_where_one_would_go(world, tmp_path):
    live, _vault, place, _data = world
    nowhere = tmp_path / "no vault"
    with pytest.raises(writer.NoVault) as caught:
        writer.prepare(place, lambda root: edits.rename_save(root, "X"), vault_root=nowhere,
                       live_dirs=[live])
    assert caught.value.where == nowhere
    assert not nowhere.exists()                         # nothing made without the user's yes


def test_an_edit_that_cannot_be_made_writes_nothing(world):
    live, vault, place, _data = world
    before = (live / "save.hg").read_bytes()
    with pytest.raises(edits.EditError):
        writer.prepare(place, lambda root: edits.rename_save(root, ""), vault_root=vault,
                       live_dirs=[live])
    assert (live / "save.hg").read_bytes() == before and writer.changes() == []


def test_a_save_may_be_edited_only_when_everything_allows_it(world, tmp_path, monkeypatch):
    live, _vault, place, data = world
    member = writer.current_member(place)
    assert writer.readiness(place, member, data) is None
    # Xbox saves are changed too (core 0.6.5.3); a platform Savecraft doesn't change is not
    assert "Steam and GOG" not in (writer.readiness(Place(live, "xbox", 1, "A"), member, data) or "")
    assert writer.readiness(Place(live, "ps", 1, "A"), member, data) == writer.NOT_CHANGED
    assert "game data" in writer.readiness(place, member, None)
    old = tmp_path / "old"
    testing.write_steam_save(old, 1, save(), base_version=4232)            # game 7.12
    old_member = api.scan_save_dir(old).slots[1].newest
    assert "Load it in No Man's Sky" in writer.readiness(Place(old, "steam", 1, "A"), old_member, data)
    monkeypatch.setattr(api, "game_running", lambda: True)
    assert "Close the game" in writer.readiness(place, member, data)


def test_a_save_newer_than_savecraft_knows_is_changed(world, tmp_path):
    """The core warns before it writes (test_newer_saves.py)."""
    _live, _vault, _place, data = world
    new = tmp_path / "new"
    testing.write_steam_save(new, 1, save(),
                             base_version=9999)    # newer than any game
    member = api.scan_save_dir(new).slots[1].newest
    assert writer.readiness(Place(new, "steam", 1, "A"), member, data) is None


def test_a_damaged_line_in_the_list_of_changes_is_skipped_and_never_swallows_one(world):
    from nms_savecraft import config
    live, vault, place, _data = world
    config.app_dir().mkdir(parents=True, exist_ok=True)
    line = '{"op_id": "%s", "slot": 1, "what": "x", "folder": "f", "platform": "steam"}'
    path = config.app_dir() / writer.CHANGES
    path.write_text(line % "a" + "\n" + '{"op_id": "b", "sl' + "\n" + '{"op_id": "c", "slot": 1}\n',
                    encoding="utf-8")
    assert [c["op_id"] for c in writer.changes()] == ["a"]     # cut short / missing fields
    writer.remember("d", "y", Place(live, "steam", 1, "A"), "Main")
    path.write_text(path.read_text(encoding="utf-8") + '{"op_id": "e", "sl', encoding="utf-8")
    writer.remember("f", "z", Place(live, "steam", 1, "A"), "Main")   # after a cut line
    assert [c["op_id"] for c in writer.changes()] == ["f", "d", "a"]


def test_an_edit_lands_in_the_folder_its_save_was_read_from_when_two_share_a_name(world,
                                                                                tmp_path):
    """Two folders share an account's name (a copy, a second Proton prefix): the core names
    a save by its folder's path, so the change lands where its save was read (S13)."""
    live, vault, _place, _data = world
    twin = tmp_path / "copy" / live.name
    testing.write_steam_save(twin, 1, save(ship_name="Twin"), name="Main")
    before = {p.name: p.read_bytes() for p in live.iterdir()}
    ship = next(a for a in api.assets_of(api.read_member(
        writer.current_member(Place(twin, "steam", 1, "A"))).root) if a.kind == "ship")
    ready = writer.prepare(Place(twin, "steam", 1, "A"),
                           lambda root: edits.rename(root, ship, "Heron"),
                           vault_root=vault, live_dirs=[live, twin])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert ship_name(twin) == "Heron"
    assert {p.name: p.read_bytes() for p in live.iterdir()} == before
    (change,) = writer.changes()
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live, twin])
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert ship_name(twin) == "Twin"
    assert {p.name: p.read_bytes() for p in live.iterdir()} == before


def test_a_save_whose_folder_the_session_does_not_hold_is_not_changed(world, tmp_path):
    live, vault, _place, _data = world
    other = tmp_path / "other" / live.name
    testing.write_steam_save(other, 1, save(), name="Main")
    with pytest.raises(edits.EditError, match="cannot change this save"):
        writer.prepare(Place(other, "steam", 1, "A"), lambda root: edits.rename_save(root, "X"),
                       vault_root=vault, live_dirs=[live])


def test_only_the_newest_change_to_a_save_can_be_undone(world):
    live, vault, place, _data = world
    for build in (lambda r: edits.rename_save(r, "Second"),
                  lambda r: edits.set_currency(r, "base", "Units", 100)):
        ready = writer.prepare(place, build, vault_root=vault, live_dirs=[live])
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    units, rename = writer.changes()
    assert (units["undoable"], rename["undoable"]) == (True, False)
    assert "newest change" in writer.undo_readiness(rename)
    with pytest.raises(edits.EditError, match="newest change"):
        writer.prepare_undo(rename, vault_root=vault, live_dirs=[live])
    session, plan = writer.prepare_undo(units, vault_root=vault, live_dirs=[live])
    assert writer.undo(session, plan, units, plan.confirmations).status == "done"
    _undo, units, rename = writer.changes()
    assert (units["undone"], rename["undoable"]) == (True, True)       # now the rename's turn


def test_an_undo_waits_while_the_game_runs(world, monkeypatch):
    change = {"op_id": "x", "platform": "steam", "undoable": True, "folder": "f", "slot": 1,
              "what": "y"}
    assert writer.undo_readiness(change) is None
    monkeypatch.setattr(api, "game_running", lambda: None)
    assert "Close the game" in writer.undo_readiness(change)


def test_a_write_that_stopped_part_way_is_offered_before_anything_else(world, monkeypatch):
    from types import SimpleNamespace
    live, vault, place, _data = world
    waiting = [SimpleNamespace(op_id="op1", app="nms-savecraft", text="It stopped.",
                               recommended="back", choices=("back", "leave"))]
    monkeypatch.setattr(api.LiveSession, "interrupted", lambda self: waiting)
    with pytest.raises(writer.Interrupted) as caught:
        writer.prepare(place, lambda root: edits.rename_save(root, "X"), vault_root=vault,
                       live_dirs=[live])
    assert caught.value.pending == waiting


def test_the_newest_game_data_must_say_which_saves_it_is_for(world, tmp_path):
    import json
    live, _vault, place, data = world
    member = writer.current_member(place)
    path = data / "sets" / "200" / "set.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    held["game"]["base_versions"] = []
    path.write_text(json.dumps(held), encoding="utf-8")
    assert "does not say which saves" in writer.readiness(place, member, data)


def test_a_vault_nms_save_vault_chose_but_cannot_reach_is_waited_for(world, tmp_path, monkeypatch):
    """Its drive is not connected: no vault is offered in its place."""
    live, _vault, place, _data = world
    gone = tmp_path / "unplugged" / "vault"
    monkeypatch.setattr(api, "vault_dir", lambda: gone)
    monkeypatch.setattr(api, "default_vault_dir", lambda: tmp_path / "default")
    with pytest.raises(api.StoreUnavailable, match="connect the drive"):
        writer.prepare(place, lambda root: edits.rename_save(root, "X"), live_dirs=[live])
    monkeypatch.setattr(api, "vault_dir", lambda: tmp_path / "default")
    with pytest.raises(writer.NoVault):                 # the default place: offered
        writer.prepare(place, lambda root: edits.rename_save(root, "X"), live_dirs=[live])



def test_a_stopped_write_with_nothing_to_choose_here_never_blocks_every_edit(world, monkeypatch):
    """Another machine's write, or one in a folder switched off, offers no choice here: the
    core refuses for its own folder; Savecraft does not stop every edit for it."""
    from types import SimpleNamespace
    live, vault, place, _data = world
    elsewhere = [SimpleNamespace(op_id="x", app="nms-savecraft", text="On another PC.",
                                 recommended="none", choices=())]
    monkeypatch.setattr(api.LiveSession, "interrupted", lambda self: elsewhere)
    ready = writer.prepare(place, lambda root: edits.rename_save(root, "X"), vault_root=vault,
                           live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"


def test_the_undo_order_is_checked_at_undo_time_not_from_an_old_list(world):
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "One"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    (one,) = writer.changes(vault)                      # shown while it was the newest
    assert one["undoable"]
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "Two"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    with pytest.raises(edits.EditError, match="newest change"):
        writer.prepare_undo(one, vault_root=vault, live_dirs=[live])


def test_a_change_finished_after_it_stopped_is_listed_and_keeps_the_undo_order(world, monkeypatch):
    """A write that stopped part-way and was finished by the core's recovery never reached the
    list as done; its pending entry is matched to the vault's record of it."""
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "One"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "Two"), vault_root=vault,
                           live_dirs=[live])
    real_remember = writer.remember
    monkeypatch.setattr(writer, "remember", lambda *a, **k: None)   # as if it crashed after
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    monkeypatch.setattr(writer, "remember", real_remember)
    two, one = writer.changes(vault)
    assert two["what"] == "rename the save to 'Two' (finished after it stopped)"
    assert (two["undoable"], one["undoable"]) == (True, False)


def test_while_the_vault_cannot_say_a_stopped_change_holds_back_older_undos(world, monkeypatch):
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "One"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    writer._append({"pending": "t", "at": 2_000_000_000, "what": "x", "folder": str(live),
                    "platform": "steam", "slot": 1, "save": "Main"})
    def unreadable(root=None):
        raise api.StoreUnavailable("gone")
    monkeypatch.setattr(api, "open_history", unreadable)
    (one,) = writer.changes(vault)
    assert one["undoable"] is False


def test_an_edit_is_refused_when_the_game_saved_after_it_was_made(world, monkeypatch):
    """The edit is built from the save as read; if the slot holds another version by the time
    it is planned, it is refused rather than applied to the other one."""
    live, vault, place, _data = world

    def build(root):
        testing.write_steam_save(live, 1, save(ship_name="Saved meanwhile"), name="Main")
        return edits.rename_save(root, "X")
    with pytest.raises(api.EditRefused, match="changed since it was read"):
        writer.prepare(place, build, vault_root=vault, live_dirs=[live])



def test_a_stopped_write_is_matched_only_to_the_operation_that_wrote_its_version(world, monkeypatch):
    """A pending entry left by a write that raised, or one whose version the vault never
    recorded, is never paired with another operation of the same slot."""
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "Never"), vault_root=vault,
                           live_dirs=[live])
    monkeypatch.setattr(ready.session, "write", lambda *a, **k: (_ for _ in ()).throw(
        api.StoreUnavailable("gone")))
    with pytest.raises(api.StoreUnavailable):
        writer.write(ready)                             # raised: its entry is closed
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "Real"), vault_root=vault,
                           live_dirs=[live])               # a new session: not the patched one
    real_remember = writer.remember
    monkeypatch.setattr(writer, "remember", lambda *a, **k: None)   # as if it crashed after
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    monkeypatch.setattr(writer, "remember", real_remember)
    (found,) = writer.changes(vault)
    assert found["what"] == "rename the save to 'Real' (finished after it stopped)"


def test_a_stopped_undo_is_listed_as_the_undo_it_was(world, monkeypatch):
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "One"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    (one,) = writer.changes(vault)
    session, plan = writer.prepare_undo(one, vault_root=vault, live_dirs=[live])
    real_remember = writer.remember
    monkeypatch.setattr(writer, "remember", lambda *a, **k: None)       # as if it crashed after
    assert writer.undo(session, plan, one, plan.confirmations).status == "done"
    monkeypatch.setattr(writer, "remember", real_remember)
    undo, one = writer.changes(vault)
    assert undo["what"].startswith("undo: rename the save to 'One'") and undo["undoes"]
    assert one["undone"] and not undo["undoable"]



def test_a_stopped_undo_after_playing_on_is_still_matched(world, monkeypatch):
    """The game saved after the edit; the undo puts back what was there before the edit and
    takes out the played-on version, not what the edit wrote: it is matched by what it undid."""
    live, vault, place, _data = world
    ready = writer.prepare(place, lambda r: edits.rename_save(r, "One"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    testing.write_steam_save(live, 1, save(ship_name="Played on"), name="One")   # the game saved
    (one,) = writer.changes(vault)
    session, plan = writer.prepare_undo(one, vault_root=vault, live_dirs=[live])
    real_remember = writer.remember
    monkeypatch.setattr(writer, "remember", lambda *a, **k: None)
    assert writer.undo(session, plan, one, plan.confirmations).status == "done"
    monkeypatch.setattr(writer, "remember", real_remember)
    undo, one = writer.changes(vault)
    assert undo["undoes"] == one["op_id"] and one["undone"]


@pytest.mark.parametrize("bad", ['"made": 5', '"made": [[1]]', '"undoes": [1]', '"at": "x"'])
def test_a_list_line_with_fields_of_another_kind_is_skipped(world, bad):
    from nms_savecraft import config
    live, vault, place, _data = world
    config.app_dir().mkdir(parents=True, exist_ok=True)
    line = ('{"pending": "t", "what": "x", "folder": "f", "platform": "steam", "slot": 1, '
            + bad + '}\n')
    (config.app_dir() / writer.CHANGES).write_text(line, encoding="utf-8")
    assert writer.changes(vault) == []
