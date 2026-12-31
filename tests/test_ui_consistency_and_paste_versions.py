"""A range of changes, and the whole UI's consistency, each tested first. Made-up
saves only; no real dialog opens."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft.gui import theme, widgets

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_shipslots_page import _page as _slots_page
from .test_shipslots_page import window  # noqa: F401 - the fixture


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.withdraw()
    yield r
    r.destroy()


def _lit(tree) -> str:
    style = str(tree.cget("style")) or "Treeview"
    return str(ttk.Style(tree).lookup(f"{style}.Heading", "background", ["active"]))


def _sorts(tree) -> bool:
    return bool(str(tree.heading(tree["columns"][0], "command")))


@pytest.mark.parametrize("look", ["dark", "light"])
@pytest.mark.parametrize("style", [None, "Icon.Treeview", "Unlock.Treeview"])
def test_a_heading_lights_up_under_the_mouse_only_where_a_click_sorts(root, look, style):
    """A column heading does not light up under the cursor where a click does not sort: it
    held for the Changes lists only; History,
    the Before window, Every copy, Add item, the Thin window and Raw view still lit up."""
    p = theme.apply(root, look)
    _frame, plain = widgets.scrolled_tree(root, [("a", "A", 100)], style=style)
    assert _lit(plain) == p["heading_bg"]
    _frame, sorted_ = widgets.scrolled_tree(root, [("a", "A", 100)], style=style)
    widgets.make_sortable(sorted_)
    assert _lit(sorted_) == p["hover_bg"]
    base = style or "Treeview"
    for option in ("rowheight", "background", "hoverbackground"):   # the rest is its own look
        assert ttk.Style(root).lookup(str(sorted_.cget("style")), option) == \
            ttk.Style(root).lookup(base, option)


def test_on_every_page_a_heading_lights_up_exactly_when_it_sorts(app):
    seen = 0
    for key in [k for k, _label, _cls in app.page_defs]:
        page = app.show(key)
        app.update_idletasks()
        todo = [page]
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if w.winfo_class() == "Treeview" and w["columns"]:
                seen += 1
                lit = _lit(w) == app.p["hover_bg"]
                assert lit == _sorts(w), (key, str(w))
    assert seen >= 8


# --- what the clipboard holds is pasted only from a game version Savecraft
# changes saves of (7.00 to 7.14 since 2026-11-23), as an asset taken out of a save or a vault version is

@pytest.fixture
def data714(tmp_path):
    from .test_gamedata import build_root
    return build_root(tmp_path / "nmsdata", builds=(("300", "7.14", [4234]),))


def test_a_clip_says_whether_it_may_be_pasted(data714):
    from nms_savecraft import clipboard

    from .test_clipboard import source
    old = clipboard.copy_ship(source(), 0, 4100, "Old, live")
    why = clipboard.readiness(old, data714)
    assert why and "7.00 and newer" in why
    for base in (4230, 4234):
        assert clipboard.readiness(clipboard.copy_ship(source(), 0, base, "S"), data714) is None
    assert "cannot tell" in clipboard.readiness(clipboard.copy_design(source(), 1, "S"), data714)
    assert clipboard.readiness(clipboard.copy_design(source(), 1, "S", base_version=4234),
                               data714) is None


def _old_shown(page, monkeypatch):
    """The page shows a save (or version) of an older game than Savecraft changes."""
    monkeypatch.setattr(page, "_version_number", lambda: 4100)


@pytest.fixture
def slots(window, monkeypatch):
    """The Ship slots page on 'Other' (slot 0 a fighter, slot 5 empty), its messages kept."""
    from nms_savecraft.gui import actions
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda _t, text, **k: told.append(text))
    page = _slots_page(window, slot=2)
    window.clipboard.clear()
    return window, page, told


def test_a_paste_from_an_older_game_is_fitted_where_it_goes(slots, monkeypatch):
    """A clip of an older game used to be refused on every path; since the fields are compared
    on the spot, a ship of any version goes onto the clipboard and is fitted to the save's shape where it is
    pasted, after a question when that changes it (here nothing does)."""
    from nms_save_vault.core import testing
    window, page, told = slots
    _old_shown(page, monkeypatch)
    page.select(0)
    with testing.game_closed():
        clip = page.copy_selected()                 # Ctrl+C / Copy to clipboard
        assert clip is not None and clip.base_version == 4100
        page.select(5)                              # an empty slot
        page.paste(5)                               # Paste / Ctrl+V
    assert len(window.held) == 1 and told == []


def test_a_paste_from_the_game_savecraft_changes_still_goes_in(slots):
    from nms_save_vault.core import testing
    window, page, told = slots
    page.select(0)
    with testing.game_closed():
        page.copy_selected()
        page.select(5)
        page.paste(5)
    assert len(window.held) == 1 and not told


def test_a_save_newer_than_the_game_data_is_taken_and_an_old_one_says_why(data714, tmp_path):
    """On patch day a 7.15 save was told to be loaded and saved in the game first,
    which cannot help; a newer save is now taken (test_newer_saves.py).
    A 7.09 vault version was "not of game 7.14", though 7.10 to 7.13 ones are
    taken."""
    from nms_save_vault.core import api, testing

    from nms_savecraft import writer

    from .test_gui import save
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("New"), name="New", saved_at=1_790_000_001,
                             base_version=4235)
    member = api.scan_save_dir(live).slots[1].newest
    assert writer.source_readiness(member, data714) is None
    assert writer.version_readiness(4235, data714) is None
    old = writer.version_readiness(4221, data714)     # 6.45.1: 7.00 onward
    assert "older than 7.00" in old and "7.00 and newer" in old and "not of game" not in old


def _quiet(monkeypatch, told):
    from nms_savecraft.gui import messagebox
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "askokcancel", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: told.append(a[1]))


def test_a_ship_slots_change_made_from_a_change_taken_back_is_not_held(window, monkeypatch):
    """A rename held, the game saves that save (the rename is in no
    save now), then a Ctrl+drag copy of the renamed ship was held all the same."""
    from nms_save_vault.core import testing

    from nms_savecraft import edits
    from nms_savecraft.gui import actions

    from .test_shipslots_page import egg_gifting
    told: list = []
    _quiet(monkeypatch, told)
    page = _slots_page(window)
    place = page.chosen()
    golden = page.slots.cards[0].asset
    with testing.game_closed():
        assert actions.run_edit(window, place, lambda root: edits.rename(root, golden, "Ghost"))
    page.read()
    played = egg_gifting()
    played["BaseContext"]["PlayerStateData"]["ShipOwnership"][3]["Name"] = "Played since"
    testing.write_steam_save(place.folder, 1, played, member=1, name="Hatchery Run",
                             saved_at=1_790_000_900)
    with testing.game_closed():
        page.drop(("card", 0), 6, ctrl=True)          # Ctrl+drag slot 1 onto empty slot 7
    assert not window.held


def test_put_it_back_on_a_card_kept_links_its_own_design_after_a_removal(window, monkeypatch):
    """A card kept as it was (it shows the same) kept its Put it back bound to its
    design's old place; after another design was removed the places shift, and it linked the
    design of another corvette."""
    from nms_save_vault.core import testing

    from nms_savecraft import shipslots, writer
    told: list = []
    _quiet(monkeypatch, told)
    page = _slots_page(window)
    own = page._own_elsewhere(2)                     # The Hammer of the Deep's own design
    assert (own.at, own.parts) == (2, 85)
    with testing.game_closed():
        page.select(None, 1)                         # the 48-part design in the side panel
        page.remove_design()                         # Remove... (asked: yes)
    page.read()
    (button,) = page._fixes_of[2]
    with testing.game_closed():
        button.invoke()                              # Put it back on the Hammer's card
    s = shipslots.slots_of(writer.root_now(window.held, page.chosen()))
    assert [d.parts for d in s.cards[2].designs] == [85]


def test_the_design_chosen_in_the_side_panel_follows_it_when_the_places_shift(window, monkeypatch):
    """The side panel's choice was kept by place, so a removal before it moved the
    ring (and Remove...) to the next design."""
    from nms_save_vault.core import testing

    from nms_savecraft import shipslots
    from nms_savecraft.gui import actions
    told: list = []
    _quiet(monkeypatch, told)
    page = _slots_page(window)
    big = next(d for d in page.slots.orphans if d.parts == 85)
    page.select(None, big.at)
    with testing.game_closed():
        assert actions.run_edit(window, page.chosen(), lambda root: shipslots.remove(root, 1))
    page.read()
    chosen = next((d for d in page.slots.orphans if d.at == page.design), None)
    assert chosen is not None and chosen.parts == 85


def _place(app, slot):
    return next(s.place for s in app.snapshot.live.saves if s.place.slot == slot)


def test_a_new_read_never_makes_the_saves_page_selection_the_save_picked(app):
    """On a new read the Saves page selects its rows again, and that picked the save
    selected there over the one picked since on another page (a change then went to it)."""
    from .test_gui import pump
    first, second = _place(app, 1), _place(app, 2)
    saves = app.show("saves")
    iid = next(i for i, row in saves.rows.items() if row.place == first)
    saves.tree.selection_set([iid])                  # the user looks at First there
    app.update()
    assert app.picked_save() == first
    inv = app.show("inventories")                    # then picks Second on Inventories
    label = next(k for k, s in inv.places.items() if s.place == second)
    inv.save.set(label)
    inv.box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert app.picked_save() == second
    before = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not before and not app._loading)
    for _ in range(5):
        app.update()
    assert app.picked_save() == second
    # back on Saves, a click on First (still selected there) picks it again
    saves = app.show("saves")
    iid = next(i for i, row in saves.rows.items() if row.place == first)
    assert saves.tree.selection() == (iid,)
    saves._clicked(None)
    assert app.picked_save() == first


def test_fill_never_lowers_a_stack_above_its_limit():
    """A stack above the limit its slot keeps (600 of 500) was 'fillable', and Fill or
    Fill everything wrote 500: 100 gone."""
    from nms_save_vault.core import testing

    from nms_savecraft import inventory_edits as ie
    from nms_savecraft.edits import EditError

    from .test_inventory_edits import inv, save, slot, where
    raw = save()
    raw["BaseContext"]["PlayerStateData"]["Inventory"] = inv(slot("OXYGEN", 600, 500, 0, 0),
                                                             slot("FUEL1", 20, 500, 1, 0))
    root = testing.obfuscated(raw)
    over, under = ie.inventory(root, where("Inventory")).slots
    assert not ie.fillable(over) and ie.fillable(under)
    with pytest.raises(EditError, match="full already"):
        ie.fill(root, ie.SlotRef(where("Inventory"), over.number, over.item, over.x, over.y))
    edit = ie.fill_all(root, where("Inventory"))
    assert len(edit.changes) == 1                       # FUEL1 only


def test_the_outfit_kept_aside_keeps_its_name():
    """Wearing ^OUTFIT1 'Best', Ctrl+click Wear it now and Outfit 1 put what was worn
    into the empty Outfit 2 with no name."""
    from nms_save_vault.core import api

    from nms_savecraft import outfits

    from .test_outfits import a_save, applied, parts_of, psd_of
    target = a_save(wears=(), preset="^OUTFIT1", stored=(("X",),) + ((),) * 5,
                    names=["Best", "", "", "", "", ""])
    source = a_save(wears=("NEW_HEAD",))
    worn = outfits.outfits_of(source)[0]
    kind, free = outfits.to_keep(target, besides=0)
    assert (kind, free) == ("empty", 1)
    edit = outfits.copy_outfit(target, worn, "Source", slot=0, wear=True, keep=free)
    after = psd_of(applied(target, edit))
    assert parts_of(api.items(after, "Outfits")[1]) == ["X"]
    assert api.items(after, "OutfitNames")[1] == "Best"


def test_a_place_found_on_another_planet_of_its_system_says_so():
    """An address is the portal address (core portal_address: the planet in its top 4
    bits, 52-55), so a saved location found on another planet of its system was "to another
    system"."""
    from nms_save_vault.core import api

    from nms_savecraft import history

    def at(address, key):
        return api.Asset("base", "location", 0, ("TeleportEndpoints", 0), key, "Home", "Base",
                         None, False, 0, f"0x{address:016X}", {})
    system = 0x0_123_45_67_89A_BCD                              # planet 0
    old = at(system, "k1")
    for address, said in ((system | (2 << 52), "to another planet of its system"),
                          (system, "within its system"),
                          (system ^ (1 << 40), "to another system")):     # another system
        assert history.what(history.Change("moved", at(address, "k2"), old)) == said


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the updater script and its console flags are Windows'")
def test_the_updater_runs_without_a_console_window(monkeypatch, tmp_path):
    """NMS Save Vault fixed this (a small console window popped up doing ping to
    127.0.0.1); Savecraft's copy still started the script with no console
    at all (DETACHED_PROCESS), so its ping and xcopy each opened a window."""
    from nms_savecraft import updates
    seen = {}

    class FakePopen:
        def __init__(self, args, **kw):
            seen.update(kw, args=args)

    monkeypatch.setattr(updates.subprocess, "Popen", FakePopen)
    script = tmp_path / "update.cmd"
    staged = updates.StagedUpdate(version="9.9.9", script=script, app_dir=tmp_path,
                                  install_dir=tmp_path, log=tmp_path / "update.log")
    updates.launch(staged)
    no_window, detached = 0x08000000, 0x00000008
    assert seen["creationflags"] & no_window
    assert not seen["creationflags"] & detached     # it would make CREATE_NO_WINDOW ignored
    assert seen["args"][-1] == str(script)


class _Answer:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.mark.parametrize("body", [b"[]", b'{"tag_name": "v9.0.0", "assets": [null]}',
                                  b'{"tag_name": 9}',
                                  b'{"tag_name": "v9.0.0", "assets": [{"name": "a.zip", '
                                  b'"browser_download_url": "https://github.com/x/a.zip", '
                                  b'"size": "big"}]}'])
def test_an_odd_answer_from_github_is_a_failed_check(monkeypatch, body):
    """An answer of another shape escaped as another error, which the window's worker
    did not catch: it said "Savecraft is up to date" and checked no more that day."""
    import urllib.request

    from nms_savecraft import updates
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _Answer(body))
    # the answer's shape is what is tested: the Windows kit (a.zip) is this computer's, so a
    # Mac or Linux, which pick their own kit, read its odd size too
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    with pytest.raises(updates.UpdateCheckError):
        updates.check("0.0.1")


def test_any_failure_of_the_check_is_said_as_one_never_as_up_to_date(monkeypatch):
    import threading

    from nms_savecraft import updates
    from nms_savecraft.gui import updating

    def boom(*a, **k):
        raise RuntimeError("something else")
    monkeypatch.setattr(updates, "check", boom)
    seen, later = [], []
    monkeypatch.setattr(updating, "done", lambda app, outcome, quiet: seen.append(outcome))

    class App:
        def after(self, _ms, fn, *args):
            later.append((fn, args))
    updating.check(App(), quiet=True)
    # by the clock, not by a count of turns: under load (four workers on a Mac) the check's
    # thread took longer than 200 short waits, and the test failed with nothing wrong
    import time
    deadline = time.monotonic() + 30
    while not seen and time.monotonic() < deadline:
        if later:
            fn, args = later.pop(0)
            fn(*args)
        else:
            threading.Event().wait(0.01)
    assert seen and isinstance(seen[0], Exception)


def test_a_picture_drawn_while_another_save_is_read_is_of_the_save_it_was_for(window,
                                                                             monkeypatch):
    """The picture thread read the page's root when it drew, not when the task was
    made, so a picture drawn as the user picked another save was of that save, and was kept on
    disk under the first one's name: every later start showed it."""
    import threading

    from nms_savecraft import pictures
    from nms_savecraft.gui import pages_shipslots as ps

    from .test_gui import pump
    monkeypatch.setattr(pictures, "corvette_picture",
                        lambda data, objects: b"PNG-design-%d-parts" % len(objects))
    monkeypatch.setattr(pictures, "of_asset", lambda data, a, look: b"PNG-ship")
    monkeypatch.setattr(pictures, "fitted_png", lambda png, w, h: png)
    page = _slots_page(window)
    assert pump(window, lambda: page._job is None)
    folder = page._picture_dir()
    d = page.slots.orphans[0]
    assert (d.at, d.parts) == (1, 48)
    name = page._kept_name(("design", page._objects_sig(d.at)), page._box("design", None))
    (folder / name).unlink(missing_ok=True)
    page._by_sig = {k: v for k, v in page._by_sig.items() if k[0][0] != "design"}
    entered, go = threading.Event(), threading.Event()

    def kept(folder_, name_):
        if not entered.is_set():
            entered.set()
            go.wait(20)                              # the thread is in this design's task
        return None
    monkeypatch.setattr(ps, "_read_kept", kept)
    page._side_shown = None
    page.fill()
    assert entered.wait(10)
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 2))
    page._picked()                                   # the user picks the other save meanwhile
    go.set()
    for t in threading.enumerate():
        if t.name == "ship-slots-pictures":
            t.join(10)
    got = (folder / name).read_bytes() if (folder / name).exists() else None
    assert got in (None, b"PNG-design-48-parts")


def test_the_ship_slots_check_waits_while_a_change_is_written(window):
    """The check read the live saves while Apply wrote one; on Windows a file open
    for reading cannot be replaced, so the write could fail."""
    import threading
    page = _slots_page(window)
    page._busy_until = 0.0
    window.working = True
    done = threading.Event()
    threading.Thread(target=lambda: (page._wait_quiet(), done.set()), daemon=True).start()
    try:
        assert not done.wait(0.4)                   # still waiting: a change is being written
    finally:
        window.working = False
    assert done.wait(2)


def test_the_side_panel_buttons_stay_in_sight_however_many_designs_are_listed(window):
    """The buttons were packed after the list, which fills the panel, so with many
    designs they were pushed below it, out of sight. Packed first, they keep their room."""
    page = _slots_page(window)                       # Hatchery Run: designs no ship uses
    assert page.slots.orphans
    order = page.side.pack_slaves()
    assert page.side_bar in order and order.index(page.side_bar) < order.index(page.side_view)


def test_paste_with_no_slot_chosen_asks_which_slot(slots, monkeypatch):
    """Paste... was on only with an empty slot chosen, so its question (a paste button opens
    a dialog: to which slot?) could never show. With
    no slot chosen it asks."""
    from nms_save_vault.core import testing

    from nms_savecraft.gui import actions
    window, page, told = slots
    page.select(0)
    page.copy_selected()
    page.select(None)
    assert page.buttons["paste"].instate(["!disabled"])
    asked = []
    monkeypatch.setattr(actions, "choose", lambda _a, _p, question, names, **_k: asked.append(
        (question, names)) or 0)
    with testing.game_closed():
        page.buttons["paste"].invoke()
    (question, names), = asked
    assert question == "Paste into which slot?" and all("(empty)" in n for n in names)
    assert len(window.held) == 1 and not told


def test_the_two_copy_buttons_of_ship_slots_say_what_each_copies(window):
    """The card's and the side panel's buttons were both "Copy to clipboard", one for
    the ship, one for a design no ship uses."""
    page = _slots_page(window)
    assert page.buttons["copy"].cget("text") == "Copy to clipboard"
    assert page.buttons["copy_side"].cget("text") == "Copy design to clipboard"


def test_the_pictures_kept_do_not_grow_with_every_resize(window, monkeypatch):
    """Each picture shown was added to a list that only grew (96 after 15 resizes),
    keeping every picture ever drawn alive."""
    from types import SimpleNamespace

    from nms_savecraft import pictures

    from .test_gui import pump
    from .test_shipslots_page import _tiny_png
    png = _tiny_png()
    monkeypatch.setattr(pictures, "of_asset", lambda data, a, look: png)
    monkeypatch.setattr(pictures, "corvette_picture", lambda data, objects: png)
    monkeypatch.setattr(pictures, "fitted_png", lambda png_, w, h: png)
    page = _slots_page(window)
    assert pump(window, lambda: page._job is None)
    assert page.pictures is not None
    for width in range(1000, 1600, 40):             # the window made wider, step by step
        page._grid_resized(SimpleNamespace(width=width))
        page._refit()
        assert pump(window, lambda: page._job is None)
    assert len(page.images) <= len(page.pictures)        # one for each picture shown


def _menus(widget):
    return [w for w in widget.winfo_children() if isinstance(w, tk.Menu)]


def test_a_right_click_menu_is_made_once_not_once_a_click(window, monkeypatch):
    """Ship slots and History made a new menu at each right-click and never let it
    go."""
    from types import SimpleNamespace
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    page = _slots_page(window)
    for _ in range(3):
        page._menu(SimpleNamespace(x_root=0, y_root=0), 0)
    assert len(_menus(page)) == 1


def test_the_history_menu_is_made_once_too(app, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from .test_history_page import _two_versions
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    history = _two_versions(app, tmp_path, monkeypatch)
    monkeypatch.setattr(history.tree, "identify_row", lambda y: "v0")
    for _ in range(3):
        history._menu(SimpleNamespace(x=5, y=5, x_root=0, y_root=0))
    assert len(_menus(history)) == 1
