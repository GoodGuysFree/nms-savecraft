"""The History page's buttons and panes: Compare is greyed unless 2 saves are selected, Get it
back into the save now only with something of the right type selected; dragging the divider
right stretches the table instead of centring it in the widened area."""
from __future__ import annotations

from tkinter import ttk
from types import SimpleNamespace

from nms_save_vault.core import api, testing

from .test_gui import app, save, world  # noqa: F401 - the fixtures


def _two_versions(app, tmp_path, monkeypatch, edit=None):
    # whatever this machine runs: Get it back is off while the game runs (it failed with
    # No Man's Sky open, 2026-11-19)
    monkeypatch.setattr(api, "game_running", lambda: False)
    app._running = False
    older = save("First")
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Rust"
    if edit is not None:
        edit(older)
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    pid = next(c.playthrough for c in app.snapshot.index.copies)
    old = SimpleNamespace(valid=True, pid=pid, vid="old", meta_ts=1_700_000_000, play_time=3600,
                          name="First", data="save.hg", size_decompressed=0, base_version=4233)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [SimpleNamespace(id="e1", origin=None, members=[old])],
        read_file=lambda entry, path: data))
    page = app.show("history")
    page.on_snapshot(app.snapshot)
    app.update()
    return page


def test_two_versions_picked_are_compared_at_once_and_there_is_no_compare_button(
        app, tmp_path, monkeypatch):
    """No compare button: two versions selected are compared at once."""
    page = _two_versions(app, tmp_path, monkeypatch)
    assert list(page.versions) == ["now", "v0"]
    assert not hasattr(page, "compare_btn")
    assert not any(isinstance(w, ttk.Button) and w.cget("text") == "Compare"
                   for w in page.back_btn.master.winfo_children())
    page.tree.selection_set(["now"])
    app.update()
    assert not page.changes.get_children()                         # one: nothing compared
    page.tree.selection_set(["now", "v0"])
    app.update()
    rows = [page.changes.item(i, "values") for i in page.changes.get_children()]
    assert [(r[0], r[2]) for r in rows] == [("changed", "Swift")]  # compared at once


def test_an_unnamed_asset_is_compared_by_the_name_the_game_gives_it(app, tmp_path,
                                                                    monkeypatch):
    """The comparison shows made-up names, not "Name: Fighter, Type: Fighter"."""
    from nms_savecraft import present

    from .test_gui import SHIP

    def second_ship(older):
        ships = older["BaseContext"]["PlayerStateData"]["ShipOwnership"]
        ships.append({"Name": "", "Resource": {"Filename": SHIP, "Seed": [True, "0x77"]},
                      "Inventory": ships[0]["Inventory"]})
    asked = []

    def made_up(copy, data):
        asked.append((copy.asset.kind, copy.asset.name))
        return "Ostranda XII" if not copy.asset.name else "never shown"
    monkeypatch.setattr(present, "generated_name", made_up)
    page = _two_versions(app, tmp_path, monkeypatch, edit=second_ship)
    page.tree.selection_set(["now", "v0"])
    app.update()
    rows = {(r[0], r[2]) for r in (page.changes.item(i, "values")
                                   for i in page.changes.get_children())}
    assert ("removed", "Ostranda XII") in rows             # the unnamed ship, as the game names it
    assert ("changed", "Swift") in rows                    # a named one keeps its name
    assert ("ship", "") in asked


def test_a_version_s_asset_name_its_own_else_made_up_from_that_version_else_its_type(
        monkeypatch):
    """The same for Compare with before (Changes page): a frigate, a multi-tool or a freighter
    is named from what its own version keeps (Facts.names)."""
    from nms_savecraft import present, saveindex
    seen = []

    def made_up(copy, data):
        seen.append(copy.gen)
        return "Zelkon's Folly" if copy.gen else ""
    monkeypatch.setattr(present, "generated_name", made_up)
    monkeypatch.setattr(present, "type_name", lambda data, a: "Frigate")
    frigate = api.Asset(context="base", kind="frigate", index=3, key="k", name="",
                        model="Combat", cls=None, current=None, galaxy=None, address=None,
                        facts={}, where=("x",))
    kept = {saveindex.name_key(frigate): ["frigate", "0x1F"]}
    assert present.version_name(frigate, kept, None) == "Zelkon's Folly"
    assert seen[-1] == ["frigate", "0x1F"]
    assert present.version_name(frigate, {}, None) == "Frigate"
    from dataclasses import replace
    assert present.version_name(replace(frigate, name="Sunrise"), kept, None) == "Sunrise"


def test_get_it_back_is_on_only_with_something_that_can_come_back_picked(app, tmp_path,
                                                                          monkeypatch):
    page = _two_versions(app, tmp_path, monkeypatch)
    assert page.back_btn.instate(["disabled"])                     # nothing compared
    page.tree.selection_set(["now", "v0"])                         # compared at once
    app.update()
    assert page.back_btn.instate(["disabled"])                     # nothing picked yet
    (row,) = page.changes.get_children()                           # the ship, renamed
    page.changes.selection_set([row])
    app.update()
    assert page.back_btn.instate(["!disabled"])
    change = page._compared[1][row]
    page._compared[1][row] = SimpleNamespace(before=SimpleNamespace(kind="location"),
                                             kind="changed", asset=change.asset)
    page.changes.selection_set([])
    page.changes.selection_set([row])                              # a place: not brought back
    app.update()
    assert page.back_btn.instate(["disabled"])
    page._compared[1][row] = SimpleNamespace(before=None, kind="added", asset=change.asset)
    page.changes.selection_set([])
    page.changes.selection_set([row])                              # new: nothing to bring back
    app.update()
    assert page.back_btn.instate(["disabled"])
    page.box.event_generate("<<ComboboxSelected>>")                # filled again
    app.update()
    assert page.back_btn.instate(["disabled"]) and not page.changes.get_children()


def test_a_comparison_goes_once_the_versions_picked_change(app, tmp_path, monkeypatch):
    """After Compare and picking a thing on the right, un-picking one
    of the two versions left the thing picked and Get it back on. The comparison shown is
    always of the two versions picked: when they change, it goes, and Get it back with it."""
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now", "v0"])
    app.update()
    (row,) = page.changes.get_children()
    page.changes.selection_set([row])
    app.update()
    assert page.back_btn.instate(["!disabled"])
    page.tree.selection_set(["now"])
    app.update()
    assert not page.changes.get_children() and not page.items.get_children()
    assert page.back_btn.instate(["disabled"]) and page._compared[1] == {}
    page.tree.selection_set(["now", "v0"])                         # picked again: compared again
    app.update()
    assert len(page.changes.get_children()) == 1 and page.back_btn.instate(["disabled"])


def test_the_versions_list_stretches_with_its_pane(app):
    page = app.show("history")
    frame = page.tree.master
    assert frame.pack_info()["fill"] == "both"
    left = frame.master                                # its width is the pane's, not its own
    assert str(left.tk.call("pack", "propagate", left._w)) == "0"


def test_each_version_shows_its_game_version(app, tmp_path, monkeypatch):
    """The History page has a column of game version. A save's
    version number as the release that writes it (7.13), else as the number it is."""
    page = _two_versions(app, tmp_path, monkeypatch)
    headings = [page.tree.heading(c, "text") for c in page.tree.cget("columns")]
    assert "Game" in headings
    at = list(page.tree.cget("columns")).index("game")
    assert page.tree.item("v0", "values")[at] == "7.13"
    now = page.tree.item("now", "values")[at]
    assert now                              # the live save as its meta says


def test_a_version_no_release_is_known_for_shows_its_number():
    from nms_savecraft.gui.pages_other import game_version
    assert game_version(4234) == "7.14" and game_version(4167) == "4167"
    from nms_savecraft import writer
    assert game_version(max(writer.RELEASES) + 1) == f"newer than {writer.SUPPORTED}"
    assert game_version(0) == ""


def test_the_game_data_s_table_names_every_release_it_knows():
    """The game data (nmsdata 1.14.0 rules.save_versions): 4115 (NEXT 1.65) to 4234.
    A release known: "<release> <update>"; one only inferred: "after <update>"."""
    from types import SimpleNamespace

    from nms_savecraft.gui.pages_other import game_version
    rows = {"4167": {"release": "5.29", "name": "Holiday 2024 Expeditions"},
            "4229": {"release": None, "name": "Cosmos"},
            "4234": {"release": "7.14", "name": "Forsaken"}}
    data = SimpleNamespace(table=lambda name: rows if name == "rules.save_versions" else {})
    assert game_version(4167, data) == "5.29 Holiday 2024 Expeditions"
    assert game_version(4229, data) == "after Cosmos"
    assert game_version(4234, data) == "7.14 Forsaken"
    assert game_version(4000, data) == "4000"


def test_game_data_without_the_table_names_as_before():
    from types import SimpleNamespace

    from nms_savecraft.gui.pages_other import game_version

    def missing(name):
        raise KeyError(name)
    assert game_version(4233, SimpleNamespace(table=missing)) == "7.13"


def test_a_right_click_on_one_of_the_pair_keeps_the_pair(app, tmp_path, monkeypatch):
    """A right-click to Pin one of the two versions compared selected only it,
    so the comparison emptied; Assets, Unlocks and Saves keep a selection the row is in."""
    import tkinter as tk
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now", "v0"])
    app.update()
    rows = len(page.changes.get_children())
    assert rows
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    monkeypatch.setattr(page.tree, "identify_row", lambda y: "v0")
    page._menu(SimpleNamespace(x=5, y=5, x_root=0, y_root=0))
    app.update()
    assert set(page.tree.selection()) == {"now", "v0"}
    assert len(page.changes.get_children()) == rows
    monkeypatch.setattr(page.tree, "identify_row", lambda y: "now")
    page.tree.selection_set(["v0"])                 # a row not selected: it alone, as before
    page._menu(SimpleNamespace(x=5, y=5, x_root=0, y_root=0))
    assert page.tree.selection() == ("now",)


def test_now_as_saved_compares_just_what_is_held(app, tmp_path, monkeypatch):
    """Comparing "now, with changes not applied" with the newest
    vault copy showed the deletes applied before together with the one held. A row "now, as
    saved" (the save as the game has it) is listed while changes are held, and each copy says
    when the vault kept it."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    page = _two_versions(app, tmp_path, monkeypatch)
    assert "kept" in page.tree["columns"]
    assert "saved" not in page.versions                     # nothing held: no such row
    swift = next(c for c in app.snapshot.index.copies if c.asset.name == "Swift")
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    from .test_gui import pump
    first = app.snapshot
    with core_testing.game_closed():
        assert actions.run_edit(app, swift.place, lambda root: edits.rename(
            root, swift.asset, "Held")) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page.on_snapshot(app.snapshot)
    page._fill()
    assert list(page.versions)[:2] == ["now", "saved"]
    assert page.tree.item("saved", "values")[0] == "now, as saved"
    page.tree.selection_set(["now", "saved"])
    app.update()
    rows = [page.changes.item(i, "values") for i in page.changes.get_children()]
    assert [(r[0], r[2]) for r in rows] == [("changed", "Held")]  # only the change held


def _with_expedition(older):
    """The older version was on an expedition, with a ship of its own there."""
    import copy
    there = copy.deepcopy(older["BaseContext"])
    there["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Voyager"
    older["ExpeditionContext"] = there


def test_what_was_in_an_expedition_gone_since_goes_into_the_main_game(world, request, tmp_path,
                                                                      monkeypatch):
    """It used to be put back on the side it came from only: refused in a save with no expedition
    now, and into the new one in a save on another."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    now = save("First")                             # with a free ship slot
    now["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(
        {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
         "Inventory": {"Slots": []}})
    testing.write_steam_save(world[0], 1, now, name="First", saved_at=1_790_000_000)
    app = request.getfixturevalue("app")
    page = _two_versions(app, tmp_path, monkeypatch, _with_expedition)
    page.tree.selection_set(["now", "v0"])
    app.update()
    row = next(i for i in page.changes.get_children()
               if page._compared[1][i].before is not None
               and page._compared[1][i].before.name == "Voyager")
    assert page._compared[1][row].before.context == "expedition"
    page.changes.selection_set([row])
    app.update()
    assert page.back_btn.instate(["!disabled"])
    asked = []
    answers = [False, True]
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda title, text, **k: asked.append(text) or answers.pop(0))
    page.get_back()                                 # Cancel: nothing held
    assert not app.held.changes
    page.get_back()
    assert "no expedition now" in asked[-1] and "into the main game?" in asked[-1]
    (change,) = app.held.changes
    root = writer.root_seen(app.held, change.parts[0][0])
    ships = [a.name for a in api.assets_of(root) if a.kind == "ship" and a.context == "base"]
    assert "Voyager" in ships and "Swift" in ships
    assert not api.get(root, "ExpeditionContext")


def test_into_which_game_is_asked_only_for_what_was_in_the_expedition(app, monkeypatch):
    from nms_savecraft.gui import actions
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, text, **k: asked.append(text) or answer[0])
    place = app.snapshot.live.saves[0].place
    mine, theirs = SimpleNamespace(context="base"), SimpleNamespace(context="expedition")
    games = {"base", "expedition"}
    monkeypatch.setattr(type(app.snapshot), "games_of", lambda self, place: games)
    assert actions.back_into(app, place, [mine]) == "" and not asked
    for answer, into in (([True], "base"), ([False], ""), ([None], None)):
        assert actions.back_into(app, place, [mine, theirs]) == into
    assert len(asked) == 3 and "Some of these were" in asked[0]
    games = {"expedition"}                          # no main game: nothing to ask
    assert actions.back_into(app, place, [theirs]) == "" and len(asked) == 3
