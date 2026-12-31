"""Edit freighter... (from a tester, and the first step of a freighter editor, in an
editor window): a window with the freighter's picture, its name, its
class and its two base stats, each with the range its class rolls it from; a class chosen shows
the stats it rolls (freightereditor.as_chosen) and what else it changes. Change holds it all as
one change, after a question that says a class or stat change is untried in the game
(the game's data); Cancel or Escape changes nothing. Built as Edit ship... is (editship.py)."""
from __future__ import annotations

import base64
import queue
import threading
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, freightereditor, pictures, present, saveindex, upgrades, writer
from . import widgets
from . import messagebox
from . import actions
from .widgets import centre_over, closes_on_escape, enter_answers, px

TITLE = "Edit freighter"
#: The picture's box, in pixels at 100%.
PICTURE = (320, 200)


def edit_freighter(app, copy):
    """Edit freighter... on the freighter's menu or card: it read as held now, the window, then
    the change held."""
    # why, first
    if actions._shown_old(app) or not actions._ready(app, [copy.place], title="Edit freighter"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...",
                            lambda: writer.root_now(store, copy.place))
        fr = freightereditor.read(root, copy.asset.context, data)
    except edits.EditError as exc:
        messagebox.showinfo("Edit freighter", str(exc), parent=app)
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Edit freighter",
                            f"This freighter cannot be read now: {actions.why(exc)}", parent=app)
        return None
    if (fr.model, pictures.seed_of(copy.asset.facts.get("seed")
                                   if isinstance(copy.asset.facts, dict) else None)) \
            != (copy.asset.model, fr.seed):
        messagebox.showinfo("Edit freighter", freightereditor.MOVED, parent=app)
        app.reload()
        return None
    shown = present.shown_name(copy, data)
    png = _picture_of(app, copy, data)
    opened = widgets.read_mark(app)      # its window lets the window's reads run
    wanted = dialog(app, fr, shown, data, png)
    if wanted is None or widgets.read_moved(app, opened, "Edit freighter"):
        return None
    return actions.run_edit(app, copy.place, lambda r: freightereditor.edit(
        r, fr, wanted, shown=shown, data=data), marks=(copy.asset.where,),
        title=freightereditor.action(fr, wanted))     # its button: the action


def _picture_of(app, copy, data):
    """A way to draw the freighter's picture away from the window (None: no picture): its look
    as the saves read it (the freighter's customisation entry)."""
    snap = getattr(app, "snapshot", None)
    live = getattr(snap, "live", None)
    facts = next((s.facts for s in getattr(live, "saves", ()) if s.place == copy.place), None)
    looks = getattr(facts, "looks", None) or {}
    look = looks.get(saveindex.name_key(copy.asset))
    return lambda: pictures.of_asset(data, copy.asset, look)


def dialog(app, fr: freightereditor.Freighter, shown: str, data, draw=None
           ) -> freightereditor.Wanted | None:
    """The window; what it chose, or None (Cancel, Escape, or nothing changed). ``draw()``:
    the freighter's picture (PNG bytes or None), called away from the window."""
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(f"{TITLE}: {shown}" if shown else TITLE))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, f"{TITLE}: {shown}" if shown else TITLE, frm)
    state = {"base": fr, "closed": False}
    win.parts = parts = {}

    # --- the picture, its name and its class, at the left
    left = ttk.Frame(frm)
    left.grid(row=0, column=0, sticky="n")
    box = ttk.Frame(left, width=px(win, PICTURE[0]), height=px(win, PICTURE[1]))
    box.pack()
    box.pack_propagate(False)
    room = ttk.Label(box, anchor="center", style="Muted.TLabel",
                     text="Drawing..." if draw is not None else "")
    room.pack(fill="both", expand=True)
    parts["picture"] = room
    ttk.Label(left, text="Name", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
    name_var = tk.StringVar(win, value=fr.name)
    name_box = ttk.Entry(left, textvariable=name_var, width=34)
    name_box.pack(anchor="w")
    parts["name_box"] = name_box
    ttk.Label(left, text="Empty: the name the game gives it.", style="Muted.TLabel").pack(
        anchor="w")

    right = ttk.Frame(frm)
    right.grid(row=0, column=1, sticky="nw", padx=(16, 0))
    wrap = px(win, 400)
    ttk.Label(right, text="Class", font=app.f["bold"]).grid(row=0, column=0, sticky="w",
                                                            pady=(0, 2))
    class_why = freightereditor.class_why(fr, data)
    class_box = ttk.Combobox(right, state="readonly", width=12,
                             values=[f"{c} class" for c in upgrades.CLASSES])
    if fr.cls in upgrades.CLASSES:
        class_box.current(upgrades.CLASSES.index(fr.cls))
    class_box.grid(row=1, column=0, sticky="w")
    if class_why:
        class_box.state(["disabled"])
    parts["class"] = class_box
    class_note = ttk.Label(right, style="Muted.TLabel", wraplength=wrap, justify="left")
    class_note.grid(row=2, column=0, sticky="w", pady=(2, 0))
    parts["class_note"] = class_note
    ttk.Label(right, text="Base stats", font=app.f["bold"]).grid(row=3, column=0, sticky="w",
                                                                 pady=(12, 2))
    stats = ttk.Frame(right)
    stats.grid(row=4, column=0, sticky="w")
    boxes: dict[str, tuple] = {}
    parts["stats"] = boxes
    status = ttk.Label(right, style="Warn.TLabel", wraplength=wrap, justify="left")
    status.grid(row=5, column=0, sticky="w", pady=(10, 0))
    parts["status"] = status
    ttk.Label(right, text="Not yet tried in the game: a class or stat change is asked about "
                          "first.", style="Muted.TLabel", wraplength=wrap, justify="left").grid(
        row=6, column=0, sticky="w", pady=(6, 0))

    def class_chosen() -> str | None:
        n = class_box.current()
        return upgrades.CLASSES[n] if 0 <= n < len(upgrades.CLASSES) else fr.cls

    def fill_stats(base: freightereditor.Freighter) -> None:
        """The stats of ``base`` (as the class chosen makes it), each with its range; a value
        typed before is kept."""
        typed = {sid: var.get() for sid, (var, _w, first) in boxes.items()
                 if var.get().strip() != first}
        for w in stats.winfo_children():
            w.destroy()
        boxes.clear()
        if not base.stats:
            ttk.Label(stats, text="It keeps no base stats.", style="Muted.TLabel").grid(
                row=0, column=0, sticky="w")
        for n, s in enumerate(base.stats):
            ttk.Label(stats, text=s.words).grid(row=n, column=0, sticky="w", pady=2)
            var = tk.StringVar(win, value=typed.get(s.sid, _shown(s.value)))
            ttk.Entry(stats, textvariable=var, width=10).grid(row=n, column=1, sticky="w",
                                                              padx=8, pady=2)
            ttk.Label(stats, text=s.range_words(base.cls) or "range not known",
                      style="Muted.TLabel").grid(row=n, column=2, sticky="w")
            warn = ttk.Label(stats, style="Warn.TLabel", wraplength=px(win, 220),
                             justify="left")
            warn.grid(row=n, column=3, sticky="w", padx=(8, 0))
            boxes[s.sid] = (var, warn, _shown(s.value))
            var.trace_add("write", lambda *_a: checked_stats())

    def wanted_now(stats_too: bool = True) -> freightereditor.Wanted:
        chosen = {}
        if stats_too:
            for sid, (var, _w, first) in boxes.items():
                if var.get().strip() != first:
                    chosen[sid] = float(var.get().replace(",", ""))
        return freightereditor.Wanted(name_var.get(), class_chosen(), chosen)

    def checked_stats() -> bool:
        """Each stat said in words when it is not a number, below its seed's roll (the game
        raises it at load) or outside its class's range."""
        fine = True
        base = state["base"]
        floor = freightereditor.floors(fr, base.cls, data)
        for s in base.stats:
            var, warn, first = boxes[s.sid]
            try:
                value = float(var.get().replace(",", ""))
                if value != value or value in (float("inf"), float("-inf")):
                    raise ValueError
            except ValueError:
                warn.configure(text="type a number")
                fine = False
                continue
            touched = var.get().strip() != first and value != s.value
            if touched and s.sid in floor and value < floor[s.sid] - 1e-3:
                text = (f"below its seed's roll ({_shown(floor[s.sid])}): the game raises it "
                        "when it loads the save")
            elif touched and s.outside(value):
                text = "outside its class's range: allowed, after a question"
            else:
                text = ""
            warn.configure(text=text)
        refresh()
        return fine

    def refresh() -> None:
        """Change greyed while nothing differs from the freighter as it is (GGF 2026-12-29:
        greyed when it cannot do anything); a stat typed that is not a number keeps it on, to
        say why."""
        ok_ = parts.get("change")
        if ok_ is None:
            return
        try:
            new = freightereditor.changed(fr, wanted_now())
        except ValueError:
            new = True
        try:
            ok_.state(["!disabled"] if new else ["disabled"])
        except tk.TclError:
            pass

    def show_class(_e=None) -> None:
        """The stats as the class chosen makes them, and what else it changes."""
        base = freightereditor.as_chosen(fr, wanted_now(False), data)
        if (base.cls, base.stats) != (state["base"].cls, state["base"].stats):
            state["base"] = base
            fill_stats(base)
        said = freightereditor.notes(fr, wanted_now(False), data)
        if class_why:
            class_note.configure(text=f"Not here: {class_why}.")
        elif said:
            text = "; ".join(said)
            class_note.configure(text=f"{text[:1].upper()}{text[1:]}.")
        else:
            class_note.configure(text="Another class rolls its stats again from its seed; "
                                      "values inside the new range and above the roll stay.")
        checked_stats()

    picked: dict = {}

    def change() -> None:
        if not checked_stats():
            status.configure(text="Each base stat must be a number.")
            return
        if name_var.get().strip():
            try:                        # Rename...'s rules
                edits.clean_name(name_var.get(), edits.NAME_LIMITS["freighter"])
            except edits.EditError as exc:
                status.configure(text=str(exc))
                return
        w = wanted_now()
        if freightereditor.changed(fr, w):
            picked["it"] = w
        close()

    def close() -> None:
        state["closed"] = True
        win.destroy()

    drawn: queue.Queue = queue.Queue()

    def take() -> None:
        try:
            if state["closed"] or not win.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            fitted = drawn.get_nowait()
        except queue.Empty:
            app.after(40, take)
            return
        if not fitted:
            room.configure(text="")
            return
        try:
            image = tk.PhotoImage(master=win, data=base64.b64encode(fitted).decode("ascii"))
        except tk.TclError:
            room.configure(text="")
            return
        win.image = image
        room.configure(image=image, text="")

    if draw is not None:
        box_size = (px(win, PICTURE[0]), px(win, PICTURE[1]))     # on the window's thread

        def work() -> None:
            # drawn and fitted to its box away from the window, as the ship editor's
            # (the fitting held the window); only the image is made on its thread
            try:
                png = draw()
                drawn.put(pictures.fitted_png(png, *box_size) if png else None)
            except Exception:  # noqa: BLE001 - a picture is extra
                drawn.put(None)
        threading.Thread(target=work, daemon=True, name="freighter-editor-picture").start()
        app.after(40, take)

    buttons = ttk.Frame(frm)
    buttons.grid(row=1, column=0, columnspan=2, sticky="e", pady=(14, 0))
    ok = ttk.Button(buttons, text="Change", style="Accent.TButton", command=change)
    ok.pack(side="right")
    cancel = ttk.Button(buttons, text="Cancel", command=close)
    cancel.pack(side="right", padx=6)
    parts["change"], parts["cancel"] = ok, cancel
    win.protocol("WM_DELETE_WINDOW", close)
    name_var.trace_add("write", lambda *_a: refresh())
    fill_stats(fr)
    class_box.bind("<<ComboboxSelected>>", show_class)
    show_class()
    closes_on_escape(win)
    enter_answers(win, parts["change"], parts["cancel"].invoke)   # Enter: Change, or close
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    state["closed"] = True
    return picked.get("it")


def _shown(value: float) -> str:
    """A stat as its box shows it (one decimal), never "80.0"."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text
