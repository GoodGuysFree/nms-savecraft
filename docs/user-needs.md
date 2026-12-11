# What players will want to do

The working list from the 2026-11-08 brainstorm, with the verdicts. R1
(`docs/research/R1-editor-capabilities.md`) maps each item to a capability group.

| # | Need | Verdict |
|---|---|---|
| 1 | Move or copy things between saves: ships, multitools, bases, corvettes, companions, frigates. Live save to live save is the common case. | Keep (headline) |
| 2 | Make room: park items or ships in a storage save. | Keep |
| 3 | Get back something lost from an older version. | Keep |
| 4 | Fix a broken save: orphan corvettes, stuck missions, bad items, bloat (Optimize). | Keep |
| 5 | Classic editing: currencies, inventory sizes, unlocking tech and recipes. | Keep |
| 6 | Customize: rename, change a ship's or multitool's look, companion traits. | Keep |
| 7 | Look around: where is X across all saves; compare two saves. | Keep |
| 8 | Add items to inventories. | Keep |
| 9 | Sort inventories. | Keep |
| 10 | Share: export a ship, base or multitool to a file a friend can import. | Keep |
| 11 | Duplicate a save as a new playthrough the game treats as a whole new save that reached the same state (new identity; bases and other ties need care). | Keep (needs study) |
| 12 | Account-wide unlocks: expedition rewards, Twitch drops, Quicksilver items. | Keep |
| 13 | Get unstuck: move the player or ship to a safe spot, a base, another galaxy. | Keep |
| 14 | Progress fixes: skip or reset a stuck mission step; ideally detect the stuck condition, but also manual. | Keep |
| 15 | Tech layout: arrange tech for adjacency and supercharged slots; repair, recharge. | Keep, low priority |
| 16 | Upgrades: ship or multitool class, inventory slot counts. | Keep |
| 17 | Mode changes: Permadeath to Normal, custom difficulty. | On ice |
| 18 | Edit many saves at once. | Keep |
| 19 | Update readiness: fresh backup, health and version check. Never convert retired items. | Keep |
| 20 | MCP server while the app runs, for the user's own AI agents. | Keep |
| 21 | Make a ship or an exocraft the current one, so the game uses it. | Keep (phase 6) |

## Far future (2026-11-08: big goals, written down so they are not forgotten)

| # | Need | Note |
|---|---|---|
| 22 | Show what a companion looks like. | Companions are procedural (creature id, seeds, descriptors). Showing one means rebuilding the game's model and colouring, or finding another source of images. |
| 23 | Edit companions, perhaps only eggs. | Seeds, traits, descriptors. R3 maps a companion's ties. |
| 24 | A repository of companions and eggs beyond the game's slots (18 egg slots, 30 companion slots in a 7.13 save). | Like NomNom's collections, but kept in the vault with full history. |
| 25 | Show what a ship, the freighter or the player's character looks like. | Same problem as 22: procedural models. A standard-library-only app cannot render 3D, so this needs its own design. |
| 26 | Copy and paste, wherever it can be done: mostly items, perhaps technology (2026-11-18). | **A first part built 2026-11-29:** Ctrl+click picks stacks, Ctrl+C copies them, Ctrl+V pastes them keeping their arrangement, Ctrl+Shift+V into the empty slots; blue and red outlines; anything that does not fit refused whole. Still to come: the yellow and green cases (overwrite, add to a stack of the same item, move aside), opening or repairing slots first, spilling, technology. The rules are below. |

### 26. Copy and paste: the rules (2026-11-18)

- **Copy once.** Show that something is waiting on the "clipboard".
- **Several at once.** In an inventory, Ctrl-click picks several items to copy.
- **The shape is kept**, as with cells in a spreadsheet: the copied items keep their layout.
  When something is on the clipboard, picking a target cell lights the cells a paste would
  write:
  - **Blue:** every one is fine. The inventory takes each item, and each target cell is open
    and empty.
  - **Red:** a target cell cannot take that kind of item. Paste is refused and nothing is
    pasted; a dialog says why.
  - **Green:** a target cell holds the same item, and the sum still fits: it is added to.
  - **Yellow, another item:** a paste opens "Items that will be overwritten", a table of
    item names and amounts, with Cancel (the whole paste), Move Target Item (to an empty
    slot), Move Pasted Item (to an empty slot), and Overwrite (the target item is deleted).
  - **Yellow, a damaged or closed cell:** a paste first asks "Open all required cells /
    repair first?", with Yes and Abort.
- **Room to move.** When something must move to another cell and no cell is empty, the closed
  or damaged cells are offered to open or repair. If that still gives too little room, the
  paste is refused.
- **Keys.** Ctrl+V pastes; Ctrl+Shift+V pastes into empty slots only.
- **Never an invalid result.**
  - Stack limits differ by inventory: some items stack higher on a ship than in the suit.
  - They differ by save mode too (normal, survival, permadeath and others); survival's are
    smaller.
  - When a large stack would not fit, ask "Some items will spill, allow auto-spill?" with
    Yes, Fill, no spill, and Abort.
  - Pasted technology never makes an invalid layout either: it follows the rules for what
    an inventory accepts, the exocraft's categories, and the items that must not appear
    twice.

## Listed 2026-11-22 (listed, not a must to implement right now)

| # | Need | Note |
|---|---|---|
| 27 | History, What changed: text longer than the column shows whole in a tooltip that stays while the pointer is over it (no timeout). | The field was cropped when longer than the column. **Built 2026-11-29.** |
| 28 | Clipboard **Show Me**, next to Clear: jump to the page the clip was copied from, with the same save, version and selection chosen again. | Needs the clip to remember where it came from (page, save, version, slot or row). **Built 2026-11-29:** Show me beside Clear, for a ship, corvette or design copied on Ship slots (its version too), one copied from a card (Assets), and stacks copied on Inventories (picked again). |
| 29 | Back and Forward return to exactly where the user was: the page, the save, the version, the inventory and the slot or row selected, also after a jump changed them. | All of them are recorded. **Built 2026-11-29:** Ship slots (save, version, card or design) and History (save, the versions picked) now return too, and picking another save or version there is a step; Assets, Inventories, Find items and Outfits did already. |
| 30 | A drag line between panels that share a page, wherever the split is fixed today. | Found 2026-11-22, most useful first: History's What changed list above its Items list; Ship slots' cards beside the Designs no ship uses panel; Storage's assets list above its items list; the Compare with before window's two lists; the main window's page list (low). The Changes page and the Thin the vault window have one already. **Built 2026-11-29:** History, Ship slots, Storage and the Before this change window; the main window's page list (low) is left. |
| 31 | Del on a technology slot removes the technology (Inventories), as Remove does. | Del already deleted a selected cargo item; technology was left for later. **Built 2026-11-29:** Del removes a technology too, with Remove's question. |
| 32 | Inventories: "Open all slots" in the right-click menu wherever the user right-clicks, whenever any slot could still be opened, not only on a closed slot. | Found 2026-11-22: a C-class ship's technology was opened to its 30; raised to S class, its most became 60, but no right-click offered "Open all slots" (only the button on top). The option belongs in the menu whenever any slot could be opened. Built 2026-11-22: every slot's menu offers it while a slot could still open. |
| 33 | A companion egg's asset card names its ancestor: the companion of the same save whose creature the egg carries. | The save has no parent field: an egg is a copy of its parent's creature. Checked on copies of 30 real saves: 622 of 684 eggs match a companion on all eight seeds (CreatureID, CreatureSeed, CreatureSecondarySeed, SpeciesSeed, GenusSeed, ColourBaseSeed, BoneScaleSeed, UA). Most match 3 or more companions, because hatched young carry the same seeds. So name the line, with the earliest-born of them as the likely ancestor. Of the other 62, 24 match no seed at all (the parent is gone, or the egg came from elsewhere) and 38 match some seeds only (the egg sequencer changed it?). Who sent an egg (SenderData) is not read today: the core's deny list (privacy.py: no ownership ids in the index; lifting it for the user's own saves is open). An egg's companion can be drawn from its own seeds, whichever ancestor produced it: hatching copies the egg as it is, and only Scale (+/-10 %) and Traits are re-rolled. So the egg's picture can be drawn from its own seeds, as a companion's is. Eggs have no picture today. |
| 34 | **Supercharge all slots** of a ship's or a multi-tool's technology. Also: say why **Supercharge this slot** is not offered, instead of leaving it out. | Other save editors have it. Savecraft supercharges any open technology slot; past the count the game's own class upgrade gives (class + 1: C 1, B 2, A 3, S 4; a freighter's the same) or outside the game's corner, it asks first. Some of those saves have more than that rule: C-class multi-tools with 3 and 4, and an S-class multi-tool with 60. So the game keeps more. It works in the game. |
| 35 | A ship's and a multi-tool's **base stats** on its asset card (the save's `BaseStatValues`: damage, shield, hyperdrive and so on). | Savecraft reads them already (`upgrades.py`, the class change). **Built 2026-11-29:** Base damage, shield, hyperdrive, maneuverability; a multi-tool's damage, mining, scanning. |
| 36 | The **range** of each stat for the ship's or multi-tool's type and class (an idea from Discord: "stat ranges ... while checking them"). | The ranges are the game data's `BaseStatsPerClass`. **Built 2026-11-29:** a tooltip only: the card shows the value, the range "S class: 50 to 75" shows while the mouse is over the stat; not for a multi-tool, whose type its save does not keep. |
| 37 | An **Edit <asset type>** dialog: every parameter of the asset, per its type: its seed (with the picture of the look it gives, before it is applied), class, stats and so on. Right-click **Edit <asset type>**, and an **Edit <asset type>** button. | From a Discord idea (seeds for the look); later. Today: **Take the look of another ship...** (same model, any save) and the class change. |
| 38 | **Travel to any system:** a galaxy and a system the user enters (portal glyphs or coordinates); the player wakes up in its space station, as **Get unstuck** does for the systems Savecraft offers. Also show where the player is now, as glyphs. | From a Discord idea ("Like Goatfungus's Coordinate Viewer, but easier to use"). The write is Get unstuck's (`travel.wake_in_station`) to an entered address. Needs an in-game check of an address whose system index does not exist in its region. **Built 2026-11-24:** Get unstuck's last choice, **Another system** (galaxy, then glyphs, coordinates or a glyphs.had.sh place; where the player is now shown as glyphs and coordinates). Refused are system 0 and the core (distance under 8); asked about first are 7B-3E8 and 42A-FFF (the game makes a system its region lacks, from the address alone; likely not on the map), purple ones (hidden on the map until unlocked) and a trip from an expedition (not known). Open: the in-game check. |
| 39 | **Add item refuses what the game never puts in a slot:** building parts the game only teaches for the build menu (`rules.slot_sources` `held` false: CONFIRMED), and perhaps vendor tokens (`GiveRewardOnSpecialPurchase` set: PLAUSIBLE). | Some things should not be placeable in an inventory, but Savecraft allowed them (the "Built to Last" Poster, the "Euclid Moonrise", "Ship and Pilot" and "The Black Hole in the Wall" Signs). nmsdata 1.15.0 adds the table; older sets need its fallback rule. For later, with a test: `tests/test_never_held_items.py`, marked to fail until it is built. |
| 40 | **Companion editor:** make a new companion (griffins and the others the game does not give) and change one's species, seed, size and look, with its picture before it is applied. | From a Discord idea; later. Today: copy, move and park companions, set their traits. Needs study: which creatures can be companions, the parts valid for each. Part of the Edit dialog (need 37). |
| 41 | **Pilot editor:** a squadron pilot's rank or class, ship type, seed and look, race, with its picture before it is applied. | From a Discord idea; later. Today: copy, move, park and export pilots. Part of the Edit dialog (need 37). |
| 42 | **Unlock a squadron pilot slot** on its own, without copying or moving a pilot into it. | Later. Today Savecraft unlocks one only for a pilot it brings. |
| 43 | **See the 18 cold-storage ship slots.** | Later. The game's **Starship Archive** (the freighter bridge's fleet terminal), `PlayerStateData.ArchivedShipOwnership`, 18 records per game, kept dense (a gap makes a restore delete the wrong ship); each a whole ship (stats, class, technology; its general and cargo items emptied) with its look and the name, type and class it shows. Cards can be drawn as the Ship slots page draws them. Archive and restore follow the game's own steps (checked in the game: archive, restore, and the ship in use). Where: on the Ship slots page, perhaps as boxes with dotted lines around them, apart from the main 12. |
| 44 | **Freighter editor:** its class, stats, seed and model, with its picture before it is applied. | From a Discord idea; later. Today: rename, its inventories (supercharged slots too), the look of another of its kind, copied whole in place of another save's. The class needs study (how the game upgrades a freighter). Part of the Edit dialog (need 37). |
| 45 | **Frigate editor:** a frigate's type, seed and model. | From a Discord idea; later. Today: its traits (stats and class follow, as the game's), rename, copy, move, park. Not planned: a frigate away on an expedition. Part of the Edit dialog (need 37). |
| 46 | **Learn everything:** every technology, product, base part and refiner recipe the game has, and every word of a race, from the game data (not only what another save knows). | From Discord ideas; later. Today: **Learn from another save** (or all of them) teaches those kinds, glyphs and words; the Unlocks page unlocks each of the 16 glyphs. Words need study (how the game keeps known words; whether every word in the data can be known). |
| 47 | **Settlement editor:** a claimed settlement's name, stats (population, happiness, productivity...), buildings and their upgrades, settlers. | From a Discord idea; later. Today: **Copy a settlement or song...** (Saves page). Needs study: what the save keeps, and what the game's servers keep for a claimed settlement. |
| 48 | **Edit in the Raw view:** a single value (a number, a text, true or false), as a held change like any other (kept in the vault first, Apply, Undo). Pasting whole JSON blocks: not proposed. | From a Discord idea; later. Today the Raw view only reads; ownership data shows hidden (the core's deny list, questioned under need 33). |
| 49 | **Parts left:** the Saves page shows how many base parts a save may still build (21,000 less its count) next to its count. | Discord (a tester): "A precise number would be really useful." Offered 2026-11-23. **Built 2026-11-29:** a Parts left column beside Base parts. Today: the Assets page's **Parts** column (each base, each corvette) and the Saves page's **Base parts** (the save's count as the game counts it, with a question before a change reaches 21,000). |
| 50 | **Corvette workshop drafts made visible:** the Saves page's **Base parts** split by what counts (planet bases, the freighter, corvettes, workshop drafts, space stations), so a draft stands out ("740 (draft 173)"); the Ship slots page lists a draft beside **Designs no ship uses**, with its parts and "counts toward the limit; finish or cancel it at the corvette workshop". Removing a draft from Savecraft: later, once the game's rules are known (Savecraft leaves drafts alone today). | Parts counted from corvette workshop drafts (work in progress) were hard for users to see. The count includes them already (`construction.COUNTED`: ShipBaseScratch, UITempShipBase); nothing shows them. A set of real saves: one draft, save27, 173 of its 740 parts. **Built 2026-11-24 (1+2):** the Saves page's Base parts reads "740 (draft 173)", its tooltip the parts by kind; the Ship slots side panel's **Workshop draft** gives its parts and the corvette it is for. Removing a draft: still later. |
| 51 | **Every system visited:** the save's list of visited systems (the game trims it) merged across every vault backup, further back than the game's own list; each with its galaxy, glyphs and name; **Travel there** (need 38). | Discord (a tester: "a full index of all systems that I've visited (in game list doesn't go back very far)"); later. A generated system name needs study (the game's name maker). |
| 52 | **Objects placed outside a base** (save beacons, signal boosters, exocraft geobays, portable refiners, flags: `BaseBuildingObjects`) listed by galaxy, system and planet, each with **Remove**. | Discord (a tester): "ability to remove save beacons that I've lost track of". Nothing else in the save points at one; Remove deletes its entry and nothing else. Safe: save beacons and save points (confirmed) and 32 more (likely). Ask first: geobays ("the exocraft stays, the console goes") and anything holding contents (refiners, cookers, harvesters, fossil displays: the contents are lost). Not in the 21,000-part limit; a removal frees one of the planet's 5 places. A set of real saves: 36 save beacons (`^BUILDBEACON`), 4 save points (`^BUILDSAVE`), 6 geobays, a refiner, a flag; one save holds 29. In-game test: remove one beacon, load, fly there. **Built 2026-11-29:** **Remove...** on a save beacon, a save point or a Geobay row of Assets (`placed.py`); other objects (refiners, flags...) are not listed yet. In-game check G66. |
| 53 | **Jump to egg:** a button on an egg's card that opens the inventory holding its item. | The card's Location names that inventory already. **Built 2026-11-29:** the button and the right-click entry open it with the slot selected. |
| 54 | **A companions page:** every companion and egg in one place. | Later. |
| 55 | **The video on how to use Savecraft**, linked (Credits, help). | When the video exists. |
| 56 | **Context-sensitive help.** | Later; to be designed. |
| 57 | **Eggs whose item and record do not match:** each egg record listed with its count of `^EGG<i+1>` items (1 normal, 0 no item, 2+ duplicated) and `^EGG<n>` items whose record is empty (dead); a record without its item copied, moved or repaired in place (a new `^EGG<i+1>` in its own save). | Hatchery Run's Patrol Quad record (Eggs[9], the Expedition 5 reward) lost its `^EGG10`; without the item the game cannot hatch, send or discard it. `^ODD_EGG` is the Void Egg (Starbirth), tied to no record. Across 85 save copies: 66 records without an item, 39 duplicated items, 9 dead items. Today Savecraft refuses such a record. How a record loses its item, and how items get duplicated or dead, must be understood before it can be fixed safely. No fix before then. |
| 58 | **One settlement in several saves:** give a settlement to several saves at once, so each of them has the same settlement. **First, a test in the game**: copy one claimed settlement (Assets, its row, **Copy to another save...**) into two other saves; in the game, change it in one save (build, a settler's request, a decision), save, load another of them and see whether the change is there. What decides it: the game sends a settlement's state to Hello Games' servers by the settlement, not by the save (the Duplicate note: "which one the servers keep is not known"). | Later: the feature only if the test shows one shared settlement. **Tested 2026-11-24: not possible in the game.** The test: a request denied in one save, a different request accepted and a building stage started in the other; neither showed in the other save. Each save keeps its own copy; the game uploads a summary for other players but never loads a settlement it owns back from the servers. The nearest thing is copying it again, which replaces the other save's progress there. Savecraft now says so before every settlement copy, and in the Duplicate note. |
| 59 | **Go there:** from anything with a place (a planet base, a saved location, a settlement, a save beacon or save point), the player loads there: on foot on the ground, the ship beside them; in the system's station for a place in space. Save beacons and save points listed on Assets. | As Get unstuck does, but from anything that has a place, a save beacon too. Planet-local and system frames, the load's ground snap (60 m), every planet's centre from its address (systemgen.py, exact in 14 real systems). **Built 2026-11-24.** Open: in-game check G61. |
