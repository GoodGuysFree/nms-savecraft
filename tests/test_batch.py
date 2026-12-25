"""A command that holds several changes checks each save once before them and refreshes the
window once after them, never per change (GGF 2026-12-24: "all checks that can be done ahead
of time up front, never inside the loop; similarly for things after, like redraw")."""
from __future__ import annotations

from nms_savecraft import edits, writer
from nms_savecraft.gui import actions

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures


def test_a_batch_checks_each_save_once_and_refreshes_once(editable, monkeypatch):
    app, _asked, _live = editable
    ships = [c for c in app.snapshot.index.copies if c.asset.kind == "ship"]
    place = ships[0].place
    counts = {"held": 0, "reload": 0, "scan": 0, "ready": 0}
    on_held, reload = app.on_held, app.reload
    monkeypatch.setattr(app, "on_held", lambda: counts.__setitem__("held", counts["held"] + 1)
                        or on_held())
    monkeypatch.setattr(app, "reload", lambda **k: counts.__setitem__(
        "reload", counts["reload"] + 1) or reload(**k))
    member, ready = writer.current_member, writer.readiness
    monkeypatch.setattr(writer, "current_member", lambda p, *a: counts.__setitem__(
        "scan", counts["scan"] + 1) or member(p, *a))
    monkeypatch.setattr(writer, "readiness", lambda *a: counts.__setitem__(
        "ready", counts["ready"] + 1) or ready(*a))
    with actions.batch(app):
        for name in ("Heron", "Kite", "Swift"):
            assert actions.run_edit(app, place,
                                    lambda r, n=name: edits.rename(r, ships[0].asset, n))
        assert counts["held"] == 0 and counts["reload"] == 0     # nothing refreshed yet
    assert counts["held"] == 1 and counts["reload"] == 1
    # judged once; its slot looked up once for the checks (and once more by the first change,
    # read from disk: the later ones are made from the held save)
    assert counts["ready"] == 1 and counts["scan"] <= 2
    assert len(app.held) == 3
    assert pump(app, lambda: not app._loading)


def test_alone_a_change_refreshes_at_once(editable, monkeypatch):
    app, _asked, _live = editable
    ship = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    seen = []
    on_held = app.on_held
    monkeypatch.setattr(app, "on_held", lambda: seen.append(1) or on_held())
    assert actions.run_edit(app, ship.place, lambda r: edits.rename(r, ship.asset, "Heron"))
    assert seen == [1]
