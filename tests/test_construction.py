"""The game's construction limit: Savecraft warns before any operation would push a save to 21,000
base parts or more, counting everything the game counts. The rule matches the game's own behaviour
(7.14): the game refuses to build once the parts of a save's own bases come to 21,000; a base's
parts are its objects whose Timestamp is not 0, whatever they are. Made-up saves; no real dialog."""
from __future__ import annotations

from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, construction, saveindex
from nms_savecraft.edits import Edit
from nms_savecraft.gui import actions

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save

COUNTED = ("HomePlanetBase", "FreighterBase", "PlayerSpaceBase", "PlayerShipBase",
           "ShipBaseScratch", "UITempShipBase", "PlayerSpaceStationBase")


def base(kind: str, parts: int, *, unstamped: int = 0, name: str = "") -> dict:
    """A base of ``kind`` with ``parts`` objects stamped (counted) and ``unstamped`` with a
    Timestamp of 0 (not counted)."""
    objects = [{"ObjectID": "^BASE_FLAG" if n == 0 else "^T_WALL", "Timestamp": 1_790_000_000 + n}
               for n in range(parts)]
    objects += [{"ObjectID": "^T_WALL", "Timestamp": 0} for _ in range(unstamped)]
    return {"BaseType": {"PersistentBaseTypes": kind}, "Name": name, "Objects": objects}


def plain_root(*bases: dict, expedition: tuple = ()) -> dict:
    """A save as written (plain names: the core's testing writer obfuscates them)."""
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"] = list(bases)
    if expedition:
        root["ExpeditionContext"] = {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0},
            "PersistentPlayerBases": list(expedition)}}
    return root


def root_with(*bases: dict, expedition: tuple = ()) -> dict:
    """The same save as read back (obfuscated names, as a decoded save has them)."""
    return api.parse_text(api.dumps(testing.obfuscated(plain_root(*bases,
                                                                   expedition=expedition))))


def test_a_part_counts_when_its_timestamp_is_set():
    """No type filter: the base computer, a wall, anything; only a Timestamp of 0 is left out
    (the rebuild 0x4FE7D0 counts a record when its u64 at +0x50 is not 0)."""
    b = api.parse_text(api.dumps(testing.obfuscated(base("HomePlanetBase", 5, unstamped=3))))
    assert construction.base_parts(b) == 5


def test_every_base_the_game_counts_and_no_other():
    root = root_with(*(base(kind, 10) for kind in COUNTED),
                     base("ExternalPlanetBase", 1000), base("FriendsPlanetBase", 1000),
                     base("FriendsShipBase", 1000))
    assert construction.totals(root) == {"base": 70}


def test_a_corvette_layout_no_corvette_claims_counts_too():
    """The game counts every PlayerShipBase, orphan or not (NMS Save Vault's index leaves an
    orphan out of its own sum)."""
    root = root_with(base("PlayerShipBase", 7), base("PlayerShipBase", 4))
    assert construction.totals(root)["base"] == 11


def test_each_context_has_its_own_total():
    root = root_with(base("HomePlanetBase", 3), expedition=(base("HomePlanetBase", 8),))
    assert construction.totals(root) == {"base": 3, "expedition": 8}


@pytest.mark.parametrize("before, after, flagged", [
    (20_990, 21_000, True),             # reaches it: the game refuses at 21,000
    (20_990, 20_999, False),
    (21_500, 21_400, False),            # over already, but the change takes parts away
    (21_500, 21_500, False),            # over already, and the change adds none
    (21_500, 21_501, True),             # over already, and the change adds more
])
def test_the_limit_is_reached_only_by_a_change_that_adds(before, after, flagged):
    found = construction.reached({"base": before}, {"base": after})
    assert bool(found) is flagged
    if flagged:
        assert found == [("base", before, after)]


def test_the_facts_of_a_save_keep_its_totals():
    root = root_with(base("HomePlanetBase", 6), base("FreighterBase", 2))
    assert saveindex.root_facts(root).parts == {"base": 8}


def test_a_cached_save_without_its_totals_is_read_again(tmp_path):
    """A save cached by an earlier Savecraft has no totals: it is read again once."""
    import json
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_root(base("HomePlanetBase", 4)),
                             name="First", saved_at=1_790_000_000)
    cache = tmp_path / "cache"
    first = saveindex.read_live([live], cache_dir=cache)
    assert first.saves[0].facts.parts == {"base": 4}
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held.pop("parts")
    held.pop("parts_v")
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached).parts is None
    again = saveindex.read_live([live], cache_dir=cache)
    assert again.saves[0].facts.parts == {"base": 4}


# --- the window ----------------------------------------------------------------------------


@pytest.fixture
def window(tmp_path, monkeypatch):
    """A save with 6 parts in its bases, and a limit of 10 for the test (the game's is
    21,000)."""
    monkeypatch.setattr(construction, "LIMIT", 10)
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_root(base("HomePlanetBase", 4),
                                                 base("PlayerShipBase", 2)),
                             name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        data = build_root(tmp_path / "nmsdata")
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache",
                       vault_root=tmp_path / "vault", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _add_base(parts: int):
    def build(root):
        bases = api.items(root, "BaseContext", "PlayerStateData", "PersistentPlayerBases")
        raw = api.parse_text(api.dumps(testing.obfuscated(base("HomePlanetBase", parts,
                                                                name="New"))))
        return Edit("copy the base 'New' in", (api.Replace(
            ("BaseContext", "PlayerStateData", "PersistentPlayerBases"),
            api.dumps(list(bases) + [raw])),))
    return build


@pytest.mark.parametrize("answer, held", [(False, 0), (True, 1)])
def test_a_change_that_reaches_the_limit_asks_first(window, monkeypatch, answer, held):
    told = []
    monkeypatch.setattr(messagebox, "askokcancel", lambda _t, text, **k: told.append(text) or answer)
    place = window.snapshot.live.saves[0].place
    with testing.game_closed():
        actions.run_edit(window, place, _add_base(5))
    assert len(window.held) == held
    (text,) = told
    assert "6" in text and "11" in text and "10" in text      # now, after, the limit
    assert "corvette" in text and "freighter" in text          # what counts, said


def test_a_change_under_the_limit_asks_nothing(window, monkeypatch):
    monkeypatch.setattr(messagebox, "askokcancel", lambda *a, **k: pytest.fail("asked"))
    place = window.snapshot.live.saves[0].place
    with testing.game_closed():
        actions.run_edit(window, place, _add_base(3))
    assert len(window.held) == 1


def test_the_saves_page_shows_each_save_s_total(window):
    page = window.show("saves")
    (iid,) = page.tree.get_children()
    values = dict(zip(page.tree["columns"], page.tree.item(iid, "values")))
    assert values["parts"] == "6"
    assert "21,000" in page.note.cget("text") or "10" in page.note.cget("text")


def test_the_saves_note_wraps_at_the_page_s_width(window):
    """The note used to be about 15% as wide as it could be."""
    page = window.show("saves")
    page.wrap_note(1600)
    assert int(page.note.cget("wraplength")) >= 1500
    page.wrap_note(700)
    assert 600 <= int(page.note.cget("wraplength")) <= 700


# --- 7.16: the workshop's build grid apart -------------------------------------------------------

def _game(root: dict, version: int, mode: int = 1) -> dict:
    """``root`` as the game of save version ``version`` wrote it, in a game mode."""
    return api.parse_text(api.dumps({**root, **testing.obfuscated(
        {"Version": version + 512 * mode})}))


def _grid(parts: int, grid: int) -> dict:
    b = base("UITempShipBase", parts + grid)
    for o in b["Objects"][:grid]:
        o["ObjectID"] = construction.GRID
    return b


@pytest.mark.parametrize("version, mode, apart", [
    (4236, 1, True), (4236, 5, True), (4240, 1, True), (4235, 1, False), (4235, 7, False),
    (4222, 0, False)])
def test_the_build_grid_is_apart_from_7_16_on(version, mode, apart):
    root = _game(root_with(base("HomePlanetBase", 10), _grid(4, 169)), version, mode)
    assert construction.grid_apart(root) is apart
    assert construction.totals(root) == {"base": 14 if apart else 183}
    assert construction.splits(root)["base"] == {"planet": 10, "drafts": 4 if apart else 173}


def test_a_save_that_does_not_say_its_version_counts_as_today_s():
    assert construction.totals(root_with(_grid(4, 169))) == {"base": 4}


def test_the_second_limit_counts_when_it_is_the_nearer():
    """25,000 with the grid: the total reaches 21,000, and nothing is left, when either of the
    game's two limits is reached."""
    root = root_with(_grid(1_000, 23_999))          # 24,999 with the grid: one may be built
    assert construction.parts_left(construction.totals(root)["base"]) == 1
    root = root_with(_grid(1_000, 24_000))
    assert construction.totals(root)["base"] == construction.LIMIT
    root = root_with(_grid(20_999, 169))            # the first limit is the nearer
    assert construction.parts_left(construction.totals(root)["base"]) == 1
