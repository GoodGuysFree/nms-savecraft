"""Colours and ttk styling. The palette values match NMS Save Vault's
(`nms_save_vault/theme.py`) so the two apps read as one family."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

PALETTES = {
    "light": {
        "bg": "#f0f0f0", "fg": "#1a1a1a", "field": "#ffffff", "sel_bg": "#0a64c8",
        "sel_fg": "#ffffff", "heading_bg": "#e1e1e1", "border": "#a0a0a0",
        "status_bg": "#e6e6e6", "btn_bg": "#fbfbfb", "hover_bg": "#e3eefb",
        "pressed_bg": "#cfe1f6", "disabled_fg": "#757575", "accent": "#0a64c8",
        "steam": "#1f5fa8", "xbox": "#147a31", "gog": "#7b3fb5", "warn": "#a35200",
        "warn_bg": "#fff1d6", "ok": "#1e7b34", "muted": "#6b6b6b", "danger": "#b00020",
        "menu_disabled": "#a0a0a0",
        "zebra": "#f0f2f5", "card": "#ffffff", "chip_on": "#cfe1f6", "slot_empty": "#f4f4f4",
        "slot_bg": "#e8eef6", "super": "#c8a200", "nav_bg": "#e4e7ec", "nav_sel": "#cfe1f6",
        "later_bg": "#fff6d6", "diff_add": "#d7f5dd", "diff_del": "#fbdcdc",
        "other_context": "#f6f1e4",
        "closed_bg": "#dcdcdc", "closed_hatch": "#b4b4b4",   # a slot not open yet: hatched
        "slot_damaged": "#e5534b", "slot_super": "#f5d76e",  # strong tints
        "slot_install": "#7fa0ff",      # technology not installed yet: the game's blue
        # a slot's words over its icon: black outlined in white here, white outlined in black
        # in the dark (hard to read in light mode)
        "slot_text": "#000000", "slot_outline": "#ffffff",
        "mark_risk": "#9a5200",       # S46: what is in an expedition part
        "mark_other": "#5a3fb0",      # S46: what is in the slot's other save
        # an asset card's copies line: teal, never the links' blue (it read
        # as a link); 6.6:1 on the card
        "badge": "#00695c",
        # a title the account has not unlocked: its own colour, not grey
        # (Or maybe not in gray, a different color); 6.8:1 on white
        "locked": "#a3237a",
        "heading_line": "#a3a3a3",    # the line between two column headings
        "status_fg": "#5f5f5f",       # the status line: 5.1:1 on status_bg (muted was 4.3:1)
        # the clipboard line when what is selected takes the clip, or not: 5.1:1 and 5.9:1 on
        # status_bg (ok was 4.3:1)
        "status_ok": "#1a6e2e", "status_bad": "#b00020",
        "update_bg": "#ffd75e",       # the newer-version bar: a yellow band, words 12.5:1
    },
    "dark": {
        "bg": "#242424", "fg": "#e6e6e6", "field": "#1b1b1b", "sel_bg": "#2f6fb0",
        "sel_fg": "#ffffff", "heading_bg": "#333333", "border": "#3d3d3d",
        "status_bg": "#1b1b1b", "btn_bg": "#333333", "hover_bg": "#414141",
        "pressed_bg": "#4d4d4d", "disabled_fg": "#8a8a8a", "accent": "#5a9fd4",
        "steam": "#6aa8f0", "xbox": "#5fd58a", "gog": "#c39bf0", "warn": "#f0a35a",
        "warn_bg": "#3d2e14", "ok": "#5fd58a", "muted": "#9a9a9a", "danger": "#ff7b7b",
        "menu_disabled": "#666666",
        "zebra": "#232323", "card": "#1b1b1b", "chip_on": "#2f4f73", "slot_empty": "#222222",
        "slot_bg": "#2a3440", "super": "#e0b34a", "nav_bg": "#1d1d1d", "nav_sel": "#2f4f73",
        "later_bg": "#3a3420", "diff_add": "#1e3b26", "diff_del": "#45201f",
        "other_context": "#28251c",
        "closed_bg": "#171717", "closed_hatch": "#3c3c3c",
        "slot_damaged": "#6b2828", "slot_super": "#75600a",
        "slot_install": "#26408c",
        "slot_text": "#ffffff", "slot_outline": "#000000",
        "mark_risk": "#ffbf66",
        "mark_other": "#b9a6ff",
        "badge": "#5ec4b6",           # 8.2:1 on the card
        "locked": "#f08ccf",          # 7.7:1 on the card
        "heading_line": "#666666",
        "status_fg": "#9a9a9a",       # 6.1:1 on status_bg
        "status_ok": "#5fd58a", "status_bad": "#ff7b7b",     # 9.3:1 and 6.9:1 on status_bg
        "update_bg": "#e0a030",       # an amber band (grey was all but unseen), words 7.7:1
    },
}


def system_prefers_dark() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return not int(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])
    except (ImportError, OSError, ValueError):
        return False


def resolve(choice: str) -> str:
    if choice in PALETTES:
        return choice
    return "dark" if system_prefers_dark() else "light"


def fonts(root: tk.Misc) -> dict[str, tkfont.Font]:
    base = tkfont.nametofont("TkDefaultFont")
    family, size = base.cget("family"), base.cget("size")
    size = abs(size) or 9
    return {
        "title": tkfont.Font(root, family=family, size=size + 6, weight="bold"),
        "h2": tkfont.Font(root, family=family, size=size + 2, weight="bold"),
        "bold": tkfont.Font(root, family=family, size=size, weight="bold"),
        "small": tkfont.Font(root, family=family, size=max(7, size - 1)),
        "nav": tkfont.Font(root, family=family, size=size + 1),
        # a page with choices ticked that are no change yet (GGF 2026-12-26)
        "nav_pending": tkfont.Font(root, family=family, size=size + 1, weight="bold"),
        "slot": tkfont.Font(root, family=family, size=max(7, size - 1)),
        # what a change not applied yet takes out
        "strike": tkfont.Font(root, family=family, size=size, overstrike=True),
    }


#: Tk's own fonts, which every widget not given another uses.
NAMED_FONTS = ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont", "TkFixedFont",
               "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont")
#: The text sizes Ctrl and + / - step through, in percent.
ZOOM_STEP, ZOOM_MIN, ZOOM_MAX = 10, 70, 200


def sizes(root: tk.Misc, own: dict[str, tkfont.Font]) -> dict:
    """Every font's size as it is at 100% (Tk's named ones and Savecraft's ``own``)."""
    out = {name: tkfont.nametofont(name, root).cget("size") for name in NAMED_FONTS
           if name in tkfont.names(root)}
    out.update({key: f.cget("size") for key, f in own.items()})
    return out


def scaled(size: int, percent: int) -> int:
    """``size`` (points, or pixels when negative, as Tk keeps it) at ``percent``; never below 6."""
    sign = -1 if size < 0 else 1
    return sign * max(6, round(abs(size or 9) * percent / 100))


def zoom(root: tk.Misc, own: dict[str, tkfont.Font], base: dict, percent: int) -> None:
    """Every font at ``percent`` of its ``base`` size (:func:`sizes`), and the rows of the
    tables high enough for them."""
    for name, size in base.items():
        font = own[name] if name in own else tkfont.nametofont(name, root)
        font.configure(size=scaled(size, percent))
    rows(root)


#: The Unlocks list's rows (at 96 dpi): an icon a little larger than the text
#: (I accept that we should use taller lines to make the icons a bit larger).
UNLOCK_ROW = 40
#: A list that sorts gets this before its style ("Sort.Icon.Treeview"): its headings light up
#: under the mouse; everything else it takes from its own style.
SORTED = "Sort."
SORTED_BASES = ("Treeview", "Icon.Treeview", "Unlock.Treeview", "Fixed.Treeview")


def rows(root: tk.Misc) -> None:
    """Table rows as high as the text in them needs (also at a larger Windows text scale)."""
    style = ttk.Style(root)
    row = tkfont.nametofont("TkDefaultFont", root).metrics("linespace") + 8
    style.configure("Treeview", rowheight=row)
    style.configure("Fixed.Treeview", rowheight=row)
    style.configure("Icon.Treeview", rowheight=max(round(48 * root.winfo_fpixels("1i") / 96), row))
    style.configure("Unlock.Treeview", rowheight=max(round(UNLOCK_ROW * root.winfo_fpixels("1i") / 96),
                                                     row))


#: The line at the right of each column heading (:func:`heading_lines`).
HEADING_LINE = "Treeheading.divider"


def contrast(a: str, b: str) -> float:
    """The WCAG contrast ratio of two "#rrggbb" colours (1 to 21)."""
    def luminance(colour: str) -> float:
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def readable_on(colour: str) -> str:
    """White or near-black, whichever reads better on ``colour`` (WCAG contrast)."""
    return max(("#ffffff", "#1a1a1a"), key=lambda text: contrast(text, colour))


def heading_lines(root: tk.Misc, colour: str) -> None:
    """A thin line in ``colour`` at the right of every list's column headings, where a drag
    resizes the column (a tester's note: "mark the separation
    between columns on the title line so it's easy to find and adjust manually"; flat headings
    showed none). Each list style's headings take it from "Treeview.Heading"'s layout; a
    change of look repaints it."""
    style = ttk.Style(root)
    inset = max(1, round(4 * root.winfo_fpixels("1i") / 96))     # clear of the top and bottom
    image = getattr(root, "_heading_line", None)
    if image is None:
        image = root._heading_line = tk.PhotoImage(master=root, width=1, height=2 * inset + 1)
    image.blank()
    image.put(colour, to=(0, inset, 1, inset + 1))
    if HEADING_LINE not in style.element_names():
        style.element_create(HEADING_LINE, "image", image, border=(0, inset, 0, inset),
                             sticky="ns")
    style.layout("Treeview.Heading", [
        ("Treeheading.cell", {"sticky": "nswe"}),
        (HEADING_LINE, {"side": "right", "sticky": "ns"}),
        ("Treeheading.border", {"sticky": "nswe", "children": [
            ("Treeheading.padding", {"sticky": "nswe", "children": [
                ("Treeheading.image", {"side": "right", "sticky": ""}),
                ("Treeheading.text", {"sticky": "we"})]})]})])


def apply(root: tk.Misc, name: str) -> dict:
    p = PALETTES[name]
    style = ttk.Style(root)
    # Row heights follow the font, so rows never overlap at a larger Windows text scale.
    line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
    row = line + 8
    style.theme_use("clam")
    root.configure(background=p["bg"])
    style.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["field"],
                    bordercolor=p["border"], lightcolor=p["bg"], darkcolor=p["bg"],
                    troughcolor=p["status_bg"], selectbackground=p["sel_bg"],
                    selectforeground=p["sel_fg"], insertcolor=p["fg"],
                    # the keyboard's ring in the text colour: clam's black one was all but
                    # unseen in the dark look (1.7:1 on a button)
                    focuscolor=p["fg"])
    style.map(".", foreground=[("disabled", p["disabled_fg"])])
    style.configure("TButton", background=p["btn_bg"], padding=(10, 4))
    style.map("TButton", background=[("pressed", p["pressed_bg"]), ("active", p["hover_bg"]),
                                     ("disabled", p["bg"])])
    # its words, and the keyboard's ring on it, in what reads on the accent
    # (white on the dark look's accent was 2.9:1; near-black is 6.1:1)
    on_accent = readable_on(p["accent"])
    style.configure("Accent.TButton", background=p["accent"], foreground=on_accent,
                    focuscolor=on_accent)
    style.map("Accent.TButton", background=[("disabled", p["bg"]), ("active", p["sel_bg"])],
              foreground=[("disabled", p["disabled_fg"]), ("active", readable_on(p["sel_bg"]))],
              focuscolor=[("active", readable_on(p["sel_bg"]))])
    # hoverbackground is Savecraft's own: the row under the mouse (widgets.scrolled_tree)
    style.configure("Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], rowheight=row, borderwidth=0,
                    hoverbackground=p["hover_bg"])
    style.map("Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Icon.Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], rowheight=max(round(48 * root.winfo_fpixels("1i") / 96), row),
                    borderwidth=0)
    style.map("Icon.Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Unlock.Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], borderwidth=0, hoverbackground=p["hover_bg"],
                    rowheight=max(round(UNLOCK_ROW * root.winfo_fpixels("1i") / 96), row))
    style.map("Unlock.Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Treeview.Heading", background=p["heading_bg"], foreground=p["fg"],
                    relief="flat", padding=(6, 4))
    heading_lines(root, p["heading_line"])
    # a heading lights up under the mouse only where a click sorts ("I don't
    # want the column headings to highlight when the cursor hovers them, since you can't sort
    # by them"): widgets.Sorter gives its list the SORTED style of its own
    style.map("Treeview.Heading", background=[("active", p["heading_bg"])])
    for base in SORTED_BASES:
        style.map(f"{SORTED}{base}.Heading", background=[("active", p["hover_bg"])])
    # a list whose columns do not sort (the Changes lists; now the same as any list's)
    style.configure("Fixed.Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], rowheight=row, borderwidth=0,
                    hoverbackground=p["hover_bg"])
    style.map("Fixed.Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Fixed.Treeview.Heading", background=p["heading_bg"], foreground=p["fg"],
                    relief="flat", padding=(6, 4))
    style.map("Fixed.Treeview.Heading", background=[("active", p["heading_bg"])])
    style.configure("TNotebook", background=p["bg"], borderwidth=0)
    style.configure("TNotebook.Tab", background=p["heading_bg"], padding=(12, 4))
    style.map("TNotebook.Tab", background=[("selected", p["card"])])
    style.configure("Card.TFrame", background=p["card"])
    style.configure("Card.TLabel", background=p["card"])
    style.configure("Muted.TLabel", foreground=p["muted"])
    style.configure("CardMuted.TLabel", background=p["card"], foreground=p["muted"])
    style.configure("CardBadge.TLabel", background=p["card"], foreground=p["badge"])
    # a Ship slots card's problem lines (docs/ship-slots-design.md)
    # a Ship slots card, and the chosen one boxed in the accent colour
    style.configure("Slot.TFrame", relief="solid", borderwidth=1, bordercolor=p["border"],
                    lightcolor=p["border"], darkcolor=p["border"])
    style.configure("SlotChosen.TFrame", relief="solid", borderwidth=3,
                    bordercolor=p["accent"], lightcolor=p["accent"], darkcolor=p["accent"])
    style.configure("Danger.TLabel", foreground=p["danger"])
    style.configure("Warn.TLabel", foreground=p["warn"])
    style.configure("Ok.TLabel", foreground=p["ok"])
    style.configure("Later.TLabel", background=p["later_bg"], foreground=p["warn"], padding=(8, 4))
    # the Terrain page's band when all is fine, or over the game's limit, and its meters' words
    style.configure("LaterOk.TLabel", background=p["diff_add"], foreground=p["ok"], padding=(8, 4))
    style.configure("LaterDanger.TLabel", background=p["diff_del"], foreground=p["danger"],
                    padding=(8, 4))
    for name, key in (("CardOk", "ok"), ("CardWarn", "warn"), ("CardDanger", "danger")):
        style.configure(f"{name}.TLabel", background=p["card"], foreground=p[key])
    style.configure("Update.TFrame", background=p["update_bg"])
    style.configure("Update.TLabel", background=p["update_bg"],
                    foreground=readable_on(p["update_bg"]))
    style.configure("Top.TFrame", background=p["status_bg"])
    style.configure("Top.TLabel", background=p["status_bg"])
    style.configure("Status.TLabel", background=p["status_bg"], foreground=p["status_fg"],
                    padding=(8, 2))
    # the clipboard line: green when what is selected takes the clip, red when not
    style.configure("ClipOk.Status.TLabel", background=p["status_bg"],
                    foreground=p["status_ok"], padding=(8, 2))
    style.configure("ClipBad.Status.TLabel", background=p["status_bg"],
                    foreground=p["status_bad"], padding=(8, 2))
    # a tick box keeps the page's colours under the mouse, pressed and greyed, and its box is a
    # field of the look (clam's light highlight made the Learn window "impossible
    # to read in dark mode")
    for kind, bg in (("TCheckbutton", p["bg"]), ("Card.TCheckbutton", p["card"]),
                     ("TRadiobutton", p["bg"])):
        style.configure(kind, background=bg, indicatorbackground=p["field"],
                        indicatorforeground=p["fg"])
        style.map(kind, background=[("active", bg), ("pressed", bg), ("disabled", bg)],
                  foreground=[("disabled", p["disabled_fg"]), ("active", p["fg"])],
                  indicatorbackground=[("disabled", bg), ("pressed", p["hover_bg"])])
    style.configure("TCombobox", fieldbackground=p["field"], background=p["btn_bg"],
                    foreground=p["fg"], arrowcolor=p["fg"])
    style.map("TCombobox", fieldbackground=[("readonly", p["field"])],
              foreground=[("readonly", p["fg"])], selectbackground=[("readonly", p["field"])],
              selectforeground=[("readonly", p["fg"])], background=[("active", p["hover_bg"])])
    # a save or filter box with the keyboard: its border in the accent
    # (its 1-pixel focus border was 2.6:1 in the dark look)
    style.map("TCombobox", bordercolor=[("focus", p["accent"])])
    root.option_add("*TCombobox*Listbox.background", p["field"])
    root.option_add("*TCombobox*Listbox.foreground", p["fg"])
    # a dialog's window and a plain list follow the look too (why does the
    # dialog have white background?); what is made from now on
    root.option_add("*Toplevel.background", p["bg"])
    for option, key in (("background", "field"), ("foreground", "fg"),
                        ("selectBackground", "sel_bg"), ("selectForeground", "sel_fg"),
                        ("highlightBackground", "border"), ("highlightColor", "sel_bg")):
        root.option_add(f"*Listbox.{option}", p[key])
    # and a question's own plain Tk parts (tkinter's simpledialog: Rename save...:
    # "seems to have light theme ... despite the fact that the entire app is in
    # dark theme")
    root.option_add("*Frame.background", p["bg"])
    root.option_add("*Label.background", p["bg"])
    root.option_add("*Label.foreground", p["fg"])
    for option, key in (("background", "field"), ("foreground", "fg"),
                        ("insertBackground", "fg"), ("selectBackground", "sel_bg"),
                        ("selectForeground", "sel_fg"), ("highlightBackground", "border"),
                        ("highlightColor", "sel_bg"), ("disabledBackground", "bg"),
                        ("readonlyBackground", "field")):
        root.option_add(f"*Entry.{option}", p[key])
    for option, key in (("background", "btn_bg"), ("foreground", "fg"),
                        ("activeBackground", "hover_bg"), ("activeForeground", "fg"),
                        ("highlightBackground", "bg"), ("disabledForeground", "disabled_fg")):
        root.option_add(f"*Button.{option}", p[key])
    root.option_add("*Menu.background", p["card"])
    root.option_add("*Menu.foreground", p["fg"])
    root.option_add("*Menu.activeBackground", p["sel_bg"])
    root.option_add("*Menu.activeForeground", p["sel_fg"])
    # a greyed entry in its own colour, never Windows' embossed shadow, which dark menus hide
    root.option_add("*Menu.disabledForeground", p["menu_disabled"])
    return p
