"""Ship slots: a button for every entry of a card's right-click menu, greyed and enabled with it.
One set of buttons whatever is chosen,
in the menu's order and words, laid out in as many rows as the bar needs, none cut off.
Made-up saves (tests/test_shipslots_page.py)."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft.gui import itemactions

from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture


#: A corvette's own entries its card menu has and the bar has not: the editor that set a ship's
#: name and class is not for a corvette, so it keeps Rename... and Set class... (they
#: left the bar with the ship's menu).
#: Remove foreign parts... (another game's station parts, P97): a rare repair, on the menu only.
CORVETTE_MENU_ONLY = frozenset({"Rename...", "Set class...", "Remove foreign parts...",
                                "Copy part list"})


def _text(label: str) -> str:
    return label.split(": ")[0]


def _bar(page) -> list[tuple[str, bool]]:
    """The card buttons in order: (words, on)."""
    return [(b.cget("text"), b.instate(["!disabled"])) for b in page.card_buttons]


def test_every_menu_entry_has_a_button_in_its_words_and_state(window):
    page = _page(window)
    page.select(0)
    page.copy_selected()                        # Paste... may go on
    with testing.game_closed():
        for slot in (0, 2, 3, 7):               # ships, an unlinked corvette, an empty slot
            entries = [(_text(label), on) for label, _c, on in page.menu_entries(slot)]
            shown = dict(_bar(page))
            for text, on in entries:
                if text in CORVETTE_MENU_ONLY and slot == 2:
                    continue
                assert text in shown, (slot, text)
                assert shown[text] == on, (slot, text)


def test_the_buttons_are_the_same_set_whatever_is_chosen(window):
    page = _page(window)
    with testing.game_closed():
        page.select(0)
        ship = [t for t, _on in _bar(page)]
        page.select(7)                          # an empty slot
        empty = [t for t, _on in _bar(page)]
        page.select(None)
        none = [t for t, _on in _bar(page)]
    assert ship == empty == none
    assert len(ship) == len(set(ship)) and len(ship) >= 15
    for text in ("Edit ship...", "Jump to asset page", "Show every copy", "Open its inventory",
                 "Move to another save...", "Delete ship...", "Copy to clipboard", "Paste..."):
        assert text in ship, text
    # a ship's name and class are set in Edit ship...
    assert "Rename..." not in ship and "Set class..." not in ship


def test_on_an_empty_slot_the_ship_s_own_buttons_are_greyed_saying_why(window):
    page = _page(window)
    with testing.game_closed():
        page.select(7)
        b = next(b for b in page.card_buttons if b.cget("text") == "Edit ship...")
        assert b.instate(["disabled"]) and b.tip_text
        page.select(None)
        b = next(b for b in page.card_buttons if b.cget("text") == "Edit ship...")
        assert b.instate(["disabled"]) and b.tip_text


def test_a_button_does_what_its_menu_entry_does(window):
    page = _page(window)
    with testing.game_closed():
        page.select(0)
        b = next(b for b in page.card_buttons if b.cget("text") == "Jump to asset page")
        assert b.instate(["!disabled"])
        b.invoke()
        window.update()
    assert window.current == "assets"


def test_the_bar_s_old_buttons_are_among_them(window):
    page = _page(window)
    for key, text in (("copy", "Copy to clipboard"), ("paste", "Paste..."),
                      ("paste_design", "Paste design only...")):
        assert page.buttons[key] in page.card_buttons and page.buttons[key].cget("text") == text


def test_read_only_greys_every_button_that_changes_a_save(window):
    page = _page(window)
    page.select(0)
    window._running = True
    try:
        page.on_read_only()
        shown = dict(_bar(page))
        assert shown["Edit ship..."] is False and shown["Delete ship..."] is False
        assert shown["Show every copy"] is True                 # it only reads
    finally:
        window._running = False


def test_every_button_fits_the_bar_and_the_bar_never_widens_the_window(window):
    page = _page(window)
    page.select(0)
    window.geometry("1000x800")
    window.update_idletasks()
    page.flow.lay_out(page.flow.winfo_width() if page.flow.winfo_width() > 1 else 1000)
    width = page.flow.laid_width
    for b in page.card_buttons:
        info = b.place_info()
        assert int(info["x"]) + b.winfo_reqwidth() <= width, b.cget("text")
    assert page.flow.winfo_reqwidth() <= 2                      # asks no width of its own
    rows = {int(b.place_info()["y"]) for b in page.card_buttons}
    assert len(rows) >= 2                                       # 1000 px: more than one row
    assert int(page.flow.cget("height")) >= max(rows) + page.card_buttons[0].winfo_reqheight()


def test_itemactions_key_matches_a_label_that_changes_its_words():
    key = itemactions.action_key
    assert key("Copy to the expedition") == key("Copy to the main game")
    assert key("Make it my current ship") == key("Make it my current multi-tool")
    for other in ("Copy to clipboard", "Copy to another save...", "Copy to the live slot"):
        assert key(other) != key("Copy to the expedition") and key(other) == other
