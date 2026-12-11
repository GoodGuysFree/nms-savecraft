"""A player's base parked in storage and fetched back, in the window (not tried in the game
yet): Park in storage on a planet base's card says plainly
what happens before anything is held; the file is written with the change, the base, its
teleporter entry and its ground leave the save; Fetch back... puts it where it stood, into the
game it came from only. Other bases are greyed, saying why, and a base is parked one at a time.
Made-up saves and a temp vault only."""
from __future__ import annotations

import dataclasses

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import storage

from .test_base_copy import MINE, base, endpoint
from .test_gui import applied, close, open_app, pump, save, world  # noqa: F401 - the fixture
from .test_park_base import GA, HOME, at, e, store


def _bases(live, slot):
    root = api.read_member(api.scan_save_dir(live).slots[slot].newest).root
    psd = api.get(root, "BaseContext", "PlayerStateData")
    return root, psd, [api.get(b, "Name") for b in api.items(psd, "PersistentPlayerBases")]


@pytest.fixture
def parking(world, tmp_path, monkeypatch):
    """The window over two saves: First holds a planet base, Home, with its teleporter entry
    and its ground, and a freighter; Second a freighter only; a vault in tmp_path; Yes to
    every question; the notes' prompts kept."""
    pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no, name in ((1, "First"), (2, "Second")):
        root = save(name)
        psd = root["BaseContext"]["PlayerStateData"]
        psd["PersistentPlayerBases"] = ([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME)]
                                        if slot_no == 1 else []) + [
            base("FreighterBase", MINE, "Deck", ga=7)]
        psd["TeleportEndpoints"] = [endpoint(GA, HOME)] if slot_no == 1 else []
        psd["TerrainEditData"] = store({0: (GA, at(10, 1.2), [e(1), e(2)], True)}
                                       if slot_no == 1 else {})
        testing.write_steam_save(live, slot_no, root, name=name, saved_at=1_790_000_000 + slot_no)
    vault = api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or True)
    notes = []
    monkeypatch.setattr(actions.messagebox, "asknotes",
                        lambda title, prompt, **k: notes.append(prompt) or "by the lake")
    with testing.game_closed():
        window = open_app(settings=dataclasses.replace(settings, told_other_load="1"),
                          folders=[live], cache_dir=cache, history=False, watch=False,
                          vault_root=vault)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and not window.stale)
            yield window, live, vault, notes, asked
        finally:
            close(window)


def _base(window, name, slot=1):
    return next(c for c in window.snapshot.index.copies if c.asset.kind == "base"
                and c.asset.name == name and c.place.slot == slot)


def _fresh(window):
    first = window.snapshot
    window.reload()
    assert pump(window, lambda: window.snapshot is not first and not window.stale
                and not window.working)


def test_a_planet_base_is_parked_and_fetched_back_where_it_stood(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, live, vault, notes, asked = parking
    home = _base(window, "Home")
    assets = window.show("assets")
    assets._show_detail(home)
    buttons = {w.cget("text"): w for w in assets.detail.winfo_children()
               if w.winfo_class() == "TButton"}
    assert "Park in storage" in buttons and "disabled" not in buttons["Park in storage"].state()
    change = actions.park(window, home)
    assert change is not None and change.what == "park 'Home' in storage"
    prompt = notes[0]
    for words in ("'Home' leaves its planet", "teleporter entry", "the ground", "where it stood",
                  "servers may still show", "not tested in the game", "Notes (optional)"):
        assert words in prompt, words
    applied(window)
    _root, psd, names = _bases(live, 1)
    assert names == ["Deck"] and api.items(psd, "TeleportEndpoints") == []
    assert api.get(psd, "TerrainEditData", "BufferSizes")[0] == 0
    (stored,) = storage.listed(storage.storage_dir(vault, create=False))[0]
    assert (stored.kind, stored.shown, stored.notes) == ("base", "Home", "by the lake")
    # keyed with the app's own secret: not the plain digest
    key = actions.storage_key(window)
    assert key and window.settings.storage_key == key
    assert stored.details["account"] == storage.account_of(home.place, key)
    assert stored.details["account"].startswith("k")
    assert stored.details["account"] != storage.account_of(home.place)
    assert storage.same_account(stored.details["account"], home.place, key)
    assert (stored.details["owner_time"], stored.details["game"]) == (7, "base")
    # no ownership fields or ids anywhere in its storage file
    assert "own" not in stored.details and "fields" not in stored.details
    for words in (b"2002", b'"own"', b'"fields"'):
        assert words not in stored.path.read_bytes() and words not in storage.share_bytes(stored)
    _fresh(window)
    picked = []

    def pick(parent, app_, question, names_, why=None, **_k):
        picked.append((names_, why))
        return next(i for i, n in enumerate(names_) if "First" in n)
    monkeypatch.setattr(actions, "choose", pick)
    change = actions.fetch_stored(window, stored)
    assert change is not None and change.what == "fetch 'Home' back from storage"
    assert not any("account" in text for text in asked)        # the same account: no copy
    applied(window)
    _root, psd, names = _bases(live, 1)
    assert names == ["Deck", "Home"]
    record = api.items(psd, "PersistentPlayerBases")[1]
    assert api.get(record, "Position") == HOME and len(api.items(record, "Objects")) == 4
    assert [api.get(p, "Name") for p in api.items(psd, "TeleportEndpoints")] == ["Home"]
    ted = api.get(psd, "TerrainEditData")
    assert api.get(ted, "BufferSizes")[0] == 2 and api.get(ted, "BufferProtected")[0] is True
    assert storage.listed(storage.storage_dir(vault, create=False))[0] == []


def test_a_parked_base_goes_back_into_the_game_it_came_from_only(parking):
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes, _asked = parking
    assert actions.park(window, _base(window, "Home")) is not None
    (park,) = storage.parks(window.held.changes)
    stored = storage.Stored(None, None, park.details)
    why = actions._base_game_why(stored)
    place = _base(window, "Deck", 2).place
    assert why(place, "base") == ""
    assert why(place, "expedition") == ("a base goes back into the game it was parked from: "
                                        "the main game")


def test_other_bases_are_greyed_and_a_base_is_parked_one_at_a_time(parking):
    from nms_savecraft.gui import itemactions, pages_assets
    window, _live, _vault, _notes, _asked = parking
    deck, home = _base(window, "Deck"), _base(window, "Home")
    action = itemactions._park(window, deck, itemactions.Action)
    assert action.why == itemactions.NOT_PARKED_BASE and len(action.why) <= 80
    assert itemactions._park(window, home, itemactions.Action).why == ""
    page = window.show("assets")
    swift = next(c for c in window.snapshot.index.copies if c.asset.name == "Swift"
                 and c.place.slot == 1)
    why = page._several_why([home, swift])(pages_assets.PARK)
    assert why == f"'Home': {pages_assets.BASE_ALONE}"


def test_the_question_before_parking_says_where_it_can_come_back():
    """A base parked from an expedition goes back only into a save on an
    expedition (_base_game_why); the question says so before it is parked."""
    from nms_savecraft.gui import actions
    main = actions.park_base_words("'Home'", "HomePlanetBase", "base")
    trip = actions.park_base_words("'Home'", "HomePlanetBase", "expedition")
    space = actions.park_base_words("'Orbit'", "PlayerSpaceBase", "base")
    assert "expedition" not in main and "not tested in the game" in main
    assert "it can come back only into a save on an expedition" in trip
    assert "leaves its place in space: the base and its teleporter entry go" in space
