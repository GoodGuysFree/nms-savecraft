# Known issues

Kept on record for the release notes. Found in a code review; each was judged low and left as
is.

- **A companion or egg with no time saved gets no made-up name.** Savecraft makes up the name
  the game shows for an unnamed companion from its birth time, and for an egg from the time it
  was laid. When a save holds no such time, Savecraft shows the creature's type instead. Every
  companion and egg in the saves checked so far has one.
- **Several Steam accounts may be numbered differently from NMS Save Vault.** With more than
  one Steam account on a computer, Savecraft numbers them by folder ("S1.9", "S2.9"), counting
  only folders that hold saves. NMS Save Vault numbers them in the order it was set up with. So
  the same code can name a different account in the two apps. With one Steam account (and any
  GOG or Xbox saves) the codes agree.

Found in a code review (2026-11-18) and left as is, each judged low:

- **A corvette's first picture takes up to half a second.** Ships and multi-tools take about a
  twentieth of a second; a corvette is put together from its parts, which takes 0.2 to 0.4 s
  the first time its card is shown (it is kept after that). The window waits meanwhile.
- **Pictures are read once per run.** If the game data's pictures are replaced while
  Savecraft runs, it keeps drawing from what it read first; the next start reads the new ones.

Likely, not yet checked in game (2026-11-19):

- **A living ship's package is called a Node by a likely rule.** The game names some packages
  "<name> Node" ("Genetic Repository"); Savecraft does so for living-ship technology, which is
  the likely set, not yet checked in game.

From the data-corruption audit of 2026-11-23; the findings that could lose data or undo out of
order were fixed, these were left as is:

- **Apply All Changes writes the saves before the account unlocks.** An unlock that cannot be
  written then is said and still waits; the saves are written.
- **Apply All Changes is one operation over every save it writes.** Its Undo puts them all
  back, so once the game saved one of them, undoing it also offers to roll that one back.
- **Two identical stacks moved both ways between two saves in one batch**, or an asset edited
  after a move and moved back, can be written in a less safe order (not the receiving save
  first).

Found in a code review (2026-12-01) and left as is, each judged low:

- **A saved location copied next to one the target has may be judged by whole units.** The
  game takes two of the same type in one system for one destination when their names match or
  they are within 1 unit; Savecraft compares the places rounded to the unit, so two a hair
  apart on either side of a half can count as two (both are then listed), and two 1 to 1.7
  units apart as one (the save is greyed).
- **A saved location the game would drop can be offered.** Another player's base with no
  facing set is offered and then refused when copied, saying why. None was seen in real saves.

Left as is for 0.1.0:

- **An imported file is checked field by field, but not every value is.** Each value must be
  of the kind the save keeps there (text, a number, a list), every seed a seed and every name
  text, inventories stack by stack, and every base part needs its ObjectID and its Position,
  Up and At as three numbers. Other values are not checked for range, and an empty value
  elsewhere passes, so a damaged or hand-edited ship, base or other shared file could still
  put a broken value into a save. Undo puts that save back.
- **After the vault moves to another folder, changes made before the move cannot be undone
  from the Changes page.** Every version of every save is still in the moved vault: NMS Save
  Vault can restore any of them.

Left as is for 0.1.6:

- **Installing an older zip over a newer copy asks nothing.** install.bat copies whatever zip
  it comes in; one older than the copy already installed (after Install update moved it on)
  replaces it without a question. Your saves and settings are not touched.
- **Fix a mission says nothing of a mission a game update renumbered.** When a step would
  start or finish such a mission, its state is not known, so that mission is left out of the
  step's warnings instead of being named.
- **On the Terrain page, Clear digs far from your bases has not been checked in the game.**
  The other five changes have been.

- **Go there to ground a deleted base left may land a little off.** It puts you in your ship
  above the spot; in one test (2026-12-27) the ship came down about 0.2 degrees of longitude
  away, and the dig there was hard to see. Going to a dig a base keeps lands about 2 u from it.

- **Install update on a Mac has not been tried on a Mac yet.** From 0.1.8 an Apple silicon Mac
  updates itself as Linux does; if an update cannot be put in place, the old version is put
  back. Download the new kit from the releases page if it fails.
