"""A game that owns no freighter (``CurrentFreighter.Filename`` empty, the game's own test):
its freighter's starting inventories and its starter frigate are not listed, and no frigate is
offered a way into it. Nothing in the save changes. Made-up saves: the main game owns a
freighter, the expedition does not (its freighter seed, grids, fleet and NPC are set, as the
game leaves them before the first freighter)."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, freighter, problems, saveindex
from nms_savecraft.gui import pages_inventory

from .test_gui import close, open_app, pump, world  # noqa: F401
from .test_items import inventory, slot
from .test_share_frigate import frigate

SEEDS = {"Bold": "0x11", "Starter": "0x22"}
FREIGHTER = "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTERS/CAPITALFREIGHTER_PROC.SCENE.MBIN"


def psd(model, frigate_name, item):
    broken = slot("HYPERDRIVE", 1, 0, kind="Technology")
    broken["DamageFactor"] = 1.0
    return {"UniverseAddress": {"RealityIndex": 0},
            "CurrentFreighter": {"Filename": model, "Seed": [True, "0xF589FBA8"]},
            "CurrentFreighterNPC": {"Filename": "MODELS/NPC.SCENE.MBIN"},
            "FreighterInventory": inventory(slot(item, 5, 0, kind="Product")),
            "FreighterInventory_TechOnly": inventory(broken),
            "FleetFrigates": [dict(frigate(frigate_name), ResourceSeed=[True, SEEDS[frigate_name]])],
            "FleetExpeditions": [],
            "Inventory": inventory(slot("OXYGEN", 10, 0))}


def save(name="S", base=FREIGHTER, expedition=""):
    return {"CommonStateData": {"SaveName": name}, "ActiveContext": "Main",
            "BaseContext": {"PlayerStateData": psd(base, "Bold", "CASING")},
            "ExpeditionContext": {"PlayerStateData": psd(expedition, "Starter", "TITANIUM")}}


def decoded(root):
    return api.parse_text(api.dumps(testing.obfuscated(root)))


def test_only_the_freighter_s_file_name_says_a_game_owns_one():
    root = decoded(save())
    assert freighter.without(root) == {"expedition"}
    assert freighter.without(decoded(save(expedition=FREIGHTER))) == frozenset()
    assert freighter.without(decoded(save(base="", expedition=""))) == {"base", "expedition"}


def test_the_index_leaves_out_the_starter_frigate_and_the_starting_grids():
    root = decoded(save())
    before = copy.deepcopy(root)
    facts = saveindex.root_facts(root)
    frigates = {(a.context, a.name) for a, _state in facts.assets if a.kind == "frigate"}
    assert frigates == {("base", "Bold")}
    held = {(s[0], s[1], s[5]) for s in facts.stacks}
    assert ("base", "freighter", "CASING") in held
    assert not any(c == "expedition" and owner == "freighter" for c, owner, _ in held)
    assert ("expedition", "exosuit", "OXYGEN") in held        # the rest of that game stays
    assert root == before                                      # nothing in the save changed


def test_a_game_without_a_freighter_has_no_room_for_a_frigate():
    room = saveindex.room_of(decoded(save()))
    assert room["base"]["freighter"] is True and room["base"]["frigate"] is True
    assert room["expedition"]["freighter"] is False and room["expedition"]["frigate"] is False


def test_the_inventories_page_lists_no_freighter_grid_of_that_game():
    root = decoded(save())
    none = freighter.without(root)
    shown = {(i.context, i.field) for i in api.inventories_of(root)
             if pages_inventory.listed(i, none)}
    assert ("base", "FreighterInventory") in shown
    assert ("base", "FreighterInventory_TechOnly") in shown
    assert not any(c == "expedition" and f.startswith("Freighter") for c, f in shown)
    assert ("expedition", "Inventory") in shown


def test_problems_say_nothing_of_the_starter_frigate_or_the_starting_grids():
    look = problems.Look(decoded(save()))
    damaged = [p.words for p in problems.damaged(look)]
    assert any("freighter" in w.lower() for w in damaged)           # the main game's
    assert len([w for w in damaged if "freighter" in w.lower()]) == 1
    said = " ".join(p.words for p in problems.expedition_assets(look))
    assert "frigate" not in said


def test_an_egg_s_item_never_goes_into_a_freighter_grid_not_owned():
    root = decoded(save())
    assert "freighter" in {h.owner for h in copies.egg_homes(root, "base")}
    assert "freighter" not in {h.owner for h in copies.egg_homes(root, "expedition")}


def test_a_frigate_is_not_offered_into_a_game_without_a_freighter(world, tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions, itemactions
    live, settings, cache = world
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, save("Second", base="", expedition=FREIGHTER),
                             name="Second", saved_at=1_790_000_002)
    offered = {}

    def choose(app, parent, question, labels, why=None, **kw):
        offered.update(zip(labels, why or [""] * len(labels)))
        return None                                         # cancelled: nothing held
    monkeypatch.setattr(actions, "choose", choose)
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            frigates = {(c.save_name, c.asset.context, c.asset.name)
                        for c in window.snapshot.index.copies if c.asset.kind == "frigate"}
            assert frigates == {("First", "base", "Bold"), ("Second", "expedition", "Starter")}
            bold = next(c for c in window.snapshot.index.copies
                        if c.asset.kind == "frigate" and c.save_name == "First")
            assert actions.copy_to(window, bold) is None and not window.held
            why = {label: w for label, w in offered.items() if "Second" in label}
            assert len(why) == 2
            assert sorted(why.values()) == ["", actions.NO_FREIGHTER]
            assert [w for label, w in offered.items() if "First" in label] == [
                actions.NO_FREIGHTER]                               # its own expedition
            act = itemactions._other_game(window, bold, itemactions.Action)
            assert act.why == actions.NO_FREIGHTER                 # its own expedition
        finally:
            close(window)
