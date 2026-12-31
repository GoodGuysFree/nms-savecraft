"""Clear a corvette's workshop draft as the game does: the draft's parts go back into the
Corvette Workshop Cache, then the draft is removed. The game's Start fresh design refunds
the parts the player placed (a new corvette's draft: all; a corvette's: those beyond its design)
to the cache, then removes the UITempShipBase and sets the index -1, the name "" and the seed 0.
A part that cannot go back refuses the whole clear: nothing is lost. Made-up saves and game
data in temp folders; no real dialog."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, construction, problems, shipslots, writer
from nms_savecraft.edits import EditError
from nms_savecraft.gui import finder, messagebox

from .test_corvettes import CORVETTE, MINE, K, applied, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_inventory_edits import inv, slot
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, T1


def _rec(category="Hull"):
    return {"game": {"NameLower": "x", "StackMultiplier": 1, "Type": "BuildingPart",
                     "CorvettePartCategory": category}}


TABLES = {
    "items.basepart": {"B_COK_A": _rec("Cockpit"), "B_HUL_A": _rec("Hull"),
                       "B_ENG_A": _rec("Engine"), "B_WALL": _rec("None")},
    "rules.stack_limits": {"High": {"game": {"MaxProductStackSizes": {"BaseCapsule": 5,
                                                                      "Default": 5},
                                             "ProductStackLimit": 9999}}},
}


class Data:
    """Game data with three corvette parts and a planet base wall (test_add_item's way)."""

    def table(self, name):
        return TABLES.get(name, {})

    def item(self, raw, kind=None):
        if raw in TABLES["items.basepart"] and kind == "Product":
            return SimpleNamespace(id=raw, table="items.basepart", name=raw.title(), icon=None,
                                   retired=False)
        return None


DATA = Data()


def objects(*ids):
    return [{"ObjectID": f"^{i}", "Timestamp": 1_762_595_233, "UserData": 0} for i in ids]


def grid(n=5):
    """The workshop's own parts: its build grid (169 in a real draft) and Auto-Power."""
    return ["BIGGSCONNECTOR"] * n + ["U_PARAGON"]


def draft(*ids):
    b = base("UITempShipBase", MINE, construction.WORKSHOP_SCRATCH)
    b["Objects"] = objects(*grid(), *ids)
    return b


def fleet(*drafts, index=-1, seed=1_762_595_211, cache=None, named=False):
    """Swift, then Hall (a corvette whose design holds 2 hulls and a cockpit); the drafts given;
    a cache holding 3 of 5 hulls."""
    design = base("PlayerShipBase", MINE, 1, ts=T1)
    design["Objects"] = objects("B_HUL_A", "B_HUL_A", "B_COK_A")
    root = save("Fleet", [ship("Swift", FIGHTER, 0x11), ship("Hall", CORVETTE, T1)]
                + [empty_ship() for _ in range(10)],
                [base("HomePlanetBase", MINE), design, *drafts])
    node = root["BaseContext"]["PlayerStateData"]
    node.update({"CorvetteEditAssociatedShipIndex": index, "CorvetteEditShipName": "Draft",
                 "CorvetteDraftShipSeed": seed,
                 "CorvetteStorageInventory": cache if cache is not None else inv(
                     slot("B_HUL_A", 3, 5, 0, 0, kind="Product"), group="BaseCapsule"),
                 "DifficultyState": {"Settings": {"InventoryStackLimits": {
                     "InventoryStackLimitsDifficulty": "High"}}}})
    return root if named else testing.obfuscated(root)


NEW = ("B_COK_A", "B_HUL_A", "B_HUL_A", "B_HUL_A", "B_ENG_A")


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def cache(root):
    found = next(i for i in api.inventories_of(root) if i.field == shipslots.CACHE)
    return {(s.x, s.y): (s.item, s.amount, s.max_amount) for s in found.slots}


# --- the edit ------------------------------------------------------------------------------

def test_a_new_corvette_s_draft_goes_back_into_the_cache_then_is_removed():
    root = fleet(draft(*NEW))
    edit = shipslots.clear_draft(root, data=DATA)
    assert "Clear the corvette workshop's draft?" in edit.ask
    assert "Its 5 parts" in edit.ask and "go back into the Corvette Workshop Cache" in edit.ask
    assert "Start fresh design" in edit.ask and "Undo" in edit.ask
    # which parts the game itself refunds is not known: said
    assert ("Which parts the game itself puts back is not known, so Savecraft puts back "
            "every part you placed.") in edit.ask
    assert edit.what == ("clear the corvette workshop's draft (5 parts), 5 back into the "
                         "Corvette Workshop Cache")
    # the parts the limit counts said as the side panel says them, never a second "Its N parts"
    # ("Its 3 parts ... Its 173 parts" read as a mistake)
    assert ("It stops counting toward the base part limit (6 with the workshop's own hidden "
            "parts).") in edit.ask
    assert edit.ask.count("Its ") == 1 and "Its 6 parts" not in edit.ask
    after = applied(root, edit)
    assert not shipslots.slots_of(after).drafts
    assert not any(api.get(b, "BaseType", "PersistentBaseTypes") == "UITempShipBase"
                   for b in api.items(_psd(after), "PersistentPlayerBases"))
    # the hulls onto their stack first (3 + 2 of 5), then into the empty slots, row by row
    assert cache(after) == {(0, 0): ("B_HUL_A", 5, 5), (1, 0): ("B_COK_A", 1, 5),
                            (2, 0): ("B_HUL_A", 1, 5), (3, 0): ("B_ENG_A", 1, 5)}
    psd = _psd(after)
    assert api.get(psd, "CorvetteEditAssociatedShipIndex") == -1
    assert api.get(psd, "CorvetteEditShipName") == ""
    assert api.get(psd, "CorvetteDraftShipSeed") == 0
    # the design and the ships stay as they were
    assert [d.parts for d in shipslots.slots_of(after).cards[1].designs] == [3]
    assert construction.total(psd) == construction.total(_psd(root)) - (1 + len(NEW))


def test_a_corvette_s_draft_gives_back_only_the_parts_beyond_its_design():
    """Likely: the game tallies the draft against the corvette's design."""
    root = fleet(draft(*NEW), index=1)
    assert shipslots.slots_of(root).drafts[0].for_slot == 1
    edit = shipslots.clear_draft(root, data=DATA)
    assert "Its 2 parts" in edit.ask and "beyond the corvette's design" in edit.ask
    assert "puts back every part you placed beyond the design." in edit.ask
    after = applied(root, edit)
    assert cache(after) == {(0, 0): ("B_HUL_A", 4, 5), (1, 0): ("B_ENG_A", 1, 5)}
    assert api.get(_psd(after), "CorvetteEditAssociatedShipIndex") == -1
    # the corvette is no longer being edited at the workshop: its design may change again
    assert shipslots.refusal(after, 1) is None


def test_a_draft_of_the_workshop_s_own_parts_only_puts_nothing_back():
    root = fleet(draft())
    edit = shipslots.clear_draft(root)              # no game data needed: nothing goes back
    assert "nothing goes back into the cache" in edit.ask
    assert "It stops counting toward the base part limit (1 with the workshop's own hidden parts)."         in edit.ask
    after = applied(root, edit)
    assert not shipslots.slots_of(after).drafts and cache(after) == cache(root)


@pytest.mark.parametrize("seed, zero", [([True, "0x690E3E8B"], [False, "0x0"]),
                                        ("0x690E3E8B", "0x0"), (0, None)])
def test_the_draft_seed_is_set_to_0_in_the_form_the_save_keeps(seed, zero):
    root = fleet(draft(), seed=seed)
    after = applied(root, shipslots.clear_draft(root))
    assert api.get(_psd(after), "CorvetteDraftShipSeed") == (seed if zero is None else zero)


def test_a_part_the_cache_does_not_take_refuses_it_all():
    root = fleet(draft("B_COK_A", "B_WALL"))
    with pytest.raises(EditError, match="can't go back into the Corvette Workshop Cache"):
        shipslots.clear_draft(root, data=DATA)
    with pytest.raises(EditError, match="game data"):
        shipslots.clear_draft(fleet(draft("B_COK_A")))


def test_a_full_cache_refuses_it_all():
    full = inv(slot("B_COK_A", 5, 5, 0, 0, kind="Product"), group="BaseCapsule", width=1,
               height=1)
    with pytest.raises(EditError, match="no room"):
        shipslots.clear_draft(fleet(draft("B_ENG_A"), cache=full), data=DATA)
    # onto a stack with room, a full cache takes it
    room = inv(slot("B_ENG_A", 1, 5, 0, 0, kind="Product"), group="BaseCapsule", width=1,
               height=1)
    root = fleet(draft("B_ENG_A"), cache=room)
    assert cache(applied(root, shipslots.clear_draft(root, data=DATA))) == {
        (0, 0): ("B_ENG_A", 2, 5)}


def test_no_draft_or_two_say_why():
    with pytest.raises(EditError, match="no workshop draft"):
        shipslots.clear_draft(fleet())
    with pytest.raises(EditError, match="2 workshop drafts"):
        shipslots.clear_draft(fleet(draft(), draft()))
    scratch = base("PlayerShipBase", MINE, construction.WORKSHOP_SCRATCH)
    with pytest.raises(EditError, match="at the corvette workshop"):
        shipslots.clear_draft(fleet(scratch))


def test_the_problems_page_suggests_clear_draft():
    """GGF 2026-12-31: a draft is a suggestion, with Clear draft as Fix it (was a warning)."""
    root = fleet(draft(*NEW))
    (offered,) = problems.corvette_drafts(problems.Look(root))
    assert offered.suggestion and not offered.warning and offered.fix
    assert offered.where == ("shipslots", None, None)
    assert "Clear draft" in offered.fix and "Corvette Workshop Cache" in offered.fix


# --- the Ship slots page -------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, fleet(draft(), named=True), name="Fleet",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, fleet(draft("B_COK_A"), named=True), name="Parts",
                             saved_at=1_790_000_100)
    testing.write_steam_save(live, 3, fleet(draft("B_HUL_A"), draft("B_ENG_A"), named=True),
                             name="Two drafts", saved_at=1_790_000_200)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _page(window, slot=1):
    page = window.show("shipslots")
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()
    return page


def test_clear_draft_is_beside_the_draft_and_holds_the_change(window, monkeypatch):
    page = _page(window)
    assert page.draft_box.winfo_manager()
    assert page.clear_draft_btn.instate(["!disabled"])
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        page.clear_draft_btn.invoke()
    assert asked and asked[0].startswith("Clear the corvette workshop's draft?")
    assert len(window.held) == 1
    assert window.held.changes[0].what.startswith("clear the corvette workshop's draft")
    assert not shipslots.slots_of(writer.root_now(window.held, page.chosen())).drafts
    page = _page(window)
    assert not page.draft_box.winfo_manager()


def test_a_draft_whose_parts_cannot_go_back_says_why_and_changes_nothing(window, monkeypatch):
    """The test game data knows no corvette part: nothing is held, the user is told why."""
    page = _page(window, slot=2)
    said = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showinfo", lambda _t, text, **k: said.append(text))
    with testing.game_closed():
        page.clear_draft()
    assert said and "Corvette Workshop Cache" in said[0]
    assert len(window.held) == 0


def test_clear_draft_is_greyed_for_an_older_version(window):
    from nms_savecraft.gui import itemactions
    page = _page(window)
    page.live = lambda: False           # as an older version shown: it never changes
    page._states()
    assert page.clear_draft_btn.instate(["disabled"])
    assert itemactions.tip_of(page.clear_draft_btn) == itemactions.OLDER


def test_clear_draft_is_published(window):
    spot = next(s for s in finder.SPOTS if s.name == "Clear draft...")
    assert spot.page == "shipslots" and len(spot.what) <= 80
    window.show("shipslots", record=False)
    assert finder.locate(window, spot) is not None
    assert "Clear draft..." in [s.name for s in finder.matches("workshop draft")][:3]
    assert "Clear draft..." in [s.name for s in finder.matches("start fresh design")][:3]


def test_the_draft_box_has_a_big_draft_heading_and_draws_the_draft(window, monkeypatch):
    """The draft is drawn in the box on the right under a big heading 'DRAFT': the heading in the page title's font, then the draft drawn as a design is (the
    parts the game shows: not the workshop's build grid nor its Auto-Power part), then its
    words and Clear draft...; one picture a draft."""
    from nms_savecraft import pictures
    from nms_savecraft.pictures import compose
    asked = []
    tiny = compose.png_bytes(bytes([200, 50, 50, 255]) * 64, 8, 8)
    monkeypatch.setattr(pictures, "corvette_picture",
                        lambda data, objects: asked.append([o.get("ObjectID") for o in objects])
                        or tiny)
    page = _page(window, slot=2)
    assert page.draft_box.winfo_manager()
    assert page.draft_title.cget("text") == "DRAFT"
    assert str(page.draft_title.cget("font")) == str(window.f["title"])
    assert window.f["title"].cget("size") > window.f["bold"].cget("size")
    head, pics, note, button = page.draft_box.pack_slaves()
    assert page.draft_title in head.winfo_children() and pics is page.draft_pics
    assert note is page.draft_note and button is page.clear_draft_btn
    (room,) = page.draft_rooms.values()
    assert pump(window, lambda: ["^B_COK_A"] in asked and str(room.cget("image")))
    assert not any("^BIGGSCONNECTOR" in ids or "^U_PARAGON" in ids for ids in asked)
    page = _page(window, slot=3)
    assert len(page.draft_rooms) == 2
    assert pump(window, lambda: ["^B_HUL_A"] in asked and ["^B_ENG_A"] in asked)
    page = _page(window, slot=1)            # only the build grid: nothing to draw
    assert len(page.draft_rooms) == 1
