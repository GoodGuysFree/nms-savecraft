"""What Install offers, an exosuit's supercharged slots, ships alike but for their looks and
a one-save action with several saves selected: each a test that failed before its fix.
Made-up saves only; no Tk dialog. Tests marked real data read the unpacked game data (read
only) and are skipped where it is not."""
from __future__ import annotations

import json
import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, gamedata, held, writer
from nms_savecraft import inventory_edits as ie
from nms_savecraft.saveindex import Place

from .gamedata_env import GAMEDATA

REAL = GAMEDATA


def _real_data():
    if REAL is None or not (REAL / "sets").is_dir():
        pytest.skip("no unpacked game data here")
    return gamedata.GameData(REAL, writer.newest_set(REAL).build)


# --- two ships alike but for their looks are two assets, not one trip -----------------

def _ship_save(name, ships, painted: dict):
    from .test_copies import look, save, tool
    root = save(name, [tool("T", 7)], ships, [False] * len(ships))
    looks = [look() for _ in range(26)]
    for slot_no, colour in painted.items():
        chosen = look(chosen=True)
        chosen["CustomData"]["Colours"][0]["Colour"] = colour
        looks[copies.look_index(slot_no)] = chosen
    root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = looks
    return root


RED = [0.9, 0.1, 0.1, 1.0]
BLUE = [0.1, 0.1, 0.9, 1.0]


@pytest.fixture
def twins(tmp_path):
    from .test_copies import empty_ship, ship
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _ship_save("S1", [ship("Home1", seed=0x70), ship("Twin"),
                                                        empty_ship()], {1: RED}),
                             name="S1", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _ship_save("S2", [ship("Home2", seed=0x71), ship("Twin"),
                                                        empty_ship()], {1: BLUE}),
                             name="S2", saved_at=1_790_000_002)
    testing.write_steam_save(live, 3, _ship_save("S3", [ship("Home3", seed=0x72), empty_ship(),
                                                        empty_ship()], {}),
                             name="S3", saved_at=1_790_000_003)
    with testing.game_closed():
        yield [Place(live, "steam", n, "A") for n in (1, 2, 3)]


def _move_ship(store, source, target, index):
    root = store.root(source) or api.read_member(writer.current_member(source)).root
    wanted = next(a for a in api.assets_of(root) if a.kind == "ship" and a.index == index)
    _arrive, made = writer.make_held_move(
        store, source, target, lambda s, t: copies.move_asset(s, wanted, t, "base"),
        carries=wanted)
    store.hold(made)


def _blue_in_some_save_at_every_step(store) -> list:
    blue = testing.obfuscated({"x": BLUE})[next(iter(testing.obfuscated({"x": 0})))]
    order = store.write_order()
    seen = []
    for k in range(len(order) + 1):
        found = False
        for place in store.places():
            text = store.text(place) if place in order[:k] else store.base(place).text()
            looks = api.items(api.parse_text(text), "BaseContext", "PlayerStateData",
                              "CharacterCustomisationData")
            found |= any(json.dumps(blue) in json.dumps(lk) for lk in looks)
        seen.append(([p.slot for p in order[:k]], found))
    return seen


def test_two_ships_alike_but_for_their_looks_never_lose_one_mid_write(twins):
    """Red Twin 1 -> 2, then save 2's own blue Twin 2 -> 3: they differ only in their looks, so
    they are two assets; at no point of the write is the blue one in no save."""
    one, two, three = twins
    store = held.Held()
    _move_ship(store, one, two, 1)
    _move_ship(store, two, three, 1)
    seen = _blue_in_some_save_at_every_step(store)
    assert all(found for _written, found in seen), seen


# --- install offers no damaged-slot placeholder, no internal one ----------------

class _Data:
    """Records as the game data's items.technology has them."""
    TECH = {
        "LASER": {"game": {"NameLower": "LASER_NAME_L", "Category": "Weapon", "ChargeAmount": 200,
                           "BrokenSlotTech": False, "Requirements": [{"ID": "FERRITE"}]}},
        "WEAPSLOT_DMG2": {"game": {"NameLower": "UI_WEAPSLOT_DMG2_NAME_L", "Category": "Weapon",
                                   "ChargeAmount": 100, "BrokenSlotTech": True,
                                   "Requirements": [{"ID": "FERRITE"}]}},
        "BRAIN": {"game": {"NameLower": "UI_BRAIN_NAME_L", "Category": "Weapon",
                           "ChargeAmount": 100, "Requirements": [{"ID": "FERRITE"}]}},
        "NORECIPE": {"game": {"NameLower": "NORECIPE_NAME_L", "Category": "Weapon",
                              "ChargeAmount": 100, "Requirements": []}},
        "OBSOLETE": {"game": {"NameLower": "UI_OBSOLETE_TECH_NAME_L", "Category": "Weapon",
                              "ChargeAmount": 100, "Requirements": [{"ID": "FERRITE"}]}},
    }
    NAMES = {"LASER": "Mining Beam", "WEAPSLOT_DMG2": "Blown Transistor",
             "BRAIN": "UI_BRAIN_NAME_L", "NORECIPE": "Starship Scanner",
             "OBSOLETE": "Obsolete Technology"}

    def table(self, name):
        return self.TECH

    def item(self, raw, kind=None):
        return type("I", (), {"name": self.NAMES[raw]})() if raw in self.NAMES else None


def _tech_inv(owner, field, *present):
    slots = tuple(api.Slot(i, p, "Technology", 1, 1, i, 0, 0.0, True) for i, p in enumerate(present))
    return api.Inventory("base", owner, 0, field, (), 4, 1, tuple((x, 0) for x in range(4)), (),
                         "C", None, slots)


def test_install_offers_only_technology_the_game_builds():
    offered = [t for t, _n in ie.installable(_tech_inv("multitool", "Store"), _Data())]
    assert offered == ["LASER"]


def test_real_data_install_offers_no_placeholder():
    data = _real_data()
    tech = data.table("items.technology")
    for owner, field, present in (("multitool", "Store", ()),
                                  ("ship", "Inventory_TechOnly", ("HYPERDRIVE",)),
                                  ("exosuit", "Inventory_TechOnly", ())):
        offered = dict(ie.installable(_tech_inv(owner, field, *present), data))
        assert offered, owner
        odd = {t: n for t, n in offered.items() if tech[t]["game"].get("BrokenSlotTech")
               or t in ("OBSOLETE", "DUMMY_SCAN") or n.startswith("UI_")}
        assert not odd, (owner, odd)


# --- the class cap is a ship's and a multi-tool's only --------------------------------

def test_a_c_class_exosuit_takes_the_game_s_three_supercharged_slots(tmp_path):
    """The game's own new-game exosuit technology inventory is class C with 3 supercharged
    slots (rules.default_save): class + 1 is the ship and multi-tool upgrade's rule only."""
    from .test_supercharged_slots_and_undo import _data_root
    data = gamedata.GameData(_data_root(tmp_path / "d"), "200")     # Suit: 3, corner 9,2
    grid = {"Slots": [], "ValidSlotIndices": [{"X": x, "Y": y} for y in range(3) for x in range(10)],
            "Class": {"InventoryClass": "C"}, "StackSizeGroup": {"InventoryStackSizeGroup": "Personal"},
            "Width": 10, "Height": 3,
            "SpecialSlots": [{"Type": {"InventorySpecialSlotType": "TechBonus"}, "Index": {"X": 4, "Y": 0}}]}
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"Inventory_TechOnly": grid}}})
    inv = ie.inventory(root, ("BaseContext", "PlayerStateData", "Inventory_TechOnly"))
    assert ie.supercharge_room(inv, data)[0] == 3 and ie.can_supercharge(inv, data, 8, 1)


def test_real_data_the_game_s_default_exosuit_is_within_savecraft_s_room():
    data = _real_data()
    rec = data.table("rules.default_save")["State.Inventory_TechOnly"]
    body = rec.get("game", rec)
    specials = [s for s in body["SpecialSlots"] if s.get("Type") == "TechBonus"]
    inv = api.Inventory("base", "exosuit", None, "Inventory_TechOnly", (), body["Width"],
                        body["Height"], tuple((x, y) for y in range(body["Height"])
                                              for x in range(body["Width"])), (),
                        body["Class"], None, ())
    room = ie.supercharge_room(inv, data)
    assert room is not None and room[0] >= len(specials)


# --- a one-save action with several saves selected asks for one -----------------------

@pytest.mark.parametrize("button, action", [("_unstuck", "get_unstuck"),   # Currencies...:
                                            ("_rename", "rename_save")])  # several at once now
def test_a_one_save_action_with_two_saves_selected_says_to_select_one(monkeypatch, button,
                                                                           action):
    import types

    from nms_savecraft.gui import actions, pages_other
    said, acted = [], []
    rows = {"r0": types.SimpleNamespace(place="save 1", name="One"),
            "r1": types.SimpleNamespace(place="save 2", name="Two")}
    fake = types.SimpleNamespace(rows=rows, tree=types.SimpleNamespace(selection=lambda: ("r0", "r1")),
                                 app=types.SimpleNamespace(set_status=said.append))
    fake._selected = types.MethodType(pages_other.SavesPage._selected, fake)
    monkeypatch.setattr(actions, action, lambda app, place, *a: acted.append(place))
    getattr(pages_other.SavesPage, button)(fake)
    assert not acted and any("one save" in s for s in said)


# --- a stack moved out and back binds no write order ----------------------------------

def test_a_stack_moved_out_and_back_then_two_renames_can_be_applied(tmp_path):
    """Oxygen 1 -> 2 and back 2 -> 1 from its slot's menu, then each save renamed: the stack
    ends where it began, so any order is safe and Apply All Changes is not refused."""
    from .test_inventory_edits import data_root, other_save, save, where
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, other_save(), name="Other", saved_at=1_790_000_002)
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    one, two = Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A")
    store = held.Held()

    def move(source, target, field, item, into):
        root = store.root(source) or api.read_member(writer.current_member(source)).root
        inv = ie.inventory(root, where(field))
        s = next(s for s in inv.slots if s.item == item)
        ref = ie.SlotRef(inv.where, s.number, s.item, s.x, s.y)
        _a, made = writer.make_held_move(
            store, source, target, lambda src, dst: ie.move_to_save(src, ref, dst, where(into), data),
            identity=lambda r: ie.stack_identity(r, ref))
        store.hold(made)

    with testing.game_closed():
        move(one, two, "Inventory", "OXYGEN", "Chest1Inventory")
        move(two, one, "Chest1Inventory", "OXYGEN", "Inventory")
        for place, name in ((one, "One renamed"), (two, "Two renamed")):
            _e, made = writer.make_held(store, place, lambda r, n=name: edits.rename_save(r, n))
            store.hold(made)
        assert set(store.write_order()) == {one, two}


# --- a write names the vault it goes through, the chosen one too ----------------------

def test_a_write_through_the_chosen_vault_names_it(tmp_path, monkeypatch):
    """With no vault named, the write goes through the one NMS Save Vault chose; its lines
    name that vault, so a later switch of the chosen vault cannot mislead their settling."""
    import types
    lines = []
    monkeypatch.setattr(writer, "_append", lines.append)
    monkeypatch.setattr(api, "vault_dir", lambda: tmp_path / "chosen")
    place = Place(tmp_path / "st_1", "steam", 1, "A")
    prepared = types.SimpleNamespace(
        edit=types.SimpleNamespace(what="rename"), place=place, save_name="S",
        plan=types.SimpleNamespace(made=("v1",)), also=(), vault=None, also_names=(),
        session=types.SimpleNamespace(write=lambda plan, confirmed: types.SimpleNamespace(
            status="done", op_id="op1")))
    writer.write(prepared)
    assert [line.get("vault") for line in lines] == [str(tmp_path / "chosen")] * 2


# --- word groups named twice ----------------------------------------------------------

def _words_save(groups):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"KnownTech": [], "KnownProducts": [], "KnownRefinerRecipes": [],
                            "KnownWordGroups": [{"Group": g, "Races": r} for g, r in groups]}}})


def test_a_group_named_twice_loses_no_word_and_counts_each_once():
    from nms_savecraft import knowledge
    t, f = True, False
    source = _words_save([("^W1", [t, f, f]), ("^W1", [f, t, f])])        # both count
    target = _words_save([("^W1", [f, f, f]), ("^W1", [f, f, f])])         # named twice too
    edit = knowledge.learn_from(source, target, "Main")
    assert "2 words" in edit.ask
    psd = api.get(api.parse_text(api.edit_text(api.dumps(target), list(edit.changes))),
                  "BaseContext", "PlayerStateData")
    assert all(api.items(g, "Races") == [t, t, f] for g in api.items(psd, "KnownWordGroups"))


def test_a_target_group_of_another_shape_is_not_added_again():
    from nms_savecraft import knowledge
    source = _words_save([("^W1", [True, False])])
    target = _words_save([("^W1", [1, 0])])                                 # not booleans
    with pytest.raises(edits.EditError, match="knows everything"):
        knowledge.learn_from(source, target, "Main")


def _twin(root):
    return next(x for x in api.assets_of(root) if x.kind == "ship")


def test_identity_tells_two_looks_apart_and_two_alike_in_all_are_one():
    from .test_copies import ship
    a, b, c = (testing.obfuscated(_ship_save(n, [ship("Twin")], {0: colour}))
               for n, colour in (("A", RED), ("B", BLUE), ("C", RED)))
    assert copies.identity(a, _twin(a)) != copies.identity(b, _twin(b))
    assert copies.identity(a, _twin(a)) == copies.identity(c, _twin(c))
