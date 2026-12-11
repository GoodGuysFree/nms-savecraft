"""The names the game makes up (namegen), checked against known test vectors
(a reference implementation's self-test, matching the game's own behaviour). The generator's
arithmetic needs no data; the names need the real 7.14 set's tables, read only when they are
here."""
from __future__ import annotations

import pytest

from nms_savecraft import gamedata, namegen

from .conftest import newest_build  # noqa: E402
from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL) if REAL is not None else ""

RNG_VECTORS = [  # seed, mix64(seed), s0, s1, first three draws
    (0x0000000000000001, 0xB42315A67C505F06, 0x7C505F06, 0x977536F0, (0xA84FD186, 0xC6601042, 0x8D0FEF57)),
    (0x00000000DEADBEEF, 0x756F810A9D62074E, 0x9D62074E, 0xEF431B26, (0xBFE108C4, 0xD7F1B7BA, 0x90FD474D)),
    (0x123456789ABCDEF0, 0x28214C8AD8793265, 0xD8793265, 0xC23DA696, (0x480C9CF3, 0x5A166B07, 0x73C4AA24)),
    (0x0FEDCBA987654321, 0x0007F3ED61050C90, 0x61050C90, 0x6D929E78, (0xB822A088, 0x892E8E3D, 0x59CDD9AA)),
    (0x8000000000000000, 0xB108BE5F38880919, 0x38880919, 0x80998FCE, (0x0E3D37BF, 0xBC9B71F4, 0xA2CB9E78)),
]
# seed: ship (any class but Alien/Robot), living, robot, multi-tool, staff, frigate, freighter
ITEM_VECTORS = [
    (0x0000000000000001, "Otanonji RL2 ", "Yasnoa OU6", "Reforged-τξ", "Burning Chrono Scoop",
     "Discordant-θ", "MS-2 Kojiris", "SV-7 Uwakuchi"),
    (0x00000000DEADBEEF, "XE2 Omana", "The Missing Gremy", "Purged-φξ", "Harbinger of Viatigo-XIII",
     "Viatigo-μ", "MV-2 Egauras's Will", "CS-8 Hachizuo"),
    (0x123456789ABCDEF0, "Gravity End EM9", "Vushiemen LJ3", "ι-Reforged", "Overload of the Nexus",
     "ε-Snezha", "DSE-9 Kuwakka", "SS-4 Ushunatok"),
    (0x0FEDCBA987654321, "YP5 Binami", "Kahnekam JN7", "Shard-νι", "Destroyer of Molyandro-IV",
     "Molyandro-μ", "CV-5 Nihon", "CS-5 Ishiyosh"),
    (0x8000000000000000, "The Pillar of Gravity", "Argachady QT1", "Blessed-σ",
     "Arc Compressor Mark XIX", "Nazatez-γ", "DSE-5 Sakamots's Wings", "MV-7 Akisawani"),
]
OTHER_VECTORS = [  # kind, args, name
    ("freighter", (None,), "EV-1 Kunerpent"),
    ("frigate", (1, 5), "SSV Normandy SR1"), ("frigate", (1, 9), "Ship of the Damned"),
    ("frigate", (1, 6), "The Leviathan"),
    *(("exocraft", (i,), n) for i, n in enumerate(
        ["Roamer", "Nomad", "Colossus", "Pilgrim", "", "Nautilon", "Minotaur"])),     # 4: never named
    ("system", (0x00009A0045678123,), "Kostrak-Odfa"), ("system", (0x0000440902003001,), "Elyjar-Lidbar I"),
    ("station", (0x00009A0045678123,), "Kostrak-Odfa Station Alpha"),
    ("region", (0x00009A0045678123,), "Woiwnsit Fringe"),
    ("planet", (0xFEDCBA9876543210,), "Lebri III"), ("planet", (0x1111222233334444,), "Genemere"),
    ("galaxy", (0,), "Euclid Galaxy"), ("galaxy", (5,), "Ickjamatew Galaxy"),
    ("galaxy", (255,), "Odyalutai Galaxy"),
    ("creature", (0x0123456789ABCDEF, 0x0FEDCBA987654321), "B. Hiydrourea"),
]


@pytest.mark.parametrize("seed, mixed, s0, s1, draws", RNG_VECTORS)
def test_the_generator_s_arithmetic_is_the_game_s(seed, mixed, s0, s1, draws):
    assert namegen.mix64(seed) == mixed
    rng = namegen.Rng(mixed)
    assert (rng.s0, rng.s1) == (s0, s1)
    assert tuple(rng.next() for _ in range(3)) == draws


def test_a_set_without_name_tables_gives_no_generator(tmp_path):
    from .test_gamedata import build_root
    data = gamedata.GameData(build_root(tmp_path / "data"), "200")
    assert namegen.of(data) is None and namegen.of(None) is None


@pytest.fixture(scope="module")
def real():
    if REAL is None or not (REAL / "sets" / BUILD / "set.json").is_file():
        pytest.skip("no 7.14 game data here")
    gen = namegen.of(gamedata.GameData(REAL, BUILD))
    assert gen is not None, "the 7.14 set has no name tables (generator 1.6.0 or newer)"
    return gen


def test_a_made_up_word_is_the_game_s(real):
    rng = namegen.Rng(0)
    rng.s0, rng.s1 = 0xA7A7DA91, 0x299BB3FE
    assert real.word(rng, 5, 5, 8) == "otanonji"


@pytest.mark.parametrize("seed, ship, living, robot, tool, staff, frigate, freighter", ITEM_VECTORS)
def test_item_names_are_the_game_s(real, seed, ship, living, robot, tool, staff, frigate, freighter):
    for cls in range(len(namegen.SHIP_CLASSES)):
        want = {namegen.SHIP_ALIEN: living, namegen.SHIP_ROBOT: robot}.get(cls, ship)
        assert real.ship(seed, cls) == want
    assert real.multitool(seed) == tool and real.multitool(seed, True) == staff
    for cls in (0, 1, 2, 3, 4, 8, 10):
        assert real.frigate(seed, cls) == frigate
    assert real.frigate(seed, namegen.FRIGATE_LIVING) == living
    assert real.freighter(seed) == freighter


@pytest.mark.parametrize("kind, args, want", OTHER_VECTORS)
def test_other_names_are_the_game_s(real, kind, args, want):
    assert getattr(real, kind)(*args) == want


def test_the_stored_galaxy_words_are_the_generated_ones(real):
    assert all(real.galaxies[i] == real.galaxy_word(i) for i in range(5, namegen.GALAXY_COUNT))
