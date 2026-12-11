"""Terrain edits copied with a base, each test-first. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, share
from nms_savecraft.edits import EditError

from .test_base_copy import HOME_GA, MINE, THEIRS, P, applied, base, endpoint, home
from .test_terrain import T, edit, save, source, target


def big_store(own_protected: int, free: list, n: int = 130, pool: int = 400) -> dict:
    """A store of ``n`` buffers: every index not in ``free`` holds one edit of another
    planet, the first ``own_protected`` of them protected."""
    used = [i for i in range(n) if i not in free]
    prot = [False] * n
    for i in used[:own_protected]:
        prot[i] = True
    sizes = [0 if i in free else 1 for i in range(n)]
    edits = [edit(i + 1) for i in used] + [edit(0, 0)] * (pool - len(used))
    return {"BufferAnchors": [[float(i), 0.0, 0.0] for i in range(n)],
            "GalacticAddresses": [1000 + i for i in range(n)], "Edits": edits,
            "BufferSizes": sizes, "BufferAges": used + free, "BufferProtected": prot}


def protected_kept(t) -> list:
    """The buffers that keep their flag at load: the first 128 non-empty protected ones."""
    sizes, prot = api.get(t, "BufferSizes"), api.get(t, "BufferProtected")
    return [i for i, (s, p) in enumerate(zip(sizes, prot)) if s and p is True][:128]


def test_copied_buffers_never_push_the_target_s_own_out_of_the_128_protected():
    dst = save([base("HomePlanetBase", MINE, "Mine", ga=77)])
    P(dst)[next(k for k in P(dst) if api.get(P(dst), "TerrainEditData") is P(dst)[k])] = \
        testing.obfuscated(big_store(127, free=[0, 128, 129]))
    src = source()                                   # 2 buffers of its planet
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "128" in edit_.ask
    t = T(applied(dst, edit_))
    own = [i for i in range(1, 128)]
    assert set(own) <= set(protected_kept(t))        # every one of the target's own keeps it
    sizes, prot = api.get(t, "BufferSizes"), api.get(t, "BufferProtected")
    copied = [i for i, g in enumerate(api.get(t, "GalacticAddresses")) if g == HOME_GA and sizes[i]]
    assert len(copied) == 2 and sum(prot[i] is True for i in copied) == 1


def _doc(src=None):
    src = src or source()
    return json.loads(share.export_asset(src, home(src), 4234))


@pytest.mark.parametrize("damage", [
    lambda d: d["terrain"][0]["edits"].append({"junk": [1, 2, 3]}),
    lambda d: d["terrain"][0]["edits"].append({}),
    lambda d: d["terrain"][0]["edits"][0].update({k: "not a number" for k in list(
        d["terrain"][0]["edits"][0])[:1]}),
    lambda d: d["terrain"][0]["edits"][0].update({list(d["terrain"][0]["edits"][0])[1]: 300}),
    lambda d: d["terrain"][0]["edits"][0].update({list(d["terrain"][0]["edits"][0])[0]: 2**40}),
    lambda d: d["terrain"][0].update(anchor=[1e300, -1e300, 2.0]),
])
def test_a_base_file_s_edits_must_be_shaped_as_a_save_s(damage):
    doc = _doc()
    damage(doc)
    with pytest.raises(EditError, match="damaged"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_a_space_base_file_carries_no_terrain_and_takes_none():
    src = save([base("HomePlanetBase", THEIRS), base("PlayerSpaceBase", THEIRS, "Station",
                                                     pos=(9000.0, 0.0, 0.0))],
               [endpoint(HOME_GA, (10.0, 20.0, 30.0))],
               {1: (HOME_GA, [edit(11)], True)})
    doc = json.loads(share.export_asset(src, home(src, "Station"), 4234))
    assert doc["terrain"] == []
    doc["terrain"] = _doc()["terrain"]
    with pytest.raises(EditError, match="damaged"):
        share.read_shared(json.dumps(doc).encode("ascii"))


def test_a_base_whose_planet_edits_the_target_holds_already_asks_nothing_of_them():
    src = save([base("HomePlanetBase", THEIRS), base("HomePlanetBase", THEIRS, "Two",
                                                     pos=(5010.0, 20.0, 30.0))],
               [endpoint(HOME_GA, (10.0, 20.0, 30.0))],
               {1: (HOME_GA, [edit(11), edit(12)], True), 4: (HOME_GA, [edit(41)], False)})
    once = applied(target(), copies.copy_asset(src, home(src), target()))
    again = copies.copy_asset(src, home(src, "Two"), once)
    assert "terrain" not in (again.ask or "")
    assert api.get(T(applied(once, again)), "BufferSizes") == api.get(T(once), "BufferSizes")


def test_a_source_store_the_game_repairs_still_gives_its_buffers():
    src = source()
    t = api.get(P(src), "TerrainEditData")
    ages = list(api.get(t, "BufferAges"))
    ages[-1] = ages[0]                               # a repeated value: the loader repairs it
    t[next(k for k in t if api.get(t, "BufferAges") is t[k])] = ages
    edit_ = copies.copy_asset(src, home(src), target())
    assert "terrain" not in (edit_.ask or "")
    assert HOME_GA in api.get(T(applied(target(), edit_)), "GalacticAddresses")


def test_a_source_store_that_cannot_be_read_asks_that_its_edits_stay():
    src = source()
    t = api.get(P(src), "TerrainEditData")
    t[next(k for k in t if api.get(t, "BufferSizes") is t[k])] = ["x"] * 6
    edit_ = copies.copy_asset(src, home(src), target())
    assert "terrain" in edit_.ask and "stay" in edit_.ask
