"""Where you are: under the Assets page's card, where the player of the selected asset's save is:
how (on foot, in the station, ...), the planet, the galaxy, the portal glyphs, and the place
there (a base, a beacon, ...). A change not applied yet that moves the player marks it with
its dot; Go there on the place the player is at is greyed. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import goto, saveindex

from .test_goto import HERE, PSD, THERE, after, save, spot
from .test_gui import close, open_app, pump

OWNER = {"UID": "76561198000000001", "LID": "", "USN": "Me", "PTK": "ST", "TS": 5}


def test_where_the_player_is_now_and_the_places_they_are_at():
    where = goto.where_now(api.parse_text(api.dumps(testing.obfuscated(save()))))
    assert (where["context"], where["galaxy"], tuple(where["system"]), where["planet"],
            where["state"]) == ("base", HERE[0], HERE[1], 2, "OnFoot")
    assert where["there"] == []
    _e, root = after(save(), "PersistentPlayerBases", 0)      # Go there: the base 'Home'
    there = goto.where_now(root)
    assert (there["galaxy"], tuple(there["system"]), there["planet"]) == (THERE[0], THERE[1], 1)
    assert [words for _path, words in there["there"]] == ["the base 'Home'",
                                                            "the saved location 'Home'"]
    assert there["there"][0][0] == [*PSD, "PersistentPlayerBases", 0]


def test_in_a_station_the_station_s_places_are_where_the_player_is():
    _e, root = after(save(), "TeleportEndpoints", 1)          # the station 'Hub'
    there = goto.where_now(root)
    assert there["state"] == "InStation" and there["planet"] == 0
    assert [w for _p, w in there["there"]] == ["the saved location 'Hub'"]
    glyphs = f"{THERE[0] + 1}-1055FE01E00A"     # planet 1 for the system
    assert goto.where_sentence(there, "Main  [S1]", "Calypso") == \
        f"Save 'Main [S1]' is on 'Hub' station in Calypso: {glyphs}"


def test_where_in_one_sentence():
    """As asked for: "Save 'All Parts Building-11200qs [S21]' is on 'Itangy Station Major'
    station in Calypso: 3-104D04E9F939"; "Save 'Aquarius [G2]' is on the Space Anomaly in
    Euclid: <address>"; "Save 'Voyagers [X13]' is on foot at Caspearium E11 R5 in Eissentam
    10-501EFB52C484" ("At the saved location" not needed); the address as glyphs.had.sh
    writes it, the planet's on a planet, else the system's."""
    player = {"context": "base", "galaxy": 0, "system": [-5, 3, 100, 0x12], "planet": 2,
              "state": "OnFoot", "there": []}
    assert goto.where_sentence(player, "Far  [S1]", "Euclid") == \
        "Save 'Far [S1]' is on foot in Euclid: 1-201203064FFB"
    near = dict(player, there=[[["x"], "the saved location 'The Caspearium E11 R5'"]])
    assert goto.where_sentence(near, "Voyagers  [X13]", "Eissentam") == \
        "Save 'Voyagers [X13]' is on foot at 'The Caspearium E11 R5' in Eissentam: 1-201203064FFB"
    home = dict(player, there=[[["x"], "the base 'Home'"]])
    assert goto.where_sentence(home, "Far  [S1]", "Euclid") == \
        "Save 'Far [S1]' is on foot at the base 'Home' in Euclid: 1-201203064FFB"
    assert goto.where_sentence(dict(player, state="InNexus"), "Aquarius  [G2]", "Euclid") == \
        "Save 'Aquarius [G2]' is on the Space Anomaly in Euclid: 1-101203064FFB"
    assert goto.where_sentence(dict(player, state="InShip"), "Far  [S1]", "Euclid") == \
        "Save 'Far [S1]' is in the ship, in space, in Euclid: 1-101203064FFB"
    assert goto.where_sentence(dict(player, state="InStation", planet=0), "Far  [S1]",
                               "Euclid") == \
        "Save 'Far [S1]' is in a space station in Euclid: 1-101203064FFB"


def test_a_save_that_does_not_say_where_the_player_is_has_no_place():
    assert goto.where_now(testing.obfuscated({"BaseContext": {"PlayerStateData": {}}})) == {}


def test_the_facts_of_a_save_keep_where_the_player_is_through_the_cache(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, save(), name="Far")
    cache = tmp_path / "cache"
    first = saveindex.read_live([live], cache_dir=cache).saves[0].facts.player
    assert first["planet"] == 2
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held.pop("player")
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached).player is None
    assert saveindex.read_live([live], cache_dir=cache).saves[0].facts.player == first
    held["player"] = {"there": "nowhere"}
    held["player_v"] = saveindex.PLAYER_VERSION
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached) is None


# --- the window ----------------------------------------------------------------------------

def owned(plain):
    """The made-up save's bases as the player's own (the Assets page lists those)."""
    for b in plain["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"]:
        b.update(Owner=OWNER, LastEditedById="", LastEditedByUsername="")
    plain["BaseContext"]["PlayerStateData"]["PrimaryShip"] = 0
    return plain


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config

    from .test_play_unlocks import data_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, owned(save()), name="Far", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        settings = config.Settings(game_data=str(data_root(tmp_path / "nmsdata")))
        win = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                       history=False, watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win, win.show("assets")
        finally:
            close(win)


def _pick(page, kind, name):
    page.kind = kind
    page.refresh()
    iid, c = next((i, c) for i, c in page.rows.items() if c.asset.name == name)
    page.tree.selection_set([iid])
    page._on_select()
    return c


def _go(page, c):
    (go,) = [a for g in page.actions_of(c) for a in g if a.text == "Go there"]
    return go


def test_the_panel_says_where_the_player_of_the_selected_asset_s_save_is(window):
    _win, page = window
    _pick(page, "base", "Home")
    text = page.where_text()
    assert "Save 'Far" in text and "is on foot" in text and ": 1-201203064FFB" in text
    assert not text.startswith("In ") and "At the saved location" not in text
    # selectable for copy: its words are in a Selectable
    from nms_savecraft.gui.widgets import Selectable
    todo, found = [page.where_body], []
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, Selectable):
            found.append(str(w.cget("text")))
    assert any("is on foot" in t for t in found), found
    assert page.where_mark() is None                        # no change holds a move
    # under the split, never one of its panes: all its lines show
    assert str(page.where_card) not in [str(p) for p in page.side.panes()]


def test_go_there_moves_the_panel_with_its_dot_and_greys_the_place(window):
    win, page = window
    home = _pick(page, "base", "Home")
    assert not _go(page, home).why
    with testing.game_closed():
        _go(page, home).command()                           # held, not applied
    assert len(win.held) == 1
    assert pump(win, lambda: "the base 'Home'" in page.where_text())
    home = _pick(page, "base", "Home")
    text = page.where_text()
    assert "is on foot at the base 'Home'" in text and ": 2-1055FE01E00A" in text
    assert page.where_mark() == "new"                       # the red dot: the newest change
    assert _go(page, home).why == "you are there already"
    hub = _pick(page, "location", "Hub")
    assert not _go(page, hub).why                           # another place still can be
