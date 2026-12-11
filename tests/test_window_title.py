"""The window's title names the newest game version Savecraft changes saves of, as
its code knows it (a test window over made-up game data once said 7.13): never the game data or the saves
around it. Made-up data."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import __version__, writer

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save

#: With the app's version too.
TITLE = f"NMS Savecraft {__version__} \N{EM DASH} supports No Man's Sky up to 7.16"


def test_the_code_s_newest_release_is_7_16():
    assert writer.SUPPORTED == "7.16"


def test_the_title_names_the_code_s_newest_game_version_whatever_the_data(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    data = build_root(tmp_path / "nmsdata")        # 7.12 and 7.13
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            assert win.title() == TITLE
        finally:
            close(win)


def test_without_game_data_the_title_says_it_too():
    from nms_savecraft.gui.app import title_text
    assert title_text(None) == TITLE
