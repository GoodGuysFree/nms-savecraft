"""A claimed settlement copied to another save of the same user: its state (made the target player's in the core), its history entry,
its local data and its teleporter go together; at most 4, one per planet, never at the ring
index. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import settlements
from nms_savecraft.edits import EditError

THEIRS = {"UID": "1001", "LID": "L1", "USN": "", "PTK": "ST"}
MINE = {"UID": "2002", "LID": "L2", "USN": "", "PTK": "ST"}


def K(name):
    return next(iter(testing.obfuscated({name: 0})))


def state(seed, name="", ua=0, owner=None, pos=(1.0, 2.0, 3.0)):
    return {"SeedValue": seed, "UniqueId": f"{seed}", "UniverseAddress": ua,
            "Position": list(pos), "Name": name, "Population": 9 if name else 0,
            "Owner": {**(owner or {"UID": "", "LID": "", "USN": "", "PTK": ""}), "TS": 0},
            "Perks": [], "BuildingStates": [], "Stats": []}


def history(seed=0, claimed=0.0):
    return {"SeedValue": seed, "PlayerClaimedTime": claimed}


def endpoint(ua, pos, kind="Settlement", name="Haven"):
    g = {"VoxelX": ua & 0xFFF, "VoxelY": (ua >> 24) & 0xFF, "VoxelZ": (ua >> 12) & 0xFFF,
         "SolarSystemIndex": (ua >> 40) & 0xFFF, "PlanetIndex": (ua >> 52) & 0xF}
    return {"UniverseAddress": {"RealityIndex": (ua >> 32) & 0xFF, "GalacticAddress": g},
            "Position": list(pos), "Facing": [0, 0, 1], "TeleporterType": kind, "Name": name,
            "CalcWarpOffset": True, "IsFeatured": False, "IsFavourite": False}


HAVEN_UA = (1 << 52) | (2 << 40) | (3 << 32) | (4 << 24) | (5 << 12) | 6


def psd(states, hist, local=(), ports=(), ring=0, owner=None, bases=True):
    return {"SettlementStatesV2": list(states) + [state(0)] * (100 - len(states)),
            "SettlementHistory": list(hist) + [history()] * (4 - len(hist)),
            "SettlementLocalSaveData": list(local),
            "SettlementStateRingBufferIndexV2": ring, "TeleportEndpoints": list(ports),
            "PersistentPlayerBases": [{"BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
                                       "Owner": {**(owner or MINE), "TS": 5}, "Objects": [],
                                       "LastEditedById": "", "LastEditedByUsername": ""}]
            if bases else []}


def save(p):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": p}})


def source_save():
    return save(psd([state(9, "Haven", HAVEN_UA, THEIRS), state(7, "Other's", 1, {"UID": "5"})],
                    [history(9, 100.5)], local=[{"Seed": 9, "BuildingSeeds": [1, 2]}],
                    ports=[endpoint(HAVEN_UA, (1.0, 2.0, 3.0))], owner=THEIRS))


def P(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def test_a_save_s_claimed_settlements_are_listed_with_their_names():
    (haven,) = settlements.claimed(source_save())
    assert (haven.name, haven.seed, haven.state, haven.local, haven.endpoint) == (
        "Haven", 9, 0, 0, 0)


def test_a_settlement_goes_in_with_its_history_local_data_and_teleporter_owned_there():
    source = source_save()
    target = save(psd([state(3, "Mine", 77, MINE)], [history(3, 50.0)], ring=1))
    (haven,) = settlements.claimed(source)
    edit = settlements.copy_settlement(source, haven, target)
    assert edit.what == "copy settlement 'Haven' in from another save"
    # the two saves then play it apart (never synced back into a save)
    assert "play it separately" in edit.ask and edit.ask.endswith("Copy it?")
    after = P(applied(target, edit))
    states = api.items(after, "SettlementStatesV2")
    placed = [i for i, s in enumerate(states) if api.get(s, "SeedValue") == 9]
    assert len(placed) == 1 and placed[0] not in (0, 1)        # not the target's, not at ring
    owner = states[placed[0]][K("Owner")]
    assert (owner[K("UID")], owner[K("LID")]) == ("2002", "L2")
    assert api.get(states[placed[0]], "Name") == "Haven"
    claimed = [api.get(h, "SeedValue") for h in api.items(after, "SettlementHistory")
               if api.get(h, "PlayerClaimedTime") > 0]
    assert sorted(claimed) == [3, 9]
    assert [api.get(x, "Seed") for x in api.items(after, "SettlementLocalSaveData")] == [9]
    ports = api.items(after, "TeleportEndpoints")
    assert [api.get(p, "TeleporterType") for p in ports] == ["Settlement"]
    assert [s.seed for s in settlements.claimed(applied(target, edit))] == [3, 9]


def test_a_cached_copy_of_the_same_settlement_is_overwritten_not_doubled():
    source = source_save()
    target = save(psd([state(4, "", 1), state(9, "Haven", HAVEN_UA, {"UID": "1001"})], [],
                      ring=5))
    (haven,) = settlements.claimed(source)
    after = P(applied(target, settlements.copy_settlement(source, haven, target)))
    assert [i for i, s in enumerate(api.items(after, "SettlementStatesV2"))
            if api.get(s, "SeedValue") == 9] == [1]


@pytest.mark.parametrize("target_psd, match", [
    (psd([state(s, f"S{s}", s, MINE) for s in (1, 2, 3, 4)],
         [history(s, 10.0) for s in (1, 2, 3, 4)]), "4 settlements"),
    (psd([state(2, "Here", HAVEN_UA, MINE)], [history(2, 10.0)]), "planet"),
    (psd([state(9, "Haven", HAVEN_UA, MINE)], [history(9, 10.0)]), "already"),
    (psd([], [], bases=False), "no base of yours"),
])
def test_what_the_game_would_reset_or_drop_is_not_copied(target_psd, match):
    source = source_save()
    (haven,) = settlements.claimed(source)
    with pytest.raises(EditError, match=match):
        settlements.copy_settlement(source, haven, save(target_psd))


def test_a_settlement_the_source_no_longer_claims_is_not_copied():
    source = source_save()
    (haven,) = settlements.claimed(source)
    gone = save(psd([state(9, "Haven", HAVEN_UA, THEIRS)], []))
    with pytest.raises(EditError, match="no longer"):
        settlements.copy_settlement(gone, haven, save(psd([], [])))


def test_seeds_and_addresses_written_as_hex_text_are_read_as_numbers():
    source = save(psd([state("0x9", "Haven", f"0x{HAVEN_UA:X}", THEIRS)],
                      [history("0x9", 100.5)], ports=[endpoint(HAVEN_UA, (1.0, 2.0, 3.0))],
                      owner=THEIRS))
    (haven,) = settlements.claimed(source)
    assert (haven.seed, haven.endpoint) == (9, 0)


def test_its_teleporter_is_the_settlement_one_at_its_address_wherever_it_stands():
    """Real saves: the teleporter stands away from the settlement's centre (up to ~500 u)."""
    source = save(psd([state(9, "Haven", HAVEN_UA, THEIRS)], [history(9, 100.5)],
                      ports=[endpoint(1, (1.0, 2.0, 3.0)), endpoint(HAVEN_UA, (90.0, 2.0, 3.0))],
                      owner=THEIRS))
    (haven,) = settlements.claimed(source)
    assert haven.endpoint == 1


def test_copy_a_settlement_on_the_saves_page_holds_the_change_and_writes_it(tmp_path,
                                                                             monkeypatch):
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gamedata import build_root
    from .test_gui import applied as applied_all
    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    plain = {"CommonStateData": {"SaveName": "A"}, "BaseContext": {"PlayerStateData": psd(
        [state(9, "Haven", HAVEN_UA, THEIRS)], [history(9, 100.5)],
        ports=[endpoint(HAVEN_UA, (1.0, 2.0, 3.0))], owner=THEIRS)}}
    testing.write_steam_save(live, 1, plain, name="A", saved_at=1_790_000_001)
    other = {"CommonStateData": {"SaveName": "B"}, "BaseContext": {"PlayerStateData": psd(
        [], [], ring=3)}}
    testing.write_steam_save(live, 2, other, name="B", saved_at=1_790_000_002)
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a[2]) or 0)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            a = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            assert actions.copy_settlement_to(window, a) is not None
            assert asked == ["Copy which settlement?", "Copy it into which save?"]
            applied_all(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [s.name for s in settlements.claimed(root)] == ["Haven"]
        finally:
            close(window)
