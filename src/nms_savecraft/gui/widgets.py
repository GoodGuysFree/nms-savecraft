"""Small building blocks shared by the pages."""
from __future__ import annotations

import itertools
import re
import sys
import weakref
import tkinter as tk
from collections.abc import Iterator
from contextlib import contextmanager
from tkinter import font as tkfont
from tkinter import ttk

from . import theme
from .waiting import wait_cursor

_native = [0]                           # the computer's own dialogs open now


@contextmanager
def native_dialog() -> Iterator[None]:
    """Around one of the computer's own dialogs (Open, Save, a folder, a colour): it holds no
    Tk grab, and the window's timers still run under it, so what waits for the window to be
    free (a page's tip) asks :func:`native_open`."""
    _native[0] += 1
    try:
        yield
    finally:
        _native[0] -= 1


def native_open() -> bool:
    """Whether one of the computer's own dialogs is open now (:func:`native_dialog`)."""
    return _native[0] > 0


class Card(ttk.Frame):
    """A titled white panel."""

    def __init__(self, master, app, title: str = "", **kw):
        super().__init__(master, style="Card.TFrame", padding=12, **kw)
        if title:
            ttk.Label(self, text=title, style="Card.TLabel", font=app.f["h2"]).pack(anchor="w", pady=(0, 6))


#: Every :class:`Selectable` alive (weakly: a card drawn again lets its old lines go).
_SELECTABLES: "weakref.WeakSet[Selectable]" = weakref.WeakSet()


class Selectable(tk.Text):
    """Words that read like a label but can be selected with the mouse and copied (Ctrl+C),
    wrapped at the width they get, as many lines tall as they take (I want it
    to be possible to select and copy the text from there). ``cget("text")`` gives them, as
    a label's does."""

    def __init__(self, master, app, text: str, width: int, font=None, muted: bool = False):
        p = app.p
        font = font if font is not None else tkfont.nametofont("TkDefaultFont")
        super().__init__(master, wrap="word", width=1, height=_lines(text, width, font),
                         borderwidth=0, highlightthickness=0, padx=0, pady=0, font=font,
                         background=p["card"], foreground=p["muted"] if muted else p["fg"],
                         selectbackground=p["sel_bg"], selectforeground=p["sel_fg"],
                         inactiveselectbackground=p["sel_bg"], insertwidth=0, takefocus=0,
                         cursor="xterm")
        self.insert("1.0", text)
        self.configure(state="disabled")           # read only; selecting and copying still work
        self.bind("<Button-1>", lambda e: self.focus_set(), add="+")    # so Ctrl+C reaches it
        # one selection at a time: a click here clears every other line's
        self.bind("<Button-1>", lambda e: self._clear_others(), add="+")
        _SELECTABLES.add(self)
        self.bind("<Configure>", lambda e: self.fit(), add="+")

    def _clear_others(self) -> None:
        for other in list(_SELECTABLES):
            if other is self:
                continue
            try:
                other.tag_remove("sel", "1.0", "end")
            except tk.TclError:             # gone with its card
                _SELECTABLES.discard(other)

    def cget(self, key):
        if key == "text":
            return self.get("1.0", "end-1c")
        return super().cget(key)

    def fit(self) -> None:
        """As many lines tall as the words take at the width it has now."""
        try:
            n = self.count("1.0", "end", "displaylines")
        except tk.TclError:
            return
        n = n[0] if isinstance(n, tuple) else n
        if n and int(self.cget("height")) != n:
            self.configure(height=n)


def _lines(text: str, width: int, font) -> int:
    """How many lines ``text`` takes wrapped between words at ``width`` px (a first guess;
    ``Selectable.fit`` corrects it once laid out)."""
    n = 0
    for para in text.splitlines() or [""]:
        n += 1
        line = ""
        for word in para.split(" "):
            trial = f"{line} {word}" if line else word
            if line and font.measure(trial) > width:
                n, line = n + 1, word
            else:
                line = trial
    return max(1, n)


# --- the words of every label, selected with the mouse and copied ------------------------------

#: How far the mouse moves, pressed on a label's words, before it selects (at 96 dpi).
SELECT_DRAG = 4
#: The label being selected in now, the words over it that hold the selection, and where the
#: mouse was pressed.
_PICK: dict = {"label": None, "words": None, "at": None, "start": None, "job": None, "held": None,
               "double": None}
#: Clicks this close together (ms) and this near (px) count as one double or triple click, as
#: Windows counts them by default.
CLICKS_MS, CLICKS_PX = 500, 4


def selectable_labels(root: tk.Misc) -> None:
    """The words of every label in the app (ttk's) can be selected with the mouse, by a drag
    or a double-click (a word; three clicks: all of it), and copied with Ctrl+C (let's make more places
    in the app allow text selection and copy-paste. That
    will make it easier for me to copy pieces I want to refer to): status lines, notes, cards,
    a dialog's words. The label itself never changes, so it looks as it did: a selection
    puts the same words over it, in its font, colours and wrapping, where they can be selected
    (:func:`_cover`), gone when the keyboard goes elsewhere. Not a page's title, a label with
    a picture, nor one the page acts on when it is clicked or dragged (a card that drags)."""
    if root.bind_class("TLabel", "<B1-Motion>"):
        return
    root.bind_class("TLabel", "<Enter>", _label_entered, add="+")
    root.bind_class("TLabel", "<Motion>", _label_entered, add="+")     # a pointer came above
    root.bind_class("TLabel", "<Leave>", _label_left, add="+")
    root.bind_class("TLabel", "<ButtonPress-1>", _label_pressed, add="+")
    root.bind_class("TLabel", "<B1-Motion>", _label_dragged, add="+")
    root.bind_class("TLabel", "<ButtonRelease-1>", _label_released, add="+")
    root.bind_class("TLabel", "<Double-1>", lambda e: _label_clicked(e.widget, e, "word"), add="+")
    root.bind_class("TLabel", "<Triple-1>", lambda e: _label_clicked(e.widget, e, "all"), add="+")
    # a press anywhere else: the selection goes, as in any text
    root.bind_all("<ButtonPress-1>", _pressed_anywhere, add="+")


def _label_text(label) -> str:
    variable = str(label.cget("textvariable"))
    return str(label.getvar(variable)) if variable else str(label.cget("text"))


#: A label the page acts on with these: its words are not selected there.
_ACTED_ON = {"<Button-1>", "<ButtonPress-1>", "<B1-Motion>", "<Double-Button-1>", "<Double-1>"}


def can_select(label) -> bool:
    """Whether ``label``'s words can be selected (:func:`selectable_labels`)."""
    try:
        if getattr(label, "no_select", False) or label.cget("image") \
                or not _label_text(label).strip():
            return False
        if str(label.cget("cursor")) not in ("", "xterm") or set(label.bind()) & _ACTED_ON:
            return False
        title = getattr(label.nametowidget("."), "f", {}).get("title")
        return title is None or str(label.cget("font")) != str(title)
    except (tk.TclError, AttributeError):          # gone, or a label Python did not make
        return False


def _pointer_above(label) -> bool:
    """Whether a window round ``label`` shows a pointer of its own now: the busy one, a card
    being dragged (the I-beam hid them over the labels)."""
    w = label.master
    while w is not None:
        try:
            if str(w.cget("cursor")):
                return True
        except tk.TclError:
            return False
        w = w.master
    return False


def _label_entered(event) -> None:
    """The I-beam over words that can be selected, only while the mouse is on them and no
    window round them shows its own pointer (then the label takes theirs)."""
    label = event.widget
    try:
        if can_select(label) and not _pointer_above(label):
            if not str(label.cget("cursor")):
                label.configure(cursor="xterm")
                label._beam = True
        elif getattr(label, "_beam", False):
            label.configure(cursor="")
            label._beam = False
    except (tk.TclError, AttributeError):
        pass


def _label_left(event) -> None:
    label = event.widget
    try:
        if getattr(label, "_beam", False):
            label.configure(cursor="")
            label._beam = False
    except (tk.TclError, AttributeError):
        pass


def _label_pressed(event) -> None:
    drop_cover()
    _PICK.update(label=event.widget, at=(event.x, event.y))


def _pressed_anywhere(event) -> None:
    words = _PICK["words"]
    if words is not None and event.widget is not words and event.widget is not _PICK["label"]:
        drop_cover()


def _label_dragged(event) -> None:
    label = event.widget
    if _PICK["label"] is not label or _PICK["at"] is None:
        return
    words = _PICK["words"]
    if words is None:
        x0, y0 = _PICK["at"]
        if max(abs(event.x - x0), abs(event.y - y0)) < px(label, SELECT_DRAG) \
                or not can_select(label):
            return
        words = _cover(label)
        if words is None:
            return
        _PICK["start"] = _gap(words, x0, y0)
    here = _gap(words, event.x, event.y)
    start = _PICK["start"]
    first, last = (start, here) if words.compare(start, "<=", here) else (here, start)
    words.tag_remove("sel", "1.0", "end")
    words.tag_add("sel", first, last)


def _label_released(event) -> None:
    words = _PICK["words"]
    _PICK["at"] = None
    if words is not None and not words.tag_ranges("sel"):
        drop_cover()


def _label_clicked(label, event, how: str) -> None:
    """A double-click selects the word under the mouse, three clicks all the words."""
    if not can_select(label):
        return
    words = _PICK["words"] if _PICK["label"] is label and _PICK["words"] is not None \
        else _cover(label)
    if words is None:
        return
    words.tag_remove("sel", "1.0", "end")
    if how == "all":
        words.tag_add("sel", "1.0", "end-1c")
    else:
        at = words.index(f"@{event.x},{event.y}")
        words.tag_add("sel", f"{at} wordstart", f"{at} wordend")
        # its third click lands on the words now over the label (:func:`_cover_clicked`)
        _PICK["double"] = (event.time, event.x, event.y)


def _cover_clicked(event) -> str | None:
    """A click on the words over a label right after a double-click on the label, there: the
    third click of a triple-click, which selects all the words (Tk counts clicks per window, so
    it reached the label as a double-click and the words as one click)."""
    double, _PICK["double"] = _PICK["double"], None
    if double is None or event.widget is not _PICK["words"]:
        return None
    then, x, y = double
    try:
        soon = 0 <= (int(event.time) - int(then)) % 2 ** 32 <= CLICKS_MS
    except (TypeError, ValueError):
        soon = False
    if not soon or max(abs(event.x - x), abs(event.y - y)) > CLICKS_PX:
        return None
    words = event.widget
    words.tag_remove("sel", "1.0", "end")
    words.tag_add("sel", "1.0", "end-1c")
    words.focus_set()
    return "break"                      # not the text's own click, which drops the selection


def _gap(words: tk.Text, x: int, y: int) -> str:
    """The place between two letters nearest to ``x``, ``y`` (as Tk's own text selects)."""
    at = words.index(f"@{x},{y}")
    box = words.bbox(at)
    if box and x > box[0] + box[2] // 2:
        at = words.index(f"{at} + 1c")
    return at


def _padding(widget, spec) -> tuple[int, int, int, int]:
    """A ttk padding (1 to 4 lengths) as left, top, right, bottom pixels."""
    try:
        parts = [int(round(widget.winfo_fpixels(str(v)))) for v in widget.tk.splitlist(spec)]
    except (tk.TclError, ValueError):
        parts = []
    if not parts:
        return 0, 0, 0, 0
    left = parts[0]
    top = parts[1] if len(parts) > 1 else left
    right = parts[2] if len(parts) > 2 else left
    bottom = parts[3] if len(parts) > 3 else top
    return left, top, right, bottom


#: The theme's edge round a label's words (its border element), by style and font, in pixels.
_EDGES: dict[tuple, int] = {}


def _label_edge(label, name: str, spec: str) -> int:
    """How far in from a label's padding its words start (clam keeps 2 pixels for a border
    even where none is drawn): a one-line label of that style, measured once."""
    key = (str(label.winfo_toplevel()), name, spec)
    if key not in _EDGES:
        probe = ttk.Label(label.master, text="x", style=name, font=spec, padding=0)
        try:
            line = _font_of(label, spec, "TkDefaultFont").metrics("linespace")
            _EDGES[key] = max(0, (probe.winfo_reqheight() - line) // 2)
        finally:
            probe.destroy()
    return _EDGES[key]


def _cover(label) -> tk.Text | None:
    """The label's words over it, laid out as the label lays them out (its font, colours,
    padding, place and wrapping), read only, where they can be selected; given the keyboard,
    so Ctrl+C copies them."""
    drop_cover()
    try:
        style = ttk.Style(label)
        name = str(label.cget("style")) or "TLabel"
        state = label.state()

        def look(option: str, default: str = "") -> str:
            own = label.cget(option) if option in label.keys() else ""
            if str(own) == "":
                own = style.lookup(name, option, state=state)
            if isinstance(own, (tuple, list)):          # a padding: (8, 2)
                own = " ".join(str(v) for v in own)
            return str(own or "") or default
        text = _label_text(label)
        spec = look("font", "TkDefaultFont")
        font = _font_of(label, spec, "TkDefaultFont")
        edge = _label_edge(label, name, spec)
        pad = [p + edge for p in _padding(label, look("padding"))]
        wrap = int(round(label.winfo_fpixels(look("wraplength", "0") or "0")))
        anchor, justify = look("anchor", "w"), look("justify", "left")
        width, height = label.winfo_width(), label.winfo_height()
        room_w = width - pad[0] - pad[2]
        room_h = height - pad[1] - pad[3]
        lines = _lines(text, wrap, font) if wrap > 0 else text.count("\n") + 1
        block = lines * font.metrics("linespace")
        top = pad[1] + (0 if anchor in ("n", "nw", "ne") else room_h - block
                        if anchor in ("s", "sw", "se") else (room_h - block) // 2)
        left = pad[0]
        if lines == 1 and anchor not in ("w", "nw", "sw"):
            spare = room_w - font.measure(text)
            left += spare if anchor in ("e", "ne", "se") else spare // 2
        words = tk.Text(label.master, font=spec, wrap="word" if wrap > 0 else "none",
                        foreground=look("foreground", "black"),
                        background=look("background", "white"),
                        selectbackground=str(style.lookup(".", "selectbackground") or "#0a64c8"),
                        selectforeground=str(style.lookup(".", "selectforeground") or "white"),
                        borderwidth=0, highlightthickness=0, padx=0, pady=max(0, top),
                        insertwidth=0, takefocus=0, cursor="xterm", width=1, height=1)
        words.configure(inactiveselectbackground=words.cget("selectbackground"))
        words.insert("1.0", text, "all")
        words.tag_configure("all", lmargin1=max(0, left), lmargin2=max(0, left),
                            rmargin=max(0, width - left - wrap) if wrap > 0 else 0,
                            justify=justify if justify in ("left", "center", "right") else "left")
        words.configure(state="disabled")
        words.place(in_=label, x=0, y=0, relwidth=1, relheight=1)
        words.update_idletasks()    # laid out now: the mouse's place in it is the label's
    except tk.TclError:
        return None
    for other in list(_SELECTABLES):           # one selection at a time
        try:
            other.tag_remove("sel", "1.0", "end")
        except tk.TclError:
            _SELECTABLES.discard(other)
    _PICK.update(label=label, words=words)
    words.is_cover = True               # a page's keys still work: types_in() says no box
    # on the main window, which outlives the words: a box closed with Enter, a card made
    # again, takes them without a click ("invalid command name")
    root = label.nametowidget(".")
    words.bind("<FocusOut>", lambda e: root.after_idle(_away, words), add="+")
    words.bind("<Destroy>", lambda e: _gone(words) if e.widget is words else None, add="+")
    # Escape drops the selection only, never the window too (an editor's Escape closes it)
    words.bind("<Escape>", lambda e: (drop_cover(), "break")[1], add="+")
    bind_context(words, lambda e: _right_through(label, e), add="+")
    words.bind("<ButtonPress-1>", _cover_clicked, add="+")
    # its own keys: copy and select all; the page's for any other (Ctrl+V, Del on Ship slots)
    for seq in with_command(words, "<Control-Insert>"):
        words.bind(seq, lambda e: _copy_cover(words), add="+")
    bind_letters(words, words.bind, {
        "<Control-c>": lambda e: _copy_cover(words),
        "<Control-C>": lambda e: _copy_cover(words),
        "<Control-a>": lambda e: (words.tag_add("sel", "1.0", "end-1c"), "break")[1],
        "<Control-A>": lambda e: (words.tag_add("sel", "1.0", "end-1c"), "break")[1]})
    try:                                # the keyboard goes back there when the words go
        held = words.focus_get()
    except (tk.TclError, KeyError):
        held = None
    _PICK["held"] = held if held is not words else None
    words.focus_set()
    size = (label.winfo_width(), label.winfo_height())
    _PICK["job"] = root.after(300, _watch, label, words, text, size)
    return words


def _copy_cover(words) -> str:
    """Ctrl+C on the words over a label: what is selected, and nothing else (a page's own Ctrl+C
    copies its assets or stacks)."""
    try:
        if words.tag_ranges("sel"):
            words.clipboard_clear()
            words.clipboard_append(words.get("sel.first", "sel.last"))
    except tk.TclError:
        pass
    return "break"


def _gone(words) -> None:
    """The words went with their window (a box closed, a card made again): forgotten."""
    if _PICK["words"] is words:
        job, _PICK["job"] = _PICK["job"], None
        _PICK.update(words=None, label=None, double=None)
        try:
            if job is not None:
                words.nametowidget(".").after_cancel(job)
        except (tk.TclError, KeyError):
            pass


def _away(words) -> None:
    """The keyboard went elsewhere in the app: the selection goes (not when another program
    has it: the words stay selected for when the user comes back)."""
    if _PICK["words"] is not words:
        return
    try:
        held = words.focus_get()
    except (tk.TclError, KeyError):
        held = None
    if held is not None and held is not words:
        drop_cover()


def _watch(label, words, text: str, size: tuple[int, int]) -> None:
    """The label's words changed (a status line), it went, or it was resized (laid out again,
    at another width): the words over it go too."""
    if _PICK["words"] is not words:
        return
    try:
        gone = not label.winfo_exists() or not label.winfo_viewable() \
            or _label_text(label) != text \
            or (label.winfo_width(), label.winfo_height()) != size
    except tk.TclError:
        gone = True
    if gone:
        drop_cover()
    else:
        try:
            _PICK["job"] = label.nametowidget(".").after(300, _watch, label, words, text, size)
        except tk.TclError:
            drop_cover()


def _right_through(label, event) -> str:
    """A right-click on the words: the label's own menu, as without them."""
    drop_cover()
    try:
        right_click(label, event.x, event.y, event.x_root, event.y_root)
    except tk.TclError:
        pass
    return "break"


def selected_words() -> tk.Text | None:
    """The words over a label that hold a selection now, or None."""
    words = _PICK["words"]
    try:
        return words if words is not None and words.tag_ranges("sel") else None
    except tk.TclError:
        return None


def drop_cover() -> None:
    """The words over a label, and their selection, gone; the keyboard, when they had it, back
    where it was before (a list, a field)."""
    words, _PICK["words"], _PICK["label"] = _PICK["words"], None, None
    job, _PICK["job"], _PICK["double"] = _PICK["job"], None, None
    held, _PICK["held"] = _PICK.get("held"), None
    if words is None:
        return
    try:
        if job is not None:
            words.nametowidget(".").after_cancel(job)
    except (tk.TclError, KeyError):
        pass
    try:
        had_keys = words.focus_get() is words
    except (tk.TclError, KeyError):
        had_keys = False
    try:
        words.destroy()
    except tk.TclError:
        pass
    try:
        if had_keys and held is not None and held.winfo_exists():
            held.focus_set()
    except (tk.TclError, AttributeError):
        pass


def px(widget: tk.Misc, n: float) -> int:
    """``n`` pixels at 96 dpi, in this screen's pixels: widths stay right at any text scale."""
    return round(n * widget.winfo_fpixels("1i") / 96)


def wrap_to(label: tk.Misc, container: tk.Misc, pad: int = 16, floor: int = 200):
    """Wrap ``label``'s words at ``container``'s width less ``pad``, never under ``floor``, as
    the window is resized (Why does the text fill only the left-side???).
    ``container`` is something the window sizes (a frame packed to fill the width, the page),
    never the label itself: a label that wrapped at its own size fed back and hung the window,
    and ``pad`` keeps the label narrower than the room it is given. The handler is returned:
    ``follow(width)``."""
    def follow(width: int) -> None:
        try:
            label.configure(wraplength=max(floor, width - pad))
        except tk.TclError:                 # the label went before its container
            pass

    def resized(event) -> None:
        if str(event.widget) == str(container):    # a window's binding hears its children too
            follow(event.width)

    def placed() -> None:
        """Its width once laid out: Tk tells no size to a frame placed before it is drawn (a
        card made again in a pane already dragged wide)."""
        try:
            width = container.winfo_width()
        except tk.TclError:
            return
        if width > 1:
            follow(width)
    container.bind("<Configure>", resized, add="+")
    # on the main window: a container gone before it runs leaves no "invalid command name"
    container.nametowidget(".").after_idle(placed)
    return follow


def scrolled_tree(master, columns: list[tuple[str, str, int]], show_tree: bool = False, height: int = 10,
                  style: str | None = None, floors: dict[str, int] | None = None):
    """A Treeview with a vertical scrollbar. ``columns`` = (id, heading, width at 96 dpi);
    ``floors``: a column never narrower than this (at 96 dpi), however narrow the window
    (the (!) mark's letters, S46)."""
    frame = ttk.Frame(master)
    extra = {"style": style} if style else {}
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns],
                        show=("tree headings" if show_tree else "headings"), height=height, **extra)
    for cid, heading, width in columns:
        tree.heading(cid, text=heading)
        tree.column(cid, width=px(tree, width), minwidth=px(tree, 30), stretch=True, anchor="w")
    fixed = px(tree, 56 if style else 28) if show_tree else 0
    if show_tree:
        tree.column("#0", width=fixed, stretch=False)
    # how the columns share the width: their widths as made, then as the user leaves them (a
    # drag, a fit), so a resize keeps the user's layout in proportion
    tree.col_weights = {cid: px(tree, w) for cid, _h, w in columns}

    tree.floors = {cid: px(tree, w) for cid, w in (floors or {}).items()}

    def fit(event=None) -> None:
        """Share the tree's width among its columns by their weights, so none is pushed out
        of sight when the window is narrow (``tree.refit()``: again, at its width now, as after
        its first column was widened), until the user sizes a column (:func:`own_layout`):
        from then on each keeps the width it has. A column fitted to its cells (a double-click
        on its divider) keeps its width; the others share what is left."""
        if getattr(tree, "user_layout", False):
            return
        first = int(tree.column("#0", "width")) if show_tree else 0
        room = (event.width if event is not None else tree.winfo_width()) - first - 4
        if room > 0:
            fitted = getattr(tree, "fitted", {})
            # only the columns shown share it (a hidden one kept its share blank)
            shown = set(_shown_columns(tree))
            rest = [cid for cid, _h, _w in columns if cid not in fitted and cid in shown]
            left = room - sum(fitted.get(cid, 0) for cid, _h, _w in columns if cid in shown)
            total = sum(tree.col_weights[cid] for cid in rest)
            for cid in rest:
                floor = px(tree, (floors or {}).get(cid, 30))
                share = left * tree.col_weights[cid] // total if total else floor
                tree.column(cid, width=max(floor, share))
            for cid, _h, _w in columns:
                if cid in fitted:
                    tree.column(cid, width=fitted[cid], stretch=False)

    tree.bind("<Configure>", fit, add="+")
    tree.refit = fit
    fits_columns(tree)
    # Made first, so it wins over the tags a page gives its rows (ttk: the oldest tag wins).
    hover_bg = ttk.Style(tree).lookup(style or "Treeview", "hoverbackground")
    tree.tag_configure(HOVER, **({"background": hover_bg} if hover_bg else {}))
    tree.bind("<Motion>", lambda e: hover(tree, tree.identify_row(e.y)), add="+")
    tree.bind("<Leave>", lambda e: hover(tree, ""), add="+")
    tree.bind("<Home>", lambda e: jump(tree, last=False))
    tree.bind("<End>", lambda e: jump(tree, last=True))
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    fits_text(tree)
    copies_rows(tree)
    # the bar first: with less room than the columns ask for, the list gives way, never the
    # bar (There is no scroll-bar on the right)
    bar.pack(side="right", fill="y")
    scrolls_sideways(tree, frame)
    tree.pack(side="left", fill="both", expand=True)
    return frame, tree


def scrolls_sideways(tree: ttk.Treeview, frame: tk.Misc) -> ttk.Scrollbar:
    """A bar under ``tree`` (in ``frame``, as the list is) that scrolls it sideways, there only
    while its columns are wider than it (a column a drag widens pushes the
    others right, as in a spreadsheet)."""
    bar = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)

    def moved(first, last) -> None:
        bar.set(first, last)
        wanted = float(first) > 0 or float(last) < 1
        try:
            if wanted and not bar.winfo_manager():
                try:
                    bar.pack(side="bottom", fill="x", before=tree)
                except tk.TclError:             # the list is not laid out yet
                    bar.pack(side="bottom", fill="x")
            elif not wanted and bar.winfo_manager():
                bar.pack_forget()
        except tk.TclError:                     # going with its window
            pass
    tree.configure(xscrollcommand=moved)
    tree.side_bar = bar
    return bar


#: The entry every list's right-click menu ends with, and its keys (let's
#: make more places in the app allow text selection and copy-paste. That will make it easier
#: for me to copy pieces I want to refer to).
COPY_TEXT, COPY_KEYS = "Copy text", "Ctrl+Shift+C"
#: The bind tags round a list's own (:func:`copies_rows`): the keys first, the menu after it.
COPY_TAG, COPY_MENU_TAG = "CopiesRows", "CopiesRowsMenu"
#: The list right-clicked now, while its page's menu is shown (:func:`popup` ends it with
#: "Copy text"); None between clicks.
_RIGHT: dict = {"tree": None, "shown": False}


def rows_text(tree: ttk.Treeview) -> str:
    """The rows selected in ``tree``, in the list's order, as plain text: a line a row, its
    columns as the list shows them, in their order, apart by tabs (its own column's words
    first, where a row has any), each cell whole, never cut short with "…"."""
    rows = list(tree.selection())
    columns = _shown_columns(tree)
    own = "tree" in str(tree.cget("show")) and any(str(tree.item(i, "text")) for i in rows)
    lines = []
    for iid in rows:
        cells = [str(tree.item(iid, "text"))] if own else []
        cells += [str(tree.set(iid, c)) for c in columns]
        lines.append("\t".join(" ".join(c.split()) for c in cells))
    return "\n".join(lines)


def copy_rows(tree: ttk.Treeview) -> int:
    """The rows selected in ``tree`` on the clipboard as text (:func:`rows_text`), said in the
    status bar; how many."""
    n = len(tree.selection())
    if n:
        tree.clipboard_clear()
        tree.clipboard_append(rows_text(tree))
    say = getattr(tree.nametowidget("."), "set_status", None)
    if say is not None:
        say(f"Copied {n:,} row{'' if n == 1 else 's'} as text." if n else
            "Select the rows to copy first.")
    return n


def copies_rows(tree: ttk.Treeview, ctrl_c: bool = True) -> None:
    """``tree``'s rows selected go on the clipboard as text (:func:`rows_text`) with
    Ctrl+Shift+C, with Ctrl+C too where ``ctrl_c`` (False where a page's Ctrl+C copies its
    assets or stacks), and with "Copy text" at the end of the list's right-click menu (its
    page's menu, or a menu of its own where the page has none for the row). Again to change
    ``ctrl_c``."""
    tree.copies_ctrl_c = ctrl_c
    tags = list(tree.bindtags())
    if COPY_TAG not in tags:
        own = tags.index(str(tree)) if str(tree) in tags else 0
        tags[own:own + 1] = [COPY_TAG, str(tree), COPY_MENU_TAG]
        tree.bindtags(tuple(tags))
    if tree.bind_class(COPY_TAG, "<Control-Shift-C>"):
        return
    bind_letters(tree, lambda seq, func, add: tree.bind_class(COPY_TAG, seq, func, add), {
        "<Control-Shift-C>": lambda e: _copy_key(e.widget, True),
        "<Control-Shift-c>": lambda e: _copy_key(e.widget, True),
        "<Control-c>": lambda e: _copy_key(e.widget, False),
        "<Control-C>": lambda e: _copy_key(e.widget, False)}, add=None)
    bind_context(tree, _right_pressed, tag=COPY_TAG)
    bind_context(tree, _right_unanswered, tag=COPY_MENU_TAG)
    # the keyboard's way to the menu and to the rows
    keyboard_menu_keys(tree, COPY_TAG, _row_menu_key)
    tree.bind_class(COPY_TAG, "<FocusIn>", lambda e: _first_row(e.widget), add="+")
    lists_select_by_keys(tree)


def windowing_system(widget: tk.Misc) -> str:
    """Tk's windowing system: "win32", "x11" or "aqua" (a Mac)."""
    return str(widget.tk.call("tk", "windowingsystem"))


def right_buttons(widget: tk.Misc) -> tuple[str, ...]:
    """The mouse events of a right-click. Tk 8.6 on a Mac names the right button
    <Button-2>, and a Mac user without one Control-clicks; elsewhere it is <Button-3>."""
    if windowing_system(widget) == "aqua":
        return ("<Button-2>", "<Control-Button-1>")
    return ("<Button-3>",)


#: The bit of a mouse event's state for each modifier, by windowing system. "ctrl" is the one
#: that picks several and copies by a drag: Command on a Mac, where Control+click is the
#: right-click (:func:`right_buttons`). "alt" is Option on a Mac.
MODIFIER_BITS = {
    "win32": {"ctrl": 0x0004, "alt": 0x20000},      # 0x0008 is Num Lock there
    "x11": {"ctrl": 0x0004, "alt": 0x0008},         # Mod1
    "aqua": {"ctrl": 0x0008, "alt": 0x0010},        # Command (Mod1), Option (Mod2)
}


def holds(widget: tk.Misc, event, key: str) -> bool:
    """Whether ``key`` ("ctrl" or "alt", :data:`MODIFIER_BITS`) was held for ``event``."""
    bits = MODIFIER_BITS.get(windowing_system(widget), MODIFIER_BITS["x11"])
    return bool(getattr(event, "state", 0) & bits[key])


#: The state bits of a Windows key event: Shift, Control, Alt (AltGr is Control and Alt).
_SHIFT, _CTRL, _ALT = 0x0001, 0x0004, 0x20000
_LETTER_SEQUENCE = re.compile(r"<((?:Control-|Shift-)*)([A-Za-z])>")


def key_code_letter(event) -> str | None:
    """The letter ("c") of a Windows key event whose key Tk names by no Latin letter, found
    by the key's virtual key code, the same in every layout; else None. Tk names a letter
    key by the active layout's own character: with a non-Latin layout (Hebrew, Arabic,
    Russian, Greek...) the C key is no "c", and a <Control-c> binding never fires. A Latin
    letter's name is left to that binding, so a key never answers twice; AltGr (Control and
    Alt) types a character (Polish ą is AltGr+A), no shortcut."""
    keysym = str(getattr(event, "keysym", ""))
    if len(keysym) == 1 and keysym.isascii() and keysym.isalpha():
        return None
    code = getattr(event, "keycode", None)
    if not isinstance(code, int) or not ord("A") <= code <= ord("Z"):
        return None
    if int(getattr(event, "state", 0) or 0) & _ALT:
        return None
    return chr(code).lower()


def _by_key_code(event, keys: list[tuple[frozenset[str], str, object]]):
    """``keys``' handler for ``event``'s letter key, as Tk would pick it by the letter's
    name: of the sequences whose modifiers are all held, the one with the most, the last
    bound on a tie."""
    letter = key_code_letter(event)
    if letter is None:
        return None
    state = int(getattr(event, "state", 0) or 0)
    held = {name for name, bit in (("Control", _CTRL), ("Shift", _SHIFT)) if state & bit}
    best = None
    for mods, key, handler in keys:
        if key == letter and mods <= held and (best is None or len(mods) >= len(best[0])):
            best = (mods, handler)
    return None if best is None else best[1](event)


def bind_letters(widget: tk.Misc, bind, keys: dict[str, object], add: str | None = "+") -> None:
    """Each of ``keys`` ({"<Control-c>": handler}: a letter key, with Control and/or Shift)
    bound with ``bind(sequence, handler, add)`` (a widget's bind, bind_all, a bind_class),
    with Command too on a Mac (:func:`with_command`), and working whatever the keyboard
    layout: on Windows one <Control-Key> (and <Shift-Key>) binding more answers a letter key
    that Tk names by another layout's character (:func:`key_code_letter`). Elsewhere the key
    codes are no letters: only the names."""
    parsed = []
    for seq, handler in keys.items():
        for each in with_command(widget, seq):
            bind(each, handler, add)
        found = _LETTER_SEQUENCE.fullmatch(seq)
        if found is None:
            raise ValueError(f"not a letter key: {seq}")
        mods = frozenset(m for m in found.group(1).split("-") if m)
        parsed.append((mods, found.group(2).lower(), handler))
    if windowing_system(widget) != "win32":
        return
    for generic, control in (("<Control-Key>", True), ("<Shift-Key>", False)):
        mine = [p for p in parsed if ("Control" in p[0]) == control]
        if mine:
            bind(generic, lambda e, m=mine: _by_key_code(e, m), add)


#: Tk's own keys of a box one types in, by their virtual events (copy, paste, select all...).
_TEXT_BOX_EVENTS = ("<<Copy>>", "<<Paste>>", "<<Cut>>", "<<SelectAll>>", "<<Undo>>", "<<Redo>>")
_TEXT_BOXES = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")


def text_boxes_any_layout(root: tk.Misc) -> None:
    """A box one types in keeps Tk's own Ctrl+C, Ctrl+V, Ctrl+X, Ctrl+A, Ctrl+Z and Ctrl+Y
    whatever the keyboard layout (:func:`key_code_letter`): on Windows the letter key Tk
    names by another layout's character sends the same virtual event (<<Copy>>...)."""
    if windowing_system(root) != "win32":
        return
    by_letter: dict[str, str] = {}
    for virtual in _TEXT_BOX_EVENTS:
        for seq in root.event_info(virtual):
            found = re.fullmatch(r"<Control-Key-([a-z])>", seq)
            if found:
                by_letter[found.group(1)] = virtual

    if not by_letter or "_any_layout_key" in root.bind_class(_TEXT_BOXES[0], "<Control-Key>"):
        return                          # bound once a window

    def _any_layout_key(e) -> None:
        letter = key_code_letter(e)
        if letter in by_letter and int(getattr(e, "state", 0) or 0) & _CTRL:
            root.tk.call("event", "generate", str(e.widget), by_letter[letter])

    for cls in _TEXT_BOXES:
        root.bind_class(cls, "<Control-Key>", _any_layout_key, add="+")


def with_command(widget: tk.Misc, *sequences: str) -> tuple[str, ...]:
    """``sequences``, and on a Mac each Control one again with Command, the Mac's own key
    for them (Control keeps working there too)."""
    if windowing_system(widget) != "aqua":
        return sequences
    return sequences + tuple(s.replace("<Control-", "<Command-") for s in sequences
                             if s.startswith("<Control-"))


def grab_holder(widget: tk.Misc) -> str:
    """The path of the window that holds the grab in ``widget``'s display, or "" when none
    does. Read as text: ``grab_current()`` makes a widget of it, and fails (KeyError) when that
    window is Tk's own with no widget behind it, as the open list of a drop-down box is on a
    Mac (Tk 8.6 grabs with it): a 0.1.8 tester's window lost its busy-box tick that way."""
    try:
        return str(widget.tk.call("grab", "current", widget._w))
    except tk.TclError:                 # the window is going
        return ""


def key_words(widget: tk.Misc, text: str) -> str:
    """``text`` with its keys as a Mac names them: Ctrl is ⌘ there. Ctrl+Space stays, as
    Command+Space is the Mac's own Spotlight."""
    if windowing_system(widget) != "aqua":
        return text
    return re.sub(r"\bCtrl(?=[+\- ])(?![+-]Space)", "⌘", text)


def command_click_toggles(box: tk.Listbox) -> None:
    """On a Mac, Command+click picks one more row of ``box`` (selectmode "extended") or lets
    it go, as Control+click does in Tk's own list."""
    if windowing_system(box) != "aqua":
        return

    def toggle(e) -> str:
        box.tk.call("tk::ListboxBeginToggle", box, box.index(f"@{e.x},{e.y}"))
        return "break"
    box.bind("<Command-Button-1>", toggle)


def bind_context(widget: tk.Misc, handler, add: str | None = None, *,
                 tag: str | None = None) -> None:
    """A right-click on ``widget`` (or on every widget of the bind tag ``tag``) runs
    ``handler(event)``, on every system (:func:`right_buttons`)."""
    for sequence in right_buttons(widget):
        if tag is None:
            widget.bind(sequence, handler, add)
        else:
            widget.bind_class(tag, sequence, handler, add)


def unbind_context(widget: tk.Misc) -> None:
    """Take ``widget``'s right-click away (:func:`bind_context`)."""
    for sequence in right_buttons(widget):
        widget.unbind(sequence)


def right_click(widget: tk.Misc, x: int, y: int, x_root: int, y_root: int) -> None:
    """A right-click on ``widget`` at (``x``, ``y``), as the mouse makes it: its menu."""
    widget.event_generate(right_buttons(widget)[0], x=x, y=y, rootx=x_root, rooty=y_root)


#: The keys that open a right-click menu from the keyboard, as Windows' own lists have them,
#: and the key let go that opens it.
MENU_KEYS = ("<Shift-F10>", "<App>")
MENU_KEYS_LET_GO = {"<Shift-F10>": "<KeyRelease-F10>", "<App>": "<KeyRelease-App>"}
#: The widgets a menu key was pressed on, waiting for it to be let go.
_MENU_KEY_DOWN: set[str] = set()


def menu_keys(bind, handler) -> None:
    """Shift+F10 and the Menu key: ``handler(widget)`` once the key is let go, never while it
    is down (a tester's note on 0.0.3: "Shift-F10 did nothing". The menu opened as F10 went
    down; F10 let go is Windows' key for the menu bar, and the menu shut at once). The press
    goes no further (Tk's own F10 would take the keyboard to a menu bar there is none of).
    ``bind(sequence, function)`` binds them where they belong (a widget, a class tag); a
    keyboard with no Menu key goes without it."""
    def pressed(event) -> str:
        _MENU_KEY_DOWN.add(str(event.widget))
        return "break"

    def let_go(event) -> str | None:
        if str(event.widget) not in _MENU_KEY_DOWN:
            return None
        _MENU_KEY_DOWN.discard(str(event.widget))
        widget = event.widget
        try:                            # out of the key's own handling, on the main window
            widget.nametowidget(".").after(1, lambda: _menu_key_handler(widget, handler))
        except (tk.TclError, AttributeError):
            pass
        return "break"
    for press, release in MENU_KEYS_LET_GO.items():
        try:
            bind(press, pressed)
            bind(release, let_go)
        except tk.TclError:             # no such key here
            continue


def _menu_key_handler(widget, handler) -> None:
    try:
        if widget.winfo_exists():
            handler(widget)
    except tk.TclError:
        pass


def keyboard_menu_keys(widget: tk.Misc, tag: str, handler) -> None:
    """Shift+F10 and the Menu key run ``handler(widget)`` for the bind tag ``tag`` (a class
    tag shared by widgets of a kind, or the widget's own), as the key is let go
    (:func:`menu_keys`)."""
    menu_keys(lambda seq, func: widget.bind_class(tag, seq, func, add="+"), handler)


def open_menu_at(widget: tk.Misc, x: int, y: int) -> str:
    """The right-click menu of ``widget`` at (``x``, ``y``) in it, as a right-click there opens
    it (its page's own handler, Copy text and all): the keyboard's way to it
    (46 actions were on right-click menus only)."""
    try:
        right_click(widget, x, y, widget.winfo_rootx() + x, widget.winfo_rooty() + y)
    except tk.TclError:
        pass
    return "break"


def card_keys(ring: tk.Misc, card: tk.Misc, select_it, open_=None) -> None:
    """A card the keyboard reaches (Ship slots, Multi-tools, Eggs/Companions:
    chosen by the mouse only): Tab stops on its box ``ring``, which chooses it (its
    chosen box is where the keyboard is), the arrows go to the card beside it, Enter opens it
    as a double-click does (``open_``; else chooses it), Space chooses it (``select_it``), and
    Shift+F10 or the Menu key shows its right-click menu (that of ``card``, the frame in the
    box)."""
    ring.configure(takefocus=1)
    ring.is_card = True
    ring.bind("<FocusIn>", lambda e: select_it() if e.widget is ring else None, add="+")
    ring.bind("<space>", lambda e: (select_it(), "break")[1], add="+")
    for seq in ("<Return>", "<KP_Enter>"):
        ring.bind(seq, lambda e: ((open_ or select_it)(), "break")[1], add="+")
    menu_keys(lambda seq, func: ring.bind(seq, func, add="+"),
              lambda _w: open_menu_at(card, 12, 12))
    for seq, step in (("<Left>", (0, -1)), ("<Right>", (0, 1)), ("<Up>", (-1, 0)),
                      ("<Down>", (1, 0))):
        ring.bind(seq, lambda e, s=step: _card_beside(ring, *s), add="+")


def _card_beside(ring, rows: int, columns: int) -> str:
    """The keyboard to the card beside ``ring`` in its grid: the next one that way."""
    try:
        here = ring.grid_info()
        row, column = int(here["row"]), int(here["column"])
        cards = {}
        for w in ring.master.grid_slaves():
            if getattr(w, "is_card", False):
                info = w.grid_info()
                cards[(int(info["row"]), int(info["column"]))] = w
    except (tk.TclError, KeyError, ValueError):
        return "break"
    if columns:                             # along the row, on to the next row's first
        order = sorted(cards)
        at = order.index((row, column)) + columns if (row, column) in order else -1
        target = cards[order[at]] if 0 <= at < len(order) else None
    else:
        same = sorted(r for r, c in cards if c == column)
        later = [r for r in same if (r - row) * rows > 0]
        target = cards[(min(later, key=lambda r: abs(r - row)), column)] if later else None
    if target is not None:
        target.focus_set()
    return "break"


def enter_answers(win: tk.Misc, default, otherwise=None) -> None:
    """Enter in ``win`` answers with the button that has the keyboard, else with ``default``
    (its Accent button), as a box does (Enter did nothing); not in a
    text of several lines, where it starts a line. While ``default`` is greyed (an editor with
    nothing changed), Enter calls ``otherwise`` (its Cancel: the window closes, as Enter did
    before Change was greyed)."""
    def enter(_e=None) -> str | None:
        try:
            held = win.focus_get()
        except (tk.TclError, KeyError):
            held = None
        if isinstance(held, tk.Text):
            return None
        if isinstance(held, ttk.Button):
            if not held.instate(["disabled"]):
                held.invoke()
            return "break"
        if not default.instate(["disabled"]):
            default.invoke()
        elif otherwise is not None:
            otherwise()
        return "break"
    win.bind("<Return>", enter, add="+")
    win.bind("<KP_Enter>", enter, add="+")


def _row_menu_key(tree) -> str:
    """Shift+F10 on a list: the menu of the row with the keyboard's mark (else the first row
    selected), brought into view first."""
    iid = tree.focus() or next(iter(tree.selection()), "")
    if not iid or not tree.exists(iid):
        return "break"
    tree.see(iid)
    tree.update_idletasks()
    box = tree.bbox(iid)
    if not box:
        return "break"
    if iid not in tree.selection():
        tree.selection_set(iid)
    return open_menu_at(tree, box[0] + min(20, box[2] // 2), box[1] + box[3] // 2)


def _first_row(tree) -> None:
    """The keyboard comes to a list with no row marked: its first row has the mark, so Up and
    Down move from there (Tk's own do nothing until Home)."""
    try:
        if not tree.focus():
            rows = tree.get_children("")
            if rows:
                tree.focus(rows[0])
    except tk.TclError:
        pass


def lists_select_by_keys(tree: ttk.Treeview) -> None:
    """Every list that takes several rows: Shift+Up and Shift+Down select from the row first
    marked to the row moved to, Ctrl+Up and Ctrl+Down move the mark alone, and Ctrl+Space adds
    or takes off the row marked, as Ctrl and Shift with the mouse do
    (several rows needed the mouse)."""
    if tree.bind_class("Treeview", "<Shift-Down>"):
        return
    tree.bind_class("Treeview", "<Shift-Up>", lambda e: _extend(e.widget, False))
    tree.bind_class("Treeview", "<Shift-Down>", lambda e: _extend(e.widget, True))
    for seq, handler in (("<Control-Up>", lambda e: _mark_only(e.widget, False)),
                         ("<Control-Down>", lambda e: _mark_only(e.widget, True)),
                         ("<Control-space>", lambda e: _toggle(e.widget))):
        for key in with_command(tree, seq):
            tree.bind_class("Treeview", key, handler)


def _step(tree, iid: str, down: bool) -> str:
    """The row shown after (or before) ``iid``, through open groups as Tk's own keys go."""
    if down:
        if tree.item(iid, "open") and tree.get_children(iid):
            return tree.get_children(iid)[0]
        while iid:
            nxt = tree.next(iid)
            if nxt:
                return nxt
            iid = tree.parent(iid)
        return ""
    prev = tree.prev(iid)
    if not prev:
        return tree.parent(iid)
    while tree.item(prev, "open") and tree.get_children(prev):
        prev = tree.get_children(prev)[-1]
    return prev


def _several(tree) -> bool:
    return str(tree.cget("selectmode")) == "extended"


def _mark_only(tree, down: bool) -> str:
    here = tree.focus()
    there = _step(tree, here, down) if here else ""
    if there:
        tree.focus(there)
        tree.see(there)
    return "break"


def _extend(tree, down: bool) -> str:
    here = tree.focus()
    if not here:
        return "break"
    there = _step(tree, here, down)
    if not there:
        return "break"
    if not _several(tree):                  # a list of one row at a time: as Up and Down
        tree.selection_set(there)
        tree.focus(there)
        tree.see(there)
        return "break"
    anchor = getattr(tree, "_anchor", None)
    if not anchor or not tree.exists(anchor) or anchor not in tree.selection():
        anchor = here
    tree._anchor = anchor
    rows, at = [anchor], anchor             # from the first marked, row by row, to there
    for _ in range(100000):
        if at == there:
            break
        nxt = _step(tree, at, True)
        if not nxt:                         # there is above the first: the other way
            rows, at = [anchor], anchor
            while at and at != there:
                at = _step(tree, at, False)
                rows.append(at)
            break
        rows.append(nxt)
        at = nxt
    tree.selection_set([r for r in rows if r])
    tree.focus(there)
    tree.see(there)
    return "break"


def _toggle(tree) -> str:
    here = tree.focus()
    if not here or not _several(tree):
        return "break"
    tree.selection_toggle(here)
    tree._anchor = here
    return "break"


def _copy_key(tree, shifted: bool) -> str | None:
    if not shifted and not getattr(tree, "copies_ctrl_c", False):
        return None                     # the page's own Ctrl+C
    copy_rows(tree)
    return "break"


def _right_pressed(event) -> None:
    """A right-click on a list: its page's menu, shown now, ends with Copy text."""
    _RIGHT.update(tree=event.widget, shown=False)
    try:
        event.widget.nametowidget(".").after_idle(lambda: _RIGHT.update(tree=None))
    except tk.TclError:
        pass


def _right_unanswered(event) -> None:
    """After the page's own right-click: where it showed no menu for the row clicked, a menu
    of Copy text alone (the row selected first, or kept with the others selected)."""
    tree = event.widget
    shown, _RIGHT["tree"] = _RIGHT["shown"], None
    if shown:
        return
    iid = tree.identify_row(event.y)
    if not iid or not tree.exists(iid):
        return
    if iid not in tree.selection():
        tree.selection_set(iid)
    tree.focus(iid)
    menu = getattr(tree, "_copy_menu", None)
    if menu is None:
        menu = tree._copy_menu = tk.Menu(tree, tearoff=False)
    menu.delete(0, "end")
    _copy_entry(menu, tree)
    try:
        popup(menu, event.x_root, event.y_root)
    finally:
        menu.grab_release()


def _copy_entry(menu: tk.Menu, tree: ttk.Treeview) -> None:
    """Copy text at the end of ``menu`` (after a line), once."""
    end = menu.index("end")
    if end is not None and menu.type(end) == "command" \
            and str(menu.entrycget(end, "label")) == COPY_TEXT:
        return
    if end is not None:
        menu.add_separator()
    menu.add_command(label=COPY_TEXT, accelerator=key_words(tree, COPY_KEYS),
                     command=lambda: copy_rows(tree))


ELLIPSIS = "…"
#: A cell's text starts 4 pixels in from its column's left and is cut 4 before its right (Tk
#: 8.6 draws every cell so, at any screen scale; the tree's own column has none).
CELL_TEXT_PAD = 8


def fit_text(text: str, room: int, measure) -> str:
    """``text`` as a cell ``room`` pixels wide shows it: whole when it fits, else as much of
    its start as fits with "…" after it. ``measure(s)``: the width of ``s`` in pixels."""
    if not text or measure(text) <= room:
        return text
    lo, hi = 0, len(text) - 1           # the longest start that fits with the "…" after it
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + ELLIPSIS) <= room:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ELLIPSIS


#: Text widths measured, by (font as Tk has it now, text): Tk takes long over each one.
_WIDTHS: dict[tuple, int] = {}


def _font_key(tree: tk.Misc, spec: str) -> tuple:
    """``spec`` (a font's name or description) as Tk draws it now: a zoom changes it."""
    return tuple(str(v) for v in tree.tk.splitlist(tree.tk.call("font", "actual", spec)))


def _measurer(tree: tk.Misc, spec: str, key: tuple):
    """``measure(text)``: its width in the font ``spec`` (``key``: :func:`_font_key`)."""
    def measure(text: str) -> int:
        width = _WIDTHS.get((key, text))
        if width is None:
            if len(_WIDTHS) > 50000:
                _WIDTHS.clear()
            width = _WIDTHS[(key, text)] = int(tree.tk.call("font", "measure", spec, text))
        return width
    return measure


def _as_read(value):
    """A cell's text as ``tree.item(iid)`` (no option) gives it: a whole number as a number."""
    try:
        return int(str(value))
    except ValueError:
        return value


#: Every list whose cut cells end in "…" (:func:`refit_texts`).
_FITS: "weakref.WeakSet[TextFit]" = weakref.WeakSet()


class TextFit:
    """A list's cells cut by their column's width end in "…"
    (a tester's note: on Assets a group's count "(25)" was cut off with no sign; "let's make
    sure we show an ellipsis when text is truncated").

    The list shows the cut text, but the code reading it back never sees it: the list's own
    ``insert``, ``item``, ``set``, ``delete`` and the like are replaced on this list, and each
    read gives the whole text, as the page put it in. Only the rows in view (and a view's
    worth above and below) are fitted, again when a column or the window is resized, the text
    zoomed, the list scrolled or its rows changed: thousands of rows cost no more than a few
    dozen. ``cut[iid]``: the whole text of each cell of the row shown cut, by its place in the
    row's values ("#0": the row's own text)."""

    def __init__(self, tree: ttk.Treeview) -> None:
        self.tree = tree
        self.cut: dict[str, dict] = {}
        self.done: dict[str, tuple] = {}        # iid -> the widths and font it was fitted for
        self.job = None
        self.settle_job = None
        self.settling = False
        self.detached: set[str] = set()         # rows taken out of the list, not deleted
        self.item_pad: int | None = None        # the row's own text: in from its indent
        self.columns: dict[str, int] | None = None
        self.images: dict[str, int] = {}
        for name in ("insert", "item", "set", "delete", "move", "detach", "column",
                     "configure", "tag_configure"):
            setattr(self, f"_{name}", getattr(tree, name))
            setattr(tree, name, getattr(self, name))
        tree.reattach = self.move
        tree.config = self.configure
        tree.text_fit = self
        # the view moved (a scroll, a row opened, the list taller): the rows now in it, at once
        told = str(tree.cget("yscrollcommand"))

        def scrolled(*where):
            if told:
                tree.tk.call(*tree.tk.splitlist(told), *where)
            self.now()
        self._configure(yscrollcommand=scrolled)
        # resized: once Tk has laid the list out again, as it gives the stretching columns
        # their new widths only then (the Raw view's were fitted to the old)
        tree.bind("<Configure>", lambda e: self.soon(settle=True), add="+")
        tree.bind("<Map>", lambda e: self.soon(), add="+")
        _tips(tree, self.tip)
        _FITS.add(self)

    # --- the list's own methods, which read the whole text back ------------------------

    def insert(self, parent, index, iid=None, **kw):
        self.soon()
        new = self._insert(parent, index, iid=iid, **kw)
        self.cut.pop(new, None)
        self.done.pop(new, None)
        return new

    def item(self, item, option=None, **kw):
        if kw:
            self._changed(item, values="values" in kw, text="text" in kw)
            return self._item(item, option, **kw)
        got = self._item(item, option)
        cut = self.cut.get(item)
        if not cut:
            return got
        if option is None:
            if "#0" in cut:
                got["text"] = cut["#0"]
            if isinstance(got.get("values"), list):
                got["values"] = [_as_read(cut[k]) if k in cut else v
                                 for k, v in enumerate(got["values"])]
        elif option == "text":
            return cut.get("#0", got)
        elif option == "values" and isinstance(got, tuple):
            return tuple(cut.get(k, v) for k, v in enumerate(got))
        return got

    def set(self, item, column=None, value=None):
        if value is not None:
            k = self._index(column)
            self._changed(item, keys=() if k is None else (k,))
            return self._set(item, column, value)
        got = self._set(item, column)
        cut = self.cut.get(item)
        if not cut:
            return got
        if column is None:
            names = list(self._index_map())
            for k, whole in cut.items():
                if k != "#0" and k < len(names) and names[k] in got:
                    got[names[k]] = whole
            return got
        return cut.get(self._index(column), got)

    def delete(self, *items):
        self.soon()
        self._delete(*items)
        tree = self.tree
        self.detached = {i for i in self.detached if tree.exists(i)}
        if not self.detached and not tree.get_children(""):
            self.cut.clear()                            # no row left anywhere
            self.done.clear()
            return
        for kept in (self.cut, self.done):
            for iid in [i for i in kept if not tree.exists(i)]:
                del kept[iid]

    def move(self, item, parent, index):
        self.soon()
        self.done.pop(item, None)                       # its indent may differ there
        self.detached.discard(item)
        return self._move(item, parent, index)

    def detach(self, *items):
        self.soon()
        self.detached.update(items)                     # still read whole
        return self._detach(*items)

    def column(self, column, option=None, **kw):
        if kw:
            self.soon(settle=True)
        return self._column(column, option, **kw)

    def configure(self, cnf=None, **kw):
        if cnf or kw:
            self.soon(settle=True)
            changed = {**(cnf if isinstance(cnf, dict) else {}), **kw}
            if "columns" in changed:
                self._whole_again()                     # the values mean other columns now
                self.columns = None
            if "style" in changed:
                self.item_pad = None
        return self._configure(cnf, **kw)

    def tag_configure(self, tagname, option=None, **kw):
        if "font" in kw:
            self.done.clear()
            self.soon(settle=True)
        return self._tag_configure(tagname, option, **kw)

    def _whole_again(self) -> None:
        """Every cell shown cut whole again in the list itself, fitted again from there (its
        columns change: a reader would have got the cut text)."""
        tree = self.tree
        for iid, cut in self.cut.items():
            if not tree.exists(iid):
                continue
            if "#0" in cut:
                self._item(iid, text=cut["#0"])
            values = self._item(iid, "values")
            if isinstance(values, tuple) and any(k != "#0" for k in cut):
                now = list(values)
                for k, whole in cut.items():
                    if k != "#0" and k < len(now):
                        now[k] = whole
                self._item(iid, values=now)
        self.cut.clear()
        self.done.clear()

    def _changed(self, item, values: bool = False, text: bool = False, keys=()) -> None:
        """Row ``item`` written: fitted again soon; the cells written are whole again."""
        self.soon()
        self.done.pop(item, None)
        cut = self.cut.get(item)
        if not cut:
            return
        for k in list(cut):
            if (k == "#0" and text) or (k != "#0" and values) or k in keys:
                del cut[k]
        if not cut:
            del self.cut[item]

    def _index_map(self) -> dict[str, int]:
        if self.columns is None:
            self.columns = {str(c): n for n, c in enumerate(self.tree["columns"])}
        return self.columns

    def _index(self, column):
        """``column``'s place in a row's values (an id, or "#n" for the n-th shown); None for
        the row's own text or one not known."""
        column = str(column)
        found = self._index_map().get(column)
        if found is None and column.startswith("#") and column[1:].isdigit() and column != "#0":
            shown = _shown_columns(self.tree)
            n = int(column[1:])
            found = self._index_map().get(shown[n - 1]) if n <= len(shown) else None
        return found

    def tip(self, iid: str, column: str) -> str:
        """The whole text of the cell of row ``iid`` in ``column`` when it is shown cut."""
        if column in getattr(self.tree, "tip_columns", ()):
            return ""                                   # the page's own tooltip says it
        cut = self.cut.get(iid)
        if not cut:
            return ""
        k = "#0" if column == "#0" else self._index_map().get(column)
        return str(cut[k]) if k in cut else ""

    # --- fitting --------------------------------------------------------------------------

    def soon(self, settle: bool = False) -> None:
        """Fit the rows in view once Tk is idle (asked before a change: before it is drawn).
        ``settle``: and once more after Tk has laid the list out again (a resize, a column
        changed), as it gives the stretching columns their widths only then."""
        self.settling = self.settling or settle
        if self.job is None:
            try:
                # on the main window: a list closed before it runs leaves no "invalid command"
                self.job = self.tree.nametowidget(".").after_idle(self._idle)
            except tk.TclError:
                pass

    def _idle(self) -> None:
        self.job = None
        self.now()
        if self.settling and self.settle_job is None:
            self.settling = False
            try:
                # asked while Tk is idle: it runs once Tk has drawn (and laid out) the list
                self.settle_job = self.tree.nametowidget(".").after_idle(self._settled)
            except tk.TclError:
                pass

    def _settled(self) -> None:
        self.settle_job = None
        self.now()

    def now(self) -> None:
        """Fit the rows in view, and a view's worth above and below."""
        tree = self.tree
        try:
            if not tree.winfo_exists() or not tree.winfo_ismapped():
                return
            rows = self._near_view()
            if not rows:
                return
            style_name = str(tree.cget("style")) or "Treeview"
            style = ttk.Style(tree)
            font = str(style.lookup(style_name, "font") or "") or "TkDefaultFont"
            keys: dict[str, tuple] = {font: _font_key(tree, font)}
            index = self._index_map()
            rooms = tuple((index[c], int(self._column(c, "width")) - CELL_TEXT_PAD)
                          for c in _shown_columns(tree) if c in index)
            first = int(self._column("#0", "width")) if "tree" in str(tree.cget("show")) else None
            sig = (rooms, first, keys[font])
            fonts: dict[str, str] = {}
            for iid in rows:
                if self.done.get(iid) != sig:
                    self._fit_row(iid, rooms, first, font, fonts, keys)
                    self.done[iid] = sig
        except tk.TclError:                             # the list went while it was fitted
            return

    def _near_view(self) -> list[str]:
        tree = self.tree
        height = tree.winfo_height()
        if height <= 1:
            return []
        step = 0
        try:
            step = int(ttk.Style(tree).lookup(str(tree.cget("style")) or "Treeview", "rowheight")
                       or 0)
        except ValueError:
            pass
        rows: dict[str, None] = {}
        # Tk names the row at any height, above and below its view too
        for y in [*range(0, height, max(4, step or 20)), *range(-height, 0, max(4, step or 20)),
                  *range(height, 2 * height, max(4, step or 20))]:
            iid = tree.identify_row(y)
            if iid:
                rows[iid] = None
        return list(rows)

    def _measure_pad(self, iid: str) -> int | None:
        """Where the row's own text starts after its indent, less its icon: past the
        open-close mark, as Tk lays it out (its theme at this screen's scale); None while the
        row is out of view."""
        tree = self.tree
        box = tree.bbox(iid, "#0")
        if not box:
            return None                     # a row out of view: Tk lays out none
        x, y, w, h = box
        for dx in range(min(w, px(tree, 120))):
            if str(tree.identify_element(x + dx, y + h // 2)).endswith("text"):
                return dx - self._image_width(iid)
        return px(tree, 17)                 # as Tk's own themes lay it out at 96 dpi

    def _image_width(self, iid: str) -> int:
        image = self._item(iid, "image")
        if not image:
            return 0
        name = str(image[0] if isinstance(image, (tuple, list)) else image)
        if name not in self.images:
            self.images[name] = int(self.tree.tk.call("image", "width", name))
        return self.images[name]

    def _fit_row(self, iid: str, rooms: tuple, first: int | None, font: str,
                 fonts: dict[str, str], keys: dict[str, tuple]) -> None:
        tree = self.tree
        spec = font
        for tag in tree.tk.splitlist(self._item(iid, "tags") or ()):
            tag = str(tag)
            if tag not in fonts:
                fonts[tag] = str(self._tag_configure(tag, "font") or "")
            if fonts[tag]:
                spec = fonts[tag]           # the row's own font: a group's bold (Assets)
                break
        if spec not in keys:
            keys[spec] = _font_key(tree, spec)
        measure = _measurer(tree, spec, keys[spec])
        cut = self.cut.get(iid, {})
        values = self._item(iid, "values")
        if isinstance(values, tuple) and values:
            now, changed = list(values), False
            for k, room in rooms:
                if k >= len(now):
                    continue
                whole = cut.get(k, now[k])
                text = str(whole)
                shown = fit_text(text, room, measure)
                if shown != text:
                    cut[k] = whole
                    if now[k] != shown:
                        now[k], changed = shown, True
                elif k in cut:
                    del cut[k]
                    now[k], changed = whole, True
            if changed:
                self._item(iid, values=now)
        if first is not None:
            held = self._item(iid, "text")
            whole = cut.get("#0", held)
            text = str(whole)
            if text:
                shown = fit_text(text, self._own_room(iid, first), measure)
                if shown != text:
                    cut["#0"] = whole
                    if held != shown:
                        self._item(iid, text=shown)
                elif "#0" in cut:
                    del cut["#0"]
                    self._item(iid, text=whole)
        if cut:
            self.cut[iid] = cut
        else:
            self.cut.pop(iid, None)

    def _own_room(self, iid: str, width: int) -> int:
        """The room for row ``iid``'s own text in the tree's column ``width`` wide: less its
        indent, its open-close mark and its icon."""
        tree = self.tree
        if self.item_pad is None:
            self.item_pad = self._measure_pad(iid)
        pad = self.item_pad if self.item_pad is not None else px(tree, 17)
        box = tree.bbox(iid, "#0")
        if box:                             # in view: its indent is in the box already
            return box[2] - pad - self._image_width(iid)
        depth, parent = 0, tree.parent(iid)
        while parent:
            depth, parent = depth + 1, tree.parent(parent)
        try:
            indent = int(tree.winfo_fpixels(str(ttk.Style(tree).lookup(
                str(tree.cget("style")) or "Treeview", "indent") or 20)))
        except (tk.TclError, ValueError):
            indent = 20
        return width - depth * indent - pad - self._image_width(iid)


def fits_text(tree: ttk.Treeview) -> TextFit:
    """A cell of ``tree`` cut by its column's width ends in "…", and a tooltip over it shows
    it whole (:class:`TextFit`). Call it once the list has its scrollbar."""
    fit = getattr(tree, "text_fit", None)
    return fit if fit is not None else TextFit(tree)


def refit_texts() -> None:
    """Every list's rows in view fitted again soon: the text was zoomed."""
    for fit in list(_FITS):
        try:
            if fit.tree.winfo_exists():
                fit.done.clear()
                fit.soon(settle=True)
        except tk.TclError:                 # its window is gone
            continue


#: The bind tag, first on every table, that fits a column when its divider is double-clicked
#: (double-clicking the divider between column title cells should try to fit
#: the column width to the largest cell in that column - if possible).
FIT_TAG = "FitColumns"
CELL_PAD = 16                           # a cell's own padding, both sides, at 96 dpi


#: How near a heading's divider (at 96 dpi, either side) a press drags it and a double-click fits
#: its column: Tk's own 4 pixels, unscaled, are hard to hit at a larger text scale (a tester's
#: note: the double-click "did not fit the column for him").
DIVIDER_ZONE = 6


def fits_columns(tree: ttk.Treeview) -> None:
    """A double-click on the divider right of a column's heading, or on the heading, fits that
    column to its widest cell, its heading included (never wider than the list's view). A drag
    of a divider makes its column wider or narrower and moves the columns on its right, which
    keep their widths (a tester's note: "dragging a column's right edge should
    push the columns right, not shrink the next one"; the list scrolls sideways when wider than
    its view). Both work near the divider, not only on Tk's own few pixels, and the pointer
    shows it there. The table's own double-click (open the row selected) never runs on a
    heading. ``tree.fit_divider(x, y)`` is the double-click ("break", or None where it is no
    heading); ``tree.fitted`` the widths given."""
    if FIT_TAG not in tree.bindtags():
        tree.bindtags((FIT_TAG, *tree.bindtags()))
    tree.fitted = getattr(tree, "fitted", {})
    tree._press = None
    tree._drag = None
    tree.fit_divider = lambda x, y: _fit_divider(tree, x, y)
    tree.pressed = lambda x, y: _pressed(tree, x, y)
    tree.released = lambda: _released(tree)
    if not tree.bind_class(FIT_TAG, "<Double-1>"):
        tree.bind_class(FIT_TAG, "<Double-1>", lambda e: getattr(
            e.widget, "fit_divider", lambda _x, _y: None)(e.x, e.y))
        tree.bind_class(FIT_TAG, "<ButtonPress-1>", lambda e: getattr(
            e.widget, "pressed", lambda _x, _y: None)(e.x, e.y))
        tree.bind_class(FIT_TAG, "<ButtonRelease-1>", lambda e: getattr(
            e.widget, "released", lambda: None)() and None)
        tree.bind_class(FIT_TAG, "<B1-Motion>", lambda e: _dragged(e.widget, e.x))
        tree.bind_class(FIT_TAG, "<Motion>", lambda e: _over_divider(e.widget, e.x, e.y))


def own_layout(tree: ttk.Treeview) -> None:
    """The columns as the user sizes them from now on: each keeps the width it has, a window
    resized shares nothing out any more, and one widened moves those on its right."""
    if getattr(tree, "user_layout", False):
        return
    tree.user_layout = True
    for cid in ("#0", *tree["columns"]):
        tree.column(cid, stretch=False)


def _area_left(tree: ttk.Treeview) -> int:
    """Where the columns start in the list, in from its left (its frame), as Tk puts its first
    divider: measured once, on the heading."""
    known = getattr(tree, "_left", None)
    if known is not None:
        return known
    widths = _widths(tree)
    if not widths:
        return 0
    first = next(iter(widths.values())) - _x_offset(tree)
    hits = [x for x in range(max(0, first - 8), first + 14)
            if tree.identify_region(x, 6) == "separator"]
    if not hits:
        return 2                            # as Tk's own themes lay a list out at 96 dpi
    tree._left = (hits[0] + hits[-1]) // 2 - first
    return tree._left


def _x_offset(tree: ttk.Treeview) -> int:
    """How far the list is scrolled sideways, in pixels."""
    try:
        first = float(tree.xview()[0])
    except (tk.TclError, ValueError, IndexError):
        return 0
    return round(first * sum(_widths(tree).values())) if first else 0


def _divider_near(tree: ttk.Treeview, x: int, y: int) -> str | None:
    """The column whose divider (its right edge) is near ``x`` on the heading, or None."""
    if tree.identify_region(x, y) not in ("heading", "separator"):
        return None
    edge = _area_left(tree) - _x_offset(tree)
    best, near = None, px(tree, DIVIDER_ZONE) + 1
    for cid, width in _widths(tree).items():
        edge += width
        if abs(x - edge) < near:
            best, near = cid, abs(x - edge)
    return best


def _over_divider(tree, x: int, y: int) -> str | None:
    """The pointer near a divider: Tk's own one for a resize, there too (and no other)."""
    if getattr(tree, "_drag", None) is not None or not isinstance(tree, ttk.Treeview):
        return None
    try:
        if _divider_near(tree, x, y) is None:
            if getattr(tree, "_resizing_pointer", None) is not None:   # off it: as it was
                tree.tk.call(str(tree), "configure", "-cursor", tree._resizing_pointer)
                tree._resizing_pointer = None
            return None                     # Tk's own pointer from here
        if getattr(tree, "_resizing_pointer", None) is None:
            tree._resizing_pointer = str(tree.cget("cursor"))
        tree.tk.call(str(tree), "configure", "-cursor", _resize_pointer(tree))
    except tk.TclError:
        return None
    return "break"                          # Tk's own would take it back off Tk's few pixels


def _resize_pointer(tree) -> str:
    try:
        return str(tree.tk.call("ttk::cursor", "hresize"))
    except tk.TclError:
        return "sb_h_double_arrow"


def _dragged(tree, x: int) -> str | None:
    """A divider dragged: its column only, the columns on its right moved."""
    drag = getattr(tree, "_drag", None)
    if drag is None:
        fit = getattr(tree, "text_fit", None)
        if fit is not None:
            fit.soon(True)
        return None
    cid, x0, width = drag
    floor = max(int(tree.column(cid, "minwidth") or 0), getattr(tree, "floors", {}).get(cid, 0),
                px(tree, 30) if cid != "#0" else 0)
    own_layout(tree)
    tree.column(cid, width=max(floor, width + x - x0))
    return "break"


def _widths(tree: ttk.Treeview) -> dict[str, int]:
    shown = (["#0"] if "tree" in str(tree.cget("show")) else []) + _shown_columns(tree)
    return {c: int(tree.column(c, "width")) for c in shown}


def _remember(tree: ttk.Treeview) -> None:
    """The widths now are how the columns share the window from here on (scrolled_tree)."""
    weights = getattr(tree, "col_weights", None)
    if weights is None:
        return
    for cid in weights:
        if cid not in tree.fitted:
            weights[cid] = max(1, int(tree.column(cid, "width")))


def _pressed(tree: ttk.Treeview, x: int, y: int) -> str | None:
    """A press near a divider starts a drag of it (:func:`_dragged`; Tk's own, which takes
    the room from the next column, never starts: "break"), the widths before it kept. One on a
    heading may be the first click of a double-click: the list's sort, and where each row is,
    before it."""
    region = tree.identify_region(x, y)
    near = _divider_near(tree, x, y)
    tree._press = _widths(tree) if near is not None else None
    tree._drag = (near, x, int(tree.column(near, "width"))) if near is not None else None
    sorter = getattr(tree, "sorter", None)
    on_heading = region == "heading" and near is None and sorter is not None
    tree._sort_before = (sorter.state(), sorter.order()) if on_heading else None
    if near is not None:
        tree.focus_set()                    # as Tk's own press does
        return "break"
    return None


def _released(tree: ttk.Treeview) -> None:
    """After a drag, a column the user resized is no longer fitted (a click that moved
    nothing changes nothing)."""
    was, tree._press, tree._drag = tree._press, None, None
    if was is None:
        return

    def after() -> None:
        if not tree.winfo_exists():
            return
        now = _widths(tree)
        if now == was:
            return
        for cid, width in now.items():
            if cid in tree.fitted and width != was.get(cid):
                del tree.fitted[cid]
                if not getattr(tree, "user_layout", False):
                    tree.column(cid, stretch=True)
        _remember(tree)
    tree.after_idle(after)


def _shown_columns(tree: ttk.Treeview) -> list[str]:
    shown = tree["displaycolumns"]
    shown = [shown] if isinstance(shown, str) else list(shown)
    if not shown or "#all" in shown:
        shown = list(tree["columns"])
    return [str(c) for c in shown]


def _column_at(tree: ttk.Treeview, x: int) -> str | None:
    """The id of the column whose divider is at ``x`` (the one on its left, as Tk resizes)."""
    at = str(tree.identify_column(x))
    if at == "#0":
        return "#0"
    try:
        n = int(at.lstrip("#"))
    except ValueError:
        return None
    shown = _shown_columns(tree)
    return shown[n - 1] if 0 < n <= len(shown) else None


def _font_of(tree: ttk.Treeview, spec: str, fallback: str) -> tkfont.Font:
    try:
        return tkfont.nametofont(spec or fallback, root=tree)
    except (tk.TclError, TypeError):
        try:
            return tkfont.Font(root=tree, font=spec or fallback)
        except tk.TclError:
            return tkfont.nametofont(fallback, root=tree)


def _widest(tree: ttk.Treeview, cid: str) -> int:
    """The width ``cid`` needs for its widest cell and its heading, each row in its own font
    (a tester's note, 2026-12-06: a fit left an Assets group's count cut off,
    measured in the plain font while the group's row is bold)."""
    style_name = str(tree.cget("style")) or "Treeview"
    style = ttk.Style(tree)
    plain = str(style.lookup(style_name, "font") or "") or "TkDefaultFont"
    head = _font_of(tree, str(style.lookup(f"{style_name}.Heading" if style_name != "Treeview"
                                           else "Heading", "font") or ""), "TkHeadingFont")
    pad = px(tree, CELL_PAD)
    best = head.measure(str(tree.heading(cid, "text"))) + pad + px(tree, 8)   # its sort arrow
    if tree.tk.splitlist(tree.heading(cid, "image")):           # the "(?)" too (review 2 E6)
        best += help_mark(tree).width() + px(tree, 4)
    indent = 0
    if cid == "#0":
        try:
            indent = int(float(style.lookup(style_name, "indent") or 20))
        except (TypeError, ValueError):
            indent = 20
    fonts: dict[str, str] = {}
    measures: dict[str, object] = {}

    def measure_for(iid: str):
        spec = plain
        for tag in tree.tk.splitlist(tree.item(iid, "tags") or ()):
            tag = str(tag)
            if tag not in fonts:
                fonts[tag] = str(tree.tag_configure(tag, "font") or "")
            if fonts[tag]:
                spec = fonts[tag]
                break
        if spec not in measures:
            measures[spec] = _measurer(tree, spec, _font_key(tree, spec))
        return measures[spec]

    todo = [(iid, 1) for iid in tree.get_children("")]
    while todo:
        iid, depth = todo.pop()
        measure = measure_for(iid)
        if cid == "#0":
            image = tree.item(iid, "image")
            image_w = int(tree.tk.call("image", "width", image[0])) if image else 0
            width = measure(str(tree.item(iid, "text"))) + depth * indent + image_w
        else:
            width = measure(str(tree.set(iid, cid)))
        best = max(best, width + pad)
        todo.extend((child, depth + 1) for child in tree.get_children(iid))
    return best


class FlowBar(ttk.Frame):
    """Buttons in rows as wide as the bar: as many in a row as fit, the rest on the next, a
    wider gap before each group (Ship slots: a button for every card action,
    none cut off). It asks no width of its own, so it never widens the window; its height is
    its rows'."""

    def __init__(self, master, gap: int = 6, group_gap: int = 16, **kw) -> None:
        super().__init__(master, width=1, height=1, **kw)
        self.gap, self.group_gap = px(self, gap), px(self, group_gap)
        self.items: list[tuple[tk.Misc, bool]] = []
        self.laid_width = 0
        self.bind("<Configure>", lambda e: self.lay_out(e.width), add="+")

    def add(self, widget: tk.Misc, group: bool = False) -> None:
        """``widget`` (a child of this bar) after the others; ``group``: it starts a group."""
        self.items.append((widget, group))

    def lay_out(self, width: int | None = None) -> None:
        """Place every widget for a bar ``width`` wide (its own width when not given)."""
        width = width if width and width > 1 else self.winfo_width()
        if width <= 1:                          # not shown yet: the window's width, or a guess
            top = self.winfo_toplevel().winfo_width()
            width = top if top > 1 else px(self, 1100)
        self.laid_width = width
        x = y = row = 0
        for widget, group in self.items:
            w, h = widget.winfo_reqwidth(), widget.winfo_reqheight()
            gap = (self.group_gap if group else self.gap) if x else 0
            if x and x + gap + w > width:       # the next row
                x, y, row, gap = 0, y + row + px(self, 4), 0, 0
            widget.place(x=x + gap, y=y, width=w, height=h)
            x += gap + w
            row = max(row, h)
        height = max(1, y + row)
        if int(self.cget("height")) != height:
            self.configure(height=height)


def cropped(tree: ttk.Treeview, iid: str, cid: str) -> bool:
    """Whether the cell of row ``iid`` in column ``cid`` is cut off by its column's width."""
    if not iid or not tree.exists(iid):
        return False
    style_name = str(tree.cget("style")) or "Treeview"
    cell = _font_of(tree, str(ttk.Style(tree).lookup(style_name, "font") or ""), "TkDefaultFont")
    text = str(tree.set(iid, cid))
    # cut where a cell's "…" is fitted (TextFit)
    return bool(text) and cell.measure(text) + CELL_TEXT_PAD > int(tree.column(cid, "width"))


def _fit_divider(tree: ttk.Treeview, x: int, y: int) -> str | None:
    """Fit the column whose divider is near ``x`` (:data:`DIVIDER_ZONE`), else the column
    whose heading is at ``x`` ("double-click anywhere in the
    column heading should try to auto-size it"), to its widest cell: never narrower than 30
    (96 dpi) nor wider than the list's view; only it changes, the columns on its right move.
    A double-click on a heading sorts nothing: the sort its first click made
    is put back as it was before it."""
    region = tree.identify_region(x, y)
    if region not in ("separator", "heading"):
        return None
    tree._press = tree._drag = None                 # the double-click is no drag
    cid = _divider_near(tree, x, y)
    if cid is None:
        before, tree._sort_before = getattr(tree, "_sort_before", None), None
        sorter = getattr(tree, "sorter", None)
        if sorter is not None and before is not None:
            sorter.put_back(*before)                # each row where it was
        cid = _column_at(tree, x)
    if cid is None:
        return "break"
    floor = max(px(tree, 30), getattr(tree, "floors", {}).get(cid, 0))
    view = tree.winfo_width() - 2 * _area_left(tree)
    new = max(floor, min(_widest(tree, cid), view))
    own_layout(tree)
    tree.fitted[cid] = new
    tree.column(cid, width=new)
    return "break"


HOVER = "hover"
MARK_RISK = "mark_risk"                 # S46: a row of something in an expedition part
MARK_OTHER = "mark_other"               # S46: a row of the slot's other save
MARK_WIDTH = 84                         # the (!) column at its narrowest: "(!) LEURN"


def tip_spot(x: int, y: int, w: int, h: int, area: tuple[int, int, int, int],
             gap: tuple[int, int] = (14, 12)) -> tuple[int, int]:
    """Where a tooltip ``w`` by ``h`` goes for the mouse at ``x``, ``y`` so that it is wholly in
    ``area`` (left, top, right, bottom: the monitor's work area, the taskbar left out): below
    and right of the mouse, moved left when it would pass the right edge, above the mouse when
    it would pass the bottom (the tooltip must be 100% visible)."""
    left, top, right, bottom = area
    nx, ny = x + gap[0], y + gap[1]
    if nx + w > right:
        nx = right - w
    if ny + h > bottom:
        ny = y - gap[1] - h
    return max(left, nx), max(top, min(ny, bottom - h))


def work_area(widget: tk.Misc, x: int, y: int) -> tuple[int, int, int, int]:
    """The work area of the monitor holding the point ``x``, ``y`` (Windows: its taskbar left
    out); else the whole screen."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.restype = wintypes.HANDLE
            monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)    # the nearest
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcWork
                return r.left, r.top, r.right, r.bottom
        except (OSError, AttributeError, ValueError):
            pass
    return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


def place_tip(win: tk.Toplevel, x: int, y: int) -> None:
    """Put the tooltip ``win`` (filled already) by the mouse at ``x``, ``y``, wholly on screen."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    nx, ny = tip_spot(x, y, w, h, work_area(win, x, y))
    win.wm_geometry(f"+{nx}+{ny}")


#: The "(?)" mark beside whatever has a tooltip (GGF 2026-12-26: "Everything that has a
#: tooltip should have this superscript (?)"): drawn as a small picture high on the line, as
#: Tk can't raise part of a label's text. Its pixels, row by row (X = ink).
_MARK_ROWS = (
    "..X..XXX..X..",
    ".X..X...X..X.",
    "X.......X...X",
    "X......X....X",
    "X.....X.....X",
    ".X.........X.",
    "..X...X...X..",
)
_MARK_HEIGHT = 12                       # rows of the picture: the mark sits in the top ones
MARK_COLOUR = "#4a86c8"                 # reads on the light and the dark theme


def help_mark(widget: tk.Misc, blank: bool = False) -> tk.PhotoImage:
    """The "(?)" picture for ``widget``'s screen (``blank``: one of its size with nothing in
    it), made once per Tk root, at the screen's scale when first asked (Ctrl +/- zoom does not
    redraw it), and kept on the root."""
    root = widget.winfo_toplevel()._root()
    name = "_help_blank" if blank else "_help_mark"
    kept = getattr(root, name, None)
    if kept is not None:
        return kept
    zoom = max(1, round(widget.winfo_fpixels("1i") / 96))
    width = len(_MARK_ROWS[0]) + 2
    image = tk.PhotoImage(master=root, width=width * zoom, height=_MARK_HEIGHT * zoom)
    if not blank:
        for y, row in enumerate(_MARK_ROWS):
            for x, ink in enumerate(row):
                if ink == "X":
                    image.put(MARK_COLOUR, to=((x + 2) * zoom, y * zoom,
                                               (x + 3) * zoom, (y + 1) * zoom))
    setattr(root, name, image)
    return image


def show_mark(widget: tk.Misc, on: bool) -> None:
    """The "(?)" mark after ``widget``'s text while it has a tooltip (``on``); without words, a
    blank of the same size, so the widget keeps its width as its tooltip comes and goes (a
    greyed button's reason: review 2 E1). A widget with a picture of its own, or none to
    show one, keeps what it has; only ttk widgets (a classic one with a width in characters
    would read it as pixels once it holds a picture)."""
    try:
        if not isinstance(widget, ttk.Widget) or "image" not in widget.keys() \
                or "compound" not in widget.keys():
            return
        names = widget.tk.splitlist(widget.cget("image"))
        mine = str(names[0]) if names else ""
        mark, blank = help_mark(widget), help_mark(widget, blank=True)
        if mine and mine not in (str(mark), str(blank)):
            return                                  # its own picture
        want = mark if on else blank
        if mine != str(want):
            widget.configure(image=want, compound="right")
    except tk.TclError:
        pass


def cell_tips(tree: ttk.Treeview, column: str, text_of) -> None:
    """A tooltip over ``column``'s cells: ``text_of(iid)`` ("" for none), shown near the
    mouse while it stays over that cell (S46: the (!) mark's words). It takes the place of the
    whole text of a cell cut short (:class:`TextFit`) there."""
    tree.tip_columns = {*getattr(tree, "tip_columns", ()), column}
    _tips(tree, lambda iid, name: text_of(iid) if name == column else "")
    try:
        tree.heading(column, image=help_mark(tree))  # its cells have tooltips: "(?)"
    except tk.TclError:
        pass


def _tips(tree: ttk.Treeview, text_at) -> None:
    """A tooltip over a cell: ``text_at(iid, column id)`` ("" for none; "#0": the tree's own
    column), shown near the mouse while it stays over that cell."""
    tip: dict = {"win": None, "at": None}

    def hide() -> None:
        if tip["win"] is not None:
            tip["win"].destroy()
        tip["win"], tip["at"] = None, None

    def moved(event) -> None:
        iid = tree.identify_row(event.y)
        col = tree.identify_column(event.x)
        name = "#0" if col == "#0" else (tree.column(col, "id") if col else "")
        at = (iid, name)
        if at == tip["at"]:
            return
        hide()
        text = text_at(iid, name) if iid and name else ""
        if not text:
            return
        win = tk.Toplevel(tree)
        win.wm_overrideredirect(True)
        win.wm_geometry(f"+{event.x_root + 14}+{event.y_root + 12}")
        ttk.Label(win, text=text, justify="left", padding=6, relief="solid",
                  wraplength=px(tree, 420)).pack()
        place_tip(win, event.x_root, event.y_root)      # wholly on screen
        tip["win"], tip["at"] = win, at
    tree.bind("<Motion>", moved, add="+")
    tree.bind("<Leave>", lambda e: hide(), add="+")
    tree.bind("<ButtonPress>", lambda e: hide(), add="+")
OTHER_CONTEXT = "other_context"         # a row of the context the game does not load now


def hover(tree: ttk.Treeview, iid: str) -> None:
    """Show the row ``iid`` as the one under the mouse ("": none)."""
    for row in tree.tag_has(HOVER):
        if row != iid:
            tree.item(row, tags=[t for t in tree.tk.splitlist(tree.item(row, "tags")) if t != HOVER])
    if iid and tree.exists(iid):
        tags = tree.tk.splitlist(tree.item(iid, "tags"))
        if HOVER not in tags:
            tree.item(iid, tags=[*tags, HOVER])


def jump(tree: ttk.Treeview, last: bool) -> str:
    """Home and End: select the first or the last row in sight and show it, so the arrow keys
    go on from there."""
    rows = tree.get_children("")
    iid = rows[0] if rows and not last else ""
    while last and rows:
        iid = rows[-1]
        rows = tree.get_children(iid) if tree.item(iid, "open") else ()
    if iid:
        tree.selection_set(iid)
        tree.focus(iid)
        tree.see(iid)
    return "break"


def popup(menu: tk.Menu, x: int, y: int) -> None:
    """Show ``menu`` at (``x``, ``y``) with each disabled entry drawn in the look's greyed
    colour (The greyed-out in dark-mode is still very hard to tell from
    non-greyed out): Tk on Windows ignores every colour of a disabled entry and draws Windows'
    embossed grey, which a dark menu hides, so the entry becomes one that does nothing, drawn
    grey (:func:`entry_state` still says "disabled"). A list's menu ends with Copy text
    (:func:`copies_rows`)."""
    tree = _RIGHT.get("tree")
    if tree is not None and not _RIGHT["shown"]:
        _RIGHT["shown"] = True
        try:
            if tree.winfo_exists():
                _copy_entry(menu, tree)
        except tk.TclError:
            pass
    end = menu.index("end")
    before = getattr(menu, "greyed", set())
    greyed: set[int] = set()            # worked out again: a page may make its menu anew
    if end is not None:
        grey = str(menu.cget("disabledforeground")) or "#a0a0a0"
        back = str(menu.cget("background"))
        for i in range(end + 1):
            if menu.type(i) != "command":
                continue
            if str(menu.entrycget(i, "state")) == "disabled":
                menu.entryconfigure(i, state="normal", command="", foreground=grey,
                                    activeforeground=grey, activebackground=back)
                greyed.add(i)
            elif i in before and not str(menu.entrycget(i, "command")) \
                    and str(menu.entrycget(i, "foreground")) == grey:
                greyed.add(i)           # greyed when last shown, and still as it was made
    menu.greyed = greyed
    if _change_under_way(menu):
        return
    menu.tk_popup(x, y)


#: Said when a window was open while the saves were read again (an editor's Change).
READ_MOVED = ("Savecraft read your saves again while this window was open, so what it showed "
              "may be out of date. Nothing was changed: open it again to make the change.")


def read_mark(app) -> tuple:
    """What the window shows now, as :func:`read_moved` compares it: the read's number and the
    changes held, save by save."""
    held = getattr(app, "held", None)
    try:
        stamp = held.stamp() if held is not None else None
    except Exception:  # noqa: BLE001 - a stamp is a comparison only
        stamp = None
    return getattr(app, "_generation", None), stamp


def read_moved(app, mark: tuple, title: str) -> bool:
    """Whether the saves were read again, or the changes held changed, since ``mark``
    (:func:`read_mark`, when a window opened): said then. A window open meanwhile lets the
    window's reads run (the game saved, a held change was dropped), and a change made from what
    it showed could be made from a save that is no longer so."""
    if read_mark(app) == mark:
        return False
    from . import messagebox
    messagebox.showinfo(title, READ_MOVED, parent=app)
    return True


def _change_under_way(widget: tk.Misc) -> bool:
    """Whether the main window makes or checks a change now (said in its status bar): a menu
    opened then (Windows' menus hold the window's thread until they close) kept the change
    from ending while it was open."""
    try:
        app = widget._root()
    except (tk.TclError, AttributeError):
        return False
    if not (getattr(app, "working", False) or getattr(app, "checking", False)):
        return False
    from . import actions
    return actions._working(app)


def entry_state(menu: tk.Menu, i: int) -> str:
    """A menu entry's state as the user sees it: "disabled" for one :func:`popup` greyed."""
    if i in getattr(menu, "greyed", ()):
        return "disabled"
    return str(menu.entrycget(i, "state"))


def follow_save(app, saves: list, box, shown, in_view: bool = True) -> bool:
    """Put the save picked last (``app.picked_save()``) in a page's save ``box`` (listing
    ``saves``, live saves) when it lists it and shows another (``shown``, a place)
    (one save followed by every page with a save box); a page that cannot show it
    keeps its own. None picked yet (none kept at the last close either): the save a page
    ``in_view`` shows is the one picked, so the pages shown after it show it too
    (I expected to see the same when I switched to the history page). True when
    the box changed."""
    want = app.picked_save() if hasattr(app, "picked_save") else None
    if want is None and in_view and hasattr(app, "pick_save"):
        app.pick_save(shown)
    if want is None or want == shown:
        return False
    at = next((i for i, s in enumerate(saves) if s.place == want), None)
    if at is None:
        return False
    box.current(at)
    return True


def placing(win: tk.Toplevel) -> None:
    """Keep a new window ``win`` off the screen until :func:`centre_over` puts it in place: a
    window that fills slowly (Add item reads every item of the game first) was drawn at the
    screen's top left meanwhile, then jumped to the middle. A window kept hidden already stays
    hidden."""
    win._shown_when_placed = win.state() != "withdrawn"
    win.withdraw()


#: A window's title bar, in pixels at 100% (a little more than Windows draws).
TITLE_BAR = 40


def centre_over(win: tk.Toplevel, parent: tk.Misc) -> None:
    """Put the window ``win`` over the middle of ``parent``'s window, within the screen:
    Windows otherwise opens a new window at the screen's top left.
    Call it once its content is in. A window kept off the screen by :func:`placing` is shown
    there."""
    win.update_idletasks()
    top = parent.winfo_toplevel()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if top.winfo_viewable():
        x = top.winfo_rootx() + (top.winfo_width() - w) // 2
        y = top.winfo_rooty() + (top.winfo_height() - h) // 3
    else:                               # a parent not shown: the middle of the screen
        x, y = (win.winfo_screenwidth() - w) // 2, (win.winfo_screenheight() - h) // 3
    # within the work area of the screen it is on, its title bar too: its buttons never
    # under the taskbar
    left, top_, right, bottom = work_area(win, x + w // 2, y + h // 2)
    x = max(left, min(x, right - w))
    y = max(top_, min(y, bottom - h - px(win, TITLE_BAR)))
    win.geometry(f"+{x}+{y}")
    if getattr(win, "_shown_when_placed", False):
        win._shown_when_placed = False
        win.deiconify()


def types_in(widget) -> bool:
    """Whether ``widget`` is a box one types in, which keeps its own Ctrl+C, Ctrl+V and Del. A
    list that only picks (a read-only Combobox) is none: right after a save is picked there the
    keyboard is still in it (Ctrl+C and Ctrl+V of
    a ship did nothing). Nor are a label's words selected (:func:`_cover`): they copy and select
    all with their own keys; a page's Ctrl+V and Del still work there."""
    if getattr(widget, "is_cover", False):
        return False
    if isinstance(widget, ttk.Combobox):
        try:
            return "readonly" not in str(widget.cget("state"))
        except tk.TclError:
            return False
    return isinstance(widget, (tk.Entry, ttk.Entry, tk.Text, tk.Spinbox, ttk.Spinbox))


def closes_on_escape(win: tk.Toplevel) -> None:
    """ESC closes the window, as its Cancel or Close button does; the window has the keyboard
    as it opens, so ESC works before a click in it, unless a field in it
    has the keyboard already."""
    win.bind("<Escape>", lambda e: win.destroy())

    def take() -> None:
        try:
            if not win.winfo_exists():
                return
            held = win.focus_get()
        except (tk.TclError, KeyError):     # a menu's or a combobox's popup has it: ask anyway
            held = None
        if held is None or held.winfo_toplevel() is not win:
            win.focus_force()
    # on the main window: one closed before this runs leaves no "invalid command name" (its
    # own after's command goes with it)
    win.nametowidget(".").after_idle(take)


SORT_UP, SORT_DOWN = "▲", "▼"      # after the sorted column's heading


def text_on(colour: str) -> str:
    """White or near-black, whichever reads better on ``colour`` (as NMS Save Vault's)."""
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return "#ffffff" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.5 else "#1a1a1a"


def chip(master, app, place, code: str | None = None) -> tk.Label:
    """A save's platform and slot as NMS Save Vault shows them: "S9" (or ``code``, "S2.9" with
    several accounts) on the platform's colour."""
    from ..present import place_code, platform_key
    bg = app.p.get(platform_key(place), app.p["accent"])
    return tk.Label(master, text=code or place_code(place), background=bg, foreground=text_on(bg),
                    font=app.f["bold"], padx=px(master, 4), pady=0, borderwidth=0)


def _galaxy_number(v: str):
    """ "12-Name" by its number; one with none last."""
    head = v.split("-", 1)[0]
    return (0, int(head)) if head.isascii() and head.isdigit() else (1, v.lower())


def _galaxy_word(v: str):
    """ "12-Name" by its name; one with none last."""
    head, _sep, name = v.partition("-")
    return (0, name.lower()) if head.isascii() and head.isdigit() and name else (1, v.lower())


#: The galaxy column's ways to sort: (heading mark, menu word, key).
GALAXY_SORTS = (("#", "number", _galaxy_number), ("A-Z", "name", _galaxy_word))


def _release(v: str):
    """A game release ("7.13") by its numbers, "before 7.03" just below 7.03 and "after 7.14"
    just above 7.14; any other text, or none, last."""
    word, _sep, rest = v.strip().partition(" ")
    side = {"before": -1, "after": 1}.get(word)
    number = rest if side is not None else v.strip()
    parts = number.split(".")
    if not all(p.isascii() and p.isdigit() for p in parts):
        return (1, v.lower())
    return (0, tuple(int(p) for p in parts), side or 0)


#: The game version column's one way to sort: by release.
RELEASE_SORTS = (("", "", _release),)


class Sorter:
    """Clicking a heading sorts by that column (numbers as numbers), again to reverse; a
    column with ``modes`` (heading mark, menu word, key) goes through each of them, up then
    down. The sorted column's heading shows the direction. :meth:`again` sorts rows put in
    since the same way."""

    def __init__(self, tree: ttk.Treeview, modes: dict | None = None) -> None:
        self.tree, self.col, self.rev, self.mode = tree, None, False, 0
        self.modes = modes or {}
        self.watchers: list = []                # called when it sorts by another column or none
        self.titles = {col: tree.heading(col, "text") for col in tree["columns"]}
        for col in tree["columns"]:
            tree.heading(col, command=lambda c=col: self.by(c))
        style = str(tree.cget("style")) or "Treeview"
        if not style.startswith(theme.SORTED):  # its headings light up under the mouse
            tree.configure(style=theme.SORTED + style)
        # where the page put each row, for clear(): noted before a sort moves
        # them (_note_order); a row put in among the others keeps its place
        # (Assets' struck-out rows went to their group's end, the order they were put in)
        self._order: dict[str, int] = {}
        self._new: set[str] = set()             # rows put in since it was last noted
        self._moved = False                     # the rows are where a sort put them
        self._count = itertools.count()
        insert = tree.insert

        def counted(*args, **kw):
            iid = insert(*args, **kw)
            self._new.add(iid)
            return iid
        tree.insert = counted
        tree.sorter = self                      # the window's Clear sort finds it

    @staticmethod
    def _key(v: str):
        # a number before a colon too ("20: Breach", an expedition), as a number
        s = v.replace(",", "").replace("+", "").split(" ")[0].rstrip(":")
        try:
            return (0, float(s))
        except ValueError:
            return (1, v.lower())

    def following(self, col: str) -> tuple[bool, int]:
        """(reversed, mode) a click on ``col``'s heading sorts by."""
        if self.col != col:
            return False, 0
        if not self.rev:
            return True, self.mode
        return False, (self.mode + 1) % max(1, len(self.modes.get(col, ())))

    def by(self, col: str) -> None:
        self.rev, self.mode = self.following(col)
        self.col = col
        self.again()
        self._told()

    def state(self) -> tuple[str | None, bool, int]:
        return self.col, self.rev, self.mode

    def restore(self, state: tuple | None) -> None:
        """Sort as :meth:`state` said, or not at all (None); the rows are sorted by the next
        :meth:`again`, the headings at once."""
        self.col, self.rev, self.mode = state if state else (None, False, 0)
        self._mark()
        self._told()

    def order(self) -> dict[str, tuple]:
        """Where each row is now, for :meth:`put_back`."""
        tree = self.tree
        return {parent: tree.get_children(parent) for parent in ("", *tree.get_children(""))}

    def put_back(self, state: tuple, order: dict[str, tuple]) -> None:
        """Sorted as :meth:`state` said, each row where it was when :meth:`order` was taken
        (one put in since after them)."""
        self.restore(state)
        tree = self.tree
        with wait_cursor(tree):
            for parent, were in order.items():
                if parent and not tree.exists(parent):
                    continue
                place = {k: n for n, k in enumerate(were)}
                kids = sorted(tree.get_children(parent), key=lambda k: place.get(k, len(were)))
                for i, k in enumerate(kids):
                    tree.move(k, parent, i)
        self._moved = state[0] is not None

    def _note_order(self) -> None:
        """Each row's place as the page put it, before a sort moves the rows: as they are,
        unless a sort put them there (then only the rows put in since, after the others; all
        of a group's when it was filled again)."""
        tree, order = self.tree, {}
        for parent in ("", *tree.get_children("")):
            kids = tree.get_children(parent)
            as_put = not self._moved or all(k in self._new for k in kids)
            for k in kids:
                if as_put or k in self._new or k not in self._order:
                    order[k] = next(self._count)
                else:
                    order[k] = self._order[k]
        self._order, self._new = order, set()

    def _told(self) -> None:
        for watcher in self.watchers:
            watcher()

    def clear(self) -> bool:
        """Sort by nothing: the rows go back where the page put them, the arrow goes. False
        when nothing was sorted."""
        if self.col is None:
            return False
        self.restore(None)
        tree = self.tree
        with wait_cursor(tree):             # every row moved back: thousands of them
            self._note_order()
            for parent in ("", *tree.get_children("")):
                kids = sorted(tree.get_children(parent), key=lambda k: self._order.get(k, -1))
                for i, k in enumerate(kids):
                    tree.move(k, parent, i)
        self._moved = False
        return True

    def word(self, col: str, mode: int) -> str:
        """The menu's word for ``col``'s ``mode`` ("number"); "" for a plain column."""
        modes = self.modes.get(col, ())
        return modes[mode][1] if 0 <= mode < len(modes) else ""

    def _mark(self) -> None:
        for col, title in self.titles.items():
            text = title
            if col == self.col:
                modes = self.modes.get(col, ())
                mark = modes[self.mode][0] if 0 <= self.mode < len(modes) else ""
                text = f"{title} {mark + ' ' if mark else ''}{SORT_DOWN if self.rev else SORT_UP}"
            self.tree.heading(col, text=text)

    def again(self) -> None:
        self._mark()
        tree, col = self.tree, self.col
        if col is None:
            return
        modes = self.modes.get(col, ())
        key = modes[self.mode][2] if 0 <= self.mode < len(modes) else self._key
        with wait_cursor(tree):             # every row sorted and moved: thousands of them
            self._note_order()
            for parent in ("", *tree.get_children("")):
                kids = list(tree.get_children(parent))
                kids.sort(key=lambda k: key(str(tree.set(k, col))), reverse=self.rev)
                for i, k in enumerate(kids):
                    tree.move(k, parent, i)
        self._moved = True


def make_sortable(tree: ttk.Treeview, modes: dict | None = None) -> Sorter:
    return Sorter(tree, modes)


def follows_sorting(button: ttk.Button, *trees: ttk.Treeview) -> None:
    """A page's Clear sort, on only while one of its lists ``trees`` is sorted
    ("check if there are other buttons that need to be greyed out depending on the
    situation"; it answered "Nothing is sorted on this page")."""
    def show() -> None:
        sorted_ = any(tree.sorter.col is not None for tree in trees)
        button.state(["!disabled"] if sorted_ else ["disabled"])
    for tree in trees:
        tree.sorter.watchers.append(show)
    show()


def later_banner(master, text: str) -> ttk.Label:
    return ttk.Label(master, text=text, style="Later.TLabel")


class ToggleChip(ttk.Checkbutton):
    def __init__(self, master, text: str, var: tk.BooleanVar, command=None):
        super().__init__(master, text=text, variable=var, command=command)


#: The pointer over a greyed button, check box or menu button: the circle with a line across
#: it, each system's own "not allowed" (GGF 2026-12-29: no hand over what can be clicked, the
#: window's arrow as everywhere on Windows; only a greyed one shows it cannot be used). X11's
#: cursor font has no such circle: its X instead.
NOT_ALLOWED = {"win32": "no", "darwin": "notallowed"}.get(sys.platform, "X_cursor")
_CLICKABLE = ("TButton", "TCheckbutton", "TRadiobutton", "TMenubutton",
              "Button", "Checkbutton", "Radiobutton", "Menubutton")


def _greyed(w) -> bool:
    try:
        return bool(w.instate(["disabled"]))
    except AttributeError:              # a classic Tk widget: its state option
        return str(w.cget("state")) == "disabled"


def not_allowed_over_greyed(root: tk.Misc) -> None:
    """The "not allowed" pointer over each greyed button, check box and menu button of
    ``root``'s windows, the arrow over every other: looked at as the mouse comes in and moves,
    so one greyed or put back on meanwhile shows it. A pointer a widget was given for its own
    reasons is left alone."""
    cursor = NOT_ALLOWED
    try:                                # a Tk without that name: the X every Tk has
        probe = tk.Frame(root)
        probe.configure(cursor=cursor)
        probe.destroy()
    except tk.TclError:
        cursor = "X_cursor"

    def follow(event) -> None:
        w = event.widget
        try:
            if isinstance(w, str):
                return
            now = str(w.cget("cursor"))
            if now not in ("", cursor):
                return
            want = cursor if _greyed(w) else ""
            if now != want:
                w.configure(cursor=want)
        except (tk.TclError, AttributeError):   # going
            pass
    for cls in _CLICKABLE:
        root.bind_class(cls, "<Enter>", follow, add="+")
        root.bind_class(cls, "<Motion>", follow, add="+")
