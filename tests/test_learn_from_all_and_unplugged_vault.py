"""Learning from all saves and undoing through an unplugged vault, each a test that failed
before its fix (a safe refusal of Apply All for an asset edited while parked and fetched back
is a known limitation: DESIGN S13). Made-up saves only; no real Tk dialog."""
from __future__ import annotations

import types

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, held, writer
from nms_savecraft.saveindex import Place

from .test_gui import close, open_app, pump, save
from .test_gui import world  # noqa: F401 - the fixture


# --- a regression: an undo through the chosen vault on an unplugged drive -----------

def _fake_prepared(place, vault=None):
    return types.SimpleNamespace(
        edit=types.SimpleNamespace(what="rename"), place=place, save_name="S",
        plan=types.SimpleNamespace(made=("v1",)), also=(), vault=vault, also_names=(),
        session=types.SimpleNamespace(write=lambda plan, confirmed: types.SimpleNamespace(
            status="done", op_id="op1")))


def test_undo_through_the_chosen_vault_on_an_unplugged_drive_says_connect_it(
        tmp_path, monkeypatch):
    """A change written through NMS Save Vault's chosen vault (none named) now names it in its
    line. With that drive unplugged, undoing it must say the vault cannot be reached
    (Unreachable, S16), not 'There is no vault at ... yet' (NoVault)."""
    chosen = tmp_path / "unplugged" / "Vault"
    monkeypatch.setattr(api, "vault_dir", lambda: chosen)
    monkeypatch.setattr(api, "default_vault_dir", lambda: tmp_path / "default")
    place = Place(tmp_path / "st_76561198000000001", "steam", 1, "A")
    writer.write(_fake_prepared(place))
    change = next(c for c in writer.changes() if c["op_id"] == "op1")
    assert change.get("vault") == str(chosen)              # the line names it now
    with testing.game_closed():
        with pytest.raises(writer.Unreachable):
            writer.prepare_undo(change)


def test_control_a_line_naming_no_vault_says_connect_it(tmp_path, monkeypatch):
    """the same change listed as before, naming no vault, is said to be
    unreachable."""
    chosen = tmp_path / "unplugged" / "Vault"
    monkeypatch.setattr(api, "vault_dir", lambda: chosen)
    monkeypatch.setattr(api, "default_vault_dir", lambda: tmp_path / "default")
    change = {"op_id": "op1", "what": "rename", "folder": str(tmp_path / "st_1"),
              "platform": "steam", "slot": 1, "save": "S", "also": []}
    with testing.game_closed():
        with pytest.raises(writer.Unreachable):
            writer.prepare_undo(change)


# --- the several-saves flows on the Saves page ------------------------------------------------

def _look(part):
    return {"DescriptorGroups": [part], "PaletteID": "^", "Colours": [], "TextureOptions": [],
            "BoneScales": [], "Scale": 1.0}


def _window(world, tmp_path):
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                      watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def test_learn_from_all_says_which_saves_were_left_out(world, tmp_path, monkeypatch):
    """docs/using.md: 'a save of another game version is left out, and the status bar says so'.
    After the change is held, neither the question nor the status bar says it."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, tech, base in ((1, ["^A"], None), (2, ["^B"], 4232), (3, [], None)):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        extra = {"base_version": base} if base else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # All my other saves
    offered_kinds = []
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            change = actions.learn_from(window, by_slot[3])
            assert change is not None and len(window.held) == 1    # learned from slot 1 only
            told = " ".join(asked + [k["note"] for _c, k in offered_kinds]) + " " + \
                window.status_text.get()
            assert "left out" in told, (asked, window.status_text.get())
        finally:
            close(window)


def test_several_saves_question_counts_only_saves_that_can_change(world, tmp_path,
                                                                             monkeypatch):
    """Take a look from another save over two saves, one of another game version: the one
    question says '2 of the 2 saves take the look', then one is refused after the yes."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, part, base in ((1, "^A", None), (2, "^B", None), (3, "^C", 4232)):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = [
            {"SelectedPreset": "^", "CustomData": _look(part)}]
        extra = {"base_version": base} if base else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    asked, told = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # slot 1; the look alone
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.take_player_look(window, [by_slot[2], by_slot[3]])
            n = len(window.held)
            assert asked and f"{n} of the 2 saves" in asked[0], (asked, told, n)
        finally:
            close(window)


def test_learning_from_one_save_into_several_names_glyphs_too(world, tmp_path,
                                                                         monkeypatch):
    """Learn from one save into several: the saves lack only portal glyphs, which is what they
    learn, but the one question names technologies, products and refiner recipes only."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, runes in ((1, 0b111), (2, 0b001), (3, 0b011)):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = [], [], []
        psd["KnownPortalRunes"] = runes
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # slot 1 (one source)
    offered_kinds = []
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            actions.learn_from(window, [by_slot[2], by_slot[3]])
            assert len(window.held) == 2
            assert offered_kinds[0][0] == [{"glyphs": 2}, {"glyphs": 1}], offered_kinds
        finally:
            close(window)


def test_one_unreadable_other_save_does_not_stop_learning_from_all(world, tmp_path,
                                                                              monkeypatch):
    """Graceful degradation (rules): one other save that cannot be decoded now is left out;
    learning from all the others still happens."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no, tech in ((1, ["^A"]), (2, ["^B"]), (3, [])):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"], psd["KnownProducts"], psd["KnownRefinerRecipes"] = tech, [], []
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    told, offered_kinds = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # All my other saves
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered
    real = writer.root_now

    def root_now(store, place):
        if place.slot == 2:
            raise api.SaveDecodeError("corrupt", "damaged")
        return real(store, place)
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            monkeypatch.setattr(writer, "root_now", root_now)
            change = actions.learn_from(window, by_slot[3])
            assert change is not None and len(window.held) == 1, told
        finally:
            close(window)


# --- the 'context' is not part of a move's identity -----------------------------------

def _ctx_save(name, base_ships, expedition_ships):
    from .test_copies import tool

    def psd(ships):
        return {"ActiveMultioolIndex": 0, "PrimaryShip": 0, "Multitools": [tool("Spark", 7)],
                "ShipOwnership": ships, "ShipUsesLegacyColours": [False] * len(ships)}
    return {"CommonStateData": {"SaveName": name}, "ActiveContext": "Season",
            "BaseContext": {"PlayerStateData": psd(base_ships)},
            "ExpeditionContext": {"PlayerStateData": psd(expedition_ships)}}


def test_the_expedition_s_twin_is_in_some_expedition_at_every_step(tmp_path):
    """Twin (main game of 1) -> main game of 2, then save 2's expedition Twin (alike in every
    field) -> the expedition of 3. They are one by identity (context is not in it), so save 2
    may be written first: then the expedition's Twin is in no save's expedition."""
    from .test_copies import empty_ship, ship
    live = tmp_path / "st_76561198000000001"
    for n, base, exp in ((1, [ship("H1", seed=0x70), ship("Twin"), empty_ship()],
                          [ship("E1", seed=0x80), empty_ship()]),
                         (2, [ship("H2", seed=0x71), empty_ship(), empty_ship()],
                          [ship("E2", seed=0x81), ship("Twin"), empty_ship()]),
                         (3, [ship("H3", seed=0x72), empty_ship()],
                          [ship("E3", seed=0x82), empty_ship(), empty_ship()])):
        testing.write_steam_save(live, n, _ctx_save(f"S{n}", base, exp), name=f"S{n}",
                                 saved_at=1_790_000_000 + n)
    one, two, three = (Place(live, "steam", n, "A") for n in (1, 2, 3))
    store = held.Held()

    def move(source, target, context):
        root = store.root(source) or api.read_member(writer.current_member(source)).root
        wanted = next(a for a in api.assets_of(root)
                      if a.kind == "ship" and a.name == "Twin" and a.context == context)
        _a, made = writer.make_held_move(
            store, source, target, lambda s, t: copies.move_asset(s, wanted, t), carries=wanted)
        store.hold(made)

    def expedition_twins(text):
        root = api.parse_text(text)
        return sum(1 for a in api.assets_of(root)
                   if a.kind == "ship" and a.name == "Twin" and a.context == "expedition")
    with testing.game_closed():
        move(one, two, "base")
        move(two, three, "expedition")
        order = store.write_order()
        for k in range(len(order) + 1):
            total = sum(expedition_twins(store.text(p) if p in order[:k] else store.base(p).text())
                        for p in store.places())
            assert total >= 1, ([p.slot for p in order[:k]], [p.slot for p in order])
