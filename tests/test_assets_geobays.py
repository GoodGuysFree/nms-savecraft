"""Geobays left outside your bases on the Assets page. A Geobay built outside a base of the
save's own (in the wild, or in another player's base) is a ``BaseBuildingObjects`` record, with
its planet and position; its id says which exocraft it is for (GARAGE_M Roamer, GARAGE_S
Nomad, GARAGE_L Colossus, GARAGE_B Pilgrim, GARAGE_SUB / GARAGE_FLOAT Nautilon, GARAGE_MECH
Minotaur; SUMMON_GARAGE is no exocraft's). Each is a row of kind Geobay, with Go there, as a
save beacon's. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import goto, present, saveindex

from .test_assets_beacons import BEACON
from .test_goto import THERE, packed
from .test_gui import close, open_app, pump, save, world  # noqa: F401

ROAMER = dict(BEACON, ObjectID="^GARAGE_M", Timestamp=1_790_000_100)
NAUTILON = dict(BEACON, ObjectID="^GARAGE_FLOAT", Timestamp=1_790_000_200)
SUMMON = dict(BEACON, ObjectID="^SUMMON_GARAGE")


def _with_geobays(root):
    root["BaseContext"]["PlayerStateData"]["BaseBuildingObjects"] = [ROAMER, SUMMON, BEACON,
                                                                     NAUTILON]
    return root


def test_the_facts_keep_each_geobay_beside_the_beacons(tmp_path):
    from nms_save_vault.core import api
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _with_geobays(save("First")), name="First")
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    rows = saveindex.facts_of(data, cache_dir=tmp_path / "cache").beacons
    assert [r[1] for r in rows] == ["^GARAGE_M", "^BUILDBEACON", "^GARAGE_FLOAT"]   # no summoner
    assert rows[0][2] == f"0x{packed(THERE, 1):016X}"


def test_the_cache_written_before_geobays_is_read_again():
    assert saveindex.BEACONS_VERSION >= 2


@pytest.fixture
def window(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    testing.write_steam_save(live, 1, _with_geobays(save("First")), name="First",
                             saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            yield win, win.show("assets")
        finally:
            close(win)


def _rows(page, kind):
    page.kind = kind
    page.refresh()
    return [c for c in page.rows.values() if c.asset.kind == kind]


def test_each_geobay_is_a_row_named_for_its_exocraft_with_where_it_is(window):
    win, page = window
    roamer, nautilon = sorted(_rows(page, "geobay"), key=lambda c: c.asset.facts["placed"])
    data = win.snapshot.data
    assert page.cells(roamer)["kind"] == "Geobay"
    assert page.cells(roamer)["name"].endswith("Geobay")
    assert page.cells(nautilon)["name"].endswith("Geobay")
    assert page.cells(roamer)["galaxy"] == present.galaxy_text(data, THERE[0])
    rows = dict(present.facts(roamer, data))
    assert rows["Placed"].startswith("20") and rows["Portal glyphs"].startswith("1")
    page._fill_kinds()
    assert page.kinds.item("geobay", "values") == ("Geobays", "2")
    assert [c.asset.model for c in _rows(page, "beacon")] == ["^BUILDBEACON"]   # beacons apart


def test_go_there_is_offered_on_a_geobay(window, monkeypatch):
    from nms_savecraft.gui import actions
    _win, page = window
    roamer = next(c for c in _rows(page, "geobay") if c.asset.model == "^GARAGE_M")
    built = []
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **k: built.append(build))
    (go,) = [a for g in page.actions_of(roamer) for a in g if a.text == "Go there"]
    assert go.changes and not go.why
    go.command()
    root = testing.obfuscated(_with_geobays(save("First")))
    assert goto.place_at(root, roamer.asset.where).to == "the Geobay"


def test_a_geobay_names_its_exocraft():
    assert goto.GEOBAY_EXOCRAFT == {"^GARAGE_M": 0, "^GARAGE_S": 1, "^GARAGE_L": 2,
                                    "^GARAGE_B": 3, "^GARAGE_SUB": 5, "^GARAGE_FLOAT": 5,
                                    "^GARAGE_MECH": 6}
