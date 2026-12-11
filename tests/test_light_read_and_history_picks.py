"""Light reads and history picks, each proven by a probe that failed:
a pair of versions picked while another is compared; the cut Hovercraft offered in another
save; every copy listed twice after a light read; a slot kept of an inventory gone; a vault
change missed by a light read; a held change taken as a step back; the picked box kept with
another save; a slot damaged in an inventory without special slots. Made-up saves; no real
dialog opens."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import assets
from nms_savecraft.gui import loader

from .test_gui import app, editable, pump, world  # noqa: F401 - the fixtures


# --- the light reload -----------------------------------------------------------------------

def test_light_read_lists_each_live_copy_once(world, monkeypatch):
    """loader.load(earlier=...) rebuilds the index with dataclasses.replace: every copy must
    still be listed once by everywhere() (the asset card's Every copy window)."""
    live, settings, cache = world
    monkeypatch.setattr(assets, "_read_history", lambda *a, **kw: assets.VAULT_READ)
    first = loader.load(settings, cache, folders=[live], history=True)
    c = first.index.copies[0]
    full = len(first.index.everywhere(c))
    again = loader.load(settings, cache, folders=[live], history=True, earlier=first)
    c2 = next(x for x in again.index.copies if x.identity == c.identity)
    assert len(again.index.everywhere(c2)) == full


def test_light_read_does_not_swallow_a_vault_change(app, monkeypatch):
    """A light read keeps the vault's history of the last read, so it must not take the
    vault's stamp as read: a vault change just before a held change must still bring a full
    read at the next check."""
    current = ["live1", "vault1"]
    monkeypatch.setattr(loader, "stamp", lambda folders=None, vault_root=None: tuple(current))
    app.reload()
    assert pump(app, lambda: not app._loading)
    assert app._stamp == ("live1", "vault1")
    current[1] = "vault2"                   # another app added a version to the vault
    app.reload(light=True)                  # a change is held just then
    assert pump(app, lambda: not app._loading)
    asked = []
    monkeypatch.setattr(app, "reload", lambda light=False: asked.append(light))
    app.stale = False
    app._check_changes()
    assert asked == [False]                 # the history read is older than the vault


# --- the Inventories page ---------------------------------------------------------------------

def test_picked_box_goes_with_another_save(app):
    page = app.show("inventories")
    app.update()
    first, second = list(page.places.values())[:2]
    page.show_inventory(second.place, "base", "exosuit", None, "Inventory", None, None)
    app.update()                            # both saves read once: no reading on the switch
    page.show_inventory(first.place, "base", "exosuit", None, "Inventory", 1, 0)
    app.update()
    assert page._picked == (1, 0) and page.sel is not None
    label = next(k for k, s in page.places.items() if s is second)
    page.save.set(label)
    page._on_save()
    app.update()
    assert page.sel is None                 # the card shows nothing picked
    assert page._picked is None             # so no slot is boxed as picked
    assert not page.canvas.find_withtag("picked")
    assert page.view()[-2:] == (None, None)


# --- the History page -------------------------------------------------------------------------

def _three_versions(app, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from .test_gui import save
    files = {}
    pid = next(c.playthrough for c in app.snapshot.index.copies)
    members = []
    for n, (name, ts) in enumerate((("Rust", 1_700_000_200), ("Dusk", 1_700_000_100))):
        older = save("First")
        older["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Name"] = name
        where = tmp_path / f"old{n}" / "st_76561198000000001"
        testing.write_steam_save(where, 1, older, name="First")
        files[f"save{n}.hg"] = (where / "save.hg").read_bytes()
        members.append(SimpleNamespace(valid=True, pid=pid, vid=f"old{n}", meta_ts=ts,
                                       play_time=3600, name="First", data=f"save{n}.hg",
                                       size_decompressed=0, base_version=4233))
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [SimpleNamespace(id="e1", origin=None, members=members)],
        read_file=lambda entry, path: files[path]))
    page = app.show("history")
    page.on_snapshot(app.snapshot)
    app.update()
    return page


def test_history_pick_during_a_slow_compare_shows_the_pair_picked(app, tmp_path, monkeypatch):
    """Reading a vault version takes seconds and the window keeps answering (actions.busy):
    a second pair picked meanwhile is compared too. What is shown at the end, and what Get it
    back works on, must be the pair picked last, not the first one finishing late."""
    import threading
    import time as _time

    from nms_savecraft import history
    page = _three_versions(app, tmp_path, monkeypatch)
    assert list(page.versions) == ["now", "v0", "v1"]
    gate, first = threading.Event(), []
    real = page._facts_of

    def slow(held):
        if isinstance(held, history.Version) and not first:
            first.append(held.vid)
            gate.wait(10)
            _time.sleep(0.5)                # still reading when the second pick is compared
        return real(held)
    monkeypatch.setattr(page, "_facts_of", slow)

    def repick():
        page.tree.selection_set(["now", "v1"])
        gate.set()
    app.after(200, repick)
    page.tree.selection_set(["now", "v0"])
    app.update()
    assert pump(app, lambda: not app.working and gate.is_set())
    app.update()
    assert tuple(page.tree.selection()) == ("now", "v1")
    assert page._pair == ("now", "v1")
    assert page._compared[0] is page.versions["v1"]


def test_a_kept_slot_of_an_inventory_gone_is_not_picked_in_another(app):
    """A read (or Back) that keeps an inventory no longer listed (a grave emptied by a held
    move) shows the first inventory: the slot kept was the gone inventory's, so nothing of
    the first one may be shown as picked on the card."""
    page = app.show("inventories")
    app.update()
    page._fill_containers(("base", "grave", None, "GraveInventory", 1, 0))
    app.update()
    assert page.container.field == "Inventory"
    assert page.sel is None, (page.sel.item if page.sel else None)
    assert page._picked is None


# --- the cut Hovercraft offered in another save -----------------------------------------------

def _with_vehicles(name):
    from .test_gui import save
    root = save(name)
    grid = {"Slots": [], "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)],
            "Width": 5, "Height": 1, "SpecialSlots": [],
            "StackSizeGroup": {"InventoryStackSizeGroup": "Vehicle"}}
    root["BaseContext"]["PlayerStateData"]["VehicleOwnership"] = [
        {"Location": 0, "Inventory": dict(grid), "Inventory_TechOnly": dict(grid)}
        for _ in range(7)]
    return root


@pytest.fixture
def vehicles_app(tmp_path):
    tk = pytest.importorskip("tkinter")
    import time as _time

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_gamedata import build_root
    from .test_gui import close, open_app
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_vehicles("First"), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _with_vehicles("Second"), name="Second", saved_at=1_790_000_100)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        deadline = _time.time() + 30
        while window.snapshot is None and _time.time() < deadline:
            window.update()
            _time.sleep(0.02)
        yield window
        close(window)


def test_the_cut_hovercraft_is_not_offered_in_another_save(vehicles_app, monkeypatch):
    """listed() hides the cut Hovercraft (VehicleOwnership 4, never available);
    a stack moved or copied into another save must not be offered it either: what lands
    there the player never reaches."""
    from nms_savecraft import exocraft
    from nms_savecraft.gui import actions
    app = vehicles_app
    page = app.show("inventories")
    app.update()
    first, second = list(page.places.values())[:2]
    page.show_inventory(second.place, "base", "exosuit", None, "Inventory", 0, 0)
    app.update()
    assert not any(i.owner == "exocraft" and i.index == exocraft.CUT_SLOT
                   for i in page.inventories)                  # not listed in its own save
    hover = next(i for i in page._read(first) if i.owner == "exocraft"
                 and i.index == exocraft.CUT_SLOT and i.field == "Inventory")
    cut_name = page._inventory_name(first, hover)
    offered = []

    def pick(parent, app_, question, names, **_k):
        offered.append(list(names))
        return 0 if "save" in question else None          # the other save; then cancel
    monkeypatch.setattr(actions, "choose", pick)
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    page._move_to_save(oxygen)
    assert len(offered) == 2
    assert cut_name == "Exocraft"                           # no names in the test data
    exo = [n for n in offered[1] if n.startswith("Exocraft")]
    assert len(exo) == 6, offered[1]                        # 0-3, 5, 6: not the cut 4


# --- Back and Forward -------------------------------------------------------------------------

def test_a_held_change_on_the_inventories_page_is_no_step_back(editable):
    """A drag is no navigation: once the change is held and shown, Back and Forward are as
    they were (no new step, nothing ahead dropped)."""
    from nms_savecraft import inventory_edits as ie
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    stack = next(s for s in c.slots if s.item and s.kind != "Technology")
    taken = {(s.x, s.y) for s in c.slots if s.item}
    free = next(v for v in c.valid if v not in taken)
    back = list(app.backward)
    app.ahead[:] = [("assets", None)]          # somewhere Forward goes
    ref = page._ref(stack)
    first = app.snapshot
    assert page._edit(lambda root: ie.move(root, ref, *free)) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading and not app.stale)
    app.update()
    assert app.backward == back, app.backward[len(back):]
    assert app.ahead == [("assets", None)]


# --- writes -----------------------------------------------------------------------------------

def _made(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def test_a_slot_is_damaged_in_an_inventory_without_special_slots():
    """An inventory with no SpecialSlots field: damaging a slot adds the field, as
    supercharging would need to; the edit must apply."""
    from nms_savecraft import inventory_edits as ie

    from .test_inventory_edits import inv, save, slot
    raw = save()
    grid = inv(slot("OXYGEN", 100, 9999, 0, 0))
    del grid["SpecialSlots"]
    # a ship's: the game damages slots only there and in multi-tools
    raw["BaseContext"]["PlayerStateData"]["ShipOwnership"] = [{
        "Name": "Swift", "Resource": {"Filename": "MODELS/SHIP.SCENE.MBIN"}, "Inventory": grid}]
    root = testing.obfuscated(raw)
    where = ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory")
    edit = ie.damage_slot(root, where, 1, 0)
    after = _made(root, edit)
    assert (1, 0) in ie.damaged_cells(ie.inventory(after, where))
    assert any(s.kind == ie.BLOCKED_SLOT for s in ie.inventory(after, where).special)
