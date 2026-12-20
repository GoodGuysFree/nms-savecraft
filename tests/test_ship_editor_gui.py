"""Edit ship... (the ship editor opened by a double-click on Ship slots, a right-click Edit
ship, or a button): on a ship card's menu and the bar of Ship slots,
on a ship's menu on Assets, a double-click on a card; greyed for a corvette and an older
version, saying why; the window shows the ship's picture, seed, colours and base stats, warns
about a stat outside the game's range and holds what it chose as one change. Made-up saves and
game data in temp folders; the window and its questions are answered here."""
from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import pictures, shipeditor, writer
from nms_savecraft.gui import actions, editship, itemactions

from .test_gui import close, fire, open_app, pump
from .test_pictures import _picture_set
from .test_play_unlocks import data_root
from .test_ship_editor import (A_FIGHTER, CORVETTE, FIGHTER, HAULER, S_FIGHTER, _rows,
                               add_palettes, plain_save, ship)
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture
from .test_ui_same_actions import _entries, _row

ENTRY = itemactions.EDIT_SHIP


def _text(label: str) -> str:
    return label.split(": ")[0]


def _command(groups, text=ENTRY):
    return next(a for g in groups for a in g if a.text == text)


# --- where it is offered ------------------------------------------------------------------------

def test_edit_ship_is_on_a_ship_card_s_menu_greyed_for_a_corvette_and_an_older_version(
        window, monkeypatch):
    page = _page(window)
    entries = {label: on for label, _c, on in page.menu_entries(3)}
    assert entries[ENTRY] is True
    corvette = {label: on for label, _c, on in page.menu_entries(2)}
    assert corvette[f"{ENTRY}: {shipeditor.CORVETTE}"] is False
    monkeypatch.setattr(page, "live", lambda: False)
    older = {label: on for label, _c, on in page.menu_entries(3)}
    assert older[f"{ENTRY}: {itemactions.OLDER}"] is False


def test_the_bar_has_its_button_greyed_and_enabled_with_the_card_chosen(window):
    page = _page(window)
    button = next(b for b in page.card_buttons if b.cget("text") == ENTRY)
    page.select(3)
    assert button.instate(["!disabled"])
    page.select(2)
    assert button.instate(["disabled"]) and itemactions.tip_of(button) == shipeditor.CORVETTE
    page.select(7)
    assert button.instate(["disabled"]) and itemactions.tip_of(button) == itemactions.EMPTY


def test_the_menu_entry_opens_the_window_for_its_ship_and_holds_what_it_chose(window,
                                                                               monkeypatch):
    seen = []

    def chosen(app, s, name, data):
        seen.append((s.slot, s.context, s.model, s.seed))
        return shipeditor.Wanted(s.seed, True)
    monkeypatch.setattr(editship, "dialog", chosen)
    page = _page(window)
    with testing.game_closed():
        _command(page.menu_groups(3)).command()
    assert seen == [(3, "base", FIGHTER, 0xA5)]
    assert len(window.held) == 1
    assert window.held.changes[0].what.endswith(": its old colours")
    root = writer.root_now(window.held, page.chosen())
    assert api.items(api.get(root, "BaseContext", "PlayerStateData"),
                     "ShipUsesLegacyColours")[3] is True


def test_cancel_holds_nothing(window, monkeypatch):
    monkeypatch.setattr(editship, "dialog", lambda *a: None)
    page = _page(window)
    with testing.game_closed():
        page.edit_ship(3)
    assert not window.held


def test_the_bar_button_opens_the_window_for_the_card_chosen(window, monkeypatch):
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda app, s, n, d: opened.append(s.slot))
    page = _page(window)
    page.select(5)
    with testing.game_closed():
        next(b for b in page.card_buttons if b.cget("text") == ENTRY).invoke()
    assert opened == [5]


def test_a_double_click_on_a_corvette_opens_its_inventory_saying_why_not_the_editor(
        window, monkeypatch):
    """Where the editor cannot open, a double-click does what it did before."""
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda *a: opened.append(a) or None)
    page = _page(window)
    with testing.game_closed():
        fire(page.cards[2], "<Double-1>")
    assert not opened
    inv = window.pages["inventories"]
    assert window.current == "inventories" and (inv.container.index) == 2
    assert shipeditor.CORVETTE in window.status_text.get()
    assert "inventory is shown instead" in window.status_text.get()


def test_while_the_game_runs_a_double_click_opens_the_inventory_saying_why(window,
                                                                            monkeypatch):
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda *a: opened.append(a) or None)
    page = _page(window)
    monkeypatch.setattr(type(window), "read_only", property(lambda self: True))
    fire(page.cards[3], "<Double-1>")
    assert not opened and window.current == "inventories"
    assert window.pages["inventories"].container.index == 3
    assert "nothing is changed while the game runs" in window.status_text.get()


def test_an_older_version_s_double_click_says_why(window, monkeypatch):
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda *a: opened.append(a) or None)
    page = _page(window)
    monkeypatch.setattr(page, "live", lambda: False)
    fire(page.cards[3], "<Double-1>")
    assert not opened and window.current == "shipslots"
    assert itemactions.OLDER in window.status_text.get()


def test_a_ship_that_moved_since_the_list_was_read_is_refused_and_read_again(window,
                                                                            monkeypatch):
    """Never another ship of its model."""
    import dataclasses
    said, reads = [], []
    monkeypatch.setattr(editship.messagebox, "showinfo", lambda t, text, **k: said.append(text))
    monkeypatch.setattr(window, "reload", lambda *a, **k: reads.append(1))
    monkeypatch.setattr(editship, "dialog", lambda *a: pytest.fail("opened"))
    copy = next(c for c in window.snapshot.index.copies if c.place.slot == 1
                and c.asset.kind == "ship" and c.asset.index == 3)
    gone = dataclasses.replace(copy, asset=dataclasses.replace(
        copy.asset, key=copy.asset.model + "|0x00000000000000A6"))
    with testing.game_closed():
        editship.edit_ship(window, gone)
    assert said == [shipeditor.MOVED] and reads


def test_edit_ship_is_on_a_ship_s_menu_on_the_assets_page(window, monkeypatch):
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda app, s, n, d: opened.append(
        (s.slot, s.seed)) or shipeditor.Wanted(s.seed, True))
    assets = window.show("assets")
    assets.refresh()
    fighter = _row(assets, lambda c: c.place.slot == 1 and c.asset.kind == "ship"
                   and c.asset.index == 3)
    entries = dict(_entries(assets.row_menu(fighter, "")))
    assert entries[ENTRY] == "normal"
    corvette = _row(assets, lambda c: c.place.slot == 1 and c.asset.kind == "corvette")
    assert dict(_entries(assets.row_menu(corvette, "")))[
        f"{ENTRY}: {shipeditor.CORVETTE}"] == "disabled"
    copy = assets.rows[fighter]
    with testing.game_closed():
        _command(assets.actions_of(copy)).command()
    assert opened == [(3, 0xA5)] and len(window.held) == 1


# --- the window itself ---------------------------------------------------------------------------

#: The stat ranges, the ship types and a picture set, besides the test game data's tables.
EXTRA = {
    "rules.inventory": {"ShipBaseStatsData": {"game": {
        "Fighter": {"BaseStatsPerClass": {"S": _rows(S_FIGHTER), "A": _rows(A_FIGHTER)}}}}},
    "assets.ships": {FIGHTER: {"ship_class": "Fighter"}, HAULER: {"ship_class": "Dropship"},
                     CORVETTE: {"ship_class": "Corvette"}},
}


def editor_data(root: Path) -> Path:
    data_root(root)
    for build in ("100", "200"):
        at = root / "sets" / build / "set.json"
        meta = json.loads(at.read_text(encoding="utf-8"))
        for name, records in EXTRA.items():
            shard = f"tables/{name}/{build}extra.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": records}), encoding="utf-8")
            meta["tables"][name] = {"key": "id", "count": len(records), "status": "complete",
                                    "shards": [shard]}
        at.write_text(json.dumps(meta), encoding="utf-8")
        _picture_set(root / "pictures" / build)
        add_palettes(root / "pictures" / build)
    pictures.forget()
    return root


@pytest.fixture
def editor(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_save([ship("Swift", seed=0x1),
                                                  ship("Keel", CORVETTE, 1_760_000_000)],
                                                 name="Main"), name="Main",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, plain_save([ship("Drift", seed=0x2)], expedition=True,
                                                 name="Expedition only"),
                             name="Expedition only", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(editor_data(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)
            pictures.forget()


def _window(app) -> tk.Toplevel:
    return next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel)
                and hasattr(w, "parts"))


def _drive(app, steps, wait_for=None, every=60, most=150):
    """Run ``steps(win)`` on the editor's window once it is open (and ``wait_for(win)`` holds)."""
    tries = {"n": 0}

    def go():
        tries["n"] += 1
        try:
            win = _window(app)
        except StopIteration:
            app.after(every, go)
            return
        if wait_for is not None and not wait_for(win) and tries["n"] < most:
            app.after(every, go)
            return
        steps(win)
    app.after(every, go)


def test_the_window_shows_the_ship_and_holds_a_stat_outside_its_range_after_a_question(
        editor, monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or True)
    page = _page(editor)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["image"] = str(parts["picture"].cget("image"))
        var, warn, _first = parts["stats"]["SHIP_DAMAGE"]
        seen["first"] = var.get()
        var.set("999")
        seen["warn"] = warn.cget("text")
        seen["range"] = [str(w.cget("text")) for w in warn.master.winfo_children()
                         if w.winfo_class() == "TLabel"]
        parts["change"].invoke()
    _drive(editor, steps, wait_for=lambda win: str(win.parts["picture"].cget("image")))
    with testing.game_closed():
        page.edit_ship(0)
    assert seen["image"] and seen["first"] == "80.5"
    assert seen["warn"] == ""           # no note: asked at Change
    assert "S class: 70 to 90" in seen["range"]
    assert asked and "Base damage 999 is outside 70 to 90" in asked[0]
    assert len(editor.held) == 1
    root = writer.root_now(editor.held, page.chosen())
    s = shipeditor.read(root, "base", 0)
    assert s.stats[0].value == 999.0


def test_new_seed_changes_the_seed_and_cancel_keeps_nothing(editor):
    page = _page(editor)
    seen = {}

    def steps(win):
        before = win.parts["seed"].get()
        win.parts["new_seed"].invoke()
        seen["changed"] = win.parts["seed"].get() != before
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    s = shipeditor.read(page.root, "base", 0)
    got = editship.dialog(editor, s, "Swift", None)
    assert seen["changed"] and got is None


def test_change_is_greyed_until_something_differs(editor):
    """Opened, Change is greyed; each kind of choice turns it on, and the ship's own back off."""
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = []

    def steps(win):
        change = win.parts["change"]

        def on() -> bool:
            win.update()
            return change.instate(["!disabled"])
        seen.append(("opened", on()))
        for key, other in (("name_box", "Another"), ("seed", "0x00000000DEADBEEF")):
            box = win.parts[key]
            was = box.get()
            box.delete(0, "end")
            box.insert(0, other)
            seen.append((key, on()))
            box.delete(0, "end")
            box.insert(0, was)
            seen.append((f"{key} back", on()))
        box = win.parts["seed"]                     # what cannot be taken: Change says why
        box.insert("end", "zz")
        seen.append(("seed wrong", on()))
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", None)
    assert seen == [("opened", False), ("name_box", True), ("name_box back", False),
                    ("seed", True), ("seed back", False), ("seed wrong", True)]


def test_enter_changes_and_does_nothing_with_nothing_changed(editor):
    """Enter did nothing in Edit ship; with nothing changed it presses nothing: Change is
    greyed, and the window stays."""
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    stayed = []

    def steps(win):
        win.parts["enter"]()
        stayed.append(bool(win.winfo_exists()))
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    assert editship.dialog(editor, s, "Swift", None) is None and stayed == [True]

    def typed(win):
        win.parts["seed"].delete(0, "end")
        win.parts["seed"].insert(0, "0x00000000DEADBEEF")
        win.parts["enter"]()
    _drive(editor, typed)
    got = editship.dialog(editor, s, "Swift", None)
    assert got is not None and got.seed == 0xDEADBEEF


def test_a_seed_typed_and_old_colours_ticked_are_what_it_chooses(editor):
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)

    def steps(win):
        win.parts["seed"].delete(0, "end")
        win.parts["seed"].insert(0, "0x00000000DEADBEEF")
        win.parts["legacy"].invoke()
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", None)
    assert got is not None and got.seed == 0xDEADBEEF and got.legacy is True
    assert got.stats == {} and got.colours == {}


def test_a_colour_clicked_is_chosen_and_greys_use_old_colours(editor, monkeypatch):
    red = (1.0, 0.0, 0.0, 1.0)
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship, w, data: [
        ("Paint 1", "Paint", "Primary", w.colours.get(("Paint", "Primary"),
                                                      (0.5, 0.5, 0.5, 1.0)))])
    monkeypatch.setattr(editship, "ask_colour", lambda parent, rgba, title: red)
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    data = editor.snapshot.data
    seen = {}

    def steps(win):
        (_w, _p, _a, swatch), = win.parts["swatch_list"]
        seen["legacy_before"] = win.parts["legacy"].instate(["!disabled"])
        fire(swatch, "<Button-1>")
        seen["legacy_after"] = win.parts["legacy"].instate(["disabled"])
        (_w, _p, _a, swatch), = win.parts["swatch_list"]
        seen["shown"] = str(swatch.cget("background"))
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert got.colours == {("Paint", "Primary"): red}
    assert seen == {"legacy_before": True, "legacy_after": True, "shown": "#ff0000"}


def test_a_stat_that_is_not_a_number_keeps_the_window_open(editor):
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        var, warn, _f = win.parts["stats"]["SHIP_SHIELD"]
        var.set("lots")
        win.parts["change"].invoke()
        seen["open"] = bool(win.winfo_exists())
        seen["warn"] = warn.cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    assert editship.dialog(editor, s, "Swift", None) is None
    assert seen == {"open": True, "warn": "type a number"}


def test_a_ship_of_an_expedition_only_save_is_edited_in_its_expedition(editor, monkeypatch):
    """pages_shipslots shows such a save's expedition: its editor too."""
    seen = []
    monkeypatch.setattr(editship, "dialog", lambda app, s, n, d: seen.append(s.context)
                        or shipeditor.Wanted(s.seed, True))
    page = _page(editor, slot=2)
    assert page.context == "expedition"
    with testing.game_closed():
        _command(page.menu_groups(0)).command()
    assert seen == ["expedition"] and len(editor.held) == 1
    root = writer.root_now(editor.held, page.chosen())
    assert api.items(api.get(root, "ExpeditionContext", "PlayerStateData"),
                     "ShipUsesLegacyColours")[0] is True


def test_the_name_shown_is_its_own_or_the_one_its_seed_carries(editor, monkeypatch):
    """A renamed ship shows its stored name; otherwise the name the new seed would carry: it
    follows the seed typed."""
    import dataclasses
    monkeypatch.setattr(shipeditor, "seed_name", lambda ship, seed, data: (
        f"Name {seed:X}" if seed is not None else ""))
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        seen["before"] = win.parts["name"].cget("text")
        win.parts["seed"].delete(0, "end")
        win.parts["seed"].insert(0, "ABC")

        def after():
            seen["after"] = win.parts["name"].cget("text")
            win.parts["cancel"].invoke()
        editor.after(editship.TYPED_PAUSE + 300, after)
    _drive(editor, steps)
    editship.dialog(editor, dataclasses.replace(s, name=""), "Name 1", None)
    assert seen == {"before": "Name 1", "after": "Name ABC"}

    def renamed(win):
        win.parts["new_seed"].invoke()

        def after():
            seen["own"] = win.parts["name"].cget("text")
            win.parts["cancel"].invoke()
        editor.after(editship.TYPED_PAUSE + 300, after)
    _drive(editor, renamed)
    editship.dialog(editor, s, "Swift", None)
    assert seen["own"] == "Swift"


def test_a_stat_outside_its_range_is_never_marked(editor):
    """No note in the window, typed or left as it was; the question at Change says it."""
    import dataclasses
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0, editor.snapshot.data)
    wide = dataclasses.replace(s, stats=(dataclasses.replace(s.stats[0], value=999.0),
                                         *s.stats[1:]))
    seen = {}

    def steps(win):
        var, warn, _f = win.parts["stats"]["SHIP_DAMAGE"]
        seen["open"] = warn.cget("text")
        var.set("998")
        seen["typed"] = warn.cget("text")
        var.set("999")
        seen["back"] = warn.cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, wide, "Swift", editor.snapshot.data)
    assert seen["open"] == "" and seen["back"] == ""
    assert seen["typed"] == ""


def test_what_a_new_seed_changes_says_chosen_colours_stay(editor, monkeypatch):
    """What a new seed changes says that the chosen colours stay."""
    import dataclasses
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship, w, data: [
        ("Paint 1", "Paint", "Primary", (0.5, 0.5, 0.5, 1.0))])
    monkeypatch.setattr(editship, "ask_colour", lambda parent, rgba, title: (1.0, 0, 0, 1.0))
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        seen["plain"] = win.parts["seed_note"].cget("text")
        (_w, _p, _a, swatch), = win.parts["swatch_list"]
        fire(swatch, "<Button-1>")
        seen["chosen"] = win.parts["seed_note"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", editor.snapshot.data)
    assert "another shape, colours and handling" in seen["plain"]
    assert "its chosen colours" in seen["chosen"] and "shape, colours" not in seen["chosen"]

    def held(win):
        seen["held"] = win.parts["seed_note"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, held)
    coloured = dataclasses.replace(s, colours=(("Paint", "Primary", (0.1, 0.1, 0.1, 1.0)),))
    editship.dialog(editor, coloured, "Swift", editor.snapshot.data)
    assert "its chosen colours" in seen["held"]


def test_a_fabricator_built_ship_shows_its_name_seed(editor, monkeypatch):
    """A Fabricator-built ship's seed is the one its name comes from: shown as Name seed,
    typed or drawn (New seed) and checked as in seed mode; the name and title follow it, and
    Change holds it."""
    import dataclasses
    monkeypatch.setattr(shipeditor, "seed_name", lambda ship, seed, data: (
        f"Name {seed:X}" if seed is not None else ""))
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        p = win.parts
        seen["head"] = p["seed_head"].cget("text")
        seen["on"] = (p["seed"].instate(["!disabled"]), p["new_seed"].instate(["!disabled"]),
                      bool(p["seed"].winfo_manager()))
        seen["note"] = p["seed_note"].cget("text")
        p["seed"].delete(0, "end")
        p["seed"].insert(0, "xyz")
        seen["bad"] = p["status"].cget("text")
        p["seed"].delete(0, "end")
        p["seed"].insert(0, "ABC")

        def after():
            seen["name"] = p["name"].cget("text")
            seen["title"] = win.title()
            p["change"].invoke()
        editor.after(editship.TYPED_PAUSE + 300, after)
    _drive(editor, steps)
    got = editship.dialog(editor, dataclasses.replace(s, name="", groups=("^FIGHTER_BODY_A",)),
                          "Name 1", editor.snapshot.data)
    assert seen["head"] == "Name seed" and seen["on"] == (True, True, True)
    assert "name" in seen["note"] and "parts" in seen["note"]
    assert seen["bad"]
    assert seen["name"] == "Name ABC" and seen["title"].endswith("Edit ship: Name ABC")
    assert got is not None and got.seed == 0xABC

    def plain(win):
        seen["plain"] = (win.parts["seed_head"].cget("text"),
                         win.parts["seed"].instate(["disabled"]),
                         win.parts["new_seed"].instate(["disabled"]))
        win.parts["cancel"].invoke()
    _drive(editor, plain)
    editship.dialog(editor, s, "Swift", editor.snapshot.data)
    assert seen["plain"] == ("Seed", False, False)


def test_the_title_follows_the_name_it_will_show(editor, monkeypatch):
    """No name of its own: the title follows the seed's name, as the name line does; a name
    typed is the title."""
    import dataclasses
    monkeypatch.setattr(shipeditor, "seed_name", lambda ship, seed, data: (
        f"Name {seed:X}" if seed is not None else ""))
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        seen["open"] = (win.title(), win.heading.cget("text"))
        win.parts["paste"].insert(0, "seed 0xDEF")

        def after():
            seen["pasted"] = (win.title(), win.heading.cget("text"))
            win.parts["name_box"].insert(0, "Zed")
            seen["typed"] = (win.title(), win.heading.cget("text"))
            win.parts["name_box"].delete(0, "end")
            seen["cleared"] = win.heading.cget("text")
            win.parts["cancel"].invoke()
        editor.after(editship.TYPED_PAUSE + 300, after)
    _drive(editor, steps)
    editship.dialog(editor, dataclasses.replace(s, name=""), "Name 1", None)
    assert seen["open"][1] == "Edit ship: Name 1"
    assert seen["pasted"][1] == "Edit ship: Name DEF" and seen["pasted"][0].endswith(
        "Edit ship: Name DEF")
    assert seen["typed"][1] == "Edit ship: Zed" and seen["typed"][0].endswith("Edit ship: Zed")
    assert seen["cleared"] == "Edit ship: Name DEF"


# --- Edit ship is the first item on the menu --------------------------------------------------

def test_edit_ship_is_the_first_entry_of_every_ship_menu_and_the_bar(window, monkeypatch):
    from .test_ui_same_actions import _shown
    page = _page(window)
    assert _text(page.menu_entries(3)[0][0]) == ENTRY                 # a ship's card
    assert page.menu_entries(2)[0][0] == f"{ENTRY}: {shipeditor.CORVETTE}"    # a corvette's
    assert page.card_buttons[0].cget("text") == ENTRY                 # the bar, as the menu
    assets = window.show("assets")
    assets.refresh()
    fighter = _row(assets, lambda c: c.place.slot == 1 and c.asset.kind == "ship"
                   and c.asset.index == 3)
    assert _entries(assets.row_menu(fighter, ""))[0] == (ENTRY, "normal")
    shown = _shown(monkeypatch)
    place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.open_inventory(place, "base", "ship", 3)
    window.update()
    fire(window.pages["inventories"].asset_body, "<Button-3>")
    assert shown[-1][0] == (ENTRY, "normal")                         # the Inventories card



# --- name and class: Edit ship renames the ship and sets its class, so the right-click menu no
# longer has those two options ---------------------------------------------------------------

def test_a_ship_s_menu_has_no_rename_or_set_class_a_corvette_s_keeps_them(window):
    page = _page(window)
    ship_texts = [_text(label) for label, _c, _on in page.menu_entries(3)]
    corvette = [_text(label) for label, _c, _on in page.menu_entries(2)]
    assert "Rename..." not in ship_texts and "Set class..." not in ship_texts
    assert ENTRY in ship_texts
    assert "Rename..." in corvette and "Set class..." in corvette
    bar = [b.cget("text") for b in page.card_buttons]
    assert "Rename..." not in bar and "Set class..." not in bar
    assets = window.show("assets")
    assets.refresh()
    fighter = _row(assets, lambda c: c.place.slot == 1 and c.asset.kind == "ship"
                   and c.asset.index == 3)
    texts = [label.split(": ")[0] for label, _s in _entries(assets.row_menu(fighter, ""))]
    assert "Rename..." not in texts and "Set class..." not in texts


def test_several_ships_still_get_set_the_class_of_the_n_selected(window):
    """Set the class of several selected ships stays as it is."""
    assets = window.show("assets")
    assets.refresh()
    ships = [c for c in assets.rows.values() if c.place.slot == 1 and c.asset.kind == "ship"][:2]
    menu = assets.menu
    menu.delete(0, "end")
    assets._many_menu(menu, ships)
    labels = [label for label, _s in _entries(menu)]
    assert any(label.startswith("Set the class of the 2 selected...") for label in labels)


def test_the_window_holds_a_name_typed_and_a_class_chosen(editor):
    page = _page(editor)
    data = editor.snapshot.data
    s = shipeditor.read(page.root, "base", 0, data)
    seen = {}

    def steps(win):
        win.parts["name_box"].delete(0, "end")
        win.parts["name_box"].insert(0, "Heron")
        seen["shown"] = win.parts["name"].cget("text")
        box = win.parts["class"]
        box.current(2)                              # A class
        fire(box, "<<ComboboxSelected>>")
        var, _warn, first = win.parts["stats"]["SHIP_DAMAGE"]
        seen["rolled"] = first
        seen["ranges"] = [str(w.cget("text")) for w in _warn.master.winfo_children()
                          if w.winfo_class() == "TLabel" and "class" in str(w.cget("text"))]
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert seen["shown"] == "Heron" and "A class: 50 to 75" in seen["ranges"]
    rolled = shipeditor.as_chosen(s, shipeditor.Wanted(s.seed, s.legacy, cls="A"), data)
    assert seen["rolled"] == editship._shown(rolled.stats[0].value)
    assert got is not None and got.name == "Heron" and got.cls == "A" and got.stats == {}


def test_a_name_too_long_keeps_the_window_open_saying_why(editor):
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        win.parts["name_box"].delete(0, "end")
        win.parts["name_box"].insert(0, "x" * 40)
        win.parts["change"].invoke()
        seen["open"] = bool(win.winfo_exists())
        seen["said"] = win.parts["status"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    assert editship.dialog(editor, s, "Swift", None) is None
    assert seen["open"] and "at most 31" in seen["said"]


def test_class_is_greyed_with_why_without_the_game_data_s_stats(editor):
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    seen = {}

    def steps(win):
        seen["off"] = win.parts["class"].instate(["disabled"])
        seen["why"] = win.parts["class_note"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", None)
    assert seen["off"] and seen["why"].startswith("Not here:")


def test_a_name_of_its_own_that_rename_would_refuse_never_blocks_the_other_edits(editor):
    """Change checked the name with Rename's rules even untouched, so a ship
    named by another editor (longer than Rename allows) could have nothing else changed."""
    import dataclasses
    page = _page(editor)
    data = editor.snapshot.data
    s = dataclasses.replace(shipeditor.read(page.root, "base", 0, data), name="x" * 40)
    seen = {}

    def steps(win):
        box = win.parts["class"]
        box.current(2)                              # A class
        fire(box, "<<ComboboxSelected>>")
        win.parts["change"].invoke()
        seen["said"] = win.parts["status"].cget("text") if win.winfo_exists() else ""
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert got is not None and got.cls == "A", seen



def test_a_stat_typed_below_its_seed_s_roll_has_no_note_in_the_window(editor):
    """No note; it is written as the roll (the game raises it when it spawns the ship)."""
    page = _page(editor)
    data = editor.snapshot.data
    s = shipeditor.read(page.root, "base", 0, data)
    floor = shipeditor.floors(s, shipeditor.Wanted(s.seed, s.legacy), data)
    seen = {}

    def steps(win):
        var, warn, _f = win.parts["stats"]["SHIP_DAMAGE"]
        var.set(str(round(floor["SHIP_DAMAGE"] - 2, 1)))
        seen["low"] = warn.cget("text")
        var.set("89")
        seen["fine"] = warn.cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", data)
    assert seen["low"] == "" and seen["fine"] == ""


def test_a_colour_is_chosen_from_the_keyboard_and_enter_changes(editor, monkeypatch):
    """The colours took the mouse only, and Enter did nothing."""
    red = (1.0, 0.0, 0.0, 1.0)
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship, w, data: [
        ("Paint 1", "Paint", "Primary", w.colours.get(("Paint", "Primary"),
                                                      (0.5, 0.5, 0.5, 1.0)))])
    monkeypatch.setattr(editship, "ask_colour", lambda parent, rgba, title: red)
    page = _page(editor)
    s = shipeditor.read(page.root, "base", 0)
    data = editor.snapshot.data
    seen = {}

    def steps(win):
        (_w, _p, _a, swatch), = win.parts["swatch_list"]
        seen["takes_keys"] = str(swatch.cget("takefocus")) == "1"
        seen["space"] = fire(swatch, "<space>")
        fire(win, "<Return>")                               # Enter: Change
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert got is not None and got.colours == {("Paint", "Primary"): red}
    assert seen == {"takes_keys": True, "space": "break"}
