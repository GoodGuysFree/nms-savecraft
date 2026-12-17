"""The Starship Archive on the Ship slots page: the
archived ships of the save shown as cards below the slots, Archive ship on a card (or a ship
dragged onto the archive), Restore to a slot (or an archived ship dragged onto an empty slot)
and Delete... on an archived one. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import shiparchive
from nms_savecraft.gui import actions, itemactions

from .test_corvettes import CORVETTE, MINE, base, empty_ship, save, ship
from .test_gui import close, fire, open_app, pump
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, T1


def _stored(name, seed):
    r = copy.deepcopy(shiparchive.EMPTY_RECORD)
    r["Ownership"] = ship(name, FIGHTER, seed)
    r["ArchivedName"], r["ArchivedClass"] = name, {"ShipClass": "Royal"}
    r["ArchivedInventoryClass"] = {"InventoryClass": "S"}
    return r


def _keeper():
    root = save("Keeper", [ship("Dart", FIGHTER, 0x11), ship("Hall", CORVETTE, T1),
                           ship("Spare", FIGHTER, 0x12)] + [empty_ship() for _ in range(9)],
                [base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 1, parts=6, ts=T1)],
                primary=0)
    psd = root["BaseContext"]["PlayerStateData"]
    # a freighter: its fleet terminal is the way into the archive
    psd["CurrentFreighter"] = {"Filename": "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTER.SCENE.MBIN"}
    psd[shiparchive.LIST] = [_stored("Old Glory", 0x90), _stored("Second", 0x91)] + [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(16)]
    return root


def _lone():
    """Dart, and no other ship the game can fly: Hall without its design, Spare's seed marked
    not valid."""
    root = _keeper()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["PersistentPlayerBases"] = psd["PersistentPlayerBases"][:1]
    psd["ShipOwnership"][2]["Resource"]["Seed"] = [False, "0x0"]
    return root


@pytest.fixture
def window(tmp_path, request):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    made = _lone() if getattr(request, "param", None) == "lone" else _keeper()
    testing.write_steam_save(live, 1, made, name="Keeper", saved_at=1_790_000_000)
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


def _page(window):
    page = window.show("shipslots")
    page.save_box.current(0)
    page._picked()
    pump(window, lambda: page.slots is not None)
    return page


def _actions(page):
    return {a.text: a for a in page.archive_actions()}


def _names_shown(page):
    """The names on the archived ships' cards, in their order."""
    out = []
    for at in sorted(page.archive_cards):
        frame = page.archive_cards[at]
        labels = [w for w in frame.winfo_children() if w.winfo_class() == "TLabel"]
        out.append(labels[-1].cget("text"))
    return out


def test_the_archived_ships_of_the_save_are_cards_below_the_slots(window):
    page = _page(window)
    assert _names_shown(page) == ["Old Glory", "Second"]
    assert "2 of 18" in page.archive_title.cget("text")
    assert int(page.archive_head.grid_info()["row"]) == 3          # below the 12 slots
    assert all(int(r.grid_info()["row"]) == 4 for r in page.archive_rings.values())


def test_archive_ship_is_on_a_ship_s_card_and_holds_the_change(window):
    page = _page(window)
    entries = {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(5)}
    assert entries["Archive ship"] is False                      # an empty slot
    entries = {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(1)}
    assert entries["Archive ship"] is False                      # a corvette
    entries = {label: cmd for label, cmd, on in page.menu_entries(2) if on}
    with testing.game_closed():
        entries["Archive ship"]()
    assert len(window.held) == 1
    assert window.held.changes[0].what == "archive the ship 'Spare'"


@pytest.mark.parametrize("window", ["lone"], indirect=True)
def test_archive_ship_is_greyed_on_the_last_ship_the_game_can_fly(window):
    page = _page(window)
    found = [(label, on) for label, _cmd, on in page.menu_entries(0)
             if label.startswith("Archive ship")]
    assert found and not found[0][1] and itemactions.ONLY_FLYABLE in found[0][0]


def test_restore_and_delete_need_an_archived_ship_chosen(window):
    page = _page(window)
    acts = _actions(page)
    assert not acts["Restore to a slot"].on(False)
    assert acts["Restore to a slot"].why == itemactions.CHOOSE_ARCHIVED
    page.choose_archived(1)
    acts = _actions(page)
    assert acts["Restore to a slot"].on(False) and acts["Delete..."].on(False)
    with testing.game_closed():
        acts["Restore to a slot"].command()
    assert window.held.changes[0].what == \
        "take 'Second' out of the Starship Archive into slot 4"


def test_delete_asks_first(window, monkeypatch):
    page = _page(window)
    page.choose_archived(0)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        _actions(page)["Delete..."].command()
    assert asked and "Old Glory" in asked[0]
    assert window.held.changes[0].what == "delete 'Old Glory' from the Starship Archive"


def test_the_cards_follow_the_change_held(window):
    page = _page(window)
    page.choose_archived(0)
    with testing.game_closed():
        _actions(page)["Restore to a slot"].command()
    page.read()                                 # as on_held does while the page shows
    assert _names_shown(page) == ["Second"]
    assert page.archived is None                # what was chosen is gone


def test_an_archived_ship_dropped_on_an_empty_slot_goes_there(window, monkeypatch):
    page = _page(window)
    said = []
    monkeypatch.setattr("nms_savecraft.gui.messagebox.showinfo", lambda *a, **k: said.append(a[1]))
    with testing.game_closed():
        page.drop(("archived", 0), 0)           # a slot with a ship: says so, holds nothing
        assert said and not window.held
        page.drop(("archived", 0), 7)
    assert window.held.changes[0].what == \
        "take 'Old Glory' out of the Starship Archive into slot 8"


def test_a_ship_dropped_on_the_archive_is_archived(window, monkeypatch):
    from types import SimpleNamespace
    page = _page(window)
    page._drag = {"what": ("card", 2), "x": 0, "y": 0, "moved": True}
    monkeypatch.setattr(page, "_over_archive", lambda x, y: True)
    with testing.game_closed():
        page._release(SimpleNamespace(x_root=5, y_root=5, state=0))
    assert window.held.changes[0].what == "archive the ship 'Spare'"


def test_a_corvette_dropped_on_the_archive_is_offered_storage_instead(window, monkeypatch):
    """A corvette dragged to the archive is offered storage instead."""
    from types import SimpleNamespace
    from nms_savecraft.gui import pages_shipslots
    page = _page(window)
    asked = []
    monkeypatch.setattr(actions.messagebox, "asknotes",
                        lambda title, text, **k: asked.append((title, text)) or "")
    monkeypatch.setattr(page, "_over_archive", lambda x, y: True)
    page._drag = {"what": ("card", 1), "x": 0, "y": 0, "moved": True}
    with testing.game_closed():
        page._release(SimpleNamespace(x_root=5, y_root=5, state=0))
    assert asked and asked[0][0] == "Park in storage"
    assert asked[0][1].startswith(pages_shipslots.CORVETTE_NO_ARCHIVE) and "Hall" in asked[0][1]
    assert len(window.held) == 1 and "archive" not in window.held.changes[0].what


def test_a_corvette_that_can_t_be_parked_says_why(window, monkeypatch):
    from types import SimpleNamespace
    page = _page(window)
    said = []
    monkeypatch.setattr("nms_savecraft.gui.messagebox.showinfo",
                        lambda title, text, **k: said.append((title, text)))
    monkeypatch.setattr(itemactions, "park_why", lambda copy: "the corvette in use stays")
    monkeypatch.setattr(page, "_over_archive", lambda x, y: True)
    page._drag = {"what": ("card", 1), "x": 0, "y": 0, "moved": True}
    with testing.game_closed():
        page._release(SimpleNamespace(x_root=5, y_root=5, state=0))
    assert said and said[0][0] == "Starship Archive" and "in use stays" in said[0][1]
    assert not window.held


def _click(widget):
    """A left click on ``widget``, through the window, as the mouse gives it."""
    widget.event_generate("<Button-1>", x=4, y=4)
    widget.event_generate("<ButtonRelease-1>", x=4, y=4)
    widget.update()


def _boxed(page, rings) -> list:
    """The keys of ``rings`` boxed in the accent colour: what shows as chosen."""
    accent = page.app.p["accent"]
    return [k for k, ring in rings.items() if ring.cget("highlightbackground") == accent]


def test_choosing_an_archived_ship_lets_the_slot_chosen_go(window):
    """One thing chosen on the page at a time: a ship in the archive chosen after a slot, only
    it is boxed, the slot's buttons grey, and Restore goes into the lowest empty slot."""
    page = _page(window)
    _click(page.cards[6])
    assert _boxed(page, page.rings) == [6] and page.selected == 6
    _click(page.archive_cards[1])
    assert _boxed(page, page.rings) == [] and _boxed(page, page.archive_rings) == [1]
    assert page.selected is None and page.archived == 1
    assert page.what.cget("text") == ""                 # the slot's bar says no slot
    assert page.buttons["copy"].instate(["disabled"])
    assert page.buttons["restore"].instate(["!disabled"])
    with testing.game_closed():
        page.buttons["restore"].invoke()
    assert window.held.changes[0].what == \
        "take 'Second' out of the Starship Archive into slot 4"


def test_choosing_a_slot_lets_the_archived_ship_chosen_go(window):
    page = _page(window)
    _click(page.archive_cards[0])
    assert _boxed(page, page.archive_rings) == [0]
    _click(page.cards[2])
    assert _boxed(page, page.archive_rings) == [] and _boxed(page, page.rings) == [2]
    assert page.archived is None and page.selected == 2
    assert page.buttons["restore"].instate(["disabled"])
    assert page.buttons["copy"].instate(["!disabled"])


def test_the_keyboard_choosing_a_slot_lets_the_archived_ship_chosen_go(window):
    page = _page(window)
    _click(page.archive_cards[1])
    fire(page.rings[0], "<space>")
    page.update()
    assert _boxed(page, page.archive_rings) == [] and _boxed(page, page.rings) == [0]
    assert page.archived is None and page.selected == 0


# --- the archived ships from the keyboard, as the stored multi-tools ---------------------------

def test_tab_reaches_the_archived_ships_after_the_slots(window):
    page = _page(window)
    window.deiconify()                  # Tab goes only to what is on the screen
    window.update()
    last = page.rings[max(page.rings)]
    first = page.archive_rings[0]
    assert str(first.cget("takefocus")) == "1"
    assert str(last.tk_focusNext()) == str(first)
    assert str(first.tk_focusNext()) == str(page.archive_rings[1])


def test_the_arrows_move_between_the_archived_ships(window):
    page = _page(window)
    window.deiconify()                  # the keyboard goes only to a window on the screen
    window.update()
    first, second = page.archive_rings[0], page.archive_rings[1]
    assert fire(first, "<Right>") == "break"
    assert str(window.tk.call("focus", "-lastfor", window)) == str(second)
    fire(second, "<Left>")
    assert str(window.tk.call("focus", "-lastfor", window)) == str(first)
    fire(page.rings[8], "<Down>")       # down from the slots' last row into the archive
    assert str(window.tk.call("focus", "-lastfor", window)) == str(first)


def test_space_chooses_an_archived_ship_and_lets_the_slot_chosen_go(window):
    page = _page(window)
    fire(page.rings[6], "<space>")
    assert page.selected == 6
    ring = page.archive_rings[1]
    fire(ring, "<space>")
    page.update()
    assert page.archived == 1 and page.selected is None
    assert _boxed(page, page.rings) == [] and _boxed(page, page.archive_rings) == [1]
    assert page.buttons["restore"].instate(["!disabled"])
    # where the keyboard is shows: its box in the accent colour, which reads on the page
    from nms_savecraft.gui import theme
    assert str(ring.cget("highlightcolor")) == page.app.p["accent"]
    assert int(str(ring.cget("highlightthickness"))) >= 1
    for look in ("light", "dark"):
        p = theme.PALETTES[look]
        assert theme.contrast(p["accent"], p["bg"]) >= 3
    fire(page.archive_rings[0], "<FocusIn>")             # Tab onto it chooses it too
    assert page.archived == 0
    fire(page.archive_rings[1], "<Return>")
    assert page.archived == 1


def test_the_menu_key_opens_the_archived_ship_s_menu(window, monkeypatch):
    page = _page(window)
    shown = []
    monkeypatch.setattr(page, "_popup", lambda event, groups: shown.append(
        [a.text for g in groups for a in g]))
    ring = page.archive_rings[1]
    for press in ("<Shift-F10>", "<App>"):
        shown.clear()
        fire(ring, press)
        fire(ring, {"<Shift-F10>": "<KeyRelease-F10>", "<App>": "<KeyRelease-App>"}[press])
        window.after(30)
        window.update()
        assert page.archived == 1
        assert shown and "Restore to a slot" in shown[0]
