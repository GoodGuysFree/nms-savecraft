"""An upgrade module's name, and Rename save while a change is written, each a test that failed
before its fix;
made-up saves only, no real dialog (every dialog is patched)."""
from __future__ import annotations

from nms_save_vault.core import testing

from .test_gui import close, open_app, pump, save, world  # noqa: F401 (world: a fixture)


def _two_saves_one_with_a_lost_egg(live):
    """S1 with nothing to take out; S2 with one lost egg."""
    from .test_copies import egg, empty_egg
    testing.write_steam_save(live, 1, save("S1"), name="S1", saved_at=1_790_000_001)
    root = save("S2")
    root["BaseContext"]["PlayerStateData"]["Eggs"] = [egg("Lost", 2), empty_egg()]
    testing.write_steam_save(live, 2, root, name="S2", saved_at=1_790_000_002)


def _tech_data(root):
    """A one-set game data root shaped as 7.14's is for these records (the unpacked game
    data, set 26540391): a procedural upgrade's NameLower is its base technology's text key."""
    import json
    tables = {
        "items.technology": {"VEHICLE_GUN": {"game": {"Name": "VEHICLEWEAPON_NAME",
                                                      "NameLower": "VEHICLEWEAPON_NAME_L"}}},
        "items.proctech": {"UP_EXGUN3": {"game": {"Name": "UP_EXGUN",
                                                  "NameLower": "VEHICLEWEAPON_NAME_L",
                                                  "Template": "T_EXGUN"}}},
        "text.english": {"VEHICLEWEAPON_NAME_L": "Mounted Cannon"},
    }
    listed = {}
    for name, records in tables.items():
        shard = f"tables/{name}.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        listed[name] = {"key": "id", "count": len(records), "status": "complete",
                        "shards": [shard]}
    (root / "sets" / "300").mkdir(parents=True)
    (root / "sets" / "300" / "set.json").write_text(json.dumps({
        "format": 1, "set": "300", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": listed}), encoding="utf-8")
    return root


def test_an_upgrade_module_is_not_named_as_the_technology_the_target_knows(tmp_path):
    """The exocraft question names technology by the game's name. An installed
    upgrade module (UP_EXGUN3, never in KnownTech) is named by the game data as its base
    technology ('Mounted Cannon'), so a target that knows the Mounted Cannon is told it has
    no recipe for 'Mounted Cannon' (before: 'UP_EXGUN3', true if cryptic)."""
    from types import SimpleNamespace

    from nms_save_vault.core import api

    from nms_savecraft import copies, gamedata
    from nms_savecraft.gui import actions

    from .test_copies import asset, exocraft, garage, hold, root_of
    live = tmp_path / "st_76561198000000001"
    dune = exocraft("Dune", location=0x1234)
    dune["Inventory_TechOnly"] = dict(hold(), Slots=[
        {"Type": {"InventoryType": "Technology"}, "Id": "^VEHICLE_GUN", "Amount": 100,
         "MaxAmount": 100, "Index": {"X": 0, "Y": 0}},
        {"Type": {"InventoryType": "Technology"}, "Id": "^UP_EXGUN3#12345", "Amount": 100,
         "MaxAmount": 100, "Index": {"X": 1, "Y": 0}}])
    garage(live, 1, [exocraft(""), dune])
    garage(live, 2, [exocraft(""), exocraft("Mine", location=0x77)])
    target = root_of(live, 2)
    known = testing.obfuscated({"x": ["^VEHICLE_GUN"]})          # B knows the cannon
    node = target
    for step in ("BaseContext", "PlayerStateData"):
        node = api.get(node, step)
    node[next(iter(testing.obfuscated({"KnownTech": 0})))] = next(iter(known.values()))
    source = root_of(live, 1)
    data = gamedata.GameData(_tech_data(tmp_path / "nmsdata"), "300")
    app = SimpleNamespace(snapshot=SimpleNamespace(data=data))
    names = actions.tech_names(app)
    assert names("VEHICLE_GUN") == "Mounted Cannon"
    edit = copies.copy_asset(source, asset(source, "exocraft", "Dune"), target, names=names)
    # an upgrade module is procedural (^ID#seed): bought, never a learned recipe, so it is
    # not warned about; B knows the cannon itself, so nothing is
    assert "no recipe" not in edit.ask and "Mounted Cannon" not in edit.ask, edit.ask


def test_rename_save_while_a_change_is_written_asks_no_name(world, tmp_path, monkeypatch):
    """rename_save checks _ready before asking a name, but not _shown_old (as
    rename_asset now does). While a change is being written (busy keeps the window live), it
    asks the new name, then run_edit drops it with 'A change is being written'."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    named = []
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: named.append(a) or "X")
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            place = window.snapshot.live.saves[0].place
            window.working = True                   # as during busy(): a write under way
            try:
                actions.rename_save(window, place, "First")
            finally:
                window.working = False
            assert not window.held
            assert not named, "a name was asked, then dropped"
        finally:
            close(window)


