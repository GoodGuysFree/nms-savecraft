"""Words in the app can be selected and copied (more places allow text selection
and copy-paste, to copy pieces to refer to): a list's rows as text (Copy text on its right-click menu, Ctrl+Shift+C, Ctrl+C
where the page gives Ctrl+C no other job), and a label's words, a dialog's too, selected with
the mouse and copied with Ctrl+C, the label looking as it did. Made-up rows and saves only."""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import pytest

from nms_savecraft.gui import messagebox, theme, widgets

from .test_dialog_titles import REAL, _with_box  # the boxes as made before tests stub them
from .test_gui import app, fire, world  # noqa: F401 - the fixtures

LONG = "A very long name of a starship that the column cuts short (25)"
TAB, NL = "\t", "\n"


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.geometry("500x400+0+0")
    theme.apply(r, "light")
    r.f = theme.fonts(r)
    widgets.selectable_labels(r)
    yield r
    widgets.drop_cover()
    r.destroy()


def _list(root, rows=((LONG, "S1", "Fighter"), ("Short", "S2", "Hauler"))):
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 80), ("where", "Save", 60),
                                               ("type", "Type", 60)])
    iids = [tree.insert("", "end", values=row) for row in rows]
    frame.pack(fill="both", expand=True)
    root.update()
    return tree, iids


def _clip(widget) -> str:
    return widget.clipboard_get()


def _key(tree, sequence):
    """Ctrl+C and the like on ``tree``, run as its keys' bind tag runs them (a test window has
    no keyboard focus, so a key generated never arrives)."""
    command = re.search(r"\[(\S+)", tree.bind_class(widgets.COPY_TAG, sequence)).group(1)
    fields = ["0"] * 19
    fields[14] = str(tree)
    return tree.tk.call(command, *fields)


# --- a list's rows as text ---------------------------------------------------------------------

def test_the_rows_selected_are_text_a_line_a_row_their_columns_apart_by_tabs(root):
    tree, (long, short) = _list(root)
    assert tree.text_fit._item(long, "values")[0].endswith(widgets.ELLIPSIS)   # shown cut
    tree.selection_set(short, long)
    assert widgets.rows_text(tree) == TAB.join((LONG, "S1", "Fighter")) + NL + \
        TAB.join(("Short", "S2", "Hauler"))


def test_only_the_columns_shown_in_the_order_shown(root):
    tree, (long, _short) = _list(root)
    tree["displaycolumns"] = ("type", "name")
    tree.selection_set(long)
    assert widgets.rows_text(tree) == "Fighter" + TAB + LONG


def test_a_tree_s_own_words_come_first_and_a_cell_stays_on_its_line(root):
    tree = ttk.Treeview(root, columns=("value",), show="tree headings")
    tree.pack()
    top = tree.insert("", "end", text="Name", values=("two" + NL + "lines" + TAB + "and a tab",),
                      open=True)
    tree.selection_set(top)
    assert widgets.rows_text(tree) == "Name" + TAB + "two lines and a tab"


def test_ctrl_shift_c_copies_them(root):
    tree, (long, _short) = _list(root)
    tree.selection_set(long)
    root.clipboard_clear()
    assert _key(tree, "<Control-Shift-C>") == "break"
    assert _clip(root) == TAB.join((LONG, "S1", "Fighter"))


def test_ctrl_c_copies_them_where_it_has_no_other_job(root):
    tree, (_long, short) = _list(root)
    tree.selection_set(short)
    root.clipboard_clear()
    assert _key(tree, "<Control-c>") == "break"
    assert _clip(root) == TAB.join(("Short", "S2", "Hauler"))


def test_ctrl_c_is_left_to_a_page_that_copies_its_own_things(root):
    """Assets copies the assets selected with Ctrl+C, Inventories the stacks picked: the key
    goes on to the page; Ctrl+Shift+C still copies the text, and goes no further."""
    tree, (_long, short) = _list(root)
    widgets.copies_rows(tree, ctrl_c=False)
    tree.selection_set(short)
    root.clipboard_clear()
    root.clipboard_append("the page's")
    assert _key(tree, "<Control-c>") in ("", "None", None)    # not "break": the page's turn
    assert _clip(root) == "the page's"
    assert _key(tree, "<Control-Shift-C>") == "break"
    assert _clip(root) == TAB.join(("Short", "S2", "Hauler"))
    tags = tree.bindtags()
    assert tags.index(widgets.COPY_TAG) < tags.index(str(tree)) < tags.index(widgets.COPY_MENU_TAG)
    assert tags[0] == widgets.FIT_TAG


def _menus(monkeypatch) -> list:
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    return shown


def _labels(menu) -> list[str]:
    end = menu.index("end")
    return [] if end is None else [str(menu.entrycget(i, "label")) if menu.type(i) == "command"
                                   else "---" for i in range(end + 1)]


def _right_click(tree, iid):
    box = tree.bbox(iid)
    tree.event_generate(widgets.right_buttons(tree)[0], x=box[0] + 5, y=box[1] + 3, rootx=10,
                        rooty=10)
    tree.update()


def test_a_list_s_own_menu_ends_with_copy_text(root, monkeypatch):
    shown = _menus(monkeypatch)
    tree, (long, short) = _list(root)
    menu = tk.Menu(tree, tearoff=False)

    def page_menu(e):
        menu.delete(0, "end")
        tree.selection_set(tree.identify_row(e.y))
        menu.add_command(label="Rename...")
        widgets.popup(menu, e.x_root, e.y_root)
    tree.bind(widgets.right_buttons(tree)[0], page_menu)
    _right_click(tree, short)
    assert shown == [menu]
    assert _labels(menu) == ["Rename...", "---", widgets.COPY_TEXT]
    assert str(menu.entrycget(2, "accelerator")) == widgets.key_words(tree, widgets.COPY_KEYS)
    root.clipboard_clear()
    menu.invoke(2)
    assert _clip(root) == TAB.join(("Short", "S2", "Hauler"))
    _right_click(tree, long)                        # made again: one Copy text
    assert _labels(menu) == ["Rename...", "---", widgets.COPY_TEXT]


def test_a_list_with_no_menu_of_its_own_gets_one_of_copy_text(root, monkeypatch):
    shown = _menus(monkeypatch)
    tree, (long, _short) = _list(root)
    _right_click(tree, long)
    assert len(shown) == 1 and _labels(shown[0]) == [widgets.COPY_TEXT]
    assert tree.selection() == (long,)              # the row right-clicked
    tree.event_generate(widgets.right_buttons(tree)[0], x=5, y=tree.winfo_height() - 3,
                        rootx=10, rooty=10)
    tree.update()
    assert len(shown) == 1                          # past the rows: none


def test_another_menu_later_is_not_a_list_s(root, monkeypatch):
    _menus(monkeypatch)
    tree, (long, _short) = _list(root)
    # a page that shows nothing and stops it
    tree.bind(widgets.right_buttons(tree)[0], lambda e: "break")
    _right_click(tree, long)
    root.update()
    other = tk.Menu(root, tearoff=False)
    other.add_command(label="Card action")
    widgets.popup(other, 0, 0)
    assert _labels(other) == ["Card action"]


# --- a label's words ---------------------------------------------------------------------------

def _drag(label, x0, x1, y=None):
    y = label.winfo_height() // 2 if y is None else y
    label.event_generate("<ButtonPress-1>", x=x0, y=y)
    label.event_generate("<B1-Motion>", x=(x0 + x1) // 2, y=y)
    label.event_generate("<B1-Motion>", x=x1, y=y)
    label.event_generate("<ButtonRelease-1>", x=x1, y=y)
    label.update()
    return widgets.selected_words()


def _label(root, text="Steam slot 3: the line to copy from", **kw):
    label = ttk.Label(root, text=text, **kw)
    label.pack(anchor="w")
    root.update()
    return label


def test_a_drag_over_a_label_selects_its_words_and_ctrl_c_copies_them(root):
    label = _label(root)
    words = _drag(label, 2, label.winfo_width() - 2)
    assert words is not None and words.get("1.0", "end-1c") == str(label.cget("text"))
    assert str(words.tk.call("focus", "-lastfor", words)) == str(words)   # Ctrl+C reaches it
    picked = words.get("sel.first", "sel.last")
    assert len(picked) >= len(str(label.cget("text"))) - 2
    root.clipboard_clear()
    words.event_generate("<<Copy>>")
    assert _clip(root) == picked


def test_a_piece_of_it(root):
    label = _label(root)
    words = _drag(label, 2, label.winfo_width() // 3)
    picked = words.get("sel.first", "sel.last")
    assert picked and str(label.cget("text")).startswith(picked) and len(picked) < 20


def test_the_words_over_it_look_as_the_label_does(root):
    label = _label(root, text="A muted note that wraps at its width, over a few lines here",
                   style="Muted.TLabel", wraplength=150, justify="left")
    words = _drag(label, 2, 40)
    p = theme.PALETTES["light"]
    assert str(words.cget("foreground")) == p["muted"] and str(words.cget("background")) == p["bg"]
    assert str(words.cget("wrap")) == "word"
    assert words.winfo_width() == label.winfo_width()
    assert words.winfo_height() == label.winfo_height()
    lines = words.count("1.0", "end", "displaylines")
    assert (lines[0] if isinstance(lines, tuple) else lines) >= 3


def test_a_double_click_selects_a_word(root):
    label = _label(root, text="first second third")
    second = tkfont.nametofont("TkDefaultFont").measure("first sec") + 2
    y = label.winfo_height() // 2
    for at in (5000, 5100):                         # two clicks within the double-click time
        label.event_generate("<ButtonPress-1>", x=second, y=y, time=at)
        label.event_generate("<ButtonRelease-1>", x=second, y=y, time=at + 5)
    label.update()
    words = widgets.selected_words()
    assert words is not None and words.get("sel.first", "sel.last") == "second"


def test_the_selection_goes_with_a_press_elsewhere(root):
    label = _label(root)
    entry = ttk.Entry(root)
    entry.pack()
    root.update()
    words = _drag(label, 2, 60)
    assert words is not None
    entry.event_generate("<ButtonPress-1>", x=2, y=2)
    root.update()
    assert not words.winfo_exists() and widgets.selected_words() is None


def test_a_status_line_that_changes_drops_its_old_words(root):
    said = tk.StringVar(root, value="Reading saves...")
    label = _label(root, text="", textvariable=said, style="Status.TLabel")
    words = _drag(label, 2, 40)
    assert words.get("1.0", "end-1c") == "Reading saves..."
    said.set("Ready.")
    root.after(400)
    root.update()
    assert not words.winfo_exists()


def test_not_a_page_title_a_picture_nor_a_label_that_drags(root):
    title = _label(root, text="Assets", font=root.f["title"])
    assert not widgets.can_select(title)
    image = tk.PhotoImage(master=root, width=8, height=8)
    pictured = _label(root, text="x", image=image, compound="left")
    assert not widgets.can_select(pictured)
    card = _label(root, text="Swift, a fighter")
    card.bind("<B1-Motion>", lambda e: None)       # a card dragged to another slot
    assert not widgets.can_select(card)
    assert _drag(card, 2, 60) is None
    assert widgets.can_select(_label(root, text="A note"))


def test_the_i_beam_over_words_that_can_be_selected(root):
    label = _label(root)
    label.event_generate("<Enter>", x=2, y=2)
    assert str(label.cget("cursor")) == "xterm"
    label.event_generate("<Leave>", x=2, y=2)
    assert str(label.cget("cursor")) == ""         # off the words: the window's pointer


def test_the_busy_and_the_drag_pointers_win_over_the_i_beam(root):
    """The busy pointer (on the window) and Ship slots' drag pointer (on
    the page) used to show as an I-beam over the labels."""
    page = ttk.Frame(root)
    page.pack(fill="both")
    label = ttk.Label(page, text="A note on the page")
    label.pack(anchor="w")
    root.update()
    page.configure(cursor="fleur")                  # a card being dragged
    label.event_generate("<Enter>", x=2, y=2)
    assert str(label.cget("cursor")) == ""
    page.configure(cursor="")
    label.event_generate("<Motion>", x=3, y=2)
    assert str(label.cget("cursor")) == "xterm"
    root.configure(cursor="watch")                  # busy, while the mouse is on it
    label.event_generate("<Motion>", x=4, y=2)
    assert str(label.cget("cursor")) == ""


def _three_clicks(label, x, y, at):
    """A triple-click as the mouse makes it: Tk counts clicks per window, and the second puts
    the words over the label, so the third reaches the words."""
    for t in (at, at + 100):
        label.event_generate("<ButtonPress-1>", x=x, y=y, time=t)
        label.event_generate("<ButtonRelease-1>", x=x, y=y, time=t + 5)
    label.update()
    words = widgets.selected_words()
    assert words is not None and words.get("sel.first", "sel.last") == "second"
    words.event_generate("<ButtonPress-1>", x=x, y=y, time=at + 200)
    words.event_generate("<ButtonRelease-1>", x=x, y=y, time=at + 205)
    words.update()
    return words


def test_three_clicks_select_all_the_words(root):
    """The third click used to clear the word the second one selected."""
    label = _label(root, text="first second third")
    second = tkfont.nametofont("TkDefaultFont").measure("first sec") + 2
    words = _three_clicks(label, second, label.winfo_height() // 2, 7000)
    assert widgets.selected_words() is words
    assert words.get("sel.first", "sel.last") == "first second third"


def test_a_click_on_the_words_later_is_one_click(root):
    label = _label(root, text="first second third")
    second = tkfont.nametofont("TkDefaultFont").measure("first sec") + 2
    y = label.winfo_height() // 2
    for t in (8000, 8100):
        label.event_generate("<ButtonPress-1>", x=second, y=y, time=t)
        label.event_generate("<ButtonRelease-1>", x=second, y=y, time=t + 5)
    label.update()
    words = widgets.selected_words()
    words.event_generate("<ButtonPress-1>", x=second, y=y, time=9500)     # too late
    words.update()
    assert not words.tag_ranges("sel")              # the text's own click: none selected


def test_a_page_s_keys_still_work_over_selected_words(root):
    """Ctrl+V or Del right after selecting a label's words used to do nothing on
    Ship slots and Inventories (they saw a text box). The words keep Ctrl+C and Ctrl+A."""
    label = _label(root)
    words = _drag(label, 2, 60)
    assert not widgets.types_in(words)              # the page's Ctrl+V and Del go on
    picked = words.get("sel.first", "sel.last")
    root.clipboard_clear()
    root.clipboard_append("assets")
    assert fire(words, "<Control-c>") == "break"    # only the words: not the page's copy
    assert _clip(root) == picked
    assert fire(words, "<Control-a>") == "break"
    assert words.get("sel.first", "sel.last") == str(label.cget("text"))


def test_words_selected_go_when_the_label_is_laid_out_again(root):
    """A window resized while words were selected used to leave them wrapped at
    the old width over the label."""
    label = _label(root, text="A note that wraps at its width, over a few lines here and there",
                   wraplength=200, justify="left")
    words = _drag(label, 2, 60)
    label.configure(wraplength=120)                 # the window narrower: wrapped again
    root.update()
    root.after(400)
    root.update()
    assert not words.winfo_exists() and widgets.selected_words() is None


# --- dialogs -----------------------------------------------------------------------------------

def test_a_box_closed_with_its_words_selected_leaves_no_error(app):  # noqa: F811
    """The words' 300 ms look was the words' own, so a box closed with
    Enter after its words were selected raised "invalid command name" (Tk's Application Error
    window) once the look came due."""
    errors = []
    app.tk.createcommand("bgerror", lambda *args: errors.append(args))
    try:
        def act(win):
            win.update()
            words = _drag(win.words, 2, 80)
            assert words is not None
            fire(win, "<Return>")                   # OK, with no click
        _with_box(app, lambda: REAL["showinfo"]("Copied", "Words selected, then Enter.",
                                                parent=app), act)
        app.after(450)
        app.update()
        app.after(400)
        app.update()
        assert errors == [] and widgets.selected_words() is None
    finally:
        app.tk.deletecommand("bgerror")

def test_a_message_box_s_words_are_selected_and_copied(app):  # noqa: F811
    seen = {}

    def act(win):
        win.update()
        app.clipboard_clear()
        fire(win, "<Control-c>")                    # nothing selected: title and words
        seen["all"] = app.clipboard_get()
        words = _drag(win.words, 2, 80)
        seen["picked"] = words.get("sel.first", "sel.last") if words is not None else ""
        fire(win, "<Control-c>")                    # what is selected
        seen["clip"] = app.clipboard_get()
        win.buttons[messagebox.OK].invoke()
    _with_box(app, lambda: REAL["showinfo"]("Copied", "The words of the box, selected with "
                                            "the mouse.", parent=app), act)
    assert seen["all"] == "Copied" + NL + NL + "The words of the box, selected with the mouse."
    assert seen["picked"] and seen["clip"] == seen["picked"]


# --- the app -----------------------------------------------------------------------------------

def test_the_app_s_lists_and_labels(app):  # noqa: F811
    """A sample of the pages: every list copies its rows, a note's words select; Assets',
    Inventories' Ctrl+C stays theirs; Saves' copies its rows (Ctrl+V pastes a save's clip)."""
    for key in ("assets", "saves", "history", "changes", "rewards", "storage", "items",
                "inventories"):
        page = app.show(key)
        app.update()
        trees = [w for w in _all(page) if isinstance(w, ttk.Treeview)]
        assert trees and all(widgets.COPY_TAG in t.bindtags() for t in trees), key
    app.set_status("Ready.")
    assert not app.pages["assets"].tree.copies_ctrl_c
    assert not app.pages["inventories"].containers.copies_ctrl_c
    assert app.pages["saves"].tree.copies_ctrl_c
    assert widgets.can_select(app.status_label)
    assert widgets.can_select(app.pages["assets"].count)


def _all(w):
    yield w
    for c in w.winfo_children():
        yield from _all(c)
