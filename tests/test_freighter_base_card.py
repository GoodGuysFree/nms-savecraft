"""A freighter base's card on the Assets page shows its freighter's card under it, as the
Inventories page shows an inventory's asset under the slot. Made-up saves; no real dialog."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import config

from .test_gamedata import build_root
from .test_gui import SHIP, close, open_app, pump, save

FREIGHTER = "MODELS/COMMON/SPACECRAFT/FREIGHTERS/CAPITALFREIGHTER/CAPITALFREIGHTER_PROC.SCENE.MBIN"


def _with_freighter(name: str) -> dict:
    root = save(name)
    psd = root["BaseContext"]["PlayerStateData"]
    psd.update({
        "CurrentFreighter": {"Filename": FREIGHTER, "Seed": [True, "0x77"]},
        "PlayerFreighterName": "Ark",
        "FreighterUniverseAddress": {"RealityIndex": 0, "GalacticAddress": {
            "VoxelX": 1, "VoxelY": 2, "VoxelZ": 3, "SolarSystemIndex": 4, "PlanetIndex": 0}},
        "PersistentPlayerBases": [
            {"BaseType": {"PersistentBaseTypes": "FreighterBase"}, "Name": "Deck",
             "GalacticAddress": "0x1", "Position": [1.0, 0.0, 0.0],
             "Objects": [{"ObjectID": "^BASE_FLAG", "Timestamp": 1_790_000_000}]},
            {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Home",
             "GalacticAddress": "0x2", "Position": [5.0, 0.0, 0.0],
             "Objects": [{"ObjectID": "^BASE_FLAG", "Timestamp": 1_790_000_000}]}],
    })
    return root


def _window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_freighter("First"), name="First",
                             saved_at=1_790_000_000)
    data = build_root(tmp_path / "nmsdata")
    win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                   cache_dir=tmp_path / "cache", vault_root=tmp_path / "vault",
                   history=False, watch=False)
    win.withdraw()
    assert pump(win, lambda: win.snapshot is not None)
    return win


def _texts(widget):
    for child in widget.winfo_children():
        try:
            yield str(child.cget("text"))
        except Exception:  # noqa: BLE001 - a widget with no text
            pass
        yield from _texts(child)


def test_a_freighter_base_shows_its_freighter_under_its_card(tmp_path):
    assert SHIP                                     # the made-up saves' ship, as test_gui's
    with testing.game_closed():
        win = _window(tmp_path)
        try:
            page = win.show("assets")
            copies = {(c.asset.kind, c.asset.model): c for c in win.snapshot.index.copies}
            deck = copies[("base", "FreighterBase")]
            page.show_copy(deck)
            win.update()
            assert str(page.freighter_card) in [str(p) for p in page.side.panes()]
            texts = list(_texts(page.freighter_card))
            assert "Ark" in texts and "Jump to asset page" in texts
            home = copies[("base", "HomePlanetBase")]
            page.show_copy(home)                    # any other asset: the card alone
            win.update()
            assert str(page.freighter_card) not in [str(p) for p in page.side.panes()]
        finally:
            close(win)


def test_the_saves_page_has_no_take_a_look_button(tmp_path):
    """No 'Take a look from another save' button on the Saves page (the Outfits page copies a
    look)."""
    with testing.game_closed():
        win = _window(tmp_path)
        try:
            page = win.show("saves")
            assert not [t for t in _texts(page) if t.startswith("Take a look")]
            assert "Learn from another save..." in list(_texts(page))
        finally:
            close(win)
