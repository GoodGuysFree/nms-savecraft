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
