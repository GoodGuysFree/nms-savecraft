"""The Assets list has a Parts column: how many parts a base has, the number its card shows.
Blank for every other kind; sorted as numbers. Made-up saves; no real dialog."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import config, present
from nms_savecraft.gui import pages_assets

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


def _base(name: str, parts: int, address: str) -> dict:
    return {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": name,
            "GalacticAddress": address, "Position": [1.0, 0.0, 0.0],
            "Objects": [{"ObjectID": "^BASE_FLAG" if n == 0 else "^T_FLOOR",
                         "Timestamp": 1_790_000_000 + n} for n in range(parts)]}


CORVETTE = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"


def _window(tmp_path):
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Hall", "Resource": {"Filename": CORVETTE,
                                                              "Seed": [True, "0x52"]},
                                 "Inventory": {"Slots": [], "ValidSlotIndices": [],
                                               "Width": 4, "Height": 1}})
    layout = _base("", 9, "0x0")                    # the corvette's own layout: ship slot 1
    layout.update({"BaseType": {"PersistentBaseTypes": "PlayerShipBase"}, "UserData": 1})
    psd["PersistentPlayerBases"] = [
        _base("Small", 3, "0x1"), _base("Big", 12, "0x2"), _base("Huge", 1234, "0x3"), layout]
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                   folders=[live], cache_dir=tmp_path / "cache", vault_root=tmp_path / "vault",
                   history=False, watch=False)
    win.withdraw()
    assert pump(win, lambda: win.snapshot is not None)
    return win


def test_the_list_has_a_parts_column_after_class():
    ids = [cid for cid, _h, _w in pages_assets.COLUMNS]
    assert "parts" in ids and ids.index("parts") == ids.index("cls") + 1
    assert pages_assets.HEADINGS["parts"] == "Parts"


def test_a_base_shows_its_parts_as_its_card_does_and_others_none(tmp_path):
    with testing.game_closed():
        win = _window(tmp_path)
        try:
            page = win.show("assets")
            win.update()
            shown = {}
            for iid, c in page.rows.items():
                shown[(c.asset.kind, c.asset.name)] = page.tree.set(iid, "parts")
            assert shown[("base", "Small")] == "3"
            assert shown[("base", "Big")] == "12"
            assert shown[("base", "Huge")] == "1,234"
            assert shown[("ship", "Swift")] == ""
            huge = next(c for c in page.rows.values() if c.asset.name == "Huge")
            assert dict(present.facts(huge, win.snapshot.data))["Parts"] == "1,234"   # the card
            # a corvette's layout is its base: its parts, as its card says
            assert shown[("corvette", "Hall")] == "9"
            hall = next(c for c in page.rows.values() if c.asset.name == "Hall")
            assert dict(present.facts(hall, win.snapshot.data))["Parts"] == "9"
        finally:
            close(win)


def test_the_parts_column_sorts_as_numbers(tmp_path):
    with testing.game_closed():
        win = _window(tmp_path)
        try:
            page = win.show("assets")
            win.update()
            page.sorter.by("parts")
            win.update()
            order = [page.tree.set(iid, "parts") for iid in page.tree.get_children("")
                     if page.rows[iid].asset.kind == "base"]
            assert order in (["3", "12", "1,234"], ["1,234", "12", "3"])
        finally:
            close(win)
