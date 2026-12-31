"""Another player's space-station parts in a corvette (P97, NMS-Unpack docs/corvette-griefing.md):
found by their ids (``STA_`` and their ``.001`` copies), listed on the Problems page with Fix it,
and taken out by Ship slots' Remove foreign parts..., every other part staying."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import problems, shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, PLACE, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1


def _obj(oid: str, n: int = 0) -> dict:
    return {"ObjectID": oid, "Part": n, **PLACE}


def _griefed(extra=("^STA_50", "^STA_50.001", "^STA_50.041", "^SHIELDSTATION")):
    design = base("PlayerShipBase", MINE, 1, parts=3, ts=T1)
    design["Objects"] += [_obj(o, 10 + n) for n, o in enumerate(extra)]
    return testing.obfuscated(save("Griefed", [
        ship("Swift", FIGHTER), ship("Hall", CORVETTE, T1), empty_ship()],
        [base("HomePlanetBase", MINE), design]))


def _ids(root, at=1):
    psd = api.get(root, "BaseContext", "PlayerStateData")
    return [api.get(o, "ObjectID") for o in api.items(api.items(psd, "PersistentPlayerBases")[at],
                                                       "Objects")]


@pytest.mark.parametrize("oid", ["^STA_50", "STA_50", "^STA_50.001", "^STA_SMALL1", "^sta_07"])
def test_station_exterior_parts_and_their_copies_are_foreign(oid):
    assert shipslots.foreign_part(oid)


@pytest.mark.parametrize("oid", ["^SHIELDSTATION", "^STATION_SOFA", "^STATUE_GEK_S",
                                 "^STANDINGSIGN", "^STATIONCRATE", "^S_PART", "^STA_",
                                 "^B_DECO_A", "^SHIELDSTATION.001", None, 7])
def test_a_part_a_corvette_may_hold_is_never_foreign(oid):
    # SHIELDSTATION is a corvette decoration (the game deletes it in the ship); STATUE_ and
    # STATION_ parts are corvette parts; a copy number alone is not enough
    assert not shipslots.foreign_part(oid)


def test_the_foreign_parts_of_a_corvette_are_found_by_design():
    root = _griefed()
    ((at, ids),) = shipslots.foreign_parts(root, 1)
    assert at == 1 and ids == ["STA_50", "STA_50.001", "STA_50.041"]
    assert shipslots.foreign_words(ids) == "3 parts: STA_50 (3)"
    assert shipslots.foreign_parts(root, 0) == []           # a fighter: no design


def test_remove_foreign_parts_takes_only_the_station_parts_and_asks_first():
    root = _griefed()
    edit = shipslots.remove_foreign_parts(root, 1)
    assert edit.ask and "not been tried in the game" in edit.ask and "STA_50 (3)" in edit.ask
    after = applied(root, edit)
    assert _ids(after) == ["^S_PART", "^S_PART", "^S_PART", "^SHIELDSTATION"]
    assert shipslots.foreign_parts(after, 1) == []
    assert _ids(after, 0) == _ids(root, 0)                  # the planet base untouched


def test_a_corvette_without_station_parts_is_refused():
    root = _griefed(extra=("^SHIELDSTATION",))
    with pytest.raises(EditError, match="no station parts"):
        shipslots.remove_foreign_parts(root, 1)


def test_the_problems_page_lists_it_and_fix_it_takes_them_out():
    root = _griefed()
    found = [p for p in problems.check(problems.Look(root)) if p.kind == "foreign parts"]
    (p,) = found
    assert "'Hall' (slot 2)" in p.words and "3 parts: STA_50 (3)" in p.words
    assert p.fix and p.asset == "Corvette" and p.where == ("shipslots", 1, None)
    after = applied(root, problems.fix_edit(root, p))
    assert not [q for q in problems.check(problems.Look(after)) if q.kind == "foreign parts"]


def test_a_clean_corvette_has_no_such_problem():
    root = _griefed(extra=())
    assert not [p for p in problems.check(problems.Look(root)) if p.kind == "foreign parts"]


def test_ship_slots_offers_it_on_a_corvette_s_menu_only(tmp_path):
    """The menu entry: greyed with why on a clean corvette; on a griefed one it holds the
    change, asked first; never on a ship that is not a corvette."""
    from nms_savecraft import config, writer
    from nms_savecraft.gui import messagebox

    from .test_gui import close, open_app, pump
    from .test_play_unlocks import data_root
    live = tmp_path / "st_76561198000000001"
    plain = save("Griefed", [ship("Swift", FIGHTER), ship("Hall", CORVETTE, T1),
                             ship("Keel", CORVETTE, T1 + 100), empty_ship()],
                 [base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 1, parts=3, ts=T1),
                  base("PlayerShipBase", MINE, 2, parts=4, ts=T1 + 100)])
    plain["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"][1]["Objects"] += [
        _obj("^STA_50", 9), _obj("^STA_50.001", 10)]
    testing.write_steam_save(live, 1, plain, name="Griefed", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            page = win.show("shipslots")
            entries = {label: (on, cmd) for label, cmd, on in page.menu_entries(1)}
            assert entries[shipslots.FOREIGN_ACTION][0] is True
            assert not any(k.startswith(shipslots.FOREIGN_ACTION)
                           for k, _ in ((label, 0) for label, _c, _o in page.menu_entries(0)))
            asked = []
            orig = messagebox.askyesno
            messagebox.askyesno = lambda *a, **k: asked.append(a) or True
            try:
                entries[shipslots.FOREIGN_ACTION][1]()
            finally:
                messagebox.askyesno = orig
            assert pump(win, lambda: shipslots.foreign_parts(
                writer.root_now(win.held, page.chosen()), 1) == [])
            assert asked
            clean = {label: on for label, _c, on in page.menu_entries(2)}
            assert clean[f"{shipslots.FOREIGN_ACTION}: {shipslots.NO_FOREIGN}"] is False
        finally:
            close(win)


def test_a_corvette_at_the_workshop_or_flown_is_refused_and_fix_it_is_not_offered(monkeypatch):
    """Review 2026-12-30: as every other design edit, refused while the workshop holds a draft
    of it (finishing there would bring the parts back) or the player is aboard."""
    root = _griefed()
    monkeypatch.setattr(shipslots, "refusal",
                        lambda r, slot, c="base": "This corvette is being edited at the workshop."
                        if slot == 1 else None)
    with pytest.raises(EditError, match="workshop"):
        shipslots.remove_foreign_parts(root, 1)
    (p,) = [p for p in problems.check(problems.Look(root)) if p.kind == "foreign parts"]
    assert not p.fix and "workshop" in p.words
