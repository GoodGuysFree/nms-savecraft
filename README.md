# NMS Savecraft

A No Man's Sky save editor built around moving things between saves (ships, multitools,
bases, corvettes, companions, frigates). Every save is backed up before it changes, and
almost every change can be undone.

## Status

0.1.9 is the current release, for No Man's Sky 7.16 on Steam, GOG and Xbox (Game Pass on
PC). About 5,400 tests (`uv run --extra dev pytest`).
Development needs the [NMS Save Vault](https://github.com/GoodGuysFree/nms-save-vault)
checkout beside this one, in a folder named `NMSVault`: its core library comes from there.
From this repo's folder:

```
git clone https://github.com/GoodGuysFree/nms-save-vault ../NMSVault
```

To work on Savecraft, see [CONTRIBUTING.md](CONTRIBUTING.md); to make a release, see
[RELEASING.md](RELEASING.md).

## Install

On Windows:

1. Download `NMSSavecraft-<version>-windows.zip` from the release and check it against its
   `.sha256` file if you like.
2. Extract it anywhere, then run `NMSSavecraft\NMSSavecraft.exe`. Nothing is installed: delete
   the folder to remove it. Or run `install.bat` in that folder: it copies it to
   `%LOCALAPPDATA%\Programs\NMSSavecraft` and offers a Desktop and a Start Menu shortcut, and
   `uninstall.bat` removes them; neither touches your saves, vault or settings.
3. Windows may warn about a program downloaded from the internet (SmartScreen). The launcher is
   the Python Software Foundation's signed `pythonw.exe` renamed; Savecraft has no signature of
   its own. Choose **More info**, then **Run anyway**.
4. Some antivirus programs (Bitdefender, for one) may flag or quarantine Savecraft, as a new
   program without a signature, or call it "masquerading" (MITRE T1036) because
   `NMSSavecraft.exe` is Python's `pythonw.exe` under another name. It is a false alarm: check
   the download against its `.sha256` file, then restore it and add an exception for the
   `NMSSavecraft` folder.
5. An antivirus that guards folders such as Documents or Desktop (Norton 360, for one) may ask
   before **Install update** replaces Savecraft's files there. Allowing it is safe. To avoid the
   question, run `install.bat` once: it puts Savecraft in `%LOCALAPPDATA%\Programs`, which such
   protection does not guard.

It carries the game data it needs (item names, icons, pictures) for the game version it was
built for. It changes saves from game version 7.00 on (an older version's after a question, a
newer one's after a warning); close No Man's Sky before changing a save.
Steam, GOG and Xbox (Game Pass on PC) saves are changed; close the Xbox app too before
changing an Xbox save.

On Linux and macOS:

- **Linux (x86_64):** download `NMSSavecraft-<version>-linux-x86_64.tar.gz`, extract it, and run
  `./NMSSavecraft` in the `NMSSavecraft-<version>` folder. Steam saves (Proton) are changed.
- **macOS (Apple silicon):** download `NMSSavecraft-<version>-macos-arm64.tar.gz`, extract it,
  and open `NMSSavecraft.app` in the `NMSSavecraft-<version>` folder (its `README.txt` says how to
  let macOS open it the first time).

Copy your save folder first: each kit's `README.txt` says where it is and how.

What it does:

- **Assets**: everything you own in every save on Steam, GOG and Xbox (ships, corvettes,
  multi-tools, freighters, frigates, squadron pilots, exocraft, companions, eggs, bases, saved
  locations), the latest copy of each, with how many other saves have it and how many earlier
  states the vault holds of it. Filter, group, open its inventory.
- **Find items**: every stack of an item in every inventory of every save, with the game's
  icons; double-click jumps to the slot.
- **Inventories**: each inventory laid out as in the game, with icons and amounts; drag a
  stack to move or swap it; fill, set, repair, recharge, duplicate, split, remove a stack; move it
  to another inventory, or to an inventory of another save of the same platform (one write over both), or copy it there; add a substance or a product of the game; repair or fill everything; sort it by kind, name, amount or value;
  open more slots, within the game's limits (exosuit, freighter, storage, exocraft, and a ship or
  multi-tool by its type and class), and supercharge any technology slot (past the game's count for that inventory it asks first); install a technology of the kinds an inventory takes.
  Ctrl+click picks several stacks (⌘ instead of Ctrl on a Mac); Ctrl+C and Ctrl+V copy and paste them in their arrangement,
  into that save or another.
  Stack limits are the game's own, read from the save.
- **Copy to another save**: a multi-tool, a ship, a corvette (with its interior), a squadron pilot or a
  companion, from any save of game version 7.00 on into a free slot of another save
  (for a pilot or a companion, an empty slot the save has unlocked); an exocraft, in place of
  that save's own of its type; a frigate, onto the end of its fleet; an egg, with its egg item;
  a freighter, with its interior, in place of that save's own; a planet or space base, with
  its teleporter and its terrain edits; a claimed settlement (Saves
  page), with its teleporter; a ByteBeat song. Only that save changes.
- **Fix a mission**: move a stuck mission back or on a stage, finish or restart it, or run one of the game's own repair missions again (Saves page).
- **Duplicate as a new playthrough**: a copy of a Steam or GOG save in an empty slot, a playthrough of its own (Saves page).
- **Move to another save**: a multi-tool, a ship or a corvette (not the one in use), a squadron pilot, an egg or a
  companion (not one in the pet battle team) leaves its save and lands in another of the same platform in
  one write: both change or neither, and one undo puts both back.
- **Companion traits**: helpfulness, aggression and independence, from a companion's card.
- **Pilot traits**: a squadron pilot's skills, quality, quirk, note and class (C to S), as the
  game's Pilot Information page shows them: pick what you want and Savecraft finds it.
- **Learn from another save**: technologies, products, base parts, refiner recipes, portal glyphs and words another
  save knows, each kind ticked or not, for the one save selected.
- **Outfits**: what each save's player wears and the six outfits it keeps, each drawn as the game
  draws it; copy one to another save, to wear or into an outfit slot.
- **Missing unlocks**: a copy, move, look or import that brings in a part, texture, freighter
  engine or ship trail the save and its account have not unlocked asks first whether to unlock
  it in that save too.
- **Raw view**: a save's JSON with readable field names, read only (also while the game
  runs): find a field name or a value, copy a path or a value. Ownership data stays hidden.
- **Unlocks**: what your account has unlocked (expedition rewards, Twitch drops, Quicksilver
  items, titles) and which of them a save can still claim for free at the game's vendors;
  chosen ones are unlocked for the account (the account file is kept in the vault first);
  appearance parts and other things earned in play are unlocked in a save, and so are the
  legacy base parts the game no longer hands out. **Find items** finds them by name too.
- **Titles**: choose the title a save's player shows, from every title of the game (a locked
  one can be unlocked too), and give a save a title's items.
- **Storage**: **Park in storage** takes an asset or a stack out of its save and keeps it in
  the vault; **Fetch back...** puts it into a save you choose (several at once too). The
  **Storage** page lists what it holds.
- **Share**: export a ship (`.scs`), a multi-tool (`.scm`), a squadron pilot (`.scp`), a
  companion with its accessories (`.scc`), a frigate (`.scf`), a corvette with its interior
  (`.scv`) or a base (`.scb`) to a file (also while the game
  runs), and import one into a free slot of a save (a frigate: the end of its fleet). A file from an older or a newer game version is fitted to
  that save's shape, after a question. A file without the shape the save keeps that kind in
  is refused; not every value deep inside a file is checked. NomNom's (`.shp`, `.mlt`, `.sqd`), goatfungus's (`.sh0`,
  `.wp0`) and NMS Model IO Tool's (`.nmsship`, read only) files are imported too, when they have the shape the save keeps that kind in, and a file can be saved in NomNom's or goatfungus's format for their users. A
  ship's look (paint and parts) goes with it, in a copy, a move or a file.
- **Saves**: the save each slot loads, its mode, hours and game version, and how many base
  parts it can still build.
- **Ship slots**: a save's 12 ship slots, each ship drawn, and its corvettes' designs: a
  corvette the game won't offer, or one wearing another's design, is pointed out and put
  right; drag a ship to another slot, copy and paste ships and corvettes, give a corvette
  another's design. The ships in the freighter's **Starship Archive** show below them:
  archive a ship, restore one to a slot, or delete one.
- **Multi-tools**: the multi-tools a save carries and the ones stored in its multi-tool racks;
  store one in the rack, take one out, delete a stored one.
- **Eggs/Companions**: a save's companion slots (locked ones too), its battle team and its
  eggs with when each hatches; move a companion to another slot (its accessories and team
  place follow), release one, unlock a slot, make an egg ready to hatch.
- **History**: a save's versions in the vault; compare two (or one with the save now): which
  assets came, went or changed, and how much of each item. A multi-tool, a ship or a squadron
  pilot, a companion, an exocraft or a frigate that went or changed since a vault version (of
  game version 7.00 on) can be got back from it, into the save as it is now.
- **Edit ship**: name, class, type, seed, colours, paint, base stats and slots; **Create
  ship...** makes a new ship in an empty slot.
- **Problems**: the problems Savecraft finds in your saves, with a fix where it has one.
- **Edits** (saves of game version 7.00 on, with the game closed): rename a
  ship, multi-tool, freighter, frigate, companion, exocraft, base or saved location; rename
  the save; set Units, Nanites and Quicksilver; make a ship or an exocraft the current one;
  give a ship the look of another ship of its model, in its save or another; take a saved location off the teleporter's list; **get unstuck** (wake up in the space
  station of the system you are in, or of your freighter's, a base's or a saved location's);
  **go to a planet** (a latitude and longitude on any planet, by its portal glyphs).
  Every change goes through the NMS Save Vault core's write pipeline: the save is kept in the
  vault first (Savecraft starts the vault when there is none, with your yes), and the
  **Changes** page undoes almost every change.

Run it with `uv run python -m nms_savecraft`, or build the portable Windows app (no Python
needed on the machine that runs it) with
`pwsh -ExecutionPolicy Bypass -File packaging\build_portable.ps1`: it makes
`dist\NMSSavecraft\` with `NMSSavecraft.exe` (and `NMSSavecraft-console.exe`, which shows the
log), from the signed Python runtime and the NMS Save Vault core built from `../NMSVault`
(`-CoreWheel` takes a published one; `BUILD-INFO.txt` says which). The portable app carries its game data (item names,
icons, pictures). Run from source, it reads a game-data export (see
[CONTRIBUTING.md](CONTRIBUTING.md)), from `NMS_SAVECRAFT_GAMEDATA`. The first start reads every save and vault version once (about a
minute for a large vault, while the saves are already shown); later starts read only what
changed.

How to use it: [docs/using.md](docs/using.md).

## How it works

- Every edit is a transaction against a versioned vault. It produces a new save version that
  records where it came from, and it reaches the live save through the journaled write
  pipeline of the NMS Save Vault core library. That pipeline makes the backup, writes,
  checks and can undo.
- Edits change only the bytes they mean to change. Unknown and future fields pass through
  untouched.
- A save of a newer game version than Savecraft's game data is changed only after a warning;
  a save file layout the core does not know is refused, not guessed at.
- Item names, limits and tables come from each game build's own data, not hand-kept lists.
- Offline: it goes online only to check GitHub for a newer version, if you allow it. No AI
  inside the app, no telemetry.

Savecraft works on the same vault as [NMS Save Vault](https://github.com/GoodGuysFree/nms-save-vault):
install either or both, and each sees the other's changes. See [DESIGN.md](DESIGN.md).

## License

GNU General Public License v3.0 or later (see [`LICENSE`](LICENSE)). It bundles the NMS Save
Vault core library, which is GPL-3.0 and partly derived from GPL-3.0 work (see that project's
credits), so GPL-3.0's copyleft applies to the whole work.

The release kits also carry game data from No Man's Sky (item names, icons, pictures and
tables). That data belongs to Hello Games and is not covered by Savecraft's GPL-3.0 license.

No Man's Sky is a trademark of Hello Games. This is an unofficial fan tool, not affiliated
with or endorsed by Hello Games.
