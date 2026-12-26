"""tests/test_short_codes_and_unnamed_assets.py on a Mac (the macOS suite,
tests/macos/conftest.py): the made-up Windows paths are written with forward slashes, which a
Mac reads as a path too (a backslash is a letter of a file name there, so "C:\\g\\DefaultUser"
is no DefaultUser folder)."""
from __future__ import annotations

from pathlib import Path

from nms_save_vault.core import api

from nms_savecraft import present
from nms_savecraft.gui import widgets
from nms_savecraft.saveindex import Place

from .. import test_short_codes_and_unnamed_assets as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_a_gog_save_s_code_is_g_and_one_of_several_accounts_carries_its_number",
       "test_two_accounts_number_steam_and_gog_apart", "test_a_chip_takes_its_platform_s_colour")


def test_a_gog_save_s_code_is_g_and_one_of_several_accounts_carries_its_number():
    gog = Place(Path("C:/Users/x/AppData/Roaming/HelloGames/NMS/DefaultUser"), "steam", 9, "")
    assert api.platform_of(gog.folder) == "steam"
    assert present.place_code(gog) == "G9"
    steam = Place(Path("C:/x/st_76561198000000001"), "steam", 9, "")
    assert present.place_code(steam) == "S9" and present.place_code(steam, 2) == "S2.9"
    assert present.platform_key(gog) == "gog" and present.platform_key(steam) == "steam"


def test_two_accounts_number_steam_and_gog_apart():
    from nms_savecraft.gui import loader
    gog = Place(Path("C:/g/DefaultUser"), "steam", 1, "")
    one = Place(Path("C:/s/st_1"), "steam", 1, "")
    assert loader.account_numbers([gog, one]) == {}           # one Steam, one GOG: no numbers
    two = Place(Path("C:/s/st_2"), "steam", 1, "")
    assert loader.account_numbers([one, two, gog]) == {one.folder: 1, two.folder: 2}


def test_a_chip_takes_its_platform_s_colour(app):
    gog = Place(Path("C:/g/DefaultUser"), "steam", 3, "")
    label = widgets.chip(app, app, gog)
    try:
        assert label.cget("text") == "G3" and str(label.cget("background")) == app.p["gog"]
        label2 = widgets.chip(app, app, gog, "G2.3")
        assert label2.cget("text") == "G2.3"
        label2.destroy()
    finally:
        label.destroy()
