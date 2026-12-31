"""Find where to do something ('units' offers Change save-file units): each control publishes
its name, some synonyms, a one-line description and where it is, and can flash. The window's search
box offers what its words match as they are typed; choosing one shows its page and flashes the
control. Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft.gui import finder

from .test_gui import app, world  # noqa: F401 - the fixtures


def _names(query):
    return [s.name for s in finder.matches(query)]


def test_units_offers_the_currencies():
    assert _names("units")[0] == "Currencies..."
    assert _names("save-file units")[0] == "Currencies..."


@pytest.mark.parametrize("query,first", [
    ("backup", "Make full backup now"),
    ("restore", "Get it back into the save now"),
    ("delete ship", "Delete ship..."),
    ("glyphs", "Go to a planet..."),
    ("rename container", "Rename container..."),
    ("copy container names", "Copy container names..."),
    ("hatch", "Make ready to hatch"),
    ("apply", "Apply All Changes"),
    ("supercharge all", "Supercharge all slots"),
    ("revert supercharged", "Revert supercharged"),
])
def test_words_find_what_to_do(query, first):
    assert first in _names(query)[:3], _names(query)


def test_every_spot_says_what_it_does_and_where():
    for spot in finder.SPOTS:
        assert spot.name and spot.what and len(spot.what) <= 80, spot
        assert spot.page in finder.PAGE_NAMES, spot
        assert spot.where


def test_nothing_matches_nonsense():
    assert finder.matches("xyzzy plugh") == []
    assert finder.matches("") == []


def test_every_published_control_is_found_on_its_page(app):
    """Each spot finds its control as the page builds it: a renamed button fails here, not in
    the user's hands."""
    missing = []
    for spot in finder.SPOTS:
        if spot.page:
            app.show(spot.page, record=False)
            app.update_idletasks()
        if finder.locate(app, spot) is None:
            missing.append((spot.page, spot.name))
    assert missing == []


def test_choosing_one_shows_its_page_and_flashes_the_control(app):
    app.deiconify()
    try:
        app.update()
        spot = next(s for s in finder.SPOTS if s.name == "Make full backup now")
        shown = finder.go(app, spot)
        app.update()
        assert app.current == "settings"
        assert shown is not None and shown.cget("text") == "Make full backup now"
        assert "Make full backup now" in app.status_text.get()
        frames = finder.flash(app, shown, times=1, ms=10)
        assert len(frames) == 4 and all(f.winfo_exists() for f in frames)
    finally:
        app.withdraw()


def test_a_menu_action_says_what_to_right_click(app):
    spot = next(s for s in finder.SPOTS if s.name == "Export to a file...")
    finder.go(app, spot)
    assert app.current == "assets"
    assert "right-click an asset" in app.status_text.get()


def test_the_search_box_offers_them_as_they_are_typed(app):
    app.deiconify()
    try:
        app.update()
        box = app.search
        box.delete(0, "end")
        box.insert(0, "units")
        app.offer._typed()
        app.update()
        assert app.offer.shown and app.offer.shown[0].name == "Currencies..."
        assert app.offer.is_open and app.offer.win.winfo_exists()
        app.offer._into()
        app.offer._pick()
        app.update()
        assert app.current == "saves" and not app.offer.is_open
    finally:
        app.withdraw()


# --- regression tests -----------------------------------------------------------------------


@pytest.mark.parametrize("query", ["ctrl z", "ctrl-z", "Ctrl+Z", "how do I undo"])
def test_questions_and_ctrl_keys_are_understood(query):
    assert "Undo" in _names(query)[:3], _names(query)


def test_a_question_finds_what_it_asks():
    assert _names("how do I change units")[0] == "Currencies..."


def test_the_pages_themselves_are_offered(app):
    assert _names("credits")[0] == "Credits"
    app.deiconify()
    try:
        app.update()
        spot = next(s for s in finder.SPOTS if s.name == "Changelog")
        shown = finder.go(app, spot)
        assert app.current == "changelog" and shown is app.nav_buttons["changelog"]
    finally:
        app.withdraw()


def test_cargo_opens_the_general_inventory(app):
    """Players call the exosuit's general inventory cargo: 'cargo' lands on it, whatever
    inventory was shown before."""
    spot = finder.matches("cargo")[0]
    app.show("inventories", record=False)
    page = app.page("inventories")
    app.update()
    assert page.inventories
    last = len(page.inventories) - 1
    page.containers.selection_set(str(last))
    page._on_container()
    assert (page.container.owner, page.container.field) != ("exosuit", "Inventory")
    finder.go(app, spot)
    app.update()
    assert app.current == "inventories"
    assert (page.container.owner, page.container.field) == ("exosuit", "Inventory")
    assert page.containers.selection() == (str(page.inventories.index(page.container)),)


def test_undo_says_it_takes_back_a_change_not_applied_yet():
    undo = next(s for s in finder.SPOTS if s.name == "Undo")
    assert "not applied" in undo.what


def test_a_renamed_control_is_found_by_its_other_words(app):
    app.show("assets", record=False)
    page = app.page("assets")
    page.collapse_btn.configure(text="Expand all")
    spot = next(s for s in finder.SPOTS if s.name == "Collapse all")
    assert finder.locate(app, spot) is page.collapse_btn


def test_the_status_says_how_to_reach_one_inside_a_window(app):
    spot = next(s for s in finder.SPOTS if s.name == "Collect all Quicksilver")
    finder.go(app, spot)
    assert "Currencies... opens" in app.status_text.get()


def test_a_control_below_the_view_is_scrolled_into_it(app):
    app.deiconify()
    try:
        app.geometry("1100x480")
        app.update()
        spot = next(s for s in finder.SPOTS if s.name == "Check now")
        shown = finder.go(app, spot)
        app.update()
        view = app.page("settings").scroller.canvas
        top, bottom = view.winfo_rooty(), view.winfo_rooty() + view.winfo_height()
        assert shown is not None
        assert top <= shown.winfo_rooty() and shown.winfo_rooty() + shown.winfo_height() <= bottom
    finally:
        app.withdraw()


def _open(app, text="units"):
    box = app.search
    box.delete(0, "end")
    box.insert(0, text)
    app.offer._typed()
    app.update()
    assert app.offer.is_open


def test_a_click_elsewhere_closes_the_list(app):
    app.deiconify()
    try:
        _open(app)
        app.offer._clicked(SimpleNamespace(widget=app.page("assets").tree))
        assert not app.offer.is_open
        _open(app)
        app.offer._clicked(SimpleNamespace(widget=app.offer.box))
        assert app.offer.is_open
    finally:
        app.offer.close()
        app.withdraw()


def test_focus_gone_from_box_and_list_closes_it(app, monkeypatch):
    app.deiconify()
    try:
        _open(app)
        monkeypatch.setattr(app, "focus_get", lambda: app.offer.box)
        app.offer._maybe_close()
        assert app.offer.is_open                    # into the list: stays
        monkeypatch.setattr(app, "focus_get", lambda: None)
        app.offer._maybe_close()                    # another window, Alt+Tab
        assert not app.offer.is_open
    finally:
        app.offer.close()
        app.withdraw()


def test_back_from_the_list_keeps_the_words_typed(app):
    app.deiconify()
    try:
        _open(app)
        app.search.select_range(0, "end")           # as the window's FocusIn does
        app.offer._keep_text = True
        app.offer._focused()
        assert not app.search.selection_present()
        assert app.search.get() == "units"
    finally:
        app.offer.close()
        app.withdraw()


def test_the_list_says_how_to_choose(app):
    app.deiconify()
    try:
        _open(app)
        words = [w.cget("text") for w in app.offer.win.winfo_children()
                 if isinstance(w, finder.tk.Label)]
        assert words == [finder.Offer.HOW]
    finally:
        app.offer.close()
        app.withdraw()


def test_the_list_is_made_once_and_shown_again(app):
    app.deiconify()
    try:
        _open(app)
        win = app.offer.win
        app.offer.close()
        _open(app, "backup")
        assert app.offer.win is win
    finally:
        app.offer.close()
        app.withdraw()


@pytest.mark.parametrize("box,size,area,spot", [
    ((100, 50, 300, 20), (500, 200), (0, 0, 1920, 1040), (0, 70)),        # right edges meet
    ((-1500, 50, 300, 20), (500, 200), (-1920, 0, 0, 1040), (-1700, 70)),  # left monitor
    ((1700, 50, 200, 20), (100, 200), (0, 0, 1920, 1040), (1700, 70)),     # narrower: at its left
    ((1850, 50, 60, 20), (400, 200), (0, 0, 1920, 1040), (1510, 70)),      # kept on screen
    ((100, 950, 300, 20), (500, 200), (0, 0, 1920, 1040), (0, 750)),       # above, near bottom
])
def test_the_list_goes_under_the_box_and_on_screen(box, size, area, spot):
    assert finder.drop_spot(*box, *size, area) == spot


def test_nothing_matching_says_so_and_the_list_stays(app):
    """With no match the list closed, as if the box did nothing."""
    app.deiconify()
    try:
        _open(app, "xyzzy plugh")
        box = app.offer.box
        assert box.get(0, "end") == (finder.Offer.NONE,) and app.offer.shown == []
        assert app.offer._into() is None                   # nothing to go into
        box.selection_set(0)
        app.offer._pick()                                  # nothing to go to: it stays
        assert app.offer.is_open
    finally:
        app.offer.close()
        app.withdraw()


def test_back_up_my_saves_is_in_settings_too(app, monkeypatch):
    """The zip used to be on the first-start welcome only."""
    from nms_savecraft.gui import backups
    made = []
    monkeypatch.setattr(backups, "zip_saves", lambda window, parent=None: made.append(window))
    assert finder.matches("zip")[0].name == "Back up my saves..."
    spot = next(s for s in finder.SPOTS if s.name == "Back up my saves...")
    app.show("settings", record=False)
    finder.locate(app, spot).invoke()
    assert made == [app]


def test_task_phrases_find_what_to_use():
    """GGF 2026-12-29: what users type as a task finds the control ("add units" found
    nothing while "units" found Currencies...)."""
    from nms_savecraft.gui import finder

    def first(q):
        return [s.name for s in finder.matches(q)]
    for q in ("add units", "add nanites", "get more units", "give me more nanites"):
        assert "Currencies..." in first(q), q
    assert "Currencies..." in first("add quicksilver")
    assert "Open all slots" in first("open slots ship")
    assert first("upgrade multi-tool")
    assert first("xyzzy") == []
    assert first("units")[0] == "Currencies..."          # the plain word as before


def test_a_filler_never_hides_a_name_and_a_stray_word_finds_nothing():
    """Review 2026-12-30: "max" or "edit" are names, never dropped; a word nothing has keeps
    the query from matching (no half matches); the new spots are found."""
    from nms_savecraft.gui import finder

    def first(q):
        return [s.name for s in finder.matches(q)]
    assert first("xyzzy ship") == []
    assert "Paste a seed" not in first("max out ship")
    assert first("part list")[0] == "Copy part list"
    assert first("protect my bases")[0] == "Protect my bases"
    assert "Protect my bases" in first("permissions")
