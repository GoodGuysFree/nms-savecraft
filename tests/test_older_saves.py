"""Saves of an older game version that keeps the same fields (S10): changed
after a question, once per save while the window is open; Cancel changes nothing. Made-up
saves and game data only. The test game data's newest set is 7.13 (4233), its older one 7.12
(4232); here 7.12 is taken to keep 7.13's fields, as 7.13 keeps 7.14's in the real data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, writer
from nms_savecraft.saveindex import Place

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


@pytest.fixture
def same(monkeypatch):
    monkeypatch.setattr(writer, "SAME_FORMAT", {4232: frozenset({4233})})


@pytest.fixture
def older(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Old"), name="Old", saved_at=1_790_000_001,
                             base_version=4232)
    testing.write_steam_save(live, 2, save("Older"), name="Older", saved_at=1_790_000_002,
                             base_version=4231)
    return live, build_root(tmp_path / "nmsdata")


def member(live, slot):
    return api.scan_save_dir(live).slots[slot].newest


def test_saves_of_7_00_to_7_13_are_changed_as_7_14_s_after_the_question():
    """Editing is allowed from 7.00 onward: every field Savecraft writes is the same from 7.00
    (4222) to 7.14 (4234); 4229 was never a Steam release, and the game treats it as 4228."""
    assert {b: t for b, t in writer.SAME_FORMAT.items() if b < 4234} == {
        base: frozenset({4234, 4235, 4236}) for base in range(4222, 4234)}


def test_saves_of_7_00_to_7_14_are_changed_as_7_15_s():
    """Patch day 2026-11-25 (build 26918301, BaseVersion 4235): the update added 5 fields, none
    removed or retyped; formatdiff on 3 playthroughs saved in both
    shows only those, filled in by the game on load (GameSeed, season data), none of which
    Savecraft writes. So 7.00-7.14 saves keep 7.15's fields as far as Savecraft writes."""
    assert 4235 in writer.SAME_FORMAT[4234]
    assert all(4235 in writer.SAME_FORMAT[b] for b in range(4222, 4235))


def test_saves_of_7_00_to_7_15_are_changed_as_7_16_s():
    """Patch day 2026-12-02 (build 27085133, BaseVersion 4236,
    confirmed): 7.16's upgrade ladder gives a 4235 save no step, its reader is 7.15.1's, it
    adds no id; a save keeps its own version (7.15.1 refuses 4236)."""
    assert writer.SAME_FORMAT[4235] == frozenset({4236})
    assert all(4236 in writer.SAME_FORMAT[b] for b in range(4222, 4236))


def test_every_release_from_7_00_is_named():
    """7.00 = 4222 ... 7.06 = 4228; 7.07 to 7.09 were never on Steam.
    4235 is "7.15" (confirmed 2026-11-25)."""
    assert writer.RELEASES == {4222: "7.00", 4223: "7.01", 4224: "7.02", 4225: "7.03",
                               4226: "7.04", 4227: "7.05", 4228: "7.06", 4230: "7.10",
                               4231: "7.11", 4232: "7.12", 4233: "7.13", 4234: "7.14",
                               4235: "7.15", 4236: "7.16"}
    assert writer.OLDEST == "7.00" and writer.SUPPORTED == "7.16"


@pytest.mark.parametrize("base", [4222, 4233, 4234, 4235, 4236])
def test_with_7_16_s_data_saves_of_7_00_onward_may_be_changed(tmp_path, base):
    data = build_root(tmp_path / "nmsdata", builds=(("500", "7.16", [4236]),))
    assert writer.writable_version(base, writer.newest_set(data))
    assert writer.version_readiness(base, data) is None
    assert "7.00 and newer" in writer.version_readiness(4221, data)


@pytest.mark.parametrize("base", [4222, 4229, 4233, 4234, 4235])
def test_with_7_15_s_data_saves_of_7_00_onward_may_be_changed(tmp_path, base):
    data = build_root(tmp_path / "nmsdata", builds=(("400", "7.15", [4235]),))
    assert writer.writable_version(base, writer.newest_set(data))
    assert writer.version_readiness(base, data) is None
    assert "7.00 and newer" in writer.version_readiness(4221, data)


@pytest.fixture
def data714(tmp_path):
    return build_root(tmp_path / "nmsdata", builds=(("300", "7.14", [4234]),))


@pytest.mark.parametrize("base", [4222, 4225, 4228, 4229, 4230, 4233, 4234])
def test_a_save_of_7_00_onward_may_be_changed(data714, base):
    assert writer.writable_version(base, writer.newest_set(data714))
    assert writer.version_readiness(base, data714) is None


@pytest.mark.parametrize("base", [4213, 4221])
def test_a_save_older_than_7_00_is_not(data714, base):
    why = writer.version_readiness(base, data714)
    assert "older than 7.00" in why and "7.00 and newer" in why


def test_an_edited_older_save_keeps_its_own_version_stamp(data714, tmp_path):
    """The game picks its upgrade steps on load from the save's own
    BaseVersion (BannerIcon, settlement debt) and stamps 4234 itself at its next save; a 7.04
    save stamped 4234 by Savecraft would skip them. Savecraft writes the stamp as it was, in
    the file's header and in the save's Version."""
    live = tmp_path / "st_76561198000000001"
    root = save("Old")
    root["Version"] = 4226 | (1 << 9)
    testing.write_steam_save(live, 1, root, name="Old", saved_at=1_790_000_001,
                             base_version=4226)
    vault = api.create_vault(tmp_path / "vault")
    place = Place(live, "steam", 1, "A")
    with testing.game_closed():
        assert writer.readiness(place, writer.current_member(place), data714) is None
        ready = writer.prepare(place, lambda r: edits.rename_save(r, "New"), vault_root=vault,
                               live_dirs=[live])
        assert not ready.plan.blocked, writer.notices(ready.plan)
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    written = member(live, 1)
    assert written.info.base_version == 4226
    after = api.read_member(written).root
    assert api.get(after, "CommonStateData", "SaveName") == "New"
    assert api.get(after, "Version") == 4226 | (1 << 9)


def test_an_older_release_is_named_even_without_its_game_data_set(older, monkeypatch):
    """The export has no 7.12 set (and a kit may carry none of the older ones): the question
    names the release all the same, never "version 4231"."""
    monkeypatch.setattr(writer, "SAME_FORMAT", {4231: frozenset({4233})})
    live, data = older
    assert writer.older_release(member(live, 2), data) == "7.11"


def test_a_save_of_a_same_format_older_version_may_be_changed_and_read(older, same):
    live, data = older
    with testing.game_closed():
        place = Place(live, "steam", 1, "A")
        assert writer.readiness(place, member(live, 1), data) is None
        assert writer.older_release(member(live, 1), data) == "7.12"
        assert writer.source_readiness(member(live, 1), data) is None
        assert writer.version_readiness(4232, data) is None
        # any other older version is not changed, as before
        reason = writer.readiness(Place(live, "steam", 2, "A"), member(live, 2), data)
        assert reason and "Load it in No Man's Sky" in reason
        assert writer.older_release(member(live, 2), data) == ""
        assert writer.source_readiness(member(live, 2), data)
        assert writer.version_readiness(4231, data)


def test_without_the_measurement_an_older_save_is_not_changed(older):
    live, data = older
    with testing.game_closed():
        reason = writer.readiness(Place(live, "steam", 1, "A"), member(live, 1), data)
        assert reason and "Load it in No Man's Sky" in reason
        assert writer.older_release(member(live, 1), data) == ""


def test_a_save_of_the_newest_version_needs_no_question(tmp_path, same):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("New"), name="New", saved_at=1_790_000_001)
    assert writer.older_release(member(live, 1), build_root(tmp_path / "d")) == ""


def _window(live, data, tmp_path):
    from nms_savecraft import config
    window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                      cache_dir=tmp_path / "cache", history=False, watch=False,
                      vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def test_changing_an_older_save_asks_first_once_per_save(older, same, tmp_path, monkeypatch):
    """Rename save... on a 7.12 save asks before the name (OK: the name is asked and the
    change held); a second change to it asks nothing more."""
    from nms_savecraft.gui import actions
    live, data = older
    asked, named = [], []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append((a[1], k)) or True)
    monkeypatch.setattr(actions.messagebox, "askstring",
                        lambda *a, **k: named.append(a) or f"New {len(named)}")
    with testing.game_closed():
        window = _window(live, data, tmp_path)
        try:
            place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            actions.rename_save(window, place, "Old")
            assert len(asked) == 1 and len(named) == 1 and len(window.held) == 1
            text, options = asked[0]
            assert "game 7.12" in text and "game 7.13" in text and "Cancel" in text
            # no claim it keeps the same fields: 7.10 to 7.12 are changed by decision, not a
            # measurement (2026-11-20); what may differ is said instead
            assert "same fields" not in text and "may expect" in text and "safest" in text
            assert options.get("default") == "cancel"
            pump(window, lambda: not window.stale)
            actions.rename_save(window, place, "New 1")
            assert len(asked) == 1 and len(named) == 2
        finally:
            close(window)


def test_cancel_changes_nothing_and_asks_no_more(older, same, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live, data = older
    asked, named = [], []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append(a[1]) or False)
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: named.append(a) or "X")
    with testing.game_closed():
        window = _window(live, data, tmp_path)
        try:
            place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            actions.rename_save(window, place, "Old")
            assert len(asked) == 1 and not named and not window.held
            actions.rename_save(window, place, "Old")       # asked again: not said yes yet
            assert len(asked) == 2 and not named
        finally:
            close(window)


def test_several_saves_ask_once_for_the_older_ones(older, same, tmp_path, monkeypatch):
    """Currencies of several saves: the 7.12 save is asked about once, with the others."""
    from nms_savecraft.gui import actions
    live, data = older
    testing.write_steam_save(live, 3, save("New"), name="New", saved_at=1_790_000_003)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        window = _window(live, data, tmp_path)
        try:
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            assert actions.currencies_for(window, places, {"Units": 5}) == 2
            assert len(asked) == 1 and "last saved by game 7.12" in asked[0]
        finally:
            close(window)


def test_a_save_too_old_is_told_the_releases_savecraft_changes(older, same):
    """Parking into a storage save of save version 4213: it was older than 7.10, but the
    words said Savecraft "changes only saves of game 7.14". They name the range now."""
    live, data = older
    with testing.game_closed():
        reason = writer.readiness(Place(live, "steam", 2, "A"), member(live, 2), data)
        source = writer.source_readiness(member(live, 2), data)
    assert "game version older than 7.12" in reason and "7.12 and newer" in reason
    assert "Load it in No Man's Sky" in reason and "only saves of game" not in reason
    assert "older than 7.12" in source and "7.12 and newer" in source


def test_the_releases_savecraft_changes_are_7_00_to_7_14_with_the_real_data_s_rule():
    newest = type("Set", (), {"base_versions": (4234,), "release": "7.14"})()
    assert writer.changed_releases(newest) == ("7.00", "7.14")
