"""Fix a mission: the missions the game's log shows, as the log names them, and the game's own
repairs the save shows a need for; a mission's steps beside them, each done, where the save is,
or still to do, and what each gives. Move mission here puts the mission at the step picked
(back: the steps from there run again; on: the skipped ones never run); Finish and Restart as
before (P35, GGF 2026-12-23). The window only picks: actions.fix_mission makes the change."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import missions as missions_
from . import messagebox
from .widgets import centre_over, closes_on_escape, px, scrolled_tree, wrap_to

TITLE = "Fix a mission"
MOVE, MARKER, FINISH, RESTART, REPAIR = ("Move mission here", "Make its marker again",
                                         "Finish it", "Restart it", "Run this repair again")
ALL_STEPS = "Show all steps"
#: How a step's state shows in the list.
STATES = {"done": "\u2713 done", "now": "\u25b6 now", "to do": ""}
LOG, REPAIRS = "log", "repairs"
#: Said under the list of repairs.
REPAIR_WORDS = ("The game runs these by itself to mend old saves. This save shows a need for "
                "it: running it again lets the game give what is missing.")


def where(m) -> str:
    return "" if m.context == "BaseContext" else " (expedition)"


def window(app, root: dict, running: list, repairs: list, note: str = ""):
    """The window; what was chosen: ("move", mission, stage, force), ("finish", mission),
    ("restart", mission) or ("repair", mission); None for Close."""
    win = tk.Toplevel(app)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(app.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.heading(frm, app, TITLE)
    if note:
        ttk.Label(frm, text=note, wraplength=px(frm, 820), justify="left").pack(anchor="w")
    body = ttk.PanedWindow(frm, orient="horizontal")
    body.pack(fill="both", expand=True, pady=(8, 0))
    left = ttk.Frame(body)
    lf, missions_tree = scrolled_tree(left, [("mission", "Mission", 330)], show_tree=True,
                                      height=16)
    lf.pack(fill="both", expand=True)
    right = ttk.Frame(body, padding=(10, 0, 0, 0))
    body.add(left, weight=2)
    body.add(right, weight=3)
    head = ttk.Label(right, font=app.f["bold"], justify="left")
    head.pack(anchor="w", fill="x")
    wrap_to(head, right, pad=px(right, 8))
    said = ttk.Label(right, justify="left", style="Muted.TLabel")
    said.pack(anchor="w", fill="x", pady=(2, 6))
    wrap_to(said, right, pad=px(right, 8))
    every = tk.BooleanVar(win, value=False)
    tick = ttk.Checkbutton(right, text=ALL_STEPS, variable=every)
    tick.pack(anchor="w")
    sf, steps_tree = scrolled_tree(right, [("state", "", 70), ("step", "Step", 380),
                                           ("gives", "Gives", 130),
                                           ("links", "Other missions", 220)], height=14)
    sf.pack(fill="both", expand=True, pady=(4, 6))
    bar = ttk.Frame(right)
    bar.pack(fill="x")
    buttons = {}
    for text in (MOVE, MARKER, FINISH, RESTART, REPAIR):
        buttons[text] = ttk.Button(bar, text=text)
    status = ttk.Label(right, style="Danger.TLabel", justify="left")
    status.pack(anchor="w", fill="x", pady=(4, 0))
    wrap_to(status, right, pad=px(right, 8))
    ttk.Button(frm, text="Close", command=win.destroy).pack(side="right", pady=(10, 0))

    rows: dict[str, tuple] = {}            # a list row's id -> (kind, mission, what it gives)
    if running:
        top = missions_tree.insert("", "end", text="", open=True,
                                   values=("Missions in the log",), tags=("group",))
        for m in running:
            rows[missions_tree.insert(top, "end", values=(
                missions_.log_line(m, root) + where(m),))] = (LOG, m, "")
    if repairs:
        top = missions_tree.insert("", "end", text="", open=True,
                                   values=("Repairs this save needs",), tags=("group",))
        for m, gives in repairs:
            rows[missions_tree.insert(top, "end", values=(
                gives[:1].upper() + gives[1:] + where(m),))] = (REPAIRS, m, gives)
    missions_tree.tag_configure("group", font=app.f["bold"])
    shown: dict[str, missions_.Step] = {}
    chosen: list = []

    def picked():
        sel = missions_tree.selection()
        return rows.get(sel[0]) if sel else None

    def step_picked():
        sel = steps_tree.selection()
        return shown.get(sel[0]) if sel else None

    def show_steps(*_a) -> None:
        for b in buttons.values():
            b.pack_forget()
        steps_tree.delete(*steps_tree.get_children())
        shown.clear()
        status.configure(text="")
        row = picked()
        if row is None:
            head.configure(text="Select a mission on the left.")
            said.configure(text="")
            tick.state(["disabled"])
            return
        kind, m, gives = row
        if kind == REPAIRS:
            head.configure(text=gives[:1].upper() + gives[1:])
            said.configure(text=REPAIR_WORDS)
            tick.state(["disabled"])
            buttons[REPAIR].pack(side="left")
            return
        tick.state(["!disabled"])
        sub = missions_.subtitle(m, root)
        head.configure(text=missions_.log_title(m, root) + (f" - {sub}" if sub else "")
                       + where(m))
        hint = missions_.stuck(m)
        said.configure(text=hint.text if hint is not None else "")
        current = None
        for s in missions_.steps(m, root, every.get()):
            iid = steps_tree.insert("", "end", values=(STATES[s.state], s.words, s.gives,
                                                            s.links))
            shown[iid] = s
            if s.state == "now":
                current = iid
        if current is not None:
            steps_tree.selection_set(current)
            steps_tree.see(current)
        buttons[MOVE].pack(side="left")
        if hint is not None and hint.stage is not None:
            buttons[MARKER].pack(side="left", padx=(6, 0))
        buttons[FINISH].pack(side="left", padx=(6, 0))
        if missions_.can_restart(m):
            buttons[RESTART].pack(side="left", padx=(6, 0))
        step_chosen()

    def step_chosen(*_a) -> None:
        row, s = picked(), step_picked()
        ok = row is not None and row[0] == LOG and s is not None and \
            missions_.move_target(row[1], s) is not None
        buttons[MOVE].state(["!disabled"] if ok else ["disabled"])

    def done(*what) -> None:
        chosen.append(what)
        win.destroy()

    def move() -> None:
        row, s = picked(), step_picked()
        if row is None or s is None:
            return
        m = row[1]
        k = missions_.move_target(m, s)
        if k is None:
            status.configure(text="The mission is at that step already.")
            return
        force = False
        if k > m.progress:
            refused = missions_.skip_refusal(m, k)
            if refused:
                if not messagebox.askyesno(
                        "Move mission here", f"{refused}\n\nMove it there anyway? The "
                        f"mission may then wait at a marker that is never there.", parent=win,
                        yes="Move anyway", no="Cancel"):
                    return
                force = True
        done("move", m, k, force)

    def marker() -> None:
        row = picked()
        hint = missions_.stuck(row[1]) if row is not None else None
        if hint is not None and hint.stage is not None:
            done("move", row[1], hint.stage, False)

    buttons[MOVE].configure(command=move)
    buttons[MARKER].configure(command=marker)
    buttons[FINISH].configure(command=lambda: picked() and done("finish", picked()[1]))
    buttons[RESTART].configure(command=lambda: picked() and done("restart", picked()[1]))
    buttons[REPAIR].configure(command=lambda: picked() and done("repair", picked()[1]))
    missions_tree.bind("<<TreeviewSelect>>", show_steps)
    steps_tree.bind("<<TreeviewSelect>>", step_chosen)
    steps_tree.bind("<Double-1>", lambda e: move())
    tick.configure(command=show_steps)
    first = next(iter(rows), None)
    if first is not None:
        missions_tree.selection_set(first)
    show_steps()
    win.parts = {"missions": missions_tree, "steps": steps_tree, "every": every,
                 "buttons": buttons, "rows": rows, "shown": shown, "status": status,
                 "head": head, "said": said, "show": show_steps}
    closes_on_escape(win)
    centre_over(win, app)
    win.grab_set()
    app.wait_window(win)
    return chosen[0] if chosen else None
