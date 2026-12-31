"""Edit companion... (from a beta tester: "Companions, Xeno Classes"; the first
step of a companion editor, in an editor window as Edit ship... has). Opened
from a companion's right-click menu on the Eggs/Companions page and the Assets page, and by a
double-click there: its name, as Rename... gives one, and its three Xeno Arena classes
(Health, Agility, Combat: C, B, A or S) with the main letter they make, each stat's base values
for the class chosen and its level. "Its species' own" brings back the classes the game rolls
for its species (xenoarena.py). Change holds it all as one change; Cancel or
Escape changes nothing. Setting the classes is untested in game: the window says so."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, present, writer, xenoarena
from . import widgets
from . import actions, messagebox
from .widgets import centre_over, closes_on_escape, enter_answers, px

TITLE = "Edit companion"
#: What the window says of setting the classes (Untested in game: say so).
UNTESTED = ("Untested in game: the game keeps classes set here as they are written (from the "
            "game data), but nobody has seen it in play yet.")
NO_RULES = ("Not here: the game data has no Xeno Arena rules (it is older than this "
            "Savecraft's).")


def edit_companion(app, copy):
    """Edit companion... on a companion's menu (Eggs/Companions, Assets) or a double-click: the
    companion read as held now, the window, then the change held."""
    # why, first
    if actions._shown_old(app) or not actions._ready(app, [copy.place], title="Edit companion"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    rules = xenoarena.rules_of(data)
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...",
                            lambda: writer.root_now(store, copy.place))
        pet = xenoarena.read(root, copy.asset, rules)
    except edits.EditError as exc:      # it moved: the list is read again
        messagebox.showinfo("Edit companion", str(exc), parent=app)
        app.reload()
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Edit companion",
                            f"This companion cannot be read now: {actions.why(exc)}", parent=app)
        return None
    shown = present.shown_name(copy, data)
    opened = widgets.read_mark(app)      # its window lets the window's reads run
    wanted = dialog(app, pet, shown, rules)
    if wanted is None or widgets.read_moved(app, opened, "Edit companion"):
        return None
    return actions.run_edit(app, copy.place, lambda r: xenoarena.edit(
        r, pet, wanted, rules, shown=shown), marks=(pet.where,),
        title="Set its classes" if xenoarena.changes_classes(pet, wanted) and not wanted.own
        else "Change the companion")    # its question's button: the action


def dialog(app, pet: xenoarena.Pet, shown: str, rules: xenoarena.Rules | None
           ) -> xenoarena.Wanted | None:
    """The window; what it chose, or None (Cancel, Escape, or nothing changed)."""
    win = tk.Toplevel(app)
    title = f"{TITLE}: {shown}" if shown else TITLE
    win.title(messagebox.window_title(title))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, title, frm)
    win.parts = parts = {}
    wrap = px(win, 420)
    state = {"own": False, "closed": False}

    # --- its name, as Rename... gives one
    ttk.Label(frm, text="Name", font=app.f["bold"]).pack(anchor="w", pady=(0, 2))
    name_var = tk.StringVar(win, value=pet.name)
    name_box = ttk.Entry(frm, textvariable=name_var, width=34)
    name_box.pack(anchor="w")
    parts["name_box"] = name_box
    ttk.Label(frm, text="Empty: the name the game gives it, its species' name.",
              style="Muted.TLabel").pack(anchor="w")

    # --- its Xeno Arena classes
    ttk.Label(frm, text="Xeno Arena classes", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
    whose = ttk.Label(frm, style="Muted.TLabel", wraplength=wrap, justify="left")
    whose.pack(anchor="w")
    parts["whose"] = whose
    grid = ttk.Frame(frm)
    grid.pack(anchor="w", pady=(6, 0))
    boxes: list[ttk.Combobox] = []
    ranges: list[ttk.Label] = []
    parts["classes"], parts["ranges"] = boxes, ranges
    main_line = ttk.Label(frm, font=app.f["bold"])
    main_line.pack(anchor="w", pady=(6, 0))
    parts["main"] = main_line
    row = ttk.Frame(frm)
    own_btn = ttk.Button(row, text="Its species' own", command=lambda: species_own())
    own_btn.pack(side="left")
    parts["own"] = own_btn
    # every class at the highest the rules know (S/S/S), as if chosen in each box
    max_btn = ttk.Button(row, text="Max", command=lambda: highest())
    max_btn.pack(side="left", padx=(8, 0))
    parts["max"] = max_btn
    note = ttk.Label(frm, style="Muted.TLabel", wraplength=wrap, justify="left")
    note.pack(anchor="w", pady=(6, 0))
    parts["note"] = note
    now = pet.classes
    if rules is None:
        whose.configure(text=NO_RULES)
    else:
        for i, words in enumerate(rules.words):
            ttk.Label(grid, text=words).grid(row=i, column=0, sticky="w", pady=2)
            box = ttk.Combobox(grid, state="readonly", width=4, values=list(rules.classes))
            if now is not None:
                box.current(now[i])
            box.grid(row=i, column=1, sticky="w", padx=8, pady=2)
            box.bind("<<ComboboxSelected>>", lambda e: chosen_by_hand())
            boxes.append(box)
            span = ttk.Label(grid, style="Muted.TLabel")
            span.grid(row=i, column=2, sticky="w")
            ranges.append(span)
            level = pet.levels[i] if i < len(pet.levels) else 0
            ttk.Label(grid, text=f"level {min(level, rules.max_level)} of {rules.max_level}",
                      style="Muted.TLabel").grid(row=i, column=3, sticky="w", padx=(12, 0))
        row.pack(anchor="w", pady=(8, 0), before=note)
        note.configure(text=UNTESTED)

    def picked() -> tuple[int, ...] | None:
        got = tuple(b.current() for b in boxes)
        return got if got and all(k >= 0 for k in got) else None

    def show() -> None:
        """The words that follow the classes chosen: whose they are, each stat's base values
        for its class, the main letter."""
        if rules is None:
            return
        classes = picked()
        for i, span in enumerate(ranges):
            k = boxes[i].current()          # each as soon as its own class is chosen
            lo, hi = rules.ranges[i][k] if k >= 0 else (0.0, 0.0)
            span.configure(text=f"base {lo:,.0f} to {hi:,.0f}" if k >= 0 else "")
        main_line.configure(text=f"Main class: {rules.classes[rules.main(classes)]}"
                            if classes is not None else "Main class: not known")
        if state["own"]:
            words = "Its species' own: the game rolls them from its seeds again."
        elif classes is None:
            words = "Not known: its record holds no seeds to roll them from. Choose all three " \
                    "to set them."
        elif pet.set_here and classes == pet.held:
            words = "Set in this save, not its species' own" + (
                f" ({xenoarena.letters(rules, pet.own)})." if pet.own is not None else ".")
        elif not pet.set_here and classes == pet.own:
            words = "Its species' own: the game rolls them from its seeds."
        else:
            words = "Changed here: kept in the save as set."
        whose.configure(text=words)
        can = pet.own is not None and (classes != pet.own or (pet.set_here and not state["own"]))
        own_btn.state(["!disabled"] if can else ["disabled"])
        top = len(rules.classes) - 1
        max_btn.state(["!disabled"] if classes != (top,) * len(boxes) else ["disabled"])
        if "refresh" in state:
            state["refresh"]()

    def chosen_by_hand() -> None:
        state["own"] = False
        show()

    def highest() -> None:
        """Every class set to the highest one (S): a change by hand of all three boxes."""
        for box in boxes:
            box.current(len(rules.classes) - 1)
        chosen_by_hand()

    def species_own() -> None:
        """Back to the classes its species rolls (the save's own set ones go)."""
        if pet.own is None:
            return
        for box, k in zip(boxes, pet.own):
            box.current(k)
        state["own"] = pet.set_here
        show()

    status = ttk.Label(frm, style="Warn.TLabel", wraplength=wrap, justify="left")
    status.pack(anchor="w", pady=(8, 0))
    parts["status"] = status
    picked_out: dict = {}

    def wanted_now() -> xenoarena.Wanted:
        classes = picked() if rules is not None else None
        if state["own"]:
            return xenoarena.Wanted(name_var.get(), None, own=True)
        if classes is not None and not pet.set_here and classes == pet.own:
            classes = None                  # its species' own, as it is: nothing to set
        return xenoarena.Wanted(name_var.get(), classes)

    def change() -> None:
        name = name_var.get().strip()
        if name and name != pet.name.strip():
            try:
                edits.clean_name(name, edits.NAME_LIMITS["companion"])
            except edits.EditError as exc:
                status.configure(text=str(exc))
                return
        w = wanted_now()
        if xenoarena.changed(pet, w):
            picked_out["it"] = w
        close()

    def close() -> None:
        state["closed"] = True
        win.destroy()

    buttons = ttk.Frame(frm)
    buttons.pack(fill="x", pady=(14, 0))
    ok = ttk.Button(buttons, text="Change", style="Accent.TButton", command=change)
    ok.pack(side="right")
    cancel = ttk.Button(buttons, text="Cancel", command=close)
    cancel.pack(side="right", padx=6)
    parts["change"], parts["cancel"] = ok, cancel
    win.protocol("WM_DELETE_WINDOW", close)

    def refresh(*_a) -> None:
        """Change greyed while nothing differs from the companion as it is (GGF 2026-12-29:
        greyed when it cannot do anything)."""
        try:
            ok.state(["!disabled"] if xenoarena.changed(pet, wanted_now()) else ["disabled"])
        except tk.TclError:
            pass
    state["refresh"] = refresh
    name_var.trace_add("write", refresh)
    show()
    refresh()
    closes_on_escape(win)
    enter_answers(win, parts["change"], parts["cancel"].invoke)   # Enter: Change, or close
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    state["closed"] = True
    return picked_out.get("it")
