"""The slot's other save (S46 part 2, S47): a slot holds an auto-save and a
restore point, the game loads the newer, and the player can load the other from the game's
options. What is only in the other, or differs there, is listed apart from the saves'
assets, marked (!) with its letters, and the one change offered is a copy into the save that
loads; nothing else acts on it (every other action works on the save that loads). Made-up
saves only."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import assets, marks

from .test_copies import empty_ship, ship, tool
from .test_gui import applied, editable, pump, world  # noqa: F401 - the fixtures


def _two_halves(live, slot=1):
    """The auto-save (newer, loads) holds Swift and an empty ship slot; the restore point
    (older) holds the same Swift, and Old."""
    def save(ships):
        return {"CommonStateData": {"SaveName": "Halves"}, "BaseContext": {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
            "ActiveMultioolIndex": 0, "Multitools": [tool("Spark", 7)],
            "ShipOwnership": ships, "ShipUsesLegacyColours": [False] * len(ships)}}}
    testing.write_steam_save(live, slot, save([ship("Swift"), empty_ship()]), member=0,
                             name="Halves", saved_at=1_790_000_500)
    testing.write_steam_save(live, slot, save([ship("Swift"), ship("Old", seed=0x60)]),
                             member=1, name="Halves", saved_at=1_790_000_100)


def test_only_what_is_only_in_or_differs_in_the_other_save_is_listed_apart(tmp_path):
    live = tmp_path / "st_76561198000000001"
    _two_halves(live)
    index = assets.scan([live], history=False)
    assert not any(c.load for c in index.copies)                 # the saves' own list: as before
    others = {(c.asset.kind, c.asset.name) for c in index.others}
    assert others == {("ship", "Old")}                           # Swift is the same in both
    (old,) = [c for c in index.others if c.asset.name == "Old"]
    assert old.load == "other" and old.place.member == "B"


def test_the_other_save_s_mark_says_which_save_and_that_it_is_the_other_load():
    assert marks.other("base", "base", False, "B").letters == "LRO"
    assert marks.other("base", "base", False, "A").letters == "LAO"
    assert marks.other("expedition", "base", True, "B").letters == "LEDR"
    assert marks.other("base", "base", True, "A").letters == "LMUAO"


def test_the_assets_page_lists_it_marked_and_offers_only_a_copy_into_the_save_that_loads(
        editable):
    app, _asked, live = editable
    _two_halves(live, slot=2)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    rows = {page.rows[i].asset.name: i for i in page.tree.get_children() if i in page.rows
            and page.rows[i].load == "other"}
    assert set(rows) == {"Old"} and page.tree.set(rows["Old"], "loads") == "(!) LRO"
    groups = page.actions_of(page.rows[rows["Old"]])
    assert [[a.text for a in group] for group in groups] == [["Copy into the save that loads"]]
    groups[0][0].command()
    assert len(app.held) == 1
    applied(app)
    root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
    assert sorted(a.name for a in api.assets_of(root) if a.kind == "ship" and a.name) == [
        "Old", "Swift"]


def test_the_kind_counts_are_the_rows_shown_and_the_line_says_how_many_are_the_other_saves(
        editable):
    """All said 2,502 while 2,598 were shown, the rows of the
    slots' other saves left out of the counts. A count is the rows its kind shows; the line
    under the table says how many of them are in a slot's other save."""
    app, _asked, live = editable
    _two_halves(live, slot=2)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    for fold in (False, True):                  # every copy, and one row per asset
        page.one_per_asset.set(fold)
        page.fold()
        for kind in ("", "ship"):
            page.show_kind(kind)
            shown = [i for i in page.rows]
            count = page.kinds.set(kind or "all", "n")
            assert int(count.replace(",", "")) == len(shown), (fold, kind)
            assert "(1 from a slot's other save)" in page.count.cget("text")
    page.show_kind("multitool")
    assert "other save" not in page.count.cget("text")


def test_its_inventory_is_not_opened_from_the_save_that_loads(editable, monkeypatch):
    """Every page reads the save the slot loads: double-clicking a row of the other save
    would show another ship's inventory, so it says so instead."""
    app, _asked, live = editable
    _two_halves(live, slot=2)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    (old,) = [c for c in page.rows.values() if c.load == "other"]
    opened = []
    monkeypatch.setattr(app, "open_inventory", lambda *a, **k: opened.append(a))
    page._open(old)
    assert not opened and "other save" in app.status_text.get()


def test_its_card_says_which_save_of_the_slot_it_lives_in_and_not_whether_it_is_in_use(
        editable):
    app, _asked, live = editable
    _two_halves(live, slot=2)
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("assets")
    (old,) = [c for c in page.rows.values() if c.load == "other"]
    page._show_detail(old)
    rows = [[w.cget("text") for w in f.winfo_children()] for f in page.detail.winfo_children()
            if f.winfo_class() == "TFrame"]
    labels = {r[0]: r[-1] for r in rows if len(r) >= 2}       # Lives in: its chip between
    assert "In use" not in labels
    assert labels["Lives in"].endswith("its restore point, which the game does not load next")


def test_a_row_of_the_other_save_is_never_taken_for_its_twin_in_the_save_that_loads():
    """S47: the selection is kept across a refresh by same_asset;
    Place equality ignores which save of the slot, so the other save's row must differ by its
    load, or a refresh selects the loaded twin and its card acts on the save that loads."""
    from dataclasses import replace
    from pathlib import Path

    from nms_savecraft.gui import pages_assets
    from nms_savecraft.saveindex import Place
    asset = api.Asset("base", "ship", 0, ("BaseContext", "PlayerStateData", "ShipOwnership", 0),
                      "k", "Swift", "M", "C", True, None, None, {})
    mine = assets.Copy(Place(Path("x"), "steam", 2, "A"), "S", 0, None, None, asset, "s1")
    other = replace(mine, place=Place(Path("x"), "steam", 2, "B"), state="s2", load="other")
    assert not pages_assets.same_asset(mine, other)
    assert pages_assets.same_asset(other, replace(other, state="s3"))
