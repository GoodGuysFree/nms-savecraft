"""A base copy near other bases, a base with no teleporter, and writes settled elsewhere,
each a test that failed before its fix. Made-up saves only; no real dialog opens."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import copies
from nms_savecraft.edits import EditError

from .test_base_copy import HOME_GA, P, THEIRS, applied, base, home, save, source, target
from .test_gui import close, open_app, pump, world  # noqa: F401 - world is a fixture

OTHER = {"UID": "3003", "LID": "L3", "USN": "", "PTK": "ST"}


def test_a_base_100_u_from_another_player_s_base_on_that_planet_goes_in_unasked():
    """The game's claim test weighs every base on the
    planet, own, external, friends' or generated (type 0 or mask 0xC14 = 2, 4, 10, 11), and
    refuses a claim within 300 u (2000 u of a featured one). A save keeps the other players'
    bases it has met (ExternalPlanetBase; 418 of the 420 expedition bases on the real saves).
    copy_base weighs only the target's own HomePlanetBase/PlayerSpaceBase records, so a copy
    100 u from another player's base is neither refused nor asked about."""
    src = source()
    dst = target(base("ExternalPlanetBase", OTHER, "Theirs", pos=(110.0, 20.0, 30.0)))
    try:
        edit = copies.copy_asset(src, home(src), dst)
    except EditError:
        return                                  # refused: what the game does on a claim
    # a question of its own, besides every copied base's warning
    from nms_savecraft.edits import unwarned
    assert unwarned(edit.ask, {copies.UPLOADED_COPY_WARNING})[0], \
        "copied 100 u from another player's base with no refusal or question"


def test_a_base_whose_save_has_no_teleporter_for_it_goes_in_with_none():
    """The game never makes a base's teleporter; "add one ...
    build it as the game does" (Base, the base's address, its Position, Facing = Forward,
    Name = Name, CalcWarpOffset true). 23 of the 254 real home bases have none in their own
    save. copy_base only copies the source's endpoint, so such a base arrives in the other
    save with no teleporter: it cannot be teleported to there."""
    src = save([base("HomePlanetBase", THEIRS)])            # no Base endpoint for it
    dst = target()
    after = P(applied(dst, copies.copy_asset(src, home(src), dst)))
    ports = [p for p in api.items(after, "TeleportEndpoints")
             if api.get(p, "TeleporterType") == "Base"]
    assert len(ports) == 1, "the copied base has no teleporter in the target"
    assert copies.packed_address(api.get(ports[0], "UniverseAddress")) == HOME_GA
    assert api.get(ports[0], "Position") == [10.0, 20.0, 30.0]


def test_a_write_settled_only_elsewhere_is_never_told_when_one_here_waits_too(
        world, tmp_path, monkeypatch):  # noqa: F811 - the fixture
    """A write that stopped in another vault offers no choice, so the
    window tells of it once at start. When a write of this vault waits for a choice as well,
    writer.open_session raises Interrupted with the choice items only; settle offers those,
    _offered stays True, and the other vault's write is never told in this window."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import writer as w
    from nms_savecraft.gui import actions
    live, settings, cache = world
    api.create_vault(tmp_path / "vault")
    here = SimpleNamespace(op_id="op1", app="nms-savecraft", text="It stopped.",
                           recommended="back", choices=("forward", "back", "leave"))
    elsewhere = SimpleNamespace(
        op_id="op2", app="nms-savecraft", recommended="none", choices=(),
        text="A change to Steam slot 2 was interrupted while another vault was in use; its "
             "records are in that vault. Choose that vault again to finish it or put it back "
             "before playing.")
    waiting = [here, elsewhere]
    monkeypatch.setattr(api.LiveSession, "interrupted", lambda self: list(waiting))
    # a stopped write faked without a journal line: the quick look would find none
    from nms_savecraft import writer as _writer
    monkeypatch.setattr(_writer, "look_needed", lambda *_a, **_k: True)
    monkeypatch.setattr(actions, "choose", lambda parent, app, q, names, **_k: 1)
    done, told = [], []

    def resolve(session, op, choice, confirmed=()):
        done.append((op, choice))
        waiting.remove(here)
        return SimpleNamespace(status="rolled_back", text="")
    monkeypatch.setattr(w, "resolve", resolve)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: bool(done))
            pump(window, lambda: any("another vault" in t for t in told), seconds=5)
            assert done == [("op1", "back")]
            assert any("another vault" in t for t in told), told
        finally:
            close(window)
