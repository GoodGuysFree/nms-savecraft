"""A frame whose content scrolls up and down (on the Ship slots page's cards and
side list: "It should."), and the mouse wheel over it scrolling it."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import widgets

#: Tk 8.6 on X11 (Linux) sends the wheel as buttons 4 (up) and 5 (down), never <MouseWheel>,
#: and the sideways wheel as Shift and them: each taken as the notch Tk sends on Windows.
X11_WHEEL = ((4, 120), (5, -120))


class Scrolled(ttk.Frame):
    """Content put in ``inner`` scrolls up and down in a view, with a scrollbar while it does not
    fit. ``inner`` is as wide as the view, which the window sizes (never as its content), and
    as tall as its content. The scrollbar's room is kept while it is hidden: the content's
    width never changes with it (the cards' lines would wrap again and every picture be fitted
    again each time it shows), nor does the height this frame asks for (in a pane that
    shares its room by what each asks, the view grew and shrank without end as the bar came
    and went, and the window stopped answering)."""

    def __init__(self, master, app, *, back: str = "bg", inner_style: str = "", **kw):
        """``back``: the palette's colour behind the content ("card" in a card);
        ``inner_style``: the content frame's style ("Card.TFrame")."""
        super().__init__(master, **kw)
        self.canvas = app.paint(tk.Canvas(self, highlightthickness=0, borderwidth=0, width=1,
                                          height=1), background=back)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._moved)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, minsize=self.bar.winfo_reqwidth())
        self.rowconfigure(0, weight=1, minsize=self.bar.winfo_reqheight())
        self.inner = ttk.Frame(self.canvas, **({"style": inner_style} if inner_style else {}))
        self._item = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", self._view_resized, add="+")
        self.inner.bind("<Configure>", self._content_resized, add="+")
        # the scrollbar's own wheel steps four at a time: the same step as over the content
        self.bar.bind("<MouseWheel>", self.wheel)
        self.bar.bind("<Shift-MouseWheel>", lambda e: "break")
        x11_wheel(self.bar, self.bar.bind, self.wheel, lambda e: "break")
        _listen(self)

    @property
    def gutter(self) -> int:
        """The width the scrollbar takes, shown or not."""
        return self.bar.winfo_reqwidth()

    def fits(self) -> bool:
        """Whether all of the content is in view: nothing to scroll."""
        first, last = (float(v) for v in self.canvas.yview())
        return first <= 0.0 and last >= 1.0

    def bring(self, widget) -> None:
        """Scroll so that ``widget``, in the content, is in view (the search box's flash of a
        control below the view)."""
        self.update_idletasks()
        total, view = self.inner.winfo_height(), self.canvas.winfo_height()
        if total <= max(view, 1):
            return
        y = widget.winfo_rooty() - self.inner.winfo_rooty()
        h = widget.winfo_height()
        top = self.canvas.canvasy(0)
        room = 8                            # a little of what is round it, and the flash's box
        if y - room < top:
            self.canvas.yview_moveto(max(0, y - room) / total)
        elif y + h + room > top + view:
            self.canvas.yview_moveto(min(y + h + room - view, total - view) / total)
        self.update_idletasks()

    def wheel(self, event) -> str:
        """A notch of the wheel: a step, as on the Inventories grid; a view that fits stays."""
        from .app import wheel_steps
        if not self.fits():
            self.canvas.yview_scroll(wheel_steps(event.delta), "units")
        return "break"

    def _view_resized(self, event) -> None:
        self.canvas.itemconfigure(self._item, width=event.width)

    def _content_resized(self, event) -> None:
        self.canvas.configure(scrollregion=(0, 0, event.width, event.height))
        # content that shrank under a view scrolled down is brought back into it
        # (a shorter save after scrolling down "became empty", its cards above
        # the view, which stayed where it was)
        view, top = self.canvas.winfo_height(), self.canvas.canvasy(0)
        if top > 0 and top + view > event.height:
            self.canvas.yview_moveto(
                (event.height - view) / event.height if event.height > view > 1 else 0.0)

    def _moved(self, first, last) -> None:
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.bar.grid_remove()
        else:
            self.bar.grid()
        self.bar.set(first, last)


#: Room a window's body leaves on the screen's work area, in pixels at 100%: its title bar and
#: a little round it.
SCREEN_MARGIN = 80
#: The least height a window's body is given, in pixels at 100%.
LEAST_BODY = 120


def window_body(win, app, *, padding: int = 14):
    """A window's ``(body, foot)``: ``body`` in a view that scrolls once the window would be
    taller than the screen's work area (Edit ship at a 768-px screen put its buttons below it),
    ``foot`` under it and always in view, for the window's buttons. The view asks for its
    content's whole size while that fits, so on a big screen the window is as it was; call
    :func:`fit_body` before placing the window. The window's title line goes before
    ``win.view``."""
    foot = ttk.Frame(win, padding=padding)
    foot.pack(side="bottom", fill="x")
    view = Scrolled(win, app)
    view.pack(fill="both", expand=True)
    body = ttk.Frame(view.inner, padding=(padding, padding, padding, 0))
    body.pack(fill="both", expand=True)
    win.view = view
    # what the window shows later (a type's parts, a longer note) is fitted again
    view.inner.bind("<Configure>", lambda _e: fit_body(win, settled=True), add="+")
    return body, foot


def fit_body(win, *, settled: bool = False) -> None:
    """``win.view`` asks for its content's size, no taller than leaves the window, with its
    title bar, on the work area of the screen its parent is on. Its content's size never
    follows the view's height, so this asks once and stays (no resize loop)."""
    view = win.view
    if not settled:
        win.update_idletasks()
    inner = view.inner
    others = max(0, win.winfo_reqheight() - view.winfo_reqheight())
    parent = win.master.winfo_toplevel() if win.master is not None else win
    _left, top, _right, bottom = widgets.work_area(
        win, parent.winfo_rootx() + parent.winfo_width() // 2,
        parent.winfo_rooty() + parent.winfo_height() // 2)
    room = bottom - top - widgets.px(win, SCREEN_MARGIN) - others
    width = inner.winfo_reqwidth()
    height = max(widgets.px(win, LEAST_BODY), min(inner.winfo_reqheight(), room))
    if (int(view.canvas.cget("width")), int(view.canvas.cget("height"))) != (width, height):
        view.canvas.configure(width=width, height=height)
    if not settled:
        win.update_idletasks()


#: The fewest rows a window's list is cut to.
LEAST_ROWS = 4


def fit_rows(win, tree) -> None:
    """A window made of a list (``tree``) and little else: the list shows fewer rows, and
    scrolls, where the window would be taller than the screen's work area. Call it before
    placing the window."""
    win.update_idletasks()
    parent = win.master.winfo_toplevel() if win.master is not None else win
    _left, top, _right, bottom = widgets.work_area(
        win, parent.winfo_rootx() + parent.winfo_width() // 2,
        parent.winfo_rooty() + parent.winfo_height() // 2)
    over = win.winfo_reqheight() - (bottom - top - widgets.px(win, SCREEN_MARGIN))
    if over <= 0:
        return
    rows, tall = int(tree.cget("height")), tree.winfo_reqheight()
    tree.configure(height=rows - 1)
    win.update_idletasks()
    row = max(1, tall - tree.winfo_reqheight())
    tree.configure(height=max(LEAST_ROWS, rows - -(-over // row)))
    win.update_idletasks()


def x11_wheel(widget, bind, wheel, sideways=None) -> None:
    """On X11, ``wheel`` (and ``sideways``) also take the wheel's buttons (with Shift), as the
    <MouseWheel> (<Shift-MouseWheel>) event they are bound to elsewhere; ``bind(sequence,
    handler)`` binds one (a widget's bind, or bind_all). Elsewhere nothing: Tk on Windows names
    the mouse's back and forward buttons 4 and 5."""
    if widgets.windowing_system(widget) != "x11":
        return
    for button, delta in X11_WHEEL:
        bind(f"<Button-{button}>", _as_notch(wheel, delta))
        if sideways is not None:
            bind(f"<Shift-Button-{button}>", _as_notch(sideways, delta))


def _as_notch(handler, delta: int):
    def notch(event):
        event.delta = delta
        return handler(event)
    return notch


def _within(widget) -> Scrolled | None:
    """The innermost :class:`Scrolled` that ``widget`` is in; None outside every one."""
    while widget is not None and not isinstance(widget, Scrolled):
        widget = getattr(widget, "master", None)
    return widget


def _wheel(event) -> str | None:
    area = _within(event.widget)
    return None if area is None else area.wheel(event)


def _sideways(event) -> str | None:
    """The sideways wheel (Tk's Shift and the wheel): nothing here is wider than its view, and
    it never scrolls up or down."""
    return None if _within(event.widget) is None else "break"


def _focused(event) -> None:
    """A control given the keyboard (Tab) in a view that scrolls: scrolled into sight
    (Tab left it below the view, in Settings or a card's buttons)."""
    widget = event.widget
    area = _within(getattr(widget, "master", None)) if isinstance(widget, tk.Misc) else None
    if area is not None and widget is not area and widget is not area.inner:
        try:
            area.bring(widget)
        except tk.TclError:             # going with its page
            pass


def _listen(widget) -> None:
    """The wheel goes to the widget under the pointer (Tk 8.6 on Windows), often a label in a
    card: one handler for the window finds the view it is in."""
    root = widget._root()
    if getattr(root, "_scrolled_wheel", False):
        return
    root._scrolled_wheel = True
    root.bind_all("<MouseWheel>", _wheel, add="+")
    root.bind_all("<Shift-MouseWheel>", _sideways, add="+")
    x11_wheel(root, lambda sequence, handler: root.bind_all(sequence, handler, add="+"),
              _wheel, _sideways)
    root.bind_all("<FocusIn>", _focused, add="+")
