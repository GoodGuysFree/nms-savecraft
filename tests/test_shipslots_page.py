"""The Ship slots page (docs/ship-slots-design.md: a page for ship slot maintenance). Made-up saves
in temp folders, one shaped as a real save's slot; no real dialog opens (each choice and question is
answered here)."""
from __future__ import annotations

import sys
from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import shipslots, writer
from nms_savecraft.gui import actions

from .test_corvettes import CORVETTE, MINE, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, SHUTTLE, T1, T2, T_GONE


def egg_gifting():
    return save("Hatchery Run", [
        ship("Golden Vector", FIGHTER, 0x1), ship("", CORVETTE, T1),
        ship("The Hammer of the Deep", CORVETTE, T2), ship("", FIGHTER, 0xA5),
        ship("", SHUTTLE, 0xB5), ship("", FIGHTER, 0xF1)] + [empty_ship() for _ in range(6)], [
        base("HomePlanetBase", MINE),
        base("PlayerShipBase", MINE, 4, parts=48, ts=T1 + 1),
        base("PlayerShipBase", MINE, 5, parts=85, ts=T2),
        base("PlayerShipBase", MINE, 1, parts=11, ts=T_GONE)], primary=0)


def other():
    return save("Other", [ship("Home", FIGHTER, 0x70), ship("Keel", CORVETTE, T1)]
                + [empty_ship() for _ in range(10)],
                [base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 1, parts=6, ts=T1)])


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, egg_gifting(), name="Hatchery Run", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, other(), name="Other", saved_at=1_790_000_100)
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


def _page(window, slot=1):
    page = window.show("shipslots")
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()                  # as the user picks it: a new read keeps it
    return page


def _texts(widget):
    out = []
    for w in widget.winfo_children():
        try:
            out.append(str(w.cget("text")))
        except Exception:  # noqa: BLE001 - frames have no text
            pass
        out += _texts(w)
    return out


def test_the_page_is_in_the_menu_and_shows_every_slot_as_a_card(window):
    assert ("shipslots", "Ship slots") in [(k, label) for k, label, _c in window.page_defs]
    page = _page(window)
    assert len(page.cards) == 12
    assert page.version_box.get() == "Live (with your changes)"


def test_cards_say_each_problem_and_the_side_panel_lists_the_designs_no_ship_uses(window):
    page = _page(window)
    anvil = " ".join(_texts(page.cards[2]))
    assert "The Hammer of the Deep" in anvil and "Design not linked" in anvil
    assert "Its design (85 parts) is in the side panel" in anvil
    yookami = " ".join(_texts(page.cards[1]))
    assert "temporary layout (11 parts)" in yookami and "Its own design (48 parts)" in yookami
    assert "You fly this ship" in " ".join(_texts(page.cards[0]))
    assert len(page.rows) == 2 and len(page.fixes) == 2
    side = " ".join(_texts(page.side_list))
    assert "Made for slot 3: The Hammer of the Deep" in side
    assert "Linked to slot 6, a " in side          # its type as the game data names it


def test_a_slot_holding_another_ship_s_design_says_whose_it_is(window):
    """When the 36-part design is on the side panel, the slot-10 text says the design on the side
    panel is wrongly linked to it. Slots 5 and 6 (a shuttle, a fighter) hold the designs of slots 2
    and 3."""
    page = _page(window)
    shuttle = " ".join(_texts(page.cards[4]))
    assert ("The 48-part design in the side panel is linked to this slot by mistake: it "
            "belongs to slot 2") in shuttle
    fighter = " ".join(_texts(page.cards[5]))
    assert "it belongs to slot 3, The Hammer of the Deep" in fighter
    assert "a corvette put here gets it" not in shuttle + fighter


def test_a_card_s_lines_wrap_at_the_card_s_width(window):
    """The text used to fill only the left half of the box. The lines
    wrap at the card's own width, whatever the window's size."""
    page = _page(window)
    frame = page.cards[2]
    page.rewrap(frame, 700)
    assert {int(str(w.cget("wraplength"))) for w in page.line_labels[2]} == {700 - page.WRAP_PAD}
    page.rewrap(frame, 300)
    assert {int(str(w.cget("wraplength"))) for w in page.line_labels[2]} == {300 - page.WRAP_PAD}


def test_the_save_with_a_problem_gets_its_mark(window):
    page = _page(window)
    page.scan_now()
    labels = list(page.save_box.cget("values"))
    assert labels[0].endswith("(!)") and not labels[1].endswith("(!)")


def test_a_save_with_problems_only_in_its_backups_says_so(window):
    """Saves fixed today kept their (!) from older backups, though no issue showed: it says
    "(!) backups"."""
    from nms_save_vault.core import api
    page = _page(window)
    page.scan_now()
    second = page.saves[1]
    pid = api.playthrough_of(second.member)
    page._vids[pid] = {"an-older-version"}
    page.flags["an-older-version"] = True
    page._label_saves()
    labels = list(page.save_box.cget("values"))
    assert labels[0].endswith("  (!)")                  # its live save has the problem
    assert labels[1].endswith("  (!) backups")
    assert "(!) backups = only in its backups" in " ".join(_texts(page))


def test_put_it_back_holds_the_fix_and_the_page_shows_it(window):
    page = _page(window)
    with testing.game_closed():
        page.link(next(d.at for d in page.slots.orphans if d.parts == 85), 2)
    assert len(window.held) == 1
    page = _page(window)
    assert [d.parts for d in page.slots.cards[2].designs] == [85]
    assert "Design not linked" not in " ".join(_texts(page.cards[2]))


def test_dragging_a_side_design_onto_a_corvette_links_it(window):
    page = _page(window)
    at = next(d.at for d in page.slots.orphans if d.parts == 48)
    with testing.game_closed():
        page.drop(("design", at), 1)
    root = writer.root_now(window.held, page.chosen())
    s = shipslots.slots_of(root)
    assert [d.parts for d in s.cards[1].designs] == [48]
    assert [(d.parts, d.aside) for d in s.orphans if d.parts == 11] == [(11, True)]


def test_dragging_a_ship_moves_it_and_ctrl_copies_it(window):
    page = _page(window)
    with testing.game_closed():
        page.drop(("card", 0), 8)
    s = shipslots.slots_of(writer.root_now(window.held, page.chosen()))
    assert s.cards[8].asset.name == "Golden Vector" and s.cards[0].asset is None
    page = _page(window)
    with testing.game_closed():
        page.drop(("card", 8), 9, ctrl=True)
    s = shipslots.slots_of(writer.root_now(window.held, page.chosen()))
    assert s.cards[8].asset.name == s.cards[9].asset.name == "Golden Vector"


def test_alt_drag_copies_a_corvette_s_design_only(window, monkeypatch):
    """The Hammer's design linked first, then Alt+dragged onto ship 1: ship 1 keeps its record
    and takes the 85 parts; the question says its technology stays until the workshop."""
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    page = _page(window)
    with testing.game_closed():
        page.drop(("design", next(d.at for d in page.slots.orphans if d.parts == 85)), 2)
        page = _page(window)
        page.drop(("card", 2), 2, alt=True)           # onto itself: nothing
        assert len(window.held) == 1
        page.drop(("card", 2), 1, alt=True)
    s = shipslots.slots_of(writer.root_now(window.held, page.chosen()))
    assert [d.parts for d in s.cards[1].designs] == [85]
    assert [d.parts for d in s.cards[2].designs] == [85]
    assert "technology" in asked[-1]


def test_copy_says_what_the_clipboard_holds_and_paste_takes_it_into_another_save(window):
    page = _page(window)
    page.select(0)
    clip = page.copy_selected()
    assert clip.kind == "ship"
    assert window.clip_text.get().startswith("Clipboard: a regular ship: Golden Vector, from "
                                             "Hatchery Run, live")
    page2 = _page(window, slot=2)
    page2.select(5)
    assert page2.buttons["paste"].instate(["!disabled"])
    assert page2.buttons["paste_design"].instate(["disabled"])
    with testing.game_closed():
        page2.paste(5)
    s = shipslots.slots_of(writer.root_now(window.held, page2.chosen()))
    assert s.cards[5].asset.name == "Golden Vector"


def test_the_right_click_menu_offers_paste_and_paste_design_only(window):
    page = _page(window, slot=2)
    entries = {label: on for label, _cmd, on in page.menu_entries(5)}
    assert entries["Paste...: the clipboard is empty"] is False  # greyed, saying why
    # in the bar's words
    assert {label.split(": ")[0] for label in entries} >= {
        "Copy to clipboard", "Copy design only", "Paste design only...", "Put it back",
        "Move to slot...", "Remove design...", "Delete ship..."}
    src = _page(window, slot=2)
    src.select(1)
    src.copy_selected()                                         # Keel: a full corvette
    assert window.clip_text.get().startswith("Clipboard: a full corvette: ")
    entries = {label: on for label, _cmd, on in src.menu_entries(5)}
    assert entries["Paste..."] is True
    window.clipboard.clear()
    assert window.clip_text.get() == "Clipboard: empty"


def test_clear_is_greyed_while_the_clipboard_is_empty(window):
    """With nothing in the clipboard, the Clear button is greyed."""
    assert window.clip_clear.instate(["disabled"])
    src = _page(window, slot=2)
    src.select(1)
    src.copy_selected()
    assert window.clip_clear.instate(["!disabled"])
    window.clip_clear.invoke()
    assert window.clip_text.get() == "Clipboard: empty"
    assert window.clip_clear.instate(["disabled"])


def test_an_unlinked_corvette_is_not_copied_whole(window, monkeypatch):
    told = []
    monkeypatch.setattr(messagebox, "showinfo", lambda _t, text, **k: told.append(text))
    page = _page(window)
    page.select(2)
    assert page.buttons["copy"].instate(["disabled"])
    assert page.copy_selected() is None and "not linked" in told[0]


def test_a_drag_carries_the_ship_s_picture_and_boxes_the_slot_it_would_land_in(window):
    """Dragging drags the picture, as on inventories. The picture
    (or the name, while it is not drawn) follows the mouse; let go, it is gone."""
    from types import SimpleNamespace
    page = _page(window)
    page.pictures[("card", 0)] = __import__("tkinter").PhotoImage(width=20, height=10)
    at = page.cards[0]
    x, y = at.winfo_rootx() + 5, at.winfo_rooty() + 5
    page._press(SimpleNamespace(x_root=x, y_root=y), ("card", 0))
    assert page._ghost is None                                   # a click is not a drag yet
    page._motion(SimpleNamespace(x_root=x + 40, y_root=y + 40))
    ghost = page._ghost
    assert ghost is not None and ghost.winfo_exists()
    label = ghost.winfo_children()[0]
    assert str(label.cget("image")) == str(page.pictures[("card", 0)])
    page._release(SimpleNamespace(x_root=x + 40, y_root=y + 40, state=0))
    assert page._ghost is None and not ghost.winfo_exists()


def test_a_dragged_design_or_an_undrawn_ship_shows_its_words(window):
    from types import SimpleNamespace
    page = _page(window)
    page.pictures.clear()
    page._press(SimpleNamespace(x_root=10, y_root=10), ("card", 2))
    page._motion(SimpleNamespace(x_root=60, y_root=60))
    label = page._ghost.winfo_children()[0]
    assert label.cget("text") == "The Hammer of the Deep"
    page._release(SimpleNamespace(x_root=60, y_root=60, state=0))
    at = page.slots.orphans[0].at
    page._press(SimpleNamespace(x_root=10, y_root=10), ("design", at))
    page._motion(SimpleNamespace(x_root=60, y_root=60))
    assert "-part design" in page._ghost.winfo_children()[0].cget("text")
    page._release(SimpleNamespace(x_root=60, y_root=60, state=0))


def test_a_design_dropped_on_an_empty_slot_makes_a_new_corvette(window, monkeypatch):
    """docs/ship-slots-design.md section 8: the game data's corvette template."""
    from nms_savecraft import shipslots as ss
    from .test_shipslots_new import template
    page = _page(window)
    monkeypatch.setattr(page, "corvette_template", lambda: template())
    at = next(d.at for d in page.slots.orphans if d.parts == 85)
    with testing.game_closed():
        page.drop(("design", at), 9)
    s = ss.slots_of(writer.root_now(window.held, page.chosen()))
    assert s.cards[9].corvette and [d.parts for d in s.cards[9].designs] == [85]
    assert "drop a ship or a design here" in " ".join(_texts(page.cards[10]))


def test_use_for_slot_offers_corvettes_and_empty_slots(window, monkeypatch):
    from .test_shipslots_new import template
    page = _page(window)
    monkeypatch.setattr(page, "corvette_template", lambda: template())
    asked = []

    def choose(_p, _a, question, names, **_k):
        asked.append(names)
        return next(i for i, n in enumerate(names) if n.startswith("Slot 8"))
    monkeypatch.setattr(actions, "choose", choose)
    page.select(None, next(d.at for d in page.slots.orphans if d.parts == 48))
    with testing.game_closed():
        page.use_for_slot()
    assert any(n.startswith("Slot 2") for n in asked[0])
    assert "Slot 8 (empty: a new corvette)" in asked[0]
    s = shipslots.slots_of(writer.root_now(window.held, page.chosen()))
    assert s.cards[7].corvette


def test_a_drop_on_slots_10_to_12_lands_there_not_on_slot_1(window, monkeypatch):
    """A card's widget path "!frame" is a prefix of "!frame10": a drop on slot 10
    landed on slot 1."""
    page = _page(window)
    for slot in (9, 10, 11, 0):
        inner = page.cards[slot].winfo_children()[0]
        monkeypatch.setattr(page, "winfo_containing", lambda x, y, w=inner: w)
        assert page._slot_at(0, 0) == slot


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="Tk on Windows' state bits: 0x0008 is Num Lock there, Command on a "
                           'Mac')
def test_num_lock_is_not_alt(window):
    """Tk on Windows sets 0x0008 for Num Lock; only 0x20000 is Alt. A plain drag with
    Num Lock on moves the ship."""
    from types import SimpleNamespace
    page = _page(window)
    seen = []
    page.drop = lambda what, slot, ctrl=False, alt=False: seen.append((ctrl, alt))
    page._slot_at = lambda x, y: 9
    page._drag = {"what": ("card", 0), "x": 0, "y": 0, "moved": True}
    page._release(SimpleNamespace(x_root=50, y_root=50, state=0x0008))
    page._drag = {"what": ("card", 0), "x": 0, "y": 0, "moved": True}
    page._release(SimpleNamespace(x_root=50, y_root=50, state=0x20000))
    assert seen == [(False, False), (False, True)]


def test_a_save_version_that_could_not_be_read_is_checked_again(window, monkeypatch):
    page = _page(window)
    page.flags.clear()

    def broken(what, vault):
        raise OSError("not now")
    monkeypatch.setattr(page, "_check", broken)
    page.scan_now()
    assert page.flags == {} and page._jobs()


def test_a_side_panel_design_is_drawn_as_big_as_a_card_s_ship(window, monkeypatch):
    """The corvette on the side panel was too small; it is drawn as big as the ships on the
    cards. Same height; as wide as the panel lets it."""
    from nms_savecraft import pictures
    from nms_savecraft.gui import pages_shipslots as ps
    from nms_savecraft.gui.widgets import px
    boxes = []
    monkeypatch.setattr(pictures, "fitted_png",
                        lambda png, w, h: boxes.append((w, h)) or png)
    page = _page(window)
    design = page.slots.orphans[0]
    room = page.rows[design.at].winfo_children()[0]
    page._picture = lambda what, item, *_: pictures.compose.png_bytes(bytes(4 * 4), 2, 2)
    page._show("design", design, room)
    pad = px(page, 4)
    assert boxes[0][1] == px(page, ps.PICTURE_HEIGHT) - 2 * pad
    assert boxes[0][0] >= px(page, ps.SIDE_WIDTH) - 2 * px(page, 20)
    assert page.side_note.cget("text").startswith("2 designs no ship uses.")


def _tiny_png(*_a):
    from nms_savecraft.pictures import compose
    return compose.png_bytes(bytes([200, 50, 50, 255]) * 64, 8, 8)


def _drawn(page, window):
    from .test_gui import pump
    pump(window, lambda: page._job is None or not page.winfo_exists(), seconds=20)


def test_coming_back_to_the_page_does_not_redraw_it(window):
    """Switching to Settings and back to Ship slots caused a long clear and redraw of all
    images. Nothing changed: the same cards stay."""
    page = _page(window)
    cards = dict(page.cards)
    window.show("settings")
    window.show("shipslots")
    assert page.cards == cards and all(c.winfo_exists() for c in cards.values())


def test_a_refill_shows_the_pictures_already_drawn_at_once(window, monkeypatch):
    """A change held redraws the cards: a picture drawn before comes back with the card, not
    one at a time after it (the display cleared and redrew, more of a blink)."""
    page = _page(window)
    monkeypatch.setattr(page, "_picture", lambda what, item, *_: _tiny_png())
    page._card_sigs.clear()                         # every card made again
    page.read()
    _drawn(page, window)
    page._card_sigs.clear()                         # and again: its picture drawn before
    page.read()
    room = page.cards[0].winfo_children()[1].winfo_children()[0]
    assert str(room.cget("image"))                  # before any event is handled


def test_the_chosen_card_is_boxed_in_the_accent_colour(window):
    """The chosen card is boxed, as 'selected' is marked on other pages."""
    page = _page(window)
    page.select(2)
    from nms_savecraft.gui.widgets import px
    ring = page.rings[2]
    assert str(ring.cget("highlightbackground")) == window.p["accent"]
    assert int(ring.cget("highlightthickness")) >= px(page, 3)       # as Inventories' box
    assert str(page.rings[1].cget("highlightbackground")) == window.p["border"]
    design = page.slots.orphans[0].at
    page.select(None, design)
    assert str(page.side_rings[design].cget("highlightbackground")) == window.p["accent"]
    assert str(page.rings[2].cget("highlightbackground")) == window.p["border"]


def test_a_greyed_menu_entry_is_plainly_grey_in_both_looks(window):
    """Greyed menu entries were drawn with a shadow, hard to tell apart in the dark look. Every
    menu's greyed entries have their own colour, never Windows' embossed shadow."""
    import tkinter as tk
    menu = tk.Menu(window, tearoff=False)
    assert str(menu.cget("disabledforeground")) == window.p["menu_disabled"]


def test_a_change_held_remakes_only_the_cards_it_changes(window):
    """After a ship was dragged from slot 9 to 11, the entire set flickered. Only the two cards the
    move changed are made again; the others, and the choice, stay."""
    page = _page(window)
    before = dict(page.cards)
    page.select(4)
    with testing.game_closed():
        page.drop(("card", 0), 8)
    page.read()                                     # as on_held does in a shown window
    changed = {n for n, f in page.cards.items() if f is not before[n]}
    assert changed == {0, 8}
    assert page.selected == 4
    assert str(page.rings[4].cget("highlightbackground")) == window.p["accent"]


def test_pictures_are_drawn_away_from_the_window_and_kept_on_disk(window, monkeypatch):
    """The app was slow to load when it started on the Ship slots page.
    The window shows its cards at once; each picture is rendered and fitted in a thread, and
    kept on disk, so a new page (the next start) reads it back without fitting it again."""
    import threading

    from nms_savecraft import pictures
    page = _page(window)
    threads = []
    monkeypatch.setattr(page, "_picture", lambda what, item, *_: threads.append(
        threading.current_thread() is threading.main_thread()) or _tiny_png())
    page._card_sigs.clear()
    page._by_sig.clear()
    page.read()
    _drawn(page, window)
    assert threads and not any(threads)             # never on the window's thread
    folder = page._picture_dir()
    assert folder.is_dir() and list(folder.glob("*.png"))
    fitted = []
    monkeypatch.setattr(pictures, "fitted_png", lambda png, w, h: fitted.append(1) or png)
    page._card_sigs.clear()
    page._by_sig.clear()                            # as a new start: memory empty
    page.read()
    _drawn(page, window)
    assert fitted == []                             # read back from the disk


def test_a_ship_unchanged_since_the_last_start_is_not_drawn_again(window, monkeypatch):
    """On open, loading the ship images took 6-7 seconds: the disk kept the
    fitted pictures by the picture rendered, so each was rendered again first (a corvette up to
    a second). They are kept by what the card shows: the same card is read back, not drawn."""
    page = _page(window)
    drawn = []
    monkeypatch.setattr(page, "_picture", lambda what, item, *_: drawn.append(what) or _tiny_png())
    page._card_sigs.clear()
    page._by_sig.clear()
    page.read()
    _drawn(page, window)
    assert drawn
    drawn.clear()
    page._card_sigs.clear()
    page._by_sig.clear()                            # as a new start: memory empty
    page.read()
    _drawn(page, window)
    assert drawn == []                              # read back from the disk, not rendered


def test_the_check_keeps_each_answer_as_it_comes(window, monkeypatch):
    """Closing Savecraft in the middle of the first check keeps what it found."""
    from nms_savecraft import slotflags
    page = _page(window)
    import queue
    page.flags.clear()
    page._found = queue.Queue()                     # the check's own, half way through
    page._found.put(("a" * 64, False))
    page._scanning = True
    page._collect()
    assert slotflags.load(window.cache_dir).get("a" * 64) is False


def test_the_saves_are_checked_away_from_the_window(window, monkeypatch):
    """On open, loading the ship images took 6-7 seconds: starting on this
    page froze the window 4 s while every save's Vault versions were listed (the vault opened
    once per save) and every save file was read for its sha256, on the window's thread. Both
    happen in the background check now."""
    import threading

    from nms_savecraft import history, slotflags
    page = _page(window)
    on_window: list[str] = []
    real_all, real_sha = history.versions_by_playthrough, slotflags.sha_of

    def all_versions(*a, **k):
        if threading.current_thread() is threading.main_thread():
            on_window.append("versions")
        return real_all(*a, **k)

    def sha(data):
        if threading.current_thread() is threading.main_thread():
            on_window.append("sha")
        return real_sha(data)
    monkeypatch.setattr(history, "versions_by_playthrough", all_versions)
    monkeypatch.setattr(slotflags, "sha_of", sha)
    assert pump(window, lambda: not page._scanning)    # a check the page began is done first
    page._shas.clear()
    page.flags.clear()
    page.on_snapshot(window.snapshot)
    page._label_saves()
    page._scan()                            # as when the page is in view (the window is hidden)
    assert page._scanning
    assert pump(window, lambda: not page._scanning)
    assert on_window == []
    labels = list(page.save_box.cget("values"))
    assert labels[0].endswith("(!)")                  # the marks come once the check is done


def test_every_save_s_versions_come_from_one_read_of_the_vault(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import history
    member = lambda pid, vid, ts: SimpleNamespace(  # noqa: E731
        valid=True, pid=pid, vid=vid, meta_ts=ts, play_time=1, name=pid, data="d",
        size_decompressed=0, base_version=4234)
    opened = []
    entries = [SimpleNamespace(id="e1", origin=None, members=[member("A", "a1", 1), member("B", "b1", 2)]),
               SimpleNamespace(id="e2", origin=None, members=[member("A", "a2", 3)])]
    monkeypatch.setattr(api, "open_vault",
                        lambda root=None, **k: opened.append(1) or SimpleNamespace(entries=lambda: entries))
    found = history.versions_by_playthrough(vault_root=tmp_path)
    assert len(opened) == 1
    assert [v.vid for v in found["A"]] == ["a2", "a1"] and [v.vid for v in found["B"]] == ["b1"]
    assert [v.vid for v in history.versions("A", vault_root=tmp_path)] == ["a2", "a1"]


def test_the_check_waits_while_pictures_are_drawn_or_a_save_is_read(window, monkeypatch):
    """The app was slow: about 8-9 seconds between ships showing on the Ship slots page (after the
    cache was cleared, the corvette check read every Vault version): reading a whole save holds
    Python's lock for a second at a time, so the check steps aside while the page draws pictures or
    reads a save."""
    import time as clock
    page = _page(window)
    assert pump(window, lambda: not page._scanning)    # a check the page began is done first
    page.flags.clear()
    page._shas.clear()
    page.hold_check(0.6)                        # as while a picture is drawn
    began = clock.monotonic()
    checked = []
    monkeypatch.setattr(page, "_check", lambda what, vault: checked.append(clock.monotonic()) or False)
    page._scan()
    assert pump(window, lambda: not page._scanning, seconds=10)
    assert checked and checked[0] - began >= 0.5


def test_drawing_and_reading_hold_the_check(window, monkeypatch):
    import time as clock
    page = _page(window)
    page._busy_until = 0.0
    page.read()
    assert page._busy_until > clock.monotonic()             # a read holds it
    held = []
    monkeypatch.setattr(page, "_picture", lambda what, item, *_: held.append(
        page._busy_until > clock.monotonic()) or _tiny_png())
    page._card_sigs.clear()
    page._by_sig.clear()
    folder = page._picture_dir()
    for f in folder.glob("*.png") if folder else ():
        f.unlink()
    page.read()
    _drawn(page, window)
    assert held and all(held)                               # each picture drawn holds it


def test_the_side_panel_s_buttons_fit_its_width(window):
    """The third of the side
    panel's buttons, Copy to clipboard, was cut off: three in one row are wider than the
    panel. Every row of buttons fits the panel now."""
    page = _page(window)
    window.update_idletasks()
    room = int(page.side.cget("width"))
    rows: dict[int, int] = {}
    for key in ("use", "remove", "copy_side"):
        b = page.buttons[key]
        info = b.grid_info()
        assert info, f"{key} is laid out in rows"
        rows[int(info["row"])] = rows.get(int(info["row"]), 0) + b.winfo_reqwidth() + 6
    assert all(width <= room for width in rows.values()), (rows, room)


def test_the_design_buttons_show_only_while_the_side_panel_lists_designs(window):
    """Three buttons on the side panel never seemed to become active: they act on a design no ship
    uses; with none listed they are not shown."""
    page = _page(window)                            # Hatchery Run: designs no ship uses
    assert page.slots.orphans
    assert page.side_bar.winfo_manager() == "pack"
    other = _page(window, slot=2)                   # Other: every design belongs to a corvette
    assert not other.slots.orphans
    assert other.side_bar.winfo_manager() == ""


def test_ctrl_c_copies_what_is_selected_and_ctrl_v_pastes_it(window):
    """Ctrl+C copies what is selected, and Ctrl+V pastes it."""
    from types import SimpleNamespace
    page = _page(window, slot=2)
    window.clipboard.clear()
    page.select(0)                                  # Home, a fighter
    page.key_copy(SimpleNamespace(widget=page))
    assert window.clipboard.clip is not None and window.clipboard.clip.kind == "ship"
    page.select(5)                                  # an empty slot
    with testing.game_closed():
        page.key_paste(SimpleNamespace(widget=page))
    assert len(window.held) == 1 and "into slot 6" in window.held.changes[-1].what


def test_ctrl_c_and_ctrl_v_in_another_window_are_left_to_it(window):
    """The keys are bound app-wide, so one pressed in a dialog or the Raw view
    (a list there) pasted into the page's chosen slot."""
    import tkinter as tk
    from types import SimpleNamespace
    page = _page(window, slot=2)
    window.clipboard.clear()
    page.select(0)
    dialog = tk.Toplevel(window)
    inside = tk.Listbox(dialog)
    try:
        for widget in (inside, dialog):
            assert page.key_copy(SimpleNamespace(widget=widget)) is None
        assert window.clipboard.clip is None
        page.key_copy(SimpleNamespace(widget=page))
        page.select(5)                                  # an empty slot
        with testing.game_closed():
            for widget in (inside, dialog):
                assert page.key_paste(SimpleNamespace(widget=widget)) is None
        assert len(window.held) == 0
    finally:
        dialog.destroy()


def test_ctrl_c_in_a_text_box_is_left_to_the_box(window):
    from tkinter import ttk
    from types import SimpleNamespace
    page = _page(window, slot=2)
    window.clipboard.clear()
    page.select(0)
    entry = ttk.Entry(page)
    page.key_copy(SimpleNamespace(widget=entry))
    assert window.clipboard.clip is None
    entry.destroy()


def test_a_ship_is_deleted_from_its_card_s_menu(window, monkeypatch):
    """A ship or a corvette is deleted from the Ship slots page's right-click menu: asked every
    time, then held as one change; greyed on an empty slot."""
    from nms_savecraft.gui import actions
    page = _page(window)
    entries = {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(8)}
    assert entries["Delete ship..."] is False                   # an empty slot
    entries = {label: cmd for label, cmd, on in page.menu_entries(3) if on}
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        entries["Delete ship..."]()
    assert asked and asked[0].startswith("Delete the ship")
    assert len(window.held) == 1 and window.held.changes[0].what.startswith("delete the ship")
