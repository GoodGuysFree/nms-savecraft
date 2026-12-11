"""The Saves page's Current location column: how and where each
save's player is, in a few words; the whole sentence (galaxy, glyphs) on pointing at it."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import goto


@pytest.mark.parametrize("state, planet, words", [
    ("OnFoot", 2, "On foot, planet 2"),
    ("InShip", 3, "In the ship, planet 3"),
    ("InShip", 0, "In the ship, in space"),
    ("InShipLanded", 1, "In the ship, landed, planet 1"),
    ("InVehicle", 4, "In an exocraft, planet 4"),
    ("InStation", 0, "In a space station"),
    ("InStation", 2, "In a space station"),
    ("AboardFleet", 2, "Aboard the freighter"),
    ("InNexus", 0, "On the Space Anomaly"),
    ("OnFootInCorvette", 1, "Aboard the corvette"),
    ("AbandonedFreighter", 0, "In a derelict freighter"),
    ("SomethingNew", 1, "SomethingNew, planet 1"),              # a state a new game adds
])
def test_where_the_player_is_in_a_few_words(state, planet, words):
    assert goto.short_where({"state": state, "planet": planet}) == words


def test_a_save_that_does_not_say_has_no_words():
    assert goto.short_where({}) == "" and goto.short_where(None) == ""


def test_the_expedition_s_player_is_said_so():
    assert goto.short_where({"state": "OnFoot", "planet": 2, "context": "expedition"}) == \
        "On foot, planet 2 (expedition)"


def test_the_saves_page_has_the_column(tmp_path):
    tk = pytest.importorskip("tkinter")

    from nms_savecraft import config

    from .test_goto import save as goto_save
    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, goto_save(), name="Far", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, goto_save(state="InStation"), name="Hub",
                             saved_at=1_790_000_100)
    try:
        window = open_app(settings=config.Settings(), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        page = window.show("saves")
        window.update()
        assert "Current location" in [page.tree.heading(c, "text").strip(" ▲▼")
                                      for c in page.tree["columns"]]
        shown = {page.rows[i].name: page.tree.set(i, "where") for i in page.rows}
        assert shown == {"Far": "On foot, planet 2", "Hub": "In a space station"}
        tip = page.where_tip(next(i for i in page.rows if page.rows[i].name == "Far"))
        assert tip.startswith("Save 'Far") and "on foot" in tip     # no game data here:
        assert tip.endswith(": 1-201203064FFB")                     # galaxy 1, its glyphs
    finally:
        close(window)
