"""A save's title copied into other saves on the Saves page: Copy title (Ctrl+C) from one save,
Ctrl+V into every save selected, or Copy title to other saves... picking them in a list; one
question for all, one held change for each save, a save that cannot take it left out and
named. Made-up saves, account files and game data; no real message box."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import saveclip, titles
from nms_savecraft.gui import actions

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


def _write(live, slot, name, title=None, expedition=None):
    root = save(name)
    if title:
        root["BaseContext"]["PlayerStateData"]["BannerTitleId"] = title
    if expedition:                       # an expedition played, holding its own title
        trip = save(name)["BaseContext"]
        trip["PlayerStateData"]["BannerTitleId"] = expedition
        root.update({"ActiveContext": "Season", "ExpeditionContext": trip})
    testing.write_steam_save(live, slot, root, name=name, saved_at=1_790_000_000 + slot)


@pytest.fixture
def world(tmp_path):
    """First uses 'the First'; Second and Fourth have no title; Third plays an expedition
    using 'the First' already."""
    live = tmp_path / "st_76561198000000001"
    _write(live, 1, "First", "^T_ONE")
    _write(live, 2, "Second")
    _write(live, 3, "Third", "^T_DEFAULT", expedition="^T_ONE")
    _write(live, 4, "Fourth")
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, build_root(tmp_path / "nmsdata"), tmp_path / "vault"


@pytest.fixture
def window(world, tmp_path):
    from nms_savecraft import config
    live, data, vault = world
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=vault)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


@pytest.fixture
def said(monkeypatch):
    got = {"asked": [], "infos": []}
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: got["asked"].append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo",
                        lambda *a, **k: got["infos"].append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror",
                        lambda *a, **k: got["infos"].append(a[1]))
    return got


def _rows(page, *names):
    # by the save's name, not the cell's text (it adds "+ Expedition" for an expedition part)
    return [i for i in page.tree.get_children() if page.rows[i].name in names]


def _title_in(live, slot, outer="BaseContext"):
    root = api.read_member(api.scan_save_dir(live).slots[slot].newest).root
    return api.get(root, outer, "PlayerStateData", titles.FIELD)


def _select(page, *names):
    page.tree.selection_set(_rows(page, *names))
    page._buttons()


def test_ctrl_v_pastes_into_every_save_selected_each_its_own_change(window, world, said):
    live = world[0]
    page = window.show("saves")
    _select(page, "First")
    assert page.clip_paste_btn.instate(["disabled"])        # nothing on the clipboard yet
    assert page.clip_copy_btn.instate(["!disabled"])
    clip = page.copy_clip()
    assert clip.kind == saveclip.KIND and clip.label == "the title 'the First'"
    assert window.clipboard.clip is clip
    _select(page, "First", "Second", "Third", "Fourth")
    assert page.clip_paste_btn.instate(["!disabled"]) and page.paste_why() == ""
    assert page.clip_copy_btn.instate(["disabled"])          # copies one save only
    assert page.paste_clip() == 2
    assert len(said["asked"]) == 1                          # one question for all
    assert "Second" in said["asked"][0] and "Fourth" in said["asked"][0]
    assert "Nothing is unlocked" in said["asked"][0]
    changes = window.held.changes
    assert [c.what for c in changes] == ["paste the title 'the First', from First  [S1]"] * 2
    assert sorted(p.slot for c in changes for p, _e in c.parts) == [2, 4]   # one save each
    # the two that have it already, named after
    assert len(said["infos"]) == 1
    assert "First  [S1]: " + saveclip.HAS_IT in said["infos"][0]
    assert "Third" in said["infos"][0]
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _title_in(live, 2) == "^T_ONE" and _title_in(live, 4) == "^T_ONE"
    assert _title_in(live, 3) == "^T_DEFAULT"               # its main game untouched


def test_ctrl_c_copies_the_rows_and_ctrl_v_pastes_the_clip(window, world, said):
    """Ctrl+C copies what is selected, the rows, as in every list; the title and banner are
    copied by their button, and Ctrl+V pastes them."""
    page = window.show("saves")
    _select(page, "First")

    class Key:
        widget = page.tree
    assert page.tree.copies_ctrl_c and not hasattr(page, "key_copy")
    page.copy_clip()
    assert window.clipboard.clip is not None and window.clipboard.clip.kind == saveclip.KIND
    _select(page, "Second")
    assert page.key_paste(Key) == "break"
    assert [c.what for c in window.held.changes] == [
        "paste the title 'the First', from First  [S1]"]


def test_another_clip_is_not_pasted_into_saves(window, said):
    from nms_savecraft import clipboard
    page = window.show("saves")
    window.clipboard.copy(clipboard.Clip("items", (), "x", "y", base_version=4234))
    _select(page, "Second")
    assert page.clip_paste_btn.instate(["disabled"])
    assert page.paste_clip() == 0 and not window.held.changes and not said["asked"]
    assert page.paste_check(window.clipboard.clip) == "the clipboard holds nothing that goes into whole saves"
    page.tree.selection_set(())
    assert page.paste_check(window.clipboard.clip) is None          # nothing selected
    assert page.paste_check(None) is None


def test_copy_to_other_saves_lists_the_others_and_leaves_the_clipboard(window, world, said,
                                                                      monkeypatch):
    got = {}

    def choose_many(_p, _app, question, names, allowed, **kw):
        got.update(question=question, names=names, why=kw.get("why"), note=kw.get("note"))
        return [n for n, name in enumerate(names) if "Second" in name or "Fourth" in name]
    monkeypatch.setattr(actions, "choose_many", choose_many)
    page = window.show("saves")
    _select(page, "First")
    assert page.clip_to_btn.instate(["!disabled"])
    page.clip_to_btn.invoke()
    assert not any("First" in n for n in got["names"])     # not the save it comes from
    assert len(got["names"]) == 3
    assert saveclip.WHERE in got["note"]
    assert len(window.held.changes) == 2
    assert window.clipboard.clip is None


def test_the_list_picks_several_and_greys_what_cannot_be_picked(window, monkeypatch):
    got = {}

    def wait(win):
        widgets, todo = [], list(win.winfo_children())
        while todo:
            w = todo.pop(0)
            widgets.append(w)
            todo.extend(w.winfo_children())
        box = next(w for w in widgets if isinstance(w, tk.Listbox))
        ok = next(w for w in widgets if isinstance(w, ttk.Button)
                  and w.cget("text") == "Copy into them")
        got["mode"] = str(box.cget("selectmode"))
        got["shown"] = [box.get(i) for i in range(box.size())]
        got["first"] = box.curselection()
        box.selection_set(0, 2)                 # a greyed one among them: said, and stays
        ok.invoke()
        got["note"] = [str(w.cget("text")) for w in widgets if isinstance(w, ttk.Label)]
        box.selection_clear(0, "end")
        box.selection_set(0)
        box.selection_set(2)
        ok.invoke()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    picked = actions.choose_many(window, window, "Copy it into which saves?", ["A", "B", "C"],
                                 lambda sel: bool(sel), why=["", "too old", ""],
                                 title="Copy", ok="Copy into them")
    assert got["mode"] == "extended"
    assert got["shown"] == ["A", "B  (too old)", "C"]
    assert tuple(got["first"]) == (0,)
    assert any("too old" in n for n in got["note"])
    assert picked == [0, 2]


def test_a_banner_whose_icon_a_save_lacks_is_pasted_and_the_question_says_so(
        tmp_path, said, monkeypatch):
    """First wears the gated icon 40 (its gate in its own KnownSpecials); Second has neither
    the gate nor an account holding it: the question names it, the banner goes in."""
    from nms_savecraft import config

    from . import test_gamedata
    from .test_saveclip import UNLOCKS
    monkeypatch.setitem(test_gamedata.TABLES, "rules.unlocks", UNLOCKS)
    live = tmp_path / "st_76561198000000001"
    first = save("First")
    first["BaseContext"]["PlayerStateData"].update(
        BannerTitleId="^T_ONE", BannerIcon=40, BannerMainColour=3, BannerBackgroundColour=7,
        KnownSpecials=["^BANNER_AF"])
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_001,
                             base_version=4236)
    second = save("Second")
    second["BaseContext"]["PlayerStateData"].update(
        BannerIcon=1, BannerMainColour=0, BannerBackgroundColour=0)
    testing.write_steam_save(live, 2, second, name="Second", saved_at=1_790_000_002,
                             base_version=4236)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    data = build_root(tmp_path / "nmsdata", builds=(("300", "7.16", [4236]),))
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("saves")
            _select(page, "First")
            clip = page.copy_clip()
            assert clip.label == ("the title 'the First' and the banner (icon 40, colours 3 "
                                  "and 7)")
            _select(page, "Second")
            assert page.paste_check(clip) == ""
            assert page.paste_clip() == 1, said
            assert "padlock" in said["asked"][0] and "Second  [S2]" in said["asked"][0]
            assert actions.apply_all(window).status == "done"
        finally:
            close(window)
    root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
    psd = api.get(root, "BaseContext", "PlayerStateData")
    assert [api.get(psd, f) for f in ("BannerTitleId", "BannerIcon", "BannerMainColour",
                                      "BannerBackgroundColour")] == ["^T_ONE", 40, 3, 7]


def test_the_clipboard_line_is_coloured_for_the_saves_selected(window, world, said):
    from nms_savecraft import clipboard
    page = window.show("saves")
    _select(page, "First")
    page.copy_clip()
    page.tree.selection_set(_rows(page, "Second", "Fourth"))
    window.update()
    window._clip_check()
    assert window.clip_light[0] == clipboard.FITS
    page.tree.selection_set(())
    window.update()
    window._clip_check()
    assert window.clip_light[0] == clipboard.NEUTRAL
