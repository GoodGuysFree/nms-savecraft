# Ship slots page and the clipboard — design

Status: built 2026-11-21: everything below, the parked items of section 9 too (moves and swaps,
and a new corvette from a design). Not tested in the game yet: moves and swaps, and a new
corvette from a design. The items marked **[open]** were open questions about the game when this
was designed.

A page for ship slot maintenance, designed so that the clipboard is a general facility: the rest
of copy and paste can be added to it later.

## 1. What the game does (known today)

- A save has 12 ship slots (`ShipOwnership` 0-11). A corvette is a ship whose model is
  `BIGGS.SCENE.MBIN`; its design is a separate *part list*: a `PersistentPlayerBases` record of
  type `PlayerShipBase` whose `UserData` is the ship slot.
- A corvette whose design is not linked (no part list names its slot) is not offered by the game (seen in a real save's slot 14, the
  Hammer of the Deep).
- Each part list carries the time it was made (`Owner.TS`, read through `api.owner_time`). In
  a real save each corvette's seed is that same time (0 or 1 s apart), so a part list left behind
  can be matched to the ship it was made for. Whether the game needs the match: **[open]**.

## 2. Corvette problems (what earns a save its "(!)")

| Code | Problem | Card or panel shows |
|---|---|---|
| P1 | A corvette no part list is linked to (its design may sit elsewhere, see P4) | Card: red "Design not linked: the game won't offer this ship" |
| P2 | A part list naming an empty or non-corvette slot (an orphan) | Side panel |
| P3 | Two part lists naming one slot | Card: red "Two designs: the game uses one of them" + the other in the side panel **[open]** |
| P4 | A part list made for another slot's corvette (its time matches that ship's seed) | Card and panel: "Made for ship slot N" |

`corvette_problems(root) -> list[Problem]` lives in a new module `shipslots.py` (no GUI), with
tests on built saves. A Facts field keeps the count per version, so the version list and the
"(!)" come from the existing facts cache, not a new decode.

## 3. The page

```
Ship slots   the 12 ship slots of a save, its corvettes' designs
Save: [Hatchery Run (!)          v]   Version: [Live (with your changes)     v]
+---------+---------+---------+---------+  +- Designs no ship uses ----------+
| 1       | 2       | 3       | 4       |  | [pic] 85 parts, made 2025-09-02 |
| picture | picture | picture | picture |  |       Made for ship slot 2      |
| name    | name    | name    | name    |  | [pic] 48 parts, made 2025-08-31 |
| class   | class   | class   | class   |  |       Made for ship slot 1      |
+---------+---------+---------+---------+  |                                 |
|  5 ...  |  6 ...  |  7 ...  |  8 ...  |  | [Use for slot...] [Remove]      |
+---------+---------+---------+---------+  | [Copy to clipboard]             |
|  9 ...  | 10 ...  | 11 ...  | 12 ...  |  +---------------------------------+
+---------+---------+---------+---------+
```

- **Save** list: the live saves, as on Outfits. A save gets " (!)" when its live version or any
  Vault version of it has a P1-P4. The live one is known at once; older versions are checked in
  the background (facts cache), and the "(!)" appears when found.
- **Version** list (active once a save is chosen): "Live (with your changes)", then the Vault's
  versions of that playthrough newest first (`history.versions`), each with its date and " (!)"
  when it has a problem.
- **Cards**, 4 across and 3 down: slot number, name (the game's generated name when the save has
  none: "Yookami's Winged Future"), kind and class, the picture (corvettes drawn from their part
  list, with the red "May be inaccurate"), and the card's problem line. An empty slot: "Empty".
- **Side panel**: each orphan with a small picture, part count, made date and its P4 hint.
  Hidden when there are none.
- The ship the player flies is marked (PrimaryShip).

## 4. Fixing (live version only, game closed)

| Gesture | Means | Held change |
|---|---|---|
| Drag an orphan onto an empty card | A new corvette in that slot | New ship record **[open]** + the part list relinked |
| Drag an orphan onto a corvette | Its design replaced | Part list relinked; the old design goes to the side panel (nothing lost) **[open]** |
| Drag an orphan onto another ship | Ship becomes a corvette | Confirm first; gated on **[open]** |
| **Use for slot...** button | The same three, from a dialog | Same |
| **Remove** | Delete an orphan design | Confirm first |

- Every fix is a held change, as everywhere: shown at once, written by **Apply All Changes**, and
  the Vault keeps what the slot held before writing (snapshot first).
- Drag is a shortcut; **Use for slot...** does the same with a dialog, so keyboard users and tests
  never need drag.
- A P4 hint offers **Put it back** on the card: one click relinks the design to the ship it was
  made for (the slot 14 fix: Hammer ← 85 parts, slot 1 ← 48 parts).
- Refused with a reason: the ship the player is in, and one with a workshop draft. The game has
  no corvette limit (12 slots, no cap).
- Older versions are read-only: their fix buttons are greyed; Copy works.

## 5. The clipboard (general)

One clip at a time, app-wide, in memory for the session. It holds whole
ships and corvettes from the start, as their share files do, and corvette designs alone (the
same as exporting the entire ship or corvette to memory instead of a file).

```python
@dataclass(frozen=True)
class Clip:
    kind: str          # "ship", "corvette", "corvette-design" now; later "multitool", "outfit",
                       # "companion", "frigate", "base", "items", ...
    payload: dict      # the same record its share file holds (share.py), so file and
                       # clipboard are one format
    label: str         # "The Hammer of the Deep's design (85 parts)"
    source: str        # "Hatchery Run, Vault version 2026-11-19 17:51" / "... live"
    picture: bytes | None
    made: float
```

- `app.clipboard` holds it; `copy(clip)` and `clear()` tell every page (`on_clipboard`).
- A page that takes clips declares `paste_kinds` and `paste(clip, target)`; the clipboard knows
  nothing of ships. Adding a kind later = a share-format record + one page's `paste`.
- **Paste** (button, right-click on a card, Ctrl+V) is greyed unless: a clip is held, the page
  takes its kind, the page shows a live version, and the game is closed. The button opens
  "Paste into which slot?"; right-click on a card pastes there.
- **Copy to another save...** and **Copy to the live slot** are Copy + Paste in one step (the
  dialog picks the save and slot), so they share the clipboard's code.
- The status bar shows the clip ("Clipboard: The Hammer of the Deep's design, from Hatchery Run
  2026-11-19") with a Clear button.
- Outfits' **Copy to another save...** moves onto the clipboard later, as the second kind.

## 6. Build order (test-first)

1. `shipslots.py`: problems P1-P4, slot cards' data, P4 matching (tests on built saves + a real
   save's slot 14, read-only).
2. Edits: relink a design, remove a design, new corvette in an empty slot (once the game's rules were known).
3. `clipboard.py` + `app.clipboard` + status bar.
4. The page: save and version lists with "(!)", cards, side panel, buttons, dialog, then drag.
5. Docs: using.md, the in-game checks (docs/in-game-checks.md).

## 7. Decided (2026-11-21)

1. Whole ships and corvettes go on the clipboard from the start, with designs alone.
2. The clipboard lives only while Savecraft runs.
3. "Put it back", in addition to drag.

## 8. Gestures, right-click and the clipboard label (2026-11-21)

Every gesture below is wanted; a hard one is parked (section 9), not dropped. Right-click offers
the same, and the status bar says what the clipboard holds: a regular ship, a full corvette, or
just a corvette's design.

| Gesture | Onto | Does | When |
|---|---|---|---|
| Drag a side-panel design | a corvette | Its design replaced; the old one goes to the side panel | Now |
| Drag a side-panel design | an empty slot | A new corvette with that design: needs a new corvette ship record (no ship comes with a design) | Later |
| Drag a ship | an empty slot | Moved there: its record, its design's link, its colours; PrimaryShip follows | Later |
| Drag a ship | another ship | The two swap places | Later |
| Ctrl+drag a ship | an empty slot | A copy there (the clipboard's paste) | Now |
| Alt+drag a corvette | another corvette | Only the design copied; that ship keeps its tech and cargo until the workshop | Now |

Right-click on a card (each greyed with its reason when it cannot be done):

- Copy (the whole ship; a corvette with its design and colours)
- Copy design only (a corvette)
- Paste the full ship / corvette here
- Paste design only (onto a corvette)
- Put it back (a P4 card)
- Move to slot...
- Remove design... (a corvette's, or a side-panel design)

The status bar says what the clipboard holds, by kind:

- "Clipboard: a regular ship: Golden Vector (S fighter), from Hatchery Run, live"
- "Clipboard: a full corvette: The Hammer of the Deep (85 parts, its ship, colours and inventories), from ..."
- "Clipboard: a corvette's design only: 85 parts, from The Hammer of the Deep, ..."

## 9. Wanted later (parked until they are easy)

- Drag a side-panel design onto an empty slot (a new corvette from a design alone).
- Move and swap ships between slots.
- Whatever the game's rules make hard is parked here, not dropped.
