"""Every keyboard shortcut of the app, in one list, and the window that shows them
(a button that opens a dialog showing all keyboard shortcuts).

:data:`SHORTCUTS` is the one place they are written down: a key bound anywhere in the windows'
code has its row here (tests/test_shortcuts.py checks every key the code binds), so the list
the user reads is the list the app answers to."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

#: Where the keys work, in the order the window lists them.
EVERYWHERE = "Everywhere"
SEARCH = "The search box (top right)"
LISTS = "Lists and tables"
CARDS = "Cards (Ship slots, Multi-tools, Eggs/Companions)"
ASSETS = "Assets"
SAVES = "Saves"
INVENTORIES = "Inventories"
SHIP_SLOTS = "Ship slots"
MULTI_TOOLS = "Multi-tools"
OTHER_PAGES = "Find items, History, Unlocks, the Raw view"
DIALOGS = "Dialogs and message boxes"

#: (where, the keys as the user presses them, what they do, the Tk key names it covers).
SHORTCUTS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (EVERYWHERE, "Alt+Left, Alt+Right", "Back and forward, as in a web browser (the mouse's "
     "side buttons too)", ("<Alt-Left>", "<Alt-Right>")),
    (EVERYWHERE, "Ctrl+Z", "Undo the change just made on this page (on Changes: the newest "
     "change waiting, again and again)", ("<Control-z>", "<Control-Z>")),
    (EVERYWHERE, "Ctrl+Plus, Ctrl+Minus, Ctrl+0", "All text larger, smaller, or as Windows "
     "sets it", ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>", "<Control-minus>",
                 "<Control-KP_Subtract>", "<Control-Key-0>", "<Control-KP_0>")),
    (EVERYWHERE, "Tab, Shift+Tab", "The next or the previous control: the page list, the "
     "page, then the status line", ("<Tab>", "<Shift-Tab>")),
    (EVERYWHERE, "Up, Down, then Enter or Space", "In the page list: another page, shown",
     ("<Up>", "<Down>", "<Return>", "<KP_Enter>", "<space>")),
    (EVERYWHERE, "Drag over words, or double-click one", "Select words anywhere (a status line, "
     "a note, a card) to copy them", ()),
    (EVERYWHERE, "Ctrl+C (or Ctrl+Insert), Ctrl+A", "With words selected: copy them, or select "
     "all of them", ("<Control-c>", "<Control-C>", "<Control-Insert>", "<Control-a>",
                     "<Control-A>")),
    (EVERYWHERE, "Escape", "Let go of words selected (the window stays open)", ("<Escape>",)),
    (SEARCH, "Type", "Where to do it: the actions whose words match, offered under the box",
     ()),
    (SEARCH, "Down, Up, then Enter", "Into the offers and through them; Enter shows the one "
     "chosen (on the box itself: finds it in your saves)", ("<Down>", "<Up>", "<Return>")),
    (SEARCH, "Escape", "Close the offers", ("<Escape>",)),
    (LISTS, "Up, Down, Home, End", "Another row (Tab into a list marks its first row)",
     ("<Up>", "<Down>", "<Home>", "<End>")),
    (LISTS, "Shift+Up, Shift+Down", "Select several rows, from the first one marked",
     ("<Shift-Up>", "<Shift-Down>")),
    (LISTS, "Ctrl+Up, Ctrl+Down, then Ctrl+Space", "Move the mark alone, then add its row to "
     "those selected (or take it off)", ("<Control-Up>", "<Control-Down>", "<Control-space>")),
    (LISTS, "Shift+F10, or the Menu key", "The right-click menu of the row marked",
     ("<Shift-F10>", "<App>")),
    (LISTS, "Ctrl+Shift+C", "Copy the rows selected as text, a line a row, columns apart by "
     "tabs", ("<Control-Shift-C>", "<Control-Shift-c>")),
    (LISTS, "Ctrl+C", "The same, where the page copies nothing else with it", ()),
    (LISTS, "Double-click a column's heading", "Fit the column to its words", ()),
    (CARDS, "Tab", "To a card, which selects it", ()),
    (CARDS, "Left, Right, Up, Down", "The card beside it", ("<Left>", "<Right>")),
    (CARDS, "Enter, Space", "Open it, as a double-click does; Space selects it", ()),
    (CARDS, "Shift+F10, or the Menu key", "Its right-click menu", ()),
    (ASSETS, "Ctrl+C, Ctrl+V", "Copy the assets selected; paste them into the save of the row "
     "selected", ("<Control-v>", "<Control-V>")),
    (SAVES, "Ctrl+V", "Paste a title and banner copied (Copy title and banner), or assets copied "
     "on Assets, into every save selected", ()),
    (INVENTORIES, "Arrows", "Select the slot beside the one selected", ()),
    (INVENTORIES, "Shift+arrows, Ctrl+arrows, Ctrl+Space", "Select one more; move alone; select "
     "or let go the one there", ()),
    (INVENTORIES, "Del", "Remove what the slots selected hold (after a question)",
     ("<Delete>", "<KP_Delete>")),
    (INVENTORIES, "Ctrl+C, Ctrl+V", "Copy the stacks selected; paste them from the slot selected",
     ()),
    (INVENTORIES, "Shift+V (hold Shift to see where)", "Paste into the empty slots, in order",
     ("<Shift-V>", "<Shift-v>")),
    (INVENTORIES, "Shift+F10, or the Menu key", "The menu of the slot selected", ()),
    (SHIP_SLOTS, "Ctrl+C, Ctrl+V", "Copy the ship selected (or the design chosen); paste it",
     ()),
    (SHIP_SLOTS, "Del", "Remove the design chosen in the side panel (after a question)", ()),
    (MULTI_TOOLS, "Ctrl+C, Ctrl+V", "Copy the multi-tool selected (carried or stored); paste "
     "it, with an empty slot selected", ()),
    (OTHER_PAGES, "Enter, Escape", "Find items: search; clear the search", ()),
    (OTHER_PAGES, "Escape", "History: stop Compare to...", ()),
    (OTHER_PAGES, "Ctrl+A", "Unlocks: select every row", ("<Control-a>", "<Control-A>")),
    (OTHER_PAGES, "Enter, Ctrl+C", "Raw view: find the next (in its Find box), read more of the "
     "row; copy the value", ()),
    (DIALOGS, "Enter", "Answer with the button that has the keyboard, else the default one "
     "(Change in the editors)", ()),
    (DIALOGS, "Escape", "Cancel, else No, else close", ()),
    (DIALOGS, "Ctrl+C", "Copy the box's title and words (or the words selected)", ()),
    (DIALOGS, "Ctrl+Enter, Tab", "In notes: OK; Tab leaves the notes for the buttons",
     ("<Control-Return>",)),
)

#: Keys the code binds that are no shortcut: the mouse, what a window does, typing tracked,
#: and any key with Control or Shift ("<Control-Key>"), which finds the letter keys above
#: whatever the keyboard layout (widgets.bind_letters).
NOT_KEYS = ("Button", "Motion", "Configure", "Destroy", "Leave", "<Enter>", "Focus", "Map",
            "Wheel", "Double-", "Triple-", "KeyRelease", "KeyPress-Shift", "-Key>")


def keys_covered() -> set[str]:
    """Every Tk key name some row of :data:`SHORTCUTS` covers."""
    return {seq for *_rest, seqs in SHORTCUTS for seq in seqs}


def groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """The rows by where they work, in order: [(where, [(keys, what), ...]), ...]."""
    out: dict[str, list[tuple[str, str]]] = {}
    for where, keys, what, _seqs in SHORTCUTS:
        out.setdefault(where, []).append((keys, what))
    return list(out.items())


def text() -> str:
    """The list as plain text (for a test, or to copy)."""
    return "\n".join(f"{where}\n" + "\n".join(f"  {k}\t{w}" for k, w in rows)
                     for where, rows in groups())


def show(app) -> tk.Toplevel:
    """The window of every shortcut: a list of keys and what they do, by where they work, its
    words selectable and copied as any list's (Ctrl+Shift+C). One at a time."""
    from . import messagebox
    from .scrolling import fit_rows
    from .widgets import centre_over, closes_on_escape, key_words, scrolled_tree
    old = getattr(app, "_keys_win", None)
    try:
        if old is not None and old.winfo_exists():
            old.deiconify()
            old.lift()
            old.focus_force()
            return old
    except tk.TclError:
        pass
    win = tk.Toplevel(app)
    app._keys_win = win
    if app.winfo_viewable():
        win.transient(app)
    frm = ttk.Frame(win, padding=(18, 14, 18, 12))
    frm.pack(fill="both", expand=True)
    win.title(messagebox.window_title("Keyboard shortcuts"))
    win.heading = messagebox.heading(frm, app, "Keyboard shortcuts")
    tf, tree = scrolled_tree(frm, [("keys", "Keys", 230), ("what", "What it does", 560)],
                             show_tree=True, height=22)
    tree.column("#0", width=16, stretch=False)
    tf.pack(fill="both", expand=True)
    for n, (where, rows) in enumerate(groups()):
        group = tree.insert("", "end", iid=f"g{n}", values=(where, ""), open=True,
                            tags=("group",))
        for k, (keys, what) in enumerate(rows):
            tree.insert(group, "end", iid=f"g{n}k{k}", values=(key_words(app, keys), what))
    tree.tag_configure("group", font=app.f["bold"]) if hasattr(app, "f") else None
    win.tree = tree
    bar = ttk.Frame(frm)
    bar.pack(fill="x", pady=(10, 0))
    ttk.Label(bar, text=key_words(app, "Select rows and press Ctrl+Shift+C to copy them."),
              style="Muted.TLabel").pack(side="left")
    close = ttk.Button(bar, text="Close", style="Accent.TButton", command=win.destroy)
    close.pack(side="right")
    win.bind("<Return>", lambda e: win.destroy())
    closes_on_escape(win)
    fit_rows(win, tree)
    centre_over(win, app)
    tree.focus_set()
    return win
