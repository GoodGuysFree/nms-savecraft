"""Find where to do something ("Search box to find where to do things
('units' offers Change save-file units)"; 2026-12-05: "almost every control needs to 'publish'
its name, some synonyms, and a super-short one-liner description of what it does, plus where it
is, which control (UI element), and the UI elements need to have a way to 'flash', so the user
can search, switch directly, and see where it is").

Every control a user acts with is published here, once, as a :class:`Spot`: its words, other
words for it, one line on what it does, the page it is on and how to find it there. The window's
search box offers the spots its words match as it is typed; choosing one shows its page and
flashes the control. An action that is on a right-click menu flashes what to right-click, and
the status bar says what to choose there. A control built on a page is found by its own words
(or a page attribute, ``@name``), so the spot follows a renamed control's test, never a copy.
"""
from __future__ import annotations

import functools
import re
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk


@dataclass(frozen=True)
class Spot:
    name: str                   # as the control says it
    what: str                   # one short line: what it does
    page: str                   # the page it is on (the page list's key); "" for the window
    words: tuple = ()           # other words for it ("units" for Currencies...)
    find: str = ""              # the control's words on the page (default: ``name``; words
                                # it changes to after "|"), or "@attribute" of the page,
                                # "^attribute" of the window, "#nav" the page's own entry
    menu: str = ""              # on a right-click menu: what to right-click ("a ship")
    note: str = ""              # how to reach it, said in the status bar ("in the window
                                # Currencies... opens")
    act: str = ""               # a method of its page called first: it shows what the spot
                                # is about (the general inventory)
    video: str = ""             # a How-To video's question (its id): the How To page opens
                                # with it selected (GGF 2026-12-31)

    @property
    def where(self) -> str:
        page = PAGE_NAMES.get(self.page, self.page)
        return f"{page}, right-click {self.menu}" if self.menu else page


#: The page list's names, as the side bar shows them.
PAGE_NAMES = {"assets": "Assets", "items": "Find items", "inventories": "Inventories",
              "storage": "Storage", "outfits": "Outfits", "shipslots": "Ship slots",
              "multitools": "Multi-tools", "companions": "Eggs/Companions",
              "rewards": "Unlocks", "terrain": "Terrain", "optimize": "Optimize",
              "saves": "Saves", "history": "History",
              "problems": "Problems", "changes": "Changes", "settings": "Settings", "credits": "Credits",
              "changelog": "Changelog", "howto": "How To", "": "The window"}

S = Spot
#: Every control published, page by page.
SPOTS: tuple[Spot, ...] = (
    # the window
    S("Apply All Changes", "write every change waiting into the saves", "",
      ("save", "write", "commit", "apply"), "^apply_top"),
    S("Back", "go back to where you were", "", ("previous", "return"), "^back_btn"),
    S("Forward", "go forward again after Back", "", ("next",), "^fwd_btn"),
    # the "?" in each page's title row
    S("How to use this page", "show again what the page is for and what you do there", "",
      ("help", "page tips", "tips", "hints", "explain", "instructions", "guide", "tutorial"),
      "^help_btn"),
    # "a button that opens a dialog showing all keyboard shortcuts"
    S("Keyboard shortcuts", "list every key the app knows, and what it does", "",
      ("keys", "hotkeys", "shortcuts", "keyboard", "accelerators", "key list"), "^keys_btn"),
    # Saves
    S("Currencies...", "change a save's Units, Nanites and Quicksilver", "saves",
      ("units", "nanites", "quicksilver", "money", "currency", "credits", "save-file units")),
    S("Collect all Quicksilver", "move every other save's Quicksilver into one save", "saves",
      ("quicksilver", "qs", "gather"), "Currencies...",
      note="it is in the window Currencies... opens"),
    S("Rename save...", "give a save another name", "saves", ("name", "title of save")),
    S("Duplicate as a new playthrough...", "copy a save into an empty slot as a save of its own",
      "saves", ("copy save", "clone", "backup a save", "duplicate")),
    S("Fix a mission...", "put a stuck mission back on its track", "saves",
      ("quest", "mission", "stuck", "repair mission")),
    S("Get unstuck...", "move the player out of a place they are stuck in", "saves",
      ("stuck", "trapped", "rescue", "teleport home")),
    # a tester's note on 0.0.3: "Couldn't find 'Choose a system'" (it is Get unstuck's)
    S("Choose a system", "wake up in any system: its galaxy and portal glyphs or coordinates",
      "saves", ("another system", "system", "glyphs", "portal", "coordinates", "galaxy",
                "travel", "teleport", "go to a system"), "Get unstuck...",
      note="in the window Get unstuck... opens, choose Another system..."),
    S("Learn from another save...", "teach a save what another save knows", "saves",
      ("knowledge", "recipes", "words", "blueprints", "learn", "unlock")),
    S("Copy a settlement or song...", "copy a settlement or a ByteBeat song to another save",
      "saves", ("settlement", "song", "bytebeat", "music")),
    S("Title...", "choose a save's title, and get its items", "saves", ("title", "rank")),
    S("Go to a planet...", "travel to a latitude and longitude on any planet", "saves",
      ("travel", "teleport", "coordinates", "glyphs", "portal", "latitude", "longitude")),
    S("Raw view...", "look at the save as it is written, every field", "saves",
      ("json", "fields", "raw", "debug")),
    S("Unlock a pilot slot", "open one more squadron pilot slot", "saves",
      ("squadron", "pilot", "wingman")),
    #  (untested in game)
    S("Unlock purple systems", "let a save reach purple stars; says if its ship lacks the drive",
      "saves", ("purple", "purple systems", "purple stars", "galaxy map", "atlantid drive",
                "hyperdrive", "warp", "unlock")),
    # Changes
    S("Undo", "take back the newest change not applied yet", "changes",
      ("revert", "undo", "ctrl+z")),
    S("Undo the selected one", "take back an applied change selected in the list", "changes",
      ("revert", "undo")),
    S("Discard all pending changes", "drop every change that waits", "changes",
      ("cancel", "drop", "forget changes")),
    S("Compare with before...", "see what a change applied changed in its save", "changes",
      ("diff", "difference", "compare", "before")),
    # History
    S("Get it back into the save now", "put an older version of a save back", "history",
      ("restore", "backup", "roll back", "older version")),
    S("Thin the vault...", "delete older backups the vault no longer needs", "history",
      ("disk space", "clean", "thin", "vault size")),
    # a tester: Ctrl+click of a second version is not intuitive
    S("Compare to...", "compare a version with the next one you click", "history",
      ("compare", "diff", "difference", "two versions", "what changed", "ctrl+click"), "@tree",
      "a version"),
    S("Compare with the one selected", "compare the version right-clicked with the one selected",
      "history", ("compare", "diff", "difference", "two versions", "what changed"), "@tree",
      "a version, with another selected"),
    # Settings
    S("Make full backup now", "back every save up into the vault", "settings",
      ("backup", "back up", "vault", "safety")),
    # the welcome's zip, in Settings too
    S("Back up my saves...", "zip every save folder to a place you pick, outside the vault",
      "settings", ("zip", "backup", "back up", "copy of my saves", "safety", "export saves")),
    S("Choose vault folder...", "pick the folder the vault is in", "settings",
      ("vault", "folder", "backup folder")),
    S("Back up the asset storage with full backups", "take what is parked along in full backups",
      "settings", ("storage backup", "parked", "backup storage")),
    S("Check now", "see whether a newer Savecraft is out", "settings",
      ("update", "new version", "upgrade")),
    S("Open the folder", "open the folder that holds errors.log for a bug report", "settings",
      ("errors", "log", "bug report", "crash")),
    # Assets
    S("Import from a file...", "put a ship, a multi-tool, a base and more in from a file",
      "assets", ("import", "load file", "open file", "share")),
    S("Copy to another save...", "copy what is selected into another save", "assets",
      ("copy", "duplicate", "transfer"), "@tree", "an asset"),
    S("Move to another save...", "move what is selected into another save", "assets",
      ("move", "transfer"), "@tree", "an asset"),
    S("Export to a file...", "save an asset to a file to share or keep", "assets",
      ("export", "share", "save to file"), "@tree", "an asset"),
    S("Rename...", "give an asset another name", "assets", ("name",), "@tree", "an asset"),
    S("Show every copy", "list every save that holds the asset", "assets",
      ("where", "copies", "find"), "@tree", "an asset"),
    S("Go there", "load the save standing at a base, a saved location or a settlement",
      "assets", ("travel", "teleport", "go to base"), "@tree", "a base or a saved location"),
    S("Copy location", "copy a place's glyphs.had.sh link", "assets",
      ("glyphs", "coordinates", "link", "address"), "@tree", "a base or a saved location"),
    # on every list's menu (copy pieces I want to refer to)
    S("Copy text", "copy the rows selected in any list as text (Ctrl+Shift+C)", "assets",
      ("copy rows", "copy list", "copy table", "text", "tab", "spreadsheet", "ctrl+shift+c"),
      "@tree", "a row of any list"),
    # storage kept in the vault
    S("Park in storage", "take an asset out of its save and keep it in the vault", "assets",
      ("store", "park", "keep aside", "vault storage", "make room", "park base",
       "remove base"), "@tree", "an asset"),       # a planet or space base too
    S("Park the N selected in storage", "keep the assets selected in the vault, out of their "
      "saves", "assets", ("store", "park", "several", "multiple"), "@tree",
      "one of several assets selected (Ctrl+click)"),
    # several selected at once
    S("Copy the N selected to clipboard", "put the assets selected on the clipboard (Ctrl+C)",
      "assets", ("ctrl+c", "clipboard", "copy several", "several", "multiple"), "@tree",
      "one of several assets selected (Ctrl+click)"),
    S("Paste (Ctrl+V)", "paste the assets copied into the save of the row selected", "assets",
      ("ctrl+v", "paste", "clipboard", "paste assets"), "@tree",
      note="select a row of the save to paste into, then press Ctrl+V"),
    S("Delete the N selected...", "delete the ships selected, after one question", "assets",
      ("delete several", "remove ships", "several", "multiple"), "@tree",
      "one of several ships selected (Ctrl+click)"),
    S("Set the class of the N selected...", "give the ships or multi-tools selected one class",
      "assets", ("class several", "upgrade", "several", "multiple"), "@tree",
      "one of several ships or multi-tools selected (Ctrl+click)"),
    S("Copy the N selected to the expedition", "copy those selected into their save's other "
      "game", "assets", ("main game", "expedition", "other game", "several"), "@tree",
      "one of several assets selected (Ctrl+click)"),
    S("Copy the locations of the N selected", "put their glyphs.had.sh links on the clipboard",
      "assets", ("glyphs", "links", "coordinates", "several"), "@tree",
      "one of several places selected (Ctrl+click)"),
    S("Take the N selected off the teleporter's list", "take saved locations off the list",
      "assets", ("teleporter", "forget", "remove locations", "several"), "@tree",
      "one of several saved locations selected (Ctrl+click)"),
    S("Remove the N selected...", "remove save beacons, save points or Geobays, one question",
      "assets", ("remove beacons", "save points", "geobays", "several"), "@tree",
      "one of several save beacons selected (Ctrl+click)"),
    S("Copy the N selected into the save that loads", "bring rows of a slot's other save over",
      "assets", ("other save", "save that loads", "several"), "@tree",
      "one of several rows of a slot's other save selected (Ctrl+click)"),
    S("Edit ship...", "change a ship's name, class, seed, colours and base stats", "assets",
      ("ship editor", "rename", "name", "class", "upgrade", "seed", "colours", "colors",
       "paint", "stats", "old colours", "legacy colours"), "@tree", "a ship"),
    S("Edit companion...", "change a companion's name and Xeno Arena classes", "assets",
      ("companion editor", "pet", "xeno arena", "battle", "class", "rename", "name"), "@tree",
      "a companion"),
    S("Edit freighter...", "change the freighter's name, class and stats (or double-click it)",
      "assets", ("freighter editor", "rename", "name", "class", "upgrade", "hyperdrive",
                 "fleet", "stats"), "@tree", "the freighter"),
    # a tester's request, the first step of a frigate editor (untested in game)
    S("Edit frigate...", "change a frigate's name, crew, traits and stats; repair it",
      "assets", ("frigate editor", "frigate", "fleet", "traits", "stats", "race", "crew",
                 "captain", "repair", "rename frigate", "double-click"), "@tree", "a frigate"),
    S("Group by", "group the list by a column", "assets", ("group", "sort")),
    S("Collapse all", "close every group of the list", "assets", ("fold", "close groups"),
      "Collapse all|Expand all"),
    # Find items
    S("Item", "the box to type an item's name in", "items",
      ("find", "search box", "where is", "item name"), "@search_box"),
    # "Add a 'Search' button, but also accept 'Enter'"
    S("Search", "find the item typed in the box, in every save (Enter does too)", "items",
      ("find", "search items", "look for", "where is"), "@search_btn"),
    S("Clear search", "empty the search box", "items", ("clear", "reset")),
    # Inventories
    # players call the exosuit's general inventory cargo
    S("General inventory", "show the exosuit's general inventory (cargo)", "inventories",
      ("cargo", "backpack", "exosuit inventory", "main inventory"), "@containers",
      act="show_general"),
    S("Add item...", "add a substance, a product or a technology", "inventories",
      ("add", "spawn", "give item", "cheat")),
    S("Repair all", "repair every damaged slot and technology", "inventories",
      ("fix", "repair", "damaged")),
    S("Fill all", "fill every stack to its limit", "inventories", ("max", "full", "fill")),
    S("Sort...", "sort the stacks of the inventory", "inventories", ("order", "arrange")),
    S("Open all slots", "open every slot the inventory picked can have", "inventories",
      ("slots", "unlock slots", "expand", "bigger", "ship", "multi-tool", "exosuit",
       "freighter", "exocraft", "inventory"), "@open_btn"),
    S("Split", "split a stack in two", "inventories", ("divide", "split stack")),
    S("Rename container...", "give a storage container a name", "inventories",
      ("container", "chest", "storage name"), "@containers", "a storage container"),
    S("Copy container names...", "give containers the names they have in another save",
      "inventories", ("container", "chest", "storage name", "copy names"), "@containers",
      "a storage container"),
    # "park STACKS from Inventories again"
    S("Park in storage", "keep a stack aside in the vault, out of its save", "inventories",
      ("store", "park", "keep aside", "vault storage", "make room", "stack"), "@canvas",
      "a stack"),
    S("Supercharge this slot", "make a slot supercharged", "inventories",
      ("supercharged", "boost"), "@canvas", "a slot"),
    S("Unsupercharge this slot", "take the supercharge off a slot", "inventories",
      ("supercharged", "unsupercharge", "remove supercharge", "un-supercharge"), "@canvas",
      "a supercharged slot"),
    S("Supercharge all slots", "make every open slot of a technology inventory supercharged",
      "inventories", ("supercharged", "supercharge", "boost", "all slots", "technology"),
      "@charge_btn"),
    S("Revert supercharged", "lay out a technology inventory's supercharged slots as the "
      "game gives them", "inventories", ("supercharged", "supercharge", "default", "reset",
                                         "undo supercharge", "technology"), "@revert_btn"),
    S("Damage the slot", "damage a slot as the game does", "inventories",
      ("damage", "break"), "@canvas", "a slot"),
    S("Recharge", "fill a technology's charge", "inventories", ("charge", "fuel"),
      "@canvas", "a technology"),
    # Storage ("very similar to the Assets page")
    S("Fetch back...", "put something parked back into a save you choose", "storage",
      ("unpark", "take back", "storage", "restore"), "@tree", "something parked"),
    S("Notes...", "write notes kept with something parked", "storage",
      ("notes", "comment", "describe", "remark"), "@tree", "something parked"),
    S("Export to a file...", "save something parked to a file to share or keep", "storage",
      ("export", "share", "save to file"), "@tree", "something parked"),
    S("Delete from storage...", "delete something parked, for good", "storage",
      ("delete", "remove", "discard", "throw away"), "@tree", "something parked"),
    S("Filter", "list only what is parked that matches the words typed", "storage",
      ("search parked", "find parked", "filter storage"), "@filter_box"),
    S("Group by", "group what is parked by kind, save, platform or game version", "storage",
      ("group", "sort"), "@group_box"),
    S("Put back into storage", "keep in storage what an undo or a restore left in no save",
      "storage", ("recover", "lost", "left out", "missing parked"), "@tree",
      "something left out of storage"),
    S("Put back an older storage...", "put back the storage as a full backup kept it", "storage",
      ("restore storage", "undo storage", "older storage", "storage backup")),
    # Outfits
    S("Copy outfit to another save...", "copy an outfit into another save", "outfits",
      ("look", "outfit", "appearance", "wear"), "Copy to another save..."),
    # "Import and export of outfits"
    S("Export outfit to a file...", "save an outfit to a file to share or keep", "outfits",
      ("outfit", "export", "share", "save to file", "look"), "@grid_frame", "an outfit"),
    S("Import outfit from a file...", "put an outfit from a file into the slot right-clicked",
      "outfits", ("outfit", "import", "load file", "open file", "look"), "@grid_frame",
      "an outfit"),
    # Ship slots
    S("Edit ship...", "change a ship's name, class, seed, colours, stats (or double-click it)",
      "shipslots", ("ship editor", "rename", "name", "class", "upgrade", "seed", "colours",
                    "colors", "paint", "stats", "old colours", "legacy colours",
                    "double-click")),
    # in the window Edit ship... opens
    S("Best stats for its class", "set each base stat to the top of its class's range",
      "shipslots", ("max stats", "best stats", "perfect", "top stats"), "Edit ship...",
      note="it is in the window Edit ship... opens"),
    S("Make it the current ship", "make the ship the one you fly in that save", "shipslots",
      ("primary ship", "current ship", "switch ship", "fly"), "Edit ship...",
      note="it is in the window Edit ship... opens"),
    S("Repair its damaged parts", "repair the damaged technology of a ship", "shipslots",
      ("repair", "fix", "damaged", "broken tech"), "Edit ship...",
      note="it is in the window Edit ship... opens"),
    S("Slots", "make a ship's general or technology inventory bigger or smaller",
      "shipslots", ("grid size", "inventory size", "more slots", "slots", "expand"),
      "Edit ship...", note="it is in the window Edit ship... opens"),
    S("Type", "make a ship another type: Fighter, Hauler, Explorer, Shuttle, Exotic, Solar",
      "shipslots", ("ship type", "change type", "hauler", "fighter", "explorer", "exotic",
                    "solar", "shuttle", "model", "living", "sentinel",
                    "convert"), "Edit ship...",
      note="it is in the window Edit ship... opens"),
    S("Parts", "swap a Fabricator ship's or Shuttle's cockpit, wings, engines or core",
      "shipslots", ("fabricator", "parts", "cockpit", "wings", "engine", "swap parts"),
      "Edit ship...", note="it is in the window Edit ship... opens"),
    S("Random parts", "give a Fabricator ship a random part in every slot", "shipslots",
      ("random parts", "re-roll", "reroll", "shuffle", "randomise"), "Edit ship...",
      note="it is in the window Edit ship... opens"),
    # "right-click an empty slot and select Fabricate a Ship"
    # "When fabricating a totally new ship - allow all types"
    S("Create ship...", "make a new ship of any type in an empty slot", "shipslots",
      ("create ship", "fabricate", "new ship", "build ship", "empty slot", "fabricator",
       "new shuttle", "new exotic", "new living ship", "new sentinel"), "@grid_view",
      "an empty ship slot"),
    S("Paint", "give a Fabricator ship one of its special paints", "shipslots",
      ("paint", "stealth", "metal", "stripes", "camouflage", "texture", "material"),
      "Edit ship...", note="it is in the window Edit ship... opens"),
    S("Paste a seed", "take a ship seed from a community post, words around it left out",
      "shipslots", ("community seed", "paste seed", "reddit", "discord", "seed"),
      "Edit ship...", note="it is in the window Edit ship... opens"),
    # also on a ship's menu on Assets
    S("Restore authentication", "authenticate again a ship with Fabricator parts left in its look",
      "shipslots", ("authenticated", "authentic", "trade-in", "trade value", "half price",
                    "fabricator", "not auth")),
    S("Copy to clipboard", "copy a ship to paste it elsewhere", "shipslots",
      ("copy ship", "clipboard", "ctrl+c")),
    S("Paste...", "paste the ship on the clipboard into a slot", "shipslots",
      ("paste", "ctrl+v")),
    S("Copy to the live slot", "bring a ship of an older version back into the save",
      "shipslots", ("restore ship", "older version")),
    S("Archive ship", "put a ship into the freighter's Starship Archive", "shipslots",
      ("archive", "cold storage", "freighter"), "@grid_view", "a ship"),
    S("Restore to a slot", "take a ship out of the Starship Archive", "shipslots",
      ("unarchive", "archive")),
    S("Delete ship...", "remove a ship from its slot", "shipslots",
      ("delete", "remove ship", "scrap"), "@grid_view", "a ship"),
    S("Remove foreign parts...", "take space-station parts out of a corvette", "shipslots",
      ("griefing", "griefer", "sphere", "station parts", "foreign", "stuck parts"),
      "@grid_view", "a corvette"),
    S("Copy part list", "copy the parts a corvette's design holds, by name and count",
      "shipslots", ("part list", "parts list", "parts", "which parts", "bill of materials"),
      "@grid_view", "a corvette"),
    S("Move to slot...", "move a ship to another slot", "shipslots",
      ("move", "reorder", "slot"), "@grid_view", "a ship"),
    S("Put it back", "give a corvette's design back to it", "shipslots",
      ("corvette", "design", "link"), "@grid_view", "a corvette"),
    S("Use for slot...", "give a design no ship uses to a corvette", "shipslots",
      ("design", "corvette"), note="it shows while the save has designs no ship uses"),
    # as the game's Start fresh design does
    S("Clear draft...", "put a workshop draft's parts back in the cache, then remove the draft",
      "shipslots", ("workshop draft", "corvette draft", "cancel draft", "discard draft",
                    "start fresh design", "workshop cache", "blueprint"),
      note="it shows while the save has a corvette workshop draft"),
    # Multi-tools
    S("Store in the rack", "put a multi-tool into the rack storage", "multitools",
      ("rack", "store", "multitool storage"), "@view_box", "a multi-tool"),
    S("Take out", "take a stored multi-tool out of the rack", "multitools",
      ("rack", "unstore")),
    S("Copy to clipboard", "copy a multi-tool to paste it elsewhere", "multitools",
      ("copy multi-tool", "copy multitool", "clipboard", "ctrl+c")),
    S("Paste...", "paste the multi-tool on the clipboard into an empty slot", "multitools",
      ("paste multi-tool", "paste multitool", "ctrl+v")),
    #  (untested in game)
    S("Make translucent", "make a Voltaic Staff see-through, an orange hologram", "multitools",
      ("translucent", "transparent", "see-through", "hologram", "staff", "voltaic", "ghost",
       "invisible", "glitch")),
    # Eggs/Companions
    S("Edit companion...", "change a companion's name, Xeno Arena classes (or double-click it)",
      "companions", ("companion editor", "pet", "xeno arena", "battle", "class", "rename",
                     "name"), "@view_box", "a companion"),
    S("Max", "set all three of a companion's Xeno Arena classes to S", "companions",
      ("sss", "max classes", "xeno arena", "best class"), "@view_box",
      note="it is in the window Edit companion... opens"),
    S("Release...", "release a companion", "companions", ("companion", "pet", "remove"),
      "@view_box", "a companion"),
    S("Unlock slot", "open a locked companion slot", "companions", ("companion slot", "pet"),
      "@view_box", "a locked companion slot"),
    S("Make ready to hatch", "make an egg ready to hatch now", "companions",
      ("egg", "hatch"), "@view_box", "an egg"),
    # Problems (a table, 2026-12-07)
    S("Clear Filter", "set every filter of the Problems table back to All", "problems",
      ("clear filters", "reset filters", "show all problems"), "@clear_filter_btn"),
    S("Fix it", "put the problem selected right; it waits for Apply All Changes", "problems",
      ("fix", "repair", "problem", "broken", "glitch"), "@first_fix"),
    S("Protect my bases", "set who may add or delete base parts in multiplayer to No one",
      "problems",
      ("permissions", "multiplayer", "griefing", "who can build", "protect bases",
       "base permissions"), "@first_fix"),
    S("Go there", "show the problem selected on the page that shows it", "problems",
      ("show problem", "where is the problem"), "@first_go"),
    S("Filter by save", "list the problems of one save only", "problems",
      ("filter", "save file", "which save"), "@save_box"),
    S("Filter by asset", "list the problems of one kind of asset only", "problems",
      ("filter", "type", "kind", "ship", "egg", "multi-tool"), "@asset_box"),
    S("Filter by game", "list the main game's problems, or the expedition's", "problems",
      ("filter", "expedition", "main game"), "@game_box"),
    S("Show problems, suggestions or warnings", "list problems, suggestions or warnings",
      "problems", ("filter", "warnings", "problems only", "suggestions"), "@show_box"),
    S("How To", "short videos that show how to do each thing in Savecraft", "howto",
      ("videos", "video", "tutorial", "help", "how to", "guide"), "#nav"),
    S("Watch", "open the video at the question selected, in your web browser", "howto",
      ("watch", "play", "youtube"), "@watch_btn"),
    S("How To...", "the videos about the page shown", "",
      ("videos", "how to", "help"), "^howto_btn"),
    S("Allow PVP with", "a save open to PvP with anyone is suggested, with Fix it to set No one",
      "problems", ("pvp", "player versus player", "damage", "multiplayer"), "@first_fix"),
    # Unlocks
    S("Unlock selected", "unlock the rewards picked", "rewards",
      ("unlock", "reward", "twitch", "expedition rewards")),
    S("Unlock all", "unlock every reward listed", "rewards", ("unlock", "everything")),
    # the Saves page's, here too, where a tester looked for it
    S("Unlock purple systems", "let the save shown reach purple stars (as on Saves)",
      "rewards", ("purple", "purple systems", "purple stars", "galaxy map", "atlantid drive",
                  "hyperdrive", "warp", "unlock")),
    # the pages themselves: their entries in the page list
    S("Assets", "every ship, multi-tool, base and more, in every save", "assets",
      ("list", "everything", "overview"), "#nav"),
    S("Find items", "find an item in every save's inventories", "items",
      ("search items", "where is"), "#nav"),
    S("Inventories", "the slots of a save's inventories", "inventories",
      ("exosuit", "technology", "grid"), "#nav"),
    S("Storage", "what you parked, kept in the vault without another save", "storage",
      ("parked", "kept aside", "vault storage"), "#nav"),
    S("Outfits", "the outfits of every save", "outfits", ("look", "appearance"), "#nav"),
    S("Ship slots", "a save's ships, corvette designs and the Starship Archive", "shipslots",
      ("ships", "corvettes", "designs"), "#nav"),
    S("Multi-tools", "a save's multi-tools and their racks", "multitools",
      ("multitool", "weapons", "rack"), "#nav"),
    S("Eggs/Companions", "a save's companions and eggs", "companions",
      ("pets", "companions", "eggs"), "#nav"),
    S("Unlocks", "rewards a save can unlock", "rewards", ("rewards", "twitch"), "#nav"),
    S("Saves", "every save, and what to do with one", "saves",
      ("save files", "slots"), "#nav"),
    S("History", "every backup of every save in the vault", "history",
      ("backups", "versions", "older"), "#nav"),
    S("Problems", "everything wrong in your saves, with a fix where Savecraft has one",
      "problems", ("issues", "errors", "broken", "glitch", "check", "fix", "warnings"), "#nav"),
    S("Changes", "the changes waiting, and the changes applied", "changes",
      ("pending", "applied"), "#nav"),
    S("Settings", "the look, game data, vault and updates", "settings",
      ("options", "preferences", "theme", "dark", "light"), "#nav"),
    S("Credits", "who made Savecraft, and who helped", "credits",
      ("thanks", "about", "authors", "beta testers"), "#nav"),
    S("Changelog", "what is new in each version", "changelog",
      ("what's new", "news", "release notes", "versions"), "#nav"),
    S("Planned Features", "what is planned for later versions", "changelog",
      ("planned", "roadmap", "coming", "future", "next version"), "@planned_btn"),
)

#: Words a question has that say nothing of what is wanted ("how do I change units").
STOP = frozenset("how do does i to a an the my can where what is it in of for me want "
                 "please you which".split())


def _tokens(text: str) -> list[str]:
    # "ctrl z" and "ctrl-z" are Ctrl+Z
    text = re.sub(r"\bctrl\s*[-+\s]\s*(?=\w)", "ctrl+", text.casefold())
    return [t for t in re.split(r"[^0-9a-z+]+", text) if t]


@functools.lru_cache(maxsize=None)
def _spot_tokens(spot: Spot) -> tuple:
    """A spot's words cut once, not at every key the user types (GGF 2026-12-24)."""
    return _tokens(spot.name), [_tokens(w) for w in spot.words], _tokens(spot.what)


#: Words of a task that say what to do, not where ("add units", "get more nanites"): left out
#: when the whole query matches nothing with them (GGF 2026-12-29: task phrases must find).
FILLER = frozenset("add get more give gain increase buy put need much lots some any "
                   "raise".split())


def _word_score(w: str, name: list, flat_other: list, line: list) -> int:
    if any(t.startswith(w) for t in name):
        return 3
    if any(t.startswith(w) for t in flat_other):
        return 2
    if any(t.startswith(w) for t in line):
        return 1
    return 0


def _strict(words: list[str], spots: tuple[Spot, ...]) -> list[tuple]:
    """Spots matching every word, as (-score, n, spot)."""
    phrase = " ".join(words)
    found = []
    for n, spot in enumerate(spots):
        name, other, line = _spot_tokens(spot)
        flat_other = [t for w in other for t in w]
        score = 0
        for w in words:
            s = _word_score(w, name, flat_other, line)
            if not s:
                break
            score += s
        else:
            if any(" ".join(w) == phrase for w in other) or " ".join(name).startswith(phrase):
                score += 3
            found.append((-score, n, spot))
    return found


#: The most How-To videos offered after the controls found.
VIDEOS_MOST = 4


def video_spots(query: str) -> list[Spot]:
    """The How-To videos whose question or keywords hold every word of ``query``, as spots of
    the How To page: "How to fix a stuck mission (video)"."""
    from .. import howto
    words = [w for w in _tokens(query) if w not in STOP]
    if not words:
        return []
    return [Spot(f"{v.question} (video)", "opens the How To page at this video", "howto",
                 find="@tree", video=v.id)
            for v in howto.matches(howto.videos().rows, " ".join(words))[:VIDEOS_MOST]]


def offered(query: str) -> list[Spot]:
    """What the search box offers for ``query``: the controls, then the How-To videos."""
    return matches(query) + video_spots(query)


def matches(query: str, spots: tuple[Spot, ...] = SPOTS, most: int = 8) -> list[Spot]:
    """The spots ``query``'s words match, best first: every word must start a word of its
    name, its other words or its line (a whole phrase of its other words counts too); words
    of a question ("how do I") are left out. When that finds nothing, words of a task that say
    what to do ("add", "get more") are left out too (only words that are no control's name:
    "max" or "edit" stay)."""
    words = _tokens(query)
    words = [w for w in words if w not in STOP] or words
    if not words:
        return []
    found = _strict(words, spots)
    if not found:
        core = [w for w in words if w not in FILLER]
        if core and core != words:
            found = _strict(core, spots)
    return [s for _score, _n, s in sorted(found)[:most]]


def locate(app, spot: Spot):
    """The control of ``spot`` on its page (the page made and shown first by the caller), or
    None when it is not there now."""
    if spot.find.startswith("^"):
        return getattr(app, spot.find[1:], None)
    if spot.find == "#nav":
        return getattr(app, "nav_buttons", {}).get(spot.page)
    page = app.page(spot.page) if spot.page else app
    if spot.find.startswith("@"):
        return getattr(page, spot.find[1:], None)
    wanted = {w.rstrip(". ").casefold() for w in (spot.find or spot.name).split("|")}
    todo = [page]
    while todo:
        w = todo.pop(0)
        try:
            text = str(w.cget("text")) if "text" in w.keys() else ""
        except tk.TclError:
            text = ""
        if text and text.rstrip(". ").casefold() in wanted:
            return w
        try:
            todo.extend(w.winfo_children())
        except tk.TclError:
            pass
    return None


def into_view(widget) -> None:
    """Scroll every scrolled view ``widget`` is in so that it is seen (Settings, the Starship
    Archive, the racks: a control below the view is not where the box would be)."""
    from .scrolling import Scrolled
    area = getattr(widget, "master", None)
    while area is not None:
        if isinstance(area, Scrolled):
            try:
                area.bring(widget)
            except tk.TclError:
                return
        area = getattr(area, "master", None)


def flashing(app) -> bool:
    """Whether :func:`flash` shows a control now."""
    return time.monotonic() < getattr(app, "flash_until", 0.0)


def flash(app, widget, times: int = 3, ms: int = 220) -> list:
    """A box in the accent colour round ``widget``, on and off ``times`` times, then gone: it
    shows where the control is. The frames made (for tests)."""
    into_view(widget)
    try:
        top = widget.winfo_toplevel()
        top.update_idletasks()
        x = widget.winfo_rootx() - top.winfo_rootx()
        y = widget.winfo_rooty() - top.winfo_rooty()
        w, h = max(widget.winfo_width(), 8), max(widget.winfo_height(), 8)
    except tk.TclError:
        return []
    colour = getattr(app, "p", {}).get("accent", "#2E87FF")
    edge = 3
    frames = []
    # a page's first tip waits until it is over (it covered the control)
    try:
        app.flash_until = time.monotonic() + (2 * times * ms + 200) / 1000
    except AttributeError:
        pass
    for fx, fy, fw, fh in ((x - edge, y - edge, w + 2 * edge, edge),
                           (x - edge, y + h, w + 2 * edge, edge),
                           (x - edge, y, edge, h), (x + w, y, edge, h)):
        f = tk.Frame(top, background=colour, borderwidth=0, highlightthickness=0)
        f.place(x=fx, y=fy, width=fw, height=fh)
        frames.append((f, fx, fy, fw, fh))

    def step(n: int) -> None:
        for f, fx, fy, fw, fh in frames:
            try:
                if n % 2 == 0:
                    f.place(x=fx, y=fy, width=fw, height=fh)
                    f.lift()
                else:
                    f.place_forget()
            except tk.TclError:
                return
        if n + 1 < 2 * times:
            app.after(ms, step, n + 1)
        else:
            for f, *_rest in frames:
                try:
                    f.destroy()
                except tk.TclError:
                    pass
    step(0)
    return [f for f, *_rest in frames]


def go(app, spot: Spot, words: str = "") -> object:
    """Show ``spot``'s page and flash its control; the status bar says where it is (and, on a
    menu, what to right-click). The control flashed, or None. While a change is written, no
    other page shows (App.writing_now)."""
    writing = getattr(app, "writing_now", None)
    if (spot.page and spot.page != getattr(app, "current", "") and writing is not None
            and writing()):
        return None
    if spot.video:                      # a How-To video: its row on the How To page, not the browser
        page = app.open_howto(spot.video, words)
        if page is not None:
            app.set_status(f"{spot.name}: Watch opens it in your web browser.")
        return page
    if spot.page:
        app.step()
        app.show(spot.page, record=False)
        if spot.act:
            getattr(app.page(spot.page), spot.act)()
    app.update_idletasks()
    widget = locate(app, spot)
    shown = widget
    try:
        if widget is not None and not widget.winfo_ismapped():
            shown = None
    except tk.TclError:
        shown = None
    if spot.menu:
        words = f"{spot.name}: right-click {spot.menu} here - {spot.what}."
    else:
        words = f"{spot.name}: {spot.what}."
    if spot.note:
        words += f" ({spot.note[0].upper()}{spot.note[1:]}.)"
    elif shown is None:
        words += " (Not shown now.)"
    app.set_status(words)
    if shown is not None:
        flash(app, shown)
        try:
            # the keyboard to it, whatever it is: a button, a box, a list (with a menu: the
            # list to right-click, whose Shift+F10 opens it)
            if isinstance(shown, (ttk.Entry, tk.Entry, ttk.Button, ttk.Checkbutton,
                                  ttk.Radiobutton, ttk.Combobox, ttk.Treeview)) \
                    and not (hasattr(shown, "instate") and shown.instate(["disabled"])):
                shown.focus_set()
        except tk.TclError:
            pass
    return shown


class Offer:
    """The spots matching what is typed in ``entry``, listed under it as it is typed; Down
    goes into the list, Return or a click there goes to the one picked, Escape closes it, and
    so does a click anywhere else or leaving the window. Return in the box itself is left to
    the box (the window's own search), as the list's last line says."""

    #: The list's last line: how to choose (Return in the box searches the
    #: saves, and nothing said that Down and Return go there).
    HOW = "Down and Enter, or a click: go there.    Enter here: find it in the saves."

    def __init__(self, app, entry, hint: str = "") -> None:
        self.app, self.entry, self.hint = app, entry, hint
        self.win: tk.Toplevel | None = None       # made once, then shown and hidden
        self.box: tk.Listbox | None = None
        self.shown: list[Spot] = []
        self.is_open = False
        self._keep_text = False
        entry.bind("<KeyRelease>", self._typed, add="+")
        entry.bind("<Down>", self._into, add="+")
        entry.bind("<Escape>", lambda e: self.close(), add="+")
        entry.bind("<Return>", lambda e: self.close(), add="+")     # the box's own search
        entry.bind("<FocusOut>", self._left, add="+")
        # after the window's own FocusIn, which takes the whole text (to type over the hint)
        entry.bind("<FocusIn>", self._focused, add="+")
        # a click anywhere else closes the list, on a widget that takes no focus too
        app.bind_all("<ButtonPress-1>", self._clicked, add="+")

    def _typed(self, e=None) -> None:
        if e is not None and getattr(e, "keysym", "") in ("Down", "Up", "Return", "Escape"):
            return
        text = self.entry.get().strip()
        if not text or text == self.hint or len(text) < 2:
            self.close()
            return
        self.offer(offered(text))

    def _make(self) -> None:
        self.win = tk.Toplevel(self.app)
        self.win.withdraw()                 # not seen until it is where it goes
        self.win.wm_overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.box = tk.Listbox(self.win, activestyle="dotbox", exportselection=False,
                              borderwidth=1, highlightthickness=0)
        how = tk.Label(self.win, text=self.HOW, anchor="w", padx=4)
        paint = getattr(self.app, "paint", None)
        if paint is not None:               # the look of the window, light or dark
            paint(self.box, background="card", foreground="fg",
                  selectbackground="sel_bg", selectforeground="sel_fg")
            paint(how, background="card", foreground="muted")
        how.pack(side="bottom", fill="x")
        self.box.pack(fill="both", expand=True)
        self.box.bind("<Return>", self._pick)
        self.box.bind("<ButtonRelease-1>", self._pick)
        self.box.bind("<Escape>", lambda e: (self.close(), self._back()))
        self.box.bind("<Up>", self._up)
        self.box.bind("<FocusOut>", self._left, add="+")

    #: Its one line when nothing matches: the list stays, so typing is seen to be read
    #: (it closed, as if the box did nothing).
    NONE = "No button matches. Enter finds it in the saves."

    def offer(self, spots: list[Spot]) -> None:
        self.shown = spots
        if self.win is None or not self.win.winfo_exists():
            self._make()
        from .widgets import key_words, work_area
        box = self.box
        box.delete(0, "end")
        for s in spots:
            box.insert("end", key_words(box, f"{s.name}  -  {s.what}  ({s.where})"))
        if not spots:
            box.insert("end", self.NONE)
        width = max(len(box.get(i)) for i in range(box.size()))
        box.configure(height=max(len(spots), 1), width=min(max(width, len(self.HOW)), 110))
        self.entry.update_idletasks()
        self.win.update_idletasks()
        ex, ey = self.entry.winfo_rootx(), self.entry.winfo_rooty()
        x, y = drop_spot(ex, ey, self.entry.winfo_width(), self.entry.winfo_height(),
                         self.win.winfo_reqwidth(), self.win.winfo_reqheight(),
                         work_area(self.entry, ex, ey))
        self.win.geometry(f"+{x}+{y}")
        self.win.deiconify()
        self.win.lift()
        self.is_open = True

    def _into(self, _e=None) -> str | None:
        if self.box is None or not self.shown or not self.is_open:
            return None
        self.box.focus_set()
        self.box.selection_clear(0, "end")
        self.box.selection_set(0)
        self.box.activate(0)
        return "break"

    def _back(self) -> None:
        """To the box again, its words kept as typed (not all taken, to be typed over)."""
        self._keep_text = True
        self.entry.focus_set()

    def _focused(self, _e=None) -> None:
        if self._keep_text:
            self._keep_text = False
            self.entry.selection_clear()
            self.entry.icursor("end")

    def _up(self, _e=None) -> str | None:
        if self.box is not None and self.box.curselection() == (0,):
            self._back()
            return "break"
        return None

    def _pick(self, _e=None) -> None:
        if self.box is None:
            return
        sel = self.box.curselection()
        if not sel or sel[0] >= len(self.shown):    # the line saying nothing matches
            return
        spot = self.shown[sel[0]]
        typed = self.entry.get().strip()
        self.close()
        self.entry.delete(0, "end")
        if self.hint:
            self.entry.insert(0, self.hint)
        go(self.app, spot, "" if typed == self.hint else typed)

    def _clicked(self, e) -> None:
        if self.is_open and e.widget is not self.box and e.widget is not self.entry:
            self.close()

    def _left(self, _e=None) -> None:
        self.app.after(150, self._maybe_close)

    def _maybe_close(self) -> None:
        """Focus gone from the box and the list (another window, another control): closed."""
        try:
            focus = self.app.focus_get()
        except (tk.TclError, KeyError):
            focus = None
        if focus is None or (focus is not self.box and focus is not self.entry):
            self.close()

    def close(self) -> None:
        if self.win is not None:
            try:
                self.win.withdraw()
            except tk.TclError:
                self.win, self.box = None, None
        self.shown, self.is_open = [], False


def drop_spot(ex: int, ey: int, ew: int, eh: int, w: int, h: int,
              area: tuple[int, int, int, int]) -> tuple[int, int]:
    """Where a list ``w`` by ``h`` goes under the box at ``ex``, ``ey`` (``ew`` by ``eh``):
    its right edge at the box's when it is wider, wholly in ``area`` (the monitor's work
    area, which may start left of 0 or above it), above the box when it would pass the
    bottom."""
    left, top, right, bottom = area
    x = min(ex, ex + ew - w)
    x = max(left, min(x, right - w))
    y = ey + eh
    if y + h > bottom:
        y = max(top, ey - h)
    return x, y
