"""Where an item is and whether the game loads it (S46): the (!) mark, its
letters in a fixed order (L/V, E/M, U/D, R/A, N/O) and their words. This first part marks the
live save's parts: what is in a save's expedition part (it can be lost), and what is in the
part the game does not play now. Nothing that loads as it is is marked."""
from __future__ import annotations

from nms_savecraft import marks

from .test_gui import editable, world  # noqa: F401 - the fixtures


def test_a_save_with_no_expedition_part_marks_nothing():
    assert marks.live("base", "base", False, "A") is None


def test_the_main_part_the_game_plays_is_not_marked():
    assert marks.live("base", "base", True, "A") is None
    assert marks.live("base", "base", True, "B") is None


def test_an_expedition_over_marks_what_is_left_in_it_dormant():
    mark = marks.live("expedition", "base", True, "A")
    assert mark.letters == "LEDA" and mark.text == "(!) LEDA"
    assert mark.words == ("Live", "Expedition", "Dormant", "Auto-save")
    assert len(mark.explained) == 4 and "lost" in mark.explained[1]


def test_a_running_expedition_marks_its_items_at_risk_and_the_main_part_dormant():
    assert marks.live("expedition", "expedition", True, "B").letters == "LEURN"
    assert marks.live("base", "expedition", True, "A").letters == "LMDA"


def test_the_tooltip_says_every_letter_in_words():
    tip = marks.live("expedition", "base", True, "B").tooltip()
    assert tip.splitlines()[0] == "(!) LEDR: Live, Expedition, Dormant, Restore point"
    assert all(word in tip for word in ("Live:", "Expedition:", "Dormant:", "Restore point:"))


def test_the_assets_page_marks_what_is_in_an_expedition_part_with_its_words(editable):
    """An expedition over: its ship is marked (!) LEDA, coloured, with the words on hover and on
    its card; the main game's ship is not marked."""
    import time

    from nms_save_vault.core import testing

    from nms_savecraft.gui import widgets

    from .test_gui import SHIP, pump
    app, _asked, live = editable
    psd = {"UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
           "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP,
                                                            "Seed": [True, "0x51"]}}]}
    trip = {"UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
            "ShipOwnership": [{"Name": "Trip", "Resource": {"Filename": SHIP,
                                                           "Seed": [True, "0x52"]}}]}
    testing.write_steam_save(live, 2, {"CommonStateData": {"SaveName": "Second"},
                                       "ActiveContext": "Main",
                                       "BaseContext": {"PlayerStateData": psd},
                                       "ExpeditionContext": {"PlayerStateData": trip}},
                             name="Second", saved_at=int(time.time()))
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    page.refresh()
    rows = {page.rows[i].asset.name: i for i in page.tree.get_children() if i in page.rows
            and page.rows[i].place.slot == 2}
    assert page.tree.set(rows["Trip"], "loads") == "(!) LEDA"
    assert widgets.MARK_RISK in page.tree.item(rows["Trip"], "tags")
    assert page.tree.set(rows["Swift"], "loads") == ""
    assert page._mark_tip(rows["Trip"]).startswith("(!) LEDA: Live, Expedition, Dormant")
    page._show_detail(page.rows[rows["Trip"]])
    shown = [w.cget("text") for f in page.detail.winfo_children() if f.winfo_class() == "TFrame"
             for w in f.winfo_children()]
    assert any(t.startswith("(!) LEDA: Live, Expedition, Dormant, Auto-save.") for t in shown)


def test_find_items_marks_a_stack_in_an_expedition_part(editable):
    import time

    from nms_save_vault.core import testing

    from .test_gui import pump
    from .test_items import inventory, slot
    app, _asked, live = editable
    testing.write_steam_save(live, 2, {
        "CommonStateData": {"SaveName": "Second"}, "ActiveContext": "Main",
        "BaseContext": {"PlayerStateData": {"UniverseAddress": {"RealityIndex": 0},
                                            "Inventory": inventory(slot("OXYGEN", 5, 0))}},
        "ExpeditionContext": {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0},
            "Inventory": inventory(slot("CASING", 3, 0, kind="Product"))}}},
        name="Second", saved_at=int(time.time()))
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("items")
    page.search("metal plat")
    marked = {page.rows[i].place.slot: page.tree.set(i, "loads") for i in page.tree.get_children()
              if i in page.rows}                 # the stacks (an unlock row has no save)
    assert marked == {1: "", 2: "(!) LEDA"}


def test_the_inventories_list_marks_an_inventory_of_an_expedition_part(editable):
    import time

    from nms_save_vault.core import testing

    from .test_gui import pump
    from .test_items import inventory, slot
    app, _asked, live = editable
    testing.write_steam_save(live, 2, {
        "CommonStateData": {"SaveName": "Second"}, "ActiveContext": "Main",
        "BaseContext": {"PlayerStateData": {"UniverseAddress": {"RealityIndex": 0},
                                            "Inventory": inventory(slot("OXYGEN", 5, 0))}},
        "ExpeditionContext": {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0},
            "Inventory": inventory(slot("CASING", 3, 0, kind="Product"))}}},
        name="Second", saved_at=int(time.time()))
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("inventories")
    app.open_inventory(next(s.place for s in app.snapshot.live.saves if s.place.slot == 2),
                       "expedition", "exosuit", 0)
    marked = {page.inventories[int(i)].context: page.containers.set(i, "loads")
              for i in page.containers.get_children()}
    # the expedition is listed as a save of its own
    assert marked == {"expedition": "(!) LEDA"}
    # each entry names the save, then its game release
    assert page.save.get().startswith("Second - Expedition  [S2]  ")
    base = next(k for k in page.places if k.startswith("Second  [S2]  "))
    page.save.set(base)
    page._fill_containers()
    assert {i.context for i in page.inventories} == {"base"}
