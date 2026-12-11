"""A page's save list: its platform ticks and its order (ticks to show or hide Steam, Xbox and
GOG saves; a tick to sort the save box by name); each page its own, kept for the next start.
Made-up saves."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tkinter import ttk

from nms_savecraft.gui import savelist
from nms_savecraft.saveindex import Place

from .test_gog_saves import two, window  # noqa: F401 - the fixtures

PAGES = ("inventories", "outfits", "rewards", "shipslots", "history", "saves")


def _save(folder, platform, slot, name):
    return SimpleNamespace(place=Place(Path(folder), platform, slot, "A"),
                           member=SimpleNamespace(save_name=name))


def _keep(app):
    kept = []
    app.keep_settings = lambda s: (kept.append(s), setattr(app, "settings", s))
    return kept


def test_shown_leaves_out_the_platforms_unticked_and_sorts_by_name_when_asked(window):
    saves = [_save("x/st_1", "steam", 2, "beta"), _save("y/DefaultUser", "steam", 1, "Alpha"),
             _save("z/wgs", "xbox", 3, "gamma")]
    f = savelist.SaveFilter(window, "test", lambda: None)
    assert [s.member.save_name for s in f.shown(saves)] == ["beta", "Alpha", "gamma"]
    f.platforms["xbox"].set(False)
    f.by_name.set(True)
    assert [s.member.save_name for s in f.shown(saves)] == ["Alpha", "beta"]
    f.platforms["steam"].set(False)
    f.platforms["gog"].set(False)
    f.platforms["xbox"].set(True)
    assert [s.member.save_name for s in f.shown(saves)] == ["gamma"]


def _ticks(page):
    found, todo = {}, [page]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, ttk.Checkbutton):
            found[str(w.cget("text"))] = w
    return found


def _box_values(page):
    box = getattr(page, "save_box", None) or getattr(page, "box", None)
    return list(box.cget("values"))


def test_every_page_with_a_save_list_has_the_ticks(window):
    for name in PAGES:
        page = window.show(name)
        window.update()
        ticks = _ticks(page)
        assert {"Steam", "Xbox", "GOG"} <= set(ticks), (name, sorted(ticks))
        if name != "saves":                             # its headings sort it
            assert "Sort by name" in ticks, (name, sorted(ticks))


def test_unticking_gog_on_one_page_hides_its_saves_there_alone_and_is_kept(window):
    kept = _keep(window)
    for name in PAGES:
        window.show(name)
        window.update()
    page = window.show("inventories")
    window.update()
    assert any("[G" in v for v in _box_values(page))
    _ticks(page)["GOG"].invoke()
    window.update()
    assert not any("[G" in v for v in _box_values(page))
    assert json.loads(kept[-1].save_lists)["inventories"]["hidden"] == ["gog"]
    for name in ("outfits", "shipslots", "history"):        # their own: unchanged
        other = window.show(name)
        window.update()
        assert _ticks(other)["GOG"].instate(["selected"]), name
        assert any("[G" in v for v in _box_values(other)), (name, _box_values(other))
    saves = window.show("saves")
    window.update()
    assert any(str(saves.tree.set(i, "platform")).startswith("GOG")
               for i in saves.tree.get_children())
    # kept: a page made again starts as it was left
    again = savelist.SaveFilter(window, "inventories", lambda: None)
    assert again.hidden() == {"gog"}
    assert savelist.SaveFilter(window, "outfits", lambda: None).hidden() == set()


def test_sort_by_name_orders_that_page_s_box_alone(window):
    _keep(window)
    page = window.show("shipslots")
    window.update()
    _ticks(page)["Sort by name"].invoke()
    window.update()
    values = _box_values(page)
    names = [v.rsplit("[", 1)[0].strip().casefold() for v in values]
    assert names == sorted(names), values
    assert not _ticks(window.show("outfits"))["Sort by name"].instate(["selected"])
