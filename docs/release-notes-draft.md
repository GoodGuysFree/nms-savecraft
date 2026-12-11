# NMS Savecraft 0.1.0: release notes

The first public release of NMS Savecraft, a No Man's Sky save editor built around moving
things between saves. It works on the same vault as
[NMS Save Vault](https://github.com/GoodGuysFree/nms-save-vault): every save is kept there before
Savecraft changes it, and almost every change can be undone.

**For No Man's Sky 7.16 (Steam, GOG and Xbox).** Savecraft changes Steam, GOG and Xbox
(Game Pass on PC) saves of that version. It asks first before it changes a save of an older
version that keeps the same fields, and warns before it changes a save of a newer one. Close
the game (and the Xbox app, for an Xbox save) before changing a save.

## What it does

- **Assets**: everything you own in every save (ships, corvettes, multi-tools, freighters,
  frigates, squadron pilots, exocraft, companions, eggs, bases, saved locations: split into
  your bases, other players' bases, space stations and more), with pictures
  drawn the way the game draws them. A ship's or multi-tool's card shows its base stats (point
  at one for the range its type and class roll it from), and an egg's card takes you to the
  inventory slot holding it and names the companion it most likely came from. A save beacon,
  save point or Geobay you placed and lost track of can be removed. **Systems visited** lists
  the systems your saves remember, further back than the game's own list (from your vault's
  backups too), each with its name, galaxy and portal glyphs.
- **Go to a planet**: type a planet's portal glyphs and a latitude and longitude as the Analysis
  Visor shows them, and arrive in your ship over that spot, as low as the ground the save
  knows there allows.
- **Go there**: load at any base, saved location, settlement, save beacon or visited system, in
  any galaxy, of the main game or of the expedition you are on; the game's load screen says the
  new place.
- **Copy to another save**: ships, corvettes with their interiors, multi-tools, pilots,
  companions, eggs, exocraft, frigates, bases, settlements, the saved locations of space
  stations and other players' bases, and the systems you visited. A copy goes between Steam
  (GOG) and Xbox saves too. **Move to another save**: ships, corvettes, multi-tools, pilots,
  companions and eggs, within one platform; a move changes both saves or neither, and one
  undo puts both back. A change that would bring a save to the game's
  construction limit (21,000 base parts, counted over the whole save) asks first, and the
  Saves page shows how many parts each save can still build.
- **Ship slots**: a save's 12 ship slots, each ship drawn, and its corvettes' designs. It
  points out a corvette the game won't offer or one wearing the wrong design, and puts it
  right, in the main game and in an expedition. Drag a ship to another slot, copy and paste ships and corvettes between saves, and
  give a corvette another's design.
- **Inventories**: the game's grid with icons. Drag stacks, add items and technology, repair,
  fill, split a stack, and open slots within the game's own limits; supercharge any
  technology slot (past the game's count it asks first). **Supercharge all slots** of a ship,
  multi-tool, the exosuit or the freighter in one change, and **Revert supercharged** lays them
  out as the game itself does. Del
  removes what is selected. Pick several stacks with Ctrl+click and copy them (Ctrl+C), then
  paste them (Ctrl+V) in the same arrangement, in that save or another, or into the empty
  slots one after another (Shift+V). Drag one of several stacks picked to move them all, and
  right-click one of them to recharge, fill, repair, damage, supercharge, open or remove them
  all at once. Copy technology too: pasted into a technology inventory it is installed, if the
  game allows it there; pasted into a general inventory it becomes the archived technology
  package the game makes, and a package pasted or dragged into a technology inventory is
  unpacked and installed. Damage a
  ship's or multi-tool's slot the way the game does. Sort an inventory by kind, name, amount
  or value.
- **Edit ship**: name, class, type, seed, colours, paint, base stats and slots, a Fabricator
  ship's parts, and a starship turned into a living or Sentinel ship and back. A type change
  puts the technology the new type can't use into the general inventory as packages, where
  there is room. A ship changed to a type or model the game makes only in S class (Exotic,
  Sentient, and some special models) becomes S class. Colours offers only the colours the
  ship's model uses. **Create ship...**
  makes a new ship of any type in an empty slot.
- **Find items**: every stack of an item in every save. Rewards and unlocks can be found by name
  too.
- **Outfits**: what each save's player wears and the six stored outfits, drawn. Copy one to
  another save.
- **Unlocks**: what your account has unlocked and what a save can still claim for free, kind
  by kind, each kind counting how many are unlocked of how many, with a search in the kind
  picked or in all of them. Rewards can be unlocked for the account, and appearance parts,
  portal glyphs and other things earned in play can be unlocked in a save, one at a time or all
  of a kind at once, and so can blueprints, refiner and cooking recipes, and the words of each
  race, and the legacy base parts the game no longer hands out (Wood, Concrete and Metal, and
  the freighter's legacy rooms). A copy that brings in something the save hasn't unlocked asks
  first.
- **Titles**: choose the title a save's player shows, from every title of the game (a locked one
  can be unlocked too), and give a save a title's items.
- **Saves**: rename a save, set currencies, get unstuck, fix a stuck mission (listed as the
  game's log lists them), duplicate a save as a new playthrough (Steam and GOG), learn from
  another save, unlock a squadron pilot slot, and look at the raw save.
- **Share**: export a ship, multi-tool, pilot, companion, frigate, corvette or base to a file,
  and import one (NomNom, goatfungus and NMS Model IO Tool files too).
- **History and Changes**: compare versions, get things back, and undo changes, including
  the account unlocks. Pin a version so it is always kept; **Thin the vault...** lets old
  backups go by NMS Save Vault's schedule, after listing every one it would delete.
- **Newer versions**: Savecraft asks once whether to check GitHub for a newer version; then it
  checks once a day and, when one is out, shows what changed (**What's new**, on its bar). On
  Windows it installs it when you say so; on Linux and macOS it opens the download page.
  That is the only thing it goes online for.

## Install

**Windows:** download `NMSSavecraft-0.1.0-windows.zip`, extract it, and run
`NMSSavecraft\NMSSavecraft.exe`. Nothing is installed. If Windows warns about a downloaded
program, choose **More info**, then **Run anyway**: the launcher is the Python Software
Foundation's signed Python, and Savecraft has no signature of its own. SHA-256:
`<zip sha256>`.

**Linux (x86_64):** download `NMSSavecraft-0.1.0-linux-x86_64.tar.gz`, extract it, copy your
save folder first (its README.txt says where Proton keeps it and how), then run
`./NMSSavecraft` in the `NMSSavecraft-0.1.0` folder. Steam saves only. SHA-256:
`<linux sha256>`.

**macOS (Apple silicon):** download `NMSSavecraft-0.1.0-macos-arm64.tar.gz`, extract it, copy
your save folder first (its README.txt says how), then open `NMSSavecraft.app` in the
`NMSSavecraft-0.1.0` folder: right-click it and choose **Open** the first time, as it has no
Apple signature. macOS: waiting for confirmation - if you use it, please report. SHA-256:
`<macos sha256>`.

## Bundled core

NMS Save Vault core `<core version>`, wheel SHA-256 `<core wheel sha256>`.

## Known issues

- A companion or egg with no saved time shows its type instead of a made-up name.
- With several Steam accounts on one computer, Savecraft and NMS Save Vault may number them
  differently.
- A corvette's picture takes up to half a second the first time.
- Pictures are read once per run.
- A living ship's package is called a "Node" by a rule that hasn't been checked in the game yet.
- In mission text, values only the running game knows show as "...".
- Apply All Changes writes your saves first and your account unlocks after. If an unlock
  can't be written, Savecraft tells you and keeps it waiting; the saves are already written.
- Undo of an Apply All Changes puts back every save that Apply changed, not just one.
- If one Apply moves an item stack from one save to another and an identical stack back the
  other way, the two saves may be written in a less safe order. Apply them one at a time.
- When you import a ship, base or other shared file, Savecraft checks its layout and the kind
  of every value, its seeds, its names and its base parts' places, but not every value's
  range. A damaged or hand-edited file could still put a broken value into a save. Undo puts
  that save back.
- If Savecraft or the computer stops in the middle of duplicating a save, the half-made copy
  may not be listed on the Changes page.
- A saved location copied next to one the target save has is compared by whole units: two a
  hair apart can count as two, and two 1 to 1.7 units apart as one.
- Another player's base with no facing set is offered for a copy, then refused, saying why.
- After the vault moves to another folder, changes made before the move cannot be undone from
  the Changes page. Every version of every save is still in the moved vault: NMS Save Vault
  can restore any of them.

## Not in this release

- Laying out technology for the adjacency bonus, and Optimize (left-over corvette interiors and
  lost eggs). Both are parked until they can be checked in the game.
- Pasting over a stack, adding to a stack of the same item, or spilling what does not fit
  into other slots: a paste that cannot all go into empty slots is refused instead, and
  says why.
- Duplicating an Xbox save as a new playthrough (Steam and GOG saves only, for now).
