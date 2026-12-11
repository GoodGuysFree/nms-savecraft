"""Water worlds: only a purple system's Large, Medium or
Small bodies, never in a giant system, found from the address alone; Go to a planet never puts
the ship under their 1,500 m sea. Invented addresses and made-up saves."""
from __future__ import annotations

import math
import random

import pytest

from nms_savecraft import goto, systemgen, travel

from .test_goto_arrival_height import PURPLE, _arrive, _base_at, centres, save


def _purple_addresses(n, seed=78):
    rng = random.Random(seed)
    for _ in range(n):
        x, z = rng.randrange(-2000, 2000), rng.randrange(-2000, 2000)
        if math.isqrt(x * x + z * z) < 20:
            continue
        yield travel.address_of(0, (x, rng.randrange(-120, 120), z,
                                    rng.randrange(0x3E9, 0x42A)))


def test_water_worlds_are_purple_large_medium_or_small_bodies_of_systems_without_a_giant():
    with_one = systems = 0
    for ua in _purple_addresses(1500):
        s = systemgen.system(ua)
        if s["Type"]["value"] != 4:
            continue
        systems += 1
        water = systemgen.water_worlds(ua)
        assert len(water) == len(s["bodies"])
        for flag, body in zip(water, s["bodies"]):
            assert not flag or body["size"] != 3            # never a moon
        if s["IsGiantSystem"] or s["IsGasGiantSystem"]:
            assert not any(water)
        with_one += any(water)
    # about 1 purple system in 6 has one (17,073 of 98,479)
    assert systems > 1000 and 0.12 < with_one / systems < 0.23, (with_one, systems)


def test_no_other_star_has_one():
    rng = random.Random(7)
    for _ in range(300):
        ua = travel.address_of(0, (rng.randrange(100, 2000), 0, rng.randrange(100, 2000),
                                   rng.randrange(1, 0x7B)))
        if systemgen.system(ua)["Type"]["value"] != 4:
            assert not any(systemgen.water_worlds(ua))


def test_the_floor_by_kind():
    large, moon = {"size_name": "Large", "is_moon": False}, {"size_name": "Moon", "is_moon": True}
    assert goto.floor_of(large, purple=False) == goto.FLOOR_STANDARD == 220
    assert goto.floor_of(moon, purple=True) == goto.FLOOR_STANDARD        # a purple moon: 10 m
    assert goto.floor_of(large, purple=True) == goto.FLOOR_PURPLE == 550
    assert goto.floor_of(large, purple=True, water=True) == goto.FLOOR_WATER == 1600


def test_known_ground_on_a_water_world_never_puts_the_ship_under_its_sea(monkeypatch):
    """An underwater base 300 m up, 300 m from the spot: 550 m would be 950 m under water."""
    monkeypatch.setattr(systemgen, "water_worlds", lambda ua: [True] * 16)
    plain = _base_at(save(), PURPLE, 1, 10.0, 20.0, 300.0)
    km = 1000.0 / centres(PURPLE)["bodies"][0]["radius"]
    base = plain["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"][-1]
    r = centres(PURPLE)["bodies"][0]["radius"] + 300.0
    base["Position"] = [c * r for c in goto.unit_at(10.0 + math.degrees(0.3 * km), 20.0)]
    edit, high, body = _arrive(plain, PURPLE, 1, 10.0, 20.0)
    if body["is_moon"]:
        pytest.skip("that slot is a moon here")
    assert high == pytest.approx(goto.FLOOR_WATER)
    assert "about 1,300 m above the ground (known from the base 'Near'" in edit.ask
