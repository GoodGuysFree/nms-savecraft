"""Savecraft's own message boxes, in place of Windows' ("all the
dialogs should have a single bold larger-font title line"; he chose each dialog's own title).

The same calls as ``tkinter.messagebox`` and ``tkinter.simpledialog``'s ``askstring`` and
``askinteger``, with the same answers: ``title`` is the bold line at the top of the window (the
window's own title bar says "NMS Savecraft - " and it), ``message`` the words under it; a
question's buttons say what they do (``yes=``, ``no=``...). They follow the
light or dark look, Enter answers with the button that has the keyboard (the default one as the
window opens), Escape and the window's X with Cancel, else No, else OK. Ctrl+C copies the title
and the words, as Windows' own boxes did; the words can be selected with the mouse too, and then
Ctrl+C copies what is selected."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox as windows_boxes
from tkinter import ttk

from .widgets import bind_letters, centre_over, px, selectable_labels, selected_words, with_command

#: The window's own title bar, on every box (the bold line inside names the box).
APP_NAME = "NMS Savecraft"
OK, CANCEL, YES, NO = "ok", "cancel", "yes", "no"
INFO, WARNING, ERROR, QUESTION = "info", "warning", "error", "question"
#: Each answer's button.
WORDS = {OK: "OK", CANCEL: "Cancel", YES: "Yes", NO: "No"}
#: The colour of the bold line, by the box's kind (the palette's keys).
HEADING_COLOUR = {ERROR: "danger", WARNING: "warn"}
#: Words longer than this many lines are shown in a box that scrolls.
SCROLL_LINES = 30


def window_title(text: str) -> str:
    """A dialog's own title bar: the app's name and what the dialog is, "NMS Savecraft -
    Delete from storage" (Window titles should be a bit more verbose); the
    words alone when they name the app already."""
    text = " ".join(str(text or "").split())
    if not text or text == APP_NAME:
        return APP_NAME
    return text if APP_NAME in text else f"{APP_NAME} - {text}"


def action_words(title: str) -> str:
    """What a question's own button says when its call gives no words: its title, the
    command ("Apply All Changes"), without the dots or the question mark."""
    return str(title or "").strip().rstrip("?.").strip() or WORDS[OK]


#: The button that opens a How-To video from a box (``watch=<link>``).
WATCH_HOW = "Watch how"


def showinfo(title: str, message: str = "", **options) -> str:
    """``watch``: a How-To video's link; the box gets Watch how beside OK, which opens it in
    the web browser (GGF 2026-12-31). OK is the answer either way."""
    link = options.pop("watch", None)
    if not link:
        return _box(title, message, INFO, (OK,), options)
    return watch_box(title, message, link, options)


def watch_box(title: str, message: str, link: str, options: dict) -> str:
    """An information box with Watch how beside OK: Watch how opens ``link`` in the web
    browser. OK is the answer either way."""
    if _box(title, message, INFO, (OK, YES), options,
            labels={OK: WORDS[OK], YES: WATCH_HOW}) == YES:
        from .pages_howto import open_link
        open_link(link)
    return OK


def showwarning(title: str, message: str = "", **options) -> str:
    return _box(title, message, WARNING, (OK,), options)


def showerror(title: str, message: str = "", **options) -> str:
    return _box(title, message, ERROR, (OK,), options)


# Buttons say what they do (Buttons should say what they do): each question
# names its answers ("Park in storage" / "Keep it"); the answers come back as they always did.

def askyesno(title: str, message: str = "", *, yes: str = "", no: str = "",
             **options) -> bool:
    """``yes``, ``no``: the buttons' words (else the title, and Cancel)."""
    labels = {YES: yes or action_words(title), NO: no or WORDS[CANCEL]}
    return _box(title, message, QUESTION, (YES, NO), options, labels=labels) == YES


def askokcancel(title: str, message: str = "", *, ok: str = "", cancel: str = "",
                **options) -> bool:
    """``ok``, ``cancel``: the buttons' words (else the title, and Cancel)."""
    labels = {OK: ok or action_words(title), CANCEL: cancel or WORDS[CANCEL]}
    return _box(title, message, QUESTION, (OK, CANCEL), options, labels=labels) == OK


def askyesnocancel(title: str, message: str = "", *, yes: str = "", no: str = "",
                   cancel: str = "", **options) -> bool | None:
    """``yes``, ``no``, ``cancel``: the three buttons' words, each an answer of its own."""
    labels = {YES: yes or action_words(title), NO: no or WORDS[NO],
              CANCEL: cancel or WORDS[CANCEL]}
    answer = _box(title, message, QUESTION, (YES, NO, CANCEL), options, labels=labels)
    return None if answer == CANCEL else answer == YES


def askstring(title: str, prompt: str, *, initialvalue: str = "", parent=None,
              **_options) -> str | None:
    """A line to type in under ``prompt``; None when cancelled."""
    got = _box(title, prompt, QUESTION, (OK, CANCEL), {"parent": parent},
               entry=str(initialvalue or ""))
    return got if isinstance(got, _Typed) else None


def asknotes(title: str, prompt: str, *, initialvalue: str = "", parent=None,
             **_options) -> str | None:
    """A few lines to type under ``prompt`` (Enter starts a new line; OK, or Ctrl+Enter, gives
    them); None when cancelled ("any notes the user wants to
    add")."""
    got = _box(title, prompt, QUESTION, (OK, CANCEL), {"parent": parent},
               entry=str(initialvalue or ""), lines=6)
    return got if isinstance(got, _Typed) else None


def askinteger(title: str, prompt: str, *, initialvalue: int | None = None,
               minvalue: int | None = None, maxvalue: int | None = None, parent=None,
               **_options) -> int | None:
    """A whole number between ``minvalue`` and ``maxvalue``; None when cancelled. A number out
    of range, or no number, says so under the line and keeps the window open."""
    def check(text: str) -> str:
        try:
            n = int(text.strip().replace(",", ""))
        except ValueError:
            return "Type a whole number."
        if minvalue is not None and n < minvalue:
            return f"The smallest is {minvalue:,}."
        if maxvalue is not None and n > maxvalue:
            return f"The largest is {maxvalue:,}."
        return ""
    got = _box(title, prompt, QUESTION, (OK, CANCEL), {"parent": parent},
               entry="" if initialvalue is None else str(initialvalue), check=check)
    return int(got.strip().replace(",", "")) if isinstance(got, _Typed) else None


class _Typed(str):
    """What was typed, told apart from a button's answer."""


def _app_of(widget):
    """The main window, whose palette and fonts the box takes (None before there is one)."""
    try:
        root = widget.nametowidget(".") if widget is not None else tk._default_root
    except (tk.TclError, KeyError):
        root = tk._default_root
    return root if root is not None and hasattr(root, "p") and hasattr(root, "f") else None


def heading_font(app) -> tkfont.Font:
    """The bold, larger font of a box's title line."""
    if app is not None and "h2" in getattr(app, "f", {}):
        return app.f["h2"]
    base = tkfont.nametofont("TkDefaultFont")
    return tkfont.Font(family=base.cget("family"), size=(abs(base.cget("size")) or 9) + 2,
                       weight="bold")


def heading(master, app, text: str, colour: str = "fg", **pack) -> ttk.Label:
    """A dialog's title line: bold, larger, at the top (packed: ``pack`` adds to or changes
    where, as ``before=`` the window's body); every Savecraft window that asks something starts
    with one."""
    line = ttk.Label(master, text=text, font=heading_font(app))
    if app is not None and colour in app.p:
        line.configure(foreground=app.p[colour])
    line.pack(**{"anchor": "w", "pady": (0, 8), **pack})
    _title_window(master, text)
    return line


def _title_window(master, text: str) -> None:
    """The window ``master`` is in titled by its title line (:func:`window_title`), when it
    is a dialog whose title says nothing of its own yet ("NMS Savecraft", or none)."""
    try:
        top = master.winfo_toplevel()
        if isinstance(top, tk.Tk):
            return                      # the main window keeps its own
        if str(top.title()) in ("", APP_NAME, top.winfo_name()):
            top.title(window_title(text))
    except (tk.TclError, AttributeError):
        pass


def window_heading(win, app, text: str, body) -> ttk.Label:
    """The title line of a window whose ``body`` frame (padded 14) lays out with grid: packed
    in the window itself, above the body, in line with it."""
    win.heading = heading(win, app, text, before=body, padx=14, pady=(14, 0))
    return win.heading


def _box(title: str, message: str, kind: str, answers: tuple[str, ...], options: dict, *,
         entry: str | None = None, check=None, lines: int = 1, labels: dict | None = None):
    parent = options.get("parent") or tk._default_root
    message = str(message or "")
    if options.get("detail"):
        message = f"{message}\n\n{options['detail']}" if message else str(options["detail"])
    # an answer that cannot be given now: its button greyed, its reason said under the
    # buttons (``off={code: reason}``; the move of a vault without the core's move)
    off = {code: str(why) for code, why in (options.get("off") or {}).items() if code in answers}
    default = str(options.get("default") or answers[0])
    if default not in answers or default in off:
        default = next((c for c in answers if c not in off), answers[0])
    labels = {code: (labels or {}).get(code) or WORDS[code] for code in answers}
    if entry is None and assisted():
        return _windows_box(title, message, kind, answers, options, parent, default, labels)
    app = _app_of(parent)
    held_before = _held(parent)         # the grab and the keyboard, given back after
    win = tk.Toplevel(parent)
    win.withdraw()
    win.title(window_title(title))
    selectable_labels(win)              # its words selected with the mouse (as the app's)
    win.resizable(False, False)
    over = False
    try:                                # over a window shown: one withdrawn would hide it
        top = parent.winfo_toplevel()
        if top.winfo_viewable():
            win.transient(top)
            over = True
    except (tk.TclError, AttributeError):
        pass
    if not over:                        # its window minimised or hidden: kept in sight
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
    if app is not None:
        win.configure(background=app.p["bg"])
    frm = ttk.Frame(win, padding=(18, 14, 18, 12))
    frm.pack(fill="both", expand=True)
    look = {ERROR: ERROR, WARNING: WARNING}.get(str(options.get("icon") or ""), kind)
    win.heading = heading(frm, app, str(title), HEADING_COLOUR.get(look, "fg"))
    width = px(win, 460)
    win.words = _words(frm, app, message, width)
    answer: list = [None]
    field = None
    note = None
    if entry is not None and lines > 1:     # a few lines (asknotes)
        field = tk.Text(frm, width=48, height=lines, wrap="word", undo=True)
        if app is not None:
            field.configure(background=app.p.get("field", app.p["bg"]), foreground=app.p["fg"],
                            insertbackground=app.p["fg"])
        field.insert("1.0", entry)
        field.pack(fill="both", expand=True, pady=(6, 0))
        # Tab leaves the notes for the buttons, as from any field (a tab in notes is unasked)
        field.bind("<Tab>", lambda e: (field.tk_focusNext().focus_set(), "break")[1])
        field.bind("<Shift-Tab>", lambda e: (field.tk_focusPrev().focus_set(), "break")[1])
        note = ttk.Label(frm, text="", style="Muted.TLabel")
        note.pack(anchor="w")
    elif entry is not None:
        field = ttk.Entry(frm, width=40)
        field.insert(0, entry)
        field.select_range(0, "end")
        field.pack(fill="x", pady=(6, 0))
        note = ttk.Label(frm, text="", style="Muted.TLabel")
        note.pack(anchor="w")
    win.field = field
    bar = ttk.Frame(frm)
    bar.pack(fill="x", pady=(14, 0))
    win.buttons = {}

    def done(chosen: str) -> None:
        if field is not None and chosen == OK:
            typed = field.get("1.0", "end-1c") if isinstance(field, tk.Text) else field.get()
            said = check(typed) if check is not None else ""
            if said:
                note.configure(text=said)
                field.focus_set()
                return
            chosen = _Typed(typed)
        answer[0] = chosen
        try:
            win.grab_release()
        except tk.TclError:
            pass
        win.destroy()

    row = ttk.Frame(bar)                # on the right, made left to right: Tab goes as they read
    row.pack(side="right")
    for code in answers:
        b = ttk.Button(row, text=labels[code], command=lambda c=code: done(c),
                       style="Accent.TButton" if code == default else "TButton")
        b.pack(side="left", padx=(6, 0))
        if code in off:
            b.state(["disabled"])
        win.buttons[code] = b
    win.off_note = None
    if off:
        win.off_note = ttk.Label(frm, style="Muted.TLabel", justify="left", wraplength=width,
                                 text="\n".join(f"{labels[c]}: {why}" for c, why in off.items()))
        win.off_note.pack(anchor="e", pady=(6, 0))
    away = CANCEL if CANCEL in answers else NO if NO in answers else OK

    def enter(_e=None) -> str | None:
        held = win.focus_get()
        if isinstance(field, tk.Text) and held is field:
            return None                 # a new line in the notes; Ctrl+Enter gives them
        for code, b in win.buttons.items():
            if held is b:
                done(code)
                return "break"
        done(default)
        return "break"

    def copy(_e=None) -> str | None:
        if field is not None and win.focus_get() is field:
            return None                 # the line typed in copies its own selection
        win.clipboard_clear()           # the words selected, else the title and all the words
        win.clipboard_append(_picked(win) or f"{title}\n\n{message}")
        return "break"

    win.bind("<Return>", enter)
    win.bind("<KP_Enter>", enter)
    win.bind("<Escape>", lambda e: done(away))
    if isinstance(field, tk.Text):
        for seq in with_command(field, "<Control-Return>"):
            field.bind(seq, lambda e: (done(default), "break")[1])
    bind_letters(win, win.bind, {"<Control-c>": copy}, add=None)
    win.protocol("WM_DELETE_WINDOW", lambda: done(away))
    centre_over(win, parent)
    win.deiconify()
    try:
        win.grab_set()
    except tk.TclError:                 # another window holds the grab: still modal enough
        pass
    (field if field is not None else win.buttons[default]).focus_force()
    win.wait_window()
    _give_back(*held_before)
    return answer[0] if answer[0] is not None else away


def _picked(win) -> str:
    """The words selected in the box ``win``: over its message, or in its words that scroll."""
    for words in (selected_words(), getattr(win, "words", None)):
        try:
            if isinstance(words, tk.Text) and str(words).startswith(f"{win}.") \
                    and words.tag_ranges("sel"):
                return words.get("sel.first", "sel.last")
        except tk.TclError:
            continue
    return ""


#: Windows' own box for each Savecraft one with these answers (None: OK alone).
_WINDOWS = {(OK,): None, (YES, NO): "askyesno", (OK, CANCEL): "askokcancel",
            (YES, NO, CANCEL): "askyesnocancel"}


def assisted() -> bool:
    """Whether Windows has a screen reader running or a high-contrast theme on: then a box is
    Windows' own, which the reader reads and which follows the theme
    (Savecraft's own box was only "NMS Savecraft" to a reader, in the app's own colours)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class HIGHCONTRAST(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD),
                        ("lpszDefaultScheme", wintypes.LPWSTR)]
        user32 = ctypes.windll.user32
        reader = wintypes.BOOL()
        if user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(reader), 0) and reader.value:
            return True                 # SPI_GETSCREENREADER
        contrast = HIGHCONTRAST(ctypes.sizeof(HIGHCONTRAST), 0, None)
        if user32.SystemParametersInfoW(0x0042, ctypes.sizeof(contrast),
                                        ctypes.byref(contrast), 0):
            return bool(contrast.dwFlags & 0x1)     # SPI_GETHIGHCONTRAST: HCF_HIGHCONTRASTON
    except (OSError, AttributeError, ValueError):
        return False
    return False


def answers_said(answers: tuple[str, ...], labels: dict) -> str:
    """What each of Windows' own buttons does, in words, when Savecraft's own would say it on
    the button: "Yes: park them now." (Windows' boxes can only say Yes, No, OK, Cancel); ""
    when every button says its own word already."""
    lines = [f"{WORDS[code]}: {labels[code][:1].lower()}{labels[code][1:]}."
             for code in answers if labels.get(code, WORDS[code]) != WORDS[code]]
    return "\n".join(lines)


def _windows_box(title: str, message: str, kind: str, answers: tuple[str, ...], options: dict,
                 parent, default: str, labels: dict | None = None):
    """The box as Windows' own (:func:`assisted`): titled as Savecraft's own (window_title),
    the bold line first in its words, then what each button does; the same answer as
    Savecraft's own box gives."""
    look = {ERROR: ERROR, WARNING: WARNING}.get(str(options.get("icon") or ""), kind)
    off = {code: str(why) for code, why in (options.get("off") or {}).items() if code in answers}
    said = answers_said(answers, labels or {})
    if off:                             # Windows' buttons cannot be greyed: said instead
        said = "\n".join([said] * bool(said) + [
            f"{WORDS[c]} cannot be chosen now: {why}" for c, why in off.items()])
    words ="\n\n".join(w for w in (str(title), message, said) if w)
    common = {"parent": parent, "default": default}
    call = _WINDOWS.get(tuple(answers))
    if call is None:
        name = {ERROR: "showerror", WARNING: "showwarning"}.get(look, "showinfo")
        getattr(windows_boxes, name)(window_title(title), words, **common)
        return OK
    common["icon"] = {ERROR: "error", WARNING: "warning"}.get(look, "question")
    got = getattr(windows_boxes, call)(window_title(title), words, **common)
    if call == "askyesnocancel":
        answer = CANCEL if got is None else YES if got else NO
    elif call == "askyesno":
        answer = YES if got else NO
    else:
        answer = OK if got else CANCEL
    if answer in off:                   # one that cannot be given: as the away answer
        return CANCEL if CANCEL in answers else NO if NO in answers else OK
    return answer


def _held(widget) -> tuple:
    """The window holding the grab and the widget with the keyboard, before a box opens: a
    box over a dialog takes that dialog's grab (Tk has one), and gives it back as it closes,
    so the dialog stays modal."""
    grab = focus = None
    try:
        grab = widget.grab_current() if widget is not None else None
    except (tk.TclError, KeyError):
        pass
    try:
        focus = widget.focus_get() if widget is not None else None
    except (tk.TclError, KeyError):     # a menu's or a list's popup has it
        pass
    return grab, focus


def _give_back(grab, focus) -> None:
    for widget, how in ((grab, "grab_set"), (focus, "focus_set")):
        try:
            if widget is not None and widget.winfo_exists():
                getattr(widget, how)()
        except tk.TclError:             # not shown now: nothing to give back
            pass


def _words(master, app, message: str, width: int):
    """The box's words: a label, or for very many lines a box that scrolls."""
    if not message:
        return None
    if message.count("\n") < SCROLL_LINES and len(message) < 60 * SCROLL_LINES:
        label = ttk.Label(master, text=message, justify="left", wraplength=width)
        # taller than the screen leaves room for (a large text size): the box that scrolls,
        # so its buttons stay on the screen
        if label.winfo_reqheight() <= master.winfo_screenheight() - px(master, 300):
            label.pack(anchor="w", fill="x")
            return label
        label.destroy()
    holder = ttk.Frame(master)
    holder.pack(fill="both", expand=True)
    text = tk.Text(holder, wrap="word", width=60, height=SCROLL_LINES, borderwidth=0,
                   highlightthickness=0)
    if app is not None:
        text.configure(background=app.p["bg"], foreground=app.p["fg"])
    bar = ttk.Scrollbar(holder, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    text.insert("1.0", message)
    text.configure(state="disabled")
    return text
