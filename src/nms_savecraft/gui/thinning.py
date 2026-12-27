"""Thinning the vault from the History page, and pinning a version there (as NMS Save Vault
does, Q5: "the same action on Savecraft's History page"; Q2: "Pin
/ Unpin there"). The core plans and deletes (``api.plan_thin``, ``api.run_thin``); here the
plan is shown whole first, every entry ticked, and nothing goes until Delete is pressed (Q4:
"we must show what we're going to delete")."""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from . import messagebox
from . import actions
from .widgets import centre_over, closes_on_escape, px, scrolled_tree, wrap_to

log = logging.getLogger(__name__)

TITLE = "Thin the vault"
#: Whether a window opened with the user's own settings finishes an interrupted run at start:
#: off in the tests (conftest).
AT_START = True
TICK = "\N{CHECK MARK}"


def _root(app):
    return app.vault_root if app.vault_root is not None else api.vault_dir()


def _size(n: int) -> str:
    return f"{n / 1e9:,.2f} GB" if n >= 1e9 else f"{n / 1e6:,.1f} MB"


def thin(app) -> None:
    """Plan, show the list, delete what stays ticked when the user says so."""
    if app.working or getattr(app, "checking", False):
        app.set_status("A change is being written; thin the vault when it is done.")
        return
    if app.held:
        n = len(app.held)
        messagebox.showinfo("Changes not applied",
                            f"{n} change{'s are' if n != 1 else ' is'} not applied yet. "
                                   f"Apply {'them' if n != 1 else 'it'}, or take "
                                   f"{'them' if n != 1 else 'it'} back on the Changes page, "
                                   f"then thin the vault.", parent=app)
        return
    root = _root(app)
    try:
        plan = actions.busy(app, "Working out what the vault can let go...",
                            lambda: api.plan_thin(root))
    except (api.StoreError, OSError) as exc:
        messagebox.showerror("Thin the vault",
                             f"The vault cannot be thinned now: {actions.why(exc)}", parent=app)
        return
    finally:
        app.set_status()
    if plan.blocked:
        messagebox.showinfo("Thin the vault", "The vault cannot be thinned now:\n\n" + "\n".join(
            plan.blocked), parent=app)
        return
    if not plan.candidates:
        messagebox.showinfo("Thin the vault",
                            "Nothing to thin: every backup is one the schedule keeps "
                                   "(the last 7 days, then one a day, a week, a month), or one "
                                   "you pinned, named or noted, or one an undo needs.",
                            parent=app)
        return
    chosen = choose(app, plan)
    if not chosen:
        return
    box: dict = {"done": 0, "total": len(chosen)}

    def progress(p) -> None:
        box["done"], box["total"] = p.done, p.total

    def tick() -> None:
        if app.working:
            app.set_status(f"Thinning the vault: {box['done']} of {box['total']} entries...")
            app.after(200, tick)
    app.after(200, tick)
    try:
        result = actions.busy(app, "Thinning the vault...",
                              lambda: api.run_thin(root, plan, chosen, progress=progress))
    except (api.ThinError, api.StoreError, OSError) as exc:
        messagebox.showerror("Thinning stopped",
                             f"Thinning stopped: {actions.why(exc)}\n\nIf it had begun deleting, "
                                    f"the backups deleted until then are gone; every other "
                                    f"backup is still in the vault.", parent=app)
        app.reload()
        return
    lines = [f"{len(result.thinned)} entr{'ies' if len(result.thinned) != 1 else 'y'} deleted, "
             f"{_size(result.freed_bytes)} freed."]
    if result.left:
        lines.append(f"{len(result.left)} stayed: " + "; ".join(why for _i, why in result.left))
    if result.cancelled:
        lines.append("Stopped before the end.")
    messagebox.showinfo("Thin the vault", "\n\n".join(lines), parent=app)
    app.reload()


def choose(app, plan) -> list[str]:
    """The list window: every entry the plan may delete, ticked; the ones it keeps although the
    schedule alone would not, and why. The entry ids left ticked when Delete is pressed; []
    for Cancel or Esc."""
    win = ThinWindow(app, plan)
    app.wait_window(win)
    return win.chosen


class ThinWindow(tk.Toplevel):
    def __init__(self, app, plan) -> None:
        super().__init__(app)
        self.app, self.plan, self.chosen = app, plan, []
        self.title(messagebox.window_title(TITLE))
        self.transient(app)
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        self.heading = messagebox.heading(frame, app, "Thin the vault")
        heading = ttk.Label(frame, text=f"These {len(plan.candidates)} backups of {plan.entries} "
                                        f"may go by the schedule. Untick one to keep it.",
                            wraplength=px(self, 720), justify="left")
        heading.pack(anchor="w")
        # the two lists, split by a line the user drags ("I want to be
        # able to change the sizes of the 2 windows on the dialog page")
        self.split = ttk.PanedWindow(frame, orient="vertical")
        self.split.pack(fill="both", expand=True)
        # the words as wide as the lists (Why does the text fill only the
        # left-side???)
        wrap_to(heading, self.split, pad=px(self, 8), floor=px(self, 200))
        top = ttk.Frame(self.split)
        self.split.add(top, weight=3)
        tf, self.tree = scrolled_tree(top, [("go", "Delete", 60), ("date", "Date", 130),
                                              ("kind", "Kind", 80), ("saves", "Saves", 200),
                                              ("frees", "Frees", 80), ("why", "Why it goes", 260)],
                                      height=12)
        tf.pack(fill="both", expand=True, pady=(6, 8))
        self.rows: dict[str, str] = {}
        self.ticked: set[str] = set()
        for n, c in enumerate(plan.candidates):
            iid = f"c{n}"
            self.rows[iid] = c.id
            self.ticked.add(iid)
            saves = ", ".join(f"slot {s.slot} {s.name}".strip() for s in c.saves)
            self.tree.insert("", "end", iid=iid, values=(TICK, c.created, c.kind, saves,
                                                         _size(c.bytes), c.reason))
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<space>", lambda e: [self.toggle(i) for i in self.tree.selection()])
        if plan.kept:
            below = ttk.Frame(self.split)
            self.split.add(below, weight=1)
            ttk.Label(below, text="Kept although the schedule would let them go:",
                      style="Muted.TLabel").pack(anchor="w", pady=(6, 0))
            kf, self.kept = scrolled_tree(below, [("date", "Date", 130), ("label", "Label", 200),
                                                  ("why", "Why it stays", 380)], height=4)
            kf.pack(fill="both", expand=True, pady=(4, 8))
            for n, k in enumerate(plan.kept):
                self.kept.insert("", "end", iid=f"k{n}", values=(k.created, k.label,
                                                                 "; ".join(k.reasons)))
        else:
            self.kept = None
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        self.go = ttk.Button(bar, style="Accent.TButton", command=self._go)
        self.go.pack(side="right", padx=(0, 8))
        self._name_go()
        centre_over(self, app)
        closes_on_escape(self)
        self.grab_set()

    def _click(self, e) -> str | None:
        iid = self.tree.identify_row(e.y)
        if iid and self.tree.identify_column(e.x) == "#1":     # the Delete column
            self.toggle(iid)
            return "break"
        return None

    def toggle(self, iid: str) -> None:
        if iid in self.ticked:
            self.ticked.discard(iid)
        else:
            self.ticked.add(iid)
        self.tree.set(iid, "go", TICK if iid in self.ticked else "")
        self._name_go()

    def _ids(self) -> list[str]:
        return [self.rows[i] for i in self.rows if i in self.ticked]

    def _name_go(self) -> None:
        ids = self._ids()
        n = len(ids)
        self.go.configure(text=f"Delete {n} entr{'ies' if n != 1 else 'y'} "
                               f"(frees {_size(self.plan.freed_bytes(ids))})")
        self.go.state(["!disabled"] if n else ["disabled"])

    def _go(self) -> None:
        self.chosen = self._ids()
        self.destroy()


# --- pins ----------------------------------------------------------------------------------------


def pinned(app) -> frozenset[str]:
    """The versions pinned in the vault; none when it cannot be read."""
    try:
        return frozenset(api.pinned_versions(_root(app)))
    except (api.StoreError, OSError, ValueError) as exc:
        log.info("the pins cannot be read: %s", type(exc).__name__)
        return frozenset()


def set_pin(app, vid: str, on: bool) -> bool:
    """Pin (or unpin) a version: thinning never deletes a pinned one. Said when refused."""
    try:
        if on:
            api.pin_version(_root(app), vid)
        else:
            api.unpin_version(_root(app), vid)
    except KeyError:
        messagebox.showinfo("Pin", "The vault holds no copy of this version yet, so there is "
                                   "nothing to pin.", parent=app)
        return False
    except (api.StoreError, OSError, ValueError) as exc:
        messagebox.showinfo("Pin", f"The pin could not be {'set' if on else 'taken off'}: "
                                   f"{actions.why(exc)}", parent=app)
        return False
    app.set_status("Pinned: thinning never deletes this version." if on
                   else "Unpinned: the schedule decides about this version again.")
    return True


# --- at the start ------------------------------------------------------------------------------


def finish_at_start(app) -> None:
    """Finish a run of thinning another window left part-way, off the window's thread; said in
    the status bar when it did anything, logged when it could not."""
    box: dict = {}

    def work() -> None:
        try:
            box["result"] = api.finish_thinning(_root(app))
        except Exception as exc:  # noqa: BLE001 - the window goes on; said in the log
            box["error"] = exc
    thread = threading.Thread(target=work, name="savecraft-thinning", daemon=True)
    thread.start()
    app.side_jobs += 1                  # the vault changes under the window meanwhile
    app.vault_jobs = getattr(app, "vault_jobs", 0) + 1     # and no change writes it beside
    app.indicate()

    def wait() -> None:
        if thread.is_alive():
            app.after(200, wait)
            return
        app.side_jobs -= 1
        app.vault_jobs = max(0, getattr(app, "vault_jobs", 1) - 1)
        app.indicate()
        if "error" in box:
            log.warning("an interrupted thinning could not be finished: %s",
                        type(box["error"]).__name__)
            return
        result = box.get("result")
        if result is not None and result.thinned:
            app.set_status(f"An interrupted thinning of the vault was finished: "
                           f"{len(result.thinned)} entries, {_size(result.freed_bytes)} freed.")
    app.after(200, wait)
