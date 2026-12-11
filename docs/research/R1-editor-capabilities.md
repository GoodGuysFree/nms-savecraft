# R1 — What the existing editors do, grouped for Savecraft

Researched 2026-11-08. Purpose: Savecraft must cover every basic capability of the two main
editors, then add its own. This file is the checklist the design is built from.

## Sources

| Editor | Version / date | Game version | Form | Platforms |
|---|---|---|---|---|
| **NomNom** (zencq) [N] | 7.10.0, 2026-11-06 | 7.10 (current) | Closed source (repo holds README, changelog, images only); .NET 10 + WebView2 | Windows only (Linux unofficially via Wine). Steam, GOG, Microsoft/Game Pass, Xbox via cloud sync, PS4 via SaveWizard/Save Mounter/Apollo, Switch via homebrew |
| **NMS Save Editor** (goatfungus) [G] | 1.21.0, 2026-06-06 | 6.4 (behind the current game) | Closed, obfuscated jar; Java 8 | Steam/GOG, PS4 via Save Wizard, Game Pass |

Evidence: NomNom README, changelog, release notes, its 2023 wiki, screenshots, issues, and
libNOM.io (the library under it). goatfungus README, changelog, FAQ and the UI strings in its
jar (read, never run). [N] / [G] marks which editor has a feature; [NG] both.

## The groups

Grouped by what the player is trying to do, not by save-file section. Each group lists the
**basics** (must have, from the editors), the **gaps** both editors leave, and what
**Savecraft adds** (numbers refer to [`docs/user-needs.md`](../user-needs.md)).

### 1. Saves and safety
- Basics: pick a slot and save, with play time, last save, game mode, version and source expedition shown [N]; warn when not the most recent [G]; save name and summary [NG]; reload, file watcher for outside changes [NG]; copy, move, swap, delete slots [N]; create a slot [G]; automatic backup on first edit (NomNom keeps 3) and restore [NG]; import any platform's save or JSON over a save, export to readable JSON [NG]; save transfer between platforms or accounts, choosing which bases, ByteBeats, discoveries and settlement ownership go along [N]; fix corrupt metadata by re-saving [N]; warn when saving while the game runs [N].
- Gaps: no undo or redo; backups rotate out (3 kept); no verified backup on open (NomNom issue #339); 15 slots only.
- Savecraft adds: every change is a vault version (unlimited history, undo, lineage); both apps on one vault; **update readiness** (fresh backup, health and version check) (#19).

### 2. Player and progress
- Basics: Units, Nanites, Quicksilver with set-to-max [NG]; exosuit stats and outfits [NG]; play time [N]; current-system stats, make a space station claimable [N]; known technologies, products and glyphs, lock/unlock one or all [NG]; words per race including Atlas and Autophage, learn/unlearn all [NG]; milestones and stats (kills, distance, scans) [NG]; race standings, guild ranks and missions counts [NG]; expedition progress [N]; per-save Quicksilver, expedition and Twitch reward unlocks [N].
- Gaps: no mission or log editing (NomNom #238); no "set milestone to done".
- Savecraft adds: the basics above are the classic edits (#5); **progress fixes**, ideally
  detecting a stuck mission, manual otherwise (#14).
- On ice: game mode and difficulty changes (#17), though both editors offer them.

### 3. Inventories and items
- Basics, across exosuit, ship, multitool, exocraft, freighter, base and settlement storage [NG]: add or replace with search and filters [NG]; delete [NG]; move within an inventory by drag and drop [NG]; move to another inventory [G]; clone or duplicate a slot [NG]; set amount, fill, underfill, refill all [NG]; repair, recharge (one or all) [NG]; resize, enable slots or all slots [NG]; supercharge slots [NG]; item details (description, how to get, used in, procedural stats, value) [NG]; procedural seed of an item [N]; stack limits by game version [NG]; adjacency colours and damaged/not-installed markers [N]; rename storage containers [N].
- Gaps: no sort (NomNom #29); no inventory copy/paste or export (NomNom #209, #258); corvette chest not editable (NomNom #280); limits can be exceeded with only a warning [G].
- Savecraft adds: **add items** validated against the save's own game build (#8); **sort** (#9); copy/paste and export of whole inventories; **tech layout** for adjacency and supercharged slots, low priority (#15).

### 4. Ships, multitools, freighter, frigates, exocraft, companions
- Basics: list, select, make current, delete (not the only one) [NG]; name, class, type, seed with randomize [NG]; stats with the class's min/max range [N]; legacy colours [NG]; switch living/regular ship with tech swap [N]; installed-tech overview [N]; unique ships and staffs, corvettes [NG]. Freighter model and home seed, NPC race, fleet coordination [NG]. Frigates: type, seeds, stats, traits (class follows good traits), repair, duplicate, level up, finish an expedition, delete when not on a mission [NG]. Squadron pilots: race, seeds, ship, rank, slot lock [NG]. Exocraft: name, inventory, set current, Mech AI pilot [N]. Companions: name, species, seeds, biome, traits, mood and trust, egg times, slot lock, reset accessories [NG].
- Gaps: no colour customization of ships, freighters, exocraft or pets; pet battle data unfinished [N].
- Savecraft adds: **upgrades** (class, slot counts) (#16) and **customize** (rename, look, companion traits) (#6), validated by rule.
- Out: NomNom's embedded online ship Customizer (Savecraft is offline).

### 5. Bases and settlements
- Basics: base list and info, rename (also renames the teleporter) [N]; object count against the limit [N]; NPC workers: hire, seed, summon [NG]; storage containers [NG]; recharge planters [G]; move base computer (swap with a signal booster) [G]; clear a planet's terrain edits [N]; remove bases you don't own [N]; base and freighter-base structure backup and restore across saves [NG]. Settlements: population, happiness, production, upkeep, debt, perks, admin decisions [NG].
- Gaps: no deleting or re-ordering your own bases (NomNom #121, #293); no base-part list (#282); single-base transfer only via collections.
- Savecraft adds: move or copy a base between saves **without breaking either** (once its ties are mapped); delete and re-order own bases; base-part listing.

### 6. Moving and sharing between saves (the headline)
- Basics: export/import of ships, multitools, frigates and companions to files [G]; collections that back up and restore ships, tools, freighters, frigates, pilots, exocraft, outfits, pets, bases and settlements, in three formats including goatfungus's, prefilled with starter, pre-order, expedition and Twitch items [N]; keeping more pets or ships than the game allows via collections [N].
- Gaps: none of it is a save-to-save transaction; ownership and cross-references are the user's problem; no undo.
- Savecraft adds: **copy or move live save to live save** (#1); **make room** in a storage save (#2); **get back** something from any older version (#3); **share** to a file for a friend (#10), reading NomNom and goatfungus formats; **duplicate a save as a new playthrough** the game treats as new (#11); **one edit across many saves** (#18).

### 7. Account-wide
- Basics: Quicksilver, expedition, Twitch and platform reward unlocks [NG]; Appearance Modifier titles [N]; catalogue reveal, guide entries [N]; account JSON [NG]; fix corrupted account data [G].
- Gaps: needs a game restart [N]; not on PS with SaveWizard [N].
- Savecraft adds: the same, with vault backup and undo (#12).

### 8. Travel and location
- Basics: current location (galaxy, glyphs, portal code, distance to centre) [N]; coordinate viewer [G]; travel by XYZ, glyphs, portal code, signal booster or address [NG] (goatfungus lands in space only); teleport endpoints: list, delete, travel [N]; travel with the freighter [N]; trigger a space battle [N].
- Gaps: no discovery management or deletion, no map [N].
- Savecraft adds: **get unstuck** — move the player or ship to a safe spot, a base, another galaxy (#13).

### 9. Repair and health
- Basics: repair and recharge items; repair frigates; corrupt-metadata and account-data fixes [NG].
- Savecraft adds: **fix a broken save** (#4): the orphan-corvette remover, **Optimize**, a health check.
- Out: converting retired items — if the game did not convert them, Savecraft leaves them.

### 10. Find and compare
- Basics: a stand-alone item catalogue without loading a save [N]; item details [NG].
- Gaps: NomNom removed its JSON diff view; nothing searches across saves.
- Savecraft adds: **find anything across all saves**, **compare any two versions** (#7).

### 11. Power tools
- Basics: raw JSON editor for save and account, tree, path search, snippet import/export, readable keys, opened at the right node from any tab [NG]; whole-save JSON export/import [NG]; a command-line tool (analyze, backup, restore, convert, copy, move, swap, delete, JSON through stdin/stdout, no safety checks) [N]; restriction modes Vanilla / Default / Modding [N]; modding override files [N].
- Savecraft adds: an **MCP server** while the app runs, every write through the same backed-up pipeline (#20); a CLI with the same safety as the app.

### App housekeeping (not a user goal, but expected)
- Dark/light theme, scaling, languages [NG]; self-update [NG]; crash reporter [N]; custom output folders [N].
- Out: NomNom's online services (Assistant for NMS app upload, live community-research progress, donor feature flags).

## Coverage summary
- Both editors are closed source; goatfungus is a game version behind.
- Neither has undo, verified backups, cross-save transactions, inventory sort, mission editing,
  own-base delete/re-order, or search across saves. Those gaps are Savecraft's opening.
