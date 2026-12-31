"""Protect my bases (P97): the game's own multiplayer settings "Can add base parts" and "Can
delete base parts", two bits each in PlayerStateData.MultiplayerPrivileges (privileges 2 and
3; 0 No one .. 3 Anyone), on made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api

from nms_savecraft import basepermissions as bp
from nms_savecraft import problems
from nms_savecraft.edits import EditError

#: The game data's default save: add = Anyone (3), delete = Group & Friends (2).
DEFAULT = 704447


def _value(add, delete, rest=DEFAULT):
    v = rest & ~((3 << 4) | (3 << 6))
    return v | (add << 4) | (delete << 6)


def _save(base=DEFAULT, expedition=None, field=True):
    def psd(v):
        return {"MultiplayerPrivileges": v} if field else {}
    root = {"CommonStateData": {"SaveName": "Bases"}, "BaseContext": {"PlayerStateData": psd(base)}}
    if expedition is not None:
        root["ExpeditionContext"] = {"PlayerStateData": psd(expedition)}
    return json.loads(api.dumps_named(root))


def _applied(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def test_the_default_save_reads_as_add_anyone_delete_group_and_friends():
    assert bp.privileges(_save(), "base") == {bp.ADD: 3, bp.DELETE: 2}
    assert bp.said(bp.privileges(_save(), "base")) == (
        "Can add base parts: Anyone; Can delete base parts: Group & Friends")


def test_protect_sets_both_to_no_one_in_every_part_and_keeps_the_other_privileges():
    root = _save(expedition=_value(3, 3))
    edit = bp.protect(root)
    assert len(edit.changes) == 2 and "main game and the expedition" in edit.what
    after = _applied(root, edit)
    for context in ("base", "expedition"):
        assert bp.privileges(after, context) == {bp.ADD: 0, bp.DELETE: 0}
        before, now = bp.value(root, context), bp.value(after, context)
        keep = ~((3 << 4) | (3 << 6))
        assert before & keep == now & keep          # every other privilege as it was
    with pytest.raises(EditError, match="No one already"):
        bp.protect(after)


def test_a_save_open_to_anyone_is_a_problem_fixed_in_one_change():
    root = _save(expedition=_value(0, 0))
    (p,) = problems.base_permissions(problems.Look(root))
    assert not p.warning and p.asset == "Base" and p.context == ""
    assert "Can add base parts: Anyone" in p.words and "main game" in p.words
    assert "expedition:" not in p.words                 # its expedition is No one already
    assert "not tried in the game" in p.fix and "in the main game (" in p.fix
    assert "expedition" not in p.fix                    # only the part it changes (review)
    assert "Friends only" in p.fix
    after = _applied(root, problems.fix_edit(root, p))
    assert problems.base_permissions(problems.Look(after)) == []
    assert any(q.kind == "permissions" for q in problems.check(problems.Look(root)))


def test_friends_or_no_one_or_no_field_is_no_problem():
    assert problems.base_permissions(problems.Look(_save(_value(0, 2)))) == []
    assert problems.base_permissions(problems.Look(_save(_value(1, 1)))) == []
    assert problems.base_permissions(problems.Look(_save(field=False))) == []
    # delete at Anyone alone is one too
    (p,) = problems.base_permissions(problems.Look(_save(_value(0, 3))))
    assert "Can delete base parts: Anyone" in p.words and "in the main game (" in p.fix
    assert "start with Can add base parts: Anyone and Can delete base parts: Group" in p.words


def _pvp(v, pvp):
    return (v & ~(3 << 2)) | (pvp << 2)


def test_pvp_at_anyone_is_a_suggestion_set_to_no_one_alone():
    """GGF 2026-12-31: 'PVP setting is Anyone' is a suggestion to switch off (privilege 1,
    "Allow PVP with", NMS-Unpack docs/multiplayer-base-permissions.md); every other privilege
    stays as it is."""
    root = _save(_pvp(DEFAULT, 3), expedition=_pvp(DEFAULT, 0))
    assert bp.pvp_open(root) == ["base"]
    (p,) = problems.pvp_open(problems.Look(root))
    assert p.suggestion and not p.warning and p.fix and "the main game" in p.fix
    assert "expedition" not in p.fix and "not tried in the game" in p.fix
    after = _applied(root, problems.fix_edit(root, p))
    assert bp.pvp_open(after) == []
    before, now = bp.value(root, "base"), bp.value(after, "base")
    assert now == before & ~(3 << 2)                # only the PvP bits changed
    assert problems.pvp_open(problems.Look(_save(_pvp(DEFAULT, 1)))) == []   # Friends only
    with pytest.raises(EditError, match="not Anyone"):
        bp.pvp_off(after)


def test_base_permissions_are_a_suggestion_not_a_problem():
    (p,) = problems.base_permissions(problems.Look(_save(_value(3, 3))))
    assert p.suggestion and not p.warning and p.fix


def test_suggestions_are_not_counted_and_have_their_own_mark_and_filter():
    from nms_savecraft.gui import pages_problems as pp
    p = problems.Problem("pvp", "x", "y", suggestion=True)
    w = problems.Problem("orb", "x", warning=True)
    bad = problems.Problem("auth", "x", "y")
    assert [pp._counted(q) for q in (p, w, bad)] == [False, False, True]
    assert [pp.MARKS[pp._tier(q)] for q in (p, w, bad)] == [
        pp.SUGGESTION_MARK, pp.WARNING_MARK, pp.PROBLEM_MARK]
    assert pp.SHOWN[pp.SHOW_FIXABLE] == {"problem", "suggestion"}
    assert pp.SHOWN[pp.SHOW_SUGGESTIONS] == {"suggestion"}
