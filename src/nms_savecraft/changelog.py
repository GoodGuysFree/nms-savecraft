"""The changelog inside the app (a changelog page below the credits, as NMS Save Vault has):
the Changelog page shows it, and What's new is its highlights. No Tk here.

``TEXT`` is CHANGELOG.md word for word from its first version heading to the end: the releases,
without Unreleased. At each release copy it again (RELEASING.md, step 4.8); tests/test_changelog.py
fails until the two match and the newest release is ``__version__``. It is code, not a data
file, so every kit carries it as it carries the rest of Savecraft."""
from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^## (\S+) - (\S+)\s*$")


@dataclass(frozen=True)
class Highlight:
    text: str                       # the bullet, one short line
    detail: tuple[str, ...] = ()    # the paragraphs under it


@dataclass(frozen=True)
class Release:
    version: str
    date: str
    highlights: tuple[Highlight, ...]


def releases(text: str | None = None) -> list[Release]:
    """Every release in ``text`` (``TEXT``), newest first. Under a bullet, indented lines run
    on into one paragraph, and an indented ``- `` starts the next."""
    found: list[tuple[str, str, list[list]]] = []
    for line in (TEXT if text is None else text).splitlines():
        heading = _HEADING.match(line)
        if heading:
            found.append((heading[1], heading[2], []))
        elif not found or not line.strip():
            continue
        elif line.startswith("- "):
            found[-1][2].append([line[2:].strip(), []])
        elif line[0].isspace() and found[-1][2]:
            words = line.strip()
            detail = found[-1][2][-1][1]
            if words.startswith("- ") or not detail:
                detail.append(words.removeprefix("- "))
            else:
                detail[-1] += " " + words
    return [Release(version, date, tuple(Highlight(t, tuple(d)) for t, d in items))
            for version, date, items in found]


def heading(release: Release) -> str:
    return f"Version {release.version} ({release.date})"


TEXT = """\
## 0.1.1 - 2026-12-12

- Corvette parts in Add item and Unlocks.
  - Add item on the Corvette Workshop Cache lists each part once, and only parts the game
    gives you. Before, many parts showed up to 16 times, once for every mirrored or corner
    version the game keeps under the same name.
  - Add item and the Unlocks page no longer offer or list the leftover corvette part ids
    the game has no name for, the ones that showed as a raw text id such as
    BLD_BIG_STR_AA_COR_NAME_L. One a save already has stays in it, and its inventory still
    shows it.
- Unlocks: truer status, and one Status choice.
  - A reward your account never unlocked no longer reads "Claimed in this save" (a
    Quicksilver item: "Owned in this save") when the save has it anyway. It now says
    "Not unlocked; listed as claimed in this save", or for a Quicksilver item "Not
    unlocked; owned in this save".
  - One Status choice replaces the two tick boxes: All, Not in this save, Free to claim,
    or Not unlocked for the account.
- Shortcuts with any keyboard layout.
  - On Windows, letter shortcuts like Ctrl+C, Ctrl+V and Ctrl+A now work when a non-Latin
    keyboard layout is active, in text boxes too.
- Expeditions on Multi-tools and Eggs/Companions.
  - A save on an expedition opens on the expedition there too, as on Ship slots. **Game**
    at the top switches to its main game and back, and every change goes into the game
    shown.
- Starship Archive fixes.
  - A ship slot the corvette workshop used earlier no longer blocks Archive ship or Restore
    to that slot; only a draft still in the workshop does.
  - Archive ship is greyed on the last ship the game can fly, and the ship you fly moves
    only to one it can.
- Problems: Go there in the expedition too.
  - A ship that is not authenticated, a gap in the Starship Archive, an egg, or a
    multi-tool's order or rack gap in the game you're not playing now (the expedition, or
    the main game while you're on one) has Go there, as in the game you play. It opens
    the page on that game.
- Before you own a freighter.
  - Savecraft no longer lists the freighter's inventories, or the frigate every new game
    and expedition starts with. Both stay in the save as the game made them.
  - It no longer offers to copy a frigate into a game that has no freighter.

## 0.1.0 - 2026-12-11

- The first public release, for No Man's Sky 7.16.
  - Steam, GOG and Xbox / Game Pass saves on Windows; Steam saves on Linux (Proton).
  - A macOS kit (Apple silicon). macOS: waiting for confirmation - if you use it,
    please report.
  - Every save is kept in the vault before it changes, and almost every change has an Undo.
  - When a newer version is out, What's new on its bar shows what changed.
- Move things between saves.
  - Ships, corvettes, multi-tools, companions, eggs, frigates, pilots, bases, outfits, songs
    and inventory stacks: copy them to another save; many also move, or go to a file and
    back.
  - Storage in the vault keeps assets aside, without another save.
- Edit your ships, freighter, frigates and companions.
  - Edit ship: name, class, type, seed, colours, paint, base stats and slots. A Fabricator
    ship's parts, and a starship turned into a living or Sentinel ship and back.
  - A type change puts the technology the new type can't use into the general
    inventory as packages, where there is room.
  - A ship changed to a type the game makes only in S class becomes S class.
  - Edit ship offers only the colours the ship's model uses.
  - Create ship... makes a new ship of any type in an empty slot.
- Inventories, unlocks and travel.
  - Every inventory on one page per asset; open, fill and supercharge slots.
  - Supercharge all the technology slots of a ship, multi-tool, the exosuit or the freighter
    at once, or lay them out as the game does.
  - Drag a technology package onto an empty technology slot to install it.
  - Unlock rewards, recipes, parts and words; go to a planet's coordinates or a glyphs
    link.
- Find problems in your saves.
  - The Problems page lists problems Savecraft finds in your saves, with a fix where it
    has one.
  - History compares any two versions of a save.
"""
