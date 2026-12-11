# R3 — What ties a base, a corvette or a companion to its save

Researched 2026-11-08. These three are the most critical moves: copying or moving them
between saves must not break either save. This file maps what each one depends on, what must
travel with it, what must be rewritten, and what only an in-game test can settle. Nothing here
has been tried in the game yet.

## Method

- **Structure:** one long-played live save (7.13), decoded read-only. Field names
  come from goatfungus's key map and are hashed back to the save's keys with NMS Save Vault's
  `hashname`.
- **References:** for one sample base of each type, one corvette and one companion, every
  distinctive value was collected: seeds, addresses, timestamps, ids. The whole save was then
  searched for the same value elsewhere. Values were compared, never printed.
- **Prior work:**
  - libNOM.io's transfer code (`Platform\Platform_FileOperation_Transfer.cs`, ownership paths
    in `Global\Constants.cs`);
  - NMS Save Vault's ownership notes (`docs/organizer/research/R8-slot-ops-transfer.md`, D5);
  - Vault's orphan-corvette tool (`tools/orphan_corvettes/README.md`).

Labels: **MEASURED** (seen in the save), **SOURCED** (from libNOM or NMS Save Vault's notes),
**INFERRED** (reasoned, not seen).

## Companions — the simplest of the three

What a companion is (MEASURED):

- An entry in `Pets[i]` (30 slots): creature id, four seeds, `UA` (where it came from),
  `BirthTime`, trust, traits, moods and pet-battle data.
- Three arrays indexed by the same slot number `i`:
  - `PetAccessoryCustomisation[i]`: its accessories;
  - `UnlockedPetSlots[i]`: whether slot `i` is usable;
  - `PetBattleTeam.TeamMembers[*].PetIndex`: the battle team, by slot number.
- Its seeds, `UA` and `BirthTime` appear nowhere else in the save, except in eggs laid by it or
  its siblings. That is lineage, not a dependency.
- No owner block. Gifted eggs carry `SenderData` (the sender's ids), which travels unchanged.

To copy or move it:

| Step | Rule |
|---|---|
| Target slot | A free slot that `UnlockedPetSlots` marks usable. Refuse when there is none. |
| Copy | `Pets[i]` and `PetAccessoryCustomisation[i]` go into the target's slot `j`. |
| Move | Additionally empty the source slot (`CreatureID` `^`), clear its accessories, and remove `i` from the source's battle team. |
| Battle team | Never add to the target's team. A source team entry for `i` is removed or the move is refused. |
| Game data | `CreatureID` must exist in the target save's game build. |

**Open (in-game):** does the game accept an emptied slot in the middle of the list? Does a copied
pet keep its trust and accessories? Are two identical pets in two saves a problem?

## Corvettes

What a corvette is (MEASURED and SOURCED):

- **The ship:** an entry in `ShipOwnership[i]` with model `BIGGS` and a seed. The seed is the
  Unix time the corvette was created (Vault tool, SOURCED).
- **Its interior:** a separate `PersistentPlayerBases` entry of type `PlayerShipBase`. It is
  linked to the ship in one of two ways:
  - its owner timestamp is within one second of the ship's seed time (36 of 36 corvettes on
    one account, SOURCED);
  - or its `UserData` holds the ship's slot number, the older link that some tools rely on. In
    one save the game itself edited such a record (SOURCED).
- **Parallel by ship slot:** `ShipUsesLegacyColours[i]`, and the `PrimaryShip` index when it is
  the current ship (MEASURED).
- **The corvette chest** (`CorvetteStorageInventory`) belongs to the save, not to one corvette
  (MEASURED).
- The interior's own ids (`UserData`, `RID`, `PlatformToken`, owner timestamp) appear nowhere
  else. Its address appears in stored interactions and markers (MEASURED); their meaning for a
  corvette is not known.

To copy or move it:

| Step | Rule |
|---|---|
| Find the interior | Use Vault's rule (time link, else `UserData`). Refuse when it finds zero or two interiors, as the orphan tool does. |
| Target slot | A free ship slot (12). `UserData` of the copied interior is set to the new slot. |
| Owner block | Set to the target save's own identity (see Ownership below). |
| Already there | When the target already has a corvette with the same seed second, refuse. Two corvettes would claim one interior. |
| Chest | Its contents do not travel. Tell the user; offer to move the items separately. |
| Move | Remove the ship entry, its interior and its parallel entries from the source. Fix `PrimaryShip` if it pointed there. Never leave an orphan interior. |

**Open (in-game):** does the game take the time link or `UserData` when both exist? Does a copied
corvette appear with its full interior? Can the seed be changed safely to allow a second copy?

## Bases

What a planet base is (MEASURED):

- An entry in `PersistentPlayerBases`: address, position, `Objects` (every part, often over a
  thousand), owner block, `RID`, `PlatformToken`, `UserData`, name, type, difficulty and game
  mode.
- Its own ids appear nowhere else.
- Its **planet address** is shared with data that belongs to that planet:

| Data | Tie | Must it travel? |
|---|---|---|
| `TerrainEditData` | buffers keyed by planet address (13 for one home planet); 256 buffers and 30,000 edits per save | **Yes.** Without them terrain grows back into the base, as goatfungus's FAQ notes. The target must have room. |
| `NPCWorkers` | `BaseUA` = address, plus position offset | Yes, for hired workers of this base. |
| `TeleportEndpoints` | address + position + type | Yes, the base teleporter. Otherwise players can't travel there. |
| `StoredInteractions` | per-address interaction records | Unknown; to test. |
| `MaintenanceInteractions` | 1,000 records (refiners, planters, machines) with no address field | Unknown link; still open. |
| Storage containers 0-9 | global `Chest1Inventory`-`Chest10Inventory` | **Cannot travel.** The target has its own chests; a moved base's containers show the target's contents. |
| Markers, stats, mission participants, discovery records | address appears there | No. These are the player's history, not the base. |

To copy or move it:

| Step | Rule |
|---|---|
| Limits | Part limits from game data (A5). Count terrain buffers and edits against the target's room. |
| Same planet in target | When the target already has terrain or a base there, refuse or ask. Merging terrain buffers is unsafe. |
| Owner block | Set to the target's identity when it differs (see Ownership below). |
| `RID` | Uploaded bases are known to Hello Games' server by this id. Keep, clear or change: in-game test. NomNom warns that uploaded bases become duplicates. |
| Storage | Warn that container contents stay behind. Offer to move the items into the target's chests. |
| Move | Remove the base, its terrain buffers, workers and teleporter from the source. |

**The freighter base** is one per save. "Moving" it replaces the target's freighter interior;
`NPCWorkers` with the freighter flag go with it. This needs its own decision.

## Ownership (all kinds with an owner block)

- **SOURCED:**
  - Bases, settlements, discoveries and ByteBeat songs carry an owner block
    `{UID, LID, USN, PTK, TS}`.
  - libNOM.io rewrites UID, LID, USN and PTK to the target's identity when transferring between
    accounts.
  - The game keeps a list of every identity that played a save
    (`CommonStateData.UsedDiscoveryOwnersV2`). When a new identity plays it, the game re-owns
    bases and discoveries itself, though not always completely (NMS Save Vault's `R8-slot-ops-transfer.md`, D5).
- **Rule for Savecraft:**
  - When source and target belong to the same identity, leave the owner block alone.
  - When they differ, write the target save's current identity, taken from its own bases or the
    last entry of its identity list, into the moved item's owner block. Keep the original
    timestamp.
  - Never invent ids. If the target's identity cannot be read, refuse.
- **MEASURED:** the owner ids of the player appear in about 1,900 places in one save. Only the
  moved item's own block is changed, never the rest.

## Other kinds, briefly (INFERRED, to verify the same way)

- **Ships and multitools:**
  - ships have a self-contained entry plus `ShipUsesLegacyColours[i]` and the `PrimaryShip`
    index;
  - multitools have the current-weapon index;
  - check for other parallel arrays before release B.
- **Frigates:** `FleetExpeditions` refers to frigates on a mission. Never move a frigate that is
  away.
- **Squadron pilots:** `SquadronUnlockedPilotSlots` decides where one may go.
- **Settlements:** owner block (SOURCED); everything else not yet studied.

## In-game tests (sandbox slots only)

| # | Test | Shows |
|---|---|---|
| T1 | Copy one companion into a save with a free slot | Companions copy as designed |
| T2 | Move a companion that has accessories and is in the battle team | Index fix-ups are right |
| T3 | Copy a corvette into a save without one | Interior link and slot `UserData` |
| T4 | Copy the same corvette into that save again | The refusal is needed (expected) |
| T5 | Copy a planet base (same account) with its terrain buffers, teleporter and a worker | Terrain stays carved; travel and workers work |
| T6 | Copy a base that has storage containers | What the containers show |
| T7 | Copy an uploaded base, with `RID` kept vs cleared | Server duplicates |
| T8 | Copy a base from an Xbox save into a Steam save | Owner rewrite; whether it can be edited |
| T9 | Make another ship (then an exocraft) the current one | Whether `PrimaryShip` / `PrimaryVehicle` alone is enough, or the save's `CurrentShip` copy of the ship's model and seed must change with it |

## Suggestion for the roadmap

Companions look much simpler than bases and corvettes: no owner block and only slot-indexed
fix-ups. If T1 and T2 pass, companions could move up from phase 11 to phase 8.
