"""A ship offers the same actions wherever it appears (where an action makes no sense on a
page, it is greyed), each one that cannot be done greyed with why, never left out; a list with
buttons gets a menu of them (only where it makes sense); a double-click opens the item's
inventory, one meaning everywhere. Made-up saves in temp folders; no real
dialog opens."""
from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from types import SimpleNamespace

from nms_save_vault.core import testing

from nms_savecraft.gui import actions, itemactions
from nms_savecraft.gui.widgets import entry_state

from .test_gui import app, editable, fire, world  # noqa: F401 - the fixtures
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture

#: The entries that go to another page: each place has the ones it is not.
NAV = {"Jump to asset page", "Show on the Ship slots page"}


def _shown(monkeypatch) -> list:
    """Every menu popped up from now on: its entries, (label, state as the user sees it)."""
    shown: list = []

    def popup(menu, *_a):
        shown.append([(menu.entrycget(i, "label"), entry_state(menu, i))
                      for i in range(menu.index("end") + 1) if menu.type(i) == "command"])
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    return shown


#: What a page's row menu offers that is the page's, not the asset's: Import from a file... is
#: in every Assets row's menu, as Show only and Sort by are, and in the
#: menus of the pages that show one save.
PAGE_ENTRIES = {"Import from a file..."}


def _entries(menu) -> list[tuple[str, str]]:
    return [(menu.entrycget(i, "label"), entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"
            and _text(menu.entrycget(i, "label")) not in PAGE_ENTRIES]


def _text(label: str) -> str:
    """What an entry does, without why it is greyed."""
    return label.split(": ")[0]


def _buttons(frame) -> list:
    return [w for w in frame.winfo_children() if w.winfo_class() == "TButton"]


def _row(page, test) -> str:
    return next(i for i, c in page.rows.items() if test(c))


def _command(groups, text):
    return next(a.command for g in groups for a in g if a.text == text and not a.why)


def _fighter(c) -> bool:
    """The Hatchery Run save's unnamed fighter in slot 4 (index 3), not in use."""
    return c.place.slot == 1 and c.asset.kind == "ship" and c.asset.index == 3


# --- the same set everywhere, greyed with why ----------------------------------------------

def test_the_ship_in_use_lists_every_action_greyed_with_why_on_its_row_and_card(window):
    """The ship in use showed no Move, Park or Make-current entry, and nothing said
    why. Each is there, greyed, saying why; the card has the same buttons in the same order."""
    page = window.show("assets")
    page.refresh()
    iid = _row(page, lambda c: c.asset.name == "Golden Vector")
    entries = dict(_entries(page.row_menu(iid, "")))
    assert entries["Move to another save...: the ship in use stays"] == "disabled"
    assert entries["Park in storage: the ship in use stays"] == "disabled"
    assert entries["Make it my current ship: it is the one in use"] == "disabled"
    assert entries["Copy design only: corvettes only"] == "disabled"
    assert entries["Paste...: only into an empty slot"] == "disabled"
    assert entries["Move to slot...: on the Ship slots page"] == "disabled"
    for text in ("Show on the Ship slots page", "Copy to clipboard", "Edit ship...",
                 "Copy to another save...", "Take the look of another ship..."):
        assert entries[text] == "normal", text
    window.update()
    card = _buttons(page.detail)
    assert [b.cget("text") for b in card] == [_text(label) for label in entries]
    assert [("disabled" if b.instate(["disabled"]) else "normal") for b in card] == list(
        entries.values())
    move = next(b for b in card if b.cget("text") == "Move to another save...")
    assert itemactions.tip_of(move) == "the ship in use stays"      # the card says why too


def test_a_ship_offers_the_same_actions_in_the_same_order_on_every_page(window, monkeypatch):
    """The same ship got different actions on Assets, Ship slots and the Inventories
    asset card. One set, one order, the same words; each place adds the way to the pages it is
    not."""
    shown = _shown(monkeypatch)
    assets = window.show("assets")
    assets.refresh()
    on_assets = _entries(assets.row_menu(_row(assets, _fighter), ""))
    slots = _page(window)
    on_slots = [(label, "normal" if on else "disabled")
                for label, _c, on in slots.menu_entries(3) if _text(label) not in PAGE_ENTRIES]
    place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    for index in (0, 3):                # the card made again for another ship: its own menu
        window.open_inventory(place, "base", "ship", index)
        inv = window.pages["inventories"]
        window.update()
    fire(inv.asset_body, "<Button-3>")
    on_inventories = shown[-1]
    assert ("Make it my current ship", "normal") in on_inventories    # ship 3's, not ship 0's
    rest = [[_text(label) for label, _s in entries if _text(label) not in NAV]
            for entries in (on_assets, on_slots, on_inventories)]
    assert rest[0] == rest[1] == rest[2]
    assert "Copy to clipboard" in rest[0] and "Make it my current ship" in rest[0]
    texts = [{_text(label) for label, _s in e} for e in (on_assets, on_slots, on_inventories)]
    assert NAV & texts[0] == {"Show on the Ship slots page"}
    assert NAV & texts[1] == {"Jump to asset page"}
    assert NAV & texts[2] == NAV
    # what the ship itself can do is greyed alike, with the same why
    for text in ("Move to another save...", "Park in storage", "Make it my current ship",
                 "Copy design only", "Paste...", "Paste design only...", "Put it back",
                 "Remove design...", "Edit ship..."):
        same = {next((label, s) for label, s in e if _text(label) == text)
                for e in (on_assets, on_slots, on_inventories)}
        assert len(same) == 1, (text, same)


def test_the_ship_slots_card_menu_holds_every_bar_button_in_the_bar_s_words(window):
    """The card menu lacked Copy to another save... and Copy to the live slot, and said
    "Copy" for "Copy to clipboard". Every bar button is in it, in its words, greyed as it is."""
    page = _page(window)
    page.select(0)
    page.copy_selected()                        # a ship on the clipboard: Paste... can go on
    for slot in (0, 2, 7):                      # a ship, an unlinked corvette, an empty slot
        entries = {_text(label): on for label, _c, on in page.menu_entries(slot)}
        for key in ("copy", "copy_design", "copy_other", "copy_live", "paste", "paste_design"):
            text = page.buttons[key].cget("text")
            assert entries[text] == page.buttons[key].instate(["!disabled"]), (slot, text)
    labels = [label for label, _c, _on in page.menu_entries(7)]
    assert "Paste..." in labels and "Copy to clipboard: the slot is empty" in labels
    assert "Copy" not in labels and "Paste the full ship here" not in labels


def test_an_older_version_greys_the_ship_s_own_actions_with_why(window, monkeypatch):
    page = _page(window)
    monkeypatch.setattr(page, "live", lambda: False)
    entries = {label: on for label, _c, on in page.menu_entries(3)}
    assert entries["Edit ship...: an older version"] is False      # a ship's name
    assert entries["Jump to asset page: an older version"] is False
    assert entries["Paste...: an older version"] is False
    assert entries["Copy to clipboard"] is True and entries["Copy to the live slot"] is True


def test_several_selected_say_why_they_cannot_be_copied_or_moved(app):
    """"Copy the N selected..." was left out without a word when one could not be
    copied; the moves said "N selected: not all of them can move" instead of themselves. Now
    greyed when any one cannot, the reason naming which one and why, in its
    own card's words."""
    page = app.pages["assets"]
    page.refresh()
    ship = next(iter(page.rows.values()))
    location = replace(ship, asset=replace(ship.asset, kind="location", model="Base",
                                           current=None))
    menu = page.menu
    menu.delete(0, "end")
    page._many_menu(menu, [ship, location])
    entries = dict(_entries(menu))
    assert entries["Copy the 2 selected to another save...: 'Swift': "
                   + itemactions.BASE_PORT] == "disabled"
    assert entries["Move the 2 selected to another save...: 'Swift': the ship in use stays"] \
        == "disabled"
    assert entries["Park the 2 selected in storage: 'Swift': the ship in use stays"] \
        == "disabled"
    assert entries["Export the 2 selected to files...: 'Swift': a saved location does not go "
                   "to a file"] == "disabled"


def test_a_slot_s_duplicate_is_greyed_with_why_when_no_slot_is_free(editable, monkeypatch):
    """With no free slot Duplicate was left out while Move/Copy were greyed."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    page.container = replace(c, valid=[(s.x, s.y) for s in c.slots if s.item])
    stuff = next(s for s in page.container.slots if s.item and s.kind != "Technology")
    shown = _shown(monkeypatch)
    from nms_savecraft.gui import pages_inventory
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=stuff.x * step + 5, y=stuff.y * step + 5, x_root=0, y_root=0))
    entries = dict(shown[-1])
    assert entries["Duplicate: no free slot in this inventory"] == "disabled"
    # a stack is parked in the vault's storage too
    assert entries["Park in storage"] == "normal"
    assert entries["Move to another save..."] == "normal"


def test_the_inventory_of_the_ship_in_use_greys_make_it_current(app):
    """Never hidden: greyed, as the Assets card greys it."""
    page = app.show("inventories")
    stack = next(s for s in app.snapshot.found.stacks if s.owner == "ship")
    app.open_inventory(stack.place, "base", "ship", 0)
    app.update()
    assert page.owner_btn.winfo_manager() == "pack"
    assert page.owner_btn.cget("text") == "Make it my current ship"
    assert page.owner_btn.instate(["disabled"])


# --- the way between the pages ------------------------------------------------------------

def test_show_on_the_ship_slots_page_shows_the_ship_s_slot(window):
    assets = window.show("assets")
    keel = next(c for c in window.snapshot.index.copies if c.asset.name == "Keel")
    _command(assets.actions_of(keel), "Show on the Ship slots page")()
    page = window.pages["shipslots"]
    assert window.current == "shipslots"
    assert page.chosen() == keel.place and page.live() and page.selected == 1


def test_jump_to_asset_page_from_a_ship_slots_card(window):
    page = _page(window)
    _command(page.menu_groups(3), "Jump to asset page")()
    assets = window.pages["assets"]
    assert window.current == "assets"
    (iid,) = assets.tree.selection()
    assert _fighter(assets.rows[iid])


def test_copy_to_clipboard_on_the_assets_page_holds_the_ship_for_a_paste(window):
    assets = window.show("assets")
    vector = next(c for c in window.snapshot.index.copies if c.asset.name == "Golden Vector")
    _command(assets.actions_of(vector), "Copy to clipboard")()
    clip = window.clipboard.clip
    assert clip.kind == "ship" and clip.source == "Hatchery Run, live" and clip.base_version
    keel = next(c for c in window.snapshot.index.copies if c.asset.name == "Keel")
    _command(assets.actions_of(keel), "Copy design only")()
    assert window.clipboard.clip.kind == "corvette-design"
    page = _page(window, slot=2)
    page.select(1)
    assert page.buttons["paste_design"].instate(["!disabled"])


# --- the side panel's designs -------------------------------------------------------------

def test_a_side_panel_design_has_a_menu_of_its_buttons_and_del_removes_it(window, monkeypatch):
    """Right-click on a design did nothing, and so did Del."""
    shown = _shown(monkeypatch)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    page = _page(window)
    d = page.slots.orphans[0]
    fire(page.rows[d.at], "<Button-3>")
    assert page.design == d.at
    keys = ("use", "remove", "copy_side", "put_back")
    assert [label.split(": ")[0] for label, _s in shown[-1]] == [
        page.buttons[k].cget("text") for k in keys]
    assert [s for _l, s in shown[-1]] == [
        "normal" if page.buttons[k].instate(["!disabled"]) else "disabled" for k in keys]
    with testing.game_closed():
        assert page.key_delete(SimpleNamespace(widget=page)) == "break"
    assert asked and len(window.held) == 1            # asked first, as Remove... does
    page = _page(window)
    page.select(0)                                  # a ship card: Del does nothing
    with testing.game_closed():
        assert page.key_delete(SimpleNamespace(widget=page)) is None
    assert len(window.held) == 1


# --- a menu where a list has buttons ------------------------------------------------------

def test_the_list_of_inventories_has_a_menu_of_its_row_buttons(app, monkeypatch):
    shown = _shown(monkeypatch)
    page = app.show("inventories")
    app.update()
    tree = page.containers
    ship = next(i for i in tree.get_children() if page.inventories[int(i)].owner == "ship")
    monkeypatch.setattr(tree, "identify_row", lambda y: ship)
    fire(tree, "<Button-3>")
    assert tree.selection() == (ship,) and page.container.owner == "ship"
    buttons = page.tool_buttons + [page.owner_btn]
    assert [_text(label) for label, _s in shown[-1]] == [b.cget("text") for b in buttons]
    assert [s for _l, s in shown[-1]] == [
        "disabled" if b.instate(["disabled"]) else "normal" for b in buttons]
    assert ("Make it my current ship: it is the one in use", "disabled") in shown[-1]
    monkeypatch.setattr(tree, "identify_row", lambda y: "")
    before = len(shown)
    fire(tree, "<Button-3>")                        # past the rows: no menu
    assert len(shown) == before


# --- a double-click opens the item's inventory --------------------------------------------

def test_a_double_click_on_a_ship_card_opens_the_ship_editor(window, monkeypatch):
    """A double-click on Ship slots opens the ship editor (it opened the ship's inventory
    before)."""
    from nms_savecraft.gui import editship
    opened = []
    monkeypatch.setattr(editship, "dialog", lambda app, ship, name, data: opened.append(
        ship.slot))
    page = _page(window)
    with testing.game_closed():
        fire(page.cards[3], "<Double-1>")
    assert opened == [3] and window.current == "shipslots"
    with testing.game_closed():
        fire(page.cards[7], "<Double-1>")           # an empty slot: nothing
    assert opened == [3] and window.current == "shipslots"


def test_a_ship_s_card_scrolls_in_a_window_of_the_default_height(window):
    """With every action listed (the same everywhere, greyed where it cannot be done) a ship's
    card has some twenty buttons: it asked for 873 px, the window for more than its 900, and the
    last buttons were cut off. The card scrolls; the window asks no more than it did."""
    page = window.show("assets")
    page.refresh()
    iid = _row(page, lambda c: c.asset.name == "Golden Vector")
    page.tree.selection_set(iid)
    window.update()
    assert page.side.winfo_reqheight() < 600
    window.deiconify()
    window.geometry("1200x700")
    window.update()
    try:
        last = _buttons(page.detail)[-1]
        view = page.detail_view
        assert not view.fits()
        view.canvas.yview_moveto(1.0)
        window.update()
        bottom = last.winfo_rooty() + last.winfo_height()
        assert bottom <= view.canvas.winfo_rooty() + view.canvas.winfo_height() + 1
    finally:
        window.withdraw()
