"""The main window's order and placement, each test-first: an Apply All
Changes button always on the main window; the Saves list keeps its order and selection
after a change; every window opens over the main one; a duplicated save's row shows its
change. Made-up saves only."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from .test_gui import app, editable, pump, world  # noqa: F401 - the fixtures

SOURCE = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft"


def test_the_main_window_has_apply_all_changes_on_whenever_changes_wait(editable):
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    assert app.apply_top.instate(["disabled"])
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    first = app.snapshot
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, "Uno")) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert not app.apply_top.instate(["disabled"]) and "(1)" in app.apply_top.cget("text")
    app.show("assets")                                  # on any page
    app.apply_top.invoke()
    assert pump(app, lambda: not app.held)
    assert app.apply_top.instate(["disabled"])


def test_the_saves_list_keeps_its_order_and_selection_after_a_change(editable):
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    page = app.show("saves")
    page.sorter.by("name")
    page.sorter.by("name")                              # by name, reversed
    order = [page.rows[i].place for i in page.tree.get_children()]
    chosen = page.tree.get_children()[-1]
    place = page.rows[chosen].place
    name = page.tree.set(chosen, "name")
    page.tree.selection_set([chosen])
    first = app.snapshot
    # a shorter name sorts where it was: still last, by name reversed
    assert actions.run_edit(app, place, lambda r: edits.rename_save(r, name[:1])) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert [page.rows[i].place for i in page.tree.get_children()] == order
    (now,) = page.tree.selection()
    assert page.rows[now].place == place


def _makes_window(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "Toplevel" for n in ast.walk(node))


def test_every_window_opens_over_the_main_one():
    """Windows opens a new window at the screen's top left unless it is placed."""
    missing, found = [], 0
    for path in sorted(SOURCE.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _makes_window(node):
                body = ast.get_source_segment(text, node) or ""
                if "wm_overrideredirect(True)" in body:
                    continue            # a tooltip: placed at the pointer
                found += 1
                if "centre_over" not in body:
                    missing.append(f"{path.relative_to(SOURCE)}:{node.lineno} {node.name}")
    assert found >= 5 and not missing, (found, missing)


def test_a_window_is_placed_over_its_parent(editable):
    import tkinter as tk

    from nms_savecraft.gui.widgets import centre_over
    app, _asked, _live = editable
    app.deiconify()
    app.geometry("900x600+300+200")
    app.update()
    win = tk.Toplevel(app)
    tk.Label(win, text="a small window").pack(padx=40, pady=40)
    try:
        centre_over(win, app)
        win.update()
        x, y = win.winfo_rootx(), win.winfo_rooty()
        assert app.winfo_rootx() <= x <= app.winfo_rootx() + app.winfo_width()
        assert app.winfo_rooty() <= y <= app.winfo_rooty() + app.winfo_height()
    finally:
        win.destroy()
        app.withdraw()


def test_a_duplicated_save_s_row_shows_the_change_made_to_it(tmp_path, monkeypatch):
    from nms_save_vault.core import api, testing

    from nms_savecraft import edits, writer
    from nms_savecraft.gui import actions, dots

    from .test_duplicate import _window, with_id
    from .test_gamedata import build_root
    from .test_gui import close
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, with_id("First"), name="First", playthrough=0x1A2B)
    api.create_vault(tmp_path / "vault")
    monkeypatch.setattr(actions, "choose", lambda *a, **_k: 0)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        app = _window(live, build_root(tmp_path / "nmsdata"), tmp_path / "vault", tmp_path)
        try:
            page = app.show("saves")
            source = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
            free = writer.empty_slots(live)[0]
            result = actions.duplicate_save(app, source)
            assert result is not None and result.status == "done", result
            assert pump(app, lambda: not app._loading and not app.stale and any(
                s.place.slot == free for s in app.snapshot.live.saves))
            copy = next(s.place for s in app.snapshot.live.saves if s.place.slot == free)
            first = app.snapshot
            assert actions.run_edit(app, copy, lambda r: edits.rename_save(r, "Copy7")) is not None
            assert pump(app, lambda: app.snapshot is not first and not app._loading)
            row = next(i for i, r in page.rows.items() if r.place == copy)
            marks = dots.Marks(app.held).of(copy)
            assert marks
            assert str(page.tree.item(row, "image")[0]) == str(dots.image(app, marks))
        finally:
            close(app)


def test_a_note_that_the_save_is_elsewhere_too_says_only_this_one_changes():
    from types import SimpleNamespace

    from nms_savecraft import writer
    note = SimpleNamespace(code="LIVE_ELSEWHERE", severity="info",
                           text="This save is also in Xbox slot 11.")
    plan = SimpleNamespace(warnings=(note,), blocked=())
    (text,) = writer.notices(plan)
    assert text.startswith("This save is also in Xbox slot 11.")
    assert "only this one changes" in text.lower()


def test_the_window_opens_on_the_page_size_and_place_it_was_closed_with(world, tmp_path,
                                                                       monkeypatch):
    """The app remembers which page it was on and where its window was."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_gui import close, open_app
    live, settings, cache = world
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path / "app")
    config.save(settings)                               # the settings the app reads at start
    with core_testing.game_closed():
        app = open_app(folders=[live], cache_dir=cache, history=False, watch=False,
                       vault_root=tmp_path / "vault")
        app.geometry("1100x700+120+80")
        app.update()
        app.show("saves")
        app._close()                                    # nothing held: it closes
        stored = config.load()
        assert stored.page == "saves" and stored.window.startswith("1100x700+")
        assert stored.game_data == settings.game_data   # the other settings stay
        again = open_app(folders=[live], cache_dir=cache, history=False, watch=False,
                         vault_root=tmp_path / "vault")
        try:
            again.update()
            assert again.current == "saves"
            assert again.geometry().startswith("1100x700+")
        finally:
            close(again)


def test_a_place_on_no_screen_is_not_used(monkeypatch):
    from nms_savecraft.gui import app as app_
    monkeypatch.setattr(app_, "_desktop", lambda widget: (0, 0, 1920, 1080))
    assert app_.fits("1100x700+120+80", object()) == "1100x700+120+80"
    assert app_.fits("1100x700+5000+80", object()) == "1100x700"       # a screen gone
    assert app_.fits("nonsense", object()) == ""


def test_every_filled_slot_shows_its_amount_and_its_most(editable):
    """Each slot says how many and how many fit, "250/9,999", 1/1 too;
    the cells grow to hold it."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    assert c is not None
    filled = [s for s in c.slots if s.item and isinstance(s.max_amount, (int, float))]
    page.draw()
    texts = {page.canvas.itemcget(i, "text") for i in page.canvas.find_all()
             if page.canvas.type(i) == "text"}
    for s in filled:
        assert f"{s.amount:,.0f}/{s.max_amount:,.0f}" in texts, (s.item, sorted(texts))
    bold = app.f["bold"]
    widest = max(bold.measure(f"{s.amount:,.0f}/{s.max_amount:,.0f}") for s in filled)
    assert page.cell >= widest + 6


def test_savecraft_is_english_only_with_no_language_to_choose(editable, tmp_path, monkeypatch):
    """English only; the Language setting is gone. An old settings file
    that names another language changes nothing."""
    import dataclasses
    import json

    from nms_savecraft import config
    app, _asked, _live = editable
    assert "language" not in {f.name for f in dataclasses.fields(config.Settings)}
    page = app.show("settings")

    def texts(widget):
        out = []
        for child in widget.winfo_children():
            try:
                out.append(str(child.cget("text")))
            except Exception:  # noqa: BLE001 - a widget with no text
                pass
            out += texts(child)
        return out
    assert not any("Language" in t for t in texts(page))
    assert app.snapshot.data is None or app.snapshot.data.language == "english"
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path / "app")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "settings.json").write_text(json.dumps({"language": "french"}),
                                                     encoding="utf-8")
    assert config.load() == config.Settings()


def test_the_game_data_is_the_app_s_own_with_no_folder_to_choose(editable, tmp_path, monkeypatch):
    """No user points Savecraft at a game-data folder. The Settings page
    has no folder box and no Choose..., only which game releases the data covers; the data
    carried with the app wins over a folder chosen before (running from source, with none
    carried, a chosen folder or the environment's is used)."""
    from nms_savecraft import config

    from .test_gamedata import build_root
    app, _asked, _live = editable
    page = app.show("settings")

    def walk(widget):
        yield widget
        for child in widget.winfo_children():
            yield from walk(child)
    widgets = list(walk(page))
    assert not any(w.winfo_class() == "TEntry" for w in widgets)
    shown = []
    for w in widgets:
        try:
            shown.append(str(w.cget("text")))
        except Exception:  # noqa: BLE001 - a widget with no text
            pass
    # the vault's folder is chosen there, never the game data's
    assert not any("Choose" in t and "vault" not in t or "Folder" == t for t in shown)
    assert any("7.13" in t for t in shown)               # what the data covers
    monkeypatch.delenv(config.GAME_DATA_ENV, raising=False)
    carried, chosen = build_root(tmp_path / "carried"), build_root(tmp_path / "chosen")
    monkeypatch.setattr(config, "CARRIED_DATA", carried)
    assert config.Settings(game_data=str(chosen)).game_data_dir() == carried
    monkeypatch.setattr(config, "CARRIED_DATA", tmp_path / "none")
    assert config.Settings(game_data=str(chosen)).game_data_dir() == chosen


def test_a_freighter_is_never_starred_as_a_save_has_one(world):
    """No asterisk for the freighter, there is one per save; nor an "In
    use" row on its card. A ship in use keeps its star."""
    from nms_save_vault.core import api, testing

    from nms_savecraft import present
    from nms_savecraft.gui import pages_assets

    from .test_copies import root_of, save, ship, tool
    live, _settings, _cache = world
    root = save("Fleet", [tool("Spark", 7)], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["CurrentFreighter"] = {
        "Filename": "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTERCAPITAL.SCENE.MBIN",
        "Seed": [True, "0x77"]}
    psd["CurrentFreighterHomeSystemSeed"] = [True, "0x78"]
    psd["PlayerFreighterName"] = "Vow"
    testing.write_steam_save(live, 3, root, name="Fleet")
    held = api.assets_of(root_of(live, 3))
    freighter = next(a for a in held if a.kind == "freighter")
    swift = next(a for a in held if a.kind == "ship")
    assert freighter.current is True and swift.current is True     # as the core tells it
    assert pages_assets.star(freighter) == "" and pages_assets.star(swift) == " *"
    assert present.in_use(freighter) is None and present.in_use(swift) is True


def test_the_window_has_savecraft_s_own_icon_not_tk_s_feather(editable):
    """The feather is Tk's; Savecraft's icon is a helmet on an anvil, in
    every size the title bar and the taskbar take."""
    app, _asked, _live = editable
    assert sorted(i.width() for i in app.window_icons) == [16, 32, 48, 64, 128, 256]
    assert "iconphoto(True" in (SOURCE / "gui" / "app.py").read_text(encoding="utf-8")


def test_rows_sort_by_name_inside_their_group(editable):
    """Grouped by Type with one kind picked, a click on Name did not sort.
    Rows sort inside each group, both ways."""
    from nms_save_vault.core import testing as core_testing

    from .test_copies import ship
    from .test_gui import pump
    app, _asked, live = editable
    names = ["Mango", "Apple", "Kiwi", "Banana"]
    root = {"CommonStateData": {"SaveName": "Fleet"}, "BaseContext": {"PlayerStateData": {
        "PrimaryShip": 0, "ShipOwnership": [ship(n, seed=0x60 + i) for i, n in enumerate(names)],
        "ShipUsesLegacyColours": [False] * len(names)}}}
    core_testing.write_steam_save(live, 3, root, name="Fleet", saved_at=1_790_000_900)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    page.group.set("Type")
    page.show_kind("ship")
    page.refresh()

    def fleet():
        return [page.tree.set(k, "name").rstrip(" *") for g in page.tree.get_children("")
                for k in page.tree.get_children(g)
                if page.tree.set(k, "save").startswith("Fleet")]
    page.tree.heading("name", "command")                     # the heading's own click
    page.sorter.by("name")
    assert fleet() == sorted(names)
    page.sorter.by("name")
    assert fleet() == sorted(names, reverse=True)


def test_the_side_by_side_panels_have_dividers_to_drag(app):
    """The panels could not be resized. Assets (kinds, list, card),
    Inventories (inventories, grid, slot) and History (versions, differences) sit in panes
    whose dividers drag; the middle one takes what the window gains."""
    from tkinter import ttk
    for name, panes in (("assets", 3), ("inventories", 3), ("history", 2)):
        page = app.show(name)
        found = [w for w in page.winfo_children() if isinstance(w, ttk.PanedWindow)]
        assert len(found) == 1, name
        assert len(found[0].panes()) == panes, name
        app.update()
        before = found[0].sashpos(0)
        found[0].sashpos(0, before + 40)
        app.update()
        assert found[0].sashpos(0) > before, name          # the divider moved


def test_the_sort_holds_across_kinds_tabs_and_filters(editable):
    """Switching between corvettes and ships once lost the sort. After a switch to another
    filter or tab and back, the rows are sorted as they were."""
    from nms_save_vault.core import testing as core_testing

    from .test_copies import ship
    from .test_gui import pump
    app, _asked, live = editable
    names = ["Mango", "Apple", "Kiwi", "Banana"]
    root = {"CommonStateData": {"SaveName": "Fleet"}, "BaseContext": {"PlayerStateData": {
        "PrimaryShip": 0, "ShipOwnership": [ship(n, seed=0x60 + i) for i, n in enumerate(names)],
        "ShipUsesLegacyColours": [False] * len(names)}}}
    core_testing.write_steam_save(live, 3, root, name="Fleet", saved_at=1_790_000_900)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")

    def pick(kind):                     # as a click in the Kind list does it
        page.kinds.selection_set(kind)
        page.kinds.event_generate("<<TreeviewSelect>>")
        app.update()

    def fleet():
        return [page.tree.set(k, "name").rstrip(" *") for k in page.tree.get_children("")
                if page.tree.set(k, "save").startswith("Fleet")]
    pick("ship")
    page.sorter.by("name")
    page.sorter.by("name")
    want = sorted(names, reverse=True)
    assert fleet() == want
    for other in ("corvette", "multitool", "all", "ship"):
        if page.kinds.exists(other):
            pick(other)
    assert fleet() == want
    app.show("items")
    app.update()
    app.show("assets")
    app.update()
    assert fleet() == want
    page.filter_text.set("an")
    page.filter_text.set("")
    import time
    time.sleep(0.2)                     # keys typed fast are listed once typing pauses
    app.update()                        # (responsiveness, 2026-11-23)
    assert fleet() == want
    app.reload()
    assert pump(app, lambda: not app._loading)
    assert fleet() == want


def test_each_kind_keeps_its_own_sort(editable):
    """Each asset kind has its own sort: ships sorted by name, then corvettes by galaxy,
    then back to ships shows ships sorted by name again. A kind never sorted shows the rows as they come."""
    from nms_save_vault.core import testing as core_testing

    from .test_copies import ship
    from .test_gui import pump
    app, _asked, live = editable
    names = ["Mango", "Apple", "Kiwi", "Banana"]
    root = {"CommonStateData": {"SaveName": "Fleet"}, "BaseContext": {"PlayerStateData": {
        "PrimaryShip": 0, "ShipOwnership": [ship(n, seed=0x60 + i) for i, n in enumerate(names)],
        "ShipUsesLegacyColours": [False] * len(names)}}}
    core_testing.write_steam_save(live, 3, root, name="Fleet", saved_at=1_790_000_900)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")

    def pick(kind):                     # as a click in the Kind list does it
        page.kinds.selection_set(kind)
        page.kinds.event_generate("<<TreeviewSelect>>")
        app.update()

    def fleet():
        return [page.tree.set(k, "name").rstrip(" *") for k in page.tree.get_children("")
                if page.tree.set(k, "save").startswith("Fleet")]
    pick("ship")
    page.sorter.by("name")
    assert fleet() == sorted(names)
    pick("all")
    assert (page.sorter.col, page.sorter.rev) == (None, False)    # never sorted: as they come
    page.sorter.by("save")
    page.sorter.by("save")
    pick("ship")
    assert (page.sorter.col, page.sorter.rev) == ("name", False)
    assert fleet() == sorted(names)
    pick("all")
    assert (page.sorter.col, page.sorter.rev) == ("save", True)
    page.show_kind("ship")                                          # the window's own way too
    assert page.sorter.col == "name" and fleet() == sorted(names)


def test_a_slot_s_amount_has_a_dark_outline_all_round(editable):
    """In the light theme the white amount ("20/20") was barely readable on
    a pale icon; a 1-pixel shadow down-right was not enough. Dark copies all round, the
    white on top, read on any icon in either theme."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    slot = next(s for s in c.slots if s.item and isinstance(s.max_amount, (int, float)))
    page.draw()
    cv = page.canvas
    found = cv.find_withtag(f"amount{slot.x}_{slot.y}")
    assert len(found) == 9                              # the shadow tried and taken back
    *outline, top = found                               # drawn in this order: the words last
    # white outlined in black in the dark, black outlined in white in the light (2026-11-17)
    assert cv.itemcget(top, "fill") == app.p["slot_text"]
    assert {cv.itemcget(i, "fill") for i in outline} == {app.p["slot_outline"]}
    x, y = cv.coords(top)
    assert {(round(cv.coords(i)[0] - x), round(cv.coords(i)[1] - y)) for i in outline} == {
        (dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)}
