"""What a change not applied yet takes away is shown struck through, with its dot, until the
change is applied (taking a place off the teleporter list used to make its line disappear
and leave a red dot next to an item that never changed). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import held
from nms_savecraft.gui import dots

from .test_freighter_copy import address
from .test_gui import pump, save


def test_a_removal_marks_no_row_that_takes_its_place():
    """The dot of a removal is the removed row's; the next one, now at that place, is not
    marked. The save still is."""
    from nms_save_vault.core import api
    where = ("BaseContext", "PlayerStateData", "TeleportEndpoints", 0)
    marks = list(held._marks([api.Remove(where)]))
    assert marks == [(held.GONE, *where)]
    found = dots.Marks.__new__(dots.Marks)
    found.newest, found.older = {("place", marks[0])}, set()
    assert found.of("place", where) is None
    assert found.of("place") == dots.NEW


def _ports(name):
    root = save(name)
    root["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = [
        {"UniverseAddress": address(9), "TeleporterType": "Base", "Name": "Alpha",
         "Position": [1.0, 2.0, 3.0]},
        {"UniverseAddress": address(7), "TeleporterType": "Base", "Name": "Beta",
         "Position": [4.0, 5.0, 6.0]},
        {"UniverseAddress": address(5), "TeleporterType": "Base", "Name": "Gamma",
         "Position": [7.0, 8.0, 9.0]}]
    return root


@pytest.fixture
def ports_app(tmp_path):
    tk = pytest.importorskip("tkinter")
    import time

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_gamedata import build_root
    from .test_gui import close, open_app
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _ports("Main"), name="Main", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        yield window
        close(window)


def _location_rows(page):
    out = {}
    for iid in page.tree.get_children():
        values = page.tree.item(iid, "values")
        out[values[0]] = (iid, page.tree.item(iid, "tags"), str(page.tree.item(iid, "image")))
    return out


def test_a_location_taken_off_the_list_is_struck_through_with_its_dot_until_applied(
        ports_app):
    from nms_savecraft.gui import actions, pages_assets
    app = ports_app
    page = app.show("assets")
    page.kind = None
    alpha = next(c for c in app.snapshot.index.copies if c.asset.name == "Alpha")
    first = app.snapshot
    actions.forget_location(app, alpha)
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    app.update()
    rows = _location_rows(page)
    assert "Alpha" in rows and "Beta" in rows
    _iid, tags, image = rows["Alpha"]
    assert pages_assets.GONE in tags and image                  # struck through, its dot
    _iid, tags, image = rows["Beta"]
    assert pages_assets.GONE not in tags and not image.strip("( )'")   # untouched: no dot
    assert rows["Alpha"][0] not in page.rows                    # nothing to act on
    page.tree.selection_set([rows["Alpha"][0]])
    app.update()
    words = " ".join(str(w.cget("text")) for w in page.detail.winfo_children()
                     if hasattr(w, "cget") and "text" in w.keys())
    assert "goes when you apply" in words
    app.held.clear()                                            # Discard: it is back as it was
    app.on_held()
    app.stale = True
    second = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not second and not app._loading)
    page = app.show("assets")
    app.update()
    assert pages_assets.GONE not in _location_rows(page)["Alpha"][1]


def test_what_was_taken_out_keeps_its_place_through_later_changes():
    """Where a row taken out stands is the place of what follows it, moved by the changes
    made after it; what followed it taken out too leaves it before the next one."""
    from nms_save_vault.core import api
    ports = ("BaseContext", "PlayerStateData", "TeleportEndpoints")
    assert held._gap_shifted(ports + (1,), [api.Remove(ports + (1,))]) == ports + (1,)
    assert held._gap_shifted(ports + (1,), [api.Remove(ports + (0,))]) == ports + (0,)
    assert held._gap_shifted(ports + (1,), [api.Remove(ports + (2,))]) == ports + (1,)
    assert held._gap_shifted(ports + (1,), [api.Insert(ports, 0, "{}")]) == ports + (2,)
    assert held._gap_shifted(ports + (1,), [api.Insert(ports, 2, "{}")]) == ports + (1,)
    inner = ("BaseContext", "PlayerStateData", "Bases", 3, "Objects")
    assert held._gap_shifted(inner + (1,), [api.Remove(inner[:-1])]) is None
    assert held._gap_shifted(inner + (1,), [api.Remove(inner[:-2] + (0,))]) == (
        "BaseContext", "PlayerStateData", "Bases", 2, "Objects", 1)


def _order(page):
    """The location rows top to bottom: (name, struck through)."""
    from nms_savecraft.gui import pages_assets
    out = []
    for iid in page.tree.get_children():
        name = page.tree.item(iid, "values")[0]
        if name in ("Alpha", "Beta", "Gamma"):
            out.append((name, pages_assets.GONE in page.tree.item(iid, "tags")))
    return out


def _forget(app, *names):
    from nms_savecraft.gui import actions
    for name in names:
        c = next(c for c in app.snapshot.index.copies if c.asset.name == name)
        first = app.snapshot
        actions.forget_location(app, c)
        assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    page.kind = None
    page.refresh()
    app.update()
    return page


@pytest.mark.parametrize("names, shown", [
    (("Beta",), [("Alpha", False), ("Beta", True), ("Gamma", False)]),
    (("Gamma", "Alpha"), [("Alpha", True), ("Beta", False), ("Gamma", True)]),
    (("Beta", "Gamma"), [("Alpha", False), ("Beta", True), ("Gamma", True)]),
    (("Gamma", "Beta"), [("Alpha", False), ("Beta", True), ("Gamma", True)]),
    (("Beta", "Alpha"), [("Alpha", True), ("Beta", True), ("Gamma", False)]),
])
def test_a_row_taken_out_is_struck_through_where_it_stood(ports_app, names, shown):
    """Taking a place off the teleporter list used to make the line disappear: it was put
    at the foot of the list, under every other row."""
    assert _order(_forget(ports_app, *names)) == shown
