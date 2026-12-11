"""The planet centres Go there needs: Savecraft's systemgen matches the game's own behaviour,
checked here against known vectors (invented addresses; every expected value is what the game
gives for them, build 185034)."""
from __future__ import annotations

import math
import struct

import pytest

from nms_savecraft.namegen import f32
from nms_savecraft.systemgen import (F_KM, State, attributes, body_radius, planet_positions,
                                     system, texts, up_at, voxel)

SYSTEM_VECTORS = [
    ('random 1', 0x00F238F835DAA570,
     (0, 4, 1, 0, 0, 0, 6, 0, 0, 0, 0, 0, 1, 4),
     ((0xDEC9314E177EE7FE, 2, -1), (0xC6CE0F630F9F112F, 0, -1), (0xF0E966CC88C53207, 3, 1),
      (0x72FE5D671EF3CC57, 0, -1), (0x50FE2C7936EF186B, 2, -1), (0x8AA04D8E01FA545F, 1, -1),)),
    ('random 2', 0x00A2AC7736C68C2A,
     (0, 0, 1, 2, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1),
     ((0x3A78B1F625228B07, 1, -1), (0x8155D3549FAE6A7E, 2, -1),)),
    ('random 3', 0x00DB5BE2678F1F9D,
     (0, 1, 1, 0, 1, 0, 1, 2, 0, 0, 0, 0, 1, 1),
     ((0x6B9E65F7FD166EF8, 0, -1), (0xE5742209D178098F, 1, -1), (0x2E4FBD6726F51A41, 0, -1),)),
    ('pirate', 0x001EA1D7D146E18A,
     (0, 0, 3, 3, 0, 0, 3, 1, 0, 1, 0, 0, 0, 0),
     ((0xB8F1A2451A11715F, 1, -1), (0xA85FD19B17EEF48A, 0, -1), (0x9DD18FF800CCA1C9, 3, 1),
      (0xE3ADC1F9DC32E846, 0, -1),)),
    ('abandoned', 0x0083F0AB3E3D902A,
     (4, 5, 0, 0, 2, 0, 0, 2, 1, 0, 0, 0, 0, 0),
     ((0xDBFC6E75BD3D90EC, 2, -1), (0x912FFEC9DC95D03E, 2, -1),)),
    ('empty (Race None)', 0x0011B283A9784D2D,
     (2, 5, 1, 0, 7, 0, 1, 1, 0, 0, 0, 0, 0, 0),
     ((0x2142BE1314D26158, 1, -1), (0x3AFF3326F32C5CB1, 2, -1),)),
    ('guide star', 0x0050520C5FBF5ED3,
     (0, 3, 1, 1, 1, 0, 4, 1, 0, 0, 0, 0, 1, 2),
     ((0x2F9BDD01502D0544, 1, -1), (0xE6BF19CED882ED57, 0, -1), (0x5E415C9AB65EE25B, 3, 1),
      (0xC5E9955ABE9C1D5E, 3, 1), (0xD7E21DA263780EAE, 2, -1),)),
    ('black hole (system 0x79)', 0x00407934E1D83F83,
     (0, 4, 3, 3, 1, 3, 6, 0, 0, 1, 0, 0, 0, 0),
     ((0x85AC2A49C4BC2296, 0, -1), (0xD2E5D0E07C688FFC, 3, 0), (0x19C4C10AA47D7294, 0, -1),
      (0xC83CEF3834394AA8, 3, 2), (0x522F28E73272A2E8, 3, 2), (0x6325A490286A382F, 2, -1),)),
    ('Atlas station (system 0x7A)', 0x00107A395BEA5AAE,
     (0, 5, 1, 1, 2, 1, 2, 2, 0, 0, 0, 0, 0, 0),
     ((0x83B711A639818807, 1, -1), (0x87EB78F138DC39D5, 0, -1), (0xBD68FC771AEB982D, 0, -1),
      (0x83CF4EC98DB8AD55, 2, -1),)),
    ('purple, no giant', 0x0023EEF3337DC818,
     (4, 4, 1, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0, 2),
     ((0x1EBFCA81CAA8C0AF, 0, -1), (0x1A12BA6768DF3E22, 2, -1), (0xE9459267E4204B8E, 1, -1),
      (0x33D73FDC31A4A0FC, 1, -1), (0x55F88E9B66C0FA3B, 1, -1),)),
    ('giant, not gas giant', 0x00140398B119237B,
     (4, 2, 1, 2, 0, 0, 0, 6, 0, 0, 1, 0, 0, 0),
     ((0xC6D920471E6CADCB, 4, -1), (0x357B6B6C29E9CFC7, 3, 0), (0xB9829071522D6504, 3, 0),
      (0xA4245D6726DB9135, 3, 0), (0x284BA97767CDBAB4, 3, 0), (0xDD53F8FCC1A92EF8, 3, 0),)),
    ('gas giant (6 bodies)', 0x00740D0B4DD3711E,
     (4, 1, 1, 2, 1, 0, 0, 6, 0, 0, 1, 1, 0, 0),
     ((0x9B363232C6A899ED, 4, -1), (0xEBBCC1D2277C89DD, 3, 0), (0x11A5EF94FB873175, 3, 0),
      (0x55B3F7648E47F03E, 3, 0), (0x3E2CD19E31DD34CA, 3, 0), (0x44247577E0771C57, 3, 0),)),
    ('moon run cut by the safe start (planet pass)', 0x005C96F796E59805,
     (0, 4, 0, 0, 1, 0, 6, 0, 0, 0, 0, 0, 1, 5),
     ((0x3DD8E694336BFB01, 0, -1), (0x34751394AF3E99DC, 3, 0), (0xC23F64616535DBEC, 0, -1),
      (0xBF7EF02238AEBFA6, 3, 2), (0x8DCD0DAFA7303770, 2, -1), (0xA0BC49336A31AA2C, 0, -1),)),
    ('moon run cut by the safe start (prime pass)', 0x003419D044A88078,
     (4, 2, 0, 0, 1, 0, 0, 5, 1, 0, 0, 0, 0, 3),
     ((0x524BD173A1F9473B, 0, -1), (0x6D197E380887A43D, 0, -1), (0x94B9E38C11FE2F9B, 0, -1),
      (0x70EA6FD9C5378238, 3, 2), (0x4407E46F4D3B16BA, 1, -1),)),
    ('two moons on one planet', 0x007E94EFFC42CDF2,
     (0, 1, 1, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0),
     ((0xF04D7C8660FB3BB3, 0, -1), (0xA787F06AF4126E95, 3, 0), (0x5A0C22014A6B360A, 3, 0),
      (0xE8C74879E5696142, 0, -1), (0xC6F1F354959BB712, 3, 3),)),
    ('clamp X = 0x800', 0x00312307152A1800,
     (0, 5, 2, 1, 2, 0, 1, 1, 0, 0, 0, 0, 1, 1),
     ((0xC471BF86D0304120, 1, -1), (0x0210A811FE6FFD3A, 1, -1),)),
    ('clamp Y = 0x80, Z = 0x800', 0x00045600808007FF,
     (3, 1, 1, 0, 7, 0, 4, 1, 0, 0, 0, 0, 0, 0),
     ((0x2C15EBE7CBF70CA5, 0, -1), (0x8D7F25C8D10496B8, 3, 0), (0xBF81B91BE393FBA9, 0, -1),
      (0x01D62F66C91C0B89, 3, 2), (0xF94591D42A19B4BE, 1, -1),)),
    ('system index 0', 0x00100022058123C4,
     (0, 0, 1, 0, 2, 0, 6, 0, 0, 0, 0, 0, 1, 5),
     ((0x87F1780B202C0704, 0, -1), (0x4F598C5DCDF5BFC6, 3, 0), (0xC0C051E6DCC51725, 1, -1),
      (0xB105E277003C665D, 2, -1), (0xFF30A2090C6ED4E1, 2, -1), (0x7545EEAE3D563383, 0, -1),)),
    ('system index 0xFFF', 0x002FFFFF7F7FF0AB,
     (0, 4, 1, 1, 2, 0, 2, 2, 0, 0, 0, 0, 0, 0),
     ((0x09B03CE6BDD90FD8, 0, -1), (0x200AEB7B15D68742, 2, -1), (0x5BAAEEB5FA61ECED, 0, -1),
      (0x2B1AAFD1092AF2CE, 3, 2),)),
    ('body RNG low32 == 0', 0x0000F922BD386FF1,
     (1, 2, 1, 1, 2, 0, 5, 1, 0, 0, 0, 0, 0, 0),
     ((0x4FDF895CEA0A5718, 1, -1), (0x8678A86025088263, 2, -1), (0xBFCC878760B8F068, 0, -1),
      (0x1247BA909916A0CA, 3, 2), (0x82254CD4D4628C63, 1, -1), (0xE83EBD529DFB5C0F, 0, -1),)),
    ('body RNG s1 == 0', 0x0000DE9FFC4E2129,
     (2, 4, 1, 1, 1, 0, 2, 2, 0, 0, 0, 0, 0, 0),
     ((0x40ABB36219E00E17, 0, -1), (0xFA1B7919A7AA2CD6, 3, 0), (0x64DAC3C0D00A8B8D, 0, -1),
      (0xF808305B73492746, 2, -1),)),
    ('attribute RNG s1 == 0 (word halves equal)', 0x000AD9E663E6E4E6,
     (0, 5, 1, 2, 1, 0, 1, 1, 0, 0, 0, 0, 0, 0),
     ((0xC12E9031F6234513, 1, -1), (0x4B49F99ABC5D9990, 2, -1),)),
    ('centre voxel 0,0,0 (inside goal gap)', 0x0010011000000000,
     (0, 3, 3, 3, 2, 0, 4, 1, 0, 1, 0, 0, 0, 0),
     ((0x400462E28B6E4DB1, 1, -1), (0x9730FB10B02CA742, 1, -1), (0xFA12EBAF10626E5B, 1, -1),
      (0x69246B3F2F884F48, 0, -1), (0x5A30D4623DCF37CD, 2, -1),)),
    ('distance 7 (inside goal gap)', 0x00B0330500007003,
     (0, 6, 1, 0, 0, 0, 4, 1, 0, 0, 0, 0, 1, 1),
     ((0x3A6BCADFAC2F626E, 2, -1), (0x6D4179D5E7DB5E4A, 0, -1), (0xE92DE54D783BEE62, 3, 1),
      (0xE0F2114E89DC3BF9, 3, 1), (0x2BBCC46BEB4D4A6D, 2, -1),)),
    ('distance 8 (neither band)', 0x008025F800FFCFF9,
     (0, 4, 1, 1, 1, 0, 3, 1, 0, 0, 0, 0, 1, 1),
     ((0xEE8F67F0918D68A3, 2, -1), (0x2A640803003DAFF1, 0, -1), (0xE16CDE8A910C34BB, 3, 1),
      (0xB147158A2517070E, 1, -1),)),
    ('distance 9 (every guide star renegade)', 0x00B013DDFD008FFC,
     (2, 6, 1, 0, 0, 0, 4, 1, 0, 0, 0, 0, 0, 4),
     ((0x6EACB929BBF0A36D, 2, -1), (0x97E33F8182C37783, 2, -1), (0xB2CD419ED0B2B975, 1, -1),
      (0x3163D9213FEA11A8, 0, -1), (0x6A430E1E9BD4914B, 2, -1),)),
    ('distance 1339 (renegade 10: no safe start)', 0x00C096174E4B1DB5,
     (0, 6, 3, 3, 1, 0, 1, 1, 0, 1, 0, 0, 0, 0),
     ((0x4D331891E57417FF, 1, -1), (0x5A4817A26E7ECFA1, 2, -1),)),
    ('distance 1340 (renegade 9)', 0x00F1401C03E2A4E7,
     (0, 5, 1, 1, 0, 0, 5, 1, 0, 0, 0, 0, 1, 3),
     ((0x0E390AB5ED5F9752, 1, -1), (0x78ED8C58C8FE497F, 2, -1), (0x686D15B5F47570D1, 2, -1),
      (0x8918E92F693AB904, 0, -1), (0x28E5E3126807BB46, 0, -1), (0x2A25E66755E0B525, 1, -1),)),
    ('distance 1439, system 1 (renegade 1)', 0x002001959BB3AD0E,
     (3, 5, 1, 2, 7, 0, 4, 2, 0, 0, 0, 0, 0, 4),
     ((0xE1877BDB30DB8E5F, 2, -1), (0x907510915C87EE4A, 0, -1), (0xAEEB464858F5E0E5, 3, 1),
      (0x966633B1F948C928, 0, -1), (0xA69D2776CA2FDCA9, 1, -1), (0xD277E80994FE9A6D, 0, -1),)),
    ('distance 1440, system 1 (renegade 0)', 0x000001EBE1A88150,
     (0, 0, 0, 0, 2, 0, 6, 0, 0, 0, 0, 0, 1, 4),
     ((0x46BD0385876B7AA7, 2, -1), (0x77F96A809DA697C2, 0, -1), (0x7DF3B3471E02AA12, 3, 1),
      (0x09365F1739823300, 2, -1), (0xF0DD069976F7B7A4, 2, -1), (0x8FEDAC3A39F90A6D, 2, -1),)),
]
SYSTEM_VECTORS_MOONS_OFF = [
    ('moons off (MassiveSolarSystems false)', 0x0086410013F01BBD,
     (2, 2, 0, 0, 0, 0, 3, 1, 1, 0, 0, 0, 0, 0),
     ((0xADD49F7A78DC5E23, 0, -1), (0x7AF4B72FF964C73A, 1, -1), (0x8A30A80FE49CE30B, 1, -1),
      (0x0D19F8208A6BF8D5, 1, -1),)),
]
# ATTRIBUTES: (label, ua, the same 14 values + guide_star) on the address as given
ATTR_VECTORS = [
    ('random', 0x002E3B9550CD8F59, (0, 1, 3, 3, 0, 0, 6, 0, 0, 1, 0, 0, 0, 0, 0)),
    ('X = 0x800, not clamped', 0x00312307152A1800, (3, 4, 1, 0, 7, 0, 6, 0, 0, 0, 0, 0, 0, 0, 0)),
    ('Y = 0x80, Z = 0x800, not clamped', 0x00045600808007FF, (0, 4, 1, 0, 2, 0, 3, 2, 0, 0, 0, 0, 1, 1, 0)),
    ('system index 0', 0x00100022058123C4, (0, 0, 1, 0, 2, 0, 6, 0, 0, 0, 0, 0, 1, 5, 0)),
    ('system 0x3E9 (first purple)', 0x0003E90110200100, (4, 3, 0, 0, 0, 0, 0, 6, 1, 0, 1, 1, 0, 0, 0)),
    ('system 0x429 (last purple)', 0x0004290110200100, (4, 4, 0, 1, 1, 0, 0, 6, 0, 0, 0, 0, 0, 0, 0)),
    ('system 0x42A (after purple)', 0x00042A0110200100, (0, 4, 3, 3, 1, 0, 5, 1, 0, 1, 0, 0, 0, 0, 0)),
    ('attribute RNG s1 == 0', 0x000AD9E663E6E4E6, (0, 5, 1, 2, 1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0)),
]
# STATE: (label, ua, State kwargs, the 15 values) with the player state set as given
STATE_VECTORS = [
    ('all', 0x0001DCC764504815, {'all_systems_abandoned': True},
     (2, 5, 0, 0, 1, 0, 4, 2, 1, 0, 0, 0, 0, 0, 0)),
    ('season', 0x00008D0A62D481EE, {'abandoned_start_ua': 0x00008D0A62D481EE},
     (2, 1, 0, 0, 2, 0, 5, 1, 1, 0, 0, 0, 0, 0, 0)),
    ('atlas', 0x00007A3674898069, {'destroyed_atlas': [0x00007A3674898069]},
     (0, 4, 1, 2, 2, 0, 3, 1, 0, 0, 0, 0, 0, 0, 0)),
    ('loading', 0x00035D2E3E1A32B7, {'all_systems_abandoned': True, 'loading': True},
     (0, 2, 3, 3, 1, 0, 4, 2, 0, 1, 0, 0, 0, 0, 0)),
]
# VOXEL: (label, ua, (GuideStarMinimumCount, GuideStarRenegadeCount, BlackholeCount,
#         AtlasStationCount, InsideGoalGap, UnitDistanceFromGoalEdge float32 bits))
VOXEL_VECTORS = [
    ('distance 0', 0x000A032E00000000, (0, 0, 0, 0, 1, 0x00000000)),
    ('distance 7', 0x000C0C1B00004006, (0, 0, 0, 0, 1, 0x3B66DE36)),
    ('distance 8', 0x00032523FFFFEFF8, (120, 0, 1, 1, 0, 0x3C430282)),
    ('distance 9', 0x00055F8000008005, (120, 120, 1, 1, 0, 0x3B970477)),
    ('distance 1339', 0x000A3A63C5D2145E, (120, 10, 1, 1, 0, 0x3F800000)),
    ('distance 1340', 0x000DB002FCB6ED71, (120, 9, 1, 1, 0, 0x3F2FC0D7)),
    ('distance 1439', 0x000144EC72EC5578, (120, 1, 1, 1, 0, 0x3F800000)),
    ('distance 1440', 0x000C78E85E399450, (120, 0, 1, 1, 0, 0x3F800000)),
    ('X = -2048 (0x800), not clamped', 0x0000050000000800, (120, 0, 1, 1, 0, 0x3F800000)),
    ('corner 0x7FF, 0x7F, 0x7FF', 0x000005007F7FF7FF, (120, 0, 1, 1, 0, 0x3F800000)),
    ('X 300, Y -20, Z -900', 0x00000500ECC7C12C, (120, 42, 1, 1, 0, 0x3F1EF553)),
]
# TEXT: (ua, TradingClass, WealthClass, ConflictLevel, Race, AbandonedSystem, (4 ids))
TEXT_VECTORS = [
    (0xD14BE91B0A1BE, 2, 1, 1, 0, 0,
     ('UI_ECON_CLASS_TRADE_2', 'UI_ECON_LEVEL_MED_3', 'UI_CONFLICT_LEVEL_MED_3', 'MISSION_FACTION_1')),
    (0xAC4648CE0A411, 5, 2, 0, 1, 0,
     ('UI_ECON_CLASS_SCIENCE_4', 'UI_ECON_LEVEL_HIGH_8', 'UI_CONFLICT_LEVEL_LOW_8', 'MISSION_FACTION_2')),
    (0x684EB05E356ED, 0, 0, 2, 2, 0,
     ('UI_ECON_CLASS_MINING_1', 'UI_ECON_LEVEL_LOW_2', 'UI_CONFLICT_LEVEL_HIGH_2', 'MISSION_FACTION_3')),
    (0xE94C34E0DAD25, 6, 3, 3, 1, 0,
     ('UI_ECON_CLASS_POWER_1', 'UI_ECON_LEVEL_PIRATE1', 'UI_CONFLICT_LEVEL_PIRATE1', 'MISSION_FACTION_2')),
    (0xC2793994DA4FA, 1, 1, 1, 2, 1,
     ('UI_GALAXYMAP_NO_ECON_INFO', '', 'UI_GALAXYMAP_NO_CONFLICT_INFO', 'MISSION_FACTION_3')),
    (0xB8B7BD337042A, 3, 2, 2, 7, 0,
     ('UI_GALAXYMAP_NO_ECON_INFO', '', 'UI_GALAXYMAP_NO_CONFLICT_INFO', 'MISSION_FACTION_NONE')),
    (0x754E37FAF57B0, 4, 0, 0, 8, 0,
     ('UI_ECON_CLASS_ALLOY_4', 'UI_ECON_LEVEL_LOW_8', 'UI_CONFLICT_LEVEL_LOW_8', 'MISSION_FACTION_BUI')),
    (0xBCD5077C8B6B1, 2, 1, 0, 3, 0,
     ('UI_ECON_CLASS_TRADE_3', 'UI_ECON_LEVEL_MED_5', 'UI_CONFLICT_LEVEL_LOW_5', '')),
]

# POSITION: (label, ua, planet_positions kwargs, position_m per body) as the game places them; the
# km floor is applied in the test. Several addresses carry planet bits, which the placement ignores.
POSITION_VECTORS = [
    ('random 1', 0x00F238F835DAA570, {},
     ((-74279, 16739, 104161), (444719, 14, 225977), (670511, 14, 225977), (-45430, 2017, -1091896), (-1468362, 73862, -442724), (685204, -31114, 1494010))),
    ('two moons on one planet', 0x007E94EFFC42CDF2, {},
     ((-30216, 724, 258333), (165325, 113620, 258333), (-174403, -112172, 390419), (113222, 1604, -1111970), (339014, 1604, -1111970))),
    ('guide star, two moons', 0x0050520C5FBF5ED3, {},
     ((182870, -32742, -64350), (622600, -1253, -507577), (818141, 111643, -507577), (478413, -114149, -375491), (989480, -41621, -1183858))),
    ('black hole (system 0x79)', 0x00407934E1D83F83, {},
     ((-48068, 618, -255616), (177724, 618, -255616), (194728, 665, 980216), (390269, 113561, 980216), (50541, -112231, 1112302), (-675278, 13512, -1484001))),
    ('purple, no giant', 0x0023EEF3337DC818, {},
     ((-1281, -1768, 260086), (999109, 22334, -540272), (-256080, -20724, 1361024), (-684111, -52039, 1452377), (989540, 56468, 1504032))),
    ('giant, not gas giant', 0x00140398B119237B, {},
     ((825167, 0, -643677), (343278, 652492, -728917), (1279990, 326246, -50442), (896472, 0, -1456171), (273965, -326247, -138732), (1314536, -652493, -643677))),
    ('gas giant', 0x00740D0B4DD3711E, {},
     ((990267, 0, -338515), (629421, 652492, -7951), (1737791, 326246, -338515), (187118, 0, -480581), (1445090, -326247, 254720), (1033050, -652493, -826011))),
    ('moon in a prime slot', 0x003419D044A88078, {},
     ((-230855, 1831, 119802), (-962508, -187, -724493), (1180763, -471, -1186007), (1406555, -471, -1186007), (-1133916, 56629, -1635948))),
    ('clamp Y = 0x80, Z = 0x800', 0x00045600808007FF, {},
     ((120827, -953, 230325), (346619, -953, 230325), (620218, 685, -813323), (846010, 685, -813323), (-1226672, 46321, -693212))),
    ('system index 0', 0x00100022058123C4, {},
     ((-133580, 89, -223174), (92212, 89, -223174), (-764136, -21352, 608321), (452001, -66127, 1355843), (1135107, 131385, -1316664), (-936471, -1974, -1791447))),
    ('MassiveSolarSystems false', 0x0086410013F01BBD, {'massive': False},
     ((5225, -4937, 63079), (-44833, -80326, -257348), (301083, 136713, 260307), (-243594, -174495, -466199))),
    ('moons not placed', 0x007E94EFFC42CDF2, {'moons_placed': False},
     ((-30216, 724, 258333), (0, 0, 0), (0, 0, 0), (113222, 1604, -1111970), (0, 0, 0))),
]


def _fields(a: dict) -> tuple:
    return (a["Type"]["value"], a["TradingData"]["TradingClass"]["value"],
            a["TradingData"]["WealthClass"]["value"], a["ConflictData"]["ConflictLevel"]["value"],
            a["Race"]["value"], a["Anomaly"]["value"], a["NumberOfPlanets"],
            a["NumberOfPrimePlanets"], int(a["AbandonedSystem"]), int(a["IsPirateSystem"]),
            int(a["IsGiantSystem"]), int(a["IsGasGiantSystem"]), int(a["IsSystemSafe"]),
            a["safe_start_planet"])


@pytest.mark.parametrize("massive, label, ua, fields, want_bodies",
                         [(True, *v) for v in SYSTEM_VECTORS]
                         + [(False, *v) for v in SYSTEM_VECTORS_MOONS_OFF])
def test_a_system_s_bodies_are_the_game_s(massive, label, ua, fields, want_bodies):
    r = system(ua, massive=massive)
    got = tuple((b["seed"], b["size"], -1 if b["parent_slot"] is None else b["parent_slot"])
                for b in r["bodies"])
    assert (_fields(r), got) == (fields, want_bodies), label


@pytest.mark.parametrize("label, ua, fields", ATTR_VECTORS)
def test_a_system_s_attributes_are_the_game_s(label, ua, fields):
    a = attributes(ua)
    assert _fields(a) + (int(a["guide_star"]),) == fields, label


@pytest.mark.parametrize("label, ua, kw, fields", STATE_VECTORS)
def test_the_player_state_the_roll_reads(label, ua, kw, fields):
    a = attributes(ua, state=State(**kw))
    assert _fields(a) + (int(a["guide_star"]),) == fields, label


@pytest.mark.parametrize("label, ua, want", VOXEL_VECTORS)
def test_a_region_s_attributes_are_the_game_s(label, ua, want):
    v = voxel(ua)
    edge = struct.unpack("<I", struct.pack("<f", v["UnitDistanceFromGoalEdge"]))[0]
    assert (v["GuideStarMinimumCount"], v["GuideStarRenegadeCount"], v["BlackholeCount"],
            v["AtlasStationCount"], int(v["InsideGoalGap"]), edge) == want, label


@pytest.mark.parametrize("ua, t, w, c, race, ab, want", TEXT_VECTORS)
def test_a_system_s_texts_are_the_game_s(ua, t, w, c, race, ab, want):
    a = {"address": {"system_ua": ua}, "Race": {"value": race}, "AbandonedSystem": bool(ab),
         "ConflictData": {"ConflictLevel": {"value": c}},
         "TradingData": {"TradingClass": {"value": t}, "WealthClass": {"value": w}}}
    x = texts(a)
    assert (x["TradingClass"], x["WealthClass"], x["ConflictLevel"], x["Race"]) == want


@pytest.mark.parametrize("label, ua, kw, want", POSITION_VECTORS)
def test_the_planet_centres_are_the_game_s(label, ua, kw, want):
    r = planet_positions(ua, **kw)
    got = tuple(tuple(int(v) for v in b["position_m"]) for b in r["bodies"])
    km = tuple(tuple(float(math.floor(f32(v * F_KM))) * 1000.0 for v in p) for p in want)
    assert (got, tuple(tuple(b["centre"]) for b in r["bodies"])) == (want, km), label
    assert len(r["PlanetPositions"]) == 16
    assert r["PlanetPositions"][len(r["bodies"]):] == [[0.0, 0.0, 0.0]] * (16 - len(r["bodies"]))


def test_a_body_s_radius_by_its_size():
    assert [body_radius(s) for s in range(5)] == [130048.0, 98304.0, 64512.0, 15360.0, 523264.0]


def test_up_is_away_from_the_centre():
    assert up_at((0.0, 0.0, 10.0), (0.0, 0.0, 4.0)) == (0.0, 0.0, 1.0)
