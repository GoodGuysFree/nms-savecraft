"""The changelog inside the app (a changelog page below the credits, as NMS Save Vault has):
the Changelog page shows it, and What's new is its highlights. No Tk here.

``TEXT`` is CHANGELOG.md word for word from its first version heading to the end: the releases.
At each release tools/release.py prep writes it again (RELEASING.md, step 5); tests/test_changelog.py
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
## 0.1.9 - 2026-12-31

- How To: short videos for each thing Savecraft does.
  - A new How To page lists every How-To question, each with Watch, which opens the How-To video at that answer in your web browser. Search filters as you type, Page keeps one page's questions, and Clear Filter puts both back.
  - Every page that has videos has How To... at the top, which opens How To at that page's questions. The search box at the top offers the videos too, and the Problems page has Watch how for the kinds a video shows, as does the welcome window for a first edit and for finding things.
- Problems suggests what you may want to change.
  - The Problems page has a new kind of row, the suggestion (+): something that works but you may want to change, with Fix it, and not counted as a problem. The Show filter lists problems, suggestions or warnings, or problems and suggestions together.
  - Suggested: Allow PVP with and Can add or delete base parts set to Anyone (as a new save starts) can be set to No one; a corvette workshop's unfinished draft can be cleared; duplicate base parts can be removed. Savecraft setting the multiplayer settings is not tried in the game yet.
  - A gap in the multi-tool rack storage is now a problem with Fix it: the game would take out or destroy the wrong multi-tool after it. Close the gap moves the stored multi-tools down in their order, as the game itself does when one is taken out (not tried in the game yet).
- Corvettes: remove station parts, copy the part list.
  - Ship slots: right-click a corvette for Remove foreign parts... when its design holds space-station exterior parts (STA_ parts, such as the entrance rings of the "sphere" griefing), which the game builds only on a station's outside and won't delete in the ship. Every other part stays. It asks first, and it has not been tried in the game yet. The Problems page lists such a corvette, with Fix it.
  - Right-click a corvette for Copy part list: the parts its design holds, by name and count, go on the clipboard as text, to paste anywhere.
- Greyed buttons in dialogs, and a drop-down list fix.
  - In the freighter, frigate, companion and pilot editors and in Currencies..., Change is greyed until something differs from the save, and turns on as soon as a value does; a value that is not a number keeps it on, to say why. In windows where several entries are picked at once, the button is greyed while nothing is picked or the entries picked cannot go, with the reason under the list.
  - On a Mac, opening a drop-down list, such as the Save list at the top of Inventories, raised an error in the background that stopped Savecraft from checking, every moment after that, that the window is let go once its work ends. The window now reads which window holds the mouse as text, and its check goes on even after one turn of it fails.
- The search box finds what you type as a task.
  - The search box at the top now finds a control from a task as you would say it: "add units", "get more nanites" or "open slots ship" find Currencies... and Open all slots, where before only the bare word ("units") did.
- Terrain: each planet's share of the edits.
  - The Terrain page's By planet list shows each planet's share of the save's terrain edits, and names a planet that holds a quarter of them or more.
- A supercharged slot can be unsupercharged.
  - On Inventories, right-click a supercharged slot of a technology inventory for Unsupercharge this slot (or pick several and unsupercharge them in one change). The technology in it stays; it only loses the slot's bonus.

## 0.1.8 - 2026-12-29

- Credits: a Contributors section.
  - The Credits page now thanks the people who contributed tests, fixes and tools to Savecraft.
- An expedition part is shown, and its currencies change.
  - On the Saves page, Currencies now shows an expedition part's own Units, Nanites and Quicksilver beside the main game's when the save keeps one, and changes either or both as one change. Collect all Quicksilver still works on the main game's.
  - The Saves page marks a save that keeps an expedition part beside its main game with "+ Expedition" after its name; point at it for what that means.
- On a Mac, changes no longer wait for minutes.
  - On a Mac a change made in a few seconds could keep the window waiting for minutes (up to five, with the hourglass), and Apply over a minute, on a big Inventories page: the window's wait now looks at its work again at least every 50 ms, however busy drawing keeps it.
  - Savecraft looks whether No Man's Sky is running without holding up the window (on a Mac each look held it for a fifth of a second, every 4 seconds), every 4 seconds while Savecraft is in front, every 20 seconds while it is behind another window or minimized, and at once when it comes back to the front or a change starts.
  - On a Mac the look itself no longer starts a program: it reads the list of running programs directly (with NMS Save Vault core 0.7.5).
- macOS: Savecraft can update itself.
  - On an Apple silicon Mac, Install update now downloads the new version and puts it in Savecraft's folder, as on Windows and Linux, from 0.1.8 to the next version on. This has not been tried on a Mac yet: if the update cannot be put in place, the old version is put back.
- Dragging a multi-tool shows it moving.
  - On Multi-tools, a multi-tool dragged to the rack storage or to an empty slot carries its picture under the mouse (its name while its picture is still being drawn), as ships do on Ship slots.
- Install update no longer runs a script on Windows.
  - Windows: the downloaded version's own launcher (Python's signed pythonw.exe, checked before it runs) now puts it in place, instead of a .cmd script. An antivirus that guards folders such as Documents asked before an unknown script changed Savecraft's files there; it is expected to ask less now, but that is not yet tried with such an antivirus. It takes effect from the update after 0.1.8: 0.1.7 still installs 0.1.8 with its script.
- A box shows what Savecraft is doing, on every page.
  - While Savecraft makes or writes a change, or reads the saves, the window takes no click or key until it ends (on a Mac clicks could get through before), and once that has taken more than a second and a half a box in the middle of the window says what Savecraft is doing, with a moving bar. It replaces the small bar at the bottom left.
  - Over a greyed button, check box or menu button the pointer is the "not allowed" sign (a circle with a line across it); everywhere else it stays the usual arrow.

## 0.1.7 - 2026-12-27

- Quick clicks no longer break an asset's card.
  - Opening an inventory from a Ship slots card, or switching saves or inventories quickly, could rebuild the asset card on the Inventories page while it was still being drawn and show an error ("bad window path name"). A card asked for meanwhile now waits for the first to finish.
- The window no longer sticks while a change is written.
  - A key, the mouse wheel, a menu or a message that came while a change was being written could run in the middle of it, and the window could then stay on "A change is being written; try again when it is done." with nothing being written. Now keys and menus do nothing until the change ends, and such messages are shown after it.
  - Changing the save on a page while a change is written now shows that save once the change ends.
  - The ship, freighter, frigate, companion and pilot editors no longer make a change from out-of-date details when Savecraft read your saves again while the editor was open. They say so instead, and nothing is changed.
- Changes are made faster, and logged.
  - Repairing or damaging a slot, setting an amount, and moving or putting in stacks now make again only what such a change can change of what the window shows of the save (its stacks, its assets' states, and the egg check when an egg's item is in it), not all of it: about a quarter less time per change on a save with many bases and inventories.
  - timings.log now says when a change starts, when one is refused because another is being made, how long each of its steps took, how long the window waited for it and how many of the window's handlers ran meanwhile.
  - Every change is shown sooner on a big save: the save is no longer read a second time after a change is made, only the part the change touched (with NMS Save Vault core 0.7.4.2).
- Terrain: find the digs your bases keep, and go there.
  - The Terrain page lists the holes and mounds made with the Terrain Manipulator that your bases keep for good away from their buildings, and those a deleted base left: which base, how far and which way from it, and the latitude and longitude the game shows.
  - Go there takes you to one, to fill it back in with the Terrain Manipulator's Restore mode. Going to a dig a base keeps was tried in the game (you land about 2 u from it); going to ground a deleted base left is not yet tried.
  - Each dig says whether restoring all of it frees its base area (tried in the game), and a line under the list counts the base areas restoring them all would free. Restore a deep hole from the bottom up: restoring only its top leaves the rest dug underneath.
  - The Terrain page's texts now say only what is known: the 23,000-edit limit is expected, not yet tried in the game; base areas left by deleted bases can hold the ground under former floors too, not only Terrain Manipulator holes.

## 0.1.6 - 2026-12-26

- A (?) marks everything that explains itself.
  - Every label, button and column with a tooltip now shows a small (?) after its name: point
    at it to read what it means.
  - A page new in an update shows its tip once, even when page tips are turned off. Settings
    has a Show page tips switch to turn them back on.
- A new Optimize page: what fills a save, and what can go.
  - A bar shows a save's size split into what fills it: your bases, other players' bases the game keeps, missions, planet stats, terrain edits, an ended expedition part, discoveries. Point at a block for its name and size.
  - Base parts against the game's limit of 21,000, with the claimed space stations and their parts. In the game, Manage Station > Delete Base frees all of a station's parts and the station stays claimed for your alliance.
  - Remove duplicates takes away parts that sit exactly on another copy of the same part; the first copy of each stays.
  - Remove expedition part... removes the expedition part the game keeps after an expedition started from the main game has ended, once its end rewards are collected. It lists what the part holds and asks whether you have copied what you wanted to the main game first.
- A Terrain page: free room for terrain edits.
  - New Terrain page: how full a save's store of ground changes is (base areas, edits in base areas,
    terrain edits, terrain areas), for the main game and an expedition part, and whether new
    base parts still flatten the ground (the game stops at 128 base areas).
  - Tick what to free: repeated terrain edits, base areas left by deleted bases, merged base
    areas, digs far from your bases, repacked terrain areas, digs near your bases kept for
    good. The effect is counted before anything is written; all ticked rows wait in Changes
    as one change.
  - Other players' bases a save keeps can be removed together with the terrain copied from
    them; the game downloads both again, clean, on your next visit online.
  - A planet shows the name you gave it in any of your saves, also when this save has none.
  - Changes ticked but not yet turned into a change with Optimize make the page's name bold
    in the page list, and closing Savecraft asks first.
- Install update shows each step after the download.
  - After the download, the wait window no longer sits on "now checking". It says what is
    happening: checking the download, finding the files that did not change, putting the new
    version together (counted file by file), and checking its signature.

## 0.1.5 - 2026-12-25

- Unlocks: an expedition's milestone items can be learned.
  - On a save playing an expedition, the Unlocks page now lists what the expedition's
    milestones ask you to learn, in red, instead of hiding it. Learn all leaves those out;
    learning one you select shows a red warning that it can wreck the expedition, and goes
    ahead only after you tick "I understand it may destroy the expedition context".
- Commands on many things at once are faster.
  - Copying, moving, parking, pasting or deleting several assets, and learning from or
    copying into several saves, now check each save once before they start and refresh the
    window once when they end, instead of after every single change.
  - The Assets list, the Problems page, the egg check and edits of several slots each read
    what they need from a save once, not once per row or slot.
- macOS: no more freezes, and no look into other apps.
  - Savecraft no longer looks through other apps' folders on a Mac for an App Store copy of
    the game. That look made macOS warn that python3.12 tried to reach other apps' data, and
    froze the window for about a second every few seconds. The save folders are also looked
    up once a minute instead of every 4 seconds, on every system.
  - A tester has installed and run the macOS kit on an Apple-silicon Mac, so its readme no
    longer asks for a first report. Savecraft bundles NMS Save Vault core 0.7.4.1.
- Fix a mission says what a step does to other missions.
  - A mission's steps now show which missions the log names that each step starts, finishes,
    cancels or lets go on, from the game's data.
  - Moving a mission on past such a step says what is lost: a mission that will not start, or
    will not be finished. Moving it back, or Restart it, warns first when a finished mission
    would start again from its beginning, as the game does when that step runs again.
- A game update no longer locks every mission.
  - When an update renumbers missions, Fix a mission now refuses only the missions whose steps
    the update changed, in a save not yet saved in the new game; every other mission can still
    be fixed. A save from a game newer than Savecraft's own data still waits for a newer
    Savecraft, and says so.
- A backup progress bar, and fixes from a tester's report.
  - Back up my saves on the welcome now shows a progress bar, files done of all, and nothing
    else can be started until the backup is made.
  - A save's game version is worded the same on the Saves page and in the lists to pick a
    save from (an old save read "before 7.03" on one and "before 7.00" on the other).
  - A damaged or hand-made save or file can no longer stop Savecraft: odd digits in an item's
    id, values nested far too deep, and a corvette of absurdly many or far-flung parts.
  - The release page opened from the update bar is always Savecraft's own. On Linux and
    macOS, Savecraft's own folder and stored files are readable by you only.
  - A picture Savecraft draws itself (corvettes, companions, frigates, pilots) now says why
    it "may be inaccurate" when you point at it. The Credits page thanks Mac tester CamC27.
- The Windows updater checks the whole download.
  - When Savecraft downloads a whole new version on Windows, it now checks the file against
    the SHA-256 GitHub publishes for it before installing, as on Linux; a download that does
    not match is not installed.

## 0.1.4 - 2026-12-23

- Fix a mission shows missions as the game's log does.
  - Missions are named as the log names them: title, subtitle and the current objective,
    with a settlement's name filled in. No more stage numbers.
  - Missions whose title the game picks from several (mission-board missions) are listed
    now, with the title the game shows.
  - Select a mission to see its steps: done, where it is now, and still to do, with what
    each gives. Select a step and press Move mission here to go back or on to it. Show all
    steps lists every stage.
  - The game's own repairs are offered only where the save is missing what one gives, and
    are named by what they give. Repairs for an expedition no longer show in a main game.
- macOS: Savecraft says why it does not start.
  - When macOS opens the app from a temporary copy, or the app was moved out of its folder,
    Savecraft asks for its folder and offers to clear the download mark on it.
  - On an Intel Mac it says the kit is for Apple silicon. If Savecraft stops with an error,
    a window says so, and ~/Library/Logs/NMS Savecraft/launch.log says what happened.
- Pastes and copies leave out what cannot go.
  - Pasting or dragging several technologies now also leaves out one the target has installed
    already, or a second of the same kind, and pastes the rest. The status line names each
    one left out, and why.
  - Copying several stacks leaves out a damaged slot or an egg's item instead of refusing the
    whole copy.

## 0.1.3 - 2026-12-20

- The clipboard line shows if a paste fits.
  - The line saying what the clipboard holds turns red when what is selected (a ship slot, a
    cell of an inventory, the save of the rows selected on the Assets page) cannot take it;
    point at it to see why. It turns green when nothing seen so far stops the paste (the
    paste itself still checks the save before it changes anything). With nothing selected to
    paste into, it looks as before.
- Base parts counted as game version 7.16 counts them.
  - From 7.16 on, the corvette workshop's hidden build grid no longer counts toward the
    21,000 base parts limit, so a save with a workshop draft shows fewer parts. This has not
    been tried in the game yet. Saves from older game versions are counted as before.
- Get expedition things back into the main game.
  - In History, Get it back into the save now asks, for something from an expedition, whether
    it goes into the main game or the expedition the save is on now. Before, it was refused
    when the save had no expedition, and otherwise went into the new one.
- Copy and paste multi-tools.
  - On the Multi-tools page, Copy to clipboard (Ctrl+C) copies a carried or a stored
    multi-tool, and Paste... (Ctrl+V) puts it into an empty slot of the save shown, this save
    or another. It is checked and fitted to the save's game version as Import from a file does,
    and waits as a change to apply. The clipboard line shows green or red for the slot selected.
  - With the rack selected (a stored multi-tool or its empty place), Paste... puts the
    copied multi-tool into the rack's first free place, as Store in the rack puts one there,
    with the same checks; the clipboard line says when the rack is full.
- Paste a title and banner, or assets, into several saves.
  - On the Saves page, Copy title and banner copies the selected save's title and
    banner (icon and colours). Select one or more saves (Ctrl+click, Shift+click) and press
    Ctrl+V, or use Copy title and banner to other saves... to pick them in a list.
  - Each save is its own change, undone on its own. A save that cannot take them is left out
    and named. They go into the part of each save the game loads; nothing is unlocked for the
    account. How the banner looks in the game is not yet tried there.
  - Assets copied on the Assets page (Ctrl+C) go into several saves the same way: select the
    saves on the Saves page and press Ctrl+V. Each goes into the part of each save the game
    loads, one change an asset; a save without room for them is left out and named.
- Pictures in Storage; Edit ship greys an unused Change.
  - On the Storage page, select something you parked to see its picture, as on the Assets page.
    An egg or a stack shows its icon. A base has no picture.
  - In Edit ship, Change turns on as soon as anything differs from the ship as it is, and off
    again when you put it back.
- Technology: drag several, and unselect slots.
  - Several selected technologies can be dragged together between a ship's technology and its
    cargo, in one change.
  - Technology the game does not pack no longer stops a paste or a drag of several: it is left
    out and named, and the rest goes.
  - Several stacks you selected stay selected when you go to another inventory and come back.
    Ctrl+click unselects one; a click on a selected slot keeps the selection.
  - The class badges of a ship's technology no longer disappear when you click its cargo.
  - On a short page, a click on the other inventory selects the slot you clicked.

## 0.1.2 - 2026-12-17

- Smaller updates, and Install update on Linux too.
  - Install update downloads only the files that changed when it can, often a few megabytes
    instead of about 160. Each file is checked, and the whole version is downloaded when the
    changed files are not enough. Updating to this version is still the whole download: the
    small ones start with the next.
  - On Linux, Savecraft can now install a new version itself, as on Windows. Download this
    version by hand; Install update works from here on, if Savecraft's folder is yours to change. On
    macOS, updates are still downloaded by hand.
- Archived ships reached from the keyboard.
  - On Ship slots, Tab reaches the Starship Archive's ships as it does the stored
    multi-tools: the arrows go to the ship beside, Space or Enter chooses one, and Shift+F10
    or the Menu key shows its menu.
- The main game or expedition shown is kept.
  - Inventories, Ship slots, Multi-tools and Eggs/Companions show each save's main game or
    expedition as it was last shown there, also after Savecraft is closed and opened again;
    until one is picked, the one the save is playing.
  - Inventories shows a save that has only an expedition (a new game started on one) as that
    expedition, as the other pages do, instead of an empty main game.
  - The lists to pick a save to copy, move, paste, import or fetch back into list such a save
    as its expedition only, no longer also as a main game it does not have; and what is in it
    no longer offers Copy to the main game.
- An optional installer for Windows, with shortcuts.
  - The Windows kit has install.bat: it copies Savecraft to %LOCALAPPDATA%\\Programs\\NMSSavecraft
    and offers a Desktop and a Start Menu shortcut. uninstall.bat removes the program and those
    shortcuts. Neither touches your saves, the vault or Savecraft's settings. Running
    NMSSavecraft.exe straight from the extracted folder works as before.
- One selection at a time on Ship slots and Multi-tools.
  - Choosing a ship in the Starship Archive, or a stored multi-tool, clears the slot chosen,
    and the reverse, so buttons, menus and keys act on what is chosen. Restore puts a ship
    into the first empty slot; drag it onto a slot to pick another.
- Clearer words, and windows that fit a low screen.
  - Ship slots says what a corvette workshop draft is, and what Clear draft... does with it.
  - Edit frigate says that a frigate's class comes from its traits.
  - Edit frigate, Traits, Add item and Keyboard shortcuts fit a 1080p screen at 150% scaling: what
    has no room scrolls, and their buttons stay in view.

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
