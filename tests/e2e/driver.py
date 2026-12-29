"""A WebDriver-like driver for Savecraft's Tk window: scenarios find widgets by the words the
user sees, click, type, pick from right-click menus and answer dialogs, as a person would.

Tk is single-threaded and the app's dialogs are modal (``wait_window``), so a click that opens
one does not return until the dialog closes. A scenario is therefore a generator the driver
steps from Tk's own event loop: whatever may block (a click, a key, a menu entry) is *yielded*,
the driver schedules the scenario's next step and only then performs it, so the next step runs
inside the dialog's loop and can answer it. Finding and reading widgets never blocks and is
called directly::

    def scenario(d):
        yield from d.go("Saves")
        yield d.click(d.find("Rename save..."))
        box = yield d.wait_dialog("Rename")
        yield d.type(d.find(cls="Entry", within=box), "Renamed")
        yield d.click(d.find("Rename", cls="Button", within=box))

    driver.run(scenario)

Native OS dialogs (file pickers) cannot be driven: tests stub them. Generated mouse events
reach only mapped windows, so the window is shown, fully transparent unless
``NMSSAVECRAFT_E2E_SHOW=1`` (then it is visible and slowed down, to watch a scenario run).
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, field
from typing import Any

SHOW_ENV = "NMSSAVECRAFT_E2E_SHOW"
SHOWN = os.environ.get(SHOW_ENV, "").strip() not in ("", "0")


@dataclass
class Action:
    """Something that may block (open a modal dialog): performed by the driver when yielded."""
    what: str
    perform: Callable[[], Any]
    done: bool = False


@dataclass
class Wait:
    """Yielded: resume once ``ready()`` returns something truthy (that value is sent back)."""
    what: str
    ready: Callable[[], Any]
    timeout: float


@dataclass
class Row:
    iid: str
    text: str
    values: tuple[str, ...]

    @property
    def words(self) -> str:
        return " | ".join((self.text, *self.values))


@dataclass
class _Run:
    gen: Generator
    deadline: float
    done: bool = False
    value: Any = None
    error: BaseException | None = None
    left: list[str] = field(default_factory=list)     # windows open at its end
    errors_at: int = 0                                  # the window's errors before it


class ScenarioError(AssertionError):
    pass


def text_of(widget: tk.Misc) -> str:
    """The words a widget shows: its text, an entry's contents, a window's title."""
    try:
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            return str(widget.title())
        if widget.winfo_class() in ("Entry", "TEntry", "TCombobox", "Spinbox", "TSpinbox"):
            return str(widget.get())
        return str(widget.cget("text"))
    except (tk.TclError, AttributeError):
        return ""


class Driver:
    def __init__(self, app: tk.Tk, *, step_s: float = 20.0, scenario_s: float = 120.0) -> None:
        self.app = app
        self.step_s = step_s
        self.scenario_s = scenario_s
        self.pause_ms = 400 if SHOWN else 10
        self.menus: list[tk.Menu] = []      # right-click menus "posted", newest last
        self.errors: list[str] = []         # failures the window reported (callbacks)
        self._actions: list[Action] = []
        self._original_report = app.report_callback_exception
        app.report_callback_exception = self._report
        # a page being shown (show() may run the event loop while it reads): counted, so a
        # scenario waits for it to end before its next click
        self._showing = 0
        shown = app.show

        def show(*args, **kw):
            self._showing += 1
            try:
                return shown(*args, **kw)
            finally:
                self._showing -= 1
        app.show = show
        if not SHOWN:
            app.attributes("-alpha", 0.0)
            app.bind_class("Toplevel", "<Map>", self._hide, add="+")

    # -- set-up the fixture calls ---------------------------------------------------------

    def capture_menus(self, monkeypatch) -> None:
        """A right-click menu is recorded instead of posted (a posted menu is a native,
        blocking menu on a Mac); :meth:`choose` then picks from it."""
        driver = self

        def tk_popup(menu, x, y, entry=""):
            driver.menus.append(menu)
        monkeypatch.setattr(tk.Menu, "tk_popup", tk_popup)

    def _hide(self, event) -> None:
        try:
            event.widget.attributes("-alpha", 0.0)
        except (tk.TclError, AttributeError):
            pass

    def _report(self, kind, value, tb) -> None:
        self.errors.append(f"{kind.__name__}: {value}")
        self._original_report(kind, value, tb)

    # -- finding --------------------------------------------------------------------------

    def windows(self) -> list[tk.Misc]:
        """The main window and every other window open, newest last."""
        found: list[tk.Misc] = [self.app]

        def walk(w):
            for child in w.winfo_children():
                if isinstance(child, tk.Toplevel) and child.winfo_exists():
                    found.append(child)
                walk(child)
        walk(self.app)
        return found

    def widgets(self, within: tk.Misc | None = None) -> Iterator[tk.Misc]:
        """The widgets of one window (the main one by default), never another window's: a
        dialog is searched when it is named as ``within``."""
        stack = [within or self.app]
        while stack:
            w = stack.pop()
            yield w
            stack.extend(reversed([c for c in w.winfo_children()
                                   if not isinstance(c, tk.Toplevel)]))

    def find_all(self, text: str | None = None, *, cls: str | None = None,
                 within: tk.Misc | None = None, exact: bool = False,
                 visible: bool = True) -> list[tk.Misc]:
        out = []
        for w in self.widgets(within):
            try:
                if visible and not w.winfo_ismapped():
                    continue
                if cls is not None and w.winfo_class() not in (cls, "T" + cls):
                    continue
            except tk.TclError:
                continue
            if text is not None:
                shown = " ".join(text_of(w).split())
                want = " ".join(text.split())
                if (shown != want) if exact else (want.casefold() not in shown.casefold()):
                    continue
            out.append(w)
        return out

    def find(self, text: str | None = None, *, cls: str | None = None,
             within: tk.Misc | None = None, exact: bool = False) -> tk.Misc:
        """The one widget showing ``text`` (exact match preferred over a part of the words)."""
        found = self.find_all(text, cls=cls, within=within, exact=exact)
        if len(found) > 1 and not exact and text is not None:
            whole = [w for w in found if " ".join(text_of(w).split()) == " ".join(text.split())]
            found = whole or found
        if len(found) == 1:
            return found[0]
        if not found:
            raise ScenarioError(f"no widget shows {text!r} (cls={cls}); shown here:\n"
                                + self.describe(within))
        raise ScenarioError(f"{len(found)} widgets show {text!r} (cls={cls}): "
                            + ", ".join(f"{w.winfo_class()} {text_of(w)!r}" for w in found[:8]))

    def field(self, label: str, within: tk.Misc | None = None) -> tk.Misc:
        """The text box a label names: on the label's grid row, else packed right after it."""
        name = self.find(label, cls="Label", within=within, exact=True)
        parent = name.nametowidget(name.winfo_parent())
        boxes = ("Entry", "TEntry", "Spinbox", "TSpinbox", "TCombobox")
        info = name.grid_info()
        if info:
            row, col = int(info["row"]), int(info["column"])
            found = sorted(((int(w.grid_info()["column"]), w) for w in parent.grid_slaves(row=row)
                            if w.winfo_class() in boxes and int(w.grid_info()["column"]) > col),
                           key=lambda t: t[0])
            if found:
                return found[0][1]
        siblings = parent.pack_slaves()
        after = siblings[siblings.index(name) + 1:] if name in siblings else []
        for w in after:
            if w.winfo_class() in boxes:
                return w
        raise ScenarioError(f"no text box next to {label!r}")

    def describe(self, within: tk.Misc | None = None, limit: int = 60) -> str:
        """What the user would read: the words of the visible widgets (for failures)."""
        lines = []
        for w in self.find_all(within=within):
            words = " ".join(text_of(w).split())
            if words:
                lines.append(f"  {w.winfo_class()}: {words[:90]}")
            if len(lines) >= limit:
                lines.append("  ...")
                break
        return "\n".join(lines) or "  (nothing)"

    def dialogs(self) -> list[tk.Toplevel]:
        """The windows open over the main one that a person answers: not a tip (a borderless,
        override-redirect window, such as a cut-off cell's whole text under the mouse)."""
        out = []
        for w in self.windows()[1:]:
            try:
                if w.winfo_ismapped() and not w.wm_overrideredirect():
                    out.append(w)
            except tk.TclError:
                pass
        return out

    def status(self) -> str:
        return str(self.app.status_text.get())

    # -- lists (ttk.Treeview) ---------------------------------------------------------------

    def rows(self, tree: tk.Misc, parent: str = "") -> list[Row]:
        out = []
        for iid in tree.get_children(parent):
            out.append(Row(iid, str(tree.item(iid, "text")),
                           tuple(str(v) for v in tree.item(iid, "values"))))
            out.extend(self.rows(tree, iid))
        return out

    def row(self, tree: tk.Misc, words: str) -> Row:
        found = [r for r in self.rows(tree) if words.casefold() in r.words.casefold()]
        if len(found) != 1:
            raise ScenarioError(f"{len(found)} rows show {words!r}; rows:\n"
                                + "\n".join("  " + r.words for r in self.rows(tree)[:40]))
        return found[0]

    # -- lists (tk.Listbox) -----------------------------------------------------------------

    def lines(self, box: tk.Listbox) -> list[str]:
        return [str(box.get(i)) for i in range(box.size())]

    # -- actions: yield these ------------------------------------------------------------------

    def pick(self, box: tk.Listbox, words: str) -> Action:
        """Select the one line of a list box that shows ``words``, as a click on it does."""
        def perform():
            found = [i for i, line in enumerate(self.lines(box))
                     if words.casefold() in line.casefold()]
            if len(found) != 1:
                raise ScenarioError(f"{len(found)} lines show {words!r}: {self.lines(box)}")
            box.selection_clear(0, "end")
            box.selection_set(found[0])
            box.activate(found[0])
            box.see(found[0])
            box.event_generate("<<ListboxSelect>>")
        return self._action(f"pick {words!r}", perform)


    def _action(self, what: str, perform: Callable[[], Any]) -> Action:
        action = Action(what, perform)
        self._actions.append(action)
        return action

    def click(self, widget: tk.Misc) -> Action:
        """A left click: a button's command, else the mouse events at its middle."""
        def perform():
            if not widget.winfo_exists():
                raise ScenarioError(f"the {widget.winfo_class()} to click is gone")
            if hasattr(widget, "invoke") and widget.winfo_class() in (
                    "Button", "TButton", "Checkbutton", "TCheckbutton", "Radiobutton",
                    "TRadiobutton"):
                if str(widget.cget("state")) == "disabled":
                    raise ScenarioError(f"{text_of(widget)!r} is greyed")
                return widget.invoke()
            x, y = widget.winfo_width() // 2, widget.winfo_height() // 2
            for seq in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                widget.event_generate(seq, x=x, y=y, rootx=widget.winfo_rootx() + x,
                                      rooty=widget.winfo_rooty() + y)
        return self._action(f"click {text_of(widget)!r}", perform)

    def page_key(self, label: str) -> str:
        key = next((k for k, text, _c in self.app.page_defs if text == label), None)
        if key is None:
            raise ScenarioError(f"no page {label!r}: {[t for _k, t, _c in self.app.page_defs]}")
        return key

    def go(self, label: str):
        """Show a page as a person does: its name clicked, then the page there and the window
        ready (``yield from d.go("Saves")``)."""
        yield from self.nav(label)
        yield self.wait_page(label)

    def nav(self, label: str):
        """Click a page's name in the side bar, once the window takes clicks: while Savecraft
        works it holds the window (the hourglass, after a moment a box) and a click then is
        lost, as a person's is (``yield from d.nav("Saves")``). :meth:`wait_page` then waits
        until the page is shown."""
        yield self.wait("the window to take clicks", lambda: not self.held() or None, 120)
        yield self.click(self.app.nav_buttons[self.page_key(label)])

    def held(self) -> bool:
        """Whether the window takes no click now: held while Savecraft works (App.indicate)."""
        app = self.app
        try:
            busy = bool(int(app.tk.call("tk", "busy", "status", app._w)))
        except tk.TclError:
            return False
        grab = getattr(app, "_grabber", None)
        return busy or (grab is not None and str(app.grab_current() or "") == str(grab))

    def type(self, widget: tk.Misc, text: str, *, clear: bool = True) -> Action:
        def perform():
            widget.focus_set()          # never focus_force: that takes the keyboard from
            if clear:                   # whatever the person at the machine is using
                widget.delete(0, "end")
            widget.insert("end", text)
            widget.event_generate("<KeyRelease>")
        return self._action(f"type {text!r}", perform)

    def key(self, widget: tk.Misc, sequence: str) -> Action:
        def perform():
            widget.focus_set()
            widget.event_generate(sequence)
        return self._action(f"key {sequence}", perform)

    def select(self, tree: tk.Misc, words: str) -> Action:
        def perform():
            r = self.row(tree, words)
            tree.see(r.iid)
            tree.selection_set(r.iid)
            tree.focus(r.iid)
            tree.event_generate("<<TreeviewSelect>>")
        return self._action(f"select {words!r}", perform)

    def right_click(self, widget: tk.Misc, row_words: str | None = None) -> Action:
        """A right-click (its menu is recorded, see :meth:`capture_menus`); on a list, on the
        row showing ``row_words``, selecting it first as the mouse does."""
        def perform():
            from nms_savecraft.gui import widgets
            x, y = widget.winfo_width() // 2, 5
            if row_words is not None:
                r = self.row(widget, row_words)
                widget.see(r.iid)
                widget.selection_set(r.iid)
                widget.focus(r.iid)
                widget.event_generate("<<TreeviewSelect>>")
                widget.update_idletasks()
                box = widget.bbox(r.iid)
                if not box:
                    raise ScenarioError(f"row {row_words!r} is not on screen")
                x, y = box[0] + min(box[2] // 2, 40), box[1] + box[3] // 2
            widgets.right_click(widget, x, y, widget.winfo_rootx() + x, widget.winfo_rooty() + y)
        return self._action(f"right-click {row_words or text_of(widget)!r}", perform)

    def menu_labels(self, menu: tk.Menu | None = None) -> dict[str, str | None]:
        """The entries of the last right-click menu: label -> None when it can be picked, else
        why it is greyed (a greyed entry says why after its label, "Move...: the ship in use
        stays"; "" when it says nothing)."""
        menu = menu or self._last_menu()
        out: dict[str, str | None] = {}
        for i in self._entries(menu):
            label = str(menu.entrycget(i, "label"))
            if self._greyed(menu, i):
                base, _sep, why = label.partition(": ")
                out[base] = why
            else:
                out[label] = None
        return out

    @staticmethod
    def _entries(menu: tk.Menu) -> list[int]:
        end = menu.index("end")
        return [i for i in range(0 if end is None else end + 1)
                if menu.type(i) in ("command", "cascade", "checkbutton", "radiobutton")]

    @staticmethod
    def _greyed(menu: tk.Menu, i: int) -> bool:
        return i in getattr(menu, "greyed", set()) or str(menu.entrycget(i, "state")) == "disabled"

    def _last_menu(self) -> tk.Menu:
        if not self.menus:
            raise ScenarioError("no right-click menu was opened")
        return self.menus[-1]

    def choose(self, label: str, menu: tk.Menu | None = None) -> Action:
        """Pick ``label`` in the last right-click menu (a cascade's entries by "A > B")."""
        def perform():
            m = menu or self._last_menu()
            parts = [p.strip() for p in label.split(">")]
            for depth, part in enumerate(parts):
                index = next((i for i in self._entries(m)
                              if str(m.entrycget(i, "label")) == part), None)
                if index is None:       # a greyed one, with its reason after the label
                    index = next((i for i in self._entries(m) if self._greyed(m, i) and str(
                        m.entrycget(i, "label")).startswith(part + ": ")), None)
                if index is None:
                    raise ScenarioError(f"no {part!r} in the menu: {list(self.menu_labels(m))}")
                if self._greyed(m, index):
                    raise ScenarioError(f"{part!r} is greyed in the menu: "
                                        f"{self.menu_labels(m)[part]!r}")
                if depth < len(parts) - 1:
                    m = m.nametowidget(m.entrycget(index, "menu"))
                else:
                    self.menus.clear()
                    return m.invoke(index)
        return self._action(f"choose {label!r}", perform)

    def call(self, what: str, fn: Callable[[], Any]) -> Action:
        """Anything else that may open a dialog (a page method the user reaches by a key)."""
        return self._action(what, fn)

    # -- waits: yield these --------------------------------------------------------------------

    def wait(self, what: str, ready: Callable[[], Any], timeout: float | None = None) -> Wait:
        return Wait(what, ready, self.step_s if timeout is None else timeout)

    def wait_dialog(self, title: str | None = None, timeout: float | None = None) -> Wait:
        """The newest window open whose title (or bold heading) holds ``title``, once it has
        been laid out: a dialog is mapped with its heading before the rest of it (on Windows
        its buttons and boxes are mapped a turn later)."""
        seen: set[str] = set()

        def ready():
            for w in reversed(self.dialogs()):
                if title is None or title.casefold() in text_of(w).casefold() or \
                        self.find_all(title, within=w):
                    if str(w) in seen:
                        return w
                    seen.add(str(w))
                    w.update_idletasks()
                    return None
            return None
        return self.wait(f"a dialog {title!r}", ready, timeout)

    def wait_closed(self, window: tk.Misc, timeout: float | None = None) -> Wait:
        return self.wait("the dialog to close", lambda: not window.winfo_exists() or None,
                         timeout)

    def wait_loaded(self, timeout: float | None = None) -> Wait:
        """The saves read (again): a snapshot there, nothing being read and no read due (a
        write marks the window stale; its read follows)."""
        app = self.app
        return self.wait("the saves to be read",
                         lambda: app.snapshot is not None and not app._loading
                         and not app.stale and not getattr(app, "_again", False),
                         timeout or 60)

    def idle(self) -> bool:
        """Nothing being made or shown: a click now is taken (a page still being shown, a
        change being made, keep the side bar's clicks waiting)."""
        return not getattr(self.app, "working", False) and not self.app.writing_now()

    def wait_page(self, label: str, timeout: float | None = None) -> Wait:
        """The page shown and laid out: its button rows wrap to its width a turn after it
        shows (on Windows a button found at once could still be unmapped)."""
        key = self.page_key(label)
        settled = [False]

        def ready():
            if not (self.app.current == key and self.idle() and not self._showing):
                settled[0] = False
                return None
            if settled[0]:
                return True
            settled[0] = True
            self.app.update_idletasks()
            return None
        return self.wait(f"the {label} page", ready, timeout or 60)

    def wait_status(self, words: str, timeout: float | None = None) -> Wait:
        return self.wait(f"the status line to say {words!r}",
                         lambda: words.casefold() in self.status().casefold() or None, timeout)

    # -- running ------------------------------------------------------------------------------

    def run(self, scenario: Callable[..., Generator], *args, **kw) -> Any:
        """Run ``scenario(self, *args)`` to the end; its return value. Fails on a timeout, an
        action never yielded, a dialog left open or an error the window reported."""
        run = _Run(scenario(self, *args, **kw), time.monotonic() + self.scenario_s,
                   errors_at=len(self.errors))
        self._actions.clear()
        errors_before = run.errors_at
        self.app.after(0, self._resume, run, None, None)
        self.app.after(500, self._watchdog, run)
        while not run.done:
            self.app.update()
            time.sleep(0.005)
        self._close_left(run)
        self.app.update()
        if run.error is not None:
            raise run.error
        # the window must be free again: left saying "A change is being written" with no
        # change running and no dialog open, it ignores the side bar (a tester saw it, 0.1.5)
        deadline = time.monotonic() + 10
        while getattr(self.app, "working", False) and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.02)
        if getattr(self.app, "working", False):
            raise ScenarioError("the window was left working (\"A change is being written\") "
                                "with no dialog open: it ignores the side bar")
        never = [a.what for a in self._actions if not a.done]
        if never:
            raise ScenarioError(f"actions made but never yielded: {never}")
        if run.left:
            raise ScenarioError("the scenario ended with windows open: " + ", ".join(run.left))
        new = self.errors[errors_before:]
        if new:
            raise ScenarioError("the window reported errors: " + "; ".join(new))
        return run.value

    def _close_left(self, run: _Run) -> None:
        """Close what the scenario left open: a modal dialog's loop holds the stack under it,
        so nothing returns until it closes."""
        for w in reversed(self.dialogs()):
            run.left.append(repr(text_of(w)))
            try:
                w.destroy()
            except tk.TclError:
                pass

    def _end(self, run: _Run, value: Any = None, error: BaseException | None = None) -> None:
        run.done, run.value, run.error = True, value, error
        self.app.after(0, self._close_left, run)

    def _resume(self, run: _Run, value: Any, error: BaseException | None) -> None:
        if run.done:
            return
        try:
            step = run.gen.throw(error) if error is not None else run.gen.send(value)
        except StopIteration as stop:
            self._end(run, value=stop.value)
            return
        except BaseException as exc:        # noqa: BLE001 - handed to the test
            self._end(run, error=exc)
            return
        self.app.after(self.pause_ms, self._dispatch, run, step)

    def _dispatch(self, run: _Run, step: Any) -> None:
        if run.done:
            return
        if isinstance(step, Action):
            # the next step first: performing may block in a dialog's own loop. It goes on
            # once the action is over, or once a dialog is open over it (never while the
            # action still runs the event loop for its own work, a busy wait)
            holder: dict[str, Any] = {"running": True, "resumed": False}
            before = set(map(str, self.dialogs()))

            def go_on():
                if run.done:
                    return
                if holder["running"] and not (set(map(str, self.dialogs())) - before):
                    self.app.after(20, go_on)
                    return
                holder["resumed"] = True
                self._resume(run, holder.get("value"), holder.get("error"))
            self.app.after(self.pause_ms, go_on)
            step.done = True
            try:
                holder["value"] = step.perform()
            except BaseException as exc:    # noqa: BLE001 - handed to the scenario
                holder["error"] = exc
                if holder["resumed"]:       # the scenario went on over a dialog: said at its end
                    self.errors.append(f"{step.what} failed after its dialog: {exc!r}")
            finally:
                holder["running"] = False
        elif isinstance(step, Wait):
            self._poll(run, step, time.monotonic() + step.timeout)
        else:
            self._resume(run, None, ScenarioError(
                f"a scenario yields actions and waits, not {step!r}"))

    def _poll(self, run: _Run, wait: Wait, deadline: float) -> None:
        if run.done:
            return
        try:
            value = wait.ready()
        except tk.TclError:
            value = None
        if value:
            self._resume(run, value, None)
        elif len(self.errors) > run.errors_at:     # the window failed: no use waiting on
            self._resume(run, None, ScenarioError(
                f"while waiting for {wait.what} the window reported: "
                + "; ".join(self.errors[run.errors_at:])))
        elif time.monotonic() > deadline:
            self._resume(run, None, ScenarioError(
                f"timed out waiting for {wait.what}; status: {self.status()!r}; windows: "
                + ", ".join(repr(text_of(w)) for w in self.windows())
                + "\n" + self.describe(self.dialogs()[-1] if self.dialogs() else None)))
        else:
            self.app.after(50, self._poll, run, wait, deadline)

    def _watchdog(self, run: _Run) -> None:
        """A scenario stuck past its time: its dialogs are closed (which ends their loops)."""
        if run.done:
            return
        if time.monotonic() > run.deadline:
            self._end(run, error=ScenarioError(f"the scenario took over {self.scenario_s}s"))
            return
        self.app.after(500, self._watchdog, run)
