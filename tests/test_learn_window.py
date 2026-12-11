"""Learn from another save, by kind (not everything at once): after the other save is picked, a
window lists each kind of what it knows (technologies, products, base parts, refiner recipes, portal
glyphs, words) with how many are new; only the kinds ticked are learned. Made-up saves; no real
dialog."""
from __future__ import annotations

import tkinter as tk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft.gui import learning

from .test_gui import close, fire, open_app, pump, save
from .test_gui import world  # noqa: F401 - the fixture


@pytest.fixture(scope="module")
def root():
    for _attempt in range(3):           # Tcl's own files are now and then unread: again
        try:
            r = tk.Tk()
            break
        except tk.TclError as exc:
            if "couldn't read file" not in str(exc) and "usable" not in str(exc):
                pytest.skip(f"no display: {exc}")
    else:
        pytest.fail("Tcl could not start three times running")
    r.withdraw()
    yield r
    r.destroy()


class _App:
    p = {"bg": "#202020"}


def _window(root, counts, total=1, note="", split=True):
    win = learning.LearnWindow(root, _App(), counts, total=total,
                               question="What should this save learn from 'Main'?",
                               note=note, split=split)
    win.update_idletasks()
    return win


def _texts(win):
    return {k: str(b.cget("text")) for k, b in win.boxes.items()}


def test_each_kind_says_how_many_are_new_and_nothing_is_ticked_at_first(root):
    win = _window(root, [{"tech": 12, "parts": 3, "glyphs": 1}])
    texts = _texts(win)
    assert list(texts) == ["tech", "products", "parts", "recipes", "glyphs", "words"]
    assert texts["tech"] == "Technologies: 12 new" and texts["parts"] == "Base parts: 3 new"
    assert texts["glyphs"] == "Portal glyphs: 1 new"
    assert texts["products"] == "Products: nothing new"
    assert win.boxes["products"].instate(["disabled"]) and not win.boxes["tech"].instate(["disabled"])
    assert win.chosen() == set() and win.go.instate(["disabled"])
    win.destroy()


def test_only_the_kinds_ticked_come_back(root):
    win = _window(root, [{"tech": 12, "parts": 3, "glyphs": 1}])
    win.vars["tech"].set(True)
    win.vars["glyphs"].set(True)
    win.changed()
    assert not win.go.instate(["disabled"])
    win.go.invoke()
    assert win.result == {"tech", "glyphs"} and not win.winfo_exists()


def test_cancel_and_escape_learn_nothing(root):
    win = _window(root, [{"tech": 1}])
    win.vars["tech"].set(True)
    fire(win, "<Escape>")
    assert win.result is None and not win.winfo_exists()
    win = _window(root, [{"tech": 1}])
    win.cancel.invoke()
    assert win.result is None


def test_several_saves_say_how_many_of_them_learn_each_kind(root):
    win = _window(root, [{"tech": 2}, {"tech": 1, "words": 4}], total=3,
                  note="1 save may not be changed now and is left out.")
    texts = _texts(win)
    assert texts["tech"] == "Technologies: new to 2 of the 3 saves"
    assert texts["words"] == "Words: new to 1 of the 3 saves"
    assert texts["recipes"] == "Refiner recipes: nothing new"
    assert "left out" in str(win.note.cget("text"))
    win.destroy()


def test_with_no_game_data_products_and_base_parts_are_one_kind(root):
    win = _window(root, [{"products": 5}], split=False)
    texts = _texts(win)
    assert "parts" not in texts and texts["products"] == "Products and base parts: 5 new"
    win.destroy()


# --- the Saves page flow --------------------------------------------------------------------

def _saves(live, techs, recipes=None):
    for slot_no, tech in techs.items():
        r = save(f"S{slot_no}")
        psd = r["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"] = tech, []
        psd["KnownRefinerRecipes"] = (recipes or {}).get(slot_no, [])
        testing.write_steam_save(live, slot_no, r, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)


def _app(world, tmp_path):
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                      watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def test_a_save_learns_only_the_kinds_ticked_and_no_other_question(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live = world[0]
    _saves(live, {1: ["^A", "^B"], 2: []}, recipes={1: ["^R1"]})
    offered, asked = [], []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k)) or {"recipes"})
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append(a[1]) or True)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.learn_from(window, by_slot[2])
            counts, k = offered[0]
            assert counts == [{"tech": 2, "recipes": 1}] and k["total"] == 1
            assert "'S1'" in k["question"]
            assert change is not None and len(window.held) == 1
            assert asked == []                          # the window was the question
            from .test_gui import applied
            applied(window)
            psd = api.get(api.read_member(api.scan_save_dir(live).slots[2].newest).root,
                          "BaseContext", "PlayerStateData")
            assert api.items(psd, "KnownRefinerRecipes") == ["^R1"]
            assert api.items(psd, "KnownTech") == []                 # not ticked: not learned
        finally:
            close(window)


def test_closing_the_window_learns_nothing(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    _saves(world[0], {1: ["^A"], 2: []})
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions, "choose_kinds", lambda *a, **k: None)
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            assert actions.learn_from(window, by_slot[2]) is None and not window.held
        finally:
            close(window)


def test_all_my_other_saves_by_kind(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    _saves(world[0], {1: ["^A"], 2: ["^B"], 3: []}, recipes={2: ["^R1"]})
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # All my other saves
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k)) or {"tech"})
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.learn_from(window, by_slot[3])
            counts, k = offered[0]
            assert counts == [{"tech": 2, "recipes": 1}] and "other saves" in k["question"]
            assert change is not None and change.what == "learn what my other saves know"
        finally:
            close(window)


def test_several_saves_learn_the_kinds_ticked_each_its_own_change(world, tmp_path, monkeypatch):
    """One save into three: the window says how many of the three learn each kind; a save with
    nothing new of the kinds ticked gets no change."""
    from nms_savecraft.gui import actions
    _saves(world[0], {1: ["^A"], 2: [], 3: ["^A"], 4: []}, recipes={1: ["^R1"], 3: ["^R1"]})
    offered = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)                # slot 1
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered.append(
        (counts, k)) or {"recipes"})
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.learn_from(window, [by_slot[2], by_slot[3], by_slot[4]])
            counts, k = offered[0]
            assert k["total"] == 3 and sorted(map(sorted, counts)) == [["recipes", "tech"],
                                                                       ["recipes", "tech"]]
            assert len(window.held) == 2                      # slots 2 and 4; 3 knows R1
        finally:
            close(window)


def test_no_window_when_there_is_nothing_new(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    _saves(world[0], {1: ["^A"], 2: ["^A"]})
    told = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        window = _app(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            assert actions.learn_from(window, by_slot[2]) is None
            assert any("knows everything" in t for t in told), told
        finally:
            close(window)
