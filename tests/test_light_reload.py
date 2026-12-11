"""A change held is shown without reading the vault's history again (a drag used
to take 7.5 s to show; reading the history again after it took 3.7 of them on a real vault). A
held change writes nothing: neither the vault nor the past changes moved, so the window's
last read of them is kept. Made-up saves; no real dialog opens."""
from __future__ import annotations

from nms_savecraft import assets
from nms_savecraft.gui import loader

from .test_gui import app, editable, pump, world  # noqa: F401 - the fixtures


def test_a_light_read_keeps_the_vault_history_and_the_past_changes(world, monkeypatch):
    live, settings, cache = world
    read = []

    def history(vault_root, playthroughs, cache_dir, states, progress, systems=None, **_kw):
        read.append(1)
        states[("p", "base", "ship", "k")] = {"a state"}
        if systems is not None:                             # each version's systems
            systems["p"].append({"visited": {"base": [1]}, "current": {}, "evidence": [],
                                  "names": []})
        return assets.VAULT_READ
    monkeypatch.setattr(assets, "_read_history", history)
    first = loader.load(settings, cache, folders=[live], history=True)
    assert read == [1] and first.index.vault == assets.VAULT_READ
    again = loader.load(settings, cache, folders=[live], history=True, earlier=first)
    assert read == [1]                                      # not read again
    assert again.index.vault == assets.VAULT_READ
    assert again.index._states is first.index._states
    assert again.index.systems is first.index.systems and first.index.systems["p"]
    assert again.change_states is first.change_states
    assert again.live is not first.live                     # the saves are read again
    full = loader.load(settings, cache, folders=[live], history=True)
    assert read == [1, 1]                                   # a full read reads it


def test_a_light_read_reads_the_history_when_the_last_read_had_none(world, monkeypatch):
    live, settings, cache = world
    read = []
    monkeypatch.setattr(assets, "_read_history",
                        lambda *a, **kw: read.append(1) or assets.VAULT_READ)
    first = loader.load(settings, cache, folders=[live], history=False)
    loader.load(settings, cache, folders=[live], history=True, earlier=first)
    assert read == [1]


def test_the_window_reads_lightly_after_a_change_is_held(editable, monkeypatch):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    asked = []
    real = app.reload

    def reload(light=False):
        asked.append(light)
        real(light=light)
    monkeypatch.setattr(app, "reload", reload)
    c = page.container
    stack = next(s for s in c.slots if s.item and s.kind != "Technology")
    taken = {(s.x, s.y) for s in c.slots if s.item}
    free = next(v for v in c.valid if v not in taken)
    from nms_savecraft import inventory_edits as ie
    ref = page._ref(stack)
    assert page._edit(lambda root: ie.move(root, ref, *free)) is not None
    assert asked and asked[-1] is True


def test_the_window_passes_its_last_read_to_a_light_read_only(app, monkeypatch):
    seen = []
    real = loader.load

    def load(*a, **kw):
        seen.append(kw.get("earlier"))
        return real(*a, **kw)
    monkeypatch.setattr(loader, "load", load)
    before = app.snapshot
    app.reload(light=True)
    assert pump(app, lambda: not app._loading)
    app.reload()
    assert pump(app, lambda: not app._loading)
    assert seen[0] is before and seen[-1] is None
