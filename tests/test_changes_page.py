"""The Changes page: the past changes say what each is to its save now,
whoever changed the save since (Savecraft, NMS Save Vault, a restore by hand); one no longer
in its save is greyed with no Undo; the list can be cleared after asking; the two lists say
which is this session's and which is past. Made-up saves only; no real dialog opens."""
from __future__ import annotations

from pathlib import Path

from nms_save_vault.core import api

from .test_gui import applied, editable, pump, ship_names, world  # noqa: F401 - fixtures


def _slot_files(live, slot):
    """The slot's save files as they are, by name (data and meta of A and B)."""
    view = api.scan_save_dir(live).slots[slot]
    paths = [p for m in (view.a, view.b) if m is not None
             for p in (Path(m.data_path), Path(m.meta_path))]
    return {p.name: p.read_bytes() for p in paths if p.exists()}


def _renamed(app):
    from nms_savecraft.gui import actions
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)  # Swift
    actions.rename_asset(app, copy)
    applied(app)
    _settled(app)


def _settled(app):
    """Until the window has read every listed change's state (a read that began while
    the change was written is followed by another)."""
    from nms_savecraft import writer
    ids = {c["op_id"] for c in writer.changes(app.vault_root) if not c.get("undone")}
    assert pump(app, lambda: ids <= set(app.snapshot.change_states or {})
                and not app._loading)


def _past(page):
    return [(page.rows[i]["what"], page.tree.set(i, "state"), page.tree.item(i, "tags"))
            for i in page.tree.get_children()]


def test_a_rename_says_the_name_the_window_shows(editable, monkeypatch):
    """A multi-tool with no name of its own was "rename multitool to
    'Held two'"; the row now names it as the Assets page does."""
    from nms_savecraft import edits, present
    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)
    seen, real = [], edits.rename
    monkeypatch.setattr(edits, "rename", lambda root, asset, name, shown="": seen.append(
        shown) or real(root, asset, name, shown=shown))
    actions.rename_asset(app, copy)
    assert seen == [present.shown_name(copy, app.snapshot.data)] and seen[0]


def test_a_past_change_put_back_outside_savecraft_is_greyed_with_no_undo(editable, monkeypatch):
    from nms_savecraft.gui import actions
    app, _asked, live = editable
    before = _slot_files(live, 2)
    _renamed(app)
    assert ship_names(live) == ["Swift", "Heron"]
    page = app.show("changes")
    page.on_snapshot(app.snapshot)
    ((what, state, tags),) = _past(page)
    assert what == "rename ship 'Swift' to 'Heron'" and state == "in your save" and not tags
    for name in _slot_files(live, 2):                   # put back by hand (or by the vault)
        if name not in before:
            (live / name).unlink()
    for name, data in before.items():
        (live / name).write_bytes(data)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    _settled(app)
    page.on_snapshot(app.snapshot)
    ((_what, state, tags),) = _past(page)
    assert state == "put back already" and "gone" in tags
    undone = []
    monkeypatch.setattr(actions, "undo_change", lambda *a, **k: undone.append(a))
    page.tree.selection_set(page.tree.get_children()[0])
    page._undo()
    assert not undone and "no longer in your save" in app.status_text.get()


def test_the_past_changes_are_cleared_only_after_asking(editable, monkeypatch):
    from nms_savecraft import writer
    from nms_savecraft.gui import pages_other
    app, _asked, _live = editable
    _renamed(app)
    page = app.show("changes")
    page.on_snapshot(app.snapshot)
    answers, asked = [False, True], []

    def ask(title, text, **_kw):
        asked.append(text)
        return answers.pop(0)
    monkeypatch.setattr(pages_other.messagebox, "askyesno", ask)
    page.clear_past()
    assert len(page.tree.get_children()) == 1 and len(writer.changes(app.vault_root)) == 1
    assert "1 of them is still in your saves" in asked[0] and "History" in asked[0]
    page.clear_past()
    assert page.tree.get_children() == () and writer.changes(app.vault_root) == []


def test_the_two_lists_say_which_is_this_session_s_and_which_is_past(editable):
    app, _asked, _live = editable
    page = app.show("changes")

    def texts(widget):
        out = []
        for child in widget.winfo_children():
            try:
                out.append(str(child.cget("text")))
            except Exception:  # noqa: BLE001 - a widget with no text
                pass
            out += texts(child)
        return out
    shown = texts(page)
    assert "Pending changes" in shown and "Past changes" in shown
    assert any("earlier sessions" in t for t in shown)
    assert any(t == "Clear the list..." for t in shown)


def test_a_past_change_compares_the_save_before_it_with_now_and_brings_back_what_went(
        editable):
    """S50: from a past change, what differs between the save as it was just
    before it (the version it replaced, which the vault keeps) and the save now, in a window;
    the ones picked come back into the save, as the History page brings things back."""
    from nms_save_vault.core import testing

    from nms_savecraft import history
    from nms_savecraft.gui import pages_other

    from .test_copies import empty_ship, save, ship, tool
    app, _asked, live = editable
    testing.write_steam_save(live, 2, save("Second", [tool("Spark", 7)],
                                           [ship("Swift"), empty_ship()], [False, False]),
                             name="Second", saved_at=1_790_000_200)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    _renamed(app)                                   # Swift -> Heron, applied
    page = app.show("changes")
    page.on_snapshot(app.snapshot)
    (iid,) = page.tree.get_children()
    page.tree.selection_set(iid)
    window = page.compare_before()
    assert isinstance(window, pages_other.BeforeWindow)
    rows = {window.diffs.set(i, "name"): i for i in window.diffs.get_children()}
    assert set(rows) == {"Swift"} and window.diffs.set(rows["Swift"], "now") == "Heron"
    assert isinstance(window.before, history.Version)
    window.diffs.selection_set(rows["Swift"])
    window.bring_back()
    assert len(app.held) == 1 and "Swift" in app.held.changes[0].what
    applied(app)
    assert sorted(a.name for a in api.assets_of(api.read_member(
        api.scan_save_dir(live).slots[2].newest).root) if a.kind == "ship" and a.name) == [
        "Heron", "Swift"]


def test_a_change_into_an_empty_slot_has_no_save_before_it_and_says_so(monkeypatch):
    """A duplicate (S42) went into an empty slot: there was no save before it, which is not
    the vault missing one."""
    from types import SimpleNamespace

    import pytest

    from nms_savecraft import history
    target = SimpleNamespace(slot=7, account_key="st_1")
    done = [SimpleNamespace(op_id="op-1", target=target, evicted=(None, None))]
    monkeypatch.setattr(history.api, "open_history",
                        lambda root: SimpleNamespace(changes_by=lambda app: done))
    change = {"op_id": "op-1", "slot": 7, "folder": "C:/x/st_1"}
    with pytest.raises(history.NothingBefore):
        history.version_before(change, "nms-savecraft", vault_root=None)


def test_a_change_whose_folder_is_gone_is_unknown_not_emptied(tmp_path):
    """S47: a folder not there (a drive unplugged) is not a slot
    emptied since."""
    from nms_savecraft import writer
    assert writer._slot_now(tmp_path / "gone" / "st_1", 2, {}) is None


def test_a_change_whose_replaced_save_the_vault_does_not_know_is_not_an_empty_slot(monkeypatch):
    """S47: a record that does not say what it replaced (None, from
    an old vault) is not a change into an empty slot."""
    from types import SimpleNamespace

    from nms_savecraft import history
    target = SimpleNamespace(slot=7, account_key="st_1")
    done = [SimpleNamespace(op_id="op-1", target=target, evicted=None)]
    monkeypatch.setattr(history.api, "open_history",
                        lambda root: SimpleNamespace(changes_by=lambda app: done))
    change = {"op_id": "op-1", "slot": 7, "folder": "C:/x/st_1"}
    assert history.version_before(change, "nms-savecraft", vault_root=None) is None


def test_a_move_s_rows_name_both_saves_and_its_undo_says_what_it_is_now(world, tmp_path,
                                                                        monkeypatch):
    """A move between saves was one row naming only the save it went into,
    and its undo's row said nothing in Now. The row names both saves; the undo's row says
    what it is to the saves now, as every other row does."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions, pages_other

    from .test_gui import close, open_app, save
    live, settings, cache = world
    spare = {"Name": "Spare", "Resource": {"Filename": "MODELS/T2.SCENE.MBIN",
                                           "Seed": [True, "0x8"]},
             "Seed": [True, "0x8"], "Store": {"Slots": []}}
    in_use = {"Name": "Main tool", "Resource": {"Filename": "MODELS/T1.SCENE.MBIN",
                                                "Seed": [True, "0x9"]},
              "Seed": [True, "0x9"], "Store": {"Slots": []}}
    empty = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}
    for slot_no, tools in ((1, [in_use, spare]), (2, [in_use, empty])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        core_testing.write_steam_save(live, slot_no, root,
                                      name="First" if slot_no == 1 else "Second",
                                      saved_at=1_790_000_000 + slot_no)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions, "confirm", lambda *a, **k: True)
    with core_testing.game_closed():
        app = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                       watch=False, vault_root=tmp_path / "vault")
        try:
            app.withdraw()
            assert pump(app, lambda: app.snapshot is not None)
            copy = next(c for c in app.snapshot.index.copies
                        if c.asset.kind == "multitool" and c.asset.name == "Spare")
            assert actions.move_to(app, copy) is not None
            applied(app)
            _settled(app)
            page = app.show("changes")
            page.on_snapshot(app.snapshot)
            (row,) = page.tree.get_children()
            assert page.tree.set(row, "save") == "Second, First"
            assert page.tree.set(row, "slot") == "2, 1"
            monkeypatch.setattr(pages_other.messagebox, "askyesno", lambda *a, **k: True)
            first = app.snapshot
            assert actions.undo_change(app, page.rows[row]) is not None
            assert pump(app, lambda: app.snapshot is not first and not app._loading)
            _settled(app)
            page.on_snapshot(app.snapshot)
            undo, move = page.tree.get_children()
            assert page.rows[undo]["what"].startswith("undo:")
            assert page.tree.set(undo, "save") == "Second, First"
            assert page.tree.set(undo, "state") == "in your save"
            assert page.tree.set(move, "state") == "undone"
        finally:
            close(app)


def test_a_change_names_an_asset_its_save_keeps_no_name_for_by_the_name_shown(monkeypatch):
    """The copy of Gleaming Spire DX4 was listed as 'copy a ship in from
    another save': a ship never named has no name in its save, only the one the game makes
    up, which Savecraft shows. The change says that name; a named one keeps its own."""
    from types import SimpleNamespace

    from nms_savecraft import present
    from nms_savecraft.edits import Edit
    from nms_savecraft.gui import actions
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "Gleaming Spire DX4")
    app = SimpleNamespace(snapshot=SimpleNamespace(data=None))
    unnamed = SimpleNamespace(asset=SimpleNamespace(name="", kind="ship"))
    named = SimpleNamespace(asset=SimpleNamespace(name="Swift", kind="ship"))
    copy = Edit("copy a ship in from another save", ())
    assert actions._named(app, unnamed, copy).what == \
        "copy 'Gleaming Spire DX4' in from another save"
    leave, arrive = actions._named(app, unnamed, (Edit("move a ship out to another save", ()),
                                                  Edit("move a ship in from another save", ())))
    assert (leave.what, arrive.what) == ("move 'Gleaming Spire DX4' out to another save",
                                         "move 'Gleaming Spire DX4' in from another save")
    assert actions._named(app, named, copy) is copy
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "")
    assert actions._named(app, unnamed, copy) is copy        # no name made up: as it was


def test_past_changes_are_selected_one_at_a_time(editable):
    """Two rows selected, 'Undo the selected one' undid the first only, and
    nothing said so. One change is undone at a time (a move is one row), so one is
    selected at a time."""
    app, _asked, _live = editable
    page = app.show("changes")
    assert str(page.tree.cget("selectmode")) == "browse"


def test_the_pending_changes_are_discarded_by_a_button_that_says_so(editable, monkeypatch):
    """'take all back' is worded as dropping all unwritten changes."""
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    page = app.show("changes")
    assert page.discard_btn.cget("text") == "Discard all pending changes"
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    first = app.snapshot
    assert actions.run_edit(app, ship.place, lambda r: edits.rename(r, ship.asset, "Heron"))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a[1]) or False)
    assert actions.discard_held(app) == 0 and len(app.held) == 1     # No: all kept
    assert asked == ["Discard the 1 pending change? It was never written to any save."]


def _in(widget, ancestor) -> bool:
    w = widget
    while w is not None:
        if w is ancestor:
            return True
        w = w.master
    return False


def test_the_two_lists_are_split_by_a_line_that_can_be_dragged(editable):
    """On the Changes page, a drag line enlarges or reduces the Pending Changes area."""
    from tkinter import ttk
    app, _asked, _live = editable
    page = app.show("changes")
    split = page.split
    assert isinstance(split, ttk.PanedWindow) and str(split.cget("orient")) == "vertical"
    top, bottom = (app.nametowidget(p) for p in split.panes())
    assert _in(page.held_tree, top) and _in(page.tree, bottom)


def test_the_headings_that_do_not_sort_do_not_light_up(editable):
    """The column headings do not highlight when the cursor hovers them, since they do not
    sort."""
    from tkinter import ttk
    app, _asked, _live = editable
    page = app.show("changes")
    style = ttk.Style(app)
    for tree in (page.held_tree, page.tree):
        name = str(tree.cget("style"))
        assert name == "Fixed.Treeview"
        lit = dict((tuple(s) if not isinstance(s, str) else (s,), v)
                   for *s, v in style.map(f"{name}.Heading", "background"))
        plain = style.lookup(f"{name}.Heading", "background")
        assert all(v == plain for v in lit.values()), lit
