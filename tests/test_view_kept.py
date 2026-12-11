"""What the user set the view to stays: the Assets page's One row per
asset, Steam and Xbox ticks are kept for the next start; and one Clear sort button puts the
shown page's lists back in the order they came in. Made-up saves; no real dialog opens."""
from __future__ import annotations

from nms_savecraft import config
from nms_savecraft.gui import widgets
from nms_savecraft.gui.pages_assets import AssetsPage

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_the_assets_ticks_are_kept_for_the_next_start(app, monkeypatch):
    page = app.pages["assets"]
    page.one_per_asset.set(True)
    page.platforms["xbox"].set(False)
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert (kept[-1].one_row, kept[-1].hidden) == ("1", "xbox")
    app.settings = kept[-1]
    again = AssetsPage(app.content, app)
    try:
        assert again.one_per_asset.get() is True
        assert again.platforms["xbox"].get() is False and again.platforms["steam"].get() is True
    finally:
        again.destroy()


def test_untouched_ticks_keep_nothing(app, monkeypatch):
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert (kept[-1].one_row, kept[-1].hidden) == ("", "")


def _headings(tree):
    return [tree.heading(c, "text") for c in tree["columns"]]


def test_clear_sort_puts_the_shown_page_s_rows_back_as_they_came(app):
    page = app.show("saves")
    names = lambda: [page.tree.set(k, "name") for k in page.tree.get_children("")]  # noqa: E731
    before = names()
    assert len(before) == 2
    page.sorter.by("name")
    page.sorter.by("name")
    if names() == before:                                   # the other way, then
        page.sorter.by("name")
    assert names() != before
    app.clear_sort()
    assert names() == before and page.sorter.col is None
    assert not any(m in h for h in _headings(page.tree) for m in (widgets.SORT_UP, widgets.SORT_DOWN))


def test_clear_sort_on_assets_clears_the_shown_kind_s_sort_only(app):
    page = app.show("assets")
    page.show_kind("ship")
    page.sorter.by("save")
    page.show_kind("")
    page.sorter.by("name")
    app.clear_sort()
    assert page.sorter.col is None
    page.show_kind("ship")
    assert page.sorter.col == "save"                        # another kind's sort stays


def test_clear_sort_with_nothing_sorted_says_so(app):
    app.show("assets")
    app.clear_sort()
    assert "nothing is sorted" in app.status_text.get().lower()


def test_show_only_says_what_it_filters_for_in_bold_with_a_clear_filter_button(app):
    """Show only says "Currently filtering for: Base [Clear Filter]", the value in
    bold, a little further right than One row per asset."""
    page = app.show("assets")
    first = next(iter(page.rows))
    value = page.tree.set(first, "type")
    page.show_only("type", value)
    parts = page.only_bar.winfo_children()
    assert [w.cget("text") for w in parts] == ["Currently filtering for:", value, "Clear Filter"]
    assert str(parts[1].cget("font")) == str(app.f["bold"])
    assert page.only_bar.winfo_manager() == "pack"
    page.show_only("save", page.tree.set(first, "save"))            # two: each in bold
    parts = page.only_bar.winfo_children()
    assert [w.cget("text") for w in parts][1:4:2] == [value, page.tree.set(first, "save")]
    parts[-1].invoke()
    assert not page.only and not page.only_bar.winfo_manager()


def test_clear_sort_sits_with_each_page_s_own_buttons_not_in_the_top_bar(app):
    """The Clear Sort button sits next to "Show in its inventory", not near Apply All
    Changes; every page with sortable lists has its own."""
    from tkinter import ttk

    def buttons(widget):
        for w in widget.winfo_children():
            if isinstance(w, ttk.Button):
                yield w
            yield from buttons(w)
    top = app.apply_top.master
    assert not [b for b in buttons(top) if b.cget("text") == "Clear sort"]
    for key in ("assets", "items", "storage", "rewards", "saves"):
        page = app.page(key)
        mine = [b for b in buttons(page) if b.cget("text") == "Clear sort"]
        assert len(mine) == 1, key
    items = app.page("items")
    (clear,) = [b for b in buttons(items) if b.cget("text") == "Clear sort"]
    row = clear.master.pack_slaves()
    assert row[row.index(items.go) + 1] is clear              # right after "Show in its inventory"
    page = app.show("items")
    page.query.set("Oxygen")
    page.run()
    page.tree.sorter.by("name")
    clear.invoke()
    assert app.status_text.get() == "Sorted as the rows came in."


def test_the_inventories_page_s_save_is_kept_for_the_next_start(app, monkeypatch):
    """The Inventories page remembers the last save selected."""
    from nms_savecraft import storage
    from nms_savecraft.gui.pages_inventory import InventoriesPage
    page = app.show("inventories")
    app.update()
    second = next(k for k, s in page.places.items() if s.place.slot == 2)
    page.save.set(second)
    page._on_save()
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert kept[-1].inventory_save == storage.key_of(page.places[second].place)
    app.settings = kept[-1]
    again = InventoriesPage(app.content, app)
    try:
        again.on_snapshot(app.snapshot)
        again._refresh()
        assert again.places[again.save.get()].place.slot == 2
    finally:
        again.destroy()


def test_no_inventories_page_this_run_keeps_the_save_kept_before(app, monkeypatch):
    from dataclasses import replace
    app.pages.pop("inventories", None)
    app.settings = replace(app.settings, inventory_save="somewhere|7")
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert kept[-1].inventory_save == "somewhere|7"


def test_the_wheels_are_not_logged(app, caplog):
    """What the wheels sent was logged to timings.log to find the sideways wheel
    (2026-11-18); it is not wanted any more (2026-11-19). The wheels still scroll."""
    import logging
    page = app.show("assets")
    app.update()
    with caplog.at_level(logging.INFO, logger="nms_savecraft.timing"):
        page.tree.event_generate("<MouseWheel>", delta=-120)
        page.tree.event_generate("<Shift-MouseWheel>", delta=120)
        app.update()
    assert not [r for r in caplog.records if r.getMessage().startswith("wheel")]
    # the only window-wide wheel bindings are the scrolling views' (gui/scrolling.py: the card
    # and Ship slots scroll), never a logger
    for seq, name in (("<MouseWheel>", "_wheel"), ("<Shift-MouseWheel>", "_sideways")):
        bound = app.bind_all(seq)
        assert not bound or (name in bound and bound.count("\n") <= 1), (seq, bound)
    assert app.bind_class("Treeview", "<Shift-MouseWheel>")
