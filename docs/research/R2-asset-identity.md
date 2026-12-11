# R2 — Telling "the same asset" apart across versions and saves

Researched 2026-11-08, for the Assets page's "latest copy + N copies" (roadmap phase 1) and for
everything that later moves an asset between saves.

## Method

Read-only. NMS Save Vault's index cache was opened immutable, and every version in a real vault
was decoded from the vault's object store with Vault's own decoder: 250 versions across 29
playthroughs (Steam and Xbox, 7.03 to 7.13 era); 23 more could not be read. For each asset kind
and each candidate key the probe counted:

- **duplicates**: two assets with the same key inside one version;
- **continuity**: of the assets in one version, how many the next version of the same
  playthrough still has under the same key;
- **slot moves and renames** while the key stayed the same;
- **sharing**: keys found in more than one playthrough.

Only counts were recorded; no names, seeds or ids were kept.

## Results

| Kind | Key tested | Distinct | Duplicate rows | Next version still has it | Slot moves | In >1 playthrough |
|---|---|--:|--:|--:|--:|--:|
| Ship | model + seed | 122 | 72 (in 25 versions) | 1,815 / 1,860 | 25 | 19 |
| Ship | model + seed + layout seed | 133 | 70 | 1,806 / 1,862 | 24 | 21 |
| Multitool | model + seed | 59 | 3 | 966 / 967 | 1 | 12 |
| Companion | creature + seed | 71 | **205** | 1,938 / 1,938 | 1 | 13 |
| Companion | **seed + birth time** | 94 | 19 | 2,112 / 2,112 | 0 | 13 |
| Egg | seed + birth time | 92 | 0 | 1,143 / 1,167 | 0 | 0 |
| Frigate | resource seed + home seed | 267 | 0 | 3,198 / 3,199 | **46** | 3 |
| Squadron pilot | NPC seed + ship seed + traits seed | 30 | 0 | 403 / 407 | 0 | 0 |
| Freighter (current and fleet) | model + seed + home seed | 21 | 0 | 202 / 202 | 0 | 1 |
| Saved location | universe address + type + position | 1,900 | 0 | 26,991 / 27,188 | **4,446** | 120 |

What the numbers say:

- **Every kind has a key that is stable over time.** Where an asset disappears from one version
  to the next, it was sold, hatched, dismissed or deleted in the game.
- **A slot is not an identity.** Frigates reorder (46 moves), saved locations reorder constantly
  (4,446), ships move (24).
- **A name is not an identity.** Players rename things; saved locations were renamed 23 times.
- **Identical copies exist.**
  - Ship duplicates are mostly reward ships (Golden Vector, Starborn Runner and others): every
    copy has the same fixed model and seed, so they are interchangeable. The rest are true
    clones.
  - Companion duplicates under seed + birth time are true clones too, with every field equal.
  - The layout seed does not separate these copies.
- **Creature + seed is wrong for companions.** Siblings bred from one parent share the creature
  seed (205 duplicate rows). Birth time separates them.
- **The same asset shows up in several playthroughs** (ships 19-21, companions 13, multitools
  12). These are real copies between saves, the case the Assets page's badge is for.

## Proposed identity rules

An asset has two kinds of sameness:

1. **Identity within a playthrough**: the same thing over time.
   - Key: (playthrough id, context, kind, key).
   - The playthrough id is NMS Save Vault's: meta `0x15C` equals the data's own id, across
     slots, backups and platforms (`core/playtime.py`).
   - Context is base or expedition.
   - Identical copies inside one version are told apart by their order in the list. Matching
     them to the next version pairs equal keys by nearest slot.
2. **A copy elsewhere**: the same key in another playthrough, or on another platform.
   - This is what "+N copies" counts.
   - When Savecraft itself copies an asset, its journal records the source, so lineage is
     known exactly rather than inferred.

| Kind | Key |
|---|---|
| Ship | model path + `Resource.Seed` |
| Corvette | its ship key (model `BIGGS` + seed) plus its layout. Vault already links a layout to its corvette by owner time within a second of the corvette's seed time, or by `UserData` = ship slot (`index/extract/bases.py` `claimed`) |
| Multitool | model path + `Seed` |
| Companion | `CreatureSeed` + `BirthTime` |
| Egg | `CreatureSeed` + `BirthTime` |
| Frigate | `ResourceSeed` + `HomeSystemSeed` |
| Squadron pilot | `NPCResource.Seed` + `ShipResource.Seed` + `TraitsSeed` |
| Freighter | model path + `Resource.Seed` + `HomeSystemSeed` |
| Base | Vault's existing base id: hash of galactic address + position for planet bases; the freighter base; corvette layouts by their corvette (`bases.py` `_base_id`) |
| Saved location | `UniverseAddress` + `TeleporterType` + position rounded to whole units |
| Exocraft | the vehicle slot (each slot is one exocraft type) - not measured |
| Settlement, ByteBeat song, outfit, discovery | not measured yet; to be measured when they are indexed (phase 3) |

Items in inventories have no identity: a stack of Oxygen is fungible. "Where is my Oxygen"
finds stacks; it does not track them.

## Decision: what "+N copies" counts (2026-11-08)

**Both, as two numbers.** An unchanged ship can sit in 200 vault versions, so raw version counts
are never shown.

- **Elsewhere:** other saves and platforms that have it now, as in "also in 2 other saves".
- **History:** older versions in which it was different, as in "5 earlier states".

## Limits

- One player's vault. Reward-ship and clone behaviour should hold for everyone, but the counts
  will differ.
- 23 of 273 versions could not be read; they are not in the counts.
- Not measured: exocraft, settlements, ByteBeat songs, outfits, discoveries, corvette layouts
  (beyond Vault's existing evidence of 36 of 36 corvettes linked).
