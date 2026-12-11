"""A greyed menu entry is drawn grey in its own colour (in the dark look a greyed
entry was very hard to tell from one not greyed). Tk on Windows ignores every colour
for a disabled entry and draws Windows' own embossed grey, which a dark menu hides; so just
before a menu shows, each disabled entry becomes one that does nothing, in the look's greyed
colour. Made-up menus; nothing is clicked."""
from __future__ import annotations

import tkinter as tk

import pytest

from nms_savecraft.gui import theme, widgets


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.mark.parametrize("look", ["dark", "light"])
def test_a_disabled_entry_is_shown_grey_and_does_nothing(root, monkeypatch, look):
    p = theme.apply(root, look)
    ran = []
    menu = tk.Menu(root, tearoff=False)
    menu.add_command(label="Copy", command=lambda: ran.append("copy"))
    menu.add_command(label="Paste the full ship here", command=lambda: ran.append("paste"),
                     state="disabled")
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: shown.append(m))
    widgets.popup(menu, 10, 10)
    assert shown == [menu]
    assert str(menu.entrycget(1, "state")) == "normal"          # Windows draws it in our colour
    for option in ("foreground", "activeforeground"):
        assert str(menu.entrycget(1, option)) == p["menu_disabled"]
    assert str(menu.entrycget(1, "activebackground")) == str(menu.cget("background"))
    menu.invoke(1)
    assert ran == []                                            # it does nothing
    assert widgets.entry_state(menu, 1) == "disabled"
    assert widgets.entry_state(menu, 0) == "normal"
    menu.invoke(0)
    assert ran == ["copy"]


def test_every_page_menu_shows_through_popup():
    """No page pops a menu up any other way (each would show Windows' grey again)."""
    from pathlib import Path
    gui = Path(widgets.__file__).parent
    direct = [f"{f.name}:{n}" for f in sorted(gui.glob("*.py")) if f.name != "widgets.py"
              for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
              if ".tk_popup(" in line]
    assert direct == []


def test_a_menu_made_again_forgets_what_was_greyed_before(root, monkeypatch):
    """A page that empties its menu and fills it again for the next right-click: an entry
    greyed last time and not now reads as it is now."""
    theme.apply(root, "dark")
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    menu = tk.Menu(root, tearoff=False)
    menu.add_command(label="Copy")
    menu.add_command(label="Paste", state="disabled")
    widgets.popup(menu, 0, 0)
    assert widgets.entry_state(menu, 1) == "disabled"
    menu.delete(0, "end")
    menu.add_command(label="Copy")
    menu.add_command(label="Paste")
    widgets.popup(menu, 0, 0)
    assert widgets.entry_state(menu, 1) == "normal"
    widgets.popup(menu, 0, 0)                       # shown again as it is: still right
    assert widgets.entry_state(menu, 1) == "normal"


def test_a_menu_shown_twice_as_it_is_keeps_its_grey(root, monkeypatch):
    theme.apply(root, "dark")
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    menu = tk.Menu(root, tearoff=False)
    menu.add_command(label="Paste", state="disabled")
    widgets.popup(menu, 0, 0)
    widgets.popup(menu, 0, 0)
    assert widgets.entry_state(menu, 0) == "disabled"
