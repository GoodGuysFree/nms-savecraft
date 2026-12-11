"""The Inventories page's save list sorts by name or by slot, as the "which save?" lists do: one
Sort by name tick beside it, the same setting as theirs (saves_by_name), kept for the next start.
Made-up saves; no real dialog."""
from __future__ import annotations

from dataclasses import replace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config

from .test_gui import app, build_root, save  # noqa: F401 - the fixtures


@pytest.fixture
def world(tmp_path):
    """Names in the other order from the slots: slot 1 is Zulu, slot 2 Alpha."""
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Zulu"), name="Zulu", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Alpha"), name="Alpha", saved_at=1_790_000_100)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    return live, settings, tmp_path / "cache"


def _names(page):
    return [page.places[k].member.save_name for k in page.box.cget("values")]


def _slots(page):
    return [page.places[k].place.slot for k in page.box.cget("values")]


def _page(app, by_name: bool):
    app.settings = replace(app.settings, saves_by_name="1" if by_name else "")
    page = app.show("inventories")
    page.by_name.set(by_name)
    page._resort()
    app.update()
    return page


def test_by_slot_unless_asked(app, monkeypatch):
    monkeypatch.setattr(config, "save", lambda s: None)
    page = _page(app, False)
    assert _slots(page) == [1, 2] and _names(page) == ["Zulu", "Alpha"]


def test_sort_by_name_orders_the_list_by_name_and_keeps_the_save_shown(app, monkeypatch):
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    page = _page(app, False)
    shown = page.places[page.save.get()].place
    page.by_name.set(True)
    page._resort()
    assert _names(page) == ["Alpha", "Zulu"]
    assert page.places[page.save.get()].place == shown
    # kept for the next start, as this page's own (each page has its own stored state)
    import json
    assert kept and json.loads(kept[-1].save_lists)["inventories"]["by_name"] is True


def test_the_tick_starts_as_the_setting_says(app, monkeypatch):
    monkeypatch.setattr(config, "save", lambda s: None)
    app.settings = replace(app.settings, saves_by_name="1")
    from nms_savecraft.gui.pages_inventory import InventoriesPage
    again = InventoriesPage(app.content, app)
    try:
        assert again.by_name.get() is True
    finally:
        again.destroy()


def test_the_tick_is_shown_whole_however_narrow_the_list_is(app, monkeypatch):
    """The Sort by name option was missing: packed after the
    save box, which takes the room, a narrow list pane left it none."""
    monkeypatch.setattr(config, "save", lambda s: None)
    page = app.show("inventories")
    app.deiconify()
    app.geometry("1400x700")
    app.update()
    tick = page.by_name_box
    from tkinter import ttk
    body = next(w for w in page.winfo_children() if isinstance(w, ttk.PanedWindow))
    left = app.nametowidget(body.panes()[0])
    # the divider dragged left of what the pane asks for (the list itself cut, as once seen)
    body.sashpos(0, left.winfo_reqwidth() - tick.winfo_reqwidth())
    app.update()
    assert tick.winfo_ismapped()
    assert tick.winfo_width() >= tick.winfo_reqwidth()
    app.withdraw()
