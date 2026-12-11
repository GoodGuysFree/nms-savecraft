"""Copy to another save for a system visited (U30). One VisitedSystems entry, packed as the game
packs it, second to last (the system the player is in stays last); the oldest goes when 512 are
held; the list has no galaxy. Made-up saves."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, visited, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_gui import save

#: The system copied (X, Y, Z, index), with its second planet visited.
SYSTEM = (0x6E9, 0x01, 0x140, 0x22F)
#: Two systems the target's player was in, the second the one they are in now.
OLD, NOW = 0x0000_0001_0010_0123, 0x0001_0002_0020_0456


def _system(planets=(2,), context="base") -> api.Asset:
    return api.Asset(context=context, kind="system", index=None,
                     where=("VisitedSystems", "1", "0", *map(str, SYSTEM)),
                     key="system:1:0:" + ":".join(map(str, SYSTEM)), name="Sol", model=None,
                     cls=None, current=None, galaxy=0, address=None,
                     facts={"system": list(SYSTEM), "planets": list(planets), "sources": ["visited"],
                            "inferred": False, "candidates": [], "first_seen": None})


@pytest.fixture
def target(tmp_path):
    live = tmp_path / "st_76561198000000001"

    def make(visits):
        plain = save("Target")
        plain["BaseContext"]["PlayerStateData"]["VisitedSystems"] = list(visits)
        testing.write_steam_save(live, 2, plain, name="Target")
        return live
    with testing.game_closed():
        yield make, api.create_vault(tmp_path / "vault")


def _copied(live, vault, asset=None) -> list[int]:
    asset = asset or _system()
    ready = writer.prepare(Place(live, "steam", 2, "A"),
                           lambda root: copies.copy_asset(None, asset, root),
                           vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
    return [int(v, 16) if isinstance(v, str) else v
            for v in api.items(root, "BaseContext", "PlayerStateData", "VisitedSystems")]


def test_the_system_joins_the_list_second_to_last(target):
    make, vault = target
    after = _copied(make([OLD, NOW]), vault)
    assert after[0] == OLD and after[-1] == NOW             # where the player is stays last
    assert visited.decode(after[1]) == (SYSTEM, (2,))       # the planets visited go with it
    assert after[1] == visited.encode(SYSTEM, (2,)) and after[1] >> 60 == 0


def test_a_full_list_lets_its_oldest_go(target):
    make, vault = target
    full = [OLD + n for n in range(visited.MAX - 1)] + [NOW]
    after = _copied(make(full), vault)
    assert len(after) == visited.MAX                        # the game keeps the newest 512
    assert after[:-2] == full[1:-1] and after[-1] == NOW
    assert visited.decode(after[-2])[0] == SYSTEM


def test_an_empty_list_takes_it():
    plain = save("Target")
    root = api.parse_text(api.dumps(testing.obfuscated(plain)))
    edit = copies.copy_asset(None, _system(planets=()), root)
    assert edit.what == "copy the system 'Sol' in from another save"
    (change,) = edit.changes
    assert json.loads(change.raw) == [visited.encode(SYSTEM, ())]


def test_a_system_held_there_already_is_refused():
    plain = save("Target")
    plain["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [
        OLD, visited.encode(SYSTEM, (1, 3)), NOW]
    root = api.parse_text(api.dumps(testing.obfuscated(plain)))
    with pytest.raises(EditError, match="already"):
        copies.copy_asset(None, _system(), root)


def test_it_goes_into_the_game_picked():
    plain = save("Target")
    plain["ExpeditionContext"] = {"PlayerStateData": {"UniverseAddress": {"RealityIndex": 0},
                                                      "VisitedSystems": [NOW]}}
    root = api.parse_text(api.dumps(testing.obfuscated(plain)))
    edit = copies.copy_asset(None, _system(), root, "expedition")
    (change,) = edit.changes
    assert change.where[0] == "ExpeditionContext"           # the game it goes into
    assert json.loads(change.raw) == [visited.encode(SYSTEM, (2,)), NOW]


def _app(holds: bool):
    """A window with one other save, whose main game holds the system or not."""
    there = SimpleNamespace(place="there", facts=SimpleNamespace(room={}, systems={
        "visited": {"base": [OLD, visited.encode(SYSTEM, (5,)) if holds else NOW]}}))
    index = SimpleNamespace(everywhere=lambda c: [c])
    return SimpleNamespace(snapshot=SimpleNamespace(index=index,
                                                    live=SimpleNamespace(saves=[there])))


@pytest.mark.parametrize("holds", [True, False])
def test_a_save_whose_player_was_there_is_greyed(holds):
    """Only into a save that does not have it already: its player
    was in that system (any planets, any galaxy: the list says none)."""
    from nms_savecraft.gui import actions
    copy = SimpleNamespace(asset=_system(), place="here")
    why = actions._target_why(_app(holds), copy)
    assert why("there", "base") == (actions.HOLDS_IT if holds else "")
    assert why("there", "expedition") == ""


def test_a_system_s_card_offers_copy_to_another_save(app):  # noqa: F811
    from nms_savecraft import assets
    from nms_savecraft.gui import itemactions
    page = app.show("assets")
    snap = app.snapshot
    place = snap.live.saves[0].place
    c = assets.Copy(place, "First", 1, 1, 0, _system(), "visited")
    texts = [a.text for group in page.actions_of(c) for a in group]
    assert texts == ["Copy location", "Go there", "Copy to another save..."]
    copy_action = next(a for g in page.actions_of(c) for a in g
                       if a.text == "Copy to another save...")
    assert copy_action.changes and copy_action.why in ("", itemactions.NO_OTHER_STEAM)


from .test_gui import app, world  # noqa: E402, F401 - the fixtures
