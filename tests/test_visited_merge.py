"""Every system visited, merged: each VisitedSystems
entry decoded (no galaxy in it), its galaxy from what the saves say elsewhere of that system, or
carried from the next newer entry; the planets visited; the other places the saves name; a name.
Made-up numbers."""
from __future__ import annotations

from nms_savecraft import visited


def entry(x, y, z, s, planets=()):
    """A VisitedSystems entry as the game packs it."""
    mask = sum(1 << (p - 1) for p in planets)
    return (mask & 0xFFFF) << 44 | (s & 0xFFF) << 32 | (z & 0xFFF) << 20 | (y & 0xFF) << 12 \
        | (x & 0xFFF)


def ua(g, x, y, z, s):
    return visited.address(g, (x & 0xFFF, y & 0xFF, z & 0xFFF, s))


def facts(visits, galaxy=0, evidence=(), names=()):
    return {"visited": {"base": list(visits)}, "current": {"base": galaxy},
            "evidence": [list(e) for e in evidence], "names": [list(n) for n in names]}


def test_an_entry_decodes_as_the_game_packs_it():
    assert visited.decode(entry(-5, 3, 100, 0x12, (2, 4))) == ((0xFFB, 3, 100, 0x12), (2, 4))


def test_the_galaxy_is_the_evidence_s_else_carried_from_the_next_newer_entry():
    a, b, c = (1, 1, 1, 0x11), (2, 2, 2, 0x22), (3, 3, 3, 0x33)
    rows = visited.merge([facts([entry(*a), entry(*b), entry(*c, (1,))], galaxy=9,
                                evidence=[(ua(9, *b), "teleport")])])
    by = {r.system: r for r in rows}
    assert by[c].galaxy == 9 and by[c].inferred and by[c].planets == (1,)   # carried from now
    assert by[b].galaxy == 9 and not by[b].inferred                         # evidence
    assert by[a].galaxy == 9 and by[a].inferred                             # carried


def test_a_galaxy_change_shows_in_the_evidence_and_carries_back():
    a, b = (1, 1, 1, 0x11), (2, 2, 2, 0x22)
    rows = visited.merge([facts([entry(*a), entry(*b)], galaxy=0,
                                evidence=[(ua(7, *a), "base"), (ua(0, *b), "trade")])])
    assert {r.system: (r.galaxy, r.inferred) for r in rows} == {a: (7, False), b: (0, False)}


def test_two_galaxies_of_evidence_take_the_carried_one_or_none():
    a = (1, 1, 1, 0x11)
    both = [(ua(0, *a), "base"), (ua(9, *a), "teleport")]
    def visit(rows):
        (row,) = [r for r in rows if "visited" in r.sources]
        return row
    rows = visited.merge([facts([entry(*a)], galaxy=9, evidence=both)])
    assert visit(rows).galaxy == 9
    assert {(r.galaxy, r.sources) for r in rows} == {(0, ("base",)), (9, ("visited", "teleport"))}
    # neither the carried one: the same coordinates in two galaxies are two places, each
    # listed as two separate locations
    rows = visited.merge([facts([entry(*a, (2,))], galaxy=3, evidence=both)])
    assert sorted((r.galaxy, r.sources, r.planets, r.candidates) for r in rows) == [
        (0, ("visited", "base"), (2,), (0, 9)), (9, ("visited", "teleport"), (2,), (0, 9))]


def test_a_system_is_first_seen_in_the_oldest_version_that_lists_it():
    """Systems sort by the date of the first visit; the game keeps no dates:
    the oldest save or vault version listing it."""
    a, b = (1, 1, 1, 0x11), (2, 2, 2, 0x22)
    new = dict(facts([entry(*a), entry(*b)]), time=200)
    old = dict(facts([entry(*a)]), time=100)
    by = {r.system: r for r in visited.merge([new, old])}
    assert by[a].first_seen == 100 and by[b].first_seen == 200
    (row,) = visited.merge([facts([entry(*a)])])
    assert row.first_seen is None                     # no time given


def test_versions_merge_their_planets_and_the_other_places_are_systems_too():
    a, b = (1, 1, 1, 0x11), (4, 4, 4, 0x44)
    rows = visited.merge([facts([entry(*a, (1,))]), facts([entry(*a, (3,))],
                                                         evidence=[(ua(0, *b), "teleport")])])
    by = {r.system: r for r in rows}
    assert by[a].planets == (1, 3) and by[a].sources == ("visited",)
    assert by[b].sources == ("teleport",) and by[b].galaxy == 0 and not by[b].inferred


def test_a_discovery_alone_is_no_system_of_its_own():
    a, b = (1, 1, 1, 0x11), (4, 4, 4, 0x44)
    rows = visited.merge([facts([entry(*a)], evidence=[(ua(0, *b), "discovery")])])
    assert [r.system for r in rows] == [a]


def test_a_system_s_name_is_the_one_given_it_matched_without_its_galaxy_byte():
    a = (1, 1, 1, 0x11)
    named = [(ua(0, *a) | 0x22 << 32, "Sol")]       # a galaxy byte that is no galaxy
    (row,) = visited.merge([facts([entry(*a)], galaxy=0, names=named)])
    assert row.name == "Sol"
    assert visited.name(row, None) == "Sol"
