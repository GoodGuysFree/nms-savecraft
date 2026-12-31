"""Traits... on a squadron pilot (for the official release: "Editing Squadron
pilot traits"). A window with the pilot's six lines as the game's Pilot
Information page shows them; the class to choose (C, B, A, S); the skills, quality, quirk and
note to choose, each "Any"; Find tries seeds until the lines fit (the best grades of those found),
Reroll takes one at random; what the pilot would show is previewed before Change holds it."""
from __future__ import annotations

import queue
import random
import threading
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, pilots, present, writer
from . import widgets
from . import messagebox
from . import actions
from .widgets import centre_over, closes_on_escape

ANY = "Any"
#: The game's words, when its data carries no texts for the page (the game's data, D1.2: the
#: skills and grades in English); qualities, quirks and notes then go by their number.
SKILL_WORDS = ("Intelligence", "Reaction Speed", "Marksmanship", "Acrobatics",
               "Leadership Potential", "Anticipation", "Atmospheric Flight Ability",
               "Starship Management", "Mechanical Aptitude", "Spatial Awareness")
GRADE_WORDS = ("Unrivaled", "Outstanding", "Excellent", "Good", "Above Average", "Average",
               "Below Average", "Poor", "Abysmal", "Non-existent")


def _text(data, key: str, fallback: str) -> str:
    try:
        found = present.game_text(data, key) if data is not None else ""
    except Exception:  # noqa: BLE001 - words only
        found = ""
    return found or fallback


def skill_name(data, n: int) -> str:
    return _text(data, f"UI_SQUADRON_FACT_PILOT{n}", SKILL_WORDS[n - 1])


def quality_name(data, n: int) -> str:
    return _text(data, f"UI_SQUADRON_FACT_GOOD{n}", f"Quality {n}")


def quirk_name(data, n: int) -> str:
    return _text(data, f"UI_SQUADRON_FACT_ROGUE{n}", f"Quirk {n}")


def note_words(data, n: int) -> str:
    return _text(data, f"UI_SQUADRON_SHIP_FACT{n}", f"Note {n}")


def grade_name(data, g: int) -> str:
    return _text(data, f"UI_SQUADRON_FACT_GRADE{g}", GRADE_WORDS[g - 1])


def lines(t: pilots.Traits, data) -> list[str]:
    """The six lines of the Pilot Information page for ``t``."""
    (s1, g1), (s2, g2) = t.skills
    return [f"{skill_name(data, s1)}: {grade_name(data, g1)}",
            f"{skill_name(data, s2)}: {grade_name(data, g2)}",
            f"{quality_name(data, t.quality[0])}: {grade_name(data, t.quality[1])}",
            f"{quirk_name(data, t.quirk[0])}: {grade_name(data, t.quirk[1])}",
            f"{_text(data, 'UI_SQUADRON_KILLS_LABEL', 'Confirmed Kills')}: {t.kills}",
            f"{_text(data, 'UI_SQUADRON_SHIP_FACT_HEADER', 'Notes')}: {note_words(data, t.note)}"]


def wanted_from(skill_a: int | None, skill_b: int | None, quality: int | None,
                quirk: int | None, note: int | None, best: bool) -> pilots.Wanted:
    return pilots.Wanted(frozenset(s for s in (skill_a, skill_b) if s), quality, quirk, note,
                         best)


def bay_of(root: dict, asset: api.Asset) -> int:
    """Where the pilot ``asset`` is in ``root`` now: as the saves read it found it,
    else, its traits changed by a change held (the core's key of a pilot holds its
    TraitsSeed), the pilot in its own bay with its own NPC and ship. Raises
    ``EditError`` when it is not there."""
    try:
        return edits.find(root, asset).index
    except edits.EditError:
        npc = (asset.facts or {}).get("npc") if isinstance(asset.facts, dict) else None
        same = [a for a in api.assets_of(root) if a.kind == "pilot"
                and a.context == asset.context and a.index == asset.index
                and a.model == asset.model and isinstance(a.facts, dict)
                and a.facts.get("npc") == npc]
        if len(same) == 1:
            return same[0].index
        raise


def set_pilot_traits(app, copy):
    """Traits... on a squadron pilot: the window, then the change held."""
    if actions._shown_old(app) or not actions._ready(app, [copy.place], title="Traits"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    try:
        store = app.held                        # read here, never on the work's thread
        root = actions.busy(app, "Reading the save...",
                            lambda: writer.root_now(store, copy.place))
        bay = bay_of(root, copy.asset)          # where it is now
        pilot = next((p for p in pilots.pilots_of(root, copy.asset.context) if p.bay == bay),
                     None)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Traits", f"Its traits cannot be read now: {actions.why(exc)}",
                            parent=app)
        return None
    if pilot is None:
        messagebox.showinfo("Traits", "Savecraft could not find this pilot where it "
                                           "expected it in the save, so nothing was changed.",
                            parent=app)
        return None
    # the game's name for it, as Assets shows it (not "Pilot (Fighter)")
    name = copy.asset.name or present.generated_name(copy, data)
    opened = widgets.read_mark(app)      # its window lets the window's reads run
    picked = dialog(app, pilot, name, data)
    if picked is None or widgets.read_moved(app, opened, "Traits"):
        return None
    seed, rank = picked
    return actions.run_edit(app, copy.place, lambda r: pilots.set_traits(
        r, bay_of(r, copy.asset), seed, rank, copy.asset.context, name=name),
        marks=(copy.asset.where,), title="Traits")


def dialog(app, pilot: pilots.Pilot, name: str, data) -> tuple[int, int] | None:
    """The window; (TraitsSeed, class) chosen, or None (Cancel, Esc)."""
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(f"Traits of {name}" if name else "Pilot traits"))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, "Pilot traits", frm)
    state = {"seed": pilot.seed, "stop": False}       # 0 too: the game reads it
    found: queue.Queue = queue.Queue()

    ttk.Label(frm, text=f"Now: class {pilots.CLASSES[pilot.rank]}",
              font=app.f["bold"]).grid(row=0, column=0, columnspan=2, sticky="w")
    now = ttk.Label(frm, justify="left", style="Muted.TLabel",
                    text="\n".join(lines(pilots.traits(pilot.rank, pilot.seed), data)))
    now.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))

    def box(row: int, label: str, values: list[str], width: int = 34) -> ttk.Combobox:
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=3)
        b = ttk.Combobox(frm, state="readonly", width=width, values=values)
        b.grid(row=row, column=1, sticky="w", padx=8, pady=3)
        return b

    cls = box(2, "Class", [f"{c} class" for c in pilots.CLASSES], 12)
    cls.current(pilot.rank)
    skills = [ANY] + [skill_name(data, n) for n in range(1, pilots.SKILLS + 1)]
    skill_a, skill_b = box(3, "Skill", skills), box(4, "Skill", skills)
    quality = box(5, "Quality", [ANY] + [quality_name(data, n)
                                          for n in range(1, pilots.QUALITIES + 1)])
    quirk = box(6, "Quirk", [ANY] + [quirk_name(data, n) for n in range(1, pilots.QUIRKS + 1)])
    note = box(7, "Notes", [ANY] + [note_words(data, n) for n in range(1, pilots.NOTES + 1)], 48)
    boxes = (cls, skill_a, skill_b, quality, quirk, note)
    for b in boxes[1:]:
        b.current(0)
    best = tk.BooleanVar(value=True)
    ttk.Checkbutton(frm, text="The best grades of those found", variable=best).grid(
        row=8, column=1, sticky="w", padx=8, pady=(2, 6))
    ttk.Label(frm, text="Then:", font=app.f["bold"]).grid(row=9, column=0, sticky="nw")
    preview = ttk.Label(frm, justify="left")
    preview.grid(row=9, column=1, sticky="w", padx=8)
    status = ttk.Label(frm, style="Muted.TLabel", justify="left", wraplength=420)
    status.grid(row=10, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def rank() -> int:
        return max(0, cls.current())

    def show(_event=None) -> None:
        preview.configure(text="\n".join(lines(pilots.traits(rank(), state["seed"]), data)))
        refresh()

    def refresh() -> None:
        """Change greyed while the seed and class are the pilot's own (GGF 2026-12-29: greyed
        when it cannot do anything), and while seeds are being tried."""
        b = state.get("change_b")
        if b is None or state.get("finding"):
            return
        same = (state["seed"], rank()) == (pilot.seed, pilot.rank)
        try:
            b.state(["disabled"] if same else ["!disabled"])
        except tk.TclError:
            pass

    def chosen(b: ttk.Combobox) -> int | None:
        return b.current() if b.current() > 0 else None

    def find() -> None:
        w = wanted_from(chosen(skill_a), chosen(skill_b), chosen(quality), chosen(quirk),
                        chosen(note), best.get())
        if chosen(skill_a) and chosen(skill_a) == chosen(skill_b):
            status.configure(text="A pilot never has one skill twice: choose two others.")
            return
        status.configure(text="Trying seeds as the game makes a pilot's traits (a few "
                              "seconds)...")
        state["finding"] = True
        for b in (find_b, reroll_b, change_b, *boxes):
            b.state(["disabled"])
        r = rank()

        def work() -> None:
            found.put(pilots.search(w, r, stop=lambda: state["stop"]))
        threading.Thread(target=work, daemon=True, name="pilot-traits").start()
        # on the main window: one closed meanwhile leaves no "invalid command name"
        app.after(50, take)

    def take() -> None:
        if state["stop"]:
            return
        try:
            seed = found.get_nowait()
        except queue.Empty:
            app.after(50, take)
            return
        state["finding"] = False
        for b in (find_b, reroll_b):
            b.state(["!disabled"])
        for b in boxes:
            b.state(["!disabled", "readonly"])
        refresh()
        if seed is None:
            status.configure(text="None was found with all of these in the time given: Find "
                                  "again, or choose fewer (Any).")
            return
        state["seed"] = seed
        status.configure(text="Found. Change keeps it; Find again looks for another.")
        show()

    def reroll() -> None:
        state["seed"] = random.getrandbits(64) or 1
        status.configure(text="")
        show()

    picked: dict = {}

    def change() -> None:
        picked["it"] = (state["seed"], rank())
        close()

    def close() -> None:
        state["stop"] = True
        win.destroy()

    cls.bind("<<ComboboxSelected>>", show)
    buttons = ttk.Frame(frm)
    buttons.grid(row=11, column=0, columnspan=2, sticky="e", pady=(10, 0))
    change_b = ttk.Button(buttons, text="Change", style="Accent.TButton", command=change)
    change_b.pack(side="right")
    state["change_b"] = change_b
    ttk.Button(buttons, text="Cancel", command=close).pack(side="right", padx=6)
    reroll_b = ttk.Button(buttons, text="Reroll", command=reroll)
    reroll_b.pack(side="right", padx=6)
    find_b = ttk.Button(buttons, text="Find", command=find)
    find_b.pack(side="right")
    win.protocol("WM_DELETE_WINDOW", close)
    show()
    closes_on_escape(win)
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    state["stop"] = True
    return picked.get("it")
