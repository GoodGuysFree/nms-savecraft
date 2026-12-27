"""Moves between games and vaults: held moves both ways, copies of a change taken back, an
unplugged vault, a corvette between games and an undo's folder, each a test of the fixed behaviour.
Made-up saves in temp folders; nothing real is read or written."""
from __future__ import annotations

import sys
import json
import os
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, writer
from nms_savecraft.saveindex import Place

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def save(name, tool_names):
    tools = [{"Name": n, "Resource": {"Filename": TOOL if n else "", "Seed": [True, f"0x{i + 1}"]},
              "Seed": [True, f"0x{i + 1}"]} for i, n in enumerate(tool_names)]
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "PrimaryShip": 0, "PrimaryWeapon": 0, "ActiveMultioolIndex": 0,
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]}}],
        "Multitools": tools}}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("One", ["Keep1", "Alpha", ""]), name="One",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Two", ["Keep2", "Beta", ""]), name="Two",
                             saved_at=1_790_000_100)
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield live, vault, Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A")


def on_disk(place):
    return api.read_member(writer.current_member(place)).root


def tool_names(root):
    return {a.name for a in api.assets_of(root) if a.kind == "multitool" and a.name}


def tool(root, name):
    return next(a for a in api.assets_of(root) if a.kind == "multitool" and a.name == name)


def hold_move(store, source, target, name):
    root = store.root(source) or on_disk(source)
    wanted = tool(root, name)
    _arrive, made = writer.make_held_move(
        store, source, target, lambda s, t: copies.move_asset(s, wanted, t, "base"))
    store.hold(made)


def test_a_move_back_the_other_way_waits_for_the_first_to_be_applied(world):
    """With a move each way held (Alpha 1->2, Beta 2->1) both saves give something
    away, so no order of the two writes keeps both assets safe from a stop between them:
    the second move is refused until the first is applied."""
    _live, _vault, one, two = world
    store = held.Held()
    hold_move(store, one, two, "Alpha")
    with pytest.raises(edits.EditError, match="Apply"):
        hold_move(store, two, one, "Beta")
    assert len(store.changes) == 1 and store.write_order()


def test_a_copy_made_from_a_change_taken_back_is_taken_back_too(world):
    """A copy is built from its source save as held; when the source's change is taken
    back (the game saved it since), the copy made from it goes too."""
    live, vault, one, two = world
    store = held.Held()
    _e, made = writer.make_held(store, one, lambda r: edits.rename(r, tool(r, "Alpha"), "Ghost"))
    store.hold(made)                                     # 1: rename Alpha in save 1 (held)
    source = writer.root_now(store, one)                 # as copy_to reads its source
    ghost = tool(source, "Ghost")
    _e, made = writer.make_held(store, two, lambda t: copies.copy_asset(source, ghost, t),
                                reads=(one,))           # as actions.copy_to holds it
    store.hold(made)                                     # 2: copy it into save 2 (held)
    assert store.changes[-1].reads == frozenset({one})
    # the game saves save 1: its rename can no longer be applied
    testing.write_steam_save(live, 1, save("One", ["Keep1", "Alpha", ""]), member=1, name="One",
                             saved_at=1_790_000_900)
    dropped = store.drop(store.changed_on_disk())
    assert [c.what for c in dropped][0].startswith("rename")
    kept = [c.what for c in store.changes]
    assert not kept, (f"kept after its source change was taken back: {kept}; save 2 would get "
                      f"{sorted(tool_names(store.root(two)))}, save 1 holds "
                      f"{sorted(tool_names(on_disk(one)))}")


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the vault is chosen in an installed NMS Save Vault's state.json: a "
                           'Windows install path')
def test_a_new_vault_in_the_default_place_is_started_for_an_unplugged_one(
        world, tmp_path, monkeypatch):
    """(S16) NMS Save Vault's settings choose a vault on a drive that is not connected;
    Apply asks Retry or 'Start a new vault in the default place', and the new one is
    started."""
    from types import SimpleNamespace

    from nms_savecraft.gui import actions
    live, _vault, one, _two = world
    gone = Path("Q:/NMS Save Vault/vault")               # a drive not connected
    assert not Path("Q:/").exists()
    path = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "NMSSaveVault" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"vault": str(gone), "sources": []}), encoding="utf-8")
    default = tmp_path / "default"
    monkeypatch.setattr(api, "default_vault_dir", lambda: default)
    assert api.vault_dir() == gone                      # the vault NMS Save Vault chose
    store = held.Held()
    _e, made = writer.make_held(store, one, lambda r: edits.rename_save(r, "Kept"))
    store.hold(made)
    app = SimpleNamespace(vault_root=None, set_status=lambda *a: None)

    def prepared():
        return writer.prepare_apply(store, vault_root=app.vault_root, live_dirs=[live])
    with pytest.raises(writer.Unreachable) as caught:
        prepared()
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 1)     # "Start a new vault ..."
    try:
        ready = actions._unreachable(app, caught.value, prepared)
    except api.StoreUnavailable as exc:
        pytest.fail(f"the user chose a new vault in the default place; it failed: {exc}")
    assert ready is not None and app.vault_root == default


def test_a_corvette_moves_between_a_save_s_games_with_its_interior():
    """Moving between a save's games keeps each part."""
    from .test_corvettes import CORVETTE, SEED, THEIRS, base, empty_ship, ship
    pb = {"PrimaryShip": 0, "ShipOwnership": [ship("Swift"), ship("Hall", CORVETTE, SEED)],
          "ShipUsesLegacyColours": [False, False],
          "PersistentPlayerBases": [base("HomePlanetBase", THEIRS),
                                    base("PlayerShipBase", THEIRS, 1, parts=7)]}
    pe = {"PrimaryShip": 0, "ShipOwnership": [ship("Exp"), empty_ship(), empty_ship()],
          "ShipUsesLegacyColours": [False, False, False],
          "PersistentPlayerBases": [base("FreighterBase", THEIRS)]}
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "ActiveContext": "Season",
                               "BaseContext": {"PlayerStateData": pb},
                               "ExpeditionContext": {"PlayerStateData": pe}})
    hall = next(a for a in api.assets_of(root) if a.kind == "corvette")
    edit = copies.move_between_games(root, hall, "expedition")
    text = api.edit_text(json.dumps(root).encode(), list(edit.changes))
    after = api.parse_text(text)
    moved = [a for a in api.assets_of(after) if a.kind == "corvette"]
    assert [(a.context, a.index) for a in moved] == [("expedition", 1)]
    k = lambda n: next(iter(testing.obfuscated({n: 0})))       # noqa: E731
    exp = after[k("ExpeditionContext")][k("PlayerStateData")][k("PersistentPlayerBases")]
    bas = after[k("BaseContext")][k("PlayerStateData")][k("PersistentPlayerBases")]
    assert [b[k("UserData")] for b in exp if b[k("BaseType")][k("PersistentBaseTypes")]
            == "PlayerShipBase"] == [1]
    assert not [b for b in bas if b[k("BaseType")][k("PersistentBaseTypes")] == "PlayerShipBase"]


def _vault_lists(folder: Path) -> None:
    """NMS Save Vault's settings (the installed app's state.json) list ``folder``."""
    path = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "NMSSaveVault" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    source = {"id": "steam-x", "platform": "steam", "path": str(folder), "enabled": True}
    path.write_text(json.dumps({"vault": None, "sources": [source]}), encoding="utf-8")


def test_an_undo_lands_in_the_folder_the_change_was_written_to(world, tmp_path):
    """After NMS Save Vault lists a copy of the folder a change was written to (same
    name, another place), the undo still puts back that folder, never the copy."""
    live, vault, one, _two = world
    store = held.Held()
    _edit, made = writer.make_held(store, one, lambda r: edits.rename_save(r, "Renamed"))
    store.hold(made)
    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert api.scan_save_dir(live).slots[1].newest.save_name == "Renamed"

    twin = tmp_path / "copy" / live.name                 # a copy, as the folder is now
    twin.mkdir(parents=True)
    for p in live.iterdir():
        if p.is_file():
            (twin / p.name).write_bytes(p.read_bytes())
    _vault_lists(twin)
    twin_before = {p.name: p.read_bytes() for p in twin.iterdir()}

    (change,) = writer.changes()
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert not plan.blocked, writer.notices(plan)
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert api.scan_save_dir(live).slots[1].newest.save_name == "One"
    assert {p.name: p.read_bytes() for p in twin.iterdir()} == twin_before
