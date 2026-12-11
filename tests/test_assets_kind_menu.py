"""The Assets page's right-click menus offer Import (a beta tester exported a ship and could
not find Import). A kind's menu: "Filter only this kind", "Show only other
kinds", and "Import from a file..." for a kind a file can hold; every row's menu: "Import from a
file..." too. Made-up saves; no real dialog opens."""
from __future__ import annotations

from nms_savecraft import present
from nms_savecraft.gui import actions

from .test_gui import editable, world  # noqa: F401 - the fixtures

IMPORT = "Import from a file..."


def _labels(menu):
    end = menu.index("end")
    return [menu.entrycget(i, "label") for i in range(end + 1)
            if menu.type(i) != "separator"] if end is not None else []


def _invoke(menu, label):
    end = menu.index("end")
    menu.invoke(next(i for i in range(end + 1)
                     if menu.type(i) != "separator" and menu.entrycget(i, "label") == label))


def _page(window):
    page = window.show("assets")
    window.update()
    return page


def test_a_kind_s_menu_filters_it_shows_the_others_and_imports(editable, monkeypatch):
    window, _asked, _live = editable
    page = _page(window)
    page.kinds.insert("", "end", iid="freighter", values=("Freighters", "1"))   # another kind
    menu = page.kind_menu("ship")
    assert _labels(menu) == ["Filter only this kind", "Show only other kinds", IMPORT]
    _invoke(menu, "Show only other kinds")
    window.update()
    assert set(page.kinds.selection()) == {k for k in page.kinds.get_children()
                                           if k not in ("all", "ship")}
    _invoke(page.kind_menu("ship"), "Filter only this kind")
    window.update()
    assert page.kinds.selection() == ("ship",)
    imported = []
    monkeypatch.setattr(actions, "import_from", lambda app: imported.append(app))
    _invoke(page.kind_menu("ship"), IMPORT)
    assert imported == [window]


def test_a_kind_no_file_holds_offers_no_import(editable):
    window, _asked, _live = editable
    page = _page(window)
    page.kinds.insert("", "end", iid="freighter", values=("Freighters", "1"))
    assert IMPORT not in _labels(page.kind_menu("freighter"))
    assert IMPORT in _labels(page.kind_menu("all"))
    assert "Show only other kinds" not in _labels(page.kind_menu("all"))


def test_every_row_s_menu_imports_too(editable, monkeypatch):
    window, _asked, _live = editable
    page = _page(window)
    imported = []
    monkeypatch.setattr(actions, "import_from", lambda app: imported.append(app))
    iid = next(iter(page.rows))
    menu = page.row_menu(iid, "")
    assert IMPORT in _labels(menu)
    _invoke(menu, IMPORT)
    assert imported == [window]
    assert IMPORT in _labels(page.row_menu("", ""))     # also off the rows


def test_import_sits_right_after_export(editable):
    """Import and export are together: on a row a file
    can hold, Import from a file... comes right after Export to a file..., not in a group of
    its own further down."""
    window, _asked, _live = editable
    page = _page(window)
    iid = next(i for i, c in page.rows.items()
               if c.asset is not None and c.asset.kind in ("ship", "multitool"))
    menu = page.row_menu(iid, "")
    entries = [(menu.type(i), menu.entrycget(i, "label") if menu.type(i) != "separator" else "")
               for i in range(menu.index("end") + 1)]
    at = next(n for n, (_t, label) in enumerate(entries) if label.startswith("Export to a file"))
    assert entries[at + 1][1] == IMPORT
    assert sum(label == IMPORT for _t, label in entries) == 1


# --- regression tests ----------------------------------------------------------------------------

def _state(menu, label):
    end = menu.index("end")
    return next(menu.entrycget(i, "state") for i in range(end + 1)
                if menu.type(i) != "separator" and menu.entrycget(i, "label").startswith(label))


def test_filter_only_this_kind_lists_only_it(editable):
    window, _asked, _live = editable
    page = _page(window)
    _invoke(page.kind_menu("ship"), "Filter only this kind")
    window.update()
    assert page.kind == "ship" and page.rows
    assert {c.asset.kind for c in page.rows.values()} == {"ship"}


def test_a_location_group_s_other_kinds_leave_out_its_parent_and_itself(editable):
    window, _asked, _live = editable
    page = _page(window)
    (one, _w1), (two, _w2) = present.LOCATION_GROUPS[:2]
    page.kinds.insert("", "end", iid="location", values=("Saved locations", "2"))
    page.kinds.insert("", "end", iid=f"location/{one}", values=("    a", "1"))
    page.kinds.insert("", "end", iid=f"location/{two}", values=("    b", "1"))
    _invoke(page.kind_menu(f"location/{one}"), "Show only other kinds")
    window.update()
    assert set(page.kinds.selection()) == {"ship", f"location/{two}"}
    assert IMPORT not in _labels(page.kind_menu(f"location/{one}"))
    _invoke(page.kind_menu("location"), "Show only other kinds")
    window.update()
    assert set(page.kinds.selection()) == {"ship"}


def test_import_is_greyed_while_the_game_runs(editable):
    window, _asked, _live = editable
    page = _page(window)
    window._running = True
    try:
        assert _state(page.kind_menu("ship"), IMPORT) == "disabled"
        assert _state(page.row_menu(next(iter(page.rows)), ""), IMPORT) == "disabled"
    finally:
        window._running = False
