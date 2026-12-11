"""What changed in the save format between two game versions: shapes (paths
and types, never values), their differences, and the report over many playthroughs."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import formatdiff


def test_a_shape_holds_paths_and_types_never_values():
    root = testing.obfuscated({"PlayerStateData": {"Units": 5, "Name": "secret", "Ships": [
        {"Name": "A", "Seed": None}, {"Name": "B", "Seed": [True, "0x1"]}]}})
    names = {k: n for n in ("PlayerStateData", "Units", "Name", "Ships", "Seed")
             for k in testing.obfuscated({n: 0})}
    got = formatdiff.shape(root, names)
    assert got == {"PlayerStateData": "object", "PlayerStateData.Units": "number",
                   "PlayerStateData.Name": "text", "PlayerStateData.Ships": "list",
                   "PlayerStateData.Ships[]": "object", "PlayerStateData.Ships[].Name": "text",
                   "PlayerStateData.Ships[].Seed": "list", "PlayerStateData.Ships[].Seed[]": "bool|text"}
    assert "secret" not in repr(got)


def test_a_diff_says_what_came_went_and_changed_type():
    old = {"A": "object", "A.x": "number", "A.gone": "text", "A.t": "number"}
    new = {"A": "object", "A.x": "number", "A.new": "object", "A.new.y": "bool", "A.t": "text"}
    d = formatdiff.diff(old, new)
    assert d.added == {"A.new": "object", "A.new.y": "bool"}
    assert d.removed == {"A.gone": "text"} and d.retyped == {"A.t": ("number", "text")}


def test_the_report_counts_a_change_once_per_pair_by_its_top_field():
    d1 = formatdiff.diff({"A": "object"}, {"A": "object", "A.new": "object", "A.new.y": "bool"})
    d2 = formatdiff.diff({"A": "object"}, {"A": "object", "A.new": "object"})
    text = formatdiff.report([d1, d2], 4233, 4234)
    assert "| `A.new` | object | 2 of 2 |" in text and "A.new.y" not in text
    assert "## Removed" in text and "Nothing." in text


class _Member:
    def __init__(self, pid, base, ts, valid=True):
        self.pid, self.base_version, self.meta_ts, self.valid = pid, base, ts, valid


class _Entry:
    def __init__(self, *members):
        self.id, self.members = "e", members


class _Reader:
    def __init__(self, *entries):
        self._entries = entries

    def entries(self):
        return list(self._entries)


def test_a_pair_is_the_last_older_and_the_first_newer_of_one_playthrough():
    a_old1, a_old2, a_new1, a_new2 = (_Member("a", 4233, 1), _Member("a", 4233, 5),
                                      _Member("a", 4234, 9), _Member("a", 4234, 7))
    only_old = _Member("b", 4233, 3)
    reader = _Reader(_Entry(a_old1, a_new1), _Entry(a_old2, a_new2, only_old))
    pairs = formatdiff.pairs_in_vault(reader, 4233, 4234)
    assert [(old[1], new[1]) for old, new in pairs] == [(a_old2, a_new2)]
