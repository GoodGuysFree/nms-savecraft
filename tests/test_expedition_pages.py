"""Multi-tools and Eggs/Companions of a save holding a main game and an expedition: each page
opens on the game the save is in, offers the other (Game), keeps the one picked for each save,
and every change it makes goes into the game it shows, never the other. Go there and Back keep
the game. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import copy
import time

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import problems, toolrack, writer
from nms_savecraft.gui import actions, itemactions, pages_companions, pages_multitools

from .test_companions import accessories, pet
from .test_copies import egg_item, empty_tool, tool
from .test_expedition_corvettes import on_expedition
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def _stored(name, seed):
    r = copy.deepcopy(toolrack.EMPTY_RECORD)
    r["MultitoolData"] = tool(name, seed)
    r["ArchivedName"], r["WeaponClass"] = name, {"WeaponStatClass": "Rifle"}
    r["ArchivedInventoryClass"] = {"InventoryClass": "S"}
    return r


def _game(tools, stored, pets, eggs, seed=0) -> dict:
    """One game's multi-tools, rack, companions and eggs (the first egg has no item)."""
    pets = [pet(c, n) if n else pet() for c, n in pets] + [pet() for _ in range(30 - len(pets))]
    laid = [pet(c, n) for c, n in eggs] + [pet() for _ in range(18 - len(eggs))]
    for e in laid[:len(eggs)]:
        e["BirthTime"] = int(time.time()) - 3600        # not ready yet
    psd = {"ActiveMultioolIndex": 1, "PrimaryShip": 0, "ShipOwnership": [],
           "ShipUsesLegacyColours": [],
           "Multitools": [tool(n, seed + i + 1) for i, n in enumerate(tools)] + [
               empty_tool() for _ in range(6 - len(tools))],
           toolrack.LIST: [_stored(n, seed + 20 + i) for i, n in enumerate(stored)] + [
               copy.deepcopy(toolrack.EMPTY_RECORD) for _ in range(18 - len(stored))],
           "Inventory": {"Slots": [egg_item(len(eggs))], "ValidSlotIndices": [{"X": 0, "Y": 0}],
                         "Width": 1, "Height": 1},
           "Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(30)],
           "UnlockedPetSlots": [i < 6 for i in range(30)], "Eggs": laid,
           "PetBattleTeam": {"TeamMembers": [{"PetIndex": 0}, {"PetIndex": -1},
                                             {"PetIndex": -1}]}}
    return {"CommonStateData": {"SaveName": "Two Games"}, "BaseContext": {"PlayerStateData": psd}}


def _main() -> dict:
    return _game(["Blaster", "Lance", "Spare"], ["Old Faithful"],
                 [("CAT", "Tom"), ("", ""), ("DOG", "Rex")], [("EGGCAT", "Kit"), ("EGGDOG", "Pip")])


def _expedition() -> dict:
    return _game(["Comet", "Nova", "Pulsar"], ["Drifter", "Relic"],
                 [("BIRD", "Luna"), ("", ""), ("CAT", "Max")],
                 [("EGGBIRD", "Sky"), ("EGGCAT", "Fuzz")], seed=100)


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, on_expedition(_main(), _expedition()), name="Away",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _main(), name="Home", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _page(window, key: str, slot: int):
    page = window.show(key)
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _pick(page, game: str) -> None:
    page.games.box.set(game)
    page._game_picked()


def _psd(window, place, context: str) -> dict:
    root = writer.root_seen(window.held, place)
    return api.get(root, "ExpeditionContext" if context == "expedition" else "BaseContext",
                   "PlayerStateData")


def _main_before(window, place):
    return api.get(writer.root_seen(window.held, place), "BaseContext")


def _rack_names(window, place, context):
    return [api.get(r, "ArchivedName") for r in api.items(_psd(window, place, context),
                                                          toolrack.LIST)]


def _entry(page, key, text):
    return next(cmd for label, cmd, on in page.menu_entries(key)
                if on and label.split(": ")[0] == text)


# --- the Game choice ----------------------------------------------------------------------------

@pytest.mark.parametrize("key, name", [("multitools", lambda p: p.tool_name(0)),
                                       ("companions", lambda p: p.pet_name(0))])
def test_the_page_opens_on_the_expedition_and_offers_the_main_game(window, key, name):
    page = _page(window, key, 1)
    assert page.context == "expedition"
    assert page.games.box.winfo_manager() == "pack" and page.games.box.get() == "Expedition"
    assert page.game_note.cget("text") == ""
    assert name(page) in ("Comet", "Luna")
    _pick(page, "Main game")
    assert page.context == "base" and name(page) in ("Blaster", "Tom")
    # another save, with one game: no choice; back to the first, the game picked stays
    page = _page(window, key, 2)
    assert page.context == "base" and page.games.box.winfo_manager() == ""
    page = _page(window, key, 1)
    assert page.context == "base" and page.games.box.get() == "Main game"


@pytest.mark.parametrize("key", ["multitools", "companions"])
def test_back_returns_to_the_game_shown_before(window, key):
    page = _page(window, key, 1)
    _pick(page, "Main game")
    assert page.context == "base"
    window.go_back()
    window.update()
    assert window.current == key and page.context == "expedition"


def test_the_rack_note_names_the_game_shown(window):
    page = _page(window, "multitools", 1)
    assert "rack of the expedition" in page.rack_note.cget("text")
    _pick(page, "Main game")
    assert "rack of the main game" in page.rack_note.cget("text")


# --- Multi-tools: every change goes into the game shown ------------------------------------------

def test_multi_tools_changes_go_into_the_expedition_shown(window, monkeypatch):
    page = _page(window, "multitools", 1)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *_a, **_k: True)
    place = page.shown
    main = _main_before(window, place)
    assert page.rack is not None and len(page.rack.records) == 2
    with testing.game_closed():
        _entry(page, 2, pages_multitools.STORE)()               # Pulsar into the rack
    assert "Pulsar" in _rack_names(window, place, "expedition")
    page.choose_stored(0)
    with testing.game_closed():
        page.take_out()                                         # Drifter carried
    assert "Drifter" not in _rack_names(window, place, "expedition")
    page.choose_stored(0)
    with testing.game_closed():
        page.delete_stored()
    assert len(window.held.changes) == 3
    assert _main_before(window, place) == main                   # the main game untouched


def test_multi_tools_changes_go_into_the_main_game_once_picked(window):
    page = _page(window, "multitools", 1)
    place = page.shown
    _pick(page, "Main game")
    away = api.get(writer.root_seen(window.held, place), "ExpeditionContext")
    with testing.game_closed():
        _entry(page, 2, pages_multitools.STORE)()               # Spare into the main rack
    assert "Spare" in _rack_names(window, place, "base")
    assert api.get(writer.root_seen(window.held, place), "ExpeditionContext") == away


def test_multi_tools_menu_acts_on_the_tool_of_the_game_shown(window, monkeypatch):
    page = _page(window, "multitools", 1)
    place = page.shown
    copy_ = page._copy_of(0)
    assert copy_ is not None and copy_.asset.context == "expedition"
    # Import from a file... goes into the game shown
    into = []
    monkeypatch.setattr(actions, "import_from", lambda app, **kw: into.append(kw.get("into")))
    _entry(page, 0, itemactions.IMPORT)()
    assert into == [(place, "expedition")]


def test_a_tool_dragged_onto_the_rack_goes_into_the_expedition_s(window):
    page = _page(window, "multitools", 1)
    place = page.shown
    with testing.game_closed():
        page.drop(("tool", 2), ("rack",))
    assert "Pulsar" in _rack_names(window, place, "expedition")
    assert "Pulsar" not in _rack_names(window, place, "base")


# --- Eggs/Companions: every change goes into the game shown --------------------------------------

def test_companion_changes_go_into_the_expedition_shown(window, monkeypatch):
    page = _page(window, "companions", 1)
    place = page.shown
    main = _main_before(window, place)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *_a, **_k: True)
    with testing.game_closed():
        page.move(0, 1)                                         # Luna to slot 2
        _entry(page, ("pet", 8), pages_companions.UNLOCK)()
        _entry(page, ("pet", 2), pages_companions.RELEASE)()    # Max
    assert [c.what for c in window.held.changes][:2] == ["move companion 'Luna' to slot 2",
                                                         "unlock companion slot 9"]
    assert len(window.held.changes) == 3
    assert api.items(_psd(window, place, "expedition"), "UnlockedPetSlots")[8] is True
    page.read()
    assert page.pet_name(1) == "Luna" and not page.slots[2].filled
    assert _main_before(window, place) == main


def test_hatch_goes_into_the_expedition_shown(window):
    page = _page(window, "companions", 1)
    place = page.shown
    main = _main_before(window, place)
    egg = next((n for n in range(2) if not page._own(("egg", n))[0].why), None)
    if egg is None:
        pytest.skip("no egg here can be made ready (Egg check)")
    with testing.game_closed():
        _entry(page, ("egg", egg), pages_companions.HATCH)()
    assert window.held.changes
    assert _main_before(window, place) == main


def test_companion_changes_go_into_the_main_game_once_picked(window, monkeypatch):
    page = _page(window, "companions", 1)
    place = page.shown
    _pick(page, "Main game")
    away = api.get(writer.root_seen(window.held, place), "ExpeditionContext")
    with testing.game_closed():
        page.move(0, 1)                                         # Tom to slot 2
    assert window.held.changes[0].what == "move companion 'Tom' to slot 2"
    page.read()
    assert page.pet_name(1) == "Tom"
    assert api.get(writer.root_seen(window.held, place), "ExpeditionContext") == away
    copy_ = page._copy_of(("pet", 2))                          # Rex, not moved
    assert copy_ is not None and copy_.asset.context == "base" and copy_.asset.name == "Rex"
    into = []
    monkeypatch.setattr(actions, "import_from", lambda app, **kw: into.append(kw.get("into")))
    _entry(page, ("pet", 2), itemactions.IMPORT)()
    assert into == [(place, "base")]


def test_a_companion_s_menu_acts_on_the_expedition_s(window):
    page = _page(window, "companions", 1)
    copy_ = page._copy_of(("pet", 0))
    assert copy_ is not None and copy_.asset.context == "expedition"
    assert copy_.asset.name == "Luna"


# --- Go there -----------------------------------------------------------------------------------

def test_go_there_shows_the_game_of_an_egg_problem(window):
    page = window.show("problems")
    page.check_now()
    rows = [(pl, p) for pl, p in page.listed_problems() if p.where[:1] == ("companions",)
            and pl.slot == 1 and p.context == "expedition"]
    assert rows                         # the expedition's egg with no item
    place, p = rows[0]
    pets = window.page("companions")
    pets._games[place] = "base"                     # the main game shown before
    page.go_there(place, p)
    window.update()
    assert window.current == "companions"
    assert pets.context == "expedition" and pets.chosen_tile == ("egg", p.where[1])
    window.go_back()
    assert window.current == "problems"


def test_go_there_shows_the_game_of_a_multi_tool_problem(window):
    place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    tools = window.page("multitools")
    tools._games[place] = "base"
    window.show("problems").go_there(place, problems.Problem(
        "storage", "a gap", context="expedition", where=("multitools",)))
    window.update()
    assert window.current == "multitools" and tools.context == "expedition"
    assert tools.tool_name(0) == "Comet"
