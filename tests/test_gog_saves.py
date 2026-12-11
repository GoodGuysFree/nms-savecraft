"""GOG saves (an official GOG release writes the Steam format
into %APPDATA%\\HelloGames\\NMS\\DefaultUser): Savecraft changes them as Steam saves, through the
same core write, and copies between a Steam and a GOG save both ways. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, present, writer
from nms_savecraft.saveindex import Place

from .test_copies import asset, empty_ship, empty_tool, root_of, save, ship, tool


@pytest.fixture
def two(tmp_path):
    steam = tmp_path / "NMS" / "st_76561198000000001"
    gog = tmp_path / "NMS" / "DefaultUser"
    testing.write_steam_save(steam, 1, save("On Steam", [tool("Spark", 7), empty_tool()],
                                            [ship("Swift"), ship("Rover", seed=0x61), empty_ship()],
                                            [False, False, False]), name="On Steam")
    testing.write_steam_save(gog, 1, save("On GOG", [tool("Mine", 9), empty_tool()],
                                          [ship("Home", seed=0x70), ship("Kite", seed=0x71),
                                           empty_ship()],
                                          [False, False, False]), name="On GOG")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield steam, gog, vault


def _copy(source_dir, target_dir, vault, name, dirs):
    source = root_of(source_dir, 1)
    wanted = asset(source, "ship", name)
    ready = writer.prepare(Place(target_dir, "steam", 1, "A"),
                           lambda target: copies.copy_asset(source, wanted, target),
                           vault_root=vault, live_dirs=dirs)
    assert not ready.plan.blocked, writer.notices(ready.plan)
    return writer.write(ready, ready.plan.confirmations)


def test_a_gog_folder_is_a_steam_format_save_shown_as_gog(two):
    _steam, gog, _vault = two
    assert api.platform_of(gog) == "steam"
    assert present.place_code(Place(gog, "steam", 1, "A")) == "G1"


@pytest.fixture
def window(two, tmp_path):
    tk = pytest.importorskip("tkinter")
    from nms_savecraft import config

    from .test_gui import close, open_app, pump
    steam, gog, _vault = two
    try:
        app = open_app(settings=config.Settings(), folders=[steam, gog],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    app.withdraw()
    assert pump(app, lambda: app.snapshot is not None)
    yield app
    close(app)


def test_gog_is_a_store_of_its_own_in_the_assets_filter(window):
    """GOG is not counted as Steam: the Assets page ticks GOG apart."""
    page = window.show("assets")
    assert list(page.platforms) == ["steam", "gog", "xbox"]

    def saves():
        return {c.save_name for c in page.rows.values()}
    assert saves() == {"On Steam", "On GOG"}
    page.platforms["gog"].set(False)
    page.fold()
    assert saves() == {"On Steam"}
    page.platforms["gog"].set(True)
    page.platforms["steam"].set(False)
    page.fold()
    assert saves() == {"On GOG"}


def test_gog_saves_are_listed_after_steam_s_not_among_them(window):
    from nms_savecraft import present
    keys = [present.platform_key(r.place) for r in window.snapshot.saves]
    assert keys == sorted(keys, key=["steam", "gog", "xbox"].index)


def test_the_words_for_where_a_change_may_go_name_steam_and_gog():
    from nms_savecraft.gui import actions, itemactions
    assert itemactions.STEAM_ONLY == actions.STEAM_ONLY == "Steam and GOG saves only"


def test_a_ship_is_copied_from_steam_into_a_gog_save_and_back(two):
    steam, gog, vault = two
    dirs = [steam, gog]
    assert _copy(steam, gog, vault, "Rover", dirs).status == "done"
    assert "Rover" in [a.name for a in api.assets_of(root_of(gog, 1)) if a.kind == "ship"]
    assert _copy(gog, steam, vault, "Kite", dirs).status == "done"
    assert "Kite" in [a.name for a in api.assets_of(root_of(steam, 1)) if a.kind == "ship"]
