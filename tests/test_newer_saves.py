"""A save of a newer game version than Savecraft's game data is changed, with the core's
warning before it is written (from 7.0x up to 7.1x there are no restrictions, except where a
save-file difference is known; NMS Save Vault 0.6.8: a write changes only a small part of a save and
copies the rest as it is, so an untested version is written with a warning). A save older than
7.00 is still not changed: Savecraft's writes were measured from 7.00 on.
Made-up saves and game data of 7.15 and 7.16."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import edits, writer
from nms_savecraft.saveindex import Place

from .test_gamedata import build_root
from .test_writer import save, ship_name, world  # noqa: F401 - the fixture


def _data(tmp_path):
    return build_root(tmp_path / "nmsdata716", builds=(("300", "7.15", [4235]), ("400", "7.16", [4236])))


def _member(folder, base):
    testing.write_steam_save(folder, 1, save(), name="Main", base_version=base)
    return api.scan_save_dir(folder).slots[1].newest


def test_a_save_newer_than_the_game_data_is_changed(world, tmp_path):  # noqa: F811
    data = _data(tmp_path)
    new = tmp_path / "st_76561198000000002"
    for base in (4237, 4300):           # newer than the game data and than the core knows
        member = _member(new, base)
        assert writer.readiness(Place(new, "steam", 1, "A"), member, data) is None, base
        assert writer.source_readiness(member, data) is None
        assert writer.version_readiness(base, data) is None
        assert writer.file_readiness(base, data) == (None, True)    # fitted to the save's shape
        assert writer.version_words(base, writer.newest_set(data)) == ""
        assert writer.writable_version(base, writer.newest_set(data))


def test_a_save_older_than_7_00_is_still_not_changed(world, tmp_path):  # noqa: F811
    data = _data(tmp_path)
    old = tmp_path / "st_76561198000000003"
    member = _member(old, 4221)
    why = writer.readiness(Place(old, "steam", 1, "A"), member, data)
    assert why and "older than 7.00" in why
    assert "older than 7.00" in writer.version_readiness(4221, data)
    assert writer.version_words(4221, writer.newest_set(data)) ==         "save-version < 7.00 - upgrade first"


def test_a_newer_save_is_written_after_the_core_s_warning(world, tmp_path):  # noqa: F811
    _live, vault, _place, _data = world
    live = tmp_path / "st_76561198000000004"
    testing.write_steam_save(live, 1, save(), name="Main", base_version=4237)
    place = Place(live, "steam", 1, "A")
    ship = next(a for a in api.assets_of(api.read_member(writer.current_member(place)).root)
                if a.kind == "ship")
    ready = writer.prepare(place, lambda root: edits.rename(root, ship, "Heron"),
                           vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    said = " ".join(writer.notices(ready.plan))
    assert "newer version of No Man's Sky than this app was tested with" in said
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert ship_name(live) == "Heron"
    member = api.scan_save_dir(live).slots[1].newest
    assert member.info.base_version == 4237                 # written as it was: the game's own


