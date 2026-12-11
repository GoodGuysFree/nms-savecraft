"""Settlement copies: each a test that failed before its fix. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import settlements
from nms_savecraft.edits import EditError

from .test_settlements import (HAVEN_UA, MINE, THEIRS, P, applied, endpoint, history, psd,
                               save, source_save, state)


def test_a_cached_copy_at_the_ring_index_is_not_left_where_the_next_visit_writes():
    """The game's rule: never put it at the ring index (the next
    visit overwrites an owned entry there), or advance the index past it. The target's cached
    copy of the same seed sits at the ring index: the copy goes over it and the index stays."""
    source = source_save()
    target = save(psd([state(4, "", 1), state(9, "Haven", HAVEN_UA, {"UID": "1001"})], [],
                      ring=1))
    (haven,) = settlements.claimed(source)
    after = P(applied(target, settlements.copy_settlement(source, haven, target)))
    placed = [i for i, s in enumerate(api.items(after, "SettlementStatesV2"))
              if api.get(s, "SeedValue") == 9]
    ring = api.get(after, "SettlementStateRingBufferIndexV2")
    assert len(placed) == 1
    assert placed[0] != ring, "the copied, owned settlement is the next visit's slot"


def test_a_second_settlement_on_a_planet_goes_in_when_both_have_local_data():
    """The game's rule: one owned per planet *unless it has local data*, and local
    data 'is required when the target already owns another settlement on the same
    planet address'. Both have it, so the game keeps both; Savecraft refuses, saying the game
    keeps one per planet. (A fix must keep the other settlement's teleporter: the copy now
    replaces the target's Settlement teleporter at that address, and must still refuse when
    the target's one there has no local data, which the game would drop.)"""
    source = source_save()                      # Haven on HAVEN_UA, local data Seed 9
    here = endpoint(HAVEN_UA, (900.0, 2.0, 3.0), name="Here")
    target = save(psd([state(2, "Here", HAVEN_UA, MINE, pos=(900.0, 2.0, 3.0))],
                      [history(2, 10.0)], local=[{"Seed": 2, "BuildingSeeds": [5]}],
                      ports=[here], ring=50))
    (haven,) = settlements.claimed(source)
    after = applied(target, settlements.copy_settlement(source, haven, target))
    assert sorted(s.seed for s in settlements.claimed(after)) == [2, 9]
    assert sorted(api.get(p, "Name") for p in api.items(P(after), "TeleportEndpoints")) == [
        "Haven", "Here"]
    bare = save(psd([state(2, "Here", HAVEN_UA, MINE)], [history(2, 10.0)], ring=50))
    with pytest.raises(EditError):
        settlements.copy_settlement(source, haven, bare)


def test_an_older_core_is_not_reported_as_a_target_with_no_base(monkeypatch):
    """Savecraft names no core version it needs, and the core's version did not move when
    ``rehomed`` came to take a settlement state. An older core refuses such a state ("that is
    not a base record": ``if not privacy.is_base(entry)``), imitated here through the public
    api only; Savecraft tells the user the target has no base of theirs, which is false
    (copies.interior_from_file tells the two apart)."""
    real = api.rehomed

    def older_core(entry, target, context="base", *, platform=None):
        if not (isinstance(entry, dict) and isinstance(
                entry.get(next(iter(testing.obfuscated({"BaseType": 0})))), dict)):
            raise api.EditRefused("that is not a base record")
        return real(entry, target, context, platform=platform)
    monkeypatch.setattr(api, "rehomed", older_core)
    source = source_save()
    target = save(psd([state(3, "Mine", 77, MINE)], [history(3, 50.0)], ring=1))
    (haven,) = settlements.claimed(source)
    with pytest.raises(EditError) as got:
        settlements.copy_settlement(source, haven, target)
    assert "no base of yours" not in str(got.value), str(got.value)


def test_no_settlement_is_asked_for_when_there_is_no_save_to_copy_it_into(
        tmp_path, monkeypatch):
    """GUI order (the codebase's rule: why, before any question): with no other
    Steam save, the user is first asked which settlement, then told there is nowhere to put
    it (copy_to checks its targets before any question)."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gamedata import build_root
    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    plain = {"CommonStateData": {"SaveName": "A"}, "BaseContext": {"PlayerStateData": psd(
        [state(9, "Haven", HAVEN_UA, THEIRS)], [history(9, 100.5)],
        ports=[endpoint(HAVEN_UA, (1.0, 2.0, 3.0))], owner=THEIRS)}}
    testing.write_steam_save(live, 1, plain, name="A", saved_at=1_790_000_001)
    api.create_vault(tmp_path / "vault")
    asked, told = [], []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append(a[2]) or 0)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            a = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            assert actions.copy_settlement_to(window, a) is None
            assert told == ["There is no other save to copy it into."]   # Xbox too (2026-12-02)
            assert asked == [], "asked which settlement before saying it cannot go anywhere"
        finally:
            close(window)


def test_a_history_entry_of_the_same_seed_is_not_doubled():
    """The target's history still names the settlement (time > 0) though its state is gone
    (the game's rule: an owned entry at the ring index is overwritten by the next visit; the
    history, a separate array, stays). ``claimed`` skips that entry, so the copy writes a
    second history entry of the same seed into a free slot: one settlement takes two of the
    4, and ``claimed`` then lists it twice (the GUI shows it twice, the 4-cap counts it
    twice). Either reuse that entry or refuse; never two of one seed."""
    source = source_save()
    target = save(psd([state(3, "Mine", 77, MINE)], [history(3, 50.0), history(9, 60.0)],
                      ring=1))
    (haven,) = settlements.claimed(source)
    try:
        edit = settlements.copy_settlement(source, haven, target)
    except EditError:
        return
    after = applied(target, edit)
    seeds = [api.get(h, "SeedValue") for h in api.items(P(after), "SettlementHistory")
             if api.get(h, "PlayerClaimedTime") > 0]
    assert sorted(seeds) == [3, 9], seeds
    assert [s.seed for s in settlements.claimed(after)] == [3, 9]
