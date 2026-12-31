"""Edit frigate... (from a tester: "View or adjust Frigate's
Stats or Race of Occupants", and the first step of a frigate editor, in an editor window as
Edit ship... has). Opened from a frigate's right-click menu, its card, or a
double-click on its row. One window: its name (as Rename... gave it), its crew's race (the
races the game gives frigates: it changes only the captain's name, title and look), the class
letter the game will give it, a repair, its traits (as Traits... gave them: a trait swap moves
the stats by the difference) and each stat, any whole number, one the game uses less of said
and asked about before it is held (the game's data; frigates.py). Change holds it all as one
change; Cancel or Escape changes nothing. Untested in game: its question says so."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, frigates, present, writer
from . import widgets
from . import actions, messagebox
from .scrolling import fit_body, window_body
from .widgets import centre_over, closes_on_escape, enter_answers, px

TITLE = "Edit frigate"
NO_TRAIT = "(none)"


def edit_frigate(app, copy):
    """Edit frigate... on a frigate's menu or card: the frigate read as held now, the window,
    then the change held."""
    # why, first
    if actions._shown_old(app) or not actions._ready(app, [copy.place], title="Edit frigate"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...",
                            lambda: writer.root_now(store, copy.place))
        frigate = frigates.read(root, copy.asset, data)
    except edits.EditError as exc:      # it moved: the list is read again
        messagebox.showinfo("Edit frigate", str(exc), parent=app)
        app.reload()
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Edit frigate", f"This frigate cannot be read now: {actions.why(exc)}",
                            parent=app)
        return None
    name = present.shown_name(copy, data)
    opened = widgets.read_mark(app)      # its window lets the window's reads run
    wanted = dialog(app, frigate, name, data)
    if wanted is None or widgets.read_moved(app, opened, "Edit frigate"):
        return None
    return actions.run_edit(app, copy.place, lambda r: actions._named(
        app, copy, frigates.edit(r, frigate, wanted, data)), marks=(frigate.where,),
        title="Change the frigate")     # its question's button: the action


def _number(text: str) -> int:
    """A whole number typed ("1,200", "+5", "-3"); ValueError for anything else."""
    return int(text.replace(",", "").strip())


def dialog(app, f: frigates.Frigate, name: str, data) -> frigates.Wanted | None:
    """The window; what it chose, or None (Cancel, Escape, or nothing changed)."""
    r = frigates.rules(data)
    win = tk.Toplevel(app)
    title = f"{TITLE}: {name}" if name else TITLE
    win.title(messagebox.window_title(title))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm, buttons = window_body(win, app)    # it scrolls on a screen too low for it
    messagebox.window_heading(win, app, title, win.view)
    win.parts = parts = {}
    wrap = px(win, 330)

    def muted(parent, text: str = "") -> ttk.Label:
        return ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=wrap,
                         justify="left")

    def heading(parent, text: str) -> None:
        ttk.Label(parent, text=text, font=app.f["bold"]).pack(anchor="w", pady=(12, 2))

    # --- at the left: what it is, its name, its crew, its class letter, a repair
    left = ttk.Frame(frm)
    left.grid(row=0, column=0, sticky="nw")
    kind = present.type_name(data, f.asset) or f.cls
    if kind and "frigate" not in kind.lower():
        kind = f"{kind} frigate"
    ttk.Label(left, text=kind, style="Muted.TLabel").pack(anchor="w")
    heading(left, "Name")
    name_var = tk.StringVar(win, value=f.name)
    name_box = ttk.Entry(left, textvariable=name_var, width=34)
    name_box.pack(anchor="w")
    parts["name"] = name_box
    why = frigates.name_why(f, r)
    if why:
        name_box.state(["disabled"])
    muted(left, f"Not here: {why}." if why else
          "Empty: the name the game gives it.").pack(anchor="w")

    heading(left, "Crew")
    offered = list(r.safe_races)
    if f.race and f.race not in offered:
        offered.insert(0, f.race)

    def race_words(race: str) -> str:
        shown = present.race_name(data, race) if data is not None else ""
        return f"{shown} ({race})" if shown and shown != race else race

    race_box = ttk.Combobox(left, state="readonly", width=30,
                            values=[race_words(x) for x in offered])
    if f.race in offered:
        race_box.current(offered.index(f.race))
    race_box.pack(anchor="w")
    parts["race"] = race_box
    race_why = frigates.race_why(f, r)
    if race_why:
        race_box.state(["disabled"])
    race_note = muted(left)
    race_note.pack(anchor="w")
    parts["race_note"] = race_note

    heading(left, "Class")
    class_line = ttk.Label(left)
    class_line.pack(anchor="w")
    parts["class"] = class_line
    muted(left, "Kept as it is: a fed living frigate keeps its class." if f.forced else
          "The class comes from its traits: the game works it out from them each time the save "
          "loads." + ("" if frigates.traits_why(f, r) else
                      " To change the class, change the traits.")).pack(anchor="w")

    heading(left, "Damage")
    repair = tk.BooleanVar(win, value=False)
    damaged = f"Repair it ({f.damage} damaged hull point{'s' if f.damage != 1 else ''})" \
        if f.damage else "Repair it"
    repair_box = ttk.Checkbutton(left, text=damaged, variable=repair)
    repair_box.pack(anchor="w")
    parts["repair"] = repair_box
    repair_why = frigates.repair_why(f)
    if repair_why:
        repair_box.state(["disabled"])
    muted(left, f"Not here: {repair_why}." if repair_why else "").pack(anchor="w")

    # --- at the right: its traits and its stats
    right = ttk.Frame(frm)
    right.grid(row=0, column=1, sticky="nw", padx=(20, 0))
    ttk.Label(right, text="Traits", font=app.f["bold"]).grid(row=0, column=0, columnspan=4,
                                                            sticky="w", pady=(0, 2))
    traits_why = frigates.traits_why(f, r)
    have = list(f.traits or ())
    first = have[0] if have else None
    by_name = {frigates.label(t, data): t for t in f.choices} if data is not None else {}
    if first is not None and data is not None:
        ttk.Label(right, text=f"First: {frigates.label(first, data)}, its class's own",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=4, sticky="w")
    trait_boxes = []
    for slot in range(1, frigates.SLOTS):
        box = ttk.Combobox(right, state="readonly", width=46,
                           values=[NO_TRAIT, *by_name])
        held = have[slot] if slot < len(have) else None
        box.set(frigates.label(held, data) if held is not None and data is not None
                else NO_TRAIT)
        box.grid(row=1 + slot, column=0, columnspan=4, sticky="w", pady=1)
        if traits_why:
            box.state(["disabled"])
        trait_boxes.append(box)
    parts["traits"] = trait_boxes
    if traits_why:
        muted(right, f"Not here: {traits_why}.").grid(row=6, column=0, columnspan=4,
                                                       sticky="w")

    ttk.Label(right, text="Stats", font=app.f["bold"]).grid(row=7, column=0, columnspan=4,
                                                           sticky="w", pady=(12, 2))
    low, high = r.bounds
    stat_vars: dict[str, tuple] = {}
    for n, (stat, value) in enumerate(zip(frigates.STATS, f.stats)):
        row = 8 + n
        ttk.Label(right, text=frigates.stat_words(stat, r, data)).grid(row=row, column=0,
                                                                       sticky="w", pady=1)
        var = tk.StringVar(win, value=str(value))
        entry = ttk.Entry(right, textvariable=var, width=10)
        entry.grid(row=row, column=1, sticky="w", padx=8, pady=1)
        if stat == "Speed" and f.on_expedition:
            entry.state(["disabled"])
        used = "0 or more" if stat in r.unclamped else f"{low} to {high}"
        ttk.Label(right, text=used, style="Muted.TLabel").grid(row=row, column=2, sticky="w")
        warn = ttk.Label(right, style="Warn.TLabel")
        warn.grid(row=row, column=3, sticky="w", padx=(8, 0))
        stat_vars[stat] = (var, warn, value)
        var.trace_add("write", lambda *_a: checked())
    parts["stats"] = stat_vars
    cut = [frigates.stat_words(s, r, data) for s in frigates.STATS
           if r.displays_positive.get(s) is False]
    note = (f"An expedition adds up its frigates' stats and uses the sum from "
            f"{r.expedition[0]} to {r.expedition[1]}.")
    if cut:
        note += f" The game shows {' and '.join(cut)} as a cut."
    if f.on_expedition:
        note += " Its Speed stays while it is on an expedition."
    muted(right, note).grid(row=8 + len(frigates.STATS), column=0, columnspan=4, sticky="w",
                            pady=(6, 0))
    status = ttk.Label(right, style="Warn.TLabel", wraplength=px(win, 420), justify="left")
    status.grid(row=9 + len(frigates.STATS), column=0, columnspan=4, sticky="w", pady=(8, 0))
    parts["status"] = status
    state = {"traits": [first, *have[1:]] if first is not None else []}

    def chosen_traits() -> list:
        if first is None:
            return []
        if traits_why or not by_name:   # not chosen here (no game data): its own, as they are
            return list(have)
        return [first, *(by_name[b.get()] for b in trait_boxes if b.get() in by_name)]

    def race_chosen() -> str:
        n = race_box.current()
        return offered[n] if 0 <= n < len(offered) else f.race

    def show_race(_e=None) -> None:
        if race_why:
            race_note.configure(text=f"Not here: {race_why}.")
            return
        term = r.race_terms.get(race_chosen())
        words = data.text(term) if data is not None and term else ""
        said = f"Its captain is called {words}. " if words and words != term else ""
        race_note.configure(text=said + "The race changes only the captain's name, title and "
                                        "look; the frigate stays as it is.")

    def show_class() -> None:
        letter = frigates.class_of(f, chosen_traits(), r) if f.traits is not None \
            else f.saved_class                  # traits not known here: as saved
        class_line.configure(text=f"{letter} class" if letter else "")

    def traits_changed(_e=None) -> None:
        """Its stats move by the difference, as the game's own trait change does."""
        new = chosen_traits()
        for stat in frigates.STATS:
            diff = sum(t.value for t in new if t.stat == stat) - sum(
                t.value for t in state["traits"] if t.stat == stat)
            var = stat_vars[stat][0]
            if diff:
                try:
                    var.set(str(_number(var.get()) + diff))
                except ValueError:
                    pass                # a box that holds no number keeps it
        state["traits"] = new
        show_class()
        refresh()

    def checked() -> bool:
        """Each stat said in words when it is no whole number, or the game uses less of it."""
        fine = True
        for stat, (var, warn, first_value) in stat_vars.items():
            try:
                value = _number(var.get())
                if not frigates.INT32[0] <= value <= frigates.INT32[1]:
                    raise ValueError
            except ValueError:
                warn.configure(text="type a whole number")
                fine = False
                continue
            warn.configure(text="the game uses less of it: asked about first"
                           if value != first_value and frigates.outside(stat, value, r) else "")
        refresh()
        return fine

    def refresh(*_a) -> None:
        """Change greyed while nothing differs from the frigate as it is (GGF 2026-12-29:
        greyed when it cannot do anything); a stat typed that is no number keeps it on, to
        say why."""
        ok_ = parts.get("change")
        if ok_ is None:
            return
        try:
            w = frigates.Wanted(name_var.get().strip(), tuple(t.id for t in chosen_traits()),
                                tuple(_number(stat_vars[s][0].get()) for s in frigates.STATS),
                                race_chosen(), bool(repair.get()) and not repair_why)
            new = frigates.changed(f, w)
        except ValueError:
            new = True
        try:
            ok_.state(["!disabled"] if new else ["disabled"])
        except tk.TclError:
            pass

    picked: dict = {}

    def change() -> None:
        if not checked():
            status.configure(text="Each stat must be a whole number.")
            return
        ids = [t.id for t in chosen_traits()]
        if len(set(ids)) != len(ids):
            status.configure(text="A frigate never has one trait twice.")
            return
        typed = name_var.get().strip()
        if typed != f.name.strip() and len(typed.encode("utf-8", "surrogatepass")) > r.name_bytes:
            status.configure(text=f"A frigate's name can be at most {r.name_bytes} characters "
                                  f"long (fewer with accents or other letters beyond plain "
                                  f"English).")
            return
        w = frigates.Wanted(typed, tuple(ids),
                            tuple(_number(stat_vars[s][0].get()) for s in frigates.STATS),
                            race_chosen(), bool(repair.get()) and not repair_why)
        if frigates.changed(f, w):
            picked["it"] = w
        win.destroy()

    for box in trait_boxes:
        box.bind("<<ComboboxSelected>>", traits_changed)
    race_box.bind("<<ComboboxSelected>>", show_race)
    race_box.bind("<<ComboboxSelected>>", refresh, add="+")
    name_var.trace_add("write", refresh)
    repair.trace_add("write", refresh)
    ok = ttk.Button(buttons, text="Change", style="Accent.TButton", command=change)
    ok.pack(side="right")
    cancel = ttk.Button(buttons, text="Cancel", command=win.destroy)
    cancel.pack(side="right", padx=6)
    parts["change"], parts["cancel"] = ok, cancel
    show_race()
    show_class()
    checked()
    closes_on_escape(win)
    enter_answers(win, parts["change"], parts["cancel"].invoke)   # Enter: Change, or close
    fit_body(win)
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    return picked.get("it")
