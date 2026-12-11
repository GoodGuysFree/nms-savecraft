"""Every dialog has a bold, larger title line of its own (each dialog's own title, such
as "Copy to another save", not the generic "NMS Savecraft"). Savecraft draws its own message
boxes for it: Windows' own cannot show bold words."""
from __future__ import annotations

import ast
import pathlib
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from nms_savecraft.gui import messagebox as mb

from .test_gui import app, fire, world  # noqa: F401 - the fixtures

#: The real boxes, kept before the tests' guard (conftest) answers them in every test.
REAL = {name: getattr(mb, name) for name in ("showinfo", "showerror", "askyesno", "askokcancel",
                                              "askyesnocancel", "askstring", "askinteger")}
GUI = pathlib.Path(__file__).resolve().parents[1] / "src" / "nms_savecraft" / "gui"
GENERIC = {"TITLE", "actions.TITLE", "'NMS Savecraft'", '"NMS Savecraft"',
           # they name the problem, not the command
           "\"Can't read that save\"", '"Before this change"'}
PICKERS = {"choose", "choose_many", "ask_save"}


def _calls():
    for path in sorted(GUI.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Call):
                yield path.name, text, node


def _is_box(f) -> bool:
    """``messagebox.x(...)``, also through another module (``actions.messagebox.x``)."""
    if not isinstance(f, ast.Attribute) or f.attr in ("window_title", "action_words",
                                                       "heading", "window_heading"):
        return False                    # not a box: what titles or heads one
    receiver = f.value
    return isinstance(receiver, ast.Name) and receiver.id == "messagebox" or \
        isinstance(receiver, ast.Attribute) and receiver.attr == "messagebox"


def test_every_message_box_has_its_own_title():
    generic = []
    for name, text, node in _calls():
        if not _is_box(node.func):
            continue
        title = node.args[0] if node.args else next(
            (k.value for k in node.keywords if k.arg == "title"), None)
        if title is None or ast.get_source_segment(text, title) in GENERIC:
            generic.append(f"{name}:{node.lineno}")
    assert generic == []


def test_every_question_before_a_change_names_its_command():
    """Every change's question used to say "Before this change", whatever the
    command. confirm() is titled by its caller; a change's own question by its command or, when
    none is given, by the first words of what it does."""
    from nms_savecraft import edits
    from nms_savecraft.gui import actions
    untitled = []
    for name, _text, node in _calls():
        f = node.func
        called = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) \
            else ""
        if called == "confirm" and not any(k.arg == "title" for k in node.keywords):
            untitled.append(f"{name}:{node.lineno}")
    assert untitled == []
    for what, title in (("release companion 'Rex'", "Release companion"),
                        ("delete the ship Swift", "Delete the ship Swift"),
                        ("restore the authentication of Swift", "Restore the authentication"),
                        ("copy the freighter 'Ark' from Alpha", "Copy the freighter"),
                        ("edit frigate Tolvo: class", "Edit frigate Tolvo"),
                        ("", "Before this change")):
        assert actions.edit_title(edits.Edit(what, ())) == title


def test_every_list_to_pick_from_has_its_own_title():
    untitled = []
    for name, _text, node in _calls():
        f = node.func
        called = f.id if isinstance(f, ast.Name) else \
            f.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) \
            and f.value.id == "actions" else None
        local = name == "thinning.py" and isinstance(f, ast.Name)    # its own choose()
        if called in PICKERS and not local \
                and not any(k.arg == "title" for k in node.keywords):
            untitled.append(f"{name}:{node.lineno} {called}")
    assert untitled == []


def test_no_page_opens_a_box_of_windows_or_tk_s_own():
    """Savecraft's own boxes everywhere: no tkinter.messagebox nor simpledialog in the GUI."""
    tk_own = ("tkinter.messagebox", "tkinter.simpledialog")
    found = []
    for path in sorted(GUI.glob("*.py")):
        if path.name == "messagebox.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (
                    node.module == "tkinter"
                    and {a.name for a in node.names} & {"messagebox", "simpledialog"}
                    or node.module in tk_own):
                found.append(f"{path.name}:{node.lineno}")
            if isinstance(node, ast.Import) and any(a.name in tk_own for a in node.names):
                found.append(f"{path.name}:{node.lineno}")
            if isinstance(node, ast.Attribute) and node.attr in ("messagebox", "simpledialog") \
                    and isinstance(node.value, ast.Name) and node.value.id in ("tk", "tkinter"):
                found.append(f"{path.name}:{node.lineno}")
    assert found == []


def _boxes(app):
    """Every box open, over the main window or over another window."""
    found, todo = [], list(app.winfo_children())
    while todo:
        w = todo.pop(0)
        todo.extend(w.winfo_children())
        if isinstance(w, tk.Toplevel) and w.winfo_exists() and hasattr(w, "heading"):
            found.append(w)
    return found


def _with_box(app, call, act):
    """Run ``call`` (which waits on a box) and ``act`` on the box once it is open: what the
    box showed, and its answer."""
    seen: dict = {}

    def look() -> None:
        boxes = _boxes(app)
        if not boxes:
            app.after(20, look)
            return
        win = boxes[-1]
        line = win.heading
        actual = tkfont.Font(font=line.cget("font")).actual()
        seen.update(win=win, title=win.title(), heading=line.cget("text"), font=actual,
                    colour=str(line.cget("foreground")),
                    words=win.words.cget("text") if isinstance(win.words, tk.Misc)
                    and win.words.winfo_class() == "TLabel" else None)
        act(win)

    def stuck() -> None:                # a box left open fails the test, never hangs it
        for win in _boxes(app):
            seen["stuck"] = True
            win.destroy()
    app.after(30, look)
    guard = app.after(8000, stuck)
    seen["answer"] = call()
    app.after_cancel(guard)
    assert "stuck" not in seen, "the box stayed open"
    return seen


def test_a_box_has_a_bold_larger_title_line_and_the_app_s_name_on_top(app):
    seen = _with_box(app, lambda: REAL["showinfo"]("Copy to another save", "It was copied.",
                                                   parent=app),
                     lambda win: win.buttons["ok"].invoke())
    assert seen["answer"] == "ok"
    # the title bar says what the box is
    assert seen["title"] == "NMS Savecraft - Copy to another save"
    assert seen["heading"] == "Copy to another save" and seen["words"] == "It was copied."
    base = tkfont.nametofont("TkDefaultFont").actual()
    assert seen["font"]["weight"] == "bold"
    assert abs(seen["font"]["size"]) > abs(base["size"])
    assert not seen["win"].winfo_exists()


def test_a_question_answers_as_windows_boxes_did(app):
    yes = _with_box(app, lambda: REAL["askyesno"]("Remove", "Remove it?", parent=app),
                    lambda win: win.buttons["yes"].invoke())
    no = _with_box(app, lambda: REAL["askyesno"]("Remove", "Remove it?", parent=app),
                   lambda win: win.buttons["no"].invoke())
    esc = _with_box(app, lambda: REAL["askyesno"]("Remove", "Remove it?", parent=app),
                    lambda win: fire(win, "<Escape>"))
    assert (yes["answer"], no["answer"], esc["answer"]) == (True, False, False)
    closed = _with_box(app, lambda: REAL["askyesnocancel"]("Copy outfit", "Keep it?", parent=app),
                       lambda win: win.tk.call(win.protocol("WM_DELETE_WINDOW")))
    kept = _with_box(app, lambda: REAL["askyesnocancel"]("Copy outfit", "Keep it?", parent=app),
                     lambda win: win.buttons["yes"].invoke())
    assert closed["answer"] is None and kept["answer"] is True
    # Enter takes the default: here Cancel
    enter = _with_box(app, lambda: REAL["askokcancel"]("Duplicate", "Go?", default=mb.CANCEL,
                                                       parent=app),
                      lambda win: fire(win, "<Return>"))
    assert enter["answer"] is False


def test_the_buttons_read_left_to_right_as_asked(app):
    order: list = []

    def look(win):
        bar = win.buttons["yes"].master
        # packed from the left in this order (their x is 0 until the box is drawn, which a
        # loaded machine may not have done yet)
        order.extend(str(b.cget("text")) for b in bar.pack_slaves())
        win.buttons["cancel"].invoke()
    _with_box(app, lambda: REAL["askyesnocancel"]("Copy outfit", "Keep it?", parent=app,
                                                   yes="Keep it first", no="Replace it",
                                                   cancel="Cancel"), look)
    assert order == ["Keep it first", "Replace it", "Cancel"]


# --- window titles say more; buttons say what they do ----------------------------------------

ASKS = ("askyesno", "askokcancel", "askyesnocancel")


def test_every_question_s_buttons_say_what_they_do():
    """Each question names its buttons' words; none is a bare Yes or No (Cancel may stay
    Cancel, the word for doing nothing)."""
    bare, untold = [], []
    for name, text, node in _calls():
        f = node.func
        if not (isinstance(f, ast.Attribute) and f.attr in ASKS and _is_box(f)):
            continue
        words = {k.arg: k.value for k in node.keywords}
        needed = {"askyesno": ("yes", "no"), "askokcancel": ("ok", "cancel"),
                  "askyesnocancel": ("yes", "no", "cancel")}[f.attr]
        if any(n not in words for n in needed):
            untold.append(f"{name}:{node.lineno}")
        for arg, value in words.items():
            if arg in needed and isinstance(value, ast.Constant) \
                    and value.value in ("Yes", "No", "OK"):
                bare.append(f"{name}:{node.lineno} {arg}={value.value}")
    assert untold == [] and bare == []


def test_a_question_s_buttons_show_its_words_and_answer_as_before(app):
    seen = {}

    def look(win):
        seen["words"] = [str(win.buttons[c].cget("text")) for c in ("yes", "no")]
        seen["title"] = win.title()
        win.buttons["yes"].invoke()
    got = _with_box(app, lambda: REAL["askyesno"]("Delete from storage", "Delete it?",
                                                  yes="Delete for good", no="Keep it",
                                                  parent=app), look)
    assert got["answer"] is True
    assert seen == {"words": ["Delete for good", "Keep it"],
                    "title": "NMS Savecraft - Delete from storage"}
    # no words given: the title says what Yes does, and No is Cancel; Escape is still No
    plain = _with_box(app, lambda: REAL["askyesno"]("Clear the list...", "Clear it?",
                                                    parent=app),
                      lambda win: (seen.update(plain=[str(win.buttons[c].cget("text"))
                                                      for c in ("yes", "no")]),
                                   fire(win, "<Escape>")))
    assert seen["plain"] == ["Clear the list", "Cancel"] and plain["answer"] is False


def test_every_window_s_title_says_what_it_is():
    """Every window but the main one is titled "NMS Savecraft - <its title line>": set through
    messagebox.window_title, or by its title line (heading) while it says nothing more."""
    plain = []
    for name, text, node in _calls():
        if name == "app.py":
            continue                    # the main window keeps its own
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "title" and len(node.args) == 1 \
                and ast.get_source_segment(text, f.value) in ("win", "self"):
            arg = node.args[0]
            said = ast.get_source_segment(text, arg)
            wrapped = isinstance(arg, ast.Call) and getattr(arg.func, "attr", getattr(
                arg.func, "id", "")) == "window_title"
            if not wrapped and said not in ("TITLE", "APP_NAME", "messagebox.APP_NAME"):
                plain.append(f"{name}:{node.lineno} {said}")
    assert plain == []
    assert mb.window_title("Edit freighter") == "NMS Savecraft - Edit freighter"
    assert mb.window_title("Welcome to NMS Savecraft") == "Welcome to NMS Savecraft"
    assert mb.window_title("") == mb.window_title("NMS Savecraft") == "NMS Savecraft"


def test_a_window_is_titled_by_its_title_line(app):
    win = tk.Toplevel(app)
    try:
        win.title(mb.APP_NAME)
        mb.heading(win, app, "Copy a space station")
        assert win.title() == "NMS Savecraft - Copy a space station"
        mb.heading(win, app, "Another line")                # a title of its own stays
        assert win.title() == "NMS Savecraft - Copy a space station"
        on_page = ttk.Frame(app)                            # never the main window's
        mb.heading(on_page, app, "A page's line")
        assert "A page's line" not in app.title()
        on_page.destroy()
    finally:
        win.destroy()


def test_an_error_s_title_line_is_in_the_danger_colour(app):
    seen = _with_box(app, lambda: REAL["showerror"]("Something went wrong", "Oops.", parent=app),
                     lambda win: win.buttons["ok"].invoke())
    assert seen["colour"] == app.p["danger"]


def test_ctrl_c_copies_the_title_and_the_words(app):
    def copy(win):
        fire(win, "<Control-c>")
        win.buttons["ok"].invoke()
    _with_box(app, lambda: REAL["showinfo"]("Fetch back", "It came back.", parent=app), copy)
    assert app.clipboard_get() == "Fetch back\n\nIt came back."


def test_a_number_out_of_range_says_so_and_waits(app):
    said: list = []

    def type_in(win):
        win.field.delete(0, "end")
        win.field.insert(0, "0")
        win.buttons["ok"].invoke()
        said.append(win.winfo_exists())
        win.field.delete(0, "end")
        win.field.insert(0, "1,200")
        win.buttons["ok"].invoke()
    seen = _with_box(app, lambda: REAL["askinteger"]("Set amount", "Amount (1 to 9,999):",
                                                     initialvalue=5, minvalue=1, maxvalue=9999,
                                                     parent=app), type_in)
    assert said == [True] and seen["answer"] == 1200


def test_a_name_typed_comes_back_and_cancel_gives_none(app):
    def type_in(win):
        win.field.delete(0, "end")
        win.field.insert(0, "Heron")
        fire(win, "<Return>")
    named = _with_box(app, lambda: REAL["askstring"]("Rename", "New name:", initialvalue="Old",
                                                     parent=app), type_in)
    gone = _with_box(app, lambda: REAL["askstring"]("Rename", "New name:", parent=app),
                     lambda win: win.buttons["cancel"].invoke())
    assert named["heading"] == "Rename" and named["answer"] == "Heron"
    assert gone["answer"] is None


def test_very_long_words_scroll(app):
    words = "\n".join(f"- line {n}" for n in range(80))
    seen: dict = {}

    def look(win):
        seen["text"] = isinstance(win.words, tk.Text)
        win.buttons["ok"].invoke()
    _with_box(app, lambda: REAL["showinfo"]("Import from a file", words, parent=app), look)
    assert seen["text"] is True


def test_a_list_to_pick_from_has_its_title_line(app):
    from nms_savecraft.gui import actions
    seen: dict = {}

    def look() -> None:
        boxes = _boxes(app)
        if not boxes:
            app.after(20, look)
            return
        win = boxes[-1]
        seen["heading"] = win.heading.cget("text")
        seen["bold"] = tkfont.Font(font=win.heading.cget("font")).actual()["weight"]
        fire(win, "<Escape>")
    app.after(30, look)
    picked = actions.choose(app, app, "Copy it into which save?", ["Save 1", "Save 2"],
                            title="Copy to another save")
    assert picked is None
    assert seen == {"heading": "Copy to another save", "bold": "bold"}


def test_a_box_over_a_dialog_gives_its_grab_and_keyboard_back(app):
    """A box from a dialog that holds the grab (Traits' range box): the dialog stays modal once
    the box closes (Tk has one grab, and the box took it)."""
    dialog = tk.Toplevel(app)
    field = tk.Entry(dialog)
    field.pack()
    try:
        dialog.update()
        dialog.grab_set()
        dialog.update()
        seen = _with_box(app, lambda: REAL["showinfo"]("Traits", "From -1 to 1.", parent=dialog),
                         lambda win: win.buttons["ok"].invoke())
        assert seen["answer"] == "ok"
        assert app.grab_current() is dialog
    finally:
        dialog.destroy()


def test_a_warning_s_title_line_is_in_the_warning_colour(app):
    seen = _with_box(app, lambda: REAL["askokcancel"]("Older game version", "Go on?",
                                                      icon=mb.WARNING, parent=app),
                     lambda win: win.buttons["cancel"].invoke())
    assert seen["colour"] == app.p["warn"] and seen["answer"] is False


def test_back_and_forward_keys_in_a_box_leave_the_page_behind_it(app):
    """A mouse's back button over a question changed the page behind it."""
    from types import SimpleNamespace
    app.show("assets")
    app.show("credits")
    box = tk.Toplevel(app)
    try:
        assert app.go_back(SimpleNamespace(widget=box)) is None
        assert app.current == "credits"
        assert app.go_back(SimpleNamespace(widget=app)) == "break"
        assert app.current == "assets"
    finally:
        box.destroy()


PICKER_CALLS = ("choose", "choose_many", "ask_save")


def test_every_list_to_pick_from_says_what_its_button_does():
    """A list's button is not OK but
    what it does ("Copy here", "Take this look"); every call names its words."""
    from nms_savecraft.gui import actions
    untold = []
    for name, _text, node in _calls():
        f = node.func
        called = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) \
            else ""
        if called in PICKER_CALLS and any(k.arg == "title" for k in node.keywords) \
                and not any(k.arg == "ok" for k in node.keywords):
            untold.append(f"{name}:{node.lineno} {called}")
    assert untold == []
    assert actions.pick_words("Copy it into which save?") == "Copy here"
    assert actions.pick_words("Take the look of which ship?") == "Take this one"
    assert actions.pick_words("Which mission?") == "Choose this one"


def test_a_list_s_button_shows_its_words(app):
    from nms_savecraft.gui import actions
    seen: dict = {}

    def look() -> None:
        boxes = _boxes(app)
        if not boxes:
            app.after(20, look)
            return
        win = boxes[-1]
        todo, texts = [win], []
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if w.winfo_class() == "TButton":
                texts.append(str(w.cget("text")))
        seen["texts"] = sorted(texts)
        fire(win, "<Escape>")
    app.after(30, look)
    assert actions.choose(app, app, "Copy it into which save?", ["Save 1"],
                          title="Copy to another save", ok="Copy here") is None
    assert seen["texts"] == ["Cancel", "Copy here"]


def test_an_answer_that_cannot_be_given_now_is_greyed_with_its_reason(app):
    """A move of the vault without the core's move: its button greyed, the
    reason said under the buttons, the default the next answer."""
    seen = {}

    def look(win):
        seen.update(off=win.buttons["yes"].instate(["disabled"]),
                    note=str(win.off_note.cget("text")),
                    accent=str(win.buttons["no"].cget("style")))
        win.buttons["cancel"].invoke()
    got = _with_box(app, lambda: REAL["askyesnocancel"](
        "Choose vault folder", "Move or new?", parent=app, yes="Move my vault here",
        no="Start a new, empty vault", cancel="Cancel", default=mb.YES,
        off={mb.YES: "needs a newer NMS Save Vault core."}), look)
    assert got["answer"] is None
    assert seen == {"off": True, "note": "Move my vault here: needs a newer NMS Save Vault core.",
                    "accent": "Accent.TButton"}
