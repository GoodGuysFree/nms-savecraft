"""Ships that lost their authentication, marked, with an action per ship. A ship
not of the Fabricator's five models whose look entry holds Fabricator parts left behind is built
without its seed (not authenticated, half the trade-in); emptying that entry restores it; a
Fabricator-built ship's parts are its shape and are never emptied. The (!) shows on its Ship
slots card and in the Assets list's (!) column, Restore authentication is on its menu there,
and the Problems page lists it with Fix it. Made-up saves in temp folders; no real dialog."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import authentication, config, copies, problems, shipslots, writer
from nms_savecraft.edits import EditError
from nms_savecraft.gui import finder, itemactions, messagebox

from .test_corvettes import CORVETTE, MINE, K, applied, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, T1

#: A special ship's model, not one of the Fabricator's (made-up path under the game's own).
GOLDEN = "MODELS/COMMON/SPACECRAFT/FIGHTERS/SPECIAL/RASAMAMAGOLD.SCENE.MBIN"
#: A look entry's CustomData holding a Fabricator part group (keys as the save keeps them).
PARTS = testing.obfuscated({"DescriptorGroups": ["^FIGHT_COCKAB"]})


def blank():
    return {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
        "BoneScales": [], "Scale": 1.0}}


def leftover():
    """A Fabricator Fighter's look, as found copied onto five other ships."""
    return {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": ["^FIGHT_COCKAB", "^FIGHT_WINGB", "^FIGHT_ENGIB"],
        "PaletteID": "^",
        "Colours": [{"Palette": {"Palette": "Paint", "ColourAlt": "Primary"},
                     "Colour": [0.1, 0.2, 0.3, 1.0]}],
        "TextureOptions": [{"TextureOptionGroupName": "^SHIP_FIGHT",
                            "TextureOptionName": "^COATING"}],
        "BoneScales": [], "Scale": 1.0}}


def fleet(named: bool = False, **psd):
    """Slot 1 Swift (seed-built), 2 Gilded (a special with a leftover look), 3 Maker (built at
    the Fabricator), 4 Hall (a corvette with a leftover look), 8 Spare (a special with one,
    its look at 18), the rest empty."""
    ships = [ship("Swift", FIGHTER, 0x11), ship("Gilded", GOLDEN, 0x0),
             ship("Maker", FIGHTER, 0x22), ship("Hall", CORVETTE, T1)] \
        + [empty_ship() for _ in range(3)] + [ship("Spare", GOLDEN, 0x0)] \
        + [empty_ship() for _ in range(4)]
    root = save("Fleet", ships, [base("HomePlanetBase", MINE),
                                 base("PlayerShipBase", MINE, 3, parts=7, ts=T1)])
    node = root["BaseContext"]["PlayerStateData"]
    looks = [blank() for _ in range(24)]
    for slot in (1, 2, 3, 7):
        looks[copies.look_index(slot)] = leftover()
    node["CharacterCustomisationData"] = looks
    node.update(psd)
    return root if named else testing.obfuscated(root)


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def _look(root, slot):
    return _psd(root)[K("CharacterCustomisationData")][copies.look_index(slot)]


# --- what is lost, and what is not -------------------------------------------------------------

def test_leftover_parts_on_a_special_ship_or_a_corvette_are_a_lost_authentication():
    root = fleet()
    assert authentication.lost_slots(root, "base") == [1, 3, 7]
    assert authentication.why_not_in(root, "base", 1) == ""
    assert authentication.why_not_in(root, "base", 3) == ""          # a corvette too
    assert authentication.why_not_in(root, "base", 0) == authentication.AUTHENTIC
    assert authentication.why_not_in(root, "base", 4) == authentication.EMPTY


def test_a_fabricator_built_ship_is_never_one_and_never_emptied():
    """A _PROC ship's groups are never emptied: they are its shape."""
    root = fleet()
    assert not authentication.lost_in(root, "base", 2)
    assert authentication.why_not_in(root, "base", 2) == authentication.FABRICATOR
    with pytest.raises(EditError, match="Fabricator-built"):
        authentication.restore(root, 2)
    for model in ("MODELS/COMMON/SPACECRAFT/DROPSHIPS/DROPSHIP_PROC.SCENE.MBIN",
                  "MODELS/COMMON/SPACECRAFT/SCIENTIFIC/SCIENTIFIC_PROC.SCENE.MBIN",
                  "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN",
                  "MODELS/COMMON/SPACECRAFT/SAILSHIP/SAILSHIP_PROC.SCENE.MBIN"):
        assert authentication.fabricator_model(model)
        assert not authentication.lost(model, PARTS)
    assert authentication.lost(GOLDEN, PARTS)


def test_restore_empties_its_look_entry_and_nothing_else():
    root = fleet()
    edit = authentication.restore(root, 1)
    assert edit.what == "restore the authentication of 'Gilded'"
    assert "Restore the authentication of 'Gilded'?" in edit.ask
    assert "worth half in a trade" in edit.ask
    # plain words
    assert "look entry" not in edit.ask and "part group" not in edit.ask
    assert "Undo" in edit.ask
    after = applied(root, edit)
    assert _look(after, 1) == testing.obfuscated(blank())
    assert not authentication.lost_in(after, "base", 1)
    for field in ("ShipOwnership", "ShipUsesLegacyColours", "PersistentPlayerBases"):
        assert _psd(after)[K(field)] == _psd(root)[K(field)]
    looks, before = _psd(after)[K("CharacterCustomisationData")], \
        _psd(root)[K("CharacterCustomisationData")]
    assert [n for n in range(len(looks)) if looks[n] != before[n]] == [copies.look_index(1)]
    assert authentication.lost_slots(after, "base") == [3, 7]


def test_slots_7_to_12_keep_their_look_further_on():
    root = fleet()
    after = applied(root, authentication.restore(root, 7))
    assert copies.look_index(7) == 18
    assert _psd(after)[K("CharacterCustomisationData")][18] == testing.obfuscated(blank())


def test_a_corvette_s_question_does_not_speak_of_a_trade():
    """The same flag on a corvette; whether one is traded in is not known."""
    edit = authentication.restore(fleet(), 3, name_of=lambda _card: "Hall")
    assert "Restore the authentication of 'Hall'" in edit.ask and "trade" not in edit.ask


def test_only_the_fields_its_look_has_are_written():
    named = fleet(named=True)
    look = named["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"][4]
    del look["CustomData"]["BoneScales"]
    root = testing.obfuscated(named)
    after = applied(root, authentication.restore(root, 1))
    custom = api.get(_look(after, 1), "CustomData")
    assert api.get(custom, "BoneScales") is None
    assert api.items(custom, "DescriptorGroups") == [] and api.items(custom, "Colours") == []


def unseeded(named):
    """``named`` (fleet(named=True)) with Gilded's seed marked not valid."""
    named["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]["Resource"]["Seed"] = [
        False, "0x0"]
    return named


def test_a_seed_marked_not_valid_is_not_marked_and_not_restored():
    """Emptying its look would not authenticate it (the game builds a ship whose
    seed is marked not valid seedless anyway): no (!), no Problems entry; the menu entry is
    greyed, saying why."""
    root = testing.obfuscated(unseeded(fleet(named=True)))
    assert not authentication.lost_in(root, "base", 1)
    assert authentication.lost_slots(root, "base") == [3, 7]
    assert authentication.why_not_in(root, "base", 1) == authentication.NO_SEED
    with pytest.raises(EditError, match="seed"):
        authentication.restore(root, 1)
    assert not [p for p in problems.check(problems.Look(root)) if "'Gilded'" in p.words]
    assert not authentication.lost(GOLDEN, PARTS,
                                   [False, "0x0"])
    assert authentication.lost(GOLDEN, PARTS, [True, "0x0"])


def test_the_facts_of_a_save_say_a_seed_marked_not_valid():
    """The Assets page reads the save's facts (saveindex.looks_of): ``seedless`` there."""
    from nms_savecraft import saveindex
    root = testing.obfuscated(unseeded(fleet(named=True)))
    assets = {a.index: a for a in api.assets_of(root) if a.kind in ("ship", "corvette")}
    looks = saveindex.looks_of(root, assets.values())
    gilded, spare = (looks[saveindex.name_key(assets[n])] for n in (1, 7))
    assert gilded.get("seedless") is True and "seedless" not in spare
    assert saveindex._look_ok(gilded) and saveindex.LOOKS_VERSION == 4
    assert not authentication.lost_look(assets[1], gilded)
    assert authentication.why_not_look(assets[1], gilded) == authentication.NO_SEED
    assert authentication.lost_look(assets[7], spare)


def test_only_the_models_seen_unchanged_are_said_to_keep_their_look():
    """The Golden Rasamama, the Vintage Interceptor and
    a corvette keep their look; on another model the seedless build took each part group's
    first option, so it takes its seed's own look."""
    assert "should look the same" in authentication.restore(fleet(), 1).ask
    assert "should look the same" in authentication.restore(fleet(), 3).ask
    named = fleet(named=True)
    named["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]["Resource"]["Filename"] = (
        "MODELS/COMMON/SPACECRAFT/S-CLASS/BIOPARTS/BIOSHIP_PROC.SCENE.MBIN")
    ask = authentication.restore(testing.obfuscated(named), 1).ask
    assert "should look the same" not in ask
    assert "its parts and colours may change to its seed's own" in ask
    assert "VINTAGEINTERCEPTOR" in authentication.SAME_LOOK


def test_a_corvette_s_words_do_not_speak_of_a_trade():
    """Whether a corvette is traded in is not known."""
    assert "trade" in authentication.words_of("ship")
    assert "trade" not in authentication.words_of("corvette")
    assert "Restore authentication" in authentication.words_of("corvette")


def test_a_save_that_keeps_no_look_for_the_slot_says_so():
    named = fleet(named=True)
    named["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = []
    root = testing.obfuscated(named)
    assert not authentication.lost_slots(root, "base")
    assert authentication.why_not_in(root, "base", 1) == authentication.NO_LOOK


# --- the Problems page ---------------------------------------------------------------------

def test_the_problems_page_lists_each_with_fix_it():
    root = fleet()
    found = problems.lost_authentication(problems.Look(root))
    assert [p.where for p in found] == [("shipslots", 1, None), ("shipslots", 3, None),
                                        ("shipslots", 7, None)]
    gilded, hall, _spare = found
    assert "The ship 'Gilded' (slot 2) is not authenticated" in gilded.words
    assert "worth half in a trade" in gilded.words and not gilded.warning
    assert gilded.fix and "trade" not in hall.words
    # what the page lists: the same, each with its Fix it (it can be made on this save)
    assert [p for p in problems.check(problems.Look(root)) if p.kind == "auth"] == found
    # found again the same for the same save: Fix it finds it there
    assert problems.lost_authentication(problems.Look(root)) == found
    edit = problems.fix_edit(root, gilded)
    assert edit.what == "restore the authentication of 'Gilded'"
    after = applied(root, edit)
    assert [p.args for p in problems.lost_authentication(problems.Look(after))] == [
        ("base", 3), ("base", 7)]
    with pytest.raises(EditError, match="checking again"):     # put right since
        problems.fix_edit(after, gilded)
    assert "auth" in problems.KINDS and "auth" in problems.signature()


def test_a_healthy_save_has_no_lost_authentication():
    from .test_shipslots import healthy
    assert problems.lost_authentication(problems.Look(healthy())) == []


# --- the pages -----------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    yield from _window(tmp_path, fleet(named=True))


@pytest.fixture
def unseeded_window(tmp_path):
    yield from _window(tmp_path, unseeded(fleet(named=True)))


def _window(tmp_path, root):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="Fleet", saved_at=1_790_000_000)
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


def _texts(widget):
    out = []
    for w in widget.winfo_children():
        try:
            out.append(str(w.cget("text")))
        except Exception:  # noqa: BLE001 - frames have no text
            pass
        out += _texts(w)
    return out


def _ship_slots(window):
    page = window.show("shipslots")
    page.save_box.current(0)
    page._picked()
    return page


def test_the_ship_slots_card_shows_the_mark_and_its_menu_restores_it(window, monkeypatch):
    page = _ship_slots(window)
    assert authentication.CARD_LINE in _texts(page.cards[1])
    assert authentication.CARD_LINE in _texts(page.cards[3])
    assert authentication.CARD_LINE not in _texts(page.cards[0])
    assert authentication.CARD_LINE not in _texts(page.cards[2])
    entries = {label: on for label, _cmd, on in page.menu_entries(2)}
    assert entries[f"{itemactions.RESTORE_AUTH}: {authentication.FABRICATOR}"] is False
    entries = {label: on for label, _cmd, on in page.menu_entries(0)}
    assert entries[f"{itemactions.RESTORE_AUTH}: {authentication.AUTHENTIC}"] is False
    # the bar has its button, as every entry of the menu
    assert itemactions.RESTORE_AUTH in [b.cget("text") for b in page.card_buttons]
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    entries = {label: cmd for label, cmd, on in page.menu_entries(1) if on}
    with testing.game_closed():
        entries[itemactions.RESTORE_AUTH]()
    assert asked and asked[0].startswith("Restore the authentication of 'Gilded'")
    assert len(window.held) == 1
    assert window.held.changes[0].what == "restore the authentication of 'Gilded'"
    root = writer.root_now(window.held, page.chosen())
    assert authentication.lost_slots(root, "base") == [3, 7]
    page = _ship_slots(window)
    assert authentication.CARD_LINE not in _texts(page.cards[1])


def test_the_assets_list_marks_it_and_its_menu_restores_it(window, monkeypatch):
    page = window.show("assets")
    rows = {c.asset.name: (iid, c) for iid, c in page.rows.items()
            if c.asset.kind in ("ship", "corvette")}
    iid, gilded = rows["Gilded"]
    assert authentication.MARK in page.cells(gilded)["loads"]
    assert "lost_auth" in page.tree.item(iid, "tags")
    assert "Fabricator parts left in its look" in page._mark_tip(iid)
    assert authentication.MARK not in page.cells(rows["Swift"][1])["loads"]
    assert authentication.MARK not in page.cells(rows["Maker"][1])["loads"]
    assert authentication.MARK in page.cells(rows["Hall"][1])["loads"]
    assert "trade" not in page._mark_tip(rows["Hall"][0])
    assert "worth half in a trade" in page._mark_tip(iid)

    def entry(c):
        return next(a for g in page.actions_of(c) for a in g if a.text == itemactions.RESTORE_AUTH)
    assert entry(rows["Maker"][1]).why == authentication.FABRICATOR
    assert entry(rows["Swift"][1]).why == authentication.AUTHENTIC
    action = entry(gilded)
    assert action.why == "" and action.changes and action.command is not None
    page.tree.selection_set(iid)
    page._on_select()
    assert "Authenticated" in _texts(page.detail)
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        action.command()
    assert len(window.held) == 1
    assert window.held.changes[0].what == "restore the authentication of 'Gilded'"
    assert pump(window, lambda: authentication.MARK not in window.page("assets").cells(next(
        c for c in window.page("assets").rows.values() if c.asset.name == "Gilded"))["loads"])


def test_restore_authentication_is_published_on_ship_slots(window):
    spot = next(s for s in finder.SPOTS if s.name == itemactions.RESTORE_AUTH)
    assert spot.page == "shipslots"
    window.show("shipslots", record=False)
    assert finder.locate(window, spot) is not None
    assert itemactions.RESTORE_AUTH in [s.name for s in finder.matches("authentication")]
    assert itemactions.RESTORE_AUTH in [s.name for s in finder.matches("trade-in value")]


def test_a_ship_whose_seed_is_marked_not_valid_has_no_mark_and_a_greyed_entry(unseeded_window):
    """No (!) on its card or its row; Restore authentication greyed, saying why."""
    window = unseeded_window
    page = _ship_slots(window)
    assert authentication.CARD_LINE not in _texts(page.cards[1])
    assert authentication.CARD_LINE in _texts(page.cards[3])
    entries = {label: on for label, _cmd, on in page.menu_entries(1)}
    assert entries[f"{itemactions.RESTORE_AUTH}: {authentication.NO_SEED}"] is False
    assets = window.show("assets")
    rows = {c.asset.name: (iid, c) for iid, c in assets.rows.items()
            if c.asset.kind in ("ship", "corvette")}
    iid, gilded = rows["Gilded"]
    assert authentication.MARK not in assets.cells(gilded)["loads"]
    assert "lost_auth" not in assets.tree.item(iid, "tags")
    entry = next(a for g in assets.actions_of(gilded) for a in g
                 if a.text == itemactions.RESTORE_AUTH)
    assert entry.why == authentication.NO_SEED


# --- a ship of the expedition --------------------------------------------------------------

def _away():
    """A save on an expedition: a healthy main game; the expedition holds the fleet."""
    from .test_expedition_corvettes import _healthy_plain, on_expedition
    return on_expedition(_healthy_plain(), fleet(named=True))


def test_a_ship_of_the_expedition_has_go_there_as_one_of_the_main_game_does():
    found = problems.lost_authentication(problems.Look(testing.obfuscated(_away())))
    assert [(p.context, p.where, p.args) for p in found] == [
        ("expedition", ("shipslots", 1, None), ("expedition", 1)),
        ("expedition", ("shipslots", 3, None), ("expedition", 3)),
        ("expedition", ("shipslots", 7, None), ("expedition", 7))]
    # the main game's, while the player is on the expedition: Go there too
    root = _away()
    root["BaseContext"], root["ExpeditionContext"] = (root["ExpeditionContext"],
                                                       root["BaseContext"])
    found = problems.lost_authentication(problems.Look(testing.obfuscated(root)))
    assert [(p.context, p.where) for p in found] == [
        ("base", ("shipslots", 1, None)), ("base", ("shipslots", 3, None)),
        ("base", ("shipslots", 7, None))]


@pytest.fixture
def away_window(tmp_path):
    yield from _window(tmp_path, _away())


def test_go_there_shows_the_expedition_s_ship(away_window):
    window = away_window
    page = window.show("problems")
    page.check_now()
    rows = [(pl, p) for pl, p in page.listed_problems() if p.kind == "auth"]
    assert rows and all(p.context == "expedition" and p.where for _pl, p in rows)
    place, p = rows[0]
    ships = window.page("shipslots")
    ships._games[place] = "base"                    # the main game shown before
    page.go_there(place, p)
    window.update()
    assert window.current == "shipslots"
    assert ships.context == "expedition" and ships.selected == p.where[1] == 1
    window.go_back()
    assert window.current == "problems"
