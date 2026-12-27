"""The app from the keyboard, and seen: right-click menus
with Shift+F10 or the Menu key, several rows with Shift and Ctrl, the page list, the cards and
the Inventories grid by keys, a focus ring that shows in both looks, Accent buttons' words that
read, boxes' Tab order, Windows' own boxes for a screen reader or a high-contrast theme.
Made-up rows and saves only."""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox as windows_boxes
from tkinter import ttk
from types import SimpleNamespace

import pytest

from nms_savecraft.gui import messagebox, scrolling, theme, widgets

from .test_dialog_titles import REAL, _with_box  # the boxes as made before tests stub them
from .test_gui import app, fire, world  # noqa: F401 - the fixtures


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.geometry("600x400+0+0")
    theme.apply(r, "light")
    yield r
    r.destroy()


def _run(widget, tag, sequence):
    """What ``tag`` binds to ``sequence``, run for ``widget`` as a key on it would run it (a
    test window has no keyboard focus, so a key generated never arrives)."""
    script = widget.bind_class(tag, sequence)
    command = re.search(r"\[(\S+)", script).group(1)
    fields = ["0"] * 19
    fields[14] = str(widget)
    return widget.tk.call(command, *fields)


def _settle(root):
    """Long enough for the menu, which opens just after the key is let go."""
    root.after(30)
    root.update()


def test_shift_f10_as_the_keys_come_opens_the_menu_once_let_go(root, monkeypatch):
    """A tester's note on 0.0.3: "Shift-F10 did nothing". The keys as Windows sends them to the
    list with the keyboard: Shift+F10 down, the Shift let go first, then F10. The menu opens
    once F10 is let go (opened while it was down, Windows shut it as F10 came up), and Tk's
    own F10 (the menu bar) never runs."""
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    tree, iids = _list(root)
    tree.focus(iids[0])
    bar = []
    root.bind_all("<Key-F10>", lambda e: bar.append(e), add="+")
    tree.focus_force()
    root.update()
    if root.focus_get() is not tree:
        pytest.skip("the test window has no keyboard here")
    tree.event_generate("<KeyPress-F10>", state=1)              # with Shift
    _settle(root)
    assert shown == [] and bar == []
    tree.event_generate("<KeyRelease-F10>", state=0)            # Shift let go first
    _settle(root)
    assert len(shown) == 1 and bar == []


def test_f10_alone_is_left_to_tk(root):
    tree, _iids = _list(root)
    assert widgets.COPY_TAG not in "".join(tree.bind_class(widgets.COPY_TAG, "<Key-F10>"))


def _list(root, n=5):
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 120), ("where", "Save", 80)])
    iids = [tree.insert("", "end", values=(f"Ship {i}", f"S{i}")) for i in range(n)]
    frame.pack(fill="both", expand=True)
    root.update()
    return tree, iids


# --- the look: a focus ring that shows, Accent words that read --------------------------------

@pytest.mark.parametrize("look", ["light", "dark"])
def test_the_focus_ring_and_the_accent_buttons_read_in_each_look(root, look):
    """WCAG: a focus indicator 3:1 against what it is drawn on, words 4.5:1."""
    p = theme.apply(root, look)
    style = ttk.Style(root)
    ring = str(style.lookup(".", "focuscolor"))
    for back in ("btn_bg", "bg", "field", "card", "hover_bg", "sel_bg"):
        assert theme.contrast(ring, p[back]) >= 3, (look, back)
    words = str(style.lookup("Accent.TButton", "foreground"))
    assert theme.contrast(words, p["accent"]) >= 4.5
    assert theme.contrast(str(style.lookup("Accent.TButton", "focuscolor")), p["accent"]) >= 3
    active = str(style.lookup("Accent.TButton", "foreground", ["active"]))
    assert theme.contrast(active, p["sel_bg"]) >= 4.5
    border = str(style.lookup("TCombobox", "bordercolor", ["focus"]))
    assert theme.contrast(border, p["field"]) >= 3
    status = str(style.lookup("Status.TLabel", "foreground"))
    assert theme.contrast(status, p["status_bg"]) >= 4.5


@pytest.mark.parametrize("look", ["light", "dark"])
def test_the_update_bar_stands_out_and_reads_in_each_look(root, look):
    """The newer-version bar: a coloured band clearly apart from the window (a channel at least
    0x60 away; its own grey was all but unseen in the dark look), words 4.5:1 on it."""
    p = theme.apply(root, look)
    style = ttk.Style(root)
    band = str(style.lookup("Update.TFrame", "background"))
    assert str(style.lookup("Update.TLabel", "background")) == band
    rgb = [int(c[i:i + 2], 16) for c in (band, p["bg"]) for i in (1, 3, 5)]
    assert max(abs(a - b) for a, b in zip(rgb[:3], rgb[3:])) >= 0x60, (look, band)
    assert len(set(rgb[:3])) > 1, (look, band)          # a colour, never another grey
    assert theme.contrast(str(style.lookup("Update.TLabel", "foreground")), band) >= 4.5


def test_contrast_is_wcag_s():
    assert round(theme.contrast("#000000", "#ffffff"), 1) == 21.0
    assert theme.contrast("#777777", "#777777") == 1.0
    assert theme.readable_on("#0a64c8") == "#ffffff" and theme.readable_on("#5a9fd4") == "#1a1a1a"


# --- lists: the menu, several rows, a first row ------------------------------------------------

def test_shift_f10_shows_the_row_s_menu_where_the_keyboard_is(root, monkeypatch):
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    tree, iids = _list(root)
    rows = []
    menu = tk.Menu(tree, tearoff=False)

    def page_menu(e):
        rows.append(tree.identify_row(e.y))
        menu.delete(0, "end")
        menu.add_command(label="Rename...")
        widgets.popup(menu, e.x_root, e.y_root)
    tree.bind(widgets.right_buttons(tree)[0], page_menu)
    tree.focus(iids[2])
    assert _run(tree, widgets.COPY_TAG, "<Shift-F10>") == "break"     # down: nothing yet
    _settle(root)
    assert shown == []
    assert _run(tree, widgets.COPY_TAG, "<KeyRelease-F10>") == "break"
    _settle(root)
    assert rows == [iids[2]] and shown == [menu]
    assert tree.selection() == (iids[2],)
    labels = [str(menu.entrycget(i, "label")) for i in range(menu.index("end") + 1)
              if menu.type(i) == "command"]
    assert labels == ["Rename...", widgets.COPY_TEXT]


def test_the_menu_key_too_and_a_list_with_no_menu_gets_copy_text(root, monkeypatch):
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    tree, iids = _list(root)
    tree.focus(iids[1])
    if tree.bind_class(widgets.COPY_TAG, "<App>"):
        _run(tree, widgets.COPY_TAG, "<App>")
        _run(tree, widgets.COPY_TAG, "<KeyRelease-App>")
    else:
        _run(tree, widgets.COPY_TAG, "<Shift-F10>")
        _run(tree, widgets.COPY_TAG, "<KeyRelease-F10>")
    _settle(root)
    assert len(shown) == 1 and str(shown[0].entrycget(0, "label")) == widgets.COPY_TEXT


def test_shift_and_the_arrows_select_several_rows(root):
    tree, iids = _list(root)
    tree.selection_set(iids[1])
    tree.focus(iids[1])
    _run(tree, "Treeview", "<Shift-Down>")
    _run(tree, "Treeview", "<Shift-Down>")
    assert tree.selection() == tuple(iids[1:4]) and tree.focus() == iids[3]
    _run(tree, "Treeview", "<Shift-Up>")                   # back towards the first: fewer
    assert tree.selection() == tuple(iids[1:3])
    _run(tree, "Treeview", "<Shift-Up>")
    _run(tree, "Treeview", "<Shift-Up>")                   # past the first: the other way
    assert tree.selection() == tuple(iids[0:2])


def test_ctrl_and_the_arrows_move_the_mark_and_ctrl_space_adds_its_row(root):
    tree, iids = _list(root)
    tree.selection_set(iids[0])
    tree.focus(iids[0])
    _run(tree, "Treeview", "<Control-Down>")
    _run(tree, "Treeview", "<Control-Down>")
    assert tree.selection() == (iids[0],) and tree.focus() == iids[2]
    _run(tree, "Treeview", "<Control-space>")
    assert set(tree.selection()) == {iids[0], iids[2]}
    _run(tree, "Treeview", "<Control-space>")              # again: taken off
    assert tree.selection() == (iids[0],)


def test_a_list_of_one_row_at_a_time_moves_with_shift_as_without(root):
    tree, iids = _list(root)
    tree.configure(selectmode="browse")
    tree.selection_set(iids[0])
    tree.focus(iids[0])
    _run(tree, "Treeview", "<Shift-Down>")
    assert tree.selection() == (iids[1],)


def test_the_keyboard_coming_to_a_list_marks_its_first_row(root):
    tree, iids = _list(root)
    assert tree.focus() == ""
    _run(tree, widgets.COPY_TAG, "<FocusIn>")
    assert tree.focus() == iids[0] and tree.selection() == ()


# --- the selection over a label: Escape and the keyboard back ---------------------------------

def test_escape_drops_the_words_selected_only_and_the_keyboard_goes_back(root):
    widgets.selectable_labels(root)
    entry = ttk.Entry(root)
    entry.pack()
    label = ttk.Label(root, text="A note to copy a piece of")
    label.pack(anchor="w")
    root.update()
    entry.focus_force()
    root.update()
    closed = []
    root.bind("<Escape>", lambda e: closed.append(e))
    y = label.winfo_height() // 2
    label.event_generate("<ButtonPress-1>", x=2, y=y)
    label.event_generate("<B1-Motion>", x=40, y=y)
    label.event_generate("<B1-Motion>", x=80, y=y)
    label.event_generate("<ButtonRelease-1>", x=80, y=y)
    root.update()
    words = widgets.selected_words()
    assert words is not None
    assert fire(words, "<Escape>") == "break"              # the window's own Escape: not run
    root.update()
    assert widgets.selected_words() is None and closed == []
    assert str(entry.tk.call("focus", "-lastfor", entry)) == str(entry)


# --- views that scroll, Enter in a window ------------------------------------------------------

def test_a_control_given_the_keyboard_below_the_view_is_scrolled_into_it(root):
    app_like = SimpleNamespace(paint=lambda widget, **_k: widget)
    view = scrolling.Scrolled(root, app_like)
    view.pack(fill="both", expand=True)
    buttons = [ttk.Button(view.inner, text=f"Button {i}") for i in range(40)]
    for b in buttons:
        b.pack(anchor="w")
    root.update()
    assert float(view.canvas.yview()[0]) == 0.0
    scrolling._focused(SimpleNamespace(widget=buttons[-1]))
    assert float(view.canvas.yview()[1]) == pytest.approx(1.0, abs=0.02)


def test_enter_answers_with_the_button_that_has_the_keyboard_else_the_default(root):
    win = tk.Toplevel(root)
    done = []
    entry = ttk.Entry(win)
    entry.pack()
    ok = ttk.Button(win, text="Change", command=lambda: done.append("change"))
    cancel = ttk.Button(win, text="Cancel", command=lambda: done.append("cancel"))
    ok.pack()
    cancel.pack()
    widgets.enter_answers(win, ok)
    root.update()
    win.focus_get = lambda: entry                       # in the field: the default
    assert fire(win, "<Return>") == "break"
    win.focus_get = lambda: cancel                      # on a button: that one
    fire(win, "<Return>")
    assert done == ["change", "cancel"]


# --- cards -------------------------------------------------------------------------------------

def test_a_card_the_keyboard_reaches_chooses_opens_and_shows_its_menu(root, monkeypatch):
    grid = ttk.Frame(root)
    grid.pack()
    chosen, opened, menus = [], [], []
    rings = []
    for n in range(4):
        ring = tk.Frame(grid, highlightthickness=3)
        ring.grid(row=n // 2, column=n % 2)
        card = ttk.Frame(ring, width=60, height=40)
        card.pack()
        card.bind(widgets.right_buttons(card)[0], lambda e, k=n: menus.append(k))
        widgets.card_keys(ring, card, lambda k=n: chosen.append(k), lambda k=n: opened.append(k))
        rings.append(ring)
    root.update()
    assert all(str(r.cget("takefocus")) == "1" for r in rings)
    fire(rings[0], "<FocusIn>")
    fire(rings[0], "<Return>")
    fire(rings[0], "<Shift-F10>")
    fire(rings[0], "<KeyRelease-F10>")
    _settle(root)
    assert chosen == [0] and opened == [0] and menus == [0]

    def keyboard_on():
        return str(root.tk.call("focus", "-lastfor", root))
    widgets._card_beside(rings[0], 0, 1)                    # Right: the next card
    assert keyboard_on() == str(rings[1])
    widgets._card_beside(rings[1], 1, 0)                    # Down: the card under it
    assert keyboard_on() == str(rings[3])
    widgets._card_beside(rings[3], 0, -1)                   # Left
    assert keyboard_on() == str(rings[2])


def test_the_ship_slots_cards_take_the_keys(app):  # noqa: F811
    page = app.show("shipslots")
    app.update()
    slot, ring = next(iter(page.rings.items()))
    assert str(ring.cget("takefocus")) == "1"
    fire(ring, "<FocusIn>")
    assert page.selected == slot


# --- the page list -----------------------------------------------------------------------------

def test_the_page_list_from_the_keyboard(app):  # noqa: F811
    b = app.nav_buttons["history"]
    assert str(b.cget("takefocus")) == "1" and int(str(b.cget("highlightthickness"))) >= 1
    fire(b, "<Return>")
    app.update()
    assert app.current == "history"
    assert fire(b, "<Down>") == "break"
    assert str(app.nav_buttons["history"].cget("highlightbackground")) == app.p["nav_sel"]
    assert theme.contrast(str(b.cget("highlightcolor")), app.p["nav_bg"]) >= 3


# --- the Inventories grid ----------------------------------------------------------------------

def test_the_inventories_grid_by_keys(app, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    page = app.show("inventories")
    app.update()
    if page.container is None:
        page.containers.selection_set(page.containers.get_children()[0])
        page._on_container()
        app.update()
    assert page.container is not None
    page.key_move(1, 0)                                     # none picked: the first slot
    first = page._picked
    assert first is not None and page.picked_cells() == {first}
    page.key_move(1, 0, how="more")
    assert len(page.picked_cells()) == 2
    page.key_move(1, 0)
    assert len(page.picked_cells()) == 1
    here = page._picked
    page.key_move(1, 0, how="keep")                         # moved: the first stays picked
    there = page._picked
    assert there != here and page.picked_cells() == {here, there}
    page.key_toggle()                                       # the one there picked as well
    assert there in page.picks
    page.key_toggle()                                       # and let go
    assert there not in page.picks
    from nms_savecraft.gui import pages_inventory
    at = []
    monkeypatch.setattr(pages_inventory, "open_menu_at",
                        lambda widget, x, y: at.append((widget, x, y)) or "break")
    assert page.key_menu() == "break"
    (widget, x, y), = at
    assert widget is page.canvas
    step = page.cell + pages_inventory.GAP
    cell = (int(page.canvas.canvasx(x)) // step, int(page.canvas.canvasy(y)) // step)
    assert cell == page._picked                             # the right-click lands on it
    page._context(SimpleNamespace(x=x, y=y, x_root=10, y_root=10, state=0))
    assert shown, "the slot's menu"


# --- boxes -------------------------------------------------------------------------------------

def test_a_box_s_buttons_are_made_as_they_read(app):  # noqa: F811
    order = []

    def look(win):
        row = win.buttons["yes"].master
        order.extend(str(b.cget("text")) for b in row.winfo_children())
        win.buttons["cancel"].invoke()
    _with_box(app, lambda: REAL["askyesnocancel"]("Copy outfit", "Keep it?", parent=app,
                                                   yes="Keep it first", no="Replace it",
                                                   cancel="Cancel"), look)
    assert order == ["Keep it first", "Replace it", "Cancel"]   # Tab goes as they read


def test_words_taller_than_the_screen_scroll(app):  # noqa: F811
    seen = {}

    def look(win):
        seen["text"] = isinstance(win.words, tk.Text)
        win.buttons["ok"].invoke()
    long = " ".join(["A sentence of a long message that a large text size makes taller."] * 25)
    big = tkfont.nametofont("TkDefaultFont")
    size = big.cget("size")
    try:
        big.configure(size=size * 4)
        _with_box(app, lambda: REAL["showinfo"]("Long", long, parent=app), look)
    finally:
        big.configure(size=size)
    assert seen["text"]


def test_with_a_screen_reader_or_high_contrast_a_box_is_windows_own(monkeypatch, root):
    asked = []
    monkeypatch.setattr(messagebox, "assisted", lambda: True)
    monkeypatch.setattr(windows_boxes, "askyesnocancel",
                        lambda title, words, **k: asked.append((title, words, k)) or None)
    monkeypatch.setattr(windows_boxes, "showerror",
                        lambda title, words, **k: asked.append((title, words, k)) or "ok")
    got = REAL["askyesnocancel"]("Delete from storage", "Delete it?", parent=root, default="no",
                                 yes="Delete it", no="Keep it", cancel="Cancel")
    assert got is None                                      # Cancel, as Savecraft's box says it
    title, words, k = asked[0]
    # titled as Savecraft's own; its buttons say Yes and No, so the words say what each does
    assert title == "NMS Savecraft - Delete from storage"
    assert words.startswith("Delete from storage")
    assert words.endswith("Yes: delete it.\nNo: keep it.")     # Cancel says it already
    assert k["default"] == "no"
    assert REAL["showerror"]("Something went wrong", "Oops.", parent=root) == messagebox.OK


def test_assisted_reads_windows_settings():
    assert messagebox.assisted() in (True, False)
