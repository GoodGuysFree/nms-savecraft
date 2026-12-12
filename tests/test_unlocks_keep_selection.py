"""The Unlocks page keeps the line chosen in view: after a change of filter or sort the
selected line stays selected and visible, the list scrolled to show it, unless the new filter
removes it from the lines shown. And Settings' Look says "As System": Savecraft
runs on Linux too. Made-up saves, account file and game data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from .test_gui import close
from .test_unlock_rewards import _row, _window, world  # noqa: F401 - the fixture


@pytest.fixture
def page(world, tmp_path, monkeypatch):  # noqa: F811
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            seen = []
            real = page.tree.see
            monkeypatch.setattr(page.tree, "see", lambda iid: (seen.append(iid), real(iid)))
            page.seen = seen
            yield page
        finally:
            close(window)


def _chosen_name(page):
    sel = page.tree.selection()
    return [page.tree.set(i, "name") for i in sel]


def _pick(page, name):
    row = _row(page, name)
    page.tree.selection_set([row])
    page.seen.clear()
    return page.shown[int(row[1:])]


def test_a_filter_that_keeps_the_line_keeps_it_chosen_and_in_view(page):
    reward = _pick(page, "Metal Plating")
    page.kinds.selection_set(reward.kind)       # its kind picked on the left
    page.update()
    assert _chosen_name(page) == ["Metal Plating"]
    assert page.seen and page.tree.set(page.seen[-1], "name") == "Metal Plating"


def test_not_unlocked_keeps_a_locked_line_chosen_and_in_view(page):
    reward = _pick(page, "Metal Plating")
    assert not reward.unlocked
    page._only_status("Not unlocked for the account")
    assert _chosen_name(page) == ["Metal Plating"]
    assert page.tree.set(page.seen[-1], "name") == "Metal Plating"


def test_a_filter_that_hides_the_line_leaves_nothing_chosen(page):
    reward = _pick(page, "Metal Plating")
    other = next(k for k in page.kinds.get_children()
                 if k != "all" and not k.startswith("group/") and k != reward.kind)
    page.kinds.selection_set(other)
    page.update()
    assert _chosen_name(page) == [] and page.seen == []


def test_a_sort_keeps_the_line_chosen_and_in_view(page):
    _pick(page, "Metal Plating")
    page.tree.sorter.by("name")
    page.tree.sorter.by("name")                     # and the other way
    assert _chosen_name(page) == ["Metal Plating"]
    assert page.seen and page.tree.set(page.seen[-1], "name") == "Metal Plating"


def test_settings_look_says_as_system(page):
    from tkinter import ttk
    settings = page.app.show("settings")
    texts = []
    todo = [settings]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, ttk.Radiobutton):
            texts.append(w.cget("text"))
    assert "As System" in texts and "As Windows" not in texts
