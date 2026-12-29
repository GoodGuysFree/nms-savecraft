"""Buttons and ticks greyed while they could do nothing (GGF 2026-12-29: "Grey them out when
irrelevant"), and on again as soon as they could act: a page's Steam, Xbox and GOG ticks while
no save of that platform is on this machine, looked at again with each read of the saves; the
Storage page's Put back an older storage... while the vault keeps no older copy. (Inventories'
tools, Unlock purple systems and Settings' Clear already followed what they act on:
test_greyed_buttons, test_unlock_purple.) Made-up saves."""
from __future__ import annotations

import dataclasses
from pathlib import Path
from tkinter import ttk

from nms_savecraft import present
from nms_savecraft.gui import itemactions, pages_storage
from nms_savecraft.gui import app as app_module

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _ticks(app) -> dict[str, list[ttk.Checkbutton]]:
    """Every platform tick the window registered, by platform."""
    out: dict[str, list] = {}
    for box, platform in app._platform_boxes:
        out.setdefault(platform, []).append(box)
    return out


def _off(box) -> bool:
    return bool(box.instate(["disabled"]))


def _build_all_pages(app) -> None:
    for key, _label, _cls in app.page_defs:
        app.page(key)
    app.update()


def test_a_platform_with_no_save_here_is_greyed_on_every_page(app):
    """The made-up saves are Steam's only: Steam's ticks on, Xbox's and GOG's greyed, saying
    why, on the Assets page and every page with a save list."""
    _build_all_pages(app)
    ticks = _ticks(app)
    assert set(ticks) == {"steam", "xbox", "gog"}
    assert len(ticks["gog"]) >= 5                       # Assets and the save-list pages
    assert not any(_off(b) for b in ticks["steam"])
    for platform in ("xbox", "gog"):
        for box in ticks[platform]:
            assert _off(box)
            assert itemactions.tip_of(box) == app_module.NO_PLATFORM.format(
                present.PLATFORM_NAMES[platform])
    assert all(itemactions.tip_of(b) == "" for b in ticks["steam"])


def test_a_platform_s_saves_coming_turn_its_ticks_on_and_going_grey_them_again(app):
    _build_all_pages(app)
    snap = app.snapshot
    first = snap.saves[0]
    gog = dataclasses.replace(first, place=dataclasses.replace(
        first.place, folder=str(Path(first.place.folder).parent / present.GOG_FOLDER)))
    app.snapshot = dataclasses.replace(snap, saves=snap.saves + (gog,))
    app.platforms_changed()
    ticks = _ticks(app)
    assert not any(_off(b) for b in ticks["gog"])
    assert all(_off(b) for b in ticks["xbox"])
    app.snapshot = snap
    app.platforms_changed()
    assert all(_off(b) for b in ticks["gog"])


def test_every_read_of_the_saves_looks_at_the_platforms_again(app, monkeypatch):
    seen = []
    real = app.platforms_changed
    monkeypatch.setattr(app, "platforms_changed", lambda: (seen.append(1), real()))
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert seen


def test_a_page_made_after_the_read_starts_right(app):
    """A page built on first showing takes the platforms as they are, not all on."""
    box = ttk.Checkbutton(app, text="GOG")
    app.follow_platform(box, "gog")
    assert _off(box)
    box2 = ttk.Checkbutton(app, text="Steam")
    app.follow_platform(box2, "steam")
    assert not _off(box2)


def test_before_the_first_read_nothing_is_greyed(app, monkeypatch):
    monkeypatch.setattr(app, "snapshot", None)
    box = ttk.Checkbutton(app, text="Xbox")
    app.follow_platform(box, "xbox")
    assert not _off(box)


# --- Put back an older storage... ---------------------------------------------------------

def test_put_back_an_older_storage_waits_for_an_older_copy(app, monkeypatch):
    copies: list = []
    monkeypatch.setattr(pages_storage.actions.api, "storage_copies", lambda vault: list(copies))
    page = app.show("storage")
    page.refresh()
    assert _off(page.restore_btn)
    assert itemactions.tip_of(page.restore_btn) == pages_storage.NO_OLDER
    copies.append(object())                             # a full backup made one
    page.on_show()                                      # looked at again as it shows
    assert not _off(page.restore_btn)
    assert itemactions.tip_of(page.restore_btn) == ""


def test_put_back_stays_on_when_the_copies_cannot_be_told(app, monkeypatch):
    """Not known (the vault cannot be read now): on, and the button says why when pressed."""
    def boom(vault):
        raise OSError("the vault is on a drive not plugged in")
    monkeypatch.setattr(pages_storage.actions.api, "storage_copies", boom)
    page = app.show("storage")
    page.refresh()
    assert not _off(page.restore_btn)
