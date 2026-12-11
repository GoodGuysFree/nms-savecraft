"""The Assets page keeps its Group by and each kind's sort for the next start. A setting that names
a group or column this Savecraft does not have (an older or newer one wrote it) is ignored. Made-up
saves; no real dialog."""
from __future__ import annotations

from dataclasses import replace

from nms_savecraft import config
from nms_savecraft.gui.pages_assets import AssetsPage

from .test_gui import app, world  # noqa: F401 - the fixtures


def _kept(app, monkeypatch):
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    return kept[-1]


def _again(app):
    page = AssetsPage(app.content, app)
    page.on_snapshot(app.snapshot)
    return page


def test_group_by_and_sorts_are_kept_for_the_next_start(app, monkeypatch):
    page = app.show("assets")
    page.group.set("Save")
    page.refresh()
    page.show_kind("ship")
    page.sorter.by("save")
    page.show_kind("")
    page.sorter.by("name")
    page.sorter.by("name")                      # the other way
    kept = _kept(app, monkeypatch)
    assert kept.assets_group == "Save"
    app.settings = kept
    again = _again(app)
    try:
        assert again.group.get() == "Save"
        assert again.sorter.state() == page.sorter.state()          # the shown kind ("")
        again.show_kind("ship")
        assert again.sorter.col == "save"
    finally:
        again.destroy()


def test_untouched_page_keeps_nothing(app, monkeypatch):
    kept = _kept(app, monkeypatch)
    assert (kept.assets_group, kept.assets_sorts) == ("", "")


def test_a_group_or_column_unknown_here_is_ignored(app):
    app.settings = replace(app.settings, assets_group="Moon",
                           assets_sorts='{"": ["nosuch", true, 0], "ship": ["save", false, 9]}')
    again = _again(app)
    try:
        assert again.group.get() == "Nothing"
        assert again.sorter.col is None
        again.show_kind("ship")
        assert again.sorter.col == "save" and again.sorter.mode == 0
    finally:
        again.destroy()


def test_unreadable_sorts_are_ignored(app):
    app.settings = replace(app.settings, assets_sorts="{not json")
    again = _again(app)
    try:
        assert again.sorter.col is None
    finally:
        again.destroy()
