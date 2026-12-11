"""Colours and ttk styling for the prototype. The palette values match NMS Save Vault's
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
        "zebra": "#f0f2f5", "card": "#ffffff", "chip_on": "#cfe1f6", "slot_empty": "#f4f4f4",
        "slot_bg": "#e8eef6", "super": "#c8a200", "nav_bg": "#e4e7ec", "nav_sel": "#cfe1f6",
        "later_bg": "#fff6d6", "diff_add": "#d7f5dd", "diff_del": "#fbdcdc",
    },
    "dark": {
        "bg": "#242424", "fg": "#e6e6e6", "field": "#1b1b1b", "sel_bg": "#2f6fb0",
        "sel_fg": "#ffffff", "heading_bg": "#333333", "border": "#3d3d3d",
        "status_bg": "#1b1b1b", "btn_bg": "#333333", "hover_bg": "#414141",
        "pressed_bg": "#4d4d4d", "disabled_fg": "#8a8a8a", "accent": "#5a9fd4",
        "steam": "#6aa8f0", "xbox": "#5fd58a", "gog": "#c39bf0", "warn": "#f0a35a",
        "warn_bg": "#3d2e14", "ok": "#5fd58a", "muted": "#9a9a9a", "danger": "#ff7b7b",
        "zebra": "#232323", "card": "#1b1b1b", "chip_on": "#2f4f73", "slot_empty": "#222222",
        "slot_bg": "#2a3440", "super": "#e0b34a", "nav_bg": "#1d1d1d", "nav_sel": "#2f4f73",
        "later_bg": "#3a3420", "diff_add": "#1e3b26", "diff_del": "#45201f",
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
        "slot": tkfont.Font(root, family=family, size=max(7, size - 1)),
    }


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
                    selectforeground=p["sel_fg"], insertcolor=p["fg"])
    style.map(".", foreground=[("disabled", p["disabled_fg"])])
    style.configure("TButton", background=p["btn_bg"], padding=(10, 4))
    style.map("TButton", background=[("pressed", p["pressed_bg"]), ("active", p["hover_bg"]),
                                     ("disabled", p["bg"])])
    style.configure("Accent.TButton", background=p["accent"], foreground=p["sel_fg"])
    style.map("Accent.TButton", background=[("disabled", p["bg"]), ("active", p["sel_bg"])],
              foreground=[("disabled", p["disabled_fg"])])
    style.configure("Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], rowheight=row, borderwidth=0)
    style.map("Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Icon.Treeview", background=p["field"], fieldbackground=p["field"],
                    foreground=p["fg"], rowheight=max(48, row), borderwidth=0)
    style.map("Icon.Treeview", background=[("selected", p["sel_bg"])],
              foreground=[("selected", p["sel_fg"])])
    style.configure("Treeview.Heading", background=p["heading_bg"], foreground=p["fg"],
                    relief="flat", padding=(6, 4))
    style.map("Treeview.Heading", background=[("active", p["hover_bg"])])
    style.configure("TNotebook", background=p["bg"], borderwidth=0)
    style.configure("TNotebook.Tab", background=p["heading_bg"], padding=(12, 4))
    style.map("TNotebook.Tab", background=[("selected", p["card"])])
    style.configure("Card.TFrame", background=p["card"])
    style.configure("Card.TLabel", background=p["card"])
    style.configure("Muted.TLabel", foreground=p["muted"])
    style.configure("CardMuted.TLabel", background=p["card"], foreground=p["muted"])
    style.configure("Later.TLabel", background=p["later_bg"], foreground=p["warn"], padding=(8, 4))
    style.configure("Top.TFrame", background=p["status_bg"])
    style.configure("Top.TLabel", background=p["status_bg"])
    style.configure("Status.TLabel", background=p["status_bg"], foreground=p["muted"], padding=(8, 2))
    style.configure("TCheckbutton", background=p["bg"])
    style.configure("Card.TCheckbutton", background=p["card"])
    style.configure("TRadiobutton", background=p["bg"])
    style.configure("TCombobox", fieldbackground=p["field"], background=p["btn_bg"],
                    foreground=p["fg"], arrowcolor=p["fg"])
    style.map("TCombobox", fieldbackground=[("readonly", p["field"])],
              foreground=[("readonly", p["fg"])], selectbackground=[("readonly", p["field"])],
              selectforeground=[("readonly", p["fg"])], background=[("active", p["hover_bg"])])
    root.option_add("*TCombobox*Listbox.background", p["field"])
    root.option_add("*TCombobox*Listbox.foreground", p["fg"])
    root.option_add("*Menu.background", p["card"])
    root.option_add("*Menu.foreground", p["fg"])
    root.option_add("*Menu.activeBackground", p["sel_bg"])
    root.option_add("*Menu.activeForeground", p["sel_fg"])
    return p
