"""A list to pick a save from shows each save's game version beside its name, with an
X (too old: before 7.00) or a check mark (supported): the save pickers of the pages that show
one save, and the "into which save?" lists. No colour, marks only. Made-up saves."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import writer
from nms_savecraft.gui import actions, loader

from .test_gui import app, close, open_app, pump, save, world  # noqa: F401 - the fixtures

OK, OLD = loader.SUPPORTED_MARK, loader.TOO_OLD_MARK


def _ends(label: str, release: str, base) -> bool:
    return label.split("  (!)")[0].endswith(f"  {release} {loader.version_mark(base)}")


def test_a_save_version_is_named_by_its_release(app):
    snap = app.snapshot
    newest = max(writer.RELEASES)
    assert snap.game_release(newest) == writer.RELEASES[newest]
    assert snap.game_release(newest + 1) == f"newer than {writer.SUPPORTED}"
    assert snap.game_release(min(writer.RELEASES) - 1).startswith(("before ", "6.", "5.", "4."))
    assert snap.game_release(None) == "" and snap.game_release(0) == ""


def test_before_7_00_is_a_red_x_and_from_7_00_a_green_check():
    assert loader.version_mark(4221) == OLD
    assert loader.version_mark(4222) == OK                     # 7.00
    assert loader.version_mark(max(writer.RELEASES) + 5) == OK  # newer: changed after a warning
    assert loader.version_mark(None) == "" and loader.version_mark(0) == ""


def test_a_picker_label_ends_in_its_version_and_its_mark(app):
    snap = app.snapshot
    place = snap.live.saves[0].place
    assert snap.picker_label(place, "Old", 4200).endswith(f"  before 7.00 {OLD}")
    assert snap.picker_label(place, "New", 4236).endswith(f"  7.16 {OK}")
    assert snap.picker_label(place, "Unknown", None) == snap.save_label(place, "Unknown")
    assert snap.picker_label(place, "New", 4236) == snap.picker_label(place, "New", 4236)


@pytest.mark.parametrize("key", ["shipslots", "multitools", "companions", "outfits", "rewards"])
def test_each_page_s_save_picker_shows_the_version(app, key):
    page = app.show(key)
    app.update()
    shown = list(page.save_box.cget("values"))
    assert shown
    for s, label in zip(page.saves, shown):
        base = s.member.info.base_version
        release = app.snapshot.game_release(base)
        assert release and _ends(label, release, base), (label, release)


def test_an_into_which_save_list_shows_the_version_too(app):
    rows = actions.save_choices(app)
    assert rows
    for row, label, _why in rows:
        release = app.snapshot.game_release(row.base_version)
        assert f"  {release} {loader.version_mark(row.base_version)}" in label, (label, release)


@pytest.mark.parametrize("key", ["inventories", "history"])
def test_the_inventories_and_history_save_lists_show_the_version(app, key):
    """These two lists key their saves by the words shown."""
    page = app.show(key)
    app.update()
    for label, s in page.places.items():
        release = app.snapshot.game_release(s.member.info.base_version)
        assert release and f"  {release} " in label, (label, release)
    assert list(page.box.cget("values")) == list(page.places)
    assert page.places.get(page.save.get()) is not None         # the one shown is found


def test_learn_lists_the_version_too(app, monkeypatch):
    asked = []
    monkeypatch.setattr(actions, "choose", lambda _p, _a, _q, names, **k: asked.append(names))
    place = app.snapshot.live.saves[0].place
    with testing.game_closed():
        actions.learn_from(app, place)
    snap = app.snapshot
    releases = {snap.game_release(s.member.info.base_version) for s in snap.live.saves}
    names = [n for n in asked[0] if not n.startswith("All my other saves")]
    assert names and all(any(f"  {r} " in n for r in releases if r) for n in names), names


# --- marks only, no colour -------------------------------------------------------------------

@pytest.fixture
def ancient(world):
    """First and Second (the test game data's newest), and Ancient, from before 7.00."""
    live, settings, cache = world
    testing.write_steam_save(live, 3, save("Ancient"), name="Ancient", saved_at=1_790_000_200,
                             base_version=4200)
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        try:
            yield window
        finally:
            close(window)


@pytest.mark.parametrize("key", ["multitools", "history"])
def test_a_save_box_shows_the_marks_in_plain_words(ancient, key):
    window = ancient
    page = window.show(key)
    window.update()
    box = getattr(page, "save_box", None) or page.box
    values = list(box.cget("values"))
    old = next(i for i, v in enumerate(values) if "Ancient" in v)
    new = next(i for i, v in enumerate(values) if "First" in v)
    assert values[old].endswith(f"before 7.00 {OLD}") and values[new].endswith(OK)
    box.current(old)
    assert str(box.cget("style")) in ("", "TCombobox")            # no colour of its own
    assert not str(box.cget("postcommand"))                     # its open list is not coloured


def test_the_pick_a_save_window_shows_the_marks_uncoloured(monkeypatch):
    """actions.choose: a line with a mark is as any other; only a greyed line is grey."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    seen = {}

    def recorded(win):
        todo = [win]
        while todo:
            w = todo.pop()
            if isinstance(w, tk.Listbox):
                seen["colours"] = [str(w.itemcget(i, "foreground")) for i in range(w.size())]
            todo += w.winfo_children()
        win.after(50, win.destroy)
    monkeypatch.setattr(actions, "closes_on_escape", recorded)
    p = {"bg": "#ffffff", "fg": "#000000", "muted": "#6b6b6b", "ok": "#1e7b34",
         "danger": "#b00020"}
    try:
        actions.choose(root, SimpleNamespace(p=p), "Into which save?",
                       [f"A  [S1]  7.16 {OK}", f"B  [S2]  before 7.00 {OLD}", "Another system"],
                       ["", "save-version < 7.00 - upgrade first", ""], title="Copy")
    finally:
        root.destroy()
    assert seen["colours"] == ["", p["muted"], ""]
