"""A file of a newer game version is fitted to the save as an older one is (no
restrictions within 7.0x-7.1x); its question must not call it older. Made-up saves."""
from __future__ import annotations

import json

from nms_save_vault.core import testing

from nms_savecraft import share, writer

from .test_share import _full_empty_tool, exported, root_of, save, ship, tool
from .test_share import world  # noqa: F401 - the fixture


def test_a_newer_file_s_question_says_it_is_newer(world):  # noqa: F811
    live, _vault = world
    testing.write_steam_save(live, 2, save("Target", [tool("Mine", 9), _full_empty_tool()],
                                           [ship("Home", seed=0x70)], [False]), name="Target")
    doc = json.loads(exported(live, "multitool", "Spark"))
    doc["game"]["base_version"] = max(writer.RELEASES) + 1
    doc["entry"]["Zq1"] = 1                                 # a field that game added
    shared = share.read_shared(json.dumps(doc).encode())
    upgrade, newer = writer.file_fit(shared.base_version, max(writer.RELEASES), False)
    edit = share.import_asset(shared, root_of(live, 2), upgrade=upgrade, newer=newer)
    assert "from a newer game version" in edit.ask and "older" not in edit.ask
    assert "1 dropped" in edit.ask


def test_a_file_is_fitted_against_the_save_it_goes_into():
    """A file of the game data's version going into a newer save was not fitted
    (it was judged against the game data) and was refused as "not the shape"."""
    assert writer.file_fit(4236, 4237, False) == (True, False)     # into a newer save: older
    assert writer.file_fit(4237, 4236, True) == (True, True)       # a newer file
    assert writer.file_fit(4236, 4236, True) == (False, False)     # the save's own version
    # the save cannot be read: which is the newer is not known either
    assert writer.file_fit(4235, None, True) == (True, None)


def test_a_source_of_a_newer_save_format_is_never_taken_from(monkeypatch, tmp_path):
    """Since a newer save is changed, only its meta format still says the core
    cannot read it right; a source of such a format is refused, as a save to change is."""
    from nms_save_vault.core import api

    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7)], [ship("Home")], [False]),
                             name="Source")
    member = api.scan_save_dir(live).slots[1].newest
    data = build_root(tmp_path / "data")
    assert writer.source_readiness(member, data) is None
    monkeypatch.setattr(api, "game_version_status", lambda *a, **kw: "unsupported")
    assert "newer game version" in writer.source_readiness(member, data)


def test_a_save_of_a_newer_save_format_is_not_changed(monkeypatch, tmp_path):
    """The one refusal left for a newer save (its only test went with the old rule)."""
    from nms_save_vault.core import api

    from nms_savecraft.saveindex import Place

    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Main", [tool("Spark", 7)], [ship("Home")], [False]),
                             name="Main")
    member = api.scan_save_dir(live).slots[1].newest
    with testing.game_closed():
        place, data = Place(live, "steam", 1, "A"), build_root(tmp_path / "data")
        assert writer.readiness(place, member, data) is None
        monkeypatch.setattr(api, "known_game_version", lambda *a, **kw: False)
        assert "newer save format" in writer.readiness(place, member, data)
