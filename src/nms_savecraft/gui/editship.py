"""Edit ship... ("Ship editor: picture, changeable stats, seed,
colours, Use old colours; opened by double-click on Ship slots, right-click Edit ship, or a
button"; his answers that night: all of it, the stats "Any value, with a warning"). A window
with the ship's picture, which follows its seed, Use old colours and its colours as they
change; its seed (New seed draws one); its colours where the game data says they may change
(shipeditor.py); its base stats, each with the range the game rolls it from, one outside it
said in the window and asked about before it is held. Change holds it all as one change;
Cancel or Escape changes nothing."""
from __future__ import annotations

import base64
import queue
import random
import threading
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, fabparts, pictures, present, shipeditor, shiplooks, upgrades, writer
from . import widgets
from . import messagebox
from . import actions
from . import itemactions
from .scrolling import fit_body, window_body
from .widgets import centre_over, closes_on_escape, enter_answers, native_dialog, px

#: Why the seed of a ship being made a Fabricator ship is greyed.
BUILT_SEED = "its parts are its look, so its seed is not changed here"
#: A Fabricator-built ship's seed: its parts are its look, so its seed gives only its name.
NAME_SEED = "Name seed"

TITLE = "Edit ship"
#: The picture's box, in pixels at 100%.
PICTURE = (360, 240)
#: The Look section (an Exotic's, Living or Sentinel ship's parts by seed) is hidden for now
#: (too unstable); its code stays.
SHOW_LOOK = False
#: Why a Fabricator ship is not offered a type the Fabricator does not build.
FAB_ONLY = "Fabricator types only"
#: How long after the last key the picture follows a seed typed, in ms.
TYPED_PAUSE = 350


def ask_colour(parent, rgba: tuple, title: str) -> tuple | None:
    """The computer's colour chooser, starting at ``rgba``: (r, g, b, 1.0) chosen, or None."""
    from tkinter import colorchooser
    with native_dialog():
        got = colorchooser.askcolor(color=hex_of(rgba), title=title, parent=parent)
    if not got or got[0] is None:
        return None
    r, g, b = (float(v) / 255.0 for v in got[0][:3])
    return (r, g, b, 1.0)


def ask_palette(parent, app, colours: list, rgba: tuple, title: str) -> tuple | None:
    """A palette's own colours, a swatch each: the one clicked (r, g, b, 1.0), or None. For a
    ship whose colours the game snaps to a palette, so what is picked is what it gets
    (Selecting Red for the accent turned it into orange. Why?)."""
    win = tk.Toplevel(parent)
    win.title(messagebox.window_title(title))
    win.configure(background=app.p["bg"])
    win.transient(parent)
    frm = ttk.Frame(win, padding=12)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="The colours the game gives this paint. Click one.").grid(
        row=0, column=0, columnspan=8, sticky="w", pady=(0, 6))
    picked: dict = {}
    win.swatches = []
    seen = []
    for c in colours:
        rgb = tuple(round(float(v), 4) for v in list(c)[:3])
        if rgb not in seen:
            seen.append(rgb)
    for n, rgb in enumerate(seen):
        sw = tk.Label(frm, width=3, background=hex_of(rgb), relief="solid", cursor="hand2",
                      borderwidth=3 if hex_of(rgb) == hex_of(rgba) else 1, takefocus=1)
        sw.grid(row=1 + n // 8, column=n % 8, padx=2, pady=2)

        def take(_e=None, rgb=rgb):
            picked["it"] = (*rgb, 1.0)
            win.destroy()
        sw.bind("<Button-1>", take)
        sw.bind("<Return>", take)
        sw.bind("<space>", take)
        win.swatches.append((rgb, sw))
    ttk.Button(frm, text="Cancel", command=win.destroy).grid(
        row=2 + len(seen) // 8, column=0, columnspan=8, sticky="e", pady=(8, 0))
    closes_on_escape(win)
    centre_over(win, parent)
    win.grab_set()
    win.wait_window()
    return picked.get("it")


def hex_of(rgba) -> str:
    """``rgba`` (0 to 1) as Tk writes a colour: "#rrggbb"."""
    return "#" + "".join(f"{round(min(1.0, max(0.0, float(v))) * 255):02x}" for v in rgba[:3])


def edit_ship(app, copy):
    """Edit ship... on an asset's menu or card (Assets, Inventories): the ship read as held
    now, the window, then the change held."""
    # why, first
    if actions._shown_old(app) or not actions._ready(app, [copy.place], title="Edit ship"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...",
                            lambda: writer.root_now(store, copy.place))
        slot = shipeditor.slot_of(root, copy.asset)
        ship = shipeditor.read(root, copy.asset.context, slot, data)
    except edits.EditError as exc:      # it moved (MOVED): the list is read again
        messagebox.showinfo("Edit ship", str(exc), parent=app)
        app.reload()
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Edit ship", f"This ship cannot be read now: {actions.why(exc)}",
                            parent=app)
        return None
    name = present.own_or_generated(copy.asset, data)
    return open_editor(app, copy.place, ship, name, data)


def open_editor(app, place, ship: shipeditor.Ship, name: str, data, *, reads: tuple = ()):
    """The window for ``ship`` of the save at ``place``; what it chose held as one change
    (None when cancelled or nothing changed)."""
    opened = widgets.read_mark(app)      # its window lets the window's reads run
    wanted = dialog(app, ship, name, data)
    if wanted is None or widgets.read_moved(app, opened, "Edit ship"):
        return None
    return actions.run_edit(app, place, lambda root: shipeditor.edit(
        root, ship, wanted, name=name, data=data), marks=(ship.where,), reads=reads,
        title=shipeditor.action(ship, wanted, data))


def dialog(app, ship: shipeditor.Ship, name: str, data) -> shipeditor.Wanted | None:
    """The window; what it chose, or None (Cancel, Escape, or nothing changed)."""
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(f"{TITLE}: {name}" if name else TITLE))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm, buttons = window_body(win, app)
    title_line = messagebox.window_heading(win, app, f"{TITLE}: {name}" if name else TITLE,
                                           win.view)
    state = {"seed": ship.seed, "colours": {}, "reset": False, "gen": 0, "job": None,
             "closed": False, "base": ship}
    drawn: queue.Queue = queue.Queue()
    win.parts = parts = {}

    # --- the picture, at the left
    left = ttk.Frame(frm)
    left.grid(row=0, column=0, sticky="n")
    box = ttk.Frame(left, width=px(win, PICTURE[0]), height=px(win, PICTURE[1]))
    box.pack()
    box.pack_propagate(False)
    room = ttk.Label(box, anchor="center", style="Muted.TLabel", text="Drawing...")
    room.pack(fill="both", expand=True)
    parts["picture"] = room
    # its name: its own, else the one its seed carries, following the seed (If the ship was renamed,
    # use the stored name. Otherwise, show the name the new seed
    # would carry.)
    name_line = ttk.Label(left, font=app.f["bold"], wraplength=px(win, PICTURE[0]),
                          justify="left")
    name_line.pack(anchor="w", pady=(6, 0))
    parts["name"] = name_line
    kind = present.ship_class_name(data, ship.kind_type) if ship.kind_type else ""
    type_line = ttk.Label(left, style="Muted.TLabel")
    type_line.pack(anchor="w")
    # its name and its class, here as Rename... and Set class... give them (The Edit Ship dialog should
    # include the ability to rename it and set its class. This
    # would also remove these two options from the right-click menu.)
    ttk.Label(left, text="Name", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
    name_var = tk.StringVar(win, value=ship.name)
    name_box = ttk.Entry(left, textvariable=name_var, width=34)
    name_box.pack(anchor="w")
    parts["name_box"] = name_box
    ttk.Label(left, text="Empty: the name the game gives it, from its seed.",
              style="Muted.TLabel").pack(anchor="w")
    ttk.Label(left, text="Class", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
    class_why = shipeditor.class_why(ship, data)
    class_box = ttk.Combobox(left, state="readonly", width=12,
                             values=[f"{c} class" for c in upgrades.CLASSES])
    if ship.cls in upgrades.CLASSES:
        class_box.current(upgrades.CLASSES.index(ship.cls))
    class_box.pack(anchor="w")
    if class_why:
        class_box.state(["disabled"])
    parts["class"] = class_box
    class_note = ttk.Label(left, style="Muted.TLabel", wraplength=px(win, PICTURE[0]),
                           justify="left", text=f"Not here: {class_why}." if class_why else
                           "Another class rolls its base stats again, as the game's upgrade "
                           "does.")
    class_note.pack(anchor="w")
    parts["class_note"] = class_note
    # its type (A ship editor should allow changing the type of ship. So from
    # fighter to hauler, etc.): the types of its kind (the game's data); the others say why. A
    # special model keeps a row of its own (the game's data: it is lost when changed)
    ttk.Label(left, text="Type", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
    models = shipeditor.type_models(data)
    type_rows = []                      # (type, model, why)
    for kt, model in models.items():
        type_rows.append((kt, model, "" if kt == ship.kind_type
                          else shipeditor.type_why(ship, kt, data)))
    # a model compared as the game data looks it up: by its spelling or upper-cased (a save may
    # spell it otherwise: back on Hauler did not bring its parts back)
    def same_model(a: str | None, b: str | None) -> bool:
        return bool(a) and bool(b) and str(a).upper() == str(b).upper()

    special = ship.kind_type and not any(same_model(ship.model, m) for m in models.values())
    if special:
        type_rows.insert(0, (ship.kind_type, ship.model, ""))
    type_box = ttk.Combobox(left, state="readonly", width=34, values=[
        (present.ship_class_name(data, kt) or kt)
        + (" (its own special model)" if special and n == 0 else "")
        + (f" (not here: {why})" if why else "")
        for n, (kt, _m, why) in enumerate(type_rows)])
    own_type = next((i for i, (_kt, m, _w) in enumerate(type_rows) if same_model(m, ship.model)),
                    next((i for i, (kt, _m, _w) in enumerate(type_rows)
                          if kt == ship.kind_type), -1))
    if own_type >= 0:
        type_box.current(own_type)
    type_box.pack(anchor="w")
    if ship.corvette or not type_rows:
        type_box.state(["disabled"])
    parts["type"] = type_box
    # a type that exists only in S class (an Exotic) makes the ship S class: said here

    def s_only_words() -> str:
        """The note on the type chosen when it exists only in S class ("" for any other)."""
        note = shipeditor.s_only_note(data, state.get("model"))
        return " " + note if note else ""

    def type_words() -> str:
        kept = "seed and slots" if s_only_words() else "seed, class and slots"
        return (f"Another type keeps its {kept}; it takes the look its seed "
                "gives the new model, that type's stats and its own technology")

    type_note = ttk.Label(left, style="Muted.TLabel", wraplength=px(win, PICTURE[0]),
                          justify="left", text=type_words() + ".")
    type_note.pack(anchor="w")
    parts["type_note"] = type_note
    state["model"] = None
    state["type_at"] = own_type

    right = ttk.Frame(frm)
    right.grid(row=0, column=1, sticky="nw", padx=(16, 0))
    wrap = px(win, 420)

    def heading(text: str, row: int):
        label = ttk.Label(right, text=text, font=app.f["bold"])
        label.grid(row=row, column=0, columnspan=3, sticky="w", pady=(10, 2))
        return label

    # --- its seed
    seed_head = heading("Seed", 0)
    parts["seed_head"] = seed_head
    seed_var = tk.StringVar(win, value=shipeditor.seed_text(ship.seed))
    seed_box = ttk.Entry(right, textvariable=seed_var, width=22)
    seed_box.grid(row=1, column=0, sticky="w")
    parts["seed"] = seed_box
    new_seed = ttk.Button(right, text="New seed", command=lambda: seed_var.set(
        shipeditor.seed_text(random.getrandbits(64))))
    new_seed.grid(row=1, column=1, sticky="w", padx=(8, 0))
    parts["new_seed"] = new_seed
    seed_more = ttk.Frame(right)
    seed_more.grid(row=2, column=0, columnspan=3, sticky="w")
    # a seed pasted from a community post, the words around it left out
    # (Paste a community seed); the picture and the name show it before Change
    paste_line = ttk.Frame(seed_more)
    paste_line.pack(anchor="w", pady=(4, 0))
    ttk.Label(paste_line, text="Paste a seed:").pack(side="left")
    paste_var = tk.StringVar(win)
    paste_box = ttk.Entry(paste_line, textvariable=paste_var, width=30)
    paste_box.pack(side="left", padx=(6, 0))
    parts["paste"] = paste_box
    pasted = ttk.Label(seed_more, style="Muted.TLabel", wraplength=wrap, justify="left",
                       text="A whole line may be pasted: its seed is found in it.")
    pasted.pack(anchor="w")
    parts["pasted"] = pasted
    seed_note = ttk.Label(seed_more, style="Muted.TLabel", wraplength=wrap, justify="left")
    seed_note.pack(anchor="w", pady=(2, 0))
    parts["seed_note"] = seed_note

    def will_be_built() -> bool:
        """Whether the ship is Fabricator-built after Change, as chosen now: a built ship that
        keeps its type, or one being made a Fabricator ship. A built ship given another type
        becomes seed-built (its look entry emptied: the game's data), so its seed counts again
        (beta 0.0.4: "Switched to Shuttle. It should re-enable the seed!")."""
        return (ship.built and not state.get("model")) or bool(state.get("fabricate"))

    def name_seed() -> bool:
        """A Fabricator-built ship that stays one: its seed gives only its name (the game names
        a ship it built from ``Resource.Seed``, as any other), so it is offered as its name
        seed."""
        return ship.built and (not state.get("model") or stays_built())

    def show_seed_controls() -> None:
        """The seed, New seed and Paste a seed: Name seed on a Fabricator-built ship; greyed
        while a seed ship is being made a Fabricator ship (its parts were picked from its
        seed's look)."""
        seed_head.configure(text=NAME_SEED if name_seed() else "Seed")
        off = bool(state.get("fabricate"))
        if off:                         # greyed: never a seed it cannot take
            try:
                seed_of_box()
            except ValueError:
                seed_var.set(shipeditor.seed_text(state["seed"]))
                status.configure(text="")
        if off == state.get("seed_off"):
            return
        state["seed_off"] = off
        for w in (seed_box, new_seed, paste_box):
            w.state(["disabled"] if off else ["!disabled"])
        itemactions.tip(new_seed, BUILT_SEED if off else "")
        itemactions.tip(paste_box, BUILT_SEED if off else "")
        pasted.configure(text=f"Not here: {BUILT_SEED}." if off else
                         "A whole line may be pasted: its seed is found in it.")

    # --- Use old colours
    legacy = tk.BooleanVar(win, value=ship.legacy)
    old = ttk.Checkbutton(right, text="Use old colours", variable=legacy,
                          command=lambda: changed_look())
    old.grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))
    parts["legacy"] = old
    old_why = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left")
    old_why.grid(row=4, column=0, columnspan=3, sticky="w")
    parts["legacy_why"] = old_why
    if ship.built:
        # what never applies in Fabricator mode is not shown (If it isn't
        # useful, why show it?): its parts are its look, so no old colours; its seed stays
        # as the one its name comes from
        for w in (old, old_why):
            w.grid_remove()

    # --- its colours
    heading("Colours", 5)
    colour_note = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left")
    colour_note.grid(row=6, column=0, columnspan=3, sticky="w")
    parts["colour_note"] = colour_note
    swatches = ttk.Frame(right)
    swatches.grid(row=7, column=0, columnspan=3, sticky="w", pady=(4, 0))
    parts["swatches"] = swatches
    reset = ttk.Button(right, text="Seed's own colours", command=lambda: own_colours())
    if not ship.built and not shipeditor.why_no_colours(ship, data):
        reset.grid(row=8, column=0, columnspan=1, sticky="w", pady=(6, 0))
    parts["reset"] = reset
    # its paint (There are some special paints - like brushed stealth, metal,
    # rusted, camouflage - I want to see them as options on this dialog.): the Fabricator's
    # texture options for its type, on a Fabricator-built ship or one being made one
    # only in Fabricator mode: never shown on a ship built from its seed
    # shown for a model with paints, built or from its seed (the game's data): a Fighter, Hauler,
    # Explorer or Solar ship; never on one with none (why show it?)
    paint_line = ttk.Frame(right)
    if shipeditor.paints(ship.kind_type, data) and not ship.corvette:
        # beside Seed's own colours on a seed ship, its own row on a Fabricator ship
        paint_line.grid(row=8, column=1 if not ship.built else 0,
                        columnspan=2 if not ship.built else 3, sticky="w", pady=(6, 0))
    ttk.Label(paint_line, text="Paint:").grid(row=0, column=0, sticky="w")
    paint_box = ttk.Combobox(paint_line, state="readonly", width=22)
    paint_box.grid(row=0, column=1, sticky="w", padx=(6, 0))
    paint_note = ttk.Label(paint_line, style="Muted.TLabel", wraplength=px(win, 260),
                           justify="left")
    paint_note.grid(row=1, column=0, columnspan=2, sticky="w")
    parts["paint"], parts["paint_note"] = paint_box, paint_note
    state["paint"] = None

    # --- its base stats
    heading("Base stats", 9)
    stats = ttk.Frame(right)
    stats.grid(row=10, column=0, columnspan=3, sticky="w")
    boxes: dict[str, tuple] = {}
    parts["stats"] = boxes

    def fill_stats(base: shipeditor.Ship, keep: bool = True) -> None:
        """The base stats of ``base`` (the ship as the class chosen makes it), each with its
        range; a value typed before is kept (``keep``), but never into another type's stats."""
        typed = {sid: var.get() for sid, (var, _w, first) in boxes.items()
                 if var.get().strip() != first} if keep else {}
        for w in stats.winfo_children():
            w.destroy()
        boxes.clear()
        if not base.stats:
            ttk.Label(stats, text="This ship keeps no base stats.", style="Muted.TLabel").grid(
                row=0, column=0, sticky="w")
        for n, s in enumerate(base.stats):
            ttk.Label(stats, text=s.words).grid(row=n, column=0, sticky="w", pady=2)
            var = tk.StringVar(win, value=typed.get(s.sid, _shown(s.value)))
            entry = ttk.Entry(stats, textvariable=var, width=10)
            entry.grid(row=n, column=1, sticky="w", padx=8, pady=2)
            ttk.Label(stats, text=s.range_words(base.cls) or "range not known",
                      style="Muted.TLabel").grid(row=n, column=2, sticky="w")
            warn = ttk.Label(stats, style="Warn.TLabel")
            warn.grid(row=n, column=3, sticky="w", padx=(8, 0))
            boxes[s.sid] = (var, warn, _shown(s.value))
            var.trace_add("write", lambda *_a: checked_stats())
    status = ttk.Label(right, style="Warn.TLabel", wraplength=wrap, justify="left")
    status.grid(row=11, column=0, columnspan=3, sticky="w", pady=(10, 0))
    parts["status"] = status
    # each stat at the top of its class's range (Best stats for its class)
    best = ttk.Button(right, text="Best stats for its class", command=lambda: best_stats())
    best.grid(row=12, column=0, columnspan=2, sticky="w", pady=(6, 0))
    parts["best"] = best

    # --- the ship in its save: the one in use, its damaged technology
    heading("This ship", 13)
    current = tk.BooleanVar(win, value=False)
    current_why = shipeditor.current_why(ship)
    make_current = ttk.Checkbutton(right, text="Make it the current ship", variable=current)
    make_current.grid(row=14, column=0, columnspan=3, sticky="w")
    parts["current"] = make_current
    repair = tk.BooleanVar(win, value=False)
    repair_why = shipeditor.repair_why(ship)
    n = ship.damaged
    repair_box = ttk.Checkbutton(
        right, variable=repair,
        text=(f"Repair its {n} damaged part{'s' if n != 1 else ''}" if n
              else "Repair its damaged parts (none)"))
    repair_box.grid(row=15, column=0, columnspan=3, sticky="w")
    parts["repair"] = repair_box
    for box, why in ((make_current, current_why), (repair_box, repair_why)):
        if why:
            box.state(["disabled"])
            itemactions.tip(box, why)
    said = "; ".join(f"{w[0].upper()}{w[1:]}" for w in (
        f"current ship: {current_why}" if current_why else "",
        f"repair: {repair_why}" if repair_why else "") if w)
    this_note = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left",
                          text=f"Not here: {said}." if said else "")
    this_note.grid(row=16, column=0, columnspan=3, sticky="w")
    parts["this_note"] = this_note

    # --- its slots: each grid's size within its type's and class's cap (its
    # supercharged slots are chosen on the Inventories page: "remove the
    # select supercharged slots ... it will work much better in the inventory screens")
    heading("Slots", 17)
    grids = ttk.Frame(right)
    grids.grid(row=18, column=0, columnspan=3, sticky="w")
    sizes: dict[str, tuple] = {}
    parts["sizes"] = sizes
    # no Cargo row: a ship never uses it (The Slots should not show Cargo.
    # It's never used.)
    for n, f in enumerate(shipeditor.SIZED):
        words = shipeditor.GRIDS[f]
        ttk.Label(grids, text=words).grid(row=n, column=0, sticky="w", pady=2)
        var = tk.StringVar(win, value=str(len(ship.valid.get(f, ()))))
        spin = ttk.Spinbox(grids, textvariable=var, width=6, from_=0, to=0, increment=1)
        spin.grid(row=n, column=1, sticky="w", padx=8)
        note = ttk.Label(grids, style="Muted.TLabel")
        note.grid(row=n, column=2, sticky="w")
        sizes[f] = (var, spin, note)
    # every grid at its cap for the type and class chosen (let's add a
    # button 'max'); never fewer than it has (the game keeps slots past a cap)
    max_slots = ttk.Button(right, text="Max", command=lambda: slots_to_max())
    max_slots.grid(row=19, column=0, sticky="w", pady=(4, 0))
    parts["max_slots"] = max_slots

    def slots_to_max() -> None:
        caps = shipeditor.grid_caps(state["base"], class_chosen(), data)
        for f, (var, spin, _note) in sizes.items():
            if f in caps and spin.instate(["!disabled"]):
                var.set(str(max(caps[f]["max_slots"], len(ship.valid.get(f, ())))))
        refresh()

    # --- a built ship's parts (swap the parts of a Fabricator-built
    # ship): one list per slot of its type, its own part chosen; the class its parts make
    parts_head = ttk.Label(right, text="Parts", font=app.f["bold"])
    parts_head.grid(row=20, column=0, columnspan=3, sticky="w", pady=(10, 2))
    part_frame = ttk.Frame(right)
    part_frame.grid(row=21, column=0, columnspan=3, sticky="w")
    part_note = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left")
    part_note.grid(row=22, column=0, columnspan=3, sticky="w")
    parts["part_note"] = part_note
    pickers: dict[str, tuple] = {}
    parts["parts"] = pickers
    parts_why = shipeditor.parts_why(ship, data)
    state["own_parts"] = shipeditor.ship_parts(ship, data) if not parts_why else {}
    state["fab_slots"] = []
    # a seed-built ship made a Fabricator ship (take a ship in a slot and turn
    # it into a fabricator ship): its parts start from its look, the rest random
    fab_why = shipeditor.fabricate_why(ship, data) if not ship.built else ""
    state["fabricate"] = False
    part_tools = ttk.Frame(right)
    make_fab = ttk.Button(part_tools, text="Make it a Fabricator ship",
                          command=lambda: start_fabricate())
    reroll = ttk.Button(part_tools, text="Random parts", command=lambda: random_parts())
    parts["make_fabricator"], parts["random_parts"] = make_fab, reroll

    # --- an Exotic's, Living or Sentinel ship's look, picked part by part
    # (picking the parts of an Exotic, Living or Sentinel ship, with Savecraft searching for
    # a seed that has that look; the game's data, nmsdata 1.30.0): the seed of the
    # look picked, from the table; only looks the table holds can be picked
    look_head = ttk.Label(right, text="Look", font=app.f["bold"])
    look_note = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left")
    look_frame = ttk.Frame(right)
    look_tools = ttk.Frame(right)
    another = ttk.Button(look_tools, text="Another seed with this look",
                         command=lambda: another_seed())
    another.pack(side="left")
    parts["look_note"], parts["look_frame"], parts["another_seed"] = look_note, look_frame, \
        another
    look_pickers: dict[str, tuple] = {}
    parts["look"] = look_pickers
    state.update(look_model=None, look_on=False, look_picks={}, look_seed_n=0, look_sig=None)

    def look_model():
        """The look table of the model as chosen (its own, or the type chosen)."""
        return None if ship.corvette else shiplooks.model_of(data, state.get("model")
                                                             or ship.model)

    def look_now():
        """The look picked (one of the table's) while its seed is the one chosen; None."""
        m = look_model()
        if m is None or not state["look_on"]:
            return None
        lk = shiplooks.found(m, state["look_picks"])
        return lk if lk is not None and state["seed"] in lk.seeds else None

    def look_picked(_e=None) -> None:
        """A part picked: the look the picks name, its seed written into the Seed box."""
        m = look_model()
        if m is None:
            return
        for slot, (box, options) in look_pickers.items():
            n = box.current()
            if 0 <= n < len(options):
                state["look_picks"][slot] = options[n].value
        shown, left = shiplooks.narrow(m, state["look_picks"])
        state["look_picks"] = {s.slot: pick for s, _o, pick in shown}
        state["look_on"], state["look_seed_n"] = True, 0
        if left:
            take_seed(left[0].seeds[0])
        refresh()

    def another_seed() -> None:
        """The next seed with the look picked (a Sentinel's table holds up to 16 for each of
        its main looks: its other parts differ)."""
        m = look_model()
        lk = shiplooks.found(m, state["look_picks"]) if m is not None else None
        if lk is None:
            return
        state["look_on"] = True
        state["look_seed_n"] = (state["look_seed_n"] + 1) % len(lk.seeds)
        take_seed(lk.seeds[state["look_seed_n"]])
        refresh()

    def take_seed(seed: int) -> None:
        state["seed"] = seed
        seed_var.set(shipeditor.seed_text(seed))

    def show_look() -> None:
        """The Look section as the model and seed chosen make it: one list per slot the picks
        reach, each narrowed to what the parts above it allow."""
        # hidden for now (the Sentinel look builder "is too unstable"); the
        # code stays for when it comes back
        m = look_model() if SHOW_LOOK else None
        widgets = ((look_head, 25), (look_note, 26), (look_frame, 27), (look_tools, 28))
        if m is None:
            for w, _row in widgets:
                w.grid_remove()
            return
        for w, row in widgets:
            w.grid(row=row, column=0, columnspan=3, sticky="w",
                   pady=(10, 2) if w is look_head else (0, 0))
        model = state.get("model") or ship.model
        if state["look_model"] != model:            # another model: from what its seed shows
            state.update(look_model=model, look_on=False, look_seed_n=0)
        lk = shiplooks.found(m, state["look_picks"]) if state["look_on"] else None
        if lk is None or state["seed"] not in lk.seeds:     # a seed typed: the picks follow it
            state["look_on"] = False
            state["look_picks"] = shiplooks.picks_of_seed(m, state["seed"])
        shown, _left = shiplooks.narrow(m, state["look_picks"])
        sig = (model, tuple((s.slot, tuple(o.value for o in opts)) for s, opts, _p in shown))
        if sig != state["look_sig"]:
            state["look_sig"] = sig
            for w in look_frame.winfo_children():
                w.destroy()
            look_pickers.clear()
            for n, (s, opts, _pick) in enumerate(shown):
                ttk.Label(look_frame, text=s.words[:1].upper() + s.words[1:]).grid(
                    row=n, column=0, sticky="w", pady=2)
                box = ttk.Combobox(look_frame, state="readonly", width=30, values=[
                    o.words + (" (spins)" if o.rotating else "") for o in opts])
                box.grid(row=n, column=1, sticky="w", padx=8, pady=2)
                box.bind("<<ComboboxSelected>>", look_picked)
                look_pickers[s.slot] = (box, opts)
        built = will_be_built()
        for s, opts, pick in shown:
            box = look_pickers[s.slot][0]
            box.current(next(i for i, o in enumerate(opts) if o.value == pick))
            box.state(["disabled"] if built else ["readonly"])
        if built:
            look_note.configure(text=f"Not here: {BUILT_SEED}.")
            another.pack_forget()
            return
        lk = look_now()
        said = ("Select its parts: Savecraft finds a seed with that look and puts it in the Seed "
                "box." if lk is None else
                f"Seed {shipeditor.seed_text(state['seed'])} gives this look.")
        said += " " + shiplooks.FOLLOWS
        if m.top_only:
            said += " " + shiplooks.TOP_ONLY
            mine = lk or shiplooks.found(m, state["look_picks"])
            if mine is not None and lk is not None:
                said += f" Seed {state['look_seed_n'] + 1} of {len(mine.seeds)}."
            another.pack(side="left")
        else:
            another.pack_forget()
        look_note.configure(text=said)

    def show_tools(on: bool) -> None:
        if on and state.get("tools"):
            part_tools.grid(row=24, column=0, columnspan=3, sticky="w", pady=(4, 0))
        else:
            part_tools.grid_remove()

    def parts_open() -> bool:
        """The parts lists are offered: a built ship's, or one being made a Fabricator ship."""
        return not parts_why or state["fabricate"]

    def build_pickers(kind_type: str | None, own: dict, fill: bool = False) -> None:
        """A list per slot of the type ``kind_type``, ``own`` chosen; a slot with none chosen
        takes its first part the game offers (every slot filled: a type change)."""
        for w in part_frame.winfo_children():
            w.destroy()
        pickers.clear()
        state["fab_slots"] = fab = fabparts.slots_of(data, kind_type) if parts_open() else []
        for n, s in enumerate(fab):
            ttk.Label(part_frame, text=s.words).grid(row=n, column=0, sticky="w", pady=2)
            words = []
            for prt in s.parts:
                said = fabparts.marks(prt)
                words.append(fabparts.name_of(data, prt)
                             + (f" ({', '.join(said)})" if said else ""))
            box = ttk.Combobox(part_frame, state="readonly", width=40, values=words)
            items = [p.item for p in s.parts]
            if s.slot in own and own[s.slot] in items:
                box.current(items.index(own[s.slot]))
            elif fill:
                first = next((i for i, p in enumerate(s.parts) if p.product
                              and (not s.core or p.sets_class == class_chosen())), 0)
                box.current(first)
            box.grid(row=n, column=1, sticky="w", padx=8, pady=2)
            box.bind("<<ComboboxSelected>>", refresh)
            pickers[s.slot] = (box, s)

    if ship.built or ship.corvette:
        if parts_why:
            part_note.configure(text=f"Not here: {parts_why}.")
        else:                           # its parts rolled again (fiddling)
            state["tools"] = True
            reroll.pack(side="left")
    else:                               # seed mode: no parts, no way to Fabricator mode
        # (If a ship is being edited, it cannot be switched to/from fabricator
        # type.)
        for w in (parts_head, part_frame, part_note):
            w.grid_remove()

    def start_fabricate() -> None:
        """The parts lists, each slot's part the one its look shows, else random."""
        if fab_why or state["fabricate"]:
            return
        try:                            # its parts match the seed it will keep
            state["seed"] = seed_of_box()
        except ValueError:
            seed_var.set(shipeditor.seed_text(state["seed"]))
        state["fabricate"] = True
        slots = fabparts.slots_of(data, ship.kind_type)
        chosen, guessed = fabparts.start_parts(data, slots, ship.model, state["seed"],
                                               class_chosen())
        state["guessed"] = guessed
        make_fab.pack_forget()
        reroll.pack(side="left")
        build_pickers(ship.kind_type, chosen)
        refresh()

    def random_parts() -> None:
        """Every slot a random part the game offers; the core of the class chosen."""
        if not parts_open() or not state["fab_slots"]:
            return
        chosen = fabparts.random_parts(state["fab_slots"], class_chosen())
        for slot, (box, s) in pickers.items():
            items = [p.item for p in s.parts]
            if chosen.get(slot) in items:
                box.current(items.index(chosen[slot]))
        state["guessed"] = None
        refresh()

    def picks() -> dict:
        chosen = {}
        for slot, (box, s) in pickers.items():
            n = box.current()
            if 0 <= n < len(s.parts):
                chosen[slot] = s.parts[n].item
        return chosen

    def stays_built() -> bool:
        """A Fabricator ship given another Fabricator type stays one, with that type's parts
        (I started with a fighter, then switched to hauler type, and the
        selection boxes for parts disappeared. Why?)."""
        kind = shipeditor._ship_type(data, state["model"]) if state.get("model") else None
        return bool(kind) and ship.built and bool(fabparts.slots_of(data, kind))

    def parts_now() -> dict | None:
        """The parts chosen, slot -> item; None when they are the ship's own (or a new type
        that is not the Fabricator's empties its look entry: the game's data)."""
        if state.get("model"):
            return picks() if stays_built() and state.get("parts_kind") == \
                shipeditor._ship_type(data, state["model"]) else None
        chosen = picks()
        return None if not pickers or chosen == state["own_parts"] else chosen

    def core_class() -> str | None:
        """The class its reactor core makes, while its parts lists are shown
        (the class selection should follow the reactor type and be greyed out)."""
        if not pickers or not state.get("pickers_on"):
            return None
        return fabparts.implied_class(state["fab_slots"], picks())

    def show_parts() -> None:
        """The parts lists as the type chosen has them: its own, another Fabricator type's (the
        ship stays one), or none (another type's seed look)."""
        stays = stays_built()
        show_tools(not state.get("model") or stays)
        state["pickers_on"] = False
        if not parts_open():
            return
        kind = shipeditor._ship_type(data, state["model"]) if state.get("model") else None
        if state.get("model") and not stays:    # one line
            part_frame.grid_remove()
            part_note.configure(text="With another type its parts are dropped: it takes the "
                                     "look its seed gives the new model.")
            return
        want_kind = kind if stays else ship.kind_type
        if state.get("parts_kind", ship.kind_type) != want_kind:
            build_pickers(want_kind, {} if stays else (
                state["own_parts"] if not state["fabricate"] else picks()), fill=stays)
        state["parts_kind"] = want_kind
        state["pickers_on"] = True
        part_frame.grid()
        chosen = parts_now()
        implied = fabparts.implied_class(state["fab_slots"], picks())
        follows = (f" Its reactor core makes it {implied} class."
                   if implied and implied != ship.cls else "")
        if stays:
            part_note.configure(text=f"The {shipeditor._type_words(data, kind)}'s parts."
                                     + follows)
            return
        if chosen is None:
            part_note.configure(text="Its own parts.")
            return
        gap = fabparts.missing(state["fab_slots"], chosen)
        said = ("Every slot needs a part: choose its " + ", ".join(w.lower() for w in gap)
                + "." if gap else "Change gives it these parts.")
        if state["fabricate"] and not gap:
            guessed = state.get("guessed")
            said = ("Change makes it a Fabricator ship with these parts. "
                    + shipeditor.FABRICATE_COST + " " + shipeditor.fabricate_colours(
                        ship, wanted_now(False), data)[1])
            if guessed:
                said += (" Its look matched no part for its " + ", ".join(
                    w.lower() for w in guessed) + ": those were picked at random.")
            elif guessed is not None:
                said += " They start from its look."
        part_note.configure(text=said + follows)

    def slots_problem(f: str, cap: dict) -> str:
        """Why the slots typed for grid ``f`` are not taken ("" when they are): the core's own
        check (shipeditor.resized), so Change never closes on a refusal."""
        var = sizes[f][0]
        try:
            n = int(var.get().strip())
        except ValueError:
            return "type a whole number"
        if n == len(ship.valid.get(f, ())):
            return ""
        if n < 0:
            return "type a whole number"
        try:
            shipeditor.resized(ship, f, n, cap)
        except edits.EditError as exc:
            return str(exc)
        return ""

    def show_slots() -> None:
        """Each grid's cap for the type and class chosen, and what is wrong with the number."""
        cls = class_chosen()
        caps = shipeditor.grid_caps(state["base"], cls, data)
        for f, (var, spin, note) in sizes.items():
            if f in caps:
                # never below what it has: a lower class keeps its slots (an arrow click
                # would clamp to the top and close them)
                spin.configure(to=max(caps[f]["max_slots"], len(ship.valid.get(f, ()))))
                spin.state(["!disabled"])
                wrong = slots_problem(f, caps[f])
                note.configure(text=wrong or
                               f"slots, up to {caps[f]['max_slots']} ({cls} class)",
                               style="Warn.TLabel" if wrong else "Muted.TLabel")
                itemactions.tip(spin, "")
            else:
                spin.state(["disabled"])
                note.configure(text=f"slots: {shipeditor.NO_CAP}")
                itemactions.tip(spin, shipeditor.NO_CAP)
        max_slots.state(["!disabled"] if any(f in caps for f in sizes) else ["disabled"])

    def sizes_now() -> dict:
        out = {}
        for f, (var, spin, _note) in sizes.items():
            if spin.instate(["disabled"]):
                continue
            try:
                n = int(var.get().strip())
            except ValueError:
                continue
            if n != len(ship.valid.get(f, ())):
                out[f] = n
        return out

    def s_only_type() -> bool:
        """The type chosen exists only in S class (an Exotic): the class follows it."""
        model = state.get("model")
        return bool(model) and shipeditor.only_in_s(shipeditor._ship_type(data, model), model,
                                                     data)

    def class_chosen() -> str | None:
        core = core_class()
        if core in upgrades.CLASSES:    # a Fabricator ship's class is its core's
            return core
        if s_only_type():
            return "S"
        n = class_box.current()
        return upgrades.CLASSES[n] if 0 <= n < len(upgrades.CLASSES) else ship.cls

    def wanted_now(stats_too: bool = True) -> shipeditor.Wanted:
        chosen = {}
        if stats_too:
            for sid, (var, _w, first) in boxes.items():
                if var.get().strip() != first:
                    chosen[sid] = float(var.get().replace(",", ""))
        return shipeditor.Wanted(state["seed"], bool(legacy.get()), dict(state["colours"]),
                                 state["reset"], chosen, name_var.get(), class_chosen(),
                                 bool(current.get()) and not current_why,
                                 bool(repair.get()) and not repair_why, sizes_now(),
                                 None, parts_now(), state["model"],
                                 look=(look_now().key if look_now() is not None else None),
                                 paint=state.get("paint") if not state.get("model") else None)

    def best_stats() -> None:
        """Each stat box at the top of its class's range (the class chosen)."""
        for sid, value in shipeditor.best_stats(state["base"]).items():
            if sid in boxes:
                boxes[sid][0].set(_shown(value))

    def paste_typed(*_a) -> None:
        if state.get("fabricate"):
            return
        found = shipeditor.seed_in_text(paste_var.get())
        if not paste_var.get().strip():
            pasted.configure(text="A whole line may be pasted: its seed is found in it.")
            return
        if found is None:
            pasted.configure(text="No seed found in it (0x and hex digits, or a number).")
            return
        made = shipeditor.seed_name(ship, found, data)
        pasted.configure(text=f"Seed {shipeditor.seed_text(found)}"
                              + (f", named '{made}'" if made else "")
                              + (": Change keeps it." if name_seed() else
                                 ": shown in the picture; Change keeps it."))
        seed_var.set(shipeditor.seed_text(found))

    paste_var.trace_add("write", paste_typed)

    def show_class() -> None:
        """The type line, and the stats as the class chosen makes them (rolled again from the
        seed chosen)."""
        cls = class_chosen()
        base = shipeditor.as_chosen(ship, wanted_now(False), data)
        words = present.ship_class_name(data, base.kind_type) if base.kind_type else ""
        type_line.configure(text=" · ".join(
            w for w in (words, f"{cls} class" if cls else "") if w))
        if base is not state["base"] and (base.model, base.cls, base.stats) != (
                state["base"].model, state["base"].cls, state["base"].stats):
            retyped = base.model != state["base"].model
            state["base"] = base
            fill_stats(base, keep=not retyped)
            checked_stats()
        show_slots()

    def checked_stats() -> bool:
        """Each stat said in words when it is not a number or is outside its range."""
        fine = True
        for s in state["base"].stats:
            var, warn, first = boxes[s.sid]
            try:
                value = float(var.get().replace(",", ""))
                if value != value or value in (float("inf"), float("-inf")):
                    raise ValueError
            except ValueError:
                warn.configure(text="type a number")
                fine = False
                continue
            if var.get().strip() != first:
                try:
                    shipeditor._stat_value(value)
                except edits.EditError:
                    warn.configure(text="type 0, or 0.0001 up to 16 digits")
                    fine = False
                    continue
            # no note for a value below its seed's roll (written as the roll) or outside the
            # game's range (asked at Change): "Remove this ... it looks terrible"
            warn.configure(text="")
        mark()
        return fine

    def anything_new() -> bool:
        """Whether Change would change anything: a choice that differs from the ship, or
        something typed that cannot be taken (Change says why)."""
        try:
            if state["fabricate"] or seed_of_box() != state["seed"]:
                return True             # parts still to choose: said; a seed typed just now
            return shipeditor.changed(ship, wanted_now())
        except (ValueError, TypeError):
            return True

    def mark() -> None:
        """Change greyed while nothing differs from the ship as it is."""
        button = parts.get("change")    # not made yet while the window is being laid out
        if button is None or state.get("closed") or state.get("refreshing"):
            return
        button.state(["!disabled"] if anything_new() else ["disabled"])

    def show_colours() -> None:
        """The colours offered as the ship looks now: a swatch each, chosen with a click."""
        for w in swatches.winfo_children():
            w.destroy()
        w = wanted_now(False)
        why = shipeditor.why_no_colours(ship, data)
        if state.get("model"):          # a new type takes its seed's colours (the game's data)
            why = "a new type takes the colours its seed gives the new model"
        elif state.get("fabricate"):    # both rewrite its look: one at a time
            why = "make it a Fabricator ship first, then change its colours"
        found = [] if why else shipeditor.colour_slots(ship, w, data)
        # the parts of its model (the type chosen's) that keep their colour (the game data's)
        fixed = shipeditor.colour_note(ship, w, data)
        if why:
            said = f"Not here: {why}."
        elif not found and shipeditor.keeps_colours(ship, w, data):
            said = "Not here: no colour changes how this ship looks."
        elif not found:
            said = "Not here: the game data does not tell which colours this ship shows."
        elif ship.built:
            said = "As the Fabricator offers them; its parts stay. Click a colour to change it."
        elif not fixed and shipeditor.textured(ship, w, data):
            said = ("Much of its colour comes from its seed's textures, which no colour "
                    "changes: only the parts these colour do. Click one to change it.")
        else:
            said = "Its colours: click one to change it."
        colour_note.configure(text=f"{said} {fixed}" if fixed else said)
        parts["swatch_list"] = []
        for n, (words, palette, alt, rgba) in enumerate(found):
            cell = ttk.Frame(swatches)
            cell.grid(row=n // 3, column=n % 3, sticky="w", padx=(0, 12), pady=2)
            # the keyboard too: Tab to the colour (a ring round it), Space or Enter changes it
            swatch = tk.Label(cell, width=3, background=hex_of(rgba), relief="solid",
                              borderwidth=1, cursor="hand2", takefocus=1, highlightthickness=2,
                              highlightcolor=app.p["fg"], highlightbackground=app.p["bg"])
            swatch.pack(side="left")
            label = ttk.Label(cell, text=words, cursor="hand2")
            label.pack(side="left", padx=(4, 0))
            for x in (swatch, label):
                x.bind("<Button-1>", lambda e, p=palette, a=alt, c=rgba, t=words:
                       pick(p, a, c, t))
            for seq in ("<space>", "<Return>", "<KP_Enter>"):
                swatch.bind(seq, lambda e, p=palette, a=alt, c=rgba, t=words:
                            (pick(p, a, c, t), "break")[1])
            parts["swatch_list"].append((words, palette, alt, swatch))
        legacy_why = shipeditor.why_no_legacy(ship, w)
        if state.get("model"):          # seed-built after Change, its own colours dropped
            legacy_why = ""
        elif state.get("fabricate"):
            legacy_why = "a Fabricator ship has its own colours"
        if legacy_why and bool(legacy.get()) != ship.legacy:
            legacy.set(ship.legacy)     # greyed: never a hidden choice written
        old.state(["disabled"] if legacy_why else ["!disabled"])
        old_why.configure(text=f"Not here: {legacy_why}." if legacy_why else
                          "The seed's other colour set, as older versions of the game gave it.")
        reset.state(["!disabled"] if (ship.coloured or ship.texture or state["colours"])
                    and not (state["reset"] and not state["colours"])
                    and not state.get("model") and not state.get("fabricate")
                    else ["disabled"])

    def pick(palette: str, alt: str, rgba: tuple, words: str) -> None:
        shown = shipeditor.painted(ship, wanted_now(False), data)
        snaps = shipeditor.snap_palette(shown, data) if shown.built else None
        if snaps:                       # the palette's own colours: what is picked stays
            got = ask_palette(win, app, list(snaps.get("c") or ()), rgba, f"{words} colour")
        else:                           # any colour is kept as chosen
            got = ask_colour(win, rgba, f"{words} colour")
        if got is None:
            return
        state["colours"][(palette, alt)] = shipeditor.snapped(shown, got, data)
        changed_look()

    def own_colours() -> None:
        """Back to the seed's own colours (the look entry emptied when it is held): a paint
        picked before goes too, the last choice wins."""
        state["colours"].clear()
        state["reset"] = True
        state["paint"] = None
        changed_look()

    def show_name(*_a) -> None:
        """The name it will show: the one typed, else the one its seed carries."""
        shown = name_var.get().strip() or shipeditor.seed_name(state["base"], state["seed"],
                                                                data)
        name_line.configure(text=shown or "(the name the game gives it)")
        # the title follows the name it will show (none known: it stays as it opened)
        words = f"{TITLE}: {shown}"
        if shown and title_line.cget("text") != words:
            title_line.configure(text=words)
            win.title(messagebox.window_title(words))

    def show_seed_note() -> None:
        """What a new seed changes, as the ship is now: colours chosen stay."""
        show_seed_controls()
        if state.get("fabricate"):
            what = f"Fabricator-built: {BUILT_SEED}."
        elif name_seed():
            what = ("The seed its name comes from: its parts stay its look; its colours, "
                    "class, stats, slots and technology stay.")
        elif not state.get("model") and (state["colours"]
                                         or (ship.coloured and not state["reset"])):
            what = ("A new seed gives it another shape and handling; its chosen colours, "
                    "class, stats, slots and technology stay.")
        else:
            what = ("A new seed gives it another shape, colours and handling; its class, "
                    "stats, slots and technology stay.")
        what += (" Its own name stays." if name_var.get().strip() else
                 " With no name of its own, it shows the name its seed carries.")
        seed_note.configure(text=what)

    def type_chosen(_e=None) -> None:
        """A type chosen: refused with why when it is not offered, else the stats, slots,
        parts, name and picture follow it."""
        view = state.get("type_view") or list(range(len(type_rows)))
        k = type_box.current()
        if not 0 <= k < len(view):
            return
        n = view[k]
        kt, model, why = type_rows[n]
        if why:
            if state["type_at"] in view:
                type_box.current(view.index(state["type_at"]))
            type_note.configure(text=f"Not here: {why}.")
            return
        state["type_at"] = n
        state["model"] = None if same_model(model, ship.model) else model
        refresh()

    def show_type_and_class() -> None:
        """The class (its reactor core's on a Fabricator ship, greyed) and the
        type, together (S chosen, then Living was refused); each type's row
        worked out with the class chosen. A type with Make it a Fabricator ship: one at a
        time."""
        core = core_class()
        if class_why:
            class_box.state(["disabled"])
            class_note.configure(text=f"Not here: {class_why}.")
        elif core in upgrades.CLASSES:
            class_box.current(upgrades.CLASSES.index(core))
            class_box.state(["disabled"])
            class_note.configure(text="Set by its reactor core (Parts).")
        elif s_only_type():
            state.setdefault("class_kept", class_box.current())     # back with another type
            class_box.current(upgrades.CLASSES.index("S"))
            class_box.state(["disabled"])
            class_note.configure(text="Set by its type, which exists only in S class (Type).")
        else:
            if "class_kept" in state:
                class_box.current(state.pop("class_kept"))
            class_box.state(["!disabled"])
            class_note.configure(text="Another class rolls its base stats again, as the "
                                      "game's upgrade does.")
        # only the types it can switch to (the 'Type' selector should only
        # show the fabricator types): a Fabricator ship the Fabricator's, a seed ship the
        # others; a living ship's row stays while S in Class would open it
        probe = shipeditor.replace(ship, cls=class_chosen())
        probe_s = shipeditor.replace(ship, cls="S")
        view = []
        for i, (kt, model, _why) in enumerate(type_rows):
            if (special and i == 0) or kt == ship.kind_type:
                view.append(i)
                continue
            if ship.built and not fabparts.slots_of(data, kt):
                continue                # Fabricator mode: its types only
            why = shipeditor.type_why(probe, kt, data)
            if why and shipeditor.type_why(probe_s, kt, data):
                continue                # never possible from this window
            type_rows[i] = (kt, model, why)
            view.append(i)
        state["type_view"] = view
        type_box.configure(values=[
            (present.ship_class_name(data, type_rows[n][0]) or type_rows[n][0])
            + (" (its own special model)" if special and n == 0 else "")
            + (f" (not here: {type_rows[n][2]})" if type_rows[n][2] else "")
            for n in view])
        if state["type_at"] in view:
            type_box.current(view.index(state["type_at"]))
        if ship.corvette or not type_rows:
            type_box.state(["disabled"])
        elif state.get("fabricate"):
            type_box.state(["disabled"])
            type_note.configure(text="Make it a Fabricator ship and change its type one at a "
                                     "time.")
        else:
            type_box.state(["!disabled"])
            type_note.configure(text=type_words() + (
                "; its parts and own colours are dropped."
                if state.get("model") and (ship.built or ship.coloured) else ".")
                + s_only_words())

    def show_paint() -> None:
        """Its paint list: the Fabricator's texture options for its type (the game's data),
        on a Fabricator-built ship or one being made one."""
        options = shipeditor.paints(ship.kind_type, data)
        why = shipeditor.paint_why(ship, data, fabricate=bool(state.get("fabricate")))
        if state.get("model") and not why:
            why = "not with a new type"
        paint_box.configure(values=[w for _o, w in options])
        now = state.get("paint") or shipeditor.paint_of(ship) or (
            shipeditor.fabricate_texture(ship, data)[0][1]
            if shipeditor.fabricate_texture(ship, data) else "")
        names = [o for o, _w in options]
        if now in names:
            paint_box.current(names.index(now))
        else:
            paint_box.set("")
        if why:
            state["paint"] = None
            paint_box.state(["disabled"])
            paint_note.configure(text=f"Not here: {why}.")
        else:
            paint_box.state(["!disabled", "readonly"])
            paint_note.configure(text="")

    def paint_picked(_e=None) -> None:
        options = shipeditor.paints(ship.kind_type, data)
        n = paint_box.current()
        if 0 <= n < len(options):
            option = options[n][0]
            state["paint"] = None if option == shipeditor.paint_of(ship) else option
            state["colours"].clear()    # its colour slots are the new paint's
            state["reset"] = False      # Seed's own colours chosen before: the paint wins
        refresh()

    def refresh(*_a) -> None:
        """Every control's state, note, tip and allowed values, worked out again from what is
        chosen now (type, class, seed, colours, old colours, parts, Make it a Fabricator ship,
        slots, stats), on every change: no control decided once at opening.
        A choice a hidden control holds is dropped, never written unseen."""
        if state.get("refreshing"):
            return
        state["refreshing"] = True
        try:
            if state.get("model") or state.get("fabricate"):
                state["colours"].clear()        # its colours go with a new type or the parts
                state["reset"] = False
            show_seed_controls()
            show_parts()                        # first: a Fabricator ship's class is its core's
            show_type_and_class()
            show_class()                        # the stats as type and class make them, slots
            show_parts()                        # its note, with the class worked out
            show_paint()
            show_colours()                      # with Use old colours
            show_seed_note()
            show_name()
            show_look()
            draw()
        finally:
            state["refreshing"] = False
        mark()

    changed_look = refresh

    # one drawing thread at a time, drawing only the newest look asked for
    # (quick colour or seed changes ran a drawing each, all at once, and the window lagged)
    asked = {"job": None, "drawing": False}
    asked_lock = threading.Lock()

    def drawer() -> None:
        """Away from the window: the newest look asked for, until none waits."""
        while True:
            with asked_lock:
                job, asked["job"] = asked["job"], None
                if job is None:
                    asked["drawing"] = False
                    return
            gen, w, box_size = job
            fitted = None
            try:
                png = shipeditor.picture(ship, w, data)
                if png:
                    fitted = pictures.fitted_png(png, *box_size)
            except Exception:  # noqa: BLE001 - a picture is extra
                fitted = None
            drawn.put((gen, fitted))

    def draw() -> None:
        """The picture again, drawn away from the window; only the newest is shown."""
        state["gen"] += 1
        job = (state["gen"], wanted_now(False), (px(win, PICTURE[0]), px(win, PICTURE[1])))
        with asked_lock:
            asked["job"] = job
            start, asked["drawing"] = not asked["drawing"], True
        if start:
            threading.Thread(target=drawer, daemon=True, name="ship-editor-picture").start()
        # one look at a time for what was drawn, on the main window: one closed meanwhile
        # leaves no "invalid command name"
        if state.get("taking") is None:
            state["taking"] = app.after(40, take)

    def alive() -> bool:
        try:
            return not state["closed"] and bool(win.winfo_exists())
        except tk.TclError:
            return False

    def take() -> None:
        state["taking"] = None
        if not alive():
            return
        newest = None
        while True:                         # what was drawn so far: the newest of it
            try:
                newest = drawn.get_nowait()
            except queue.Empty:
                break
        if newest is None or newest[0] != state["gen"]:
            state["taking"] = app.after(40, take)   # the newest look is still being drawn
            return
        _gen, fitted = newest
        if fitted is None:
            room.configure(image="", text="No picture of this ship")
            return
        try:
            image = tk.PhotoImage(master=win, data=base64.b64encode(fitted).decode("ascii"))
        except tk.TclError:
            return
        win.image = image                   # kept while shown
        room.configure(image=image, text="")

    def seed_of_box() -> int | None:
        """The seed typed; None left empty for a ship the save keeps no valid seed of (it
        stays as it is). Raises ``ValueError`` for anything else."""
        if not seed_var.get().strip() and ship.seed is None:
            return None
        return shipeditor.parse_seed(seed_var.get())

    def seed_typed(*_a) -> None:
        try:
            state["seed"] = seed_of_box()
            status.configure(text="")
        except ValueError as exc:
            status.configure(text=str(exc))
            return
        finally:
            mark()
        if state["job"] is not None:
            try:
                app.after_cancel(state["job"])
            except tk.TclError:
                pass
        state["job"] = app.after(TYPED_PAUSE, typed_done)

    def typed_done() -> None:
        state["job"] = None
        if alive():
            changed_look()

    seed_var.trace_add("write", seed_typed)
    picked: dict = {}

    def change() -> None:
        try:
            state["seed"] = seed_of_box()
        except ValueError as exc:
            status.configure(text=str(exc))
            return
        if not checked_stats():
            status.configure(text="Each base stat must be 0, or a number from 0.0001 up to 16 "
                                  "digits.")
            return
        # Rename...'s rules, for a name the user changed only: one the ship has already (from
        # another editor, longer than Rename allows) never blocks the other edits
        if name_var.get().strip() and name_var.get().strip() != (ship.name or "").strip():
            try:
                edits.clean_name(name_var.get(), edits.NAME_LIMITS["ship"])
            except edits.EditError as exc:
                status.configure(text=str(exc))
                return
        wrong = clash()
        if wrong:                       # said here: the window never closes on a refusal
            status.configure(text=wrong)
            return
        w = wanted_now()
        if shipeditor.changed(ship, w):
            picked["it"] = w
        elif hasattr(app, "set_status"):    # said, never closed in silence
            app.set_status("Nothing was changed.")
        close()

    def clash() -> str:
        """What the core would refuse in what is chosen ("" when nothing): told before Change
        closes the window (it closed, then refused, and every choice was
        lost)."""
        refresh()
        w = wanted_now(False)
        retype = w.model is not None
        if retype:
            kind = shipeditor._ship_type(data, w.model)
            why = shipeditor.type_why(shipeditor.replace(ship, cls=class_chosen()), kind or "",
                                      data) if kind else ""
            if why:
                return f"Not that type: {why}."
        if retype and w.parts is not None and not stays_built():
            return "Change its type and its parts one at a time: a new type drops its parts."
        if retype and (w.colours or w.seed_colours):
            return "Choose its colours and change its type one at a time."
        if state.get("fabricate") and (w.colours or w.seed_colours):
            return "Make it a Fabricator ship first, then change its colours."
        caps = shipeditor.grid_caps(state["base"], class_chosen(), data)
        for f in sizes:
            wrong = slots_problem(f, caps[f]) if f in caps else ""
            if wrong:
                return f"{shipeditor.GRIDS[f]} slots: {wrong}"
        chosen = parts_now()
        gap = fabparts.missing(state["fab_slots"], chosen) if chosen else []
        if gap:                         # the game builds a ship only with every slot filled
            return "Every slot needs a part: choose its " + ", ".join(
                w.lower() for w in gap) + "."
        return ""

    def close() -> None:
        state["closed"] = True
        win.destroy()

    ok = ttk.Button(buttons, text="Change", style="Accent.TButton", command=change)
    ok.pack(side="right")
    cancel = ttk.Button(buttons, text="Cancel", command=close)
    cancel.pack(side="right", padx=6)
    parts["change"], parts["cancel"] = ok, cancel
    win.protocol("WM_DELETE_WINDOW", close)

    def enter(_e=None) -> str:
        """Enter: the button with the keyboard, else Change, the accent one
        (Enter did nothing)."""
        held = win.focus_get()
        if isinstance(held, ttk.Button):
            held.invoke()
        else:
            ok.invoke()                 # greyed with nothing changed: nothing happens
        return "break"
    win.bind("<Return>", enter)
    win.bind("<KP_Enter>", enter)
    parts["enter"] = enter
    fill_stats(ship)
    name_var.trace_add("write", lambda *_a: (show_name(), show_seed_note(), mark()))
    for var in (legacy, current, repair):
        var.trace_add("write", lambda *_a: mark())
    class_box.bind("<<ComboboxSelected>>", refresh)
    paint_box.bind("<<ComboboxSelected>>", paint_picked)
    type_box.bind("<<ComboboxSelected>>", type_chosen)
    for var, _spin, _note in sizes.values():
        var.trace_add("write", lambda *_a: (show_slots(), mark()))
    if not parts_why:
        build_pickers(ship.kind_type, state["own_parts"])
    refresh()
    checked_stats()
    closes_on_escape(win)
    enter_answers(win, parts["change"])   # Enter: Change, as a box's default
    fit_body(win)
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    state["closed"] = True
    return picked.get("it")


def _shown(value: float) -> str:
    """A stat as its box shows it: as the Assets card does (one decimal), never "80.0"."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text
