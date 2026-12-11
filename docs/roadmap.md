# Roadmap

Order of work for NMS Savecraft, from the decisions in `DESIGN.md`, the needs in
`docs/user-needs.md` and the capability groups in `docs/research/R1-editor-capabilities.md`.
The maintainer decides the order and where each release falls; the two marked candidates are
suggestions only.

## Status (2026-11-30)

| Phase | State |
|---|---|
| 1 Foundations | done (core library, game-data interface, asset identity R2, move dependencies R3) |
| 2 End-state UI design | prototype done; the real window follows it |
| 3 Asset index | done: every kind above but settlements, ByteBeat songs, outfits, discoveries, knowledge |
| 4 Assets browser | done, compare two versions included; no MCP server (skipped for now) |
| 5 Edit engine | done (in-game test passed 2026-11-08) |
| 6 First edits | done; make-current and the save rename await an in-game check |
| 7 Inventory management | basic done: move, swap, fill, set, repair, recharge, duplicate, remove, add, move between inventories, copy a stack to another inventory or another save, sort, open slots within the game's limits (ships by type and class, multi-tools by class too); supercharged slots come with Set class, and one more slot is supercharged within the game's limits; a technology is installed at full charge (one of the kinds the inventory takes); stacks copied and pasted (in the same arrangement, or into the empty slots), several dragged or acted on at once; technology copied, packed into cargo and unpacked as the game does; a slot damaged as the game does |
| 8 Copy and move | copy and move of multi-tools, ships and squadron pilots done (move: one write over both saves); get one back from a vault version (History page) done; a stack moves to another save (one write) done; an exocraft is copied (in place of the target's own of its type, also got back from a vault version) done; a frigate is copied onto the end of the fleet (expeditions name frigates by their place), also got back, done; the storage save (Settings; Park in storage, Fetch back, the Storage page) done |
| 9 Share | Savecraft's own file (export, import) for multi-tools, ships, squadron pilots, companions and frigates done, each kind with its extension, files of older game versions upgraded; import of NomNom (incl. NMS Companion) and goatfungus files, export in NomNom's format done; export in goatfungus's format (ships and multi-tools, readable names from the game data) done; corvettes (`.scv`, with their interior) done; NMS Model IO Tool's `.nmsship` read (ships and corvettes) done; bases (`.scb`, with their terrain edits) done |
| 10 Account and travel | get unstuck (Saves page: wake up in the space station of this system, the freighter's, a base's or a saved location's) done; a saved location taken off the teleporter's list (asset card) done; account rewards shown (the Unlocks page: unlocked for the account, claimed in a save; by kind, with counts and one search) done; unlocking them for the account (the core writes the account file) done; a stuck mission moved back or on, finished, restarted, or the game's repair mission run again (Saves page) done; stuck detection from the save (a mission waiting at a marker, offered the stage that sets it again; a log following a mission that does not run) done; more needs the world, not the save |
| 11 Hard assets | companions copied and moved (with their accessories; one in the pet battle team is not moved), also parked in storage and got back, done; an egg copied with its egg item, done; a corvette copied and moved with its interior (owned by the target's player through the core), done; a freighter copied in place of another save's, with its interior and teleporter, done; a planet or space base copied (with its teleporter and a planet base's terrain edits) done; a claimed space station copied (with its teleporter) done; a claimed settlement copied (Saves page) done; ByteBeat songs copied (Saves page) done |
| 12 Breadth | upgrades: a ship's or a multi-tool's class set, done; a companion's traits set, done; customize: a ship takes the look of another ship of its model in its save or another, an exocraft brings its look, the player takes another save's look (and saved outfits), the freighter's (same kind) and the skiff's too, done; the raw JSON view (read only) done; learn from another save, or from all of them at once (blueprints, recipes, portal glyphs, words) done; Optimize (left-over corvette interiors; eggs with no egg item given it back or emptied) built, then parked: not in this release; one edit across many saves for Learn, Take a look, Optimize and Currencies done; several selected assets copied, moved, parked or exported at once, and several files imported at once, done; a frigate's traits chosen (its stats and class follow, as the game's) done; what the player did not name shows the name the game makes up (ships, multi-tools, the freighter, frigates, galaxies) done; the past changes say what each is to its save now, and Compare with before brings back what went (Changes page) done; Savecraft's own icon done; MCP writes (skipped for now) and Xbox writes (after the in-game checks of the Steam writes, decided 2026-11-09) not yet |
| 13 Advanced | a save duplicated as a new playthrough (Saves page) done; technology laid out for the adjacency bonus and supercharged slots (Inventories page) built, then parked: not in this release |
| 15 Where an item loads | designed (S46, S47, 2026-11-11); part 1 done: the expedition part's marks (Assets, Find items, Inventories); part 2 begun: the slot's other save's assets listed, marked and copied into the save that loads (Assets); replace, promote, its items, and the vault (V) not yet |

## Ordering principles
- **The first release has a UI** (2026-11-08), so the **end-state UI is designed up
  front**: every release implements part of the final layout, and nothing is redesigned later.
  The runtime is standard-library only, so the UI is Tkinter, like NMS Save Vault's.
- **Inventory management is basic** (2026-11-08): finding an item anywhere comes with the
  first release, and editing inventories comes before moving assets between saves.
- **Read before write.** A read-only phase cannot damage a save, and it builds the asset model
  that every write needs.
- **Shared work starts first.** The Vault core library and the game-data export are made
  outside this repo (NMS Save Vault, the game-data export), so their requests go out early.
- **Simple assets before tangled ones.** A multitool has few cross-references; bases,
  corvettes and companions need their ties mapped first (`DESIGN.md`).
- **Every write phase ends with the result loaded in the game.**

## Phases

| # | Phase | Delivers | Depends on |
|---|---|---|---|
| 1 | **Foundations** | Vault publishes a read-only core library (package split, public read API, release tag). Game-data requirements written down. Study: how to tell "the same asset" across versions and platforms, per asset type. | — |
| 2 | **End-state UI design** | Every page and flow of the finished app, designed up front: the Assets page, asset details, inventories, item search, copy/move, sharing, account, travel, history, settings. Which parts each release switches on. | user needs, R1 |
| 3 | **Asset index** | Every asset type extracted per save version: the ones Vault's index already has (ships, multitools, companions, freighter, bases, settlements, exocraft) plus corvettes, frigates in detail, squadron pilots, eggs, ByteBeat songs, outfits, saved locations, discoveries, knowledge summary, and **inventory contents item by item**. Asset identity, and "latest copy + N copies in vault / on another platform". | 1 |
| 4 | **Assets browser (GUI)** | The phase-2 design, read-only: filter, sort and group assets by type, save, platform, class, galaxy; detail panel; drill into the N copies; **find any item anywhere** ("where is my stack of Oxygen?") across every inventory of every save; compare two versions. A read-only MCP server over the same queries. | 2, 3; item names from the game-data interface |
| | **Release candidate A** | Read-only, with the UI: "see everything you own, and find any item, in every save". | |
| 5 | **Edit engine** | In Vault core: pure-Python LZ4 compressor, byte-range patcher with re-parse proof, meta update for data edits; Vault publishes the write API. The in-game spike (rename a ship, undo restores it byte for byte). Both apps refresh when the vault's journal changes. | 1 |
| 6 | **First edits** | Rename assets, currencies, save name. Make a ship or an exocraft the current one. Update readiness (fresh backup, health and version check). | 5 |
| 7 | **Inventory management** | Change slots (resize, enable, supercharge); move, delete, duplicate items; add items validated against the save's game build; sort; move between inventories; copy/paste; repair, recharge, fill. | 5; game-data interface |
| 8 | **Copy and move** | Live to live: multitool, then ship, then exocraft, frigate, squadron pilot. Then move (both saves as one transaction), get back from any vault version, the storage-save workflow. Items move between saves too. | 3, 5, 7; two-save transaction in Vault core |
| | **Release candidate B** | Editing: inventories plus moving your stuff between saves, with undo. | |
| 9 | **Share** | Export and import asset files, including NomNom and goatfungus formats. | 8 |
| 10 | **Account and travel** | Account-wide unlocks (account data). Get unstuck and saved locations. Progress fixes, manual first, stuck detection after. | 5 |
| 11 | **Hard assets** | Copy/move, once their ties are mapped, of companions and eggs, bases, corvettes, settlements, freighter, ByteBeat songs. The orphan-corvette remover and Optimize (parked). | 8; their ties mapped |
| 12 | **Breadth** | Upgrades, customize, one edit across many saves, MCP writes, Xbox writes, raw JSON view (generated reverse key map). | 5–9 |
| 13 | **Advanced** | Duplicate a save as a new playthrough. Tech layout. | 11 |
| 14 | **Past game versions** | Edit saves older than 7.13, after the differences between the save formats are mapped (S32, version by version). Only 7.14 and 7.13 saves were edited at first, for safety (2026-11-10); now saves from 7.00 on that keep the newest version's fields are edited, and older ones are only shown. | 13 |
| 15 | **Where an item loads** | Every item marked by where it is and whether the game loads it: the (!) mark, its letters and colours (S46); the slot's other save read and its items shown, copied into the save that loads, or that save promoted (S47). In this order: the expedition part (E, M, U, D), then the other save (R, A, N, O), then items only in the vault (V). | 4, 8 |

## Open points
- Item search in release A needs item names, so the game-data interface must be delivered
  before release A, not just requested.
- Xbox writes sit in phase 12; they could move up to phase 7 if Xbox players are a priority.
