"""Edit freighter... in the window: first on the
freighter's menu, which no longer has Rename... (its name is in the editor); a double-click on
its row opens it; the window shows its name, class and stats, a class chosen shows the stats it
rolls and what else it changes, and Change holds it all as one change after the question that
says it is untried in the game. Made-up saves and game data in temp folders; the window and its
questions are answered here."""
from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, writer
from nms_savecraft import freightereditor as fe
from nms_savecraft.gui import actions, editfreighter, itemactions

from .test_freighter_editor import ROLLS, plain_save, tables
from .test_gui import close, fire, open_app, pump, save
from .test_play_unlocks import data_root
from .test_ui_same_actions import _entries

ENTRY = itemactions.EDIT_FREIGHTER


def editor_data(root: Path) -> Path:
    """The test game data (test_play_unlocks's) with the freighter's stat table and caps."""
    data_root(root)
    for build in ("100", "200"):
        at = root / "sets" / build / "set.json"
        meta = json.loads(at.read_text(encoding="utf-8"))
        for name, records in tables().items():
            shard = f"tables/{name}/{build}freighter.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": records}), encoding="utf-8")
            meta["tables"][name] = {"key": "id", "count": len(records), "status": "complete",
                                    "shards": [shard]}
        at.write_text(json.dumps(meta), encoding="utf-8")
    return root


def _with_freighter(name: str) -> dict:
    root = save(name)
    root["BaseContext"]["PlayerStateData"].update(
        {k: v for k, v in plain_save()["BaseContext"]["PlayerStateData"].items()
         if k.startswith("Freighter") or k in ("CurrentFreighter", "PlayerFreighterName")})
    return root


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_freighter("Main"), name="Main",
                             saved_at=1_790_000_000)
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


def _freighter(window):
    return next(c for c in window.snapshot.index.copies if c.asset.kind == "freighter")


def _row(page, copy) -> str:
    return next(i for i, c in page.rows.items() if c == copy)


def test_edit_freighter_is_first_on_its_menu_and_rename_is_in_it(window):
    page = window.show("assets")
    page.refresh()
    copy = _freighter(window)
    entries = _entries(page.row_menu(_row(page, copy), ""))
    assert entries[0] == (ENTRY, "normal")
    assert "Rename..." not in [label.split(": ")[0] for label, _s in entries]


def test_the_menu_entry_and_a_double_click_open_the_window_and_hold_its_change(window,
                                                                              monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or True)
    seen = []

    def chosen(app, fr, shown, data, draw=None):
        seen.append((fr.name, fr.cls, shown))
        return fe.Wanted(cls="C")
    monkeypatch.setattr(editfreighter, "dialog", chosen)
    page = window.show("assets")
    page.refresh()
    copy = _freighter(window)
    page.tree.selection_set(_row(page, copy))
    with testing.game_closed():
        page._open_selected()                   # what its double-click does
    assert seen == [("Ark", "S", "Ark")] and len(window.held) == 1
    assert asked and asked[0].startswith("Make it C class? " + fe.UNTESTED)
    root = writer.root_now(window.held, copy.place)
    for f in fe.FIELDS:
        assert api.get(root, "BaseContext", "PlayerStateData", f, "Class",
                       "InventoryClass") == "C"
    assert window.held.changes[0].what == "edit freighter 'Ark': class C"


def test_while_the_game_runs_a_double_click_opens_its_inventory_saying_why(window, monkeypatch):
    monkeypatch.setattr(editfreighter, "dialog", lambda *a, **k: pytest.fail("opened"))
    page = window.show("assets")
    page.refresh()
    page.tree.selection_set(_row(page, _freighter(window)))
    monkeypatch.setattr(type(window), "read_only", property(lambda self: True))
    page._open_selected()                   # what its double-click does
    assert window.current == "inventories"
    assert "Its inventory is shown instead" in window.status_text.get()


def _drive(app, steps, every=60):
    def go():
        win = next((w for w in app.winfo_children() if isinstance(w, tk.Toplevel)
                    and hasattr(w, "parts")), None)
        if win is None:
            app.after(every, go)
            return
        steps(win)
    app.after(every, go)


def test_the_window_shows_its_stats_and_a_class_chosen_rolls_them(window):
    data = window.snapshot.data
    fr = fe.read(writer.root_now(window.held, _freighter(window).place), "base", data)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["before"] = {sid: first for sid, (_v, _w, first) in parts["stats"].items()}
        parts["class"].current(0)                   # C class
        fire(parts["class"], "<<ComboboxSelected>>")
        seen["after"] = {sid: first for sid, (_v, _w, first) in parts["stats"].items()}
        seen["note"] = parts["class_note"].cget("text")
        parts["name_box"].delete(0, "end")
        parts["name_box"].insert(0, "Haven")
        parts["change"].invoke()
    _drive(window, steps)
    got = editfreighter.dialog(window, fr, "Ark", data)
    assert seen["before"] == {"FREI_HYPERDRIVE": "75", "FREI_FLEET": "55"}
    assert seen["after"] == {"FREI_HYPERDRIVE": editfreighter._shown(ROLLS["C"][0]),
                             "FREI_FLEET": editfreighter._shown(ROLLS["C"][1])}
    assert seen["note"].startswith("The game itself gives a C-class freighter 1 supercharged "
                                   "slot; it keeps its 4")
    assert got == fe.Wanted(name="Haven", cls="C", stats={})


def test_a_stat_below_its_roll_is_marked_and_cancel_keeps_nothing(window):
    data = window.snapshot.data
    fr = fe.read(writer.root_now(window.held, _freighter(window).place), "base", data)
    seen = {}

    def steps(win):
        var, warn, _f = win.parts["stats"]["FREI_HYPERDRIVE"]
        var.set("65")
        seen["low"] = warn.cget("text")
        var.set("999")
        seen["high"] = warn.cget("text")
        var.set("lots")
        win.parts["change"].invoke()
        seen["open"] = bool(win.winfo_exists())
        win.parts["cancel"].invoke()
    _drive(window, steps)
    assert editfreighter.dialog(window, fr, "Ark", data) is None
    assert seen["low"].startswith("below its seed's roll (70.7)")
    assert seen["high"].startswith("outside its class's range")
    assert seen["open"]


def test_change_is_greyed_until_something_differs(window):
    """GGF 2026-12-29: greyed when it cannot do anything; on once a value differs."""
    data = window.snapshot.data
    fr = fe.read(writer.root_now(window.held, _freighter(window).place), "base", data)
    seen = {}

    def steps(win):
        parts = win.parts
        seen["start"] = parts["change"].instate(["disabled"])
        parts["name_box"].insert("end", "x")
        seen["named"] = parts["change"].instate(["disabled"])
        parts["name_box"].delete(len(parts["name_box"].get()) - 1, "end")
        seen["back"] = parts["change"].instate(["disabled"])
        var, _w, _f = parts["stats"]["FREI_FLEET"]
        var.set("lots")                             # not a number: on, to say why
        seen["typo"] = parts["change"].instate(["disabled"])
        parts["cancel"].invoke()
    _drive(window, steps)
    assert editfreighter.dialog(window, fr, "Ark", data) is None
    assert seen == {"start": True, "named": False, "back": True, "typo": False}
