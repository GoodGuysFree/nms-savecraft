"""The window's way to make a change: check the save may be changed, ask for anything missing
(a name, an amount, a vault to start), show what the core warns about and ask before writing,
write, and read everything again. Every write goes through :mod:`..writer`."""
from __future__ import annotations

import dataclasses
import functools
import itertools
import re
import logging
import threading
import time
import tkinter as tk
import _tkinter
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from pathlib import Path
from tkinter import filedialog, ttk

from nms_save_vault.core import api

from .. import config, copies, edits, goto, held, present, share, storage, texts, travel, upgrades, writer
from .. import appearance, construction, gates, knowledge, multitools, rewards, visited
from .. import clipboard, freighter, howto, parkbase, saveclip, systemgen, titles
from .. import settlements as settlements_
from .. import songs as songs_
from .. import missions as missions_
from ..saveindex import Place
from . import messagebox
from . import timing
from . import learning
from .learning import choose_kinds
from .widgets import (centre_over, closes_on_escape, command_click_toggles, enter_answers,
                      key_words,
                      native_dialog, px, wrap_to)
from .waiting import counted, wait_cursor

log = logging.getLogger(__name__)
TITLE = "NMS Savecraft"
#: The ways out of a write that stopped part-way: a save's, or an account file's.
CHOICE_TEXT = {"forward": "Finish it", "back": "Put it back as it was", "leave": "Leave it"}


scrub = texts.scrub


def why(exc: BaseException) -> str:
    """What went wrong, for people. A file error names its reason, never its path: a save
    folder's name holds the platform account id."""
    if isinstance(exc, OSError):
        return exc.strerror or type(exc).__name__
    return scrub(str(exc)) or type(exc).__name__


def settle(app, stopped: writer.Interrupted) -> bool:
    """Ask what to do with each write that stopped part-way, and do it; True when nothing
    waits any more."""
    for item in stopped.pending:
        if not item.choices or item.recommended == "none":
            messagebox.showinfo("Settle a stopped change", scrub(item.text), parent=app)
            return False
        names = [CHOICE_TEXT.get(c, c) + (" (recommended)" if c == item.recommended else "")
                 for c in item.choices]
        picked = choose(app, app, f"A change stopped part-way:\n\n{scrub(item.text)}\n\nWhat now?", names,
                        title="Settle a stopped change", ok="Do this")
        if picked is None:
            return False
        choice, session = item.choices[picked], stopped.session
        try:
            result = busy(app, "Settling the change that stopped...",
                          lambda: writer.resolve(session, item.op_id, choice))
        except api.ConfirmationRequired as asked:
            if not messagebox.askyesno("Settle a stopped change",
                                       "Settling it writes that save's files again. Go ahead?",
                                       parent=app, yes="Settle it", no="Cancel"):
                return False
            codes = asked.codes
            try:                                # said, as the first try is
                result = busy(app, "Settling the change that stopped...",
                              lambda: writer.resolve(session, item.op_id, choice, codes))
            except (api.LiveOpError, api.StoreError, OSError, ValueError) as exc:
                messagebox.showerror("Settle a stopped change",
                                     f"It could not be settled: {why(exc)}", parent=app)
                return False
        except (api.LiveOpError, api.StoreError, OSError, ValueError) as exc:
            messagebox.showerror("Settle a stopped change",
                                 f"It could not be settled: {why(exc)}", parent=app)
            return False
        if result.status not in ("done", "rolled_back"):     # finished, or put back / left
            messagebox.showinfo("Settle a stopped change",
                                scrub(result.text) or "It is not settled yet.", parent=app)
            return False
    return True


#: The title of a question before a change when its command gives none
#: (each command's question is titled by the command).
ASK_TITLE = "Before this change"


def confirm(app, plan, question: str, places=(), vault=None, title: str = "", yes: str = "",
            no: str = "") -> bool:
    """Show the core's warnings (always, not only when it asks for a yes) and ask; True when
    there are none or the user agrees. Its notes alone ("info") ask nothing: they show in the
    status bar. The note that a save is kept in the vault first names the
    saves of ``places`` the vault has no copy of as they are now (writer.unkept_words).
    ``title``: the command's ("Apply All Changes", "Undo"); ``yes``, ``no``: its buttons' words."""
    if app is not None:                 # a note of an earlier write never shows
        app.pending_notes = []
    asked = writer.asks(plan)
    now = None
    if places and writer.keeps_first(plan):
        root = vault if vault is not None else getattr(app, "vault_root", None)
        # it reads the vault's list and hashes the saves: off the window's thread;
        # as done, on one line, when it shows after the write
        now = busy(app, "Looking in the vault...",
                   lambda: writer.unkept_words(places, root, done=not asked))
    texts = writer.notices(plan, now=now)
    if not texts and not plan.confirmations:
        return True
    if not asked:
        if app is not None:             # said with the line after the write (said_after_write)
            app.pending_notes = [scrub(t) for t in texts]
        return True
    return messagebox.askyesno(title or ASK_TITLE,
                               scrub("\n\n".join(texts)) + f"\n\n{question}", parent=app,
                               yes=yes, no=no)


def said_after_write(app, text: str) -> None:
    """``text`` in the status bar after a write, with the notes :func:`confirm` kept for it,
    and again once the read after the write is shown (it sets the status bar's own line):
    before, "Writing the saves..." and that read replaced a note before it was seen.
    """
    notes = getattr(app, "pending_notes", None) or []
    app.pending_notes = []
    full = " ".join([text, *notes])
    app.set_status(full)
    app.when_shown(lambda _snap: app.set_status(full))


#: What a change refused while another works says: a change being written, unless that work
#: says otherwise (:func:`busy`'s ``why``).
WRITING = "A change is being written; try again when it is done."


#: The longest one turn of a wait keeps to the window's events before it looks at its work again
PUMP_S = 0.05
_PUMP_FLAGS = _tkinter.ALL_EVENTS | _tkinter.DONT_WAIT


def pump(app: tk.Misc, most: float = PUMP_S) -> None:
    """The window's events, for at most ``most`` seconds: a wait's turn (it keeps painting and
    answering), back in time to see its work has ended. ``app.update()`` returns only once
    nothing is waiting; on a Mac (Tk 8.6) one pass of drawing a big window outlasts the 100 ms
    timers, so something always was, and a change made in 3 s was waited for 312 s (a tester's
    debug build, 2026-12-29: 93% of it inside Tk, 1.5 s for a turn with nothing
    to do)."""
    end = time.perf_counter() + most
    while app.tk.dooneevent(_PUMP_FLAGS) and time.perf_counter() < end:
        pass


def busy(app, text: str, work: Callable[[], object], *, hold: bool = True,
         why: str = "") -> object:
    """``work()`` run off the Tk thread, so the window keeps painting while a big save is
    read, rebuilt and written (seconds for a large one; a window that stops answering
    invites a kill mid-write); its result, or its error raised here. Meanwhile no other
    change starts, no read of the saves starts, and the window cannot be closed. ``work``
    must not touch Tk. ``hold`` False (the start's look for a write that stopped part-way):
    the window still answers clicks; only a change waits for it, said (stays
    in this waiting mode for a long time until I can actually click anything). ``why``:
    what a change asked for meanwhile is told, when the work writes nothing (a search: it
    said "A change is being written")."""
    if app is None:                     # no window to keep painting
        return work()
    if not hold:
        return _looking(app, text, work)
    check = getattr(app, "_game_check", None)
    if check is not None and app._in_front():   # the banner up to date as a change starts
        check(now=True)                         # (D3); a window not in use has its own pace
    box: dict = {}
    # the window's background read steps aside meanwhile: one Python runs both
    # (a first start after an update: "4 or 5 seconds per ship")
    quiet = getattr(app, "quiet", None)
    gate = getattr(app, "save_gate", None)

    def run() -> None:
        try:
            if gate is not None:
                gate.drained()          # a read off the window's thread under way ends first
            if quiet is None:
                box["result"] = work()
            else:
                with quiet.held():
                    box["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed to the Tk thread as it was
            box["error"] = exc
    worker = threading.Thread(target=run, name="savecraft-write", daemon=True)
    was = getattr(app, "working", False)
    was_why = getattr(app, "busy_why", "")
    app.working = True
    app.busy_why = why if why else (was_why if was else "")
    _indicate(app)                          # the hourglass at once, before the work starts
    app.set_status(text)
    began, turns = time.perf_counter(), 0
    try:
        worker.start()
        while worker.is_alive():
            try:
                pump(app)
            except tk.TclError:             # the window went away: wait for the write
                break
            turns += 1
            worker.join(0.02)
    finally:
        worker.join()                       # never let go of the write before it ends
        took = time.perf_counter() - began
        if took >= 1.0:
            timing.log.info("busy %.1fs, %d turns of the window meanwhile: %s", took, turns,
                            text)
        app.working = was
        app.busy_why = was_why
        _indicate(app)
        try:
            app.set_status()
            _show_kept(app)                 # reads that landed meanwhile, before one asked
            if not was and getattr(app, "_wanted", False):
                light = app._wanted == "light"
                app._wanted = False         # a read asked meanwhile (no change to run it after)
                app.reload(light=light)
        except tk.TclError:
            pass
    if not was:
        tell_settled(app)
    if "error" in box:
        raise box["error"]
    return box.get("result")


def _looking(app, text: str, work: Callable[[], object]) -> object:
    """:func:`busy` that leaves the window answering: ``app.checking`` meanwhile (a change
    waits, :func:`_working` says why; the window does not close), the arrow with the hourglass
    and the status bar's words, the window's own reads not stepping aside."""
    box: dict = {}
    gate = getattr(app, "save_gate", None)

    def run() -> None:
        try:
            if gate is not None:
                gate.drained()          # it may finish a write: a read under way ends first
            box["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed to the Tk thread as it was
            box["error"] = exc
    worker = threading.Thread(target=run, name="savecraft-look", daemon=True)
    was = getattr(app, "checking", False)
    app.checking = True
    _indicate(app)
    app.set_status(text)
    try:
        worker.start()
        while worker.is_alive():
            try:
                pump(app)
            except tk.TclError:             # the window went away: wait for the look
                break
            worker.join(0.02)
    finally:
        worker.join()
        app.checking = was
        _indicate(app)
        try:
            app.set_status()
            _show_kept(app)
            if not was and getattr(app, "_wanted", False):
                light = app._wanted == "light"
                app._wanted = False         # a read asked meanwhile (reload)
                app.reload(light=light)
        except tk.TclError:
            pass
    if not was:
        tell_settled(app)
    if "error" in box:
        raise box["error"]
    return box.get("result")


def when_free(app, show: Callable[[], object]) -> None:
    """``show()`` (a box) now, or once no change is made or checked (App.when_free): a box
    opened from a timer or a key in the middle of a change kept it from ending until the box
    was closed."""
    later = getattr(app, "when_free", None)
    if later is None or not (getattr(app, "working", False) or getattr(app, "checking", False)):
        show()
    else:
        later(show)


def tell_settled(app) -> list[str]:
    """Say what the vault settled by itself (a write cut off by a closed program or a power-out,
    ended or finished at the next look), each once (never settled in
    silence); what was said. Inside another change or look (a nested one ended), said once
    that ends instead."""
    if getattr(app, "working", False) or getattr(app, "checking", False):
        when_free(app, lambda: tell_settled(app))
        return []
    texts = writer.take_settled()
    if texts:
        try:
            messagebox.showinfo("Stopped changes settled",
                                "\n\n".join(scrub(t) for t in texts), parent=app)
        except tk.TclError:             # the window is going: said in the log at least
            pass
        for t in texts:
            log.info("settled by itself: %s", t)
    return texts


def _show_kept(app) -> None:
    """The reads that landed while the change was written, shown as it ends (App)."""
    show = getattr(app, "show_kept_reads", None)
    if show is not None:
        show()


def _indicate(app) -> None:
    """The window shows at once whether Savecraft works (App.indicate), before what follows
    holds its thread."""
    show = getattr(app, "indicate", None)
    if show is not None:
        try:
            show()
            app.update_idletasks()
        except tk.TclError:
            pass


@contextmanager
def change(app):
    """A change, from its first question to its last: no other change, no read of the
    saves and no closing until it ends (a read asked meanwhile runs once, after it). One
    inside another leaves the window working when it ends: only the outer one lets go."""
    was = getattr(app, "working", False)
    app.working = True
    _indicate(app)
    began = time.perf_counter()
    try:
        with counted() as meanwhile:
            yield
    finally:
        took = time.perf_counter() - began
        if took >= 1.0 or meanwhile:
            top = ", ".join(f"{name} x{n}" for name, n in meanwhile.most_common(5))
            timing.log.info("change ended in %.1fs; %d handlers of the window ran meanwhile%s",
                            took, sum(meanwhile.values()), f" ({top})" if top else "")
        app.working = was
        _indicate(app)
        if was:
            return
        try:
            _show_kept(app)
        except tk.TclError:
            pass
        if getattr(app, "_wanted", False):
            light = app._wanted == "light"
            app._wanted = False
            try:
                app.reload(light=light)
            except tk.TclError:
                pass


@contextmanager
def batch(app):
    """A command that holds several changes at once (GGF 2026-12-24: "all checks that can be
    done ahead of time up front, never inside the loop; the same for what comes after, like
    redraw"): within it each save's slot is read and judged once (:func:`_member_now`,
    :func:`_ready`), the saves are checked for being saved since once, and the window
    refreshes once, at the end, for all the changes held, not after each one."""
    if getattr(app, "_batch", None) is not None:            # within another: that one ends it
        yield
        return
    app._batch = {"members": {}, "reasons": {}, "held": 0, "disk": False}
    try:
        yield
    finally:
        done, app._batch = app._batch, None
        if done["held"]:
            try:
                app.on_held()
                app.stale = True            # until the window shows it
                app.reload(light=True)      # nothing was written: the vault's history stands
            except tk.TclError:
                pass


def batched(command):
    """``command(app, ...)`` run as one :func:`batch`."""
    @functools.wraps(command)
    def run(app, *a, **k):
        with batch(app):
            return command(app, *a, **k)
    return run


def _batched(app) -> dict | None:
    return getattr(app, "_batch", None)


def _working(app) -> bool:
    """Whether a change is being written now (said in the status bar)."""
    if getattr(app, "working", False):
        app.set_status(getattr(app, "busy_why", "") or WRITING)
        return True
    if getattr(app, "checking", False):
        app.set_status("Savecraft is checking for a change that stopped part-way; try again "
                       "in a moment.")
        return True
    if getattr(app, "vault_jobs", 0) > 0:
        # its own thread writes the vault (a thinning left part-way, the storage part of a
        # write tried again): a change would write it at the same time
        app.set_status(VAULT_BUSY)
        return True
    return False


#: Said when a change waits for Savecraft's own work on the vault.
VAULT_BUSY = "Savecraft is finishing work on the vault; try again in a moment."


def after_write(app, fn: Callable[[], object]) -> bool:
    """Whether a change is made or checked now: then ``fn()`` runs once it ends, once however
    often it was asked (a save box changed meanwhile, by the keyboard, the mouse wheel or its
    list, read the save beside the write)."""
    if not (getattr(app, "working", False) or getattr(app, "checking", False)):
        return False
    waiting = getattr(app, "_after_write", None)
    if waiting is None:
        waiting = app._after_write = set()
    if fn in waiting:
        return True
    waiting.add(fn)
    _working(app)                       # said in the status bar

    def run() -> None:
        waiting.discard(fn)
        fn()
    when_free(app, run)
    return True


def _shown_old(app) -> bool:
    """Whether a change or what the window shows is not read back yet: an action built from
    what it shows waits (said in the status bar)."""
    if _working(app):
        return True
    if getattr(app, "stale", False):
        app.set_status("Reading the saves again; try once more in a moment.")
        return True
    return False


def run_edit(app, place: Place, build: Callable[[dict], edits.Edit], *,
             marks: tuple = (), reads: tuple = (), into: bool | None = None,
             game: str = "", title: str = "") -> held.Change | None:
    """Hold the change ``build(root)`` of the live save at ``place``, made from the save as
    held now; nothing is written until Apply All Changes. ``marks``: paths in that save the
    change is about besides the ones it edits (for the window's dots). ``reads``: other saves
    ``build`` was made from as held (a copy's source). None when nothing was held (refused,
    cancelled, or it failed and said so). ``into``: whether what it brings comes from
    another save, so its questions name ``place`` first (by default when ``reads`` names
    another save); ``game``: the game of ``place`` it goes into ("expedition": named so).
    ``title``: its command, the title of its question (else :func:`edit_title`)."""
    store = app.held                    # the worker holds no window
    if into is None:
        into = bool(reads) and place not in reads
    return _hold(app, [place], lambda: writer.make_held(store, place, build, marks=marks,
                                                        reads=reads), reads=reads,
                 into=(place, game) if into else None, title=title)


def run_move(app, source: Place, target: Place, build, *,
             marks: tuple = (), carries=None, identity=None,
             game: str = "", title: str = "") -> held.Change | None:
    """Hold a change of two saves as one (``build(source_root, target_root)`` gives both
    edits): it is applied to both or neither, and taken back from both at once. ``carries``:
    the asset it moves (an ``api.Asset``), or ``identity(source_root)``: what a stack is, so
    one moved out and back binds no write order."""
    store = app.held
    return _hold(app, [source, target], lambda: writer.make_held_move(
        store, source, target, build, marks=marks, carries=carries, identity=identity),
        into=(target, game), title=title)


def _hold(app, places: list[Place], make, reads: tuple = (),
          into: tuple | None = None, title: str = "") -> held.Change | None:
    what = title or "a change"
    if _working(app):
        timing.log.info("change asked while another is made, refused: %s", what)
        return None
    timing.log.info("change started: %s (%d save%s)", what, len(places),
                    "" if len(places) == 1 else "s")
    if mixes_platforms(app, places):
        messagebox.showinfo("One platform at a time", MIXED_PLATFORMS, parent=app,
                            watch=howto.message_link("one platform"))
        return None
    with change(app):
        return _hold_change(app, places, make, reads, into, title)


#: Where the words naming a change's command end: at its name, its place or a list.
_TITLE_END = re.compile(r"['\"(:,;]| (?:from|into|to|in|of|on|at|with|for|instead|back)\b")


def edit_title(edit) -> str:
    """The title of a change's question when its command gives none: the first words of what
    it does, its name and where left out ("Release companion", "Restore the authentication":
    every one said "Before this change")."""
    what = str(getattr(edit, "what", "") or "")
    words = _TITLE_END.split(what, maxsplit=1)[0].split()[:5]
    title = " ".join(words)
    return title[:1].upper() + title[1:] if title else ASK_TITLE


def _into_words(app, into: tuple | None) -> str:
    """"Into Main  [S3]:" ("Into Main - Expedition  [S3]:" for its expedition), what a
    question about a change that brings something from another save starts with, so it says
    which save "that save" is (a beta tester: the terrain question "didn't indicate which
    save"); ``into``: (the save it goes into, its game). "" for None."""
    snap = getattr(app, "snapshot", None)
    if into is None or snap is None:
        return ""
    place, game = into
    side = "expedition" if game == "expedition" else ""
    return f"Into {snap.save_label(place, _save_name(snap, place), side)}:"


def _member_now(app, place) -> api.MemberView:
    """The save the slot at ``place`` loads now (writer.current_member), read under the busy
    pointer: it reads and decrypts every save's meta in the folder, seconds on a slow
    computer (a waiting symbol wherever the user waits)."""
    kept = _batched(app)
    if kept is not None and place in kept["members"]:
        return kept["members"][place]
    with wait_cursor(app):
        member = writer.current_member(place)
    if kept is not None:
        kept["members"][place] = member
    return member


def _ready(app, places, title: str = "") -> bool:
    """Every save may be changed now (said when not, in a box titled ``title``, the
    command's); one of an older game version that keeps the newest one's fields only once
    the user said so (S10)."""
    older = []
    for place in places:
        try:
            member = _member_now(app, place)
        except (OSError, ValueError) as exc:
            messagebox.showinfo(title or "Make this change",
                                f"That save cannot be read now: {why(exc)}", parent=app)
            return False
        reason = _readiness(app, place, member)
        if reason:
            messagebox.showinfo(title or "Can't change it now", reason, parent=app)
            return False
        found = _older(app, place, member)
        if found is not None:
            older.append(found)
    return not older or _older_asked(app, older)


def _root_now(app, store, place) -> dict:
    """writer.root_now, read once per save within a :func:`batch` while no change is held for
    it meanwhile (copying several assets from one save decoded it once per asset)."""
    kept = _batched(app)
    if kept is None:
        return writer.root_now(store, place)
    key = (place, store.stamp().get(place, 0))
    roots = kept.setdefault("roots", {})
    if key not in roots:
        roots[key] = writer.root_now(store, place)
    return roots[key]


def _source_readiness(app, member) -> str:
    """writer.source_readiness, once per save within a :func:`batch`."""
    kept = _batched(app)
    key = ("source", str(getattr(member, "data_path", id(member))))
    if kept is not None and key in kept["reasons"]:
        return kept["reasons"][key]
    reason = writer.source_readiness(member, app.settings.game_data_dir())
    if kept is not None:
        kept["reasons"][key] = reason
    return reason


def _readiness(app, place, member) -> str:
    """writer.readiness, once per save within a :func:`batch`."""
    kept = _batched(app)
    if kept is not None and place in kept["reasons"]:
        return kept["reasons"][place]
    reason = writer.readiness(place, member, app.settings.game_data_dir())
    if kept is not None:
        kept["reasons"][place] = reason
    return reason


def _older(app, place, member) -> tuple | None:
    """(key, release) of a save of an older game version keeping the newest one's fields
    while the user has not said yes to one this session (warnings once a
    session); else None."""
    release = writer.older_release(member, app.settings.game_data_dir())
    key = (str(place.folder), place.slot, member.info.base_version)
    return (key, release) if release and not _older_ok(app) else None


def _older_first(app, places) -> bool:
    """One question, before an action on several saves (or several assets) goes on, for
    every save of ``places`` that may be changed and is of an older game version keeping the
    newest one's fields (S10); False when the user cancels: the action stops.
    A save that may not be changed for another reason is left to its own message."""
    older, seen = [], set()
    for place in places:
        if place in seen:
            continue
        seen.add(place)
        try:
            member = _member_now(app, place)
        except (OSError, ValueError):
            continue
        if _readiness(app, place, member):
            continue
        found = _older(app, place, member)
        if found is not None:
            older.append(found)
    return not older or _older_asked(app, older)


def _older_ok(app) -> set:
    """The older saves the user said may be changed, while the window is open."""
    said = getattr(app, "older_ok", None)
    if said is None:
        said = app.older_ok = set()
    return said


def _older_asked(app, older: list) -> bool:
    """S10: a save of an older game version Savecraft changes (7.00 to 7.13:
    writer.SAME_FORMAT) is changed only after the user says so, once per save while the
    window is open. Cancel changes nothing: the safest is to load it in the game and save
    there. It claims no same fields: they were read from the game's code (the game's data), never
    tested in the game."""
    newest = writer.newest_set(app.settings.game_data_dir())
    release = newest.release if newest is not None else "the newest"
    one = len(older) == 1
    it = "it" if one else "them"
    which = " and ".join(sorted({r for _key, r in older}))
    # each named ("This save is" named none, and "it" in
    # "something it has changed since" could be the save or the game)
    snap = getattr(app, "snapshot", None)
    labels = {(str(r.place.folder), r.place.slot): snap.save_label(r.place, r.name)
              for r in snap.saves} if snap is not None else {}
    names = ", ".join(f"'{labels.get(key[:2], f'slot {key[1]}')}'" for key, _r in older)
    text = (f"{names} {'was' if one else 'were'} last saved by game {which}, and Savecraft is "
            f"made for game {release}. Savecraft can change {it}, but game {release} may "
            f"expect something that changed since {which}. The safest is to load {it} in No "
            f"Man's Sky and save there first.\n\nChange {it} anyway? Cancel changes nothing.")
    if not messagebox.askokcancel("Older game version", text, icon=messagebox.WARNING,
                                  default=messagebox.CANCEL, parent=app,
                                  ok=f"Change {it} anyway", cancel="Cancel"):
        return False
    _older_ok(app).update(key for key, _r in older)
    return True


def _changeable(app, places) -> list[Place]:
    """The saves of ``places`` that may be changed now, in order, without saying why another
    may not: with several saves at once the one question counts only these."""
    out = []
    for place in places:
        try:
            member = _member_now(app, place)
        except (OSError, ValueError):
            continue
        if not writer.readiness(place, member, app.settings.game_data_dir()):
            out.append(place)
    return out


def _skipped(app, places, ok) -> str:
    """What the user is told of the saves of ``places`` not in ``ok`` (they may not be changed
    now), with the first one's reason; "" when none was left out."""
    left = [p for p in places if p not in set(ok)]
    if not left:
        return ""
    try:
        reason = writer.readiness(left[0], _member_now(app, left[0]),
                                  app.settings.game_data_dir()) or ""
    except (OSError, ValueError) as exc:
        reason = f"it cannot be read now ({why(exc)})"
    n = len(left)
    return (f"{n} of the selected saves cannot be changed now"
            f"{': ' + reason if reason else '.'}")


def _may_change(app, places, title: str = "") -> bool:
    """Whether an action on ``places`` may go on to its questions: one save that may be
    changed, or several of which one at least may (else the reason is said, titled
    ``title``)."""
    if len(places) == 1:
        return _ready(app, places, title)
    return not _none_changeable(app, places, title)


def _none_changeable(app, places, title: str = "") -> bool:
    """When no save of ``places`` may be changed now, say why (the first one's reason) and
    True: never a reason of what they hold. True too when some are of an older
    game version and the user cancels their one question."""
    ok = _changeable(app, places)
    if ok:
        return not _older_first(app, ok)
    _ready(app, places, title)
    return True


def _left_out(older: int, unreadable: int) -> str:
    """What the user is told of the other saves left out; "" when none."""
    parts = [f"{n} {'save' if n == 1 else 'saves'} {why_}" for n, why_ in (
        (older, "of another game version"), (unreadable, "that cannot be read now")) if n]
    if not parts:
        return ""
    one = len(parts) == 1 and (older or unreadable) == 1
    return f"{' and '.join(parts)} {'is' if one else 'are'} left out."


def _noted(edit: edits.Edit, note: str) -> edits.Edit:
    """``edit`` with ``note`` said before its own question."""
    if not note:
        return edit
    return edits.Edit(edit.what, edit.changes, "\n\n".join(t for t in (note, edit.ask) if t))


def _saved_since(app, places: list[Place]) -> None:
    """Saves with changes held were saved since (the game): their changes are taken back,
    with every later change made from them, and the user is told which."""
    app.drop_saved_since(places)
    app.stale = True
    app.reload()


def saved_since_text(app, places: list[Place], dropped: list) -> str:
    """What the user is told when changes were taken back because their saves were saved."""
    snap = app.snapshot
    rows = {r.place: r.name for r in snap.saves} if snap else {}
    names = sorted({snap.save_label(p, rows.get(p, "")) if snap else f"slot {p.slot}"
                    for p in places})
    lines = "\n".join(f"- {c.what}" for c in dropped)
    return (f"The game (or another app) saved {', '.join(names)} after you made these "
            f"changes, so Savecraft dropped them. They were never written: your save is as the "
            f"game left it. Make them again if you still want them:\n\n{lines}")


def _rows_by_place(app, snap, beacons: bool) -> dict:
    """The window's rows by save (with the beacons placed outside a base when ``beacons``),
    sorted once per read for a whole batch of changes, not gathered again for each."""
    kept = _batched(app)
    key = ("rows", id(snap), beacons)
    if kept is not None and key in kept:
        return kept[key]
    rows = list(snap.index.copies)
    if beacons:
        from ..assets import beacon_copies       # the Assets page's rows of what was placed
        rows += beacon_copies(snap.live)        # outside a base
    found: dict = {}
    for c in rows:
        found.setdefault(c.place, []).append(c)
    if kept is not None:
        kept[key] = found
    return found


def _with_gone(app, made):
    """``made`` with the rows of what it takes out, as the window shows them now: shown struck
    through until it is applied. The window may show the saves as they were
    before changes held since (several moved or parked in one go): each row is found where
    those changes put it, the place ``made`` names ("the strike-through
    jumps to the wrong row after many moves in one go"), and keeps that place."""
    removed = {(place, tuple(e.where)) for place, batch in made.change.parts for e in batch
               if isinstance(e, api.Remove)}
    snap = getattr(app, "snapshot", None)
    if not removed or snap is None:
        return made
    places = {place for place, _where in removed}
    by_place = _rows_by_place(app, snap,
                              any("BaseBuildingObjects" in where for _p, where in removed))
    rows = [c for p in places for c in by_place.get(p, ())]
    stamp = getattr(snap, "held_stamp", None)
    # None: the state the window shows of that save was taken back since; its rows cannot be
    # found where this change takes something out, so none is struck
    since = {p: app.held.since(p, stamp) if stamp is not None else [] for p in places}
    gone = []
    for c in rows:
        if c.load == "other" or since[c.place] is None:
            continue
        where = tuple(c.asset.where or ())
        for batch in since[c.place]:
            where = held._shifted(where, batch) if where else None
        if where and (c.place, where) in removed:
            gone.append(c if where == tuple(c.asset.where) else dataclasses.replace(
                c, asset=dataclasses.replace(c.asset, where=where)))
    if not gone:
        return made
    return dataclasses.replace(made, change=dataclasses.replace(made.change, gone=tuple(gone)))


def _warned_ask(app, edit, into: str = "", title: str = "") -> tuple[bool, set]:
    """Ask ``edit``'s question, without the warnings already agreed to this session
    (once a session); (whether to go on, the warnings it showed). A copied
    space station's is asked every time, ticked (:func:`ask_station`). ``into``: the words
    naming the save it goes into (:func:`_into_words`), said first; ``title``: its command
    (else :func:`edit_title`)."""
    ask, shown = edits.unwarned(edit.ask, getattr(app, "warnings_agreed", set()))
    if ask and into:
        ask = f"{into}\n\n{ask}"
    if ask and copies.STATION_WARNING in ask:
        return (True, shown) if ask_station(app, ask) else (False, set())
    asking = title or edit_title(edit)
    if ask and not messagebox.askyesno(asking, ask, parent=app,
                                       yes=messagebox.action_words(asking), no="Cancel"):
        return False, set()
    return True, shown


#: What a copied station's window says in big letters.
STATION_BIG = ("Do not use Upload Base, Reset or Claim Station on this station.",
               "If you do, the consequences are unknown, and your own responsibility.")
STATION_AGREE = ("I understand that this copy is not claimed on the game's server, and that "
                 "using Upload Base, Reset or Claim Station on it is at my own risk.")


def station_window(app, ask: str):
    """The window that asks before a space station is copied (the
    warning in big letters, and "a checkbox 'I understand that ....' and the user must tick it
    to un-grey the 'OK' button"): (the window, its parts by name), not waited on."""
    win = tk.Toplevel(app)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(app.winfo_toplevel())
    frm = ttk.Frame(win, padding=16)
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, "Copy a space station")
    big_font = getattr(app, "f", {}).get("title")
    big = []
    for line in STATION_BIG:
        label = ttk.Label(frm, text=line, style="Danger.TLabel", wraplength=px(app, 620),
                          **({"font": big_font} if big_font else {}))
        label.pack(anchor="w", pady=(0, 8))
        big.append(label)
    rest = ask.replace(" Put it in?", "").strip()
    body = ttk.Label(frm, text=scrub(rest), wraplength=px(app, 620), justify="left")
    body.pack(anchor="w", pady=(4, 12))
    agreed = tk.BooleanVar(win, value=False)
    buttons = ttk.Frame(frm)
    ok = ttk.Button(buttons, text="Put it in", style="Accent.TButton")
    agree = ttk.Checkbutton(frm, text=STATION_AGREE, variable=agreed,
                            command=lambda: ok.state(["!disabled"] if agreed.get()
                                                     else ["disabled"]))
    agree.pack(anchor="w", pady=(0, 12))
    buttons.pack(fill="x")
    ok.pack(side="right")
    ok.state(["disabled"])
    cancel = ttk.Button(buttons, text="Cancel", command=win.destroy)
    cancel.pack(side="right", padx=6)
    closes_on_escape(win)               # as Cancel
    centre_over(win, app)
    return win, {"big": big, "body": body, "agree": agree, "agreed": agreed, "ok": ok,
                 "cancel": cancel}


def ask_station(app, ask: str) -> bool:
    """Ask before a space station is copied, every time: True only when the user ticked that
    they understand and pressed Put it in."""
    win, parts = station_window(app, ask)
    said: list[bool] = []

    def go() -> None:
        if parts["agreed"].get():
            said.append(True)
            win.destroy()
    parts["ok"].configure(command=go)
    win.grab_set()
    app.wait_window(win)
    return bool(said)


def _warnings_agreed(app, shown: set) -> None:
    """The warnings of a change that was held are not asked again while the window is open."""
    if shown:
        if getattr(app, "warnings_agreed", None) is None:
            app.warnings_agreed = set()
        app.warnings_agreed |= shown


def _hold_change(app, places: list[Place], make, reads: tuple = (),
                 into: tuple | None = None, title: str = "") -> held.Change | None:
    if not _ready(app, places, title):
        return None
    kept = _batched(app)
    looked = kept is not None and kept["disk"]
    if kept is not None:
        kept["disk"] = True
    changed = app.held.changed_on_disk() if app.held and not looked else []
    if changed:                         # said; the change asked for is made all the same
        _saved_since(app, changed)
        if set(changed) & set(reads):
            # it was made from a save whose held changes were just taken back: what it was
            # made from is in no save now
            messagebox.showinfo("Saved since",
                                "The save this change was made from was saved since, so "
                                       "it was made from changes that were just taken back. "
                                       "Nothing was changed: make it again.", parent=app)
            return None
    app.configure(cursor="watch")
    app.update_idletasks()
    began = time.perf_counter()
    try:
        edit, made = busy(app, "Making the change...", make)
        words = _into_words(app, into)
        agreed, warned = _warned_ask(app, edit, words, title)
        if not agreed:
            return None
        if edit.drops and not messagebox.askyesno("Multi-tools left behind",
                                                  _drops_question(app, edit.drops),
                                                  parent=app,
                                                  yes="Make the change anyway", no="Cancel"):
            return None                                     # a multi-tool the game drops
        if not _under_the_limit(app, edit, made):           # the construction limit
            return None
        unlocks = _unlocks_wanted(app, edit, made, words)
        if unlocks is None:
            return None
        app.held.hold(_with_gone(app, made))
        _warnings_agreed(app, warned)
        _hold_unlocks(app, unlocks)
        if edit.moved:                  # a page showing a multi-tool that moved follows it
            follow = getattr(getattr(app, "pages", {}).get("inventories"), "follow", None)
            if follow is not None:
                follow(edit.moved)
    except edits.EditError as exc:
        messagebox.showinfo("Can't make this change", str(exc), parent=app)
        app.reload()                    # what the user saw may be older than the save
        return None
    except (api.EditRefused, api.PatchRefused, api.SaveDecodeError, OSError, ValueError) as exc:
        log.warning("an edit failed: %s", type(exc).__name__)
        messagebox.showerror("Nothing was changed", f"Nothing was changed: {why(exc)}", parent=app)
        return None
    except MemoryError:
        messagebox.showerror("Not enough memory",
                             "There is not enough memory to hold one more change. Apply "
                                    "the changes waiting first.", parent=app)
        return None
    except (LookupError, TypeError, AttributeError) as exc:
        # a save shaped in a way Savecraft does not expect (or a fault in it): said, not lost
        log.exception("an edit could not be built")
        messagebox.showerror("Nothing was changed",
                             "Savecraft could not make this change: an error in "
                                    "Savecraft, not in your save. Nothing was changed. The "
                                    "details are in errors.log (Settings > Bug reports).",
                             parent=app)
        app.reload()
        return None
    finally:
        app.configure(cursor="")
    timing.log.info("change held in %.2fs: %s", time.perf_counter() - began, made.change.what)
    _held_status(app, made.change.what)
    if kept is not None:                # the batch refreshes once, at its end
        kept["held"] += 1
        return made.change
    app.on_held()
    app.stale = True                    # until the window shows it
    app.reload(light=True)              # nothing was written: the vault's history stands
    return made.change


def _held_status(app, what: str) -> None:
    app.set_status(f"{what[:1].upper()}{what[1:]}: not written yet. "
                   f"Apply All Changes (on the Changes page) writes it.")


def _drops_question(app, drops) -> str:
    """The question before a change that leaves multi-tools for the game to drop, each named
    as the window shows it (it said "a multi-tool with no name" of Quilmora's
    Loop Clarifier, the name the game made up for it)."""
    data = app.snapshot.data if getattr(app, "snapshot", None) is not None else None
    return multitools.ask([present.version_name(asset, names, data)
                           for _place, asset, names in drops])


def _under_the_limit(app, edit: edits.Edit, made) -> bool:
    """Whether the change may be held as far as the game's construction limit goes
    (warn before any operation would push a save to 21,000 base parts or more):
    a change that brings a save to it or past it asks first; False when the user says no."""
    if not construction.touches(edit):
        return True
    store = app.held

    def work() -> list:
        out = []
        for place, text in made.texts.items():
            # the saves the change was made from and makes, parsed once already (2026-11-23)
            was = made.befores.get(place)
            now = made.roots.get(place)
            before = construction.totals(was if was is not None
                                         else _root_now(app, store, place))
            after = construction.totals(now if now is not None else api.parse_text(text))
            out += [(place, *hit) for hit in construction.reached(before, after)]
        return out
    try:
        found = busy(app, "Counting the base parts...", work)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        log.warning("the base parts a change makes could not be counted: %s", type(exc).__name__)
        return True
    if not found:
        return True
    snap = app.snapshot
    lines = []
    for place, context, before, after in found:
        name = snap.save_label(place, _save_name(snap, place)) if snap is not None else "the save"
        where = " (its expedition)" if context == "expedition" else ""
        lines.append(f"{name}{where}: {before:,} base parts now, {after:,} after it.")
    return bool(messagebox.askokcancel(
        "Base parts limit",
        "\n".join(lines) + f"\n\nThe game refuses to build anything once a save's base "
               f"parts come to {construction.LIMIT:,}. They are counted over the whole save: "
               f"{construction.WHAT_COUNTS}. Until parts are taken away, no part can be built "
               f"there.\n\nMake the change anyway?", parent=app,
        ok="Make the change", cancel="Cancel"))


def _save_name(snap, place: Place) -> str:
    return next((s.member.save_name for s in snap.live.saves if s.place == place), "")


def _unlocks_wanted(app, edit: edits.Edit, made, into: str = "") -> list | None:
    """What the change brings into a save that the save and its account have not unlocked
    (gates.py: "Ask if it's OK to unlock"), and the user's answer:
    the (place, unlocks) to unlock too, [] for none, None for Cancel (nothing is held).
    ``into``: the words naming the save it goes into (:func:`_into_words`), said first."""
    head = f"{into}\n\n" if into else ""
    data = app.snapshot.data if app.snapshot is not None else None
    if data is None or not gates.touches(edit):
        return []
    store = app.held

    def work() -> list:
        out = []
        for place, text in made.texts.items():
            # the saves the change was made from and makes, parsed once already (2026-11-23)
            before = made.befores.get(place)
            after = made.roots.get(place)
            before = before if before is not None else _root_now(app, store, place)
            after = after if after is not None else api.parse_text(text)
            try:                        # any account Savecraft changes (core 0.6.5.4: Xbox too)
                account = api.read_account(place.folder)
            except (OSError, ValueError):
                account = None
            missing = gates.brought(data, before, after, account)
            if missing:
                out.append((place, missing))
        return out
    try:
        found = busy(app, "Checking what it needs unlocked...", work)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        log.warning("the unlocks a change needs could not be told: %s", type(exc).__name__)
        return []
    if not found:
        return []
    every = [m for _p, missing in found for m in missing]
    can = [m for m in every if m.writable]
    cannot = [m for m in every if not m.writable]       # only an entitlement unlocks these
    besides = (f"\n\nSavecraft cannot unlock {_listed([m.name for m in cannot])}: only an "
               f"entitlement does." if cannot else "")
    if can:
        n = len(can)
        them = "them" if n != 1 else "it"
        answer = messagebox.askyesnocancel(
            "Not unlocked yet", f"{head}This change brings in what the save has not unlocked: "
                   f"{_listed([m.name for m in can])}. The game may not let you use "
                   f"{them}.{besides}\n\nUnlock {them} in that save too (a change of its "
                   f"own)?", parent=app,
            yes=f"Unlock {them} too", no="Make the change only", cancel="Cancel")
        if answer is None:
            return None
        if not answer:
            return []
        return [(place, [m for m in missing if m.writable]) for place, missing in found
                if any(m.writable for m in missing)]
    if not messagebox.askokcancel(
            "Not unlocked yet", f"{head}This change brings in what the save has not unlocked: "
                   f"{_listed([m.name for m in cannot])}. The game may not let you use "
                   f"{'them' if len(cannot) != 1 else 'it'}, and Savecraft cannot unlock "
                   f"{'them' if len(cannot) != 1 else 'it'}: only an entitlement does.\n\n"
                   f"Make the change anyway?", parent=app,
            ok="Make the change anyway", cancel="Cancel"):
        return None
    return []


def _hold_unlocks(app, unlocks: list) -> None:
    """Hold the unlocks the user asked for, each save's its own change after the one that
    needs them."""
    store = app.held
    for place, missing in unlocks:
        try:
            _edit, made = busy(app, "Making the change...", lambda p=place, m=missing:
                               writer.make_held(store, p, lambda root: gates.unlock(root, m)))
            app.held.hold(made)
        except (edits.EditError, api.EditRefused, api.PatchRefused, api.SaveDecodeError,
                OSError, ValueError) as exc:
            messagebox.showinfo("Unlocks", f"The unlocks were not added: {why(exc)}", parent=app)


def apply_all(app) -> api.WriteResult | None:
    """Write every held change: each save once, as one write that one undo puts back."""
    if _working(app):
        return None
    with change(app):
        return _apply_all(app)


def _recorded(app, places, write):
    """``write()``, with the corvette check of each save at ``places`` recorded before it
    (what the Vault keeps) and after it (what was written), so the Ship slots page never
    checks a version Savecraft made (when SC generates a backup for any
    reason, make sure it writes the status)."""
    from .. import slotflags
    cache = getattr(app, "cache_dir", None)
    store = app.held
    slotflags.record_places(cache, places)
    result = write()
    if getattr(result, "status", None) == "done":
        # what was written is the held changes (still held now): checked as parsed, one save
        # at a time, not decoded from disk again
        slotflags.record_places(cache, places, root_of=lambda p: store.shared_root(p)
                                if store.holds(p) else None)
        # and what it holds is known: kept under its new version for the read after this
        writer.keep_written_facts(store, places, cache)
    return result


def _apply_all(app) -> api.WriteResult | None:
    store = app.held
    if not store:
        app.set_status("No changes are waiting to be applied.")
        return None
    changed = store.changed_on_disk()   # first: a save another app emptied or replaced too
    if changed:
        _saved_since(app, changed)
        if not store:
            return None
    if not store.changed_places() and store.unlocks():     # unlocks wait, no save changes
        cancelled = len(store.drop_saves())
        written, count = _write_unlocks(app)
        if written:
            app.set_status(_unlocked_text(count).capitalize()
                           + (f" ({cancelled} save change{'s' if cancelled != 1 else ''} "
                              f"cancelled out)" if cancelled else "")
                           + ". Claim them at the reward vendors in the game; the Changes page "
                             "can undo it.")
        app.on_held()
        app.stale = True
        app.reload()
        return api.WriteResult(None, "done" if written else "refused",
                               "Written." if written else "An unlock still waits.", None, (), None)
    if not store.changed_places():      # they cancel each other out: nothing to write
        n = len(store.clear())
        app.set_status(f"The {n} change{'s' if n != 1 else ''} waiting cancel each other out: "
                       f"no save changes.")
        app.on_held()
        app.stale = True
        app.reload()
        return api.WriteResult(None, "done", "Nothing to write.", None, (), None)
    if not _ready(app, store.changed_places(), title="Apply All Changes"):
        return None
    folders = app.folders
    try:
        prepared = _prepare(app, lambda vault_root: writer.prepare_apply(
            store, vault_root=vault_root, live_dirs=folders))
        if prepared is None:
            return None
        plan = prepared.plan
        if plan.blocked:
            messagebox.showinfo("Apply All Changes",
                                scrub("\n\n".join(writer.notices(plan))), parent=app)
            return None
        if not confirm(app, plan, "Apply the changes anyway?",
                       places=(prepared.place, *prepared.also), vault=prepared.vault,
                       title="Apply All Changes", yes="Apply anyway", no="Not now"):
            return None
        places, held_now = store.changed_places(), list(store.changes)
        # what the changes put into the vault's storage first, what they take out after
        vault, left = writer._through(prepared.vault), storage.Left()
        result = busy(app, "Writing the saves...", lambda: _recorded(
            app, places, lambda: storage.around_write(
                vault, held_now, lambda: writer.write(prepared, plan.confirmations), left)))
    except storage.StorageFailed as exc:    # a file parked could not be written: no save was
        messagebox.showerror("Apply All Changes",
                             f"Nothing was written: {exc}. The changes still wait.",
                             parent=app)
        return None
    except writer.HeldChanged as since:
        _saved_since(app, since.places)
        return None
    except edits.EditError as exc:
        messagebox.showinfo("Apply All Changes", str(exc), parent=app)
        return None
    except (api.LiveOpError, api.StoreError, api.EditRefused, api.PatchRefused, OSError,
            ValueError, *storage.ERRORS) as exc:
        log.warning("applying failed: %s", type(exc).__name__)
        kept = getattr(exc, "storage_kept", None)
        if kept:                        # an error that may have come mid-write
            messagebox.showerror("Apply All Changes",
                                 f"The write stopped: {why(exc)}. The changes still wait. "
                                 + KEPT_AFTER_ERROR.format(names=_listed(
                                     [f"'{n}'" for n in kept])), parent=app)
            return None
        messagebox.showerror("Apply All Changes",
                             f"Nothing was written: {why(exc)}. The changes still "
                                    f"wait.", parent=app)
        return None
    except writer.Interrupted:          # another stopped write turned up after one was settled
        messagebox.showinfo("A stopped change waits",
                            "Another change stopped part-way and waits to be settled. "
                                   "Try again to settle it.", parent=app)
        return None
    if result.status == "done":
        if left:                        # what the storage was too busy for: tried again
            finish_storage_later(app, vault, left)
        n = len(store.drop_saves())
        # then the unlocks held for an account, each its own write
        written, count = _write_unlocks(app) if store else (True, 0)
        said_after_write(app, f"Applied {n} change{'s' if n != 1 else ''}"
                         + (f" and {_unlocked_text(count)}" if count else "")
                         + ". The Changes page can undo them."
                         + ("" if written else " An unlock still waits."))
    elif result.status == "failed":     # not put back fully: the saves may hold part of it
        n = len(store.drop_saves())     # the unlocks, not written yet, still wait
        messagebox.showerror("Apply All Changes", f"{scrub(result.text) or 'The write failed.'}\n\n"
                                    f"The {n} change{'s' if n != 1 else ''} waiting were let "
                                    f"go: make {'it' if n == 1 else 'them'} again once the "
                                    f"save is put back.",
                             parent=app)
    else:
        messagebox.showerror("Apply All Changes",
                             (scrub(result.text) or "The saves were not changed.")
                             + " The changes still wait.", parent=app)
    app.on_held()
    app.stale = True                    # until the saves are read back
    app.reload()
    return result


#: How often, and how far apart, the storage part of a write is tried again while a backup
#: holds the storage (ms): its lock waits 10 s each time, so about a minute and a half in all.
STORAGE_TRIES, STORAGE_PAUSE_MS = 6, 5000
#: Said while what a write's storage part could not finish is still being tried again
#: (an undo, a fetch, a delete or a restore meanwhile could leave an asset nowhere).
STORAGE_PENDING = ("Savecraft is still finishing the storage part of the last change written "
                   "(a backup is copying the storage): try again in a moment.")
#: Said when the window closes with that still to do.
STORAGE_AT_CLOSE = ("Savecraft could not finish the storage part of the last change written (a "
                    "backup was copying the storage). It finishes it the next time it starts.")
#: Asked before fetching back one whose park was put back since.
BACK_IN_SAVE = ("The change that parked {name} was put back since (an undo or a restore), so "
                "it is in its save again too. Fetching it back makes a second one. Fetch it "
                "anyway?")
#: Said when a write stopped with an error after its parked files were written.
KEPT_AFTER_ERROR = ("In case part of it was written, what it parks was kept in storage ({names}): "
                    "before you apply again, look on the Storage page, and delete what is "
                    "there twice.")
_PENDING_KEYS = itertools.count(1)


def _pending(app) -> dict:
    """What writes' storage parts could not finish yet, by key: (vault, storage.Left)."""
    found = getattr(app, "storage_pending", None)
    if found is None:
        found = app.storage_pending = {}
    return found


def finish_storage_later(app, vault, left, tries: int = 0, key: int | None = None) -> None:
    """What a write's storage part could not finish (``left``: the storage busy) tried again
    in the background, a few times (:data:`STORAGE_TRIES`); then the user is told what stays,
    each asset in storage and its save both, never in neither. Kept on the
    window meanwhile (:func:`settle_storage`, :func:`storage_on_close`)."""
    tries = tries or STORAGE_TRIES
    pending = _pending(app)
    if key is None:
        key = next(_PENDING_KEYS)
        pending[key] = (vault, left)
    elif key not in pending:
        return                          # finished meanwhile (an undo or the close did)
    if getattr(app, "working", False) or getattr(app, "checking", False):
        # never beside a change: its write has a storage part of its own (storage.around_write)
        app.after(STORAGE_WAIT_MS, lambda: finish_storage_later(app, vault, left, tries, key))
        return
    entry = pending[key]
    vault, left = entry
    box: dict = {}
    flying = _in_flight(app)
    flying.add(key)
    app.vault_jobs = getattr(app, "vault_jobs", 0) + 1     # no change starts meanwhile

    def work() -> None:
        box["left"] = storage.finish(vault, left)
    worker = threading.Thread(target=work, name="savecraft-storage", daemon=True)
    worker.start()

    def look() -> None:
        if worker.is_alive():
            app.after(100, look)
            return
        flying.discard(key)
        app.vault_jobs = max(0, getattr(app, "vault_jobs", 1) - 1)
        if pending.get(key) is not entry:
            return                      # settled or replaced meanwhile: that result stands
        still = box.get("left", left)
        if not still:
            pending.pop(key, None)
            page = getattr(app, "pages", {}).get("storage")
            if page is not None and getattr(app, "current", "") == "storage":
                page.refresh()
            return
        pending[key] = (vault, still)
        if tries > 1:
            app.after(STORAGE_PAUSE_MS,
                      lambda: finish_storage_later(app, vault, still, tries - 1, key))
            return
        pending.pop(key, None)
        when_free(app, lambda: messagebox.showinfo("Storage busy", storage.left_words(still),
                                                   parent=app))
    app.after(100, look)


def _in_flight(app) -> set:
    """The keys of :func:`_pending` a background try works on now."""
    found = getattr(app, "storage_in_flight", None)
    if found is None:
        found = app.storage_in_flight = set()
    return found


#: How often a background try of a storage part looks again while a change is made (ms).
STORAGE_WAIT_MS = 300


def _finish_pending(app) -> None:
    """Every write's storage part still waiting, tried once now under the busy pointer; one a
    background try works on now is left to it."""
    pending = _pending(app)
    flying = _in_flight(app)
    for key, (vault, left) in list(pending.items()):
        if key in flying:
            continue
        try:
            still = busy(app, "Finishing the storage...",
                         lambda v=vault, lf=left: storage.finish(v, lf))
        except Exception:  # noqa: BLE001 - storage.finish never raises; kept as it was
            still = left
        if still:
            pending[key] = (vault, still)
        else:
            pending.pop(key, None)


def settle_storage(app, title: str) -> bool:
    """Whether nothing of a write's storage part is still waiting: tried once now when it is;
    said when it still is (what an undo, a fetch, a delete or a restore does
    then could leave an asset in no save and not in storage)."""
    if not _pending(app):
        return True
    _finish_pending(app)
    if not _pending(app):
        return True
    messagebox.showinfo(title, STORAGE_PENDING, parent=app)
    return False


def storage_on_close(app) -> None:
    """The window closes: what a write's storage part could not finish yet is tried once more,
    else kept in Savecraft's own folder for the next start, and said."""
    if not _pending(app):
        return
    _finish_pending(app)
    pending = _pending(app)
    if not pending:
        return
    entries = list(pending.values())
    try:
        storage.save_left(entries)
    except OSError as exc:
        log.warning("the storage's unfinished part could not be kept: %s", type(exc).__name__)
        for _vault, left in entries:
            messagebox.showinfo("Storage busy", storage.left_words(left), parent=app)
        return
    pending.clear()
    messagebox.showinfo("Storage busy", STORAGE_AT_CLOSE, parent=app)


def finish_left_at_start(app) -> int:
    """What a write's storage part had not finished when the window last closed, tried again in
    the background; how many were found."""
    found = storage.load_left()
    for vault, left in found:
        finish_storage_later(app, vault, left)
    return len(found)


def storage_key(app) -> str:
    """The random secret a parked base's account is named with (a plain
    digest of a Steam folder could be reversed): made once, kept in Savecraft's settings."""
    key = getattr(app.settings, "storage_key", "")
    if not key:
        import secrets
        key = secrets.token_hex(16)
        app.keep_settings(dataclasses.replace(app.settings, storage_key=key))
    return key


def _grouped(adds) -> dict[str, list[str]]:
    """(account list, id) pairs as list -> ids."""
    out: dict[str, list[str]] = {}
    for name, rid in adds:
        out.setdefault(name, []).append(rid)
    return out


def _unlock_what(names: Sequence[str]) -> str:
    n = len(names)
    shown = ", ".join(names[:5]) + (f" and {n - 5} more" if n > 5 else "")
    return f"unlock {n} reward{'s' if n != 1 else ''} for the account ({shown})"


def unlock_rewards(app, place: Place, chosen: list) -> held.Change | None:
    """Hold an unlock of the rewards ``chosen`` (rewards.Reward) for the whole account of the
    save at ``place``, a pending change like any other
    (make the unlock a pending change with Undo): Apply All Changes writes the account file
    (the core keeps it in the vault first), Undo or Discard takes it back while it waits, and
    the Changes page undoes it once written."""
    if _working(app):
        return None
    locked = [r for r in chosen if not r.unlocked]
    if not locked:
        messagebox.showinfo("Unlock for the account",
                            "Those are unlocked for the account already.", parent=app)
        return None
    if not writer.changed_place(place):     # Steam, GOG and Xbox (core 0.6.5.4)
        messagebox.showinfo("Unlock for the account",
                            writer.place_why(place) or writer.NOT_CHANGED, parent=app)
        return None
    if app.read_only:
        app.set_status("Close No Man's Sky to change anything.")
        return None
    waiting = app.held.unlock_marks(place.folder)
    fresh = [r for r in locked if r.id not in waiting]
    if not fresh:
        app.set_status("Those unlocks wait already: Apply All Changes writes them.")
        return None
    # a title's items, given as the game's own unlock gives them (the game's data):
    # into the save first, a change of its own; a title whose items cannot be
    # given, or the played expedition blocks, is left out (said), the rest go on
    to_account, left_out = _title_items(app, place, [r.id for r in fresh if r.kind == "titles"])
    fresh = [r for r in fresh if not (r.kind == "titles" and r.id in left_out)]
    if not fresh:
        return None
    # a platform's special into the account's specials (the game's data), the rest by its kind
    adds = [(r.list or rewards.KINDS[r.kind].unlocked, f"^{r.id}") for r in fresh]
    adds += [(rewards.SPECIALS_UNLOCKED, f"^{i}") for i in to_account]
    # kept, so never the player's name
    names = [r.plain or r.name for r in fresh]
    try:
        made = app.held.hold_unlock(_unlock_what(names), place.folder, adds, names)
    except edits.EditError as exc:
        app.set_status(str(exc))
        return None
    app.set_status(f"Held: {made.what}. Apply All Changes writes it; Undo takes it back.")
    app.on_held()
    return made


#: A title not unlocked for the account, used (when applying it, ask the user
#: if they want you to unlock it for them or just assign the title without unlocking).
TITLE_LOCKED = ("'{name}' is not unlocked for this account yet. Used in this save only, the "
                "game shows it all the same, to other players too.\n\n"
                "Unlock it for the account too?")


#: The title window's line over the list: which are not unlocked, or that it is not known.
TITLES_LOCKED_NOTE = "Titles in this colour are not unlocked for this account yet."
TITLES_UNKNOWN_NOTE = "Savecraft cannot tell which titles this account unlocked."
#: An account whose file cannot be read.
TITLES_UNREAD_NOTE = ("Savecraft cannot read this account's file, so it cannot tell which "
                      "titles are unlocked.")
#: The save's own title, not unlocked: only its unlock is left to do.
TITLE_UNLOCK_ONLY = ("'{name}' is this save's title already, but not unlocked for this "
                     "account.\n\nUnlock it for the account?")
#: Use with no title in the list.
PICK_A_TITLE = "Select a title in the list first."


def ask_title(app, rows: list, current: str | None, known: bool, note: str = ""):
    """A window listing every title (``rows``: rewards.Reward of the titles kind), searched by
    their words: the titles the account has not unlocked in their own colour (``known``: the
    account was read, else ``note`` says why not), the save's own
    (``current``, an id) marked. The title picked, or None."""
    win = tk.Toplevel(app)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(app.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, "Title")
    ttk.Label(frm, text="Use which title in this save?").pack(anchor="w")
    said = ttk.Label(frm, text=TITLES_LOCKED_NOTE if known else note or TITLES_UNKNOWN_NOTE,
                     style="Muted.TLabel")
    said.pack(anchor="w", pady=(2, 6))
    if known:                           # in the colour it speaks of
        app.paint(said, foreground="locked")
    wanted = tk.StringVar(win)
    ttk.Entry(frm, textvariable=wanted, width=40).pack(anchor="w", fill="x")
    longest = max((len(r.name) for r in rows), default=0) + len(titles.THIS_SAVES) + 6
    box = tk.Listbox(frm, height=16, width=min(90, max(44, longest)), exportselection=False)
    box.pack(fill="both", expand=True, pady=8)
    nothing = ttk.Label(frm, style="Danger.TLabel")
    nothing.pack(anchor="w")
    shown: list = []

    def fill(*_a) -> None:
        words = wanted.get().strip().casefold()
        shown[:] = [r for r in rows if not words or words in r.name.casefold()]
        box.delete(0, "end")
        for r in shown:
            box.insert("end", f"{r.name}  ({titles.THIS_SAVES})" if r.id == current else r.name)
            if known and not r.unlocked:
                box.itemconfigure("end", foreground=app.p["locked"])
        if shown:
            at = next((n for n, r in enumerate(shown) if r.id == current), 0)
            box.selection_set(at)
            box.see(at)
    wanted.trace_add("write", fill)
    fill()
    picked: list = []

    def ok() -> None:
        sel = box.curselection()
        if not sel:                     # none found, or none picked
            nothing.configure(text=PICK_A_TITLE)
            return
        picked.append(shown[sel[0]])
        win.destroy()

    box.bind("<Double-1>", lambda e: ok())
    ttk.Button(frm, text="Use", style="Accent.TButton", command=ok).pack(side="right")
    ttk.Button(frm, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    closes_on_escape(win)
    centre_over(win, app)
    win.grab_set()
    app.wait_window(win)
    return picked[0] if picked else None


def choose_title(app, place: Place) -> held.Change | None:
    """Title...: every title of the game listed for the save at ``place`` (any platform
    Savecraft changes), the one picked used (:func:`use_title`)."""
    data = app.snapshot.data if app.snapshot is not None else None
    if data is None:
        messagebox.showinfo("Title", config.NO_GAME_DATA, parent=app)
        return None
    # why, before the list
    if _working(app) or not _ready(app, [place], title="Title"):
        return None
    store = app.held

    def work():
        account = api.read_account(place.folder)    # Xbox too (core 0.6.5.4)
        root = writer.root_seen(store, place)       # only read
        try:
            player = api.player_name(root, present.platform_key(place))   # GOG's own
        except (ValueError, TypeError):
            player = None
        return account, titles.title_of(root), player
    try:
        account, current, player = busy(app, "Reading the save...", work)
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Title",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    # an unlock waiting counts as made
    waiting = app.held.unlock_marks(place.folder)
    rows = [dataclasses.replace(r, unlocked=True) if r.id in waiting else r
            for r in rewards.titles_of(data, account, player)]
    known = account is not None
    picked = ask_title(app, rows, current, known,
                       note="" if known else TITLES_UNREAD_NOTE)
    if picked is None:
        return None
    return use_title(app, place, picked, known=known, current=current, checked=True)


def use_title(app, place: Place, title, *, known: bool = True, current: str | None = None,
              checked: bool = False) -> held.Change | None:
    """Hold the change that makes ``title`` (a rewards.Reward of the titles kind) the title of
    the save at ``place``, in the part of it the game plays (the game's data). A title the
    account has not unlocked (``known``: the account was read; an unlock
    waiting counts as made) asks first whether to unlock it for the account too, or only use
    it. The save's own (``current``, an id) is no change: only its unlock is offered, when it
    is locked. ``checked``: the save was found ready already. Returns the change held, or
    None."""
    data = app.snapshot.data if app.snapshot is not None else None
    if data is None:
        messagebox.showinfo("Title", config.NO_GAME_DATA, parent=app)
        return None

    if not checked and (_working(app) or not _ready(app, [place], title="Title")):
        return None
    locked = known and not title.unlocked and title.id not in app.held.unlock_marks(place.folder)
    if title.id == current:
        if not locked:
            app.set_status("That is this save's title already.")
            return None
        if messagebox.askyesnocancel("Title", TITLE_UNLOCK_ONLY.format(name=title.name),
                                     parent=app, yes="Unlock it for the account",
                                     no="Leave it locked", cancel="Cancel"):
            return unlock_rewards(app, place, [title])
        return None
    unlock = False
    if locked:
        unlock = messagebox.askyesnocancel("Title", TITLE_LOCKED.format(name=title.name),
                                           parent=app, yes="Unlock and use it",
                                           no="Use it in this save only", cancel="Cancel")
        if unlock is None:
            return None
    if unlock and titles.blocked_seasons(data, title.id):
        # the unlock refused, never the title alone (the No answer): said first
        read = _read_for_titles(app, place)
        refused = titles.blocked(read[0], data, title.id) if read is not None else "unread"
        if refused:
            if read is not None:
                messagebox.showinfo("Title", refused, parent=app)
            return None
    plain = title.plain or title.name       # kept: never the player's name
    made = run_edit(app, place, lambda root: titles.use_title(root, data, title.id, plain))
    if made is not None and unlock:
        unlock_rewards(app, place, [title])
    return made


def _read_for_titles(app, place: Place):
    """The save at ``place`` as held (only read) and the ids of its account's UnlockedSpecials
    (none when its account data cannot be read); None when it cannot be read (said)."""
    store = app.held

    def work():
        account = api.read_account(place.folder)
        return writer.root_seen(store, place), account
    try:
        root, account = busy(app, "Reading the save...", work)
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Title",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    settings = api.get(account, "UserSettingsData") if account is not None else None
    return root, {v.lstrip("^") for v in api.items(settings, rewards.SPECIALS_UNLOCKED)
                  if isinstance(v, str)}


def _title_items(app, place: Place, rids: list[str], *,
                 repair: bool = False) -> tuple[list[str], set[str]]:
    """Hold the change of the save at ``place`` that gives it the items of the titles
    ``rids``, as the game's own unlock of a title does (the game's data): an unlock, what its
    played part lacks; a ``repair``, what it lacks and its account does not offer either.
Returns the item ids its account's UnlockedSpecials lacks, of the titles
    kept (all their items: harmless, and an unlock again after an Undo still gives them),
    and the titles left out, said why: one the played expedition blocks (not
    in a repair), or whose items could not be given (the rest go on).
    Only a title with items, or one an expedition may block, reads the save."""
    data = app.snapshot.data if app.snapshot is not None else None
    if data is None:
        return [], set()
    rids = [r for r in rids if titles.items_of(data, r)
            or (not repair and titles.blocked_seasons(data, r))]
    if not rids:
        return [], set()
    read = _read_for_titles(app, place)
    if read is None:
        return [], set(rids)
    root, account = read
    left_out: set[str] = set()
    if not repair:
        said = []
        for rid in rids:
            refused = titles.blocked(root, data, rid)
            if refused:
                left_out.add(rid)
                said.append(refused)
        if said:
            messagebox.showinfo("Title items", said[0] if len(said) == 1 else
                                f"{said[0]}\n\n({len(said)} titles are left out.)", parent=app)
    todo = [r for r in rids if r not in left_out]
    lacks = {r: titles.missing_items(root, data, r, account if repair else None) for r in todo}
    wanted = [r for r in todo if lacks[r]]
    if wanted:
        only = {i for r in wanted for i in lacks[r]}
        made = run_edit(app, place, lambda r: titles.give_items(
            r, data, wanted, blocks=not repair, only=only)[0])
        if made is None:
            left_out |= set(wanted)
    kept = [r for r in todo if r not in left_out]
    to_account = [i for r in kept for i in titles.items_of(data, r) if i not in account]
    return list(dict.fromkeys(to_account)), left_out


def give_title_items(app, place: Place, chosen: list) -> held.Change | None:
    """Give the save at ``place`` the items of the titles ``chosen`` (rewards.Reward) its
    account holds that its played part was never given and its account does not offer
    (a repair; the game gives them only with its own unlock): a
    change of the save, and the items into the account's UnlockedSpecials,
    as the game's unlock does. Returns the last change held, or None."""
    if _working(app):
        return None
    if app.read_only:
        app.set_status("Close No Man's Sky to change anything.")
        return None
    if not writer.changed_place(place):         # its account too
        messagebox.showinfo("Title items",
                            writer.place_why(place) or writer.NOT_CHANGED, parent=app)
        return None
    held_before = len(app.held.changes)
    to_account, _left_out = _title_items(app, place, [r.id for r in chosen
                                                      if r.kind == "titles"], repair=True)
    if to_account:
        data = app.snapshot.data
        names = [(data.item(i).name if data.item(i) is not None else i) for i in to_account]
        try:
            app.held.hold_unlock(_unlock_what(names), place.folder,
                                 [(rewards.SPECIALS_UNLOCKED, f"^{i}") for i in to_account],
                                 names)
        except edits.EditError as exc:
            app.set_status(str(exc))
        app.on_held()
    if len(app.held.changes) == held_before:
        app.set_status("This save has the items of those titles already.")
        return None
    return app.held.changes[-1]


def learn_unlocks(app, place: Place, chosen: list) -> held.Change | None:
    """Hold an unlock in the save at ``place`` of the in-play unlocks ``chosen``
    (rewards.Reward of :data:`rewards.PLAY_KINDS`): each id into its list of the
    context the game plays, a change of that save like any other."""
    if not rewards.IN_PLAY_WRITES:
        app.set_status("Unlocking in a save waits for an in-game check.")
        return None
    fresh = [r for r in chosen if not r.unlocked]
    if not fresh:
        app.set_status("This save knows those already.")
        return None
    if not writer.changed_place(place):
        messagebox.showinfo("Learn", writer.NOT_CHANGED, parent=app)
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    ids = tuple(r.id for r in fresh)
    store = app.held                    # the worker holds no window (as run_edit's)
    risky = [r.name for r in fresh if r.milestone]
    # what the running expedition's milestones name: only after the strongest warning,
    # ticked (GGF 2026-12-25); asked once, before anything else, for all of them
    if risky:
        from . import milestonewarn
        if not milestonewarn.asked(app, risky):
            return None

    def make():
        edit, made = writer.make_held(store, place, lambda root: rewards.learn(
            root, fresh, data, milestones_ok=bool(risky)))
        return edit, dataclasses.replace(made, change=dataclasses.replace(
            made.change, learns=(place, ids)))
    return run_made(app, [place], make)


def forget_unlocks(app, place: Place, chosen: list) -> held.Change | None:
    """Hold a Forget in the save at ``place`` of ``chosen`` (Right-click
    should offer to un-learn things that can be learned), a change of that save like any
    other; what the game data does not let it forget is refused, saying why."""
    if not writer.changed_place(place):
        messagebox.showinfo("Forget", writer.NOT_CHANGED, parent=app)
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    ids = tuple(r.id for r in chosen)
    store = app.held                    # the worker holds no window (as run_edit's)

    def make():
        edit, made = writer.make_held(store, place,
                                      lambda root: rewards.forget(root, chosen, data))
        return edit, dataclasses.replace(made, change=dataclasses.replace(
            made.change, forgets=(place, ids)))
    return run_made(app, [place], make)


def run_made(app, places: list[Place], make) -> held.Change | None:
    """Hold what ``make()`` makes ((edit, made)), as :func:`run_edit` holds a change."""
    if _working(app):
        return None
    if mixes_platforms(app, places):
        messagebox.showinfo("One platform at a time", MIXED_PLATFORMS, parent=app,
                            watch=howto.message_link("one platform"))
        return None
    with change(app):
        return _hold_change(app, places, make)


def _unlocked_text(n: int) -> str:
    """What the unlocks written did, counted as written, not as chosen."""
    return f"unlocked {n} reward{'s' if n != 1 else ''} for the account"


def _write_unlocks(app) -> tuple[bool, int]:
    """Write every unlock held, one account at a time; each written is let go, each that
    cannot be is said and still waits. (whether all were written, how many ids were)."""
    store, folders, every, count = app.held, app.folders, True, 0
    for folder, adds in list(store.unlocks().items()):
        held_here = [c for c in store.changes if c.unlock is not None and c.unlock[0] == folder]
        named = [(tuple(a), n) for c in held_here for a, n in zip(c.unlock[1], c.unlock[2])]
        names = [n for _a, n in named]
        try:
            prepared = _prepare(app, lambda vault_root, f=folder, g=_grouped(adds),
                                w=_unlock_what(names): writer.prepare_unlock(
                                    f, g, w, vault_root=vault_root, live_dirs=folders))
            if prepared is not None and not prepared.plan.blocked \
                    and set(prepared.plan.adds) != set(adds):
                # the account holds some already: named as what is written
                kept = set(prepared.plan.adds)
                names = [n for a, n in named if a in kept] or names
                prepared = _prepare(app, lambda vault_root, f=folder,
                                    g=_grouped(prepared.plan.adds), w=_unlock_what(names):
                                    writer.prepare_unlock(f, g, w, vault_root=vault_root,
                                                          live_dirs=folders))
            if prepared is None:
                every = False
                continue
            if prepared.plan.blocked:
                if prepared.plan.blocked[0].code == "NOTHING_TO_UNLOCK":
                    store.drop_unlocks(folder)      # the account has them now: nothing to write
                    continue
                messagebox.showinfo("Unlock for the account",
                                    prepared.plan.blocked[0].text, parent=app)
                every = False
                continue
            result = busy(app, "Writing the account file...",
                          lambda p=prepared, f=folder, w=_unlock_what(names), n=tuple(names),
                          v=app.vault_root: writer.write_held_unlock(p, f, w, n, v))
        except (api.LiveOpError, api.StoreError, OSError, ValueError) as exc:
            log.warning("unlocking failed: %s", type(exc).__name__)
            messagebox.showerror("Unlock for the account",
                                 f"The account file was not written: {why(exc)}. The "
                                        f"unlock still waits.", parent=app)
            every = False
            continue
        except writer.Interrupted:
            messagebox.showinfo("A stopped change waits",
                                "Another change stopped part-way and waits to be "
                                       "settled. Try again to settle it.", parent=app)
            return False, count
        if result.status == "done":
            store.drop_unlocks(folder)
            count += len(prepared.plan.adds)    # what was written
        else:
            messagebox.showerror("Unlock for the account",
                                 (scrub(result.text) or "The account file was not "
                                         "changed.") + " The unlock still waits.", parent=app)
            every = False
    return every, count


DUPLICATE_NOTE = (
    "The copy is a save of its own that reached the same point: it gets a new playthrough id, "
    "so the game and its cloud sync never take the two for one. Everything in it stays as it "
    "is. What the two then share:\n\n"
    "- A settlement this save owns: each save keeps its own copy. When you save after something "
    "changes there, the game sends a short summary (name, buildings, stats, population) to "
    "Hello Games' servers so other players can see it. It never loads that back into a save "
    "that owns the settlement. So the two saves play it separately: nothing you do in one shows "
    "in the other. Other players see one of the two, usually the one saved last.\n"
    "- Your bases: each save keeps its own, at the same places, and they do not clash. If you "
    "upload a base from both saves, other players may see two at one place.\n"
    "- Discoveries: the ones uploaded already are not sent again; one still waiting to be "
    "uploaded may be sent from each save.\n"
    "- Frigate expeditions under way finish in both saves, and each pays its rewards.\n"
    "- Account rewards (expeditions, Twitch, Quicksilver shop): the copy knows which were "
    "claimed, so none is claimed twice.\n\n"
    "Savecraft cannot undo it, as it never empties a slot: to remove the copy, delete that "
    "save in the game's load screen.")


def duplicate_save(app, place: Place) -> api.WriteResult | None:
    """Put a copy of the save at ``place`` into an empty slot of its folder as a new
    playthrough (the game's data): written at once after a question, not held
    (it makes a save, it changes none); the core keeps it in the vault first."""
    if _working(app):
        return None
    if place.platform != "steam":
        messagebox.showinfo("Duplicate as a new playthrough",
                            "Savecraft duplicates Steam and GOG saves only, for now.", parent=app)
        return None
    if app.held.root(place) is not None:
        messagebox.showinfo("Duplicate as a new playthrough",
                            "That save has changes waiting. Apply them or take them back "
                                   "first, so the copy is the save as it is.", parent=app)
        return None
    if api.game_running() is not False:
        messagebox.showinfo("Duplicate as a new playthrough",
                            "No Man's Sky is running (or Savecraft cannot tell). Close "
                                   "the game first.", parent=app)
        return None
    try:
        with wait_cursor(app):          # the folder's saves read
            free = writer.empty_slots(place.folder)
    except (OSError, ValueError) as exc:
        messagebox.showinfo("Duplicate as a new playthrough",
                            f"That save folder cannot be read now: {why(exc)}",
                            parent=app)
        return None
    if not free:
        messagebox.showinfo("Duplicate as a new playthrough",
                            "Every slot of that account holds a save. Make room first: "
                                   "NMS Save Vault can keep a save and empty its slot.",
                            parent=app)
        return None
    picked = choose(app, app, "Duplicate it into which empty slot?",
                    [f"Slot {n}" for n in free], title="Duplicate as a new playthrough",
                    ok="Duplicate here")
    if picked is None:
        return None
    slot = free[picked]
    snap = app.snapshot
    name = snap.save_label(place, "this save") if snap is not None else "this save"
    if not messagebox.askokcancel(
            "Duplicate as a new playthrough",
            f"Duplicate {name} into slot {slot} as a new playthrough?\n\n{DUPLICATE_NOTE}",
            icon=messagebox.QUESTION, default=messagebox.CANCEL, parent=app,
            ok="Duplicate", cancel="Cancel"):
        return None
    # the questions above let the window run: a write that stopped part-way may have been
    # settled meanwhile, or a change begun, and the slot taken
    if _working(app):
        return None
    try:
        with wait_cursor(app):
            still = writer.empty_slots(place.folder)
    except (OSError, ValueError):
        still = []
    if slot not in still:
        messagebox.showinfo("Duplicate as a new playthrough",
                            f"Slot {slot} is not empty any more, so nothing was copied. "
                            "Try again to pick an empty slot.", parent=app)
        return None
    folders = app.folders
    with change(app):
        try:
            prepared = _prepare(app, lambda vault_root: writer.prepare_duplicate(
                place, slot, vault_root=vault_root, live_dirs=folders))
            if prepared is None:
                return None
            plan = prepared.plan
            if plan.blocked:
                messagebox.showinfo("Duplicate as a new playthrough",
                                    scrub("\n\n".join(writer.notices(plan))), parent=app)
                return None
            if not confirm(app, plan, "Duplicate it anyway?",
                           title="Duplicate as a new playthrough", yes="Duplicate anyway",
                           no="Cancel"):
                return None
            result = busy(app, "Writing the copy...",
                          lambda: writer.write(prepared, plan.confirmations))
        except edits.EditError as exc:
            messagebox.showinfo("Duplicate as a new playthrough", str(exc), parent=app)
            return None
        except (api.LiveOpError, api.StoreError, api.EditRefused, api.PatchRefused, OSError,
                ValueError) as exc:
            log.warning("duplicating failed: %s", type(exc).__name__)
            messagebox.showerror("Duplicate as a new playthrough",
                                 f"Nothing was written: {why(exc)}.", parent=app)
            return None
        except writer.Interrupted:
            messagebox.showinfo("A stopped change waits",
                                "Another change stopped part-way and waits to be "
                                       "settled. Try again to settle it.", parent=app)
            return None
    if result.status == "done":
        said_after_write(app, f"Duplicated into slot {slot} as a new playthrough.")
    else:
        messagebox.showerror("Duplicate as a new playthrough",
                             scrub(result.text) or "No save was written.", parent=app)
    app.stale = True                    # a new slot to list
    app.reload()
    return result


def _mission_edit(chosen, data, make):
    """The edit ``make(root, mission)`` made from the save as held then, on the mission
    ``chosen`` found again, at the stage it was shown at: one that moved since is never
    changed from what the window showed (a back would become a skip)."""
    def build(now: dict) -> edits.Edit:
        same = next((m for m in missions_.missions(now, data) if m.context == chosen.context
                     and m.id == chosen.id and m.seed == chosen.seed), None)
        if same is None:
            raise edits.EditError("That mission is not in the save now.")
        if same.progress != chosen.progress:
            raise edits.EditError("That mission moved since it was shown; choose again.")
        return make(now, same)
    return build


def fix_mission(app, place: Place) -> held.Change | None:
    """Move a running mission of the save at ``place`` to another step, finish it, restart
    it, or run one of the game's own repairs again where the save shows a need for it (user
    need 14): chosen in the Fix a mission window, then held as any change, after the
    question the change asks."""
    from . import missionfix
    if _working(app) or not _ready(app, [place], title="Fix a mission"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        found = missions_.missions(root, data)
        fixes = missions_.needed_repairs(root, data)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Fix a mission",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    # only what the game's mission log names
    running = [m for m in found if m.running and not missions_.why_not(root, m)
               and missions_.listed(m)]
    if not running and not fixes:
        # the advice fits why (review 2 D3): a newer game's save waits for a newer Savecraft;
        # an older one's renumbered missions come back once the game saves it again
        refused = [missions_.why_not(root, m) for m in found
                   if m.running and missions_.listed(m)]
        if refused and all("newer game" in w for w in refused):
            hint = (" This save is from a newer game than Savecraft's game data: a newer "
                    "Savecraft will know its missions.")
        elif refused and all("game update changed it" in w for w in refused):
            hint = (" A game update numbered its running missions otherwise: load the save "
                    "in the game, save once, then try again.")
        else:
            hint = ""
        messagebox.showinfo("Fix a mission",
                            "Savecraft can change no mission of this save: none runs that it "
                            "may change, and it shows no need for any of the game's own "
                            "repairs." + hint, parent=app)
        return None
    notes = [missions_.tracking_note(root, data, c) for c, _l in missions_.CONTEXTS]
    what = missionfix.window(app, root, running, fixes, " ".join(n for n in notes if n))
    if what is None:
        return None
    kind, chosen = what[0], what[1]

    def again(make):
        return _mission_edit(chosen, data, make)
    if kind in ("restart", "repair"):
        return run_edit(app, place, again(missions_.restart))
    k = chosen.finished if kind == "finish" else what[2]
    force = kind == "move" and what[3]
    return run_edit(app, place, again(lambda now, m: missions_.step_to(now, m, k, force)))


def undo_held(app) -> held.Change | None:
    """Take back the newest change not applied yet."""
    if _working(app):
        return None
    taken = app.held.undo()
    if taken is None:
        app.set_status("No changes are waiting.")
        return None
    app.set_status(f"Taken back: {taken.what}.")
    app.on_held()
    app.stale = True
    # nothing was written: the vault's history stands, as when it was held
    # (Ctrl+Z took "about 4 seconds")
    app.reload(light=True)
    return taken


def discard_held(app) -> int:
    """Discard every change not applied yet, after asking."""
    if _working(app) or not app.held:
        return 0
    n = len(app.held)
    if n == 1:
        question = "Discard the 1 pending change? It was never written to any save."
    else:
        question = f"Discard the {n} pending changes? None was ever written to any save."
    if not messagebox.askyesno("Discard changes", question, parent=app,
                               yes="Discard them" if n != 1 else "Discard it",
                               no="Keep them" if n != 1 else "Keep it"):
        return 0
    app.held.clear()
    app.set_status(f"Discarded {n} pending change{'s' if n != 1 else ''}.")
    app.on_held()
    app.stale = True
    app.reload(light=True)              # nothing was written: the vault's history stands
    return n


def _prepare(app, prepare) -> writer.Prepared | None:
    """``prepare(vault_root)`` off the Tk thread, after settling what it needs first: a write
    that stopped part-way, no vault yet, or a vault that cannot be reached (S16)."""
    def made():
        root = app.vault_root
        return busy(app, "Reading the saves and planning the write...", lambda: prepare(root))
    try:
        try:
            return made()
        except writer.Unreachable as gone:
            return _unreachable(app, gone, made)
    except writer.Interrupted as stopped:
        if not settle(app, stopped):
            return None
        return made()
    except writer.NoVault as missing:
        if app.settings.vault and app._test_vault is None:
            # the vault chosen in Settings went (its drive's letter taken by another disk, the
            # folder moved): none is ever started in its place
            messagebox.showinfo("Vault folder missing",
                                CHOSEN_GONE.format(where=missing.where), parent=app)
            return None
        if not messagebox.askyesno(
                "Start a vault",
                "Before Savecraft changes a save it keeps a copy of it in a vault, so "
                       "every change can be undone. There is no vault yet.\n\nStart one at\n"
                       f"{missing.where}?\n\nNMS Save Vault uses the same vault if you install "
                       "it later.", parent=app, yes="Start a vault", no="Cancel"):
            return None
        api.create_vault(missing.where)
        return made()


RETRY, NEW_VAULT = "Retry", "Start a new vault in the default place"

#: Why a folder picked in Settings is not used as the vault: it holds other
#: things, and no vault.
NOT_A_VAULT = ("That folder holds other files and no vault. Pick an empty folder to start a "
               "new vault in (make one in the folder window), or the folder of a vault: the "
               "one NMS Save Vault shows under File > Choose vault folder. A vault of an "
               "older NMS Save Vault is used once that NMS Save Vault, updated, opens it.")
#: Asked before a new vault is started in an empty folder picked in Settings (a beta tester,
#: 2026-12-08: "Couldn't select another drive\folder for the Vault Folder").
NEW_VAULT_HERE = ("{where} is empty. Start a new vault there? Savecraft then keeps its backups "
                  "there, and Make full backup now backs your saves up into it.")
#: Asked when an empty folder is picked and a vault is in use now (ask if
#: they want to move the existing vault contents, or start a brand new one. Especially
#: important if there are items in storage! And warn that save-vault will not know of this).
MOVE_OR_NEW = ("{where} is empty. Your vault now, {current}, holds {backups} and {parked}.")
PARKED_FIRST = ("Parked in storage: {parked}. They are in no save: move your vault to keep them "
                "with you.")
MOVE_LINE = "Move my vault here: everything in it goes to the new folder."
NEW_LINE = ("Start a new, empty vault: your {backups} and {parked} stay in the old vault, and "
            "don't show here (storage looks empty) until you choose that folder again.")
VAULT_APP_LINE = ("NMS Save Vault: a moved vault is followed there too. A new vault is not: "
                  "NMS Save Vault keeps the old one unless you choose the new folder in its "
                  "Settings.")
#: The same, when Savecraft's vault is not NMS Save Vault's.
VAULT_APP_OTHER = ("NMS Save Vault uses another vault, {shared}, and goes on using it whatever "
                   "you choose here.")
#: Moved, but NMS Save Vault's settings were not changed to follow it.
VAULT_APP_NOT_TOLD = ("NMS Save Vault still looks for your vault at {old}. Open NMS Save Vault "
                      "and choose {where} in its Settings (File > Choose vault folder), or it "
                      "shows none of your backups.")
#: A new vault would be inside a vault or a save folder of the game.
INSIDE_REFUSED = ("That folder is inside a vault or a save folder of the game. Choose a folder "
                  "outside them.")
#: The old folder kept files the move could not remove (core 0.7.1 VaultMove.left_behind).
LEFT_BEHIND = ("Your vault is now at {where}. {count} could not be removed from the old folder, "
               "{old}; the vault does not need them, and you may delete them.")
MOVE_WORDS, NEW_WORDS = "Move my vault here", "Start a new, empty vault"
#: Why Move is greyed while the core has no move.
NO_MOVE = "needs a newer NMS Save Vault core."
CHANGES_WAIT = ("Apply or take back the changes waiting first: they belong to the vault in "
                "use now.")
#: The vault chosen in Settings is not there now.
CHOSEN_GONE = ("The vault chosen in Settings, {where}, isn't there now. Connect the drive it "
               "is on, or choose its folder again in Settings. Nothing was written.")
#: Asked before a vault other than NMS Save Vault's is used.
OTHER_THAN_SHARED = ("NMS Save Vault (or Savecraft before) keeps its backups in another vault: "
                     "{shared}.\n\nWith two vaults, each keeps its own backups and the two apps "
                     "do not wait for each other. Use {picked} anyway?")


def choose_vault(app) -> Path | None:
    """Settings: use the vault in a folder the user picks (for the beta: one
    "somewhere that isn't the standard place"), kept for the next start; everything is read
    again from it. Not while changes wait. An empty folder gets a new vault, after a question
    (a beta tester, 2026-12-08: an empty folder on another drive was refused, so the vault
    stayed in the default place); a folder holding other things and no vault is refused,
    saying why."""
    if _working(app):
        return None
    if app.held.changes:
        messagebox.showinfo("Choose vault folder", CHANGES_WAIT, parent=app)
        return None
    # a write's storage part still to finish goes into the vault in use now
    if not settle_storage(app, "Choose vault folder"):
        return None
    with native_dialog():
        picked = filedialog.askdirectory(parent=app, mustexist=True,
                                         title="The vault folder Savecraft uses")
    if not picked:
        return None
    root = Path(picked)
    # the core reads any folder that is not a vault as one of the older layout: an empty one is
    # told apart first
    if not _empty_folder(root) and not _holds_vault(root):
        messagebox.showinfo("Choose vault folder", NOT_A_VAULT, parent=app)
        return None
    warned = False                      # the new place's question said it already
    if _empty_folder(root):
        current = Path(app.vault_root) if app.vault_root is not None else api.vault_dir()
        if _holds_vault(current) and not _same_folder(current, root):
            answer = _move_or_new(app, current, root)
            if answer is None:
                return None
            if answer:
                return root if _move_vault(app, current, root) else None
            warned = True
        elif not messagebox.askyesno("Choose vault folder", NEW_VAULT_HERE.format(where=root),
                                     parent=app, yes="Start a vault here", no="Cancel"):
            return None
        # never inside a vault or a live save folder, as Move refuses it
        if any(_inside(root, r) for r in (current, api.vault_dir(), *_live_folders(app))):
            messagebox.showinfo("Choose vault folder", INSIDE_REFUSED, parent=app)
            return None
        try:                            # chosen here: never refused for NMS Save Vault's own
            api.create_vault(root, chosen_missing_ok=True)      # vault being away
        except (api.StoreError, OSError, ValueError) as exc:
            messagebox.showerror("Choose vault folder",
                                 f"No vault was started there: {why(exc).rstrip('.')}. "
                                 f"Pick a folder Savecraft can write to.", parent=app)
            return None
    shared = api.vault_dir()
    if not warned and not _same_folder(shared, root) and _holds_vault(shared) \
            and not messagebox.askyesno(
            "Choose vault folder",
            OTHER_THAN_SHARED.format(shared=shared, picked=root), parent=app,
            yes="Use it anyway", no="Cancel"):
        return None
    _use_vault(app, str(root))
    return root


def _same_folder(a: Path, b: Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return str(a) == str(b)


def _inside(path: Path, root: Path) -> bool:
    """Whether ``path`` is ``root`` or inside it."""
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError):
        return False
    return True


def _live_folders(app) -> list[Path]:
    """The live save folders the window shows."""
    try:
        return [Path(f) for f in (app.folders or api.live_save_dirs())]
    except OSError:
        return []


def _vault_counts(root: Path) -> tuple[int, int]:
    """How many backups and items parked in storage the vault at ``root`` holds (read off the
    window's thread)."""
    try:
        backups = len(api.open_vault(root).entries())
    except (api.StoreError, OSError):
        backups = 0
    try:
        parked = api.storage_summary(root).count
    except (api.StoreError, OSError, AttributeError):
        parked = 0
    return backups, parked


def _counted(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _move_or_new(app, current: Path, root: Path) -> bool | None:
    """Move the vault in use into the empty folder ``root`` (True), start a new one there
    (False), or neither (None): one question, saying what the vault holds; what is parked is
    said first when there is any, and Move is then the default."""
    backups, parked = busy(app, "Reading the vault...", lambda: _vault_counts(current))
    b = _counted(backups, "backup", "backups")
    s = _counted(parked, "item parked in storage", "items parked in storage")
    lines = [MOVE_OR_NEW.format(where=root, current=current, backups=b, parked=s)]
    if parked:
        lines.insert(0, PARKED_FIRST.format(parked=_counted(parked, "item", "items")))
    shared = api.vault_dir()
    lines += [MOVE_LINE, NEW_LINE.format(backups=b, parked=s),
              VAULT_APP_LINE if _same_folder(shared, current)
              else VAULT_APP_OTHER.format(shared=shared)]
    can_move = callable(getattr(api, "move_vault", None))
    return messagebox.askyesnocancel(
        "Choose vault folder", "\n\n".join(lines), parent=app,
        yes=MOVE_WORDS, no=NEW_WORDS, cancel="Cancel",
        default=messagebox.YES if parked and can_move else messagebox.NO,
        off={} if can_move else {messagebox.YES: NO_MOVE},
        icon=messagebox.WARNING if parked else None)


def _move_vault(app, current: Path, root: Path) -> bool:
    """The vault in use moved into ``root`` by the core (api.move_vault), under the hourglass,
    then used from there; refused in plain words. Whether it moved."""
    mover = getattr(api, "move_vault", None)
    if not callable(mover):
        messagebox.showinfo("Choose vault folder", f"{MOVE_WORDS}: {NO_MOVE}", parent=app)
        return False
    move_error = getattr(api, "VaultMoveError", api.StoreError)
    # NMS Save Vault's vault (the one Savecraft followed when no folder was chosen here)
    was_shared = _same_folder(api.vault_dir(), current)
    following = not app.settings.vault
    try:
        moved = busy(app, "Moving your vault...", lambda: mover(current, root))
    except (move_error, api.StoreError, OSError, ValueError) as exc:
        messagebox.showerror("Choose vault folder",
                             f"Your vault was not moved: {why(exc).rstrip('.')}. It is still "
                             f"at {current}.", parent=app)
        return False
    told = bool(tuple(getattr(moved, "repointed", ()) or ()))
    # following NMS Save Vault, and its settings follow the move: Savecraft goes on following
    # them, never pinned to the folder (a later move in NMS Save Vault)
    if following and told and _same_folder(api.vault_dir(), root):
        _use_vault(app, "")
    else:
        _use_vault(app, str(root))
    if was_shared and not told and _vault_app_found():
        messagebox.showinfo("Choose vault folder", VAULT_APP_NOT_TOLD.format(
            old=current, where=root), parent=app)
    left = tuple(getattr(moved, "left_behind", ()) or ())
    if left:
        messagebox.showinfo("Choose vault folder", LEFT_BEHIND.format(
            where=root, old=current, count=_counted(len(left), "file", "files")), parent=app)
    return True


def _vault_app_found() -> bool:
    """Whether NMS Save Vault is set up on this machine (the core's public
    ``api.vault_app_found``, core 0.7.3.1): without it there is no app to tell of a move.
    Unknown (an older core): True, so the notice is never lost."""
    found = getattr(api, "vault_app_found", None)
    return bool(found()) if callable(found) else True


def _empty_folder(root: Path) -> bool:
    """Whether ``root`` is a folder with nothing in it (a new vault may start there)."""
    try:
        return root.is_dir() and not any(root.iterdir())
    except OSError:
        return False


def _holds_vault(root: Path) -> bool:
    try:
        api.open_vault(root)
    except (api.StoreError, OSError):
        return False
    return True


def use_shared_vault(app) -> None:
    """Settings: use NMS Save Vault's vault again (else the default place)."""
    if _working(app):
        return
    if app.held.changes:
        messagebox.showinfo("The vault", CHANGES_WAIT, parent=app)
        return
    _use_vault(app, "")


def _use_vault(app, chosen: str) -> None:
    app.keep_settings(dataclasses.replace(app.settings, vault=chosen))
    app.vault_root = app.settings.vault_dir()
    app.reload()


def vault_words(app) -> str:
    """The vault in use, and whose, for Settings."""
    default = api.default_vault_dir()
    if app.vault_root is not None:
        root = Path(app.vault_root)
        chosen = app.settings.vault_dir()
        # a new vault started in the default place this session is not the one chosen
        whose = ("chosen here" if chosen is not None and _same_folder(chosen, root)
                 else "in use until Savecraft closes")
    else:
        root = api.vault_dir()
        whose = ("NMS Save Vault's" if not _same_folder(root, default)
                 else "the default place, also NMS Save Vault's unless it chose another")
    if root.is_dir():
        there = ""
    elif _same_folder(root, default):
        there = ": no vault there yet; Savecraft starts one when you apply your first change"
    else:                               # never started in its place
        there = ": not found now; connect the drive it is on"
    return f"{root}  ({whose}){there}"


def _unreachable(app, gone: writer.Unreachable, made) -> writer.Prepared | None:
    """Ask until the vault is reached, a new one is started, or the user cancels (ESC)."""
    while True:
        picked = choose(app, app, f"The vault is at {gone.where}, which isn't reachable. "
                                  f"Connect the drive and press Retry, or start a new vault "
                                  f"in the default place?", [RETRY, NEW_VAULT], title="The vault",
                        ok="Do this")
        if picked is None:
            return None
        if picked == 1:
            where = api.default_vault_dir()
            try:                            # the user chose it: the unplugged one stays chosen
                api.create_vault(where, chosen_missing_ok=True)
            except (api.StoreError, OSError) as exc:
                messagebox.showerror("Vault folder",
                                     f"A new vault cannot be started at {where}: {why(exc)}",
                                     parent=app)
                continue
            app.vault_root = where          # from now on, in this window
            app.set_status(f"Changes are kept in the new vault at {where}.")
        try:
            return made()
        except writer.Unreachable as again:
            gone = again


def which_list(parent, query: str, n_assets: int, n_items: int,
               n_unlocks: int = 0) -> str | None:
    """A word in the top search box that matches both: "assets", "items", or None (Cancel,
    Esc). Find items' unlocks count as its matches."""
    app = parent
    win = tk.Toplevel(parent)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(parent.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, "Search")
    ttk.Label(frm, text=f"'{query}' matches both. Show:").pack(anchor="w", pady=(0, 10))
    picked: list[str] = []

    def pick(which: str) -> None:
        picked.append(which)
        win.destroy()

    row = ttk.Frame(frm)
    row.pack(fill="x")
    ttk.Button(row, text=f"Assets ({n_assets:,})", style="Accent.TButton",
               command=lambda: pick("assets")).pack(side="left")
    items = (f"Inventory items and unlocks ({n_items + n_unlocks:,})" if n_unlocks else
             f"Inventory items ({n_items:,})")
    ttk.Button(row, text=items,
               command=lambda: pick("items")).pack(side="left", padx=6)
    ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left")
    closes_on_escape(win)           # as Cancel, before a click in it
    centre_over(win, parent)
    win.grab_set()
    parent.wait_window(win)
    return picked[0] if picked else None


#: Why a save on another platform is no target (a source may be on any: it is only read).
STEAM_ONLY = "Steam and GOG saves only"
#: Why a save of a platform Savecraft does not change is no target (Steam, GOG, Xbox are).
NOT_CHANGED = "not a platform Savecraft changes"
#: A move writes two saves as one: the core writes them all Steam (GOG) or all Xbox.
MOVE_PLATFORM = "a move stays on one platform (copy it instead)"
#: Apply All Changes writes them as one: all Steam (GOG) or all Xbox.
MIXED_PLATFORMS = ("Apply the changes waiting first: changes to Steam (and GOG) saves and to "
                   "Xbox saves are applied separately.")


def mixes_platforms(app, places) -> bool:
    """Whether a change of ``places`` would wait beside changes of another platform's saves:
    Apply All Changes writes them all Steam or all Xbox (core 0.6.5.3)."""
    held_places = list(app.held.places()) if app.held.changes else []
    return len({p.platform for p in [*held_places, *places]}) > 1


def one_platform(app, places) -> bool:
    """Whether changes of ``places`` may be made together and beside those waiting: of one
    platform (said once when not)."""
    if mixes_platforms(app, places):
        messagebox.showinfo("One platform at a time", MIXED_PLATFORMS, parent=app,
                            watch=howto.message_link("one platform"))
        return False
    return True


def move_target_why(app, copy) -> Callable[[object, str], str]:
    """:func:`_target_why` for a move: also no save of another platform."""
    why = _target_why(app, copy)

    def move_why(place, game: str) -> str:
        if place.platform != copy.place.platform:
            return MOVE_PLATFORM
        return why(place, game)
    return move_why


#: Why Copy (and Move) to another save leaves a save out (only if target save
#: has a spare room for this, and only if target save doesn't already the same asset).
HOLDS_IT = "it holds this one already"
#: Why a saved location does not go into a save's other game (the game's data).
OTHER_GAME_LOCATION = "a saved location goes into the same game it is in"
ROOM_WORDS = {"multitool": "multi-tool slot", "ship": "ship slot",
              "pilot": "squadron pilot slot", "companion": "companion slot"}
#: What a copy puts in the place of that save's own (its identity is its slot, not the thing):
#: never held there already; the copy asks first.
REPLACES = ("exocraft", "freighter")


def _locations(app, snap) -> list:
    """The read's saved locations of the saves that load, picked out once per read (each of
    several chosen went through every row of every save)."""
    held = getattr(app, "_locations_of", None)
    if held is not None and held[0] is snap:
        return held[1]
    found = [c for c in snap.index.copies if not c.load and c.asset.kind == "location"]
    app._locations_of = (snap, found)
    return found


def _target_why(app, copy) -> Callable[[object, str], str]:
    """Why the save at a place, in a game, cannot take ``copy`` ("" when it can): it holds the
    same one there already, or it has no room for one more of its kind (as cached of each
    save: saveindex.room_of)."""
    snap = app.snapshot
    holds = {(c.place, c.asset.context) for c in snap.index.everywhere(copy)} \
        if snap is not None else set()
    facts = {s.place: s.facts for s in snap.live.saves} if snap is not None else {}
    kind = "ship" if copy.asset.kind == "corvette" else copy.asset.kind
    wanted = tuple((copy.asset.facts or {}).get("system") or ()) if kind == "system" else ()
    if kind == "location" and snap is not None:     # the game's own rule (U30)
        holds |= {(c.place, c.asset.context) for c in _locations(app, snap)
                  if copies.same_destination(copy.asset, c.asset)}

    def why(place, game: str) -> str:
        if kind == "system":            # its player was there (U30): the list says no galaxy
            systems = getattr(facts.get(place), "systems", None) or {}
            seen = (systems.get("visited") or {}).get(game) or ()
            return HOLDS_IT if any(visited.decode(e)[0] == wanted for e in seen) else ""
        if kind == "location" and game != copy.asset.context:
            return OTHER_GAME_LOCATION
        if (place, game) in holds and kind not in REPLACES:
            return HOLDS_IT
        room = (getattr(facts.get(place), "room", None) or {}).get(game) or {}
        if kind in ROOM_WORDS and room.get(kind) is False:
            return f"it has no free {ROOM_WORDS[kind]}"
        if kind == "frigate":
            return fleet_why(facts)(place, game)
        return ""
    return why


#: Why a frigate does not go into a game: the game lets a frigate join only a freighter's fleet.
NO_FREIGHTER = "it has no freighter for a frigate to join"


def fleet_why(facts: dict) -> Callable[[object, str], str]:
    """Why a game of the save at a place takes no frigate ("" when it does, or the save's read
    does not say: saveindex.room_of): no freighter, or a full fleet. ``facts``: each live
    save's, by place."""
    def why(place, game: str) -> str:
        room = (getattr(facts.get(place), "room", None) or {}).get(game) or {}
        if room.get("freighter") is False:
            return NO_FREIGHTER
        if room.get("frigate") is False:
            return f"its fleet is full ({copies.FLEET_LIMIT} frigates)"
        return ""
    return why


def live_facts(app) -> dict:
    """Each live save's read facts (saveindex.Facts), by place."""
    snap = app.snapshot
    return {s.place: s.facts for s in snap.live.saves} if snap is not None else {}


def save_choices(app, *, leave_out=(), this=None, rows=None, source: bool = False,
                 games: bool = False, blocked=None) -> list:
    """The saves an "into which save?" list offers (``source``: an "of which save?" one), by
    one rule for every page (to "Yes, and also clearly mark if a
    save is unsuitable due to version"): every save but those in ``leave_out`` (the one the
    thing is in), ``this`` said as "(this save)", each with why it cannot be picked ("" when
    it can): another platform, unreadable, or of a game version Savecraft does not change.
    (row, label, why), in the Saves page's order or ``rows``'s (loader SaveRows).
    ``games``: a save's expedition is offered as a save of its own, and a game it has not
    is not offered (a save with only an expedition: its expedition alone):
    (row, label, why, game), game "base" or "expedition"; ``leave_out`` then also takes
    (place, game) pairs, leaving out that game only. ``blocked(place, game)``: why else it
    cannot take what goes there ("" when it can)."""
    snap = app.snapshot
    if snap is None:
        return []
    newest = writer.newest_set(app.settings.game_data_dir())
    out = []
    for r in (rows if rows is not None else snap.saves):
        if r.place in leave_out:
            continue
        why = _row_why(r, newest, source)
        # a game the save has not is not listed: of a save with only an expedition (a new
        # game started on one), its expedition alone
        has = snap.games_of(r.place) if games else set()
        both = "expedition" in has
        for game in (("base", "expedition") if "base" in has else ("expedition",)) if both \
                else ("base",):
            if games and (r.place, game) in leave_out:
                continue
            # with its game release
            label = snap.picker_label(r.place, r.name, r.base_version, game if both else "")
            if this is not None and r.place == this:
                label += "  (this save)"
            said = why or (blocked(r.place, game) if blocked is not None else "")
            out.append((r, label, said, game) if games else (r, label, said))
    return out


def _row_why(r, newest, source: bool = False) -> str:
    """Why the save of Saves-page row ``r`` cannot take a change ("" when it can)."""
    if not source and not writer.changed_place(r.place):
        return writer.XGS_ONLY if writer.saveindex.xgs_only(r.place) else NOT_CHANGED
    if not r.readable:
        return "it cannot be read"
    return writer.version_words(r.base_version, newest)


def target_why(app, place: Place) -> str:
    """Why the save at ``place`` cannot take a change, as the list to pick a save from greys
    it ("" when it can: Import on a page greyed less than the list)."""
    snap = getattr(app, "snapshot", None)
    row = next((r for r in snap.saves if r.place == place), None) if snap is not None else None
    if row is None:
        return ""
    return _row_why(row, writer.newest_set(app.settings.game_data_dir()))


def ask_save(app, question: str, *, title: str, leave_out=(), this=None, rows=None,
             source: bool = False, games: bool = False, blocked=None, ok: str = ""):
    """Ask ``question`` over the saves :func:`save_choices` lists: the place of the one picked,
    or None (cancelled). ``games``: (place, game) of the one picked, a save's expedition
    offered as a save of its own. ``title``: the window's bold title line."""
    choices = save_choices(app, leave_out=leave_out, this=this, rows=rows, source=source,
                           games=games, blocked=blocked)
    picked = choose(app, app, question, [c[1] for c in choices],
                    why=[c[2] for c in choices], sortable=True, title=title, ok=ok)
    if picked is None:
        return None
    return (choices[picked][0].place, choices[picked][3]) if games else \
        choices[picked][0].place



def _source_whys(app, sources) -> list[str]:
    """Why each live save of ``sources`` cannot be read from for a change ("" when it can):
    it is only read, on any platform, but of a game version Savecraft changes (as
    writer.source_readiness)."""
    newest = writer.newest_set(app.settings.game_data_dir())
    return [writer.version_words(s.member.info.base_version if s.member.valid and s.member.info
                                 else None, newest) for s in sources]

def _sorted_by_name(app) -> bool:
    """Whether save lists are sorted by name, as the user last chose (the settings)."""
    return getattr(getattr(app, "settings", None), "saves_by_name", "") == "1"


def _keep_sorted_by_name(app, on: bool) -> None:
    """Keep the choice for the next save list, and the next start."""
    settings = getattr(app, "settings", None)
    keep = getattr(app, "keep_settings", None)
    if settings is not None and keep is not None:
        keep(dataclasses.replace(settings, saves_by_name="1" if on else ""))


def pick_words(question: str) -> str:
    """A list's button when its call gives no words: the question's verb, "here" for a place
    ("Copy it into which save?": "Copy here"), else "this one"."""
    last = str(question or "").strip().splitlines()[-1:] or [""]
    words = last[0].split()
    verb = words[0].strip(",.?").capitalize() if words else ""
    if not verb or verb.lower() in ("which", "what", "how", "where", "a", "the"):
        return "Choose this one"
    into = any(w in ("into", "to", "in") for w in words)
    return f"{verb} here" if into else f"{verb} this one"


def choose(parent, app, question: str, names: list[str],
           why: list[str] | None = None, *, title: str, sortable: bool = False,
           fixed: int = 0, extra: str = "", ok: str = "", cancel: str = "Cancel") -> int | None:
    """A small window listing ``names``; the index of the one picked, or None. ``why``: for
    each, why it cannot be picked ("" when it can): such an entry is greyed with its reason,
    and OK on it says the reason and keeps the window open. ``sortable`` (a list of saves):
    **Sort by name** orders it by name, the first ``fixed`` entries staying first, and the
    next list is sorted as this one was ("The dialog to select target
    save file should have the ability to sort by name"). ``extra``: a button's words beside OK,
    which answers ``len(names)`` (I want 'another system' to be a button!).
    The list is as wide as its longest line, up to a limit (G60).
    ``title``: the bold title line at its top."""
    ok_words = ok                       # its button's words; ok() is what it does
    win = tk.Toplevel(parent)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(parent.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, title)
    ttk.Label(frm, text=question).pack(anchor="w")
    why = list(why or [""] * len(names))
    by_name = tk.BooleanVar(win, value=sortable and _sorted_by_name(app))
    order: list[int] = list(range(len(names)))      # the list's rows, as indexes of names
    longest = max((len(n) + (len(w) + 4 if w else 0) for n, w in zip(names, why)), default=0)
    box = tk.Listbox(frm, height=min(14, max(1, len(names))), width=min(110, max(48, longest + 2)),
                     exportselection=False)

    def fill(keep: int | None = None) -> None:
        """The rows in ``order``, ``keep`` (an index of names) selected again, else the first
        that can be picked."""
        order[:] = list(range(len(names)))
        if by_name.get():
            order[fixed:] = sorted(order[fixed:], key=lambda i: names[i].casefold())
        box.delete(0, "end")
        for i in order:
            box.insert("end", f"{names[i]}  ({why[i]})" if why[i] else names[i])
            if why[i]:
                box.itemconfigure("end", foreground=app.p["muted"],
                                  selectforeground=app.p["muted"])
        if names:
            row = order.index(keep) if keep is not None else next(
                (r for r, i in enumerate(order) if not why[i]), 0)
            box.selection_set(row)
            box.see(row)

    if sortable:
        def resort() -> None:
            sel = box.curselection()
            fill(order[sel[0]] if sel else None)
            picked_now()
            _keep_sorted_by_name(app, by_name.get())
        ttk.Checkbutton(frm, text="Sort by name", variable=by_name,
                        command=resort).pack(anchor="w", pady=(6, 0))
    box.pack(fill="both", expand=True, pady=8)
    note = ttk.Label(frm, style="Danger.TLabel")
    note.pack(anchor="w")
    fill()
    picked: list[int] = []

    def ok() -> None:
        sel = box.curselection()
        if sel and why[order[sel[0]]]:      # greyed: say why, and stay
            note.configure(text=f"That one cannot be picked: {why[order[sel[0]]]}.")
            return
        if sel:
            picked.append(order[sel[0]])
        win.destroy()

    box.bind("<Double-1>", lambda e: ok())
    # its words say what it does (Yes, rename them to say the action)
    ok_btn = ttk.Button(frm, text=ok_words or pick_words(question), style="Accent.TButton",
                        command=ok)
    ok_btn.pack(side="right")
    ttk.Button(frm, text=cancel, command=win.destroy).pack(side="right", padx=6)
    if extra:
        def other() -> None:
            picked.append(len(names))
            win.destroy()
        ttk.Button(frm, text=extra, command=other).pack(side="left")

    def picked_now(_e=None) -> None:
        """OK greyed while one that cannot be picked is selected, and why under the list
        ("the OK button is still active. Let's make it inactive")."""
        sel = box.curselection()
        no = why[order[sel[0]]] if sel else ""
        ok_btn.state(["disabled"] if no or not sel else ["!disabled"])
        note.configure(text=f"That one cannot be picked: {no}." if no else "")
    box.bind("<<ListboxSelect>>", picked_now, add="+")
    box.on_pick = picked_now            # as a selection calls it (a hidden window gets no event)
    picked_now()
    closes_on_escape(win)           # as Cancel, before a click in it
    win.nametowidget(".").after_idle(       # the arrows move in it (on the main window)
        lambda: box.winfo_exists() and box.focus_force())
    centre_over(win, parent)
    win.grab_set()
    parent.wait_window(win)
    return picked[0] if picked else None


#: What :func:`choose_many` says when ``allowed`` refuses the rows picked (Copy outfit's).
NOT_TOGETHER = "That cannot be done together: pick one, or Wear it now and one outfit slot."


def choose_many(parent, app, question: str, names: list[str],
                allowed: Callable[[list[int]], bool], *, title: str, ok: str = "",
                cancel: str = "Cancel", why: list[str] | None = None,
                refused: str = NOT_TOGETHER, note: str = "") -> list[int] | None:
    """As :func:`choose`, where Ctrl+click (and Shift+click) picks more than one: the indexes
    picked, when ``allowed`` takes them (else the window says ``refused`` and stays), or None
    (Cancel, Esc). ``why``: for each, why it cannot be picked ("" when it can): such an entry
    is greyed with its reason, and OK with it picked says the reason and stays. ``note``:
    muted words under the question."""
    ok_words = ok                       # its button's words; ok() is what it does
    win = tk.Toplevel(parent)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(parent.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, title)
    ttk.Label(frm, text=key_words(win, question)).pack(anchor="w")
    if note:
        ttk.Label(frm, text=key_words(win, note), style="Muted.TLabel",
                  wraplength=px(frm, 520), justify="left").pack(anchor="w", pady=(2, 0))
    why = list(why or [""] * len(names))
    longest = max((len(n) + (len(w) + 4 if w else 0) for n, w in zip(names, why)), default=0)
    box = tk.Listbox(frm, height=min(14, max(1, len(names))),
                     width=min(110, max(48, longest + 2)), exportselection=False,
                     selectmode="extended")
    command_click_toggles(box)
    for name, no in zip(names, why):
        box.insert("end", f"{name}  ({no})" if no else name)
        if no:
            box.itemconfigure("end", foreground=app.p["muted"], selectforeground=app.p["muted"])
    box.pack(fill="both", expand=True, pady=8)
    first = next((n for n, no in enumerate(why) if not no), None)
    if first is not None:
        box.selection_set(first)
        box.see(first)
    said = ttk.Label(frm, style="Danger.TLabel")
    said.pack(anchor="w")
    picked: list[list[int]] = []

    def ok() -> None:
        sel = sorted(int(i) for i in box.curselection())
        no = next((why[i] for i in sel if why[i]), "")
        if no:
            said.configure(text=f"That one cannot be picked: {no}.")
            return
        if not allowed(sel):
            said.configure(text=refused)
            return
        picked.append(sel)
        win.destroy()

    box.bind("<Double-1>", lambda e: ok())
    ok_btn = ttk.Button(frm, text=ok_words or pick_words(question), style="Accent.TButton",
                        command=ok)
    ok_btn.pack(side="right")
    ttk.Button(frm, text=cancel, command=win.destroy).pack(side="right", padx=6)

    def picked_now(_e=None) -> None:
        """OK greyed while nothing is picked, or what is picked cannot go (GGF 2026-12-29:
        greyed when it cannot do anything), and why under the list."""
        sel = sorted(int(i) for i in box.curselection())
        no = next((why[i] for i in sel if why[i]), "")
        text = f"That one cannot be picked: {no}." if no else (
            refused if sel and not allowed(sel) else "")
        ok_btn.state(["disabled"] if not sel or text else ["!disabled"])
        said.configure(text=text)
    box.bind("<<ListboxSelect>>", picked_now, add="+")
    box.on_pick = picked_now            # as a selection calls it (a hidden window gets no event)
    picked_now()
    closes_on_escape(win)
    win.nametowidget(".").after_idle(lambda: box.winfo_exists() and box.focus_force())
    centre_over(win, parent)
    win.grab_set()
    parent.wait_window(win)
    return picked[0] if picked else None


def add_egg_item(app, copy) -> held.Change | None:
    """Give an egg record with no item its missing item ("a right click on
    this should be able to add the missing item"; eggcheck.add_item)."""
    from .. import eggcheck
    if _shown_old(app) or not _ready(app, [copy.place], title="Add its missing egg item") \
            or not isinstance(copy.asset.index, int):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    return run_edit(app, copy.place, lambda root: eggcheck.add_item(
        root, copy.asset.context, copy.asset.index + 1, data), marks=(copy.asset.where,))


def remove_egg_item(app, copy, n: int, holder) -> held.Change | None:
    """Remove one item of the egg ``n`` (a duplicate's extra one, or one whose record is
    empty): the one ``holder`` (eggcheck.Holder) names, as the Inventories page's Remove does
    (its record stays while another item names it)."""
    from .. import eggcheck
    if _shown_old(app) or not _ready(app, [copy.place], title="Remove the egg item"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    return run_edit(app, copy.place, lambda root: eggcheck.remove_item(
        root, copy.asset.context, n, holder, data))


def fix_problem(app, place: Place, problem) -> held.Change | None:
    """Fix it on the Problems page: the fix of ``problem``
    (problems.Problem) in the save at ``place``, built from the save as it is held now (the
    save may have changed since it was checked: then it says why), held as any change."""
    from .. import problems
    if _shown_old(app) or not _ready(app, [place], title="Fix it"):
        return None
    data = app.snapshot.data if app.snapshot is not None else None
    return run_edit(app, place, lambda root: problems.fix_edit(root, problem, data))


#: How many vault versions a rebuild looks through, newest first, before it gives up.
REBUILD_LOOKS = 200


def rebuild_egg_record(app, copy, n: int) -> held.Change | None:
    """Rebuild the empty record ``Eggs[n-1]`` an egg item names from the newest vault version
    of its playthrough that still held it, after asking ("Offer both": Remove
    or Rebuild from the vault). Hatching it then gives that egg's companion again."""
    import datetime

    from .. import eggcheck, history
    if _shown_old(app) or not _ready(app, [copy.place], title="Rebuild its egg record"):
        return None
    pid = copy.playthrough
    vault_root = getattr(app, "vault_root", None)

    def find():
        for v in history.versions(pid, vault_root=vault_root)[:REBUILD_LOOKS] if pid else []:
            try:
                root = history.read_root(v, vault_root=vault_root)
            except (OSError, ValueError, api.StoreError, api.SaveDecodeError):
                continue
            got = eggcheck.record_in([root], copy.asset.context, n)
            if got is not None:
                return v, got[1]
        return None
    try:
        found = busy(app, "Looking through the vault...", find)
    except (OSError, ValueError, api.StoreError) as exc:
        messagebox.showinfo("Rebuild its egg record",
                            f"The vault cannot be read now: {why(exc)}", parent=app)
        return None
    if found is None:
        messagebox.showinfo("Rebuild its egg record",
                            "No version in the vault holds this egg item's record, so it "
                                   "cannot be rebuilt. Removing the item puts the save right.",
                            parent=app)
        return None
    version, record = found
    name = api.get(record, "CustomName")
    label = f"the egg '{name}'" if isinstance(name, str) and name else "an egg"
    when = datetime.datetime.fromtimestamp(version.saved_at).strftime("%Y-%m-%d %H:%M") \
        if version.saved_at else "an earlier version"
    if not messagebox.askyesno("Rebuild its egg record",
                               f"The vault's version of {when} holds this item's egg "
                                      f"record: {label}. Rebuild it? The item then names that "
                                      f"egg again, and hatching it gives its companion (a second "
                                      f"one, if it hatched before).", parent=app,
                               yes="Rebuild it", no="Cancel"):
        return None
    return run_edit(app, copy.place, lambda root: eggcheck.rebuild_record(
        root, copy.asset.context, n, record))


def set_traits(app, copy) -> held.Change | None:
    """Set a companion's helpfulness, aggression and independence (each from -1 to 1), and its
    size (asked first when outside what the game makes for its species)."""
    # why, before the window
    if _shown_old(app) or not _ready(app, [copy.place], title="Traits"):
        return None
    snap = getattr(app, "snapshot", None)
    data = snap.data if snap is not None else None
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, copy.place))
        now = edits.traits(root, copy.asset)
        size = edits.pet_size(root, copy.asset)
        normal = edits.normal_size(data, edits.creature_of(root, copy.asset))
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Traits", f"Its traits cannot be read now: {why(exc)}", parent=app)
        return None
    if size is not None:
        now = {**now, edits.SIZE: size}
    wanted = traits_dialog(app, now, normal=normal)
    if not wanted:
        return None
    return run_edit(app, copy.place, lambda r: _named(app, copy, edits.set_traits(
        r, copy.asset, wanted, data=data)), marks=(copy.asset.where,), title="Traits")


def size_words(size: float, normal: tuple[float, float] | None) -> str:
    """A companion's size as the game's panel shows it (the game's data: Scale m tall, Scale x 40
    kg), and what the game makes for its species."""
    words = f"{size:.1f} m, {size * 40:.1f} kg"
    if normal is not None:
        words += f"; the game makes {normal[0]:g} to {normal[1]:g} for this species"
    return words


def traits_dialog(app, now: dict[str, float], normal: tuple[float, float] | None = None
                  ) -> dict[str, float] | None:
    """A small window with a companion's traits, and its size when ``now`` has one
    (edits.SIZE); the ones changed, or None (Cancel, Esc)."""
    from .scrolling import fit_body, window_body
    win = tk.Toplevel(app)
    win.title(messagebox.window_title("Traits"))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm, foot = window_body(win, app)   # it scrolls on a screen too low for it
    messagebox.window_heading(win, app, "Traits", win.view)
    ttk.Label(frm, text="Each trait from -1 to 1.", style="Muted.TLabel").grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
    values = {}
    row = 0
    for name, value in now.items():
        row += 1
        ttk.Label(frm, text=name).grid(row=row, column=0, sticky="w", pady=3)
        var = tk.StringVar(value=f"{value:g}")
        ttk.Entry(frm, textvariable=var, width=10).grid(row=row, column=1, padx=8, pady=3)
        values[name] = var
        if name == edits.SIZE:
            row += 1
            hint = ttk.Label(frm, text=size_words(value, normal), style="Muted.TLabel")
            hint.grid(row=row, column=0, columnspan=2, sticky="w")

            def follow(*_a, var=var, hint=hint) -> None:
                try:
                    hint.configure(text=size_words(float(var.get()), normal))
                except ValueError:
                    pass
            var.trace_add("write", follow)
    picked: dict = {}

    def apply() -> None:
        wanted = {}
        for name, var in values.items():
            text = var.get().strip()
            if text == f"{now[name]:g}":
                continue
            try:
                number = float(text)
            except ValueError:
                number = None
            low, high = edits.SIZE_RANGE if name == edits.SIZE else (-1.0, 1.0)
            if number is None or not low <= number <= high:
                messagebox.showinfo("Traits", f"{name} goes from {low:g} to {high:g}.", parent=win)
                return
            wanted[name] = number
        picked["wanted"] = wanted
        win.destroy()

    ttk.Button(foot, text="Change", style="Accent.TButton", command=apply).pack(side="right")
    ttk.Button(foot, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    closes_on_escape(win)           # as Cancel, before a click in it
    fit_body(win)
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    return picked.get("wanted") or None


def copy_settlement_to(app, place: Place) -> held.Change | None:
    """Copy a settlement the save at ``place`` has claimed into another Steam save's main game,
    with its history, local data and teleporter, made the target player's (the game's data).
    That save is only read."""
    return _copy_from(app, place, songs=False)


def copy_from_save(app, place: Place) -> held.Change | None:
    """Copy a settlement the save at ``place`` has claimed, or one of its ByteBeat songs, into
    another Steam save (the Saves page's one button for both)."""
    return _copy_from(app, place, songs=True)


def copy_this_settlement(app, copy) -> held.Change | None:
    """Copy the settlement of the Assets page's row ``copy`` (its seed) into another Steam
    save, as Copy a settlement or song... does (settlements on Assets)."""
    return _copy_from(app, copy.place, songs=False,
                      seed=(copy.asset.facts or {}).get("seed") if isinstance(copy.asset.facts, dict)
                      else None)


def _copy_from(app, place: Place, *, songs: bool, seed: str | None = None) -> held.Change | None:
    if _shown_old(app):
        return None
    snap = app.snapshot
    targets = [s for s in snap.live.saves if s.place != place
               and writer.changed_place(s.place)]
    if not targets:                     # why, before any question
        messagebox.showinfo("Copy a settlement or song",
                            "There is no other save to copy it into.", parent=app)
        return None
    try:
        member = _member_now(app, place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Copy a settlement or song", reason, parent=app)
            return None
        store = app.held
        source = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        found: list = list(settlements_.claimed(source))
        if songs:
            found += songs_.songs(source)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Copy a settlement or song",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    if seed is not None:                # one settlement, picked on the Assets page already
        found = [s for s in found if isinstance(s, settlements_.Settlement)
                 and f"0x{s.seed:X}" == seed]
        if not found:
            messagebox.showinfo("Copy a settlement or song",
                                "That save has not claimed this settlement any more.",
                                parent=app)
            return None
    if not found:
        messagebox.showinfo("Copy a settlement or song", "That save has claimed no settlement" + (
            " and has no song." if songs else "."), parent=app)
        return None
    if seed is not None:
        picked = 0
    elif songs:
        # one without a name by where it is, never as ''
        names = [(f"Settlement '{s.name}'" if s.name else f"Settlement {n}")
                 if isinstance(s, settlements_.Settlement) else
                 (f"Song '{s.name}'" if s.name else f"Song in slot {s.index + 1}")
                 for n, s in enumerate(found, 1)]
        picked = choose(app, app, "Copy what?", names, title="Copy a settlement or song",
                        ok="Copy this")
    else:
        picked = choose(app, app, "Copy which settlement?",
                        [s.name or f"Settlement {n}" for n, s in enumerate(found, 1)],
                        title="Copy a settlement or song", ok="Copy this one")
    if picked is None:
        return None
    to = ask_save(app, "Copy it into which save?", leave_out={place},
                  title="Copy a settlement or song", ok="Copy here")
    if to is None or not _ready(app, [to], title="Copy a settlement or song"):
        return None
    chosen = found[picked]
    if isinstance(chosen, settlements_.Settlement):
        build = lambda target: settlements_.copy_settlement(source, chosen, target)  # noqa: E731
    else:
        build = lambda target: songs_.copy_song(source, chosen, target)  # noqa: E731
    return run_edit(app, to, build, reads=(place,))


def set_class(app, copy) -> held.Change | None:
    """Give a ship or a multi-tool another class, as the game's upgrade does: its stats rolled
    again from its seed, supercharged slots added up to the new class's count. A lower class
    keeps every supercharged slot; more than the game gives it is asked about first
    (upgrades.set_class's question)."""
    # why, before the question
    if _shown_old(app) or not _ready(app, [copy.place], title="Set class"):
        return None
    cls = _class_asked(app, [copy], "Which class? Its stats are rolled again for it, as the "
                                    "game does when it upgrades one.")
    return _set_class(app, copy, cls) if cls is not None else None


def _class_asked(app, chosen: list, question: str) -> str | None:
    """The class picked for ``chosen`` ("(now)" beside the one they all have), or None."""
    now = {c.asset.cls or "" for c in chosen}
    names = [f"{c} class" + ("  (now)" if {c} == now else "") for c in upgrades.CLASSES]
    picked = choose(app, app, question, names, title="Set class", ok="Set this class")
    return upgrades.CLASSES[picked] if picked is not None else None


def _set_class(app, copy, cls: str, asked: bool = False) -> held.Change | None:
    """Hold ``copy``'s class set to ``cls``: one asset's, and each of several's. ``asked``:
    its question was asked already, once for all of several (:func:`_class_checked`)."""
    data = app.snapshot.data if app.snapshot else None

    def build(root):
        edit = upgrades.set_class(root, copy.asset, cls, data)
        return _named(app, copy, dataclasses.replace(edit, ask="") if asked else edit)
    return run_edit(app, copy.place, build, marks=(copy.asset.where,), title="Set class")


def _places_ready(app, chosen: list, title: str = "") -> bool:
    """Whether every save ``chosen`` are in may be changed now, said once for all (one
    platform, each save ready, its older game version asked about once), in a box
    titled ``title``."""
    places = list(dict.fromkeys(c.place for c in chosen))
    return one_platform(app, places) and _ready(app, places, title)


@batched
def set_class_many(app, chosen: list) -> int:
    """Give every ship and multi-tool of ``chosen`` the class picked once for all,
    each its own held change, as Set class... gives one
    (:func:`_set_class`); how many were held. What refuses all of them (no game data) is said
    before the question; what refuses some is said once, naming them, and none is changed
    (not a message for each)."""
    # why, before the question
    if _shown_old(app) or not _places_ready(app, chosen, "Set class"):
        return 0
    data = app.snapshot.data if app.snapshot else None
    common = next((c for c in chosen if upgrades.class_why(data, c.asset.kind)), None)
    if common is not None:
        messagebox.showinfo("Set class", f"No class was set: {called(app, common)}: "
                                         f"{upgrades.class_why(data, common.asset.kind)}.",
                            parent=app)
        return 0
    n = len(chosen)
    cls = _class_asked(app, chosen, f"Which class for the {n} selected? Their stats are rolled "
                                    f"again for it, as the game does when it upgrades one.")
    if cls is None:
        return 0
    checked = _class_checked(app, chosen, cls, data)
    if checked is None:
        return 0
    held_ = sum(1 for copy in chosen if _set_class(app, copy, cls, checked) is not None)
    app.set_status(f"{held_} of the {n} selected set to class {cls} (waiting: Apply All Changes "
                   f"writes them).")
    return held_


def _class_checked(app, chosen: list, cls: str, data) -> bool | None:
    """The class ``cls`` tried on each of ``chosen``, on each save as held now, in one pass.
    None when it stops: it cannot be given to one of them (upgrades.set_class, its own
    refusals: said in one message naming every one it refuses, grouped by why), or the user
    cancels the one question for all of them that keep more supercharged slots than the game
    gives the class. True when it goes on with that question asked (or none needed); False
    when a save cannot be read now (each then says what it finds, and asks its own)."""
    store = app.held

    def work() -> tuple[list, list]:
        roots, refused, kept = {}, [], []
        for i, c in enumerate(chosen):
            if c.place not in roots:
                roots[c.place] = writer.root_seen(store, c.place)
            try:
                upgrades.set_class(roots[c.place], c.asset, cls, data)
            except edits.EditError as exc:
                refused.append((i, str(exc)))
                continue
            counts = upgrades.kept_charges(roots[c.place], c.asset, cls, data)
            if counts:
                kept.append((i, counts))
        return refused, kept
    try:
        refused, kept = busy(app, "Checking the classes...", work)
    except (OSError, ValueError, api.SaveDecodeError):
        return False
    if refused:
        by_why: dict[str, list] = {}
        for i, said in refused:
            by_why.setdefault(said.rstrip("."), []).append(called(app, chosen[i]))
        lines = "\n".join(f"- {_listed(names)}: {said}." for said, names in by_why.items())
        messagebox.showinfo("Set class", f"No class was set: it cannot be given to "
                                         f"{len(refused)} of the {len(chosen)} selected."
                                         f"\n\n{lines}", parent=app)
        return None
    if not kept:
        return True
    by_count: dict[tuple, list] = {}
    for i, (given, has) in kept:
        by_count.setdefault((chosen[i].asset.kind, given, has), []).append(called(app, chosen[i]))
    lines = "\n".join(f"- {_listed(names)}: "
                      f"{upgrades.kept_words(kind, cls, given, has, each=len(names) > 1)}"
                      for (kind, given, has), names in by_count.items())
    k = len(kept)
    ask = (f"In class {cls}, {k} of the {len(chosen)} selected keep{'s' if k == 1 else ''} more "
           f"supercharged slots than the game gives:\n\n{lines}\n\n{upgrades.KEPT_ASK}")
    ok = messagebox.askyesno("Set class", ask, parent=app,
                             yes=messagebox.action_words("Set class"), no="Cancel")
    return True if ok else None


def supercharge_all(app, copy, revert: bool = False) -> held.Change | None:
    """Every open slot of the technology inventory of the ship, multi-tool, freighter or
    exocraft ``copy`` supercharged in one change (past the game's own count it asks, once);
    ``revert``: its supercharged slots put back to the game's own layout instead."""
    from .. import inventory_edits as ie
    if _shown_old(app):
        return None
    data = app.snapshot.data if app.snapshot else None

    def build(root):
        inv = ie.asset_tech_inventory(root, copy.asset, data)
        if inv is None:
            raise edits.EditError("It has no technology inventory.")
        make = ie.revert_supercharged if revert else ie.supercharge_all
        return _named(app, copy, make(root, tuple(inv.where), data))
    title = "Revert supercharged" if revert else "Supercharge all slots"
    return run_edit(app, copy.place, build, marks=(copy.asset.where,), title=title)


def make_translucent(app, copy) -> held.Change | None:
    """Make the Voltaic Staff ``copy`` see-through ("build it
    for the beta"): multitools.make_translucent, its question saying it is untested in game.
    Held as every change, so Undo takes it back."""
    if _shown_old(app):
        return None
    return run_edit(app, copy.place, lambda root: _named(
        app, copy, multitools.make_translucent(root, copy.asset)), marks=(copy.asset.where,),
        title="Make translucent")


#: What holds an egg's item in its inventories and so cannot leave its save while it does.
_EGG_HOLDERS = {"ship": "ship", "corvette": "corvette", "multitool": "multi-tool",
                "exocraft": "exocraft"}
#: Whose inventories an asset's are, where that is another kind (a corvette's are a ship's).
_INVENTORY_OWNER = {"corvette": "ship"}


def egg_question(egg: str, homes: list[str]) -> str:
    """The question before an egg leaves a ship: the places with room, by name ("Move the egg
    to the exosuit first?": it said "or the freighter" when only the
    exosuit had room, and then asked nothing)."""
    places = " or ".join(f"the {h.lower()}" for h in homes)
    return f"Move the {egg} to {places} first?"


def _egg_holders(app, snap) -> set:
    """(place, part, owner, index) of every inventory the read shows holding an egg's item,
    found once per read, not by going through every stack of every save for each asset."""
    held = getattr(app, "_egg_holders_of", None)
    if held is not None and held[0] is snap:
        return held[1]
    found = {(s.place, s.context, s.owner, s.index) for s in snap.found.stacks
             if copies.egg_number(s.item) is not None}
    app._egg_holders_of = (snap, found)
    return found


@batched
def _egg_first(app, copy) -> bool:
    """A ship, a multi-tool or an exocraft holding an egg's item cannot leave its save: the
    item names an egg there (S25). Offer to move the egg to the exosuit or the freighter of
    its save first, as held changes. True when the change asked for may go on; when the
    offer cannot help, the change's own refusal says why."""
    snap = app.snapshot
    a = copy.asset
    if app.read_only or snap is None or a.kind not in _EGG_HOLDERS or (
            copy.place, a.context, _INVENTORY_OWNER.get(a.kind, a.kind), a.index) \
            not in _egg_holders(app, snap):
        return True                     # none shown: no save is read for nothing
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, copy.place))
        eggs = copies.eggs_held(root, a)
        homes = [h for h in copies.egg_homes(root, a.context, room=max(1, len(eggs)))
                 if h.owner != "storage"]
    except (OSError, ValueError, api.SaveDecodeError):  # an EditError too: the change says it
        return True
    if not eggs:
        return True
    what, many = _EGG_HOLDERS[a.kind], len(eggs) > 1
    holds = (f"the items of {len(eggs)} eggs, which name their eggs" if many
             else "an egg's item, which names its egg")
    named = f" '{a.name}'" if a.name else ""          # several at once: which one
    said = f"This {what}{named} holds {holds} in this save, so the {what} cannot leave the save."
    if not _changeable(app, [copy.place]):
        # never offer what cannot be made: an Xbox save, one of another version
        reason = _skipped(app, [copy.place], []).split(": ", 1)[-1]
        messagebox.showinfo("It holds an egg",
                            f"{said} Its egg cannot be moved out first: {reason}",
                            parent=app)
        return False
    if not homes:
        messagebox.showinfo("It holds an egg",
                            f"{said} Neither the exosuit nor the freighter has a free slot "
                                   f"to move {'them' if many else 'it'} to: make room there "
                                   f"first.", parent=app)
        return False
    egg = "eggs" if many else "egg"
    names = [present.inventory_label(h.owner, h.field) for h in homes]
    if not messagebox.askyesno("It holds an egg",
                               f"{said}\n\n{egg_question(egg, names)}", parent=app,
                               yes=f"Move the {egg} first", no="Cancel"):
        return False
    picked = 0
    if len(homes) > 1:
        picked = choose(app, app, f"Move the {egg} into which?",
                        [present.inventory_label(h.owner, h.field) for h in homes],
                        title="It holds an egg", ok="Move it here")
        if picked is None:
            return False
    where = tuple(homes[picked].where)
    for _ in eggs:                      # one item per change: each takes the next free slot
        if run_edit(app, copy.place, lambda root: copies.egg_out(root, a, where)) is None:
            return False
    return True


#: How a copy or a move names an asset its save keeps no name for (copies' wording).
_UNNAMED = {**copies.A, "exocraft": "an exocraft", "frigate": "a frigate", "egg": "an egg",
            "freighter": "the freighter"}


def _named(app, copy, made):
    """``made`` (an edit, or a move's two) worded with the name the game makes up for
    ``copy`` when its save keeps none, as Savecraft shows it: "copy 'Gleaming Spire DX4' in
    from another save", not "copy a ship ...". As it was when no name is
    made up for it."""
    if copy.asset.name:
        return made
    a = copy.asset
    word = {"multitool": "multi-tool"}.get(a.kind, a.kind)
    # every way an edit names one it has no name for ("set the traits of
    # frigate the frigate" for 'Vexli KY1')
    generics = [g for g in (_UNNAMED.get(a.kind), f"the {word}", f"this {word}",
                            f"#{a.index + 1}" if getattr(a, "index", None) is not None
                            else None) if g]
    snap = getattr(app, "snapshot", None)
    shown = present.generated_name(copy, snap.data if snap is not None else None)
    if not shown:
        return made

    def one(edit):
        for generic in generics:
            if re.search(rf"(?<![\w'#]){re.escape(generic)}(?![\w'])", edit.what):
                what = re.sub(rf"(?<![\w'#]){re.escape(generic)}(?![\w'])",
                              lambda _m: f"'{shown}'", edit.what, count=1)
                return dataclasses.replace(edit, what=what)
        return edit
    return tuple(one(e) for e in made) if isinstance(made, tuple) else one(made)


def copy_to_game(app, copy, to: str) -> held.Change | None:
    """Copy an asset between its save's main game and its expedition (S26: "Copy
    makes sense to/from expedition. Move, not so much")."""
    if _shown_old(app):
        return None
    return _copy_to_game(app, copy, to)


def _copy_to_game(app, copy, to: str) -> held.Change | None:
    """Hold ``copy`` copied into its save's game ``to``: one asset's, and each of several's
    (the window's read is checked once for them all: each after the first is made
    from the save as held, where it is found again)."""
    return run_edit(app, copy.place, lambda root: _named(
        app, copy, copies.copy_between_games(root, copy.asset, to)), marks=(copy.asset.where,),
        reads=(copy.place,))


def back_into(app, place: Place, assets: list, *, parent=None) -> str | None:
    """The game what an older version held goes back into: "" each into its own, "base" all into
    the main game, None for Cancel. Asked for what was in the expedition only: the save may be
    on another expedition since, or on none (then there is only the main game)."""
    has = app.snapshot.games_of(place) if app.snapshot is not None else set()
    if "base" not in has or not any(a.context == "expedition" for a in assets):
        return ""
    one = len(assets) == 1
    it = "This was" if one else "Some of these were"
    if "expedition" not in has:
        return "base" if messagebox.askokcancel(
            "Get it back", f"{it} in the save's expedition, and the save has no expedition now. "
                           f"Put {'it' if one else 'them'} into the main game?",
            parent=parent or app, ok="Into the main game", cancel="Cancel") else None
    answer = messagebox.askyesnocancel(
        "Get it back", f"{it} in the save's expedition. Put {'it' if one else 'them'} into the "
                       f"main game, or into the expedition the save has now?",
        parent=parent or app, yes="Into the main game", no="Into the expedition",
        cancel="Cancel")
    return None if answer is None else "base" if answer else ""


def other_game(copy) -> str:
    """The game of ``copy``'s save it is not in: "expedition" for the main game's, else
    "base"."""
    return "expedition" if copy.asset.context == "base" else "base"


@batched
def copy_to_games(app, chosen: list) -> int:
    """Copy every one of ``chosen`` into its own save's other game,
    each its own held change, as Copy to the expedition (or the main game) copies one
    (:func:`copy_to_game`); refused in one message when a save has not the room for all of
    them there. How many were held."""
    if _shown_old(app) or not _places_ready(app, chosen, "Copy to the other game"):
        return 0
    if _no_room_each(app, [(c, c.place, other_game(c)) for c in chosen],
                     "Copy to the other game", "copied"):
        return 0
    held_ = sum(1 for copy in chosen
                if _copy_to_game(app, copy, other_game(copy)) is not None)
    app.set_status(f"{held_} of the {len(chosen)} selected copied to their other game (waiting: "
                   f"Apply All Changes writes them).")
    return held_


def move_to_game(app, copy, to: str) -> held.Change | None:
    """Move an asset between its save's main game and its expedition (S26)."""
    if _shown_old(app) or not _egg_first(app, copy):
        return None
    return run_edit(app, copy.place, lambda root: _named(
        app, copy, copies.move_between_games(root, copy.asset, to)), marks=(copy.asset.where,))


def move_to(app, copy) -> api.WriteResult | None:
    """Move a multi-tool, a ship or a squadron pilot into another live Steam save the user
    picks: it leaves its own save in the same write (both Steam saves of the newest game
    version)."""
    if _shown_old(app):
        return None
    snap = app.snapshot
    targets = [s for s in snap.live.saves if s.place != copy.place
               and s.place.platform == copy.place.platform]
    if not writer.changed_place(copy.place) or not targets:
        messagebox.showinfo("Move to another save",
                            "A move changes two saves of one platform; there is no "
                                   "other one here. Copy it instead.", parent=app)
        return None
    # not into its own save's other game: copy, not move
    picked = ask_save(app, "Move it into which save?", leave_out={copy.place}, games=True,
                      blocked=move_target_why(app, copy), title="Move to another save",
                      ok="Move here")
    if picked is None:
        return None
    to, game = picked
    # the target first: no egg is moved out for a move it then refuses
    if not _ready(app, [to], title="Move to another save"):
        return None
    return _move_into(app, copy, to, game)


def _move_into(app, copy, to: Place, game: str):
    """Move ``copy`` into the game ``game`` of the save ``to`` (asked about and ready): its egg
    first, then the move held. One asset's move, and each of several's."""
    if not _egg_first(app, copy):
        return None
    data = _parts_data(app, copy, to)
    return run_move(app, copy.place, to,
                    lambda source, target: _named(app, copy, copies.move_asset(
                        source, copy.asset, target, game, data=data)),
                    carries=copy.asset, game=game)


def park(app, copy, lead: str = "") -> held.Change | None:
    """Park ``copy`` in the vault's storage ("export this to a
    file in the vault, with full information"): its notes asked first, then it leaves its save
    as a held change that carries its file; the file is written when the change is applied.
    ``lead``: words said first (why storage is offered)."""
    # why, before notes are typed
    if _shown_old(app) or not _ready(app, [copy.place], title="Park in storage"):
        return None
    if copy.asset.kind == "base":       # its own words: what leaving its planet means
        prompt = park_base_words(called(app, copy), copy.asset.model, copy.asset.context)
    else:
        prompt = (f"{called(app, copy)} leaves its save and is kept in the vault's storage, "
                  f"with the save and game version it came from. Nothing is written until you "
                  f"apply the changes.\n\nNotes (optional):")
    notes = ask_notes(app, "Park in storage", lead + prompt)
    if notes is None:
        return None
    return _park(app, copy, notes)


#: The question before a base is parked ("the question before
#: parking says plainly what happens"; the game's data, read in the game's code, untested).
PARK_BASE = ("{name} leaves {leaves}: {what} go into the vault's storage. Fetch back puts "
             "it where it stood.{expedition}\n\nThe game's servers may still show the copy you "
             "last uploaded. This is not tested in the game yet. Nothing is written until you "
             "apply the changes.\n\nNotes (optional):")
#: Said of a base parked from an expedition: it goes back only into the game
#: it came from (_base_game_why), so once the expedition ends it waits for another one.
FROM_EXPEDITION = (" It is on an expedition, so it can come back only into a save on an "
                   "expedition.")


def park_base_words(name: str, model: object, context: str) -> str:
    """The question before the base ``name`` (its type ``model``, in the game ``context``) is
    parked: what leaves with it, where it comes back."""
    planet = model == parkbase.PLANET
    return PARK_BASE.format(
        name=name, leaves="its planet" if planet else "its place in space",
        what="the base, its teleporter entry and the ground flattened or dug under it"
        if planet else "the base and its teleporter entry",
        expedition=FROM_EXPEDITION if context == "expedition" else "")


def ask_notes(app, title: str, prompt: str, current: str = "") -> str | None:
    """Notes typed for something parked (a few lines; "" for none); None when cancelled."""
    got = messagebox.asknotes(title, prompt, initialvalue=current, parent=app)
    if got is None:
        return None
    try:
        return storage.clean_notes(got)
    except edits.EditError as exc:
        messagebox.showinfo(title, str(exc), parent=app)
        return None


def _park_details(app, copy, base: int | None, notes: str) -> dict:
    """What a parked asset's file says of where it came from, as the window shows it now."""
    snap = app.snapshot
    data = snap.data if snap is not None else None
    a = copy.asset
    return {"kind": a.kind, "name": a.name or "", "shown": present.shown_name(copy, data),
            "type": present.type_name(data, a), "class": a.cls or "",
            "platform": copy.place.platform,
            "place_code": snap.place_code(copy.place) if snap is not None else "",
            "save_name": getattr(copy, "save_name", "") or (
                _save_name(snap, copy.place) if snap is not None else ""),
            "game": a.context, "base_version": base,
            "release": snap.game_release(base) if snap is not None and base else "",
            "notes": notes, "savecraft": _version()}


def stack_details(app, place: Place, context: str, kind: str, words: str,
                  inventory: str) -> dict:
    """What a parked stack's file says of where it came from: ``words`` as
    the page names it ("250 Oxygen"), its item's kind, its inventory's name, its save."""
    snap = getattr(app, "snapshot", None)
    return {"kind": "stack", "name": words, "shown": words, "type": kind, "class": "",
            "platform": place.platform,
            "place_code": snap.place_code(place) if snap is not None else "",
            "save_name": _save_name(snap, place) if snap is not None else "",
            "game": context, "inventory": inventory}


def _version() -> str:
    from .. import __version__
    return __version__


def _park(app, copy, notes: str = ""):
    """Hold ``copy`` parked: taken out of its save as held now (found again by key and name: a
    list shown before the last change still finds it), its file made from the save as held and
    carried by the change. One asset's, and each of several's."""
    a = copy.asset
    if not storage.parkable(a):
        messagebox.showinfo("Park in storage", "Only ships, corvettes, multi-tools, squadron "
                                               "pilots, companions, frigates, and planet and "
                                               "space bases are parked.", parent=app)
        return None
    if not _egg_first(app, copy):
        return None
    base = _base_of(app, copy.place)
    if base is None:
        messagebox.showinfo("Park in storage", "That save cannot be read now.", parent=app)
        return None
    details = _park_details(app, copy, base, notes)
    label = f"'{a.name}'" if a.name else copies.a_kind(a.kind)
    account = storage.account_of(copy.place, storage_key(app)) if a.kind == "base" else ""

    # every file is checked to read back before its asset leaves its save
    # (one Fetch back refuses would be out for good)
    def build(root):
        if a.kind == "egg":             # its record and its item together
            data, edit = storage.egg_out(root, a, label, base)
            storage.check_readable(data)
            return dataclasses.replace(edit, stores=(storage.Park(data, details),))
        if a.kind == "base":            # with its teleporter entry and its ground
            data, edit, more = parkbase.park(root, a, label, base)
            storage.check_readable(data)
            more["account"] = account
            return dataclasses.replace(edit, stores=(storage.Park(data, {**details, **more}),))
        data = share.export_asset(root, a, base)       # as Export to a file writes it
        storage.check_readable(data)
        edit = storage.take_out(root, a, label)
        return dataclasses.replace(edit, stores=(storage.Park(data, details),))
    return run_edit(app, copy.place, lambda root: _named(app, copy, build(root)),
                    marks=(a.where,), title="Park in storage")


def _later_first(chosen: list) -> list:
    """``chosen`` with the later place of each list first: a frigate that leaves its fleet
    moves every later one up, so one taken first from the end leaves each earlier one where
    the window showed it (other kinds keep their slots)."""
    return sorted(chosen, key=lambda c: -(c.asset.index if c.asset.index is not None else -1))


def called(app, copy) -> str:
    """``copy`` named as the Assets page shows it, in quotes: what a reason for several says
    first (greyed, "the reason names which one and why")."""
    snap = getattr(app, "snapshot", None)
    return f"'{present.shown_name(copy, snap.data if snap is not None else None)}'"


def several_why(app, chosen: list, one_why) -> Callable[[object, str], str]:
    """Why a save, in a game, cannot take every one of ``chosen`` ("" when it can): the first
    one it cannot take, named, with why, as ``one_why(app, copy)`` says it of each alone
    (:func:`_target_why`, :func:`move_target_why`). A game one of them is in already takes
    none of them (as one alone is never copied into its own game)."""
    each = [(c, one_why(app, c)) for c in chosen]

    def why(place, game: str) -> str:
        for c, alone in each:
            if (place, game) == (c.place, c.asset.context) and c.asset.kind != "system":
                return f"{called(app, c)} is in it already"
            said = alone(place, game)
            if said:
                return f"{called(app, c)}: {said}"
        return ""
    return why


def _own_games(chosen: list) -> set:
    """The (save, game) each of ``chosen`` is in: never offered to copy them into (a system
    visited goes into its own save too: U30)."""
    return {(c.place, c.asset.context) for c in chosen if c.asset.kind != "system"}


@batched
def park_many(app, chosen: list) -> int:
    """Park every asset of ``chosen`` in the vault's storage after one question for all, its
    notes for each, each its own held change (a question an asset
    needs, such as its egg's, is asked for it); how many were held."""
    if _shown_old(app):                 # once: each after the first is made from the saves as
        return 0                        # held, where each asset is found again
    if not one_platform(app, [c.place for c in chosen]):     # said once
        return 0
    notes = ask_notes(app, "Park in storage",
                      f"The {len(chosen)} selected leave their saves and are kept in the vault's "
                      f"storage, each with the save and game version it came from. Nothing is "
                      f"written until you apply the changes.\n\nNotes for each (optional):")
    if notes is None:
        return 0
    if not _older_first(app, [c.place for c in chosen]):     # once for all
        return 0
    held_ = sum(1 for copy in _later_first(chosen) if _park(app, copy, notes) is not None)
    app.set_status(f"{held_} of the {len(chosen)} selected parked (waiting: Apply All Changes "
                   f"writes them).")
    return held_


def _label(app, place: Place, game: str = "") -> str:
    """The save at ``place`` as the lists name it (its expedition, for ``game``
    "expedition")."""
    snap = getattr(app, "snapshot", None)
    side = "expedition" if game == "expedition" else ""
    return snap.save_label(place, _save_name(snap, place), side) if snap is not None \
        else f"slot {place.slot}"


def _no_room(app, going: list, place: Place, title: str, done: str) -> bool:
    """Whether the save at ``place`` lacks the room for every one of ``going`` ((asset, the
    game it goes into), in the order they go), counted in the save as held now
    (copies.room_count): said in one message naming those that do not fit, and nothing is
    held (the lists grey a save only when not one more fits, as
    each save's read keeps it; the rest were refused one message each). ``done``: what was
    not done ("copied"). False when they fit, or the save cannot be read or told: each then
    says what it finds."""
    return _no_room_each(app, [(c, place, game) for c, game in going], title, done)


def _no_room_each(app, going: list, title: str, done: str) -> bool:
    """:func:`_no_room` for assets going into several saves ((asset, the save, the game), in
    the order they go; each into its own save's other game): every save counted, one
    message for all."""
    needs: dict[tuple, list] = {}
    for c, place, game in going:
        if c.asset.kind in copies.COUNTED or c.asset.kind == "corvette":
            kind = "ship" if c.asset.kind == "corvette" else c.asset.kind
            needs.setdefault((place, game, kind), []).append(c)
    short, store, roots = [], app.held, {}
    for (place, game, kind), wanted in needs.items():
        if place not in roots:
            try:
                roots[place] = busy(app, "Reading the save...",
                                    lambda p=place: writer.root_seen(store, p))
            except (OSError, ValueError, api.SaveDecodeError):
                roots[place] = None
        try:
            room = copies.room_count(roots[place], game, kind) if roots[place] is not None \
                else len(wanted)
        except (edits.EditError, LookupError, TypeError):
            continue
        if len(wanted) > room:
            left = wanted[room:]
            places = f"{ROOM_WORDS[kind]}{'s' if room != 1 else ''}"
            short.append(f"{_label(app, place, game)} has room for {room or 'no'} more "
                         f"{places}, so {_listed([called(app, c) for c in left])} "
                         f"{'does' if len(left) == 1 else 'do'} not fit")
    if not short:
        return False
    messagebox.showinfo(title, f"Nothing was {done}: {'; '.join(short)}.", parent=app)
    return True


@batched
def move_many(app, chosen: list) -> int:
    """Move every asset of ``chosen`` into one save the user picks, each its own held move;
    how many were held. A save that cannot take them all is greyed, naming the one it cannot
    take and why."""
    if _shown_old(app):
        return 0
    snap = app.snapshot
    places = {c.place for c in chosen}
    platforms = {p.platform for p in places}
    if len(platforms) != 1:
        messagebox.showinfo("Move to another save",
                            "A move stays on one platform: select things of Steam (and "
                                   "GOG) saves, or of Xbox saves, to move together.", parent=app)
        return 0
    targets = [s for s in snap.live.saves if s.place not in places
               and s.place.platform in platforms] if snap else []
    if not targets:
        messagebox.showinfo("Move to another save",
                            "There is no other save of that platform to move them into.",
                            parent=app)
        return 0
    picked = ask_save(app, f"Move the {len(chosen)} selected into which save?",
                      leave_out=places, games=True,
                      blocked=several_why(app, chosen, move_target_why),
                      title="Move to another save", ok="Move here")
    if picked is None:
        return 0
    target, game = picked
    if not one_platform(app, [target]):     # said once
        return 0
    # said once, before any egg question
    if not _ready(app, [target], title="Move to another save"):
        return 0
    order = _later_first(chosen)
    if _no_room(app, [(c, game) for c in order], target, "Move to another save", "moved"):
        return 0
    if not _older_first(app, [c.place for c in chosen]):     # once for all
        return 0
    held_ = sum(1 for copy in order if _move_into(app, copy, target, game) is not None)
    app.set_status(f"{held_} of the {len(chosen)} selected moved (waiting: Apply All Changes "
                   f"writes them).")
    return held_


@batched
def copy_many(app, chosen: list, into: tuple | None = None, *, paste: bool = False,
              batch: bool = False) -> int:
    """Copy every asset of ``chosen`` into one save the user picks, each its own held change,
    as Copy to another save... copies one (:func:`_copy_into`); how many were held. A save one
    comes from is only read. A save that cannot take them all is greyed, naming the one it
    cannot take and why. ``paste``: they come from the clipboard (Ctrl+V
    on the Assets page), said so; ``into``: (the save, its game) to paste them into, asked for
    no more: refused, saying why, when it cannot take them all. ``batch``: one save of several
    pasted into at once (:func:`paste_many_saves`), whose first change is still being read back
    while the next is held: that waited for once, before the first."""
    if not batch and _shown_old(app):
        return 0
    n, title = len(chosen), "Paste" if paste else "Copy to another save"
    blocked = several_why(app, chosen, _target_why)
    if into is None:
        own = _own_games(chosen)
        if not any(writer.changed_place(c[0].place)
                   for c in save_choices(app, leave_out=own, games=True)):
            messagebox.showinfo(title, "There is no other save to copy them into.", parent=app)
            return 0
        question = (f"Paste the {n} on the clipboard into which save?" if paste
                    else f"Copy the {n} selected into which save?")
        picked = ask_save(app, question, leave_out=own, games=True, blocked=blocked,
                          title=title, ok="Paste here" if paste else "Copy here")
        if picked is None:
            return 0
    else:
        picked = into
        why = target_why(app, into[0]) or blocked(*into)
        if why:
            messagebox.showinfo(title, f"Nothing was pasted into {_label(app, *into)}: {why}.",
                                parent=app)
            return 0
    target, game = picked
    if not one_platform(app, [target]):     # said once
        return 0
    # said once, before any egg question
    if not _ready(app, [target], title="Copy to another save"):
        return 0
    if _no_room(app, [(c, game) for c in chosen if c.asset.kind != "system"], target, title,
                "pasted" if paste else "copied"):
        return 0
    held_ = sum(1 for copy in chosen
                if _copy_into(app, copy, target, game, ready=True) is not None)
    done = f"pasted into {_label(app, target, game)}" if paste else "selected copied"
    app.set_status(f"{held_} of the {n} {done} (waiting: Apply All Changes writes them).")
    return held_


@batched
def paste_many_saves(app, chosen: list, places: list) -> int:
    """The assets of a clipboard clip pasted into every save of ``places`` (the Saves page's
    Ctrl+V with several selected), each into the game it plays, as Ctrl+V on the Assets page
    pastes them into one (:func:`copy_many`, one held change an asset). A save that cannot
    take them all is left out, saying why (refused at once, or named after); the status
    counts only the saves that took them (review 2 C1). How many were held."""
    if _shown_old(app):
        return 0
    snap = app.snapshot
    blocked = several_why(app, chosen, _target_why)
    fit, left = [], []
    for place in places:
        s = next((s for s in snap.live.saves if s.place == place), None)
        game = getattr(getattr(s, "facts", None), "active", None) or "base"
        why = target_why(app, place) or (blocked(place, game) if s is not None
                                         else "it cannot be read now")
        (left.append((place, game, why)) if why else fit.append((place, game)))
    held_ = took = 0
    for place, game in fit:
        n = copy_many(app, chosen, into=(place, game), paste=True, batch=True)
        held_ += n
        took += n > 0

    if left:
        messagebox.showinfo("Paste", "Left out:\n" + "\n".join(
            f"{_label(app, place, game)}: {why}" for place, game, why in left), parent=app)
    app.set_status(f"{held_} pasted into {took} save{'s' if took != 1 else ''} "
                   f"(waiting: Apply All Changes writes them).")
    return held_


@batched
def delete_many(app, chosen: list) -> int:
    """Delete every ship and corvette of ``chosen`` after one question for all,
each its own held change, as Delete ship... deletes one (:func:`delete_ship`: its
    refusals are its own, said for that one); how many were held."""
    if _shown_old(app):
        return 0
    if not one_platform(app, [c.place for c in chosen]):   # said once, not for each
        return 0
    n = len(chosen)
    corvettes = any(c.asset.kind == "corvette" for c in chosen)
    if not messagebox.askyesno(
            "Delete ships",
            f"Delete the {n} selected from their saves? Everything in their inventories goes "
            f"with them{', and a corvette its interior too' if corvettes else ''}. The Vault "
            f"keeps each save as it was before, and Undo puts each back.", parent=app,
                               yes="Delete them", no="Keep them"):
        return 0
    if not _older_first(app, [c.place for c in chosen]):     # once for all
        return 0
    held_ = sum(1 for copy in chosen if _delete_ship(app, copy, quiet=True) is not None)
    app.set_status(f"{held_} of the {n} selected deleted (waiting: Apply All Changes writes "
                   f"them).")
    return held_


def stored_items(app) -> tuple[list, list, str]:
    """What the vault's storage holds now: (each one read, (file, why) of each that cannot be,
    why none can be read at all: "" when the folder could be read)."""
    from .. import assets
    if assets.no_vault_yet(app.vault_root):
        return [], [], ""               # nothing parked before the first change starts one
    try:
        folder = storage.storage_dir(app.vault_root, create=False)
    except storage.ERRORS as exc:
        return [], [], f"The storage cannot be read now: {storage.words(exc)}."
    found, bad = storage.listed(folder)
    return found, bad, ""


def fetch_stored(app, stored, into: tuple[Place, str] | None = None) -> held.Change | None:
    """Put an asset parked in storage back into a save the user picks, any save Savecraft
    changes, the one saved last first: checked and fitted as
    Import from a file puts one in (a file of another game version fitted to the save's shape,
    asked first when that changes it). A held change; its file leaves storage when it is
    applied. ``into``: (the save, its game), asked for no more."""
    if _shown_old(app) or not settle_storage(app, "Fetch back"):
        return None
    shown = f"'{stored.shown}'"
    if storage.waiting_fetch(app.held.changes, stored.path.name):
        messagebox.showinfo("Fetch back", f"{shown} waits to go into a save already: apply the "
                                          f"changes, or take that one back first.", parent=app)
        return None
    snap = app.snapshot
    # the change that parked it was put back since: it is in its save again too
    if storage.back_in_save(stored, getattr(snap, "change_states", None)) and \
            not messagebox.askyesno("Fetch back", BACK_IN_SAVE.format(name=shown), parent=app,
                                    yes="Fetch it anyway", no="Cancel"):
        return None
    shared = stored.shared
    reason, older = writer.file_readiness(shared.base_version, app.settings.game_data_dir())
    if reason:
        messagebox.showinfo("Fetch back", reason, parent=app)
        return None
    snap = app.snapshot
    a_base = shared.kind == "base"
    if into is None:
        if not snap or not any(writer.changed_place(s.place) for s in snap.live.saves):
            messagebox.showinfo("Fetch back", "There is no save to put it into.", parent=app)
            return None
        # the one saved last first: the one being played, most likely
        into = ask_save(app, f"Fetch {shown} back into which save?", games=True,
                        rows=sorted(snap.saves, key=lambda s: -(s.saved_at or 0)),
                        title="Fetch back", blocked=_base_game_why(stored) if a_base else
                        fleet_why(live_facts(app)) if shared.kind == "frigate" else None,
                        ok="Fetch it here")
        if into is None:
            return None
    place, game = into
    if not one_platform(app, [place]):
        return None
    where = None
    if shared.kind == "stack":          # which inventory, asked
        where = _stack_inventory(app, stored, place, game)
        if where is None:
            return None
    if a_base and _base_game_why(stored)(place, game):
        messagebox.showinfo("Fetch back", f"{shown}: {_base_game_why(stored)(place, game)}.",
                            parent=app)
        return None
    before = _copies_at(app, place)
    upgrade, newer = writer.file_fit(shared.base_version, _base_of(app, place), older)
    data = _data_of(app)                # a corvette's parts, checked
    taken = storage.Fetch(stored.path.name, stored.shown)
    # a base goes back where it stood: a copy in a save of another account
    other = not storage.same_account(stored.text("account"), place, storage_key(app))
    made_at = stored.details.get("owner_time")

    def build(root):
        if shared.kind == "egg":        # its record and its item, as the game puts an egg
            made = copies.put_egg(root, shared.entry, shared.item, game,
                                  f"fetch {shown} back from storage")
            return dataclasses.replace(made, stores=(taken,))
        if shared.kind == "stack":      # onto its own kind first, as the game adds one
            return dataclasses.replace(storage.stack_in(root, shared, where, data),
                                       stores=(taken,))
        if a_base:
            made = parkbase.put_back(shared, root, game, upgrade=upgrade, newer=newer,
                                     other_account=other, made=made_at)
        else:
            made = share.import_asset(shared, root, game, upgrade=upgrade, newer=newer,
                                      data=data)
        return dataclasses.replace(made, what=f"fetch {shown} back from storage",
                                   stores=(taken,))
    made = run_edit(app, place, build, game=game, title="Fetch back")
    if made is not None:
        _reveal(app, place, before, shared.kind, show=False)
    return made


@batched
def park_stacks(app, place: Place, refs: list, shown: list[str], details: list[dict]) -> int:
    """Park stacks of the Inventories page in the vault's storage
    ("park STACKS from Inventories again"): one question for all, its notes for each, each
    stack its own file and its own held change (found again by where it sat and what it held).
    ``shown``: each one's words ("250 Oxygen"); ``details``: what each one's file says of where
    it came from. How many were held."""
    # why, before notes are typed
    if _shown_old(app) or not _ready(app, [place], title="Park in storage"):
        return 0
    n = len(refs)
    lead = (f"'{shown[0]}' leaves its inventory" if n == 1 else
            f"The {n} stacks picked leave their inventory")
    notes = ask_notes(app, "Park in storage",
                      f"{lead} and {'is' if n == 1 else 'are'} kept in the vault's storage, with "
                      f"the save and game version {'it' if n == 1 else 'each'} came from. Nothing "
                      f"is written until you apply the changes.\n\nNotes (optional):")
    if notes is None:
        return 0
    base = _base_of(app, place)
    if base is None:
        messagebox.showinfo("Park in storage", "That save cannot be read now.", parent=app)
        return 0
    snap = app.snapshot
    release = snap.game_release(base) if snap is not None else ""
    held_ = 0
    for ref, words, more in zip(refs, shown, details):
        kept = {**more, "base_version": base, "release": release, "notes": notes,
                "savecraft": _version()}

        def build(root, ref=ref, words=words, kept=kept):
            data, edit = storage.stack_out(root, ref, f"'{words}'", base)
            storage.check_readable(data)        # read back before it leaves
            return dataclasses.replace(edit, stores=(storage.Park(data, kept),))
        if run_edit(app, place, build, title="Park in storage") is not None:
            held_ += 1
    if n > 1:
        app.set_status(f"{held_} of the {n} stacks selected parked (waiting: Apply All Changes "
                       f"writes them).")
    return held_


def _stack_inventory(app, stored, place: Place, game: str) -> tuple | None:
    """Which inventory of the save at ``place``, in its game ``game``, a parked stack goes back
    into: asked, those it fits whole into offered (the kind it came from first), the others
    greyed with why. Its place in the save; None when cancelled or none fits
    (said)."""
    from .. import inventory_edits as ie
    from . import pages_inventory
    shared, data = stored.shared, (app.snapshot.data if app.snapshot is not None else None)
    store = app.held
    try:
        root = busy(app, "Reading the save...", lambda: writer.root_seen(store, place))
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Fetch back", f"That save cannot be read now: {why(exc)}",
                            parent=app)
        return None
    came = (shared.where.get("owner"), shared.where.get("field"))
    none = freighter.without(root)
    invs = [inv for inv in api.inventories_of(root) if inv.context == game
            and pages_inventory.listed(inv, none) and not ie.tech_only(inv)
            and not ie.retired(inv)]
    invs.sort(key=lambda inv: (inv.owner, inv.field) != came)       # its own kind first
    whys = [storage.stack_room(root, shared, tuple(inv.where), data) for inv in invs]
    if all(whys):
        messagebox.showinfo("Fetch back", f"No inventory of {_label(app, place, game)} has room "
                                          f"for '{stored.shown}': make room there first.",
                            parent=app)
        return None
    picked = choose(app, app, "Into which of its inventories?",
                    [ie._named(root, inv) for inv in invs], why=whys, title="Fetch back",
                    ok="Put it here")
    return tuple(invs[picked].where) if picked is not None else None


def _base_game_why(stored) -> Callable[[object, str], str]:
    """Why a parked base does not go back into a game of a save ("" when it does): into the
    game it was parked from only, the main game or an expedition (each keeps its own bases,
    teleporter and terrain: the game's data)."""
    came = stored.text("game")

    def why(place, game: str) -> str:
        if not came or game == came:
            return ""
        return f"a base goes back into the game it was parked from: {copies.GAMES.get(came, came)}"
    return why


def edit_notes(app, stored) -> object | None:
    """Change the notes kept with something parked (its file changes now: notes are no save's
    change). The parked asset as it is then; None when nothing changed."""
    if _working(app):
        return None
    notes = ask_notes(app, "Notes", f"Notes for '{stored.shown}':", stored.notes)
    if notes is None or notes == stored.notes:
        return None
    vault = app.vault_root
    try:                                # off the window's thread: a backup may hold the lock
        kept = busy(app, "Keeping the notes...", lambda: storage.set_notes(stored, notes, vault))
    except edits.EditError as exc:
        messagebox.showerror("Notes", f"The notes could not be kept: {why(exc)}", parent=app)
        return None
    except storage.ERRORS as exc:
        messagebox.showerror("Notes", f"The notes could not be kept: {storage.words(exc)}.",
                             parent=app)
        return None
    app.set_status(f"Notes kept for '{stored.shown}'.")
    return kept


def delete_stored(app, stored) -> bool:
    """Delete something parked from storage, after asking (it is in no save; the storage is
    copied into the vault first where the core can). Not one waiting to be fetched back."""
    shown = f"'{stored.shown}'"
    if _working(app) or not settle_storage(app, "Delete from storage"):
        return False
    if storage.waiting_fetch(app.held.changes, stored.path.name):
        messagebox.showinfo("Delete from storage", f"{shown} waits to go into a save: apply the "
                                                   f"changes, or take that one back first.",
                            parent=app)
        return False
    # the storage is copied into the vault first where the core can (it
    # said a backup kept it, which no backup may have); Enter answers No
    if not messagebox.askyesno("Delete from storage", (DELETE_KEPT if storage.can_copy()
                                                       else DELETE_GONE).format(name=shown),
                               default=messagebox.NO, parent=app,
                               yes="Delete" if storage.can_copy() else "Delete for good",
                               no="Keep it"):
        return False
    vault = app.vault_root
    try:                                # off the window's thread: a backup may hold the lock
        busy(app, "Deleting it from storage...", lambda: storage.delete(stored, vault))
    except storage.ERRORS as exc:
        messagebox.showerror("Delete from storage", f"It could not be deleted: "
                                                    f"{storage.words(exc)}.", parent=app)
        return False
    app.set_status(f"Deleted {shown} from storage.")
    return True


#: Asked before deleting something from storage.
DELETE_KEPT = ("Delete {name} from storage? It is in no save. Savecraft copies the storage into "
               "the vault first, so Put back an older storage... can bring it back.")
DELETE_GONE = "Delete {name} from storage? It is in no save, so it is gone for good."


def put_back_kept(app, path, shown: str) -> bool:
    """Put something left out of storage back into it, after asking: fetched back into a save
    that was put back to before it (an undo, a restore), it is in no save now, kept only in
    Savecraft's own folder. Whether it was put back."""
    if _working(app) or not settle_storage(app, "Put back into storage"):
        return False
    if not messagebox.askyesno("Put back into storage",
                               f"'{shown}' was fetched back into a save, and that save was put "
                               f"back to before it, so it is in no save now. Put it back into "
                               f"storage?", parent=app, yes="Put it back", no="Not now"):
        return False
    vault = app.vault_root
    try:                                # off the window's thread: a backup may hold the lock
        busy(app, "Putting it back into storage...", lambda: storage.put_back(vault, path))
    except storage.StorageFailed as exc:
        messagebox.showerror("Put back into storage", f"It was not put back: {exc}.",
                             parent=app)
        return False
    app.set_status(f"'{shown}' is back in storage.")
    return True


def export_stored(app, stored) -> Path | None:
    """Save something parked to a file of its own, as Export to a file saves an asset of a save
    (Savecraft's file of its kind; without its save's name and its notes)."""
    kind = stored.kind
    mine = share.SUFFIXES.get(kind, share.LEGACY_SUFFIX)
    with native_dialog():               # a page's tip waits for it
        path = filedialog.asksaveasfilename(
            parent=app, title=TITLE, filetypes=[(f"Savecraft {_KIND_NAMES.get(kind, kind)}",
                                                 "*" + mine), ("All files", "*.*")],
            initialfile=share._named_file(kind, stored.shown, mine), defaultextension=mine)
    if not path:
        return None
    try:
        Path(path).write_bytes(storage.share_bytes(stored))
    except (OSError, ValueError) as exc:
        messagebox.showerror("Export to a file", f"The file could not be written: {why(exc)}",
                             parent=app)
        return None
    app.set_status(f"Saved {Path(path).name}")
    return Path(path)


RESTORE_TITLE = "Put back an older storage"
#: Why the storage is not put back while changes wait that park or fetch back.
STORAGE_WAITS = ("Apply or take back the changes that park or fetch back first: they belong to "
                 "the storage as it is now.")


def _copy_words(c) -> str:
    """A dated copy of the storage as the list names it: when, how many, its label."""
    made = c.made.astimezone().strftime("%Y-%m-%d %H:%M") if c.made else "?"
    n = c.items
    words = f"{made}  -  {n} item{'s' if n != 1 else ''}"
    if c.why == "restore":
        words += "  (as it was before a restore)"
    elif c.label:
        words += f"  ({c.label})"
    return words


def restore_older_storage(app) -> bool:
    """Put an older copy of the storage back (the vault keeps a dated copy with each full
    backup; core 0.6.9.1), after asking: storage then holds exactly what it held then, and what
    it holds now is kept as a copy first, so this is undone the same way. Not while changes
    wait that park or fetch back. Whether it was put back."""
    # not while another change is written, nor while one's storage part waits
    if _working(app) or not settle_storage(app, RESTORE_TITLE):
        return False
    copies_of = getattr(api, "storage_copies", None)
    if copies_of is None:
        messagebox.showinfo(RESTORE_TITLE, "This needs a newer NMS Save Vault core than the one "
                                           "Savecraft has.", parent=app)
        return False
    if storage.parks(app.held.changes) or storage.fetches(app.held.changes):
        messagebox.showinfo(RESTORE_TITLE, STORAGE_WAITS, parent=app)
        return False
    vault = app.vault_root              # read here, never on the worker
    try:
        found = busy(app, "Reading the vault...", lambda: copies_of(vault))
    except storage.ERRORS as exc:
        messagebox.showerror(RESTORE_TITLE, f"The vault's copies cannot be read now: "
                                            f"{storage.words(exc)}.", parent=app)
        return False
    if not found:
        messagebox.showinfo(RESTORE_TITLE, "The vault keeps no older copy of the storage yet: "
                                           "each full backup (Settings, Make full backup now) "
                                           "makes one.", parent=app)
        return False
    picked = choose(app, app, "Put back which copy of the storage?",
                    [_copy_words(c) for c in found], title=RESTORE_TITLE, ok="Put this copy back")
    if picked is None:
        return False
    chosen = found[picked]
    when = _copy_words(chosen).split("  -  ")[0]
    n = chosen.items
    if not messagebox.askyesno(
            RESTORE_TITLE, f"Put the storage back as it was on {when}? It then holds exactly the "
                           f"{n} item{'s' if n != 1 else ''} it held then. What it holds now is "
                           f"kept as a copy first, so you can put it back the same way.",
            parent=app, yes="Put this storage back", no="Cancel"):
        return False
    try:
        busy(app, "Putting the storage back...",
             lambda: api.restore_storage(vault, chosen.id))
    except storage.ERRORS as exc:
        messagebox.showerror(RESTORE_TITLE, f"The storage was not put back: "
                                            f"{storage.words(exc)}.", parent=app)
        return False
    app.set_status(f"The storage is back as it was on {when}.")
    # what came back though it was fetched into a save since: there twice now
    twice = storage.fetched_again(vault)
    if twice:
        messagebox.showinfo(RESTORE_TITLE, REFETCHED.format(names=_listed(
            [f"'{n}'" for n in twice])), parent=app)
    return True


#: Said after an older storage is put back that holds what was fetched into a save since.
REFETCHED = ("These came back into storage though they were fetched back into a save since: "
             "{names}. Fetching one again makes a second one.")


#: The first start after storage moved into the vault ("offer once to
#: move what the storage save holds into the folder").
MOVE_OFFER = ("Savecraft now keeps what you park in storage in the vault, not in a save. Your "
              "storage save, {save}, holds {what}.\n\nPark {them} in the vault's storage now? "
              "Each leaves that save as a change of its own: nothing is written until you apply "
              "the changes.{left}")
#: Its buttons (Buttons should say what they do): park them, leave them in
#: that save, or ask again the next time Savecraft starts.
MOVE_ANSWERS = ("Park {them} now", "Leave {them} in that save", "Ask me next time")


def offer_storage_move(app) -> int:
    """Once: what the storage save of before (Settings) holds that storage keeps now, offered to
    be parked in the vault's storage, each a held change (nothing written until Apply). Asked
    once ever, when that save is here and the game is closed; how many were held."""
    settings = app.settings
    if not settings.storage or settings.storage_offered == "1" or app.read_only \
            or getattr(app, "working", False) or app.snapshot is None:
        return 0
    snap = app.snapshot
    place = storage.place_of((s.place for s in snap.live.saves), settings.storage)
    if place is None:
        return 0                        # not here now: offered when it is
    held_ = storage.parked(snap.index.copies, place)
    if not held_:                       # nothing to offer: done with
        app.keep_settings(dataclasses.replace(settings, storage_offered="1"))
        return 0
    # its stacks stay: each is parked from the Inventories page
    items = any(s.place == place for s in getattr(snap.found, "stacks", ()))
    kinds = sorted({present.SINGULAR[c.asset.kind].lower() for c in held_})
    what = (f"{len(held_)} {'thing' if len(held_) == 1 else 'things'} it keeps now "
            f"({', '.join(kinds)})")
    left = ("\n\nIts items stay in that save: park them from the Inventories page if you "
            "like." if items else "")
    them = "it" if len(held_) == 1 else "them"
    park, leave, later = (words.format(them=them) for words in MOVE_ANSWERS)
    answer = messagebox.askyesnocancel("Storage moved to the vault", MOVE_OFFER.format(
        save=_label(app, place), what=what, them=them, left=left), parent=app,
        yes=park, no=leave, cancel=later)
    # done with once answered; a Cancel (or Escape) asks again at the next start (it was
    # marked before the question)
    if answer is None:
        return 0
    if not answer:
        app.keep_settings(dataclasses.replace(app.settings, storage_offered="1"))
        return 0
    if not _older_first(app, [place]):
        return 0                        # not answered after all: asked again next start
    app.keep_settings(dataclasses.replace(app.settings, storage_offered="1"))
    n = sum(1 for copy in _later_first(held_) if _park(app, copy) is not None)
    app.set_status(f"{n} of the {len(held_)} things of the storage save parked in the vault's "
                   f"storage (waiting: Apply All Changes writes them).")
    return n


def copy_from_other(app, copy) -> api.WriteResult | None:
    """S47: an asset only in the slot's other save, or otherwise there, copied into the save
    the slot loads (a copy goes into a free slot; the one there now stays)."""
    if _shown_old(app) or _working(app):
        return None
    held = _other_held(app, copy)
    if held is None:
        app.set_status("That save of the slot is not there now.")
        return None
    if not _ready(app, [copy.place], title="Copy into the save that loads"):
        return None
    source = _other_root(app, held)
    return _copy_in(app, copy, source) if source is not None else None


def _other_held(app, copy):
    """The slot's other save ``copy`` is in, as read (None: not there now)."""
    return next((s for s in app.snapshot.live.others if s.place == copy.place
                 and s.place.member == copy.place.member), None)


def _other_root(app, held) -> dict | None:
    """The slot's other save ``held`` decoded, to copy from; None when it may not be copied
    from or cannot be read (said)."""
    root, said, unread = _other_read(app, held)
    if root is None:
        messagebox.showinfo("Copy into the save that loads", said, parent=app)
    return root


def _other_read(app, held) -> tuple[dict | None, str, bool]:
    """(the slot's other save ``held`` decoded, or None; why not; whether it could not be
    read), saying nothing: one alone says it, several say every one at once."""
    reason = writer.source_readiness(held.member, app.settings.game_data_dir())
    if reason:
        return None, reason, False
    try:
        return busy(app, "Reading the slot's other save...",
                    lambda: api.read_member(held.member).root), "", False
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        return None, f"The slot's other save cannot be read now: {why(exc)}", True


@batched
def copy_from_others(app, chosen: list) -> int:
    """Copy every one of ``chosen`` (each in its slot's other save, S47) into the save its slot
    loads, each its own held change, as Copy into the save
    that loads copies one (:func:`_copy_in`); each other save read once; refused in one
    message when a save has not the room for all of them. How many were held."""
    if _shown_old(app) or _working(app):
        return 0
    found = [(c, _other_held(app, c)) for c in chosen]
    gone = [c for c, held in found if held is None]
    if gone:
        app.set_status(f"{_listed([called(app, c) for c in gone])}: that save of the slot is "
                       f"not there now.")
        return 0
    if not _places_ready(app, chosen, "Copy into the save that loads"):
        return 0
    # every save they come from read first: none that cannot be copied from is found half way,
    # after some were held; said once, naming them
    sources: dict = {}
    refused: dict[str, list] = {}
    for copy, held in found:
        key = (held.place, held.place.member)
        if key not in sources:
            sources[key] = _other_read(app, held)
        if sources[key][0] is None:
            refused.setdefault(sources[key][1].rstrip("."), []).append(called(app, copy))
    if refused:
        lines = "\n".join(f"- {_listed(names)}: {said}." for said, names in refused.items())
        messagebox.showinfo("Copy into the save that loads",
                            f"Nothing was copied: a save they come from cannot be copied from "
                            f"now.\n\n{lines}", parent=app)
        return 0
    if _no_room_each(app, [(c, c.place, c.asset.context) for c in chosen],
                     "Copy into the save that loads", "copied"):
        return 0
    held_ = sum(1 for copy, held in found
                if _copy_in(app, copy, sources[(held.place, held.place.member)][0]) is not None)
    app.set_status(f"{held_} of the {len(chosen)} selected copied into the save that loads "
                   f"(waiting: Apply All Changes writes them).")
    return held_


def _copy_in(app, copy, source: dict):
    """Hold ``copy`` copied from its slot's other save ``source`` into the save that loads."""
    # both freighters named, and where it comes from
    shown = _freighter_shown(app, copy, copy.place)
    return run_edit(app, copy.place,
                    lambda target: _named(app, copy, copies.copy_asset(
                        source, copy.asset, target, whence="in from the slot's other save",
                        names=tech_names(app), shown=shown, came="the slot's other save")))


def copy_targets(snap, copy) -> list:
    """The live Steam saves ``copy`` can be copied into: any other; a system visited's own
    too (it may lack it)."""
    if snap is None:
        return []
    own = copy.asset.kind == "system"
    return [s for s in snap.live.saves if (own or s.place != copy.place)
            and writer.changed_place(s.place)]


def copy_to(app, copy) -> api.WriteResult | None:
    """Copy a multi-tool, a ship, a squadron pilot, a frigate or an exocraft (in place of
    that save's own of its type) into another live Steam save the user picks."""
    if _shown_old(app):
        return None
    snap = app.snapshot
    targets = copy_targets(snap, copy)
    if not targets:
        messagebox.showinfo("Copy to another save",
                            "There is no other save to copy it into.", parent=app)
        return None
    # a system visited: its own save too, which may lack it (its row is of both games and the
    # vault's versions; a save holding it is greyed)
    picked = ask_save(app, "Copy it into which save?",
                      leave_out=() if copy.asset.kind == "system"
                      else {(copy.place, copy.asset.context)}, games=True,
                      this=copy.place if copy.asset.kind == "system" else None,
                      blocked=_target_why(app, copy), title="Copy to another save", ok="Copy here")
    if picked is None:
        return None
    to, game = picked
    return _copy_into(app, copy, to, game)


def _copy_into(app, copy, to: Place, game: str, *, ready: bool = False):
    """Copy ``copy`` into the game ``game`` of the save ``to``, picked already: one asset's
    copy, and each of several's. ``ready``: the target was found ready already (said
    once for several)."""
    if copy.asset.kind == "system":     # U30: all it needs is in the row; nothing else is read
        return _copy_system(app, copy, to, game)
    if to == copy.place:                # its save's other game
        return _copy_to_game(app, copy, game)
    # the target first
    if not ready and not _ready(app, [to], title="Copy to another save"):
        return None
    try:
        member = _member_now(app, copy.place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Copy to another save", reason, parent=app)
            return None
        if not _egg_first(app, copy):
            return None
        store = app.held
        source = busy(app, "Reading the save...", lambda: _root_now(app, store, copy.place))
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Copy to another save",
                            f"The save it comes from cannot be read now: {why(exc)}",
                            parent=app)
        return None
    shown = _freighter_shown(app, copy, to, game)
    data = _parts_data(app, copy, to)
    return run_edit(app, to,
                    lambda target: _named(app, copy, copies.copy_asset(
                        source, copy.asset, target, game, names=tech_names(app), shown=shown,
                        data=data)),
                    reads=(copy.place,), game=game)


def _copy_system(app, copy, to, game: str):
    """Copy the system visited ``copy`` into the systems the player of ``game`` in the save
    ``to`` was in (U30; copies.copy_system), named as the row shows it."""
    if not _ready(app, [to], title="Copy to another save"):
        return None
    snap = app.snapshot
    shown = copy.asset.name or present.generated_name(copy, snap.data if snap else None)
    asset = dataclasses.replace(copy.asset, name=shown or "")
    whence = f"into {copies.GAMES[game]}" if to == copy.place else "in from another save"
    # its row in the target's list is marked: as assets.system_copies keys it,
    # in the galaxy the target's player is in (the list carries it to the entry before)
    save = next((s for s in snap.live.saves if s.place == to), None) if snap else None
    systems = getattr(getattr(save, "facts", None), "systems", None) or {}
    galaxy = (systems.get("current") or {}).get(game)
    pid = api.playthrough_of(save.member) if save is not None else None
    mark = ("VisitedSystems", str(pid), str(galaxy),
            *map(str, (copy.asset.facts or {}).get("system") or ()))
    return run_edit(app, to, lambda target: copies.copy_asset(None, asset, target, game,
                                                             whence=whence), marks=(mark,))


def _freighter_shown(app, copy, to, game: str | None = None) -> tuple[str, str]:
    """The names Savecraft shows for the freighter ``copy`` and for the one it replaces in the
    save ``to``, when their saves keep none (the game makes them up), for the question.
("", "") for another kind."""
    snap = app.snapshot
    if snap is None or copy.asset.kind != "freighter":
        return "", ""
    theirs = next((c for c in snap.index.copies if c.place == to and not c.load
                   and c.asset.kind == "freighter" and c.asset.index is None
                   and c.asset.context == (game or copy.asset.context)), None)
    return (present.generated_name(copy, snap.data),
            present.generated_name(theirs, snap.data) if theirs is not None else "")


_OWN = " ".join("*" + e for e in [*share.SUFFIXES.values(), share.LEGACY_SUFFIX])
# every editor whose files are read is named (.nmsship was read unnamed)
_ANY_FILES = [("Savecraft, NomNom, goatfungus and NMS Model IO Tool files",
               " ".join([_OWN] + ["*" + e for e in share.FOREIGN])),
              ("Savecraft files", _OWN), ("All files", "*.*")]
_KIND_NAMES = share._PLAIN_NAMES      # every kind a file holds


def _file_name(app, copy) -> str:
    """The file name offered for ``copy``'s file: by its own name, else the one the game makes
    for it (a pilot's)."""
    snap = getattr(app, "snapshot", None)
    made = "" if copy.asset.name else present.generated_name(
        copy, snap.data if snap is not None else None)
    return share.file_name(copy.asset, made)


def export_to(app, copy) -> Path | None:
    """Save a multi-tool, a ship, a squadron pilot or a companion to a file, to keep or to
    give to a friend: Savecraft's (its kind's extension, share.SUFFIXES), or NomNom's for a
    kind NomNom has. Its save is only read (also while the game runs)."""
    if _working(app) or not _egg_first(app, copy):      # waits while a change is written
        return None
    try:
        member = _member_now(app, copy.place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Export to a file", reason, parent=app)
            return None
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, copy.place))
        data = share.export_asset(root, copy.asset, member.info.base_version)
    except edits.EditError as exc:
        messagebox.showinfo("Export to a file", str(exc), parent=app)
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Export to a file",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    kind = copy.asset.kind
    mine, own, goat = share.SUFFIXES[kind], share.NOMNOM.get(kind), share.GOATFUNGUS.get(kind)
    types = [(f"Savecraft {_KIND_NAMES[kind]}", "*" + mine)]
    if own:
        types.append(("NomNom file", "*" + own))
    if goat:
        types.append(("goatfungus file", "*" + goat))
    with native_dialog():
        path = filedialog.asksaveasfilename(
            parent=app, title=TITLE, filetypes=[*types, ("All files", "*.*")],
            initialfile=_file_name(app, copy), defaultextension=mine)
    if not path:
        return None
    # each kind's file goes by its own extension: NomNom and goatfungus read a kind only by its
    # own; another kind's extension of an editor asks for that editor's format
    suffix = Path(path).suffix.lower()
    if suffix in share.READ_ONLY_FORMATS:
        messagebox.showinfo("Export to a file",
                            "Savecraft reads NMS Model IO Tool files but does not write "
                                   "them; choose another file type.", parent=app)
        return None
    asks_goat = suffix in set(share.GOATFUNGUS.values())
    asks_nomnom = not asks_goat and suffix in set(share.NOMNOM.values()) | set(share.FOREIGN)
    goatfungus = asks_goat and bool(goat)
    wanted, lead = None, ""
    if goatfungus:
        wanted, lead = goat, "goatfungus reads this kind only as"
    elif asks_nomnom and own:
        wanted, lead = own, "NomNom reads this kind only as"
    elif asks_goat or asks_nomnom or (share.own_file(path)
                                      and not path.lower().endswith(share.LEGACY_SUFFIX)):
        wanted, lead = mine, "Savecraft names this kind's file"
    if wanted is not None:
        swapped = str(Path(path).with_suffix(wanted))
        # the file box asked already about the name it gave (which comes with "/"):
        # ask only about another file, one the new suffix names
        if Path(swapped) != Path(path) and Path(swapped).exists() and not messagebox.askyesno(
                "Export to a file",
                f"{lead} {Path(swapped).name}, which is there already. Replace it?",
                parent=app, yes="Replace it", no="Cancel"):
            return None
        path = swapped
    if own and Path(path).suffix.lower() == own:
        import datetime
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        data = share.export_nomnom(root, copy.asset, now=stamp)    # for NomNom's users
    elif goatfungus:
        game = app.snapshot.data if app.snapshot is not None else None
        if game is None:
            messagebox.showinfo("Export to a file",
                                "goatfungus's files name every field from the game "
                                       "data. " + config.NO_GAME_DATA, parent=app)
            return None
        try:
            data = share.export_goatfungus(root, copy.asset, share.readable_names(game))
        except (edits.EditError, ValueError) as exc:    # GameDataError too: the names
            messagebox.showinfo("Export to a file", str(exc), parent=app)
            return None
    try:
        Path(path).write_bytes(data)
    except OSError as exc:
        messagebox.showerror("Export to a file",
                             f"The file could not be written: {why(exc)}", parent=app)
        return None
    app.set_status(f"Saved {Path(path).name}")
    return Path(path)


def _free_name(folder: Path, name: str) -> Path:
    """``folder / name``, or with " (2)", " (3)"... before its extension when that is taken."""
    path = folder / name
    stem, suffix, n = path.stem, path.suffix, 2
    while path.exists():
        path = folder / f"{stem} ({n}){suffix}"
        n += 1
    return path


@batched
def export_many(app, chosen: list) -> list[Path]:
    """Save every shareable asset of ``chosen`` as a Savecraft file into one folder the user
    picks, never over a file there; their saves are only read (also while the game runs).
    The files written."""
    if _working(app):                   # waits while a change is written
        return []
    shareable = [c for c in chosen if c.asset.kind in share.SHAREABLE]
    if not shareable:
        messagebox.showinfo("Export to a file", "None of these can be saved to a file.", parent=app)
        return []
    with native_dialog():
        folder = filedialog.askdirectory(parent=app, title=TITLE, mustexist=True)
    if not folder:
        return []
    store, written, refused = app.held, [], []
    for copy in shareable:
        try:
            member = _member_now(app, copy.place)
            reason = _source_readiness(app, member)
            if reason:
                refused.append(f"{copy.asset.name or copies.A.get(copy.asset.kind, 'one')}: {reason}")
                continue
            if not _egg_first(app, copy):       # as one file does (S25)
                refused.append(f"{copy.asset.name or copies.A.get(copy.asset.kind, 'one')}: it "
                               f"holds an egg's item")
                continue
            root = busy(app, "Reading the saves...", lambda p=copy.place: _root_now(app, store, p))
            data = share.export_asset(root, copy.asset, member.info.base_version)
            path = _free_name(Path(folder), _file_name(app, copy))
            path.write_bytes(data)
            written.append(path)
        except edits.EditError as exc:
            refused.append(f"{copy.asset.name or copies.A.get(copy.asset.kind, 'one')}: {exc}")
        except (OSError, ValueError, api.SaveDecodeError) as exc:
            refused.append(f"{copy.asset.name or copies.A.get(copy.asset.kind, 'one')}: {why(exc)}")
    left = len(chosen) - len(shareable)
    lines = [f"{len(written)} file{'s' if len(written) != 1 else ''} saved in {folder}."]
    if left:
        lines.append(f"{left} of the selected cannot be saved to a file (of a kind that is not "
                     f"shared).")
    if refused:
        lines.append("Not saved:\n" + "\n".join(f"- {r}" for r in refused))
    messagebox.showinfo("Export to a file", "\n\n".join(lines), parent=app)
    return written


def import_from(app, into: tuple[Place, str] | None = None,
                slot: int | None = None) -> api.WriteResult | None:
    """Put a multi-tool, a ship, a squadron pilot or a companion from a file into a free
    slot of a save the user picks. A Savecraft file of another game version than that save is
    fitted to its shape (asked first when that changes it: an older one;
    2026-12-04, a newer one too). Several files at once: one question for the save, a change
    for each (:func:`_import_many`). ``into``: (the save, its game) a page shows, asked for no
    more; ``slot``: the empty ship slot a ship or corvette of the file goes into."""
    with native_dialog():
        paths = filedialog.askopenfilenames(parent=app, title=TITLE, filetypes=_ANY_FILES)
    if not paths:
        return None
    if isinstance(paths, str):          # Tk gives one string on some platforms
        paths = app.tk.splitlist(paths)
    if len(paths) > 1:
        return _import_many(app, [Path(p) for p in paths], into=into)
    file = Path(paths[0])
    foreign = file.suffix.lower() in share.FOREIGN
    try:
        if file.stat().st_size > share.MAX_BYTES:
            raise edits.EditError("That file is too large to be an asset file.")
        data = file.read_bytes()
        shared = share.read_foreign(data, file.name) if foreign else share.read_shared(data)
    except edits.EditError as exc:
        messagebox.showinfo("Import from a file", str(exc), parent=app)
        return None
    except OSError as exc:
        messagebox.showinfo("Import from a file",
                            f"That file cannot be read: {why(exc)}", parent=app)
        return None
    if foreign:
        what = share.foreign_kind_name(shared)
        if not messagebox.askyesno(
                "Import from a file",
                f"This {what} comes from {_a(shared.made_by)} file, which does not say "
                       f"which game version it is from. Savecraft puts it in only when it has "
                       f"the shape this save keeps a {what} in, checked field by field."
                       f"\n\nPut it in?", parent=app, yes="Put it in", no="Cancel"):
            return None
    else:
        reason, older = writer.file_readiness(shared.base_version, app.settings.game_data_dir())
        if reason:
            messagebox.showinfo("Import from a file", reason, parent=app)
            return None
    if into is not None:
        place, game = into
    else:
        snap = app.snapshot
        targets = [s for s in snap.live.saves
                   if writer.changed_place(s.place)] if snap else []
        if not targets:
            messagebox.showinfo("Import from a file", "There is no save to put it into.",
                                parent=app)
            return None
        label = f"'{shared.name}'" if shared.name else copies.A[shared.kind]
        picked = ask_save(app, f"Put {label} into which save?", games=True,
                          title="Import from a file", ok="Put it here",
                          blocked=fleet_why(live_facts(app)) if shared.kind == "frigate"
                          else None)
        if picked is None:
            return None
        place, game = picked
    if not one_platform(app, [place]):
        return None
    before = _copies_at(app, place)
    into_slot = slot if shared.kind in copies.SHIPS else None
    data = _data_of(app)                # its items and a corvette's parts, checked
    if foreign:
        made = run_edit(app, place, lambda root: share.import_foreign(shared, root, game,
                                                                     slot=into_slot, data=data),
                        title="Import from a file")
    else:
        upgrade, newer = writer.file_fit(shared.base_version, _base_of(app, place), older)
        made = run_edit(app, place, lambda root: share.import_asset(
            shared, root, game, upgrade=upgrade, newer=newer, slot=into_slot, data=data),
                        title="Import from a file")
    if made is not None:
        _reveal(app, place, before, shared.kind, show=into is None)
    return made


def _base_of(app, place: Place) -> int | None:
    """The game save version of the save at ``place`` now; None when it cannot be read."""
    try:
        member = _member_now(app, place)
    except (OSError, ValueError):
        return None
    return member.info.base_version if member.valid and member.info is not None else None


def _data_of(app):
    """The window's game data (read here: a build runs off the window's thread); None."""
    snap = app.snapshot
    return snap.data if snap is not None else None


def _parts_data(app, copy, to: Place):
    """The game data a corvette copied or moved from its save into the save ``to`` has its
    parts checked against (copies.parts_refused): when the
    two saves are of different game versions, or either's is not known, as a pasted one's
    are; None for anything else (one game's parts, as its own save holds them)."""
    if copy.asset.kind != "corvette":
        return None
    mine, theirs = _base_of(app, copy.place), _base_of(app, to)
    if mine and theirs and mine == theirs:
        return None
    return _data_of(app)


def _copies_at(app, place: Place) -> set:
    """What the window lists at ``place`` now, each asset by kind, place in the save and key."""
    snap = app.snapshot
    return {(c.asset.kind, c.asset.index, c.asset.key) for c in snap.index.copies
            if c.place == place} if snap is not None else set()


def _reveal(app, place: Place, before: set, kind: str | None = None, show: bool = True) -> None:
    """Once the window shows the change just held, the asset it put in at ``place`` is listed,
    selected and in view on the Assets page, and the status bar says what waits ("After the
    Yes, nothing"). ``show`` False (put in from the page of its save):
    that page stays, the status bar says it."""
    page_too = show

    def show(snap) -> None:
        new = [c for c in snap.index.copies if c.place == place
               and (c.asset.kind, c.asset.index, c.asset.key) not in before]
        if not new:
            return
        c = next((c for c in new if c.asset.kind == kind), new[0])
        if page_too:
            app.show("assets").show_copy(c)
        name = present.shown_name(c, snap.data)
        app.set_status(f"{name} waits to go into {snap.save_label(place, '')}, marked with a dot: "
                       f"Apply All Changes (on the Changes page) writes it.")
    app.when_shown(show)


def _a(name: str) -> str:
    """``name`` after its article: "a NomNom", "an NMS Model IO Tool"."""
    return f"{'an' if name[:1] in 'AEIOUN' and not name.startswith('No') else 'a'} {name}"


def _file_asked(app, name: str, made: edits.Edit) -> edits.Edit:
    """``made`` with its file's name before its question, without the warnings
    agreed this session: a question left with nothing to ask is not asked (every
    copied base's warning: "home.scb:  Put it in?" was asked again for each file)."""
    rest = edits.unwarned(made.ask, set(getattr(app, "warnings_agreed", None) or ()))[0] \
        if made.ask else ""
    return dataclasses.replace(made, ask=f"{name}: {rest}" if rest else "")


@batched
def _import_many(app, files: list[Path], into: tuple[Place, str] | None = None
                 ) -> held.Change | None:
    """Several files into one Steam save the user picks (``into``: the one a page shows), a
    change for each; a file that cannot be read or put in is named with why, and the others
    go in all the same."""
    ready, refused = [], []
    for file in files:
        foreign = file.suffix.lower() in share.FOREIGN
        try:
            if file.stat().st_size > share.MAX_BYTES:
                raise edits.EditError("That file is too large to be an asset file.")
            data = file.read_bytes()
            shared = share.read_foreign(data, file.name) if foreign else share.read_shared(data)
        except edits.EditError as exc:
            refused.append(f"{file.name}: {exc}")
            continue
        except OSError as exc:
            refused.append(f"{file.name}: it cannot be read ({why(exc)})")
            continue
        older = False
        if not foreign:
            reason, older = writer.file_readiness(shared.base_version, app.settings.game_data_dir())
            if reason:
                refused.append(f"{file.name}: {reason}")
                continue
        ready.append((file, shared, foreign, older))
    snap = app.snapshot
    targets = [s for s in snap.live.saves
               if writer.changed_place(s.place)] if snap else []
    if not targets and into is None:
        messagebox.showinfo("Import from a file", "There is no save to put them into.", parent=app)
        return None
    if not ready:
        messagebox.showinfo("Import from a file", "None of the files can be put in:\n" + "\n".join(
            f"- {r}" for r in refused), parent=app)
        return None
    foreign = [f for f, _s, is_foreign, _o in ready if is_foreign]
    if foreign and not messagebox.askyesno(
            "Import from a file",
            f"{len(foreign)} of the files come from other editors' files, which do not "
                   f"say which game version they are from. Savecraft puts each in only when it "
                   f"has the shape the save keeps one in, checked field by field."
                   f"\n\nGo on?", parent=app, yes="Import them", no="Cancel"):
        return None
    frigates = all(getattr(s, "kind", None) == "frigate" for _f, s, _is, _o in ready)
    picked = into if into is not None else ask_save(
        app, f"Put the {len(ready)} files into which save?", games=True,
        title="Import from a file", ok="Put them here",
        blocked=fleet_why(live_facts(app)) if frigates else None)
    target, game = picked if picked is not None else (None, "base")
    if target is None or not one_platform(app, [target]) \
            or not _ready(app, [target], title="Import from a file"):
        return None                     # said once
    last, put = None, 0
    before = _copies_at(app, target)
    target_base = _base_of(app, target)
    data = _data_of(app)                # a corvette's parts, checked
    for file, shared, is_foreign, older in ready:
        upgrade, newer = writer.file_fit(shared.base_version, target_base, older)

        def build(root, f=file, s=shared, foreign_=is_foreign, o=upgrade, n=newer):
            try:
                made = share.import_foreign(s, root, game, data=data) if foreign_ else \
                    share.import_asset(s, root, game, upgrade=o, newer=n, data=data)
            except edits.EditError as exc:      # its own box names the file
                raise edits.EditError(f"{f.name}: {exc}") from None
            # its own question too: which file a slot is unlocked for
            return _file_asked(app, f.name, made)
        made = run_edit(app, target, build, title="Import from a file")
        if made is not None:
            last, put = made, put + 1
        else:
            refused.append(f"{file.name}: not put in (said above)")
    lines = [f"{put} of the {len(files)} files {'is' if put == 1 else 'are'} waiting to go in "
             f"(Apply All Changes writes them)."]
    if refused:
        lines.append("Not put in:\n" + "\n".join(f"- {r}" for r in refused))
    messagebox.showinfo("Import from a file", "\n\n".join(lines), parent=app)
    if last is not None:                # the window shows where they went
        _reveal(app, target, before, ready[-1][1].kind, show=into is None)
    return last


def ask_name(app, prompt: str, current: str, title: str = "Rename") -> str | None:
    return messagebox.askstring(title, prompt, initialvalue=current, parent=app)


def rename_asset(app, copy) -> None:
    # why, before a name is typed
    if _shown_old(app) or not _ready(app, [copy.place], title="Rename"):
        return
    name = ask_name(app, "New name:", copy.asset.name)
    if name is not None:
        snap = app.snapshot
        shown = present.shown_name(copy, snap.data) if snap is not None else ""
        run_edit(app, copy.place, lambda root: edits.rename(root, copy.asset, name, shown=shown))


def take_look(app, copy) -> None:
    """Give a ship the look of another ship of its model: in its save, or in another save
    (that save is only read)."""
    # why, before any question
    if _shown_old(app) or not _ready(app, [copy.place], title="Take the look of another ship"):
        return
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, copy.place))
        donors = copies.look_donors(root, copy.asset)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Take the look of another ship",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return
    snap = app.snapshot
    elsewhere = [c for c in snap.index.copies if c.place != copy.place and c.asset.kind == "ship"
                 and c.asset.model and c.asset.model == copy.asset.model] if snap else []
    if not donors and not elsewhere:
        messagebox.showinfo("Take the look of another ship",
                            "No other ship of this model is in your saves.", parent=app)
        return
    # the names the Assets page shows (never "#<n>")
    data = snap.data if snap is not None else None
    here = {(c.asset.context, c.asset.index): c for c in (snap.index.copies if snap else ())
            if c.place == copy.place and c.asset.kind == "ship"}

    def shown(asset, found) -> str:
        return (present.shown_name(found, data) if found is not None else "") or asset.name \
            or "a ship"
    names = [shown(d, here.get((d.context, d.index))) for d in donors] + [
        f"{shown(c.asset, c)}  ({snap.save_label(c.place, c.save_name)})" for c in elsewhere]
    picked = choose(app, app, "Take the look of which ship?", names,
                    title="Take the look of another ship", ok="Take this look")
    made = present.generated_name(copy, data) if not copy.asset.name else ""
    if picked is None:
        return
    if picked < len(donors):
        donor = donors[picked]
        run_edit(app, copy.place, lambda target: _named(
            app, copy, _donor_named(copies.take_look(target, copy.asset, donor, name=made),
                                    names[picked])), title="Take the look of another ship")
        return
    other = elsewhere[picked - len(donors)]
    try:
        reason = writer.source_readiness(_member_now(app, other.place),
                                         app.settings.game_data_dir())
        if reason:
            messagebox.showinfo("Take the look of another ship", reason, parent=app)
            return
        source = busy(app, "Reading the save...", lambda: _root_now(app, store, other.place))
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Take the look of another ship",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return
    name = other.save_name or snap.save_label(other.place, "")
    run_edit(app, copy.place, lambda target: _named(app, copy, _donor_named(
        copies.take_look(target, copy.asset, other.asset, source=source, source_name=name, name=made),
        names[picked])), reads=(other.place,), title="Take the look of another ship")


def _donor_named(edit, shown: str):
    """``edit`` naming the ship whose look is taken as the list showed it."""
    label = shown.split("  (", 1)[0]
    if "the other ship" not in edit.what or not label:
        return edit
    return dataclasses.replace(edit, what=edit.what.replace("the other ship", f"'{label}'", 1))


def go_there(app, copy) -> None:
    """Go there (goto.py: "click a button and appear at that location"): the
    player of ``copy``'s save loads at its place, on foot on a planet or in a station; a place
    of either game, the player of the game the save loads."""
    if not _shown_old(app):             # its dot on Where you are
        live = getattr(app.snapshot, "live", None)
        saves = (live.others if copy.load == "other" else live.saves) if live is not None else ()
        facts = next((s.facts for s in saves if s.place == copy.place), None)
        context = (getattr(facts, "player", None) or {}).get("context", "base")
        data = app.snapshot.data if app.snapshot is not None else None
        run_edit(app, copy.place, lambda root: goto.go_there(
            root, goto.place_at(root, copy.asset.where), travel.active_context(root), data),
            marks=(goto.PLAYER_MARK.get(context, goto.PLAYER_MARK["base"]),), title="Go there")


def go_to_dig(app, place: Place, dig, part: str):
    """Go there to a dig the Terrain page lists (goto.to_dig): the player of the game the save
    loads arrives at it; held like any change, written by Apply All Changes."""
    if _shown_old(app):
        return None
    data = app.snapshot.data if app.snapshot is not None else None

    def build(root):
        context = travel.active_context(root)
        return goto.to_dig(root, dig, part, context, data)
    context = "base"
    live = getattr(app.snapshot, "live", None)
    facts = next((s.facts for s in (live.saves if live is not None else ())
                  if s.place == place), None)
    context = (getattr(facts, "player", None) or {}).get("context", context)
    return run_edit(app, place, build,
                    marks=(goto.PLAYER_MARK.get(context, goto.PLAYER_MARK["base"]),),
                    title="Go there")


def go_to_system(app, copy) -> None:
    """Go there on a visited system: the player of the game ``copy``'s save loads
    wakes in that system's station, as Get unstuck's trip to another system does."""
    if _shown_old(app) or copy.galaxy is None or not copy.asset.address:
        return
    data = app.snapshot.data if app.snapshot is not None else None
    galaxy, system = travel.from_address(copy.asset.address)
    name = present.shown_name(copy, data)
    destination = travel.Destination(f"the system '{name}'" if name else "that system", galaxy,
                                     system)
    inferred = bool((copy.asset.facts or {}).get("inferred"))     # asked first
    run_edit(app, copy.place, lambda root: goto.to_system(
        root, destination, travel.active_context(root), data, inferred),
        marks=(goto.PLAYER_MARK.get(copy.asset.context, goto.PLAYER_MARK["base"]),),
        title="Go there")


def forget_location(app, copy) -> None:
    if not _shown_old(app):
        _forget_location(app, copy)


def _forget_location(app, copy) -> held.Change | None:
    return run_edit(app, copy.place, lambda root: edits.forget_location(root, copy.asset))


def _list_order(chosen: list) -> list:
    """``chosen`` with the later entry of each list first: taking one out moves every later
    one of its list up, so one taken from the end first leaves each earlier one where the
    window showed it (as :func:`_later_first`, by the entry's place in its list)."""
    def key(c):
        where = tuple(c.asset.where or ())
        at = where[-1] if where and isinstance(where[-1], int) else -1
        return (str(c.place), tuple(map(str, where[:-1])), -at)
    return sorted(chosen, key=key)


def forget_locations(app, chosen: list) -> int:
    """Take every saved location of ``chosen`` off the teleporter's list,
    each its own held change, as Take off the teleporter's list takes one (no
    question, as there); how many were held."""
    if _shown_old(app) or not _places_ready(app, chosen, "Take off the teleporter's list"):
        return 0
    held_ = sum(1 for copy in _list_order(chosen) if _forget_location(app, copy) is not None)
    app.set_status(f"{held_} of the {len(chosen)} selected taken off the teleporter's list "
                   f"(waiting: Apply All Changes writes them).")
    return held_


def delete_ship(app, copy) -> None:
    """Delete ``copy``'s ship or corvette from its slot, as the Ship slots page does
    (shipslots.delete: refusals and the question are its own: on every
    page whose menu has it). Named as Savecraft shows it."""
    if _shown_old(app):
        return
    _delete_ship(app, copy)


def _delete_ship(app, copy, *, quiet: bool = False) -> held.Change | None:
    """Hold the delete of ``copy``'s ship; ``quiet``: without its own question, one asked for
    several at once (:func:`delete_many`)."""
    from .. import shipslots
    a = copy.asset
    snap = getattr(app, "snapshot", None)
    shown = a.name or present.generated_name(copy, snap.data if snap is not None else None)

    def build(root):
        edit = shipslots.delete(root, a.index, a.context, name_of=lambda _card: shown)
        return _quiet(edit) if quiet else edit
    return run_edit(app, copy.place, build, marks=(a.where,), title="Delete ship")


def restore_authentication(app, copy) -> held.Change | None:
    """Restore the authentication of ``copy``'s ship: its look entry emptied of the Fabricator
    parts left there (authentication.restore: the refusals and
    the question naming what changes are its own). Named as Savecraft shows it."""
    if _shown_old(app):
        return None
    from .. import authentication
    a = copy.asset
    snap = getattr(app, "snapshot", None)
    data = snap.data if snap is not None else None
    shown = a.name or present.generated_name(copy, data)

    def build(root):
        return authentication.restore(root, a.index, a.context, name_of=lambda _card: shown,
                                      data=data)
    return run_edit(app, copy.place, build, marks=(a.where,), title="Restore authentication")


def remove_placed(app, copy) -> None:
    """Remove the save beacon, save point or Geobay ``copy`` placed outside a base (need 52;
    the game's data: its entry, nothing else). A beacon or a save point is asked about
    here; a Geobay's question comes with the edit (its exocraft stays)."""
    if _shown_old(app):
        return
    from .. import placed
    from ..goto import GEOBAY_EXOCRAFT
    a = copy.asset
    if a.model not in GEOBAY_EXOCRAFT:
        stamp = (a.facts or {}).get("placed") if isinstance(a.facts, dict) else None
        when = f" (placed {time.strftime('%Y-%m-%d %H:%M', time.localtime(stamp))})" \
            if isinstance(stamp, int) else ""
        if not messagebox.askyesno("Remove", f"Remove this {placed.what_of(a.model)}{when}? Its "
                                   "place on the planet is freed.", parent=app,
                                   yes="Remove it", no="Keep it"):
            return
    _remove_placed(app, copy)


def _remove_placed(app, copy, *, quiet: bool = False) -> held.Change | None:
    """Hold the removal of ``copy`` placed outside a base; ``quiet``: without a Geobay's own
    question, one asked for several at once (:func:`remove_placed_many`)."""
    from .. import placed
    a = copy.asset

    def build(root):
        edit = placed.remove(root, a)
        return _quiet(edit) if quiet else edit
    # no mark of its place: what moves up into it was not touched; its own
    # struck-through row is marked by the removal
    return run_edit(app, copy.place, build)


def remove_placed_many(app, chosen: list) -> int:
    """Remove every save beacon, save point and Geobay of ``chosen`` after one question for all,
    each its own held change, as Remove... removes one
    (:func:`_remove_placed`), the later of each list first; how many were held."""
    from ..goto import GEOBAY_EXOCRAFT
    if _shown_old(app) or not _places_ready(app, chosen, "Remove"):
        return 0
    n = len(chosen)
    geobays = any(c.asset.model in GEOBAY_EXOCRAFT for c in chosen)
    if not messagebox.askyesno(
            "Remove", f"Remove the {n} selected? Their places on the planets are freed."
                      + (" A Geobay's exocraft stays yours and can still be summoned from "
                         "another Geobay." if geobays else ""), parent=app,
                               yes="Remove them", no="Keep them"):
        return 0
    held_ = sum(1 for copy in _list_order(chosen)
                if _remove_placed(app, copy, quiet=True) is not None)
    app.set_status(f"{held_} of the {n} selected removed (waiting: Apply All Changes writes "
                   f"them).")
    return held_


def make_current(app, copy) -> None:
    if not _shown_old(app):
        run_edit(app, copy.place, lambda root: _named(app, copy, edits.make_current(root, copy.asset)),
                 marks=(copy.asset.where,))


def rename_save(app, place: Place, current: str) -> None:
    # why, before a name is typed
    if _shown_old(app) or not _ready(app, [place], title="Rename save"):
        return
    name = ask_name(app, "New name for the save:", current, "Rename save")
    if name is not None:
        run_edit(app, place, lambda root: edits.rename_save(root, name))


def get_unstuck(app, place: Place) -> api.WriteResult | None:
    """Have the player of a save wake up in a space station: of the system they are in, or
    of their freighter's, a base's or a saved location's system (Get unstuck)."""
    # why, before the question
    if _working(app) or not _ready(app, [place], title="Get unstuck"):
        return None
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        context = travel.active_context(root)       # the one the game loads
        places = travel.destinations(root, context)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Get unstuck",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    picked = choose(app, app, "Wake up in which space station?", [d.label for d in places],
                    extra=ANOTHER_SYSTEM, title="Get unstuck", ok="Wake up there")
    if picked is None:
        return None
    if picked == len(places):               # one the user enters (need 38)
        asked = ask_system(app, travel.here(root, context))
        if asked is None:
            return None
        destination = travel.entered(*asked)
    else:
        destination = places[picked]
    data = app.snapshot.data if app.snapshot is not None else None
    return run_edit(app, place, lambda target: travel.wake_in_station(target, destination, context,
                                                                      data),
                    marks=(goto.PLAYER_MARK.get(context, goto.PLAYER_MARK["base"]),),
                    title="Get unstuck")


def go_to_planet(app, place: Place) -> held.Change | None:
    """Have the player of a save load in their ship above a latitude and longitude of a planet
    the user names by its portal glyphs (I want to go to Galaxy 251 and give
    portal glyphs and say, on that planet, I want to go to this and that longitude, latitude):
    :func:`goto.to_latlong`. Held as every change."""
    # why, before the question
    if _working(app) or not _ready(app, [place], title="Go to a planet"):
        return None
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        context = travel.active_context(root)       # the one the game loads
        here = travel.here(root, context)
        at = goto.player_latlong(root, context)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Go to a planet",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    asked = ask_planet(app, here, at)
    if asked is None:
        return None
    galaxy, system, planet, lat, lon, note = asked
    data = app.snapshot.data if app.snapshot is not None else None

    def build(target):
        edit = goto.to_latlong(target, galaxy, system, planet, lat, lon, context, data)
        return dataclasses.replace(edit, ask=f"{note} {edit.ask}") if note else edit
    return run_edit(app, place, build,
                    marks=(goto.PLAYER_MARK.get(context, goto.PLAYER_MARK["base"]),),
                    title="Go to a planet")


#: The Saves page's button.
GO_TO_PLANET = "Go to a planet..."


def galaxy_and_place(entry: ttk.Entry, galaxies: ttk.Combobox) -> None:
    """The galaxy box and the place typed under it agree: a place pasted or
    typed with its galaxy (a glyphs.had.sh link too) chooses that galaxy, a link kept as
    glyphs.had.sh writes the place ("3-00790156C220"); another galaxy chosen is written into
    the place typed (twelve glyphs; a signal booster's coordinates stay as they are)."""
    text = tk.StringVar(entry, value=entry.get())
    entry.configure(textvariable=text)
    entry._place_text = text                    # kept as long as its box
    busy = [False]

    def put(place: str) -> None:
        busy[0] = True
        try:
            text.set(place)
            entry.icursor("end")
        finally:
            busy[0] = False

    def typed(*_a) -> None:
        now = text.get()
        # a long paste is no place: looked through on every key, it froze the window
        if busy[0] or len(now) > travel.MAX_PLACE_TEXT:
            return
        galaxy = travel.galaxy_named(now)
        if galaxy is None:
            return
        if galaxies.current() != galaxy:
            galaxies.current(galaxy)
        if not re.match(r"\s*\d+-", now):       # a link, words around it: the place alone
            put(travel.with_galaxy(now, galaxy))

    def chosen(_e=None) -> None:
        place = travel.with_galaxy(text.get(), galaxies.current())
        if place is not None and place != text.get():
            put(place)

    text.trace_add("write", typed)
    galaxies.bind("<<ComboboxSelected>>", chosen, add="+")


def ask_planet(app, here: tuple | None, at: tuple[float, float] | None = None
               ) -> tuple[int, tuple[int, int, int, int], int, float, float, str] | None:
    """A planet and a spot on it the user enters: the galaxy, the portal glyphs (the first one
    the planet, moons counted; a glyphs.had.sh place gives its galaxy too) and the latitude and
    longitude as the game shows them; (galaxy, system, planet, latitude, longitude, a note to
    say first), or None. ``here``: where the player is now (:func:`travel.here`), ``at``: their
    latitude and longitude on its planet; its glyphs are filled in."""
    data = app.snapshot.data if getattr(app, "snapshot", None) is not None else None
    win = tk.Toplevel(app)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(app.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, "Go to a planet", frm)
    glyphs_now = ""
    if here is not None:
        galaxy, system, planet = here
        address = f"{travel.address_of(galaxy, system, planet or 1):X}"
        glyphs_now = present.portal_glyphs(address) if planet else ""
        where = f", at {goto.latlong_text(*at)} on planet {planet}" if at is not None else ""
        ttk.Label(frm, text=f"You are now in {present.galaxy_text(data, galaxy)}, portal glyphs "
                            f"{present.portal_glyphs(address)}{where}.", wraplength=460,
                  justify="left").pack(anchor="w", pady=(0, 10))
    names = [present.galaxy_text(data, g) for g in range(256)]
    ttk.Label(frm, text="Galaxy:").pack(anchor="w")
    galaxies = ttk.Combobox(frm, values=names, state="readonly", width=30)
    galaxies.current(here[0] if here is not None and 0 <= here[0] < 256 else 0)
    galaxies.pack(anchor="w", pady=(0, 8))
    ttk.Label(frm, text="Portal glyphs of the planet:").pack(anchor="w")
    entry = ttk.Entry(frm, width=40)
    entry.insert(0, glyphs_now)
    entry.pack(anchor="w", fill="x")
    galaxy_and_place(entry, galaxies)
    ttk.Label(frm, style="Muted.TLabel", wraplength=460, justify="left",
              text="Twelve glyphs as 0-9 and A-F, as glyphs.had.sh writes them "
                   "(2079 0156 C220), or a glyphs.had.sh link: its galaxy is chosen too. The "
                   "first glyph is the planet, its moons counted as a portal counts them."
              ).pack(anchor="w", pady=(4, 8))
    ttk.Label(frm, text="Latitude, longitude:").pack(anchor="w")
    spot = ttk.Entry(frm, width=24)
    spot.pack(anchor="w")
    ttk.Label(frm, style="Muted.TLabel", wraplength=460, justify="left",
              text="As the Analysis Visor shows them (+12.34, -56.78). You arrive in your ship "
                   "over that spot, as low as the ground the save knows there allows, and fly "
                   "down.").pack(anchor="w", pady=(4, 0))
    note = ttk.Label(frm, style="Danger.TLabel", wraplength=460, justify="left")
    note.pack(anchor="w", pady=(6, 0))
    picked: list = []

    def go(_e=None) -> None:
        try:
            galaxy, system, planet, said = travel.parse_planet(entry.get())
            lat, lon = goto.parse_latlong(spot.get())
        except ValueError as exc:
            note.configure(text=str(exc))
            return
        if galaxy is not None:
            galaxies.current(galaxy)
        galaxy = galaxies.current()
        bodies = systemgen.planet_positions(travel.address_of(galaxy, system))["bodies"]
        if planet > len(bodies):
            note.configure(text=f"That system has {len(bodies)} planets and moons: the first "
                                f"glyph {planet:X} names none of them.")
            return
        picked.append((galaxy, system, planet, lat, lon, said))
        win.destroy()

    row = ttk.Frame(frm)
    row.pack(fill="x", pady=(10, 0))
    ttk.Button(row, text="Travel", style="Accent.TButton", command=go).pack(side="right")
    ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    entry.bind("<Return>", go)
    spot.bind("<Return>", go)
    closes_on_escape(win)
    first = spot if glyphs_now else entry       # the glyphs of where they are: the spot next
    win.nametowidget(".").after_idle(lambda: first.winfo_exists() and first.focus_force())
    centre_over(win, app)
    win.grab_set()
    app.wait_window(win)
    return picked[0] if picked else None


#: Get unstuck's button for a system the user enters (need 38: for 0.0.1;
#: a button, not a line of the list).
ANOTHER_SYSTEM = "Another system..."


def ask_system(app, here: tuple | None) -> tuple[int, tuple[int, int, int, int]] | None:
    """A galaxy and a system the user enters: portal glyphs, a signal booster's coordinates, or
    a glyphs.had.sh place (its galaxy too); (galaxy, system), or None. ``here``: where the
    player is now (:func:`travel.here`), shown as glyphs and coordinates, its galaxy the one
    offered (need 38: "Also show where the player is now, as glyphs")."""
    data = app.snapshot.data if getattr(app, "snapshot", None) is not None else None
    win = tk.Toplevel(app)
    win.title(TITLE)
    win.configure(background=app.p["bg"])
    win.transient(app.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, "Choose a system", frm)
    if here is not None:
        galaxy, system, planet = here
        at = f"{travel.address_of(galaxy, system, planet):X}"
        ttk.Label(frm, text=f"You are now in {present.galaxy_text(data, galaxy)}, portal glyphs "
                            f"{present.portal_glyphs(at)} (coordinates {present.coordinates(at)})."
                  ).pack(anchor="w", pady=(0, 10))
    names = [present.galaxy_text(data, g) for g in range(256)]
    ttk.Label(frm, text="Galaxy:").pack(anchor="w")
    galaxies = ttk.Combobox(frm, values=names, state="readonly", width=30)
    galaxies.current(here[0] if here is not None and 0 <= here[0] < 256 else 0)
    galaxies.pack(anchor="w", pady=(0, 8))
    ttk.Label(frm, text="Portal glyphs or coordinates:").pack(anchor="w")
    entry = ttk.Entry(frm, width=40)
    entry.pack(anchor="w", fill="x")
    galaxy_and_place(entry, galaxies)
    hint = ttk.Label(frm, style="Muted.TLabel", wraplength=px(frm, 360), justify="left",
                     text="Twelve glyphs as 0-9 and A-F, as glyphs.had.sh writes them "
                          "(1079 0156 C220), a glyphs.had.sh link (its galaxy is chosen too), or "
                          "a signal booster's coordinates (0A1F:0080:0D6B:0079). You wake up in "
                          "that system's space station.")
    hint.pack(anchor="w", pady=(4, 0))
    note = ttk.Label(frm, style="Danger.TLabel", wraplength=px(frm, 360), justify="left")
    note.pack(anchor="w", pady=(6, 0))
    # the window's width, not a narrow column under a wide first line (widen
    # the note to the dialog's width)
    for words in (hint, note):
        wrap_to(words, frm, pad=px(frm, 32), floor=px(frm, 360))
    picked: list = []

    def go(_e=None) -> None:
        try:
            galaxy, system = travel.parse_place(entry.get())
        except ValueError as exc:
            note.configure(text=str(exc))
            return
        if galaxy is not None:
            galaxies.current(galaxy)
        picked.append((galaxies.current(), system))
        win.destroy()

    row = ttk.Frame(frm)
    row.pack(fill="x", pady=(10, 0))
    ttk.Button(row, text="Travel", style="Accent.TButton", command=go).pack(side="right")
    ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    entry.bind("<Return>", go)
    closes_on_escape(win)
    win.nametowidget(".").after_idle(lambda: entry.winfo_exists() and entry.focus_force())
    centre_over(win, app)
    win.grab_set()
    app.wait_window(win)
    return picked[0] if picked else None


def _quiet(edit: edits.Edit) -> edits.Edit:
    """``edit`` without its own question: one was asked for several saves at once."""
    return edits.Edit(edit.what, edit.changes)


EGG_CHOICES = ("Give each its egg item back (in the exosuit, the freighter or a storage "
               "container)", "Empty their egg slots (those eggs are gone)", "Leave them")


def tech_names(app):
    """A technology's id -> the name the game shows, from the game data; None for one it
    does not name (the question then says the id)."""
    data = app.snapshot.data if app.snapshot is not None else None
    if data is None:
        return None

    def name(tid: str) -> str | None:
        try:
            found = data.item(tid, "Technology")
        except (OSError, ValueError):             # GameDataError too
            return None
        return found.name if found is not None and found.name and found.name != tid else None
    return name


def learn_from(app, place: Place | list[Place]) -> held.Change | None:
    """Teach the save at ``place`` what another of the user's saves knows and it lacks, of
    the kinds the user ticks (knowledge.py: technologies, products, base parts, refiner
    recipes, portal glyphs, words: "Maybe split into categories?"), each game
    the one its save loads. The other save is only read. Several saves at once (job 18): one
    window for all of them, each its own change."""
    places = place if isinstance(place, list) else [place]
    place = places[0]
    # why, before any question
    if _working(app) or not _may_change(app, places, "Learn from another save"):
        return None
    snap = app.snapshot
    sources = [s for s in snap.live.saves if s.place not in places] if snap else []
    if not sources:
        messagebox.showinfo("Learn from another save",
                            "There is no other save to learn from.", parent=app)
        return None
    names = [snap.picker_label_of(s) for s in sources]       # with its game release
    every = len(sources) > 1
    picked = choose(app, app, "Learn what which save knows?",
                    ([f"All my other saves ({len(sources)})"] if every else []) + names,
                    why=([""] if every else []) + _source_whys(app, sources),
                    sortable=True, fixed=1 if every else 0, title="Learn from another save",
                    ok="Learn from this save")
    if picked is None:
        return None
    part = knowledge.part_test(snap.data)
    if every and picked == 0:
        return _learn_from_all(app, sources, places, part)
    other = sources[picked - 1 if every else picked]
    store = app.held
    try:
        member = _member_now(app, other.place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Learn from another save", reason, parent=app)
            return None
        source = busy(app, "Reading the save...", lambda: _root_now(app, store, other.place))
        targets = [(p, busy(app, "Reading the saves..." if len(places) > 1 else
                            "Reading the save...", lambda q=p: _root_now(app, store, q)))
                   for p in places]
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Learn from another save",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    name = other.member.save_name or snap.save_label(other.place, "")
    there = travel.active_context(source)
    if len(places) > 1:
        return _learn_many(app, other, name, source, targets, part)
    target = targets[0][1]
    here = travel.active_context(target)
    data = snap.data
    counts, story_counts = _learn_counts(
        lambda rules: knowledge.news(source, target, context=here, source_context=there,
                                     part=part, rules=rules), target, here, data)
    if not counts and not story_counts:
        kept = knowledge.rules_for(target, here, data) is not None and knowledge.news(
            source, target, context=here, source_context=there, part=part)
        season = knowledge.season_kept(source, target, context=here, source_context=there)
        messagebox.showinfo("Learn from another save", KEPT_FOR_STORY if kept else
                            SEASON_KEPT if season else
                            "This save knows everything that save knows already.",
                            parent=app)
        return None
    # warned only from a main game (the game's data: none from one expedition to another)
    chosen = choose_kinds(app, [counts], total=1, split=part is not None,
                          question=f"What should this save learn from '{name}'?",
                          expedition=_expedition_head([here]) if there == "base" else "",
                          **_story_offer([story_counts], [counts]))
    if not chosen:
        return None
    story = learning.STORY in chosen
    chosen = chosen - {learning.STORY}
    return run_edit(app, place, lambda root: _quiet(knowledge.learn_from(
        source, root, name, context=here, source_context=there, only=chosen, part=part,
        rules=knowledge.rules_for(root, here, data, story=story))),
        reads=(other.place,), title="Learn from another save")


@batched
def _learn_from_all(app, sources: list, places: list[Place], part) -> held.Change | None:
    """Teach each save at ``places`` what any of ``sources`` knows, of the kinds ticked, one
    change for each. A source of another game version, or one that cannot be read now, is
    left out, and the window says so."""
    if not one_platform(app, places):
        return None
    store, ready, older, unreadable, reasons = app.held, [], 0, 0, []
    for s in sources:
        try:
            member = _member_now(app, s.place)
            reason = _source_readiness(app, member)
            if reason:
                reasons.append(reason)
                # one whose meta cannot be read now is not "of another version"
                if member is None or not member.valid or member.info is None:
                    unreadable += 1
                else:
                    older += 1
                continue
            root = busy(app, "Reading the saves...", lambda p=s.place: _root_now(app, store, p))
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError):
            unreadable += 1                 # one save that cannot be read stops no other
            continue
        ready.append((s.place, root, travel.active_context(root)))
    if not ready:
        # the first reason as it is ("choose the game data", "load it in the game"...), never
        # a guess
        messagebox.showinfo("Learn from another save",
                            "None of the other saves can be learned from now"
                                   + (f": {reasons[0]}" if reasons else ": none can be read."),
                            parent=app)
        return None
    if app.settings.game_data_dir() is None:
        older = 0                               # nothing is "of another version" without it
    note = _left_out(older, unreadable)
    reads = tuple(p for p, _root, _context in ready)
    known = [(r, c) for _p, r, c in ready]

    data = app.snapshot.data if app.snapshot is not None else None

    def learn(root: dict, chosen: set[str], story: bool) -> edits.Edit:
        context = travel.active_context(root)
        return knowledge.learn_from_all(known, root, context=context, only=chosen, part=part,
                                        rules=knowledge.rules_for(root, context, data,
                                                                  story=story))

    def counts_of(root: dict) -> tuple[dict[str, int], dict[str, int] | None]:
        context = travel.active_context(root)
        rules = knowledge.rules_for(root, context, data)
        if rules is None:
            return knowledge.news_all(known, root, context=context, part=part), None
        return knowledge.news_all_both(known, root, rules,
                                       knowledge.rules_for(root, context, data, story=True),
                                       context=context, part=part)
    many = len(places) > 1
    if many and _none_changeable(app, places, "Learn from another save"):
        return None
    ok = _changeable(app, places) if many else places
    skipped = _skipped(app, places, ok) if many else ""
    found, games, season = [], [], False
    for p in ok:
        try:
            root = busy(app, "Reading the saves...", lambda q=p: _root_now(app, store, q))
            counts = busy(app, "Reading the saves...", lambda r=root: counts_of(r))
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            if not many:
                messagebox.showinfo("Learn from another save",
                                    f"That save cannot be read now: {why(exc)}",
                                    parent=app)
                return None
            continue                                # unreadable now: no change for it
        if counts[0] or counts[1]:
            found.append((p, counts[0], counts[1]))
            games.append(travel.active_context(root))
        elif not many:          # the expedition's own left out, said so
            here = travel.active_context(root)
            season = any(knowledge.season_kept(r, root, context=here, source_context=c)
                         for r, c in known)
    notes = "\n\n".join(t for t in (note, skipped) if t)
    if not found:
        said = ("None of the saves that may be changed has anything to learn from the other "
                "saves now." if many else SEASON_KEPT if season else
                "This save knows everything those saves know already.")
        messagebox.showinfo("Learn from another save",
                            said + (f"\n\n{notes}" if notes else ""), parent=app)
        return None
    question = (f"What should the {len(places)} saves learn from your other saves?" if many
                else "What should this save learn from your other saves?")
    # warned only when one of the saves learned from plays its main game (the game's data)
    mains = any(c == "base" for _r, c in known)
    chosen = choose_kinds(app, [c for _p, c, _s in found], total=len(places), question=question,
                          note=notes, split=part is not None,
                          expedition=_expedition_head(games) if mains else "",
                          **_story_offer([s for _p, _c, s in found], [c for _p, c, _s in found]))
    if not chosen:
        return None
    story = learning.STORY in chosen
    chosen = chosen - {learning.STORY}
    last = None
    for p, counts, story_counts in found:
        if set(story_counts if story and story_counts else counts) & chosen:
            last = run_edit(app, p, lambda root: _quiet(learn(root, chosen, story)),
                            reads=reads, title="Learn from another save") or last
    if note:
        app.set_status(note)
    return last


@batched
def _learn_many(app, other, name: str, source: dict, targets: list, part) -> held.Change | None:
    there = travel.active_context(source)
    places = [p for p, _root in targets]

    if not one_platform(app, places) \
            or _none_changeable(app, places, "Learn from another save"):
        return None
    ok = set(_changeable(app, places))
    skipped = _skipped(app, places, ok)
    data = app.snapshot.data if app.snapshot is not None else None

    def counts_of(root: dict) -> tuple[dict[str, int], dict[str, int] | None]:
        context = travel.active_context(root)
        return _learn_counts(lambda rules: knowledge.news(
            source, root, context=context, source_context=there, part=part, rules=rules),
            root, context, data)
    found = [(p, c, s) for p, (c, s) in ((p, counts_of(root)) for p, root in targets
                                         if p in ok) if c or s]
    roots = dict(targets)
    games = [travel.active_context(roots[p]) for p, _c, _s in found]
    if not found:
        messagebox.showinfo("Learn from another save",
                            "None of the saves that may be changed has anything to learn "
                                   "from that save." + (f"\n\n{skipped}" if skipped else ""),
                            parent=app)
        return None
    chosen = choose_kinds(app, [c for _p, c, _s in found], total=len(targets), note=skipped,
                          question=f"What should the {len(targets)} saves learn from '{name}'?",
                          split=part is not None,
                          expedition=_expedition_head(games) if there == "base" else "",
                          **_story_offer([s for _p, _c, s in found], [c for _p, c, _s in found]))
    if not chosen:
        return None
    story = learning.STORY in chosen
    chosen = chosen - {learning.STORY}
    last = None
    for place, counts, story_counts in found:
        if set(story_counts if story and story_counts else counts) & chosen:
            last = run_edit(app, place, lambda root: _quiet(knowledge.learn_from(
                source, root, name, context=travel.active_context(root), source_context=there,
                only=chosen, part=part, rules=knowledge.rules_for(
                    root, travel.active_context(root), data, story=story))),
                reads=(other.place,), title="Learn from another save") or last
    return last


def _expedition_head(games: list[str]) -> str:
    """The Learn window's warning's first line when a save that learns plays an expedition
    (``games``: the game each learns into: "a warning before,
    not a refusal"); "" when none does. Asked only when it learns from a main game (the game's data
     4): the callers give "" for an expedition learning from an expedition."""
    n = games.count("expedition")
    if not n:
        return ""
    if len(games) == 1:
        return knowledge.EXPEDITION_HEAD
    return f"Learning into an expedition ({n} of the {len(games)} saves play one):"


#: Said when what is left to learn is all kept back for the save's story.
KEPT_FOR_STORY = ("Nothing it may learn now: what that save knows and this one lacks is kept "
                  "back for this save's story missions, until they are done.")
#: Said when what is left to learn is all the expedition's own (the Unlocks
#: page's rewards.SEASON_LEFT_OUT).
SEASON_KEPT = ("Nothing it may learn now: what this expedition lacks is what its milestones ask "
               "you to learn, or what it forgets on every load, and Savecraft leaves those out.")


def _learn_counts(news, root: dict, context: str, data
                  ) -> tuple[dict[str, int], dict[str, int] | None]:
    """What a save would learn as Learn all would teach it, and with story items too
    (None without the game data that tells them apart): ``news`` counts by the rules given."""
    rules = knowledge.rules_for(root, context, data)
    if rules is None:
        return news(None), None
    return news(rules), news(knowledge.rules_for(root, context, data, story=True))


def _story_offer(story_counts: list, counts: list) -> dict:
    """The Learn window's "Story items too" tick, when story items would teach more."""
    if any(s is None for s in story_counts) or story_counts == counts:
        return {}
    return {"story_counts": story_counts}


LOOK_CHOICES = ("The look the player wears", "The look and the six saved outfits with their names",
                "The freighter's look (a freighter of the same kind only)", "The skiff's look")
_VEHICLE_CHOICE = {2: "freighter", 3: "skiff"}


@batched
def take_player_look(app, place: Place | list[Place]) -> held.Change | None:
    """Give the save at ``place``'s player the look another save's player wears, and when
    asked the saved outfits too; or its freighter's or skiff's look (appearance.py), each
    game the one its save loads. The other save is only read. Several saves at once (job
    18): one question for all of them, each its own change."""
    places = place if isinstance(place, list) else [place]
    place = places[0]
    # why, before any question
    if _working(app) or not _may_change(app, places, "Take the player's look"):
        return None
    snap = app.snapshot
    sources = [s for s in snap.live.saves if s.place not in places] if snap else []
    if not sources:
        messagebox.showinfo("Take the player's look",
                            "There is no other save to take a look from.", parent=app)
        return None
    picked = choose(app, app, "Take the look of which save?",
                    [snap.picker_label_of(s) for s in sources],   # its game release
                    why=_source_whys(app, sources), sortable=True, title="Take the player's look",
                    ok="Take this look")
    if picked is None:
        return None
    what = choose(app, app, "Take what?", list(LOOK_CHOICES), title="Take the player's look",
                  ok="Take this")
    if what is None:
        return None
    other, store = sources[picked], app.held
    try:
        member = _member_now(app, other.place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Take the player's look", reason, parent=app)
            return None
        source = busy(app, "Reading the save...", lambda: _root_now(app, store, other.place))
        targets = [(p, busy(app, "Reading the saves...", lambda q=p: _root_now(app, store, q)))
                   for p in places] if len(places) > 1 else []
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Take the player's look",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    name = other.member.save_name or snap.save_label(other.place, "")
    there = travel.active_context(source)

    def look(root: dict) -> edits.Edit:
        if what in _VEHICLE_CHOICE:
            return appearance.take_vehicle_look(source, root, name, _VEHICLE_CHOICE[what],
                                                context=travel.active_context(root),
                                                source_context=there)
        return appearance.take_look(source, root, name, outfits=what == 1,
                                    context=travel.active_context(root), source_context=there)
    if not targets:
        return run_edit(app, place, look, reads=(other.place,))
    if _none_changeable(app, [p for p, _root in targets], "Take the player's look"):
        return None
    todo, ok = [], set(_changeable(app, [p for p, _root in targets]))
    for p, root in targets:
        if p not in ok:
            continue                                # may not be changed now
        try:
            look(root)
            todo.append(p)
        except edits.EditError:
            pass                                    # alike already, or kept in another shape
    skipped = _skipped(app, [p for p, _root in targets], ok)
    if not todo:
        messagebox.showinfo("Take the player's look",
                            f"None of the saves that may be changed can take that look "
                                   f"of '{name}': each looks like that already, keeps it in "
                                   f"another shape, or (for a freighter) has another kind of "
                                   f"freighter." + (f"\n\n{skipped}" if skipped else ""),
                            parent=app)
        return None
    outfits = " and its saved outfits, in place of theirs" if what == 1 else ""
    taken = f"the {_VEHICLE_CHOICE[what]}'s look" if what in _VEHICLE_CHOICE else "the look"
    if not messagebox.askyesno("Take the player's look",
                               f"{len(todo)} of the {len(targets)} saves take {taken} "
                                      f"of '{name}'{outfits}."
                                      f"{chr(10) * 2 + skipped if skipped else ''}\n\nGo ahead?",
                               parent=app, yes="Take the look", no="Cancel"):
        return None
    last = None
    for p in todo:
        last = run_edit(app, p, lambda root: _quiet(look(root)), reads=(other.place,)) or last
    return last


def set_currencies(app, place: Place) -> None:
    """A small window with the three currencies of the main game, and of the expedition part
    beside them when the save keeps one; the ones changed are one held change together (S12: a
    dialog that changes several values together is one change, one undo)."""
    # why, before the window
    if _working(app) or not _ready(app, [place], title="Currencies"):
        return
    try:
        store = app.held
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        parts = ["base"] + (["expedition"] if edits.has_expedition(root) else [])
        now_of = {c: edits.currencies(root, c) for c in parts}
        now = now_of["base"]
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Currencies",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return
    win = tk.Toplevel(app)
    win.title(messagebox.window_title("Currencies"))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, "Currencies", frm)
    entries = {}                        # (context, currency) -> its box
    top = 0
    if len(parts) > 1:                  # a column each, headed
        for col, context in enumerate(parts, start=1):
            head = ttk.Label(frm, text="Main game" if context == "base" else "Expedition",
                             font=app.f["bold"])
            head.grid(row=0, column=col, padx=8, pady=(0, 4))
            if context == "expedition":
                from .itemactions import tip    # here: itemactions imports this module
                tip(head, EXPEDITION_CURRENCIES)
        top = 1
    for row, name in enumerate(now, start=top):
        ttk.Label(frm, text=name).grid(row=row, column=0, sticky="w", pady=3)
        for col, context in enumerate(parts, start=1):
            value = now_of[context][name]
            var = tk.StringVar(value="" if value is None else str(value))
            ttk.Entry(frm, textvariable=var, width=16).grid(row=row, column=col, padx=8, pady=3)
            entries[(context, name)] = var

    def changed(context: str, name: str) -> bool:
        was = now_of[context][name]
        return entries[(context, name)].get().strip().replace(",", "") != (
            "" if was is None else str(was))

    def apply() -> None:
        wanted: dict[str, dict[str, int]] = {}
        for (context, name), var in entries.items():
            if not changed(context, name):
                continue
            text = var.get().strip().replace(",", "")
            try:
                if not (text.isascii() and text.isdecimal()):
                    raise ValueError
                wanted.setdefault(context, {})[name] = int(text)
            except ValueError:
                part = "" if len(parts) == 1 else (
                    " (main game)" if context == "base" else " (expedition)")
                messagebox.showinfo("Currencies", f"{name}{part} must be a whole number.",
                                    parent=win)
                return
        win.destroy()
        if wanted:                      # one change for all of them: one undo puts all back
            run_edit(app, place, lambda r: edits.set_currencies_of(r, wanted))

    def collect() -> None:
        typed = any(changed(c, n) for c, n in entries)
        # its own change: amounts typed here are let go, after asking
        if typed and not messagebox.askyesno(
                "Collect all Quicksilver",
                "Collect all Quicksilver is a change of its own: the amounts typed here "
                       "are let go. Collect anyway?", parent=win,
                                             yes="Collect anyway", no="Cancel"):
            return
        win.destroy()
        collect_quicksilver(app, place)

    buttons = ttk.Frame(frm)
    buttons.grid(row=top + len(now), column=0, columnspan=1 + len(parts), sticky="e",
                 pady=(10, 0))
    change_btn = ttk.Button(buttons, text="Change", style="Accent.TButton", command=apply)
    change_btn.pack(side="right")
    win.change_btn = change_btn

    def refresh(*_a) -> None:
        """Change greyed while every amount is as the save has it (GGF 2026-12-29: greyed
        when it cannot do anything)."""
        try:
            change_btn.state(["!disabled"] if any(changed(c, n) for c, n in entries)
                             else ["disabled"])
        except tk.TclError:
            pass
    for var in entries.values():
        var.trace_add("write", refresh)
    refresh()
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    # "a button 'Collect all Quicksilver'": every other save's, into this one
    ttk.Button(buttons, text="Collect all Quicksilver", command=collect).pack(side="right",
                                                                              padx=(0, 12))
    closes_on_escape(win)           # as Cancel, before a click in it
    enter_answers(win, change_btn, win.destroy)     # Enter: Change, or close if nothing changed
    centre_over(win, app)


#: The tooltip of the Currencies window's expedition column.
EXPEDITION_CURRENCIES = ("This save also keeps an expedition part, with its own Units, Nanites "
                         "and Quicksilver: what the game shows while it plays the expedition. "
                         "Collect all Quicksilver works on the main game's.")


def collect_quicksilver(app, place: Place, others: list[Place] | None = None):
    """Collect all Quicksilver (A - collect it from all other saves into this
    one): the main game's Quicksilver of every other save of the same account (its folder: a
    GOG folder or another account is another player's) that may be changed now
    (``others``: those only) goes into the save at ``place``, as much as fits; one change of all
    of them, asked first with each save's amount; one Undo puts every save back. A save that
    cannot be read or changed now is left out, and the question says so."""
    if _working(app) or not _ready(app, [place], title="Collect all Quicksilver"):
        return None
    snap = getattr(app, "snapshot", None)
    if others is None:
        others = [s.place for s in (snap.live.saves if snap is not None else ())]
    same = [p for p in others if p.folder == place.folder and p.slot != place.slot]
    names = {s.place: s.member.save_name for s in (snap.live.saves if snap is not None else ())}

    def label(p) -> str:                # as the save lists show it, its slot's code too
        name = names.get(p) or ""
        return snap.save_label(p, name) if snap is not None else (name or f"slot {p.slot}")
    ok = _changeable(app, same)         # on the window's thread: it shows the busy pointer
    store = app.held

    def read() -> list:
        out = []
        for p in ok:
            try:
                root = _root_now(app, store, p)
                out.append((p, edits.currencies(root, "base").get("Quicksilver") or 0))
            except (OSError, ValueError, api.SaveDecodeError, edits.EditError):
                out.append((p, None))   # left out, and said
        return out
    held_qs = busy(app, "Reading the other saves...", read)
    unread = sum(1 for _p, qs in held_qs if qs is None)
    skipped = len(same) - len(ok) + unread
    left_out = "" if not skipped else (
        f"{skipped} save{'s' if skipped != 1 else ''} that cannot be read or changed now "
        f"{'are' if skipped != 1 else 'is'} left out.")
    giving = [(p, qs) for p, qs in held_qs if qs]
    if not giving:
        messagebox.showinfo("Collect all Quicksilver",
                            "No other save of this account that Savecraft may change now "
                                   "holds Quicksilver in its main game."
                            + (f" {left_out}" if left_out else ""), parent=app)
        return None

    def build(roots: dict) -> list:
        have = edits.currencies(roots[place], "base").get("Quicksilver") or 0
        now = [(p, edits.currencies(roots[p], "base").get("Quicksilver") or 0)
               for p, _qs in giving]
        total, taken = edits.collect(have, now)
        if not taken:
            raise edits.EditError("This save holds all the Quicksilver it can already.")
        got = total - have
        lines = "\n".join(f"  {label(p)}: {n:,}" for p, n in taken)
        left = dict(now)
        full = sum(left.values()) > got
        saves = f"{len(taken)} other save{'s' if len(taken) != 1 else ''}"
        # the main game's: a save on an expedition shows the expedition's
        ask = (f"Collect {got:,} Quicksilver from the main game of {saves} into the main game "
               f"of {label(place)}? It then holds {total:,}. Taken from:\n{lines}\n\n"
               + ("That is all this save can hold: the rest stays where it is.\n\n" if full
                  else "")
               + (f"{left_out}\n\n" if left_out else "")
               + "The Vault keeps every save as it was first, and Undo puts them all back.")
        # every save's record says where it went (one change, one wording)
        what = f"collect {got:,} Quicksilver from {saves} into {names.get(place) or label(place)}"
        target = edits.set_currency(roots[place], "base", "Quicksilver", total)
        out = [(place, edits.Edit(what, target.changes, ask))]
        for p, n in taken:
            source = edits.set_currency(roots[p], "base", "Quicksilver", left[p] - n)
            out.append((p, edits.Edit(f"give {n:,} Quicksilver to another save",
                                      source.changes)))
        return out

    places = [place] + [p for p, _qs in giving]
    store = app.held
    return _hold(app, places, lambda: writer.make_held_many(store, places, build))


def set_currencies_many(app, places: list[Place]) -> None:
    """Currencies for several saves at once (job 18): a window with the three currencies,
    empty; each amount typed is set in every save that may be changed (one change for each
    save, one question for all); an empty one keeps each save's own."""
    if _working(app) or not _may_change(app, places, "Currencies"):
        return
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(f"Currencies of {len(places)} saves (main game)"))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    messagebox.window_heading(win, app, "Currencies", frm)
    ttk.Label(frm, text="Leave one empty to keep each save's own.",
              style="Muted.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
    values = {}
    for row, name in enumerate(edits.CURRENCIES, 1):
        ttk.Label(frm, text=name).grid(row=row, column=0, sticky="w", pady=3)
        var = tk.StringVar(value="")
        ttk.Entry(frm, textvariable=var, width=16).grid(row=row, column=1, padx=8, pady=3)
        values[name] = var

    def apply() -> None:
        wanted = {}
        for name, var in values.items():
            text = var.get().strip().replace(",", "")
            if not text:
                continue
            try:                            # a very long number too
                if not (text.isascii() and text.isdecimal()):
                    raise ValueError
                wanted[name] = int(text)
            except ValueError:
                messagebox.showinfo("Currencies", f"{name} must be a whole number.", parent=win)
                return
        win.destroy()
        if wanted:
            currencies_for(app, places, wanted)

    buttons = ttk.Frame(frm)
    buttons.grid(row=len(values) + 1, column=0, columnspan=2, sticky="e", pady=(10, 0))
    ttk.Button(buttons, text="Change", style="Accent.TButton", command=apply).pack(side="right")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    closes_on_escape(win)           # as Cancel, before a click in it
    centre_over(win, app)


@batched
def currencies_for(app, places: list[Place], wanted: dict[str, int]) -> int:
    """Set ``wanted`` (currency -> amount) in every save of ``places`` that may be changed,
    after one question; one held change for each save. How many were held."""
    for name, amount in wanted.items():     # said once, before the question
        most = edits.CURRENCIES[name][1]
        if not 0 <= amount <= most:
            messagebox.showinfo("Currencies", f"{name} can be at most {most:,}.", parent=app)
            return 0
    if not one_platform(app, places):
        return 0
    ok = _changeable(app, places)
    skipped = _skipped(app, places, ok)
    if not ok:
        _ready(app, places, title="Currencies")
        return 0
    if not _older_first(app, ok):           # one question for all
        return 0
    said = ", ".join(f"{name} {amount:,}" for name, amount in wanted.items())
    # the main game's, as the one-save window: a save on an expedition shows the expedition's
    # in the game
    if not messagebox.askyesno("Currencies", f"Set {said} in the main game of {len(ok)} of the "
                                      f"{len(places)} saves? Each is its own change."
                                      f"{chr(10) * 2 + skipped if skipped else ''}",
                               parent=app, yes="Set them", no="Cancel"):
        return 0
    held_ = 0
    for place in ok:
        if run_edit(app, place, lambda r: _quiet(edits.set_currencies(r, "base", wanted))) \
                is not None:
            held_ += 1
    return held_


# --- a whole save's clip (saveclip): copied from one save, pasted into one or more -----------

#: The title of what copies and pastes a whole save's clip.
SAVE_COPY = f"Copy {saveclip.WHAT}"
SAVE_PASTE = f"Paste {saveclip.WHAT}"
SAVE_COPY_TO = f"Copy {saveclip.WHAT} to other saves..."


def _save_label(app, place: Place) -> str:
    snap = getattr(app, "snapshot", None)
    if snap is None:
        return f"slot {place.slot}"
    return snap.save_label(place, _save_name(snap, place))


def save_clip(app, place: Place):
    """The clip of the save at ``place`` as held now (saveclip.copy_save), or None (said in a
    box: it cannot be read, or holds nothing to copy)."""
    snap = getattr(app, "snapshot", None)
    if snap is None:
        return None
    store, data = app.held, snap.data
    row = next((r for r in snap.saves if r.place == place), None)
    base = row.base_version if row is not None else None
    label = _save_label(app, place)

    def work():
        return saveclip.copy_save(writer.root_seen(store, place), data, label, base,
                                  place=place)
    try:
        return busy(app, "Reading the save...", work)
    except edits.EditError as exc:
        messagebox.showinfo(SAVE_COPY, str(exc), parent=app)
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo(SAVE_COPY, f"That save cannot be read now: {why(exc)}", parent=app)
    return None


def copy_save_clip(app, place: Place):
    """The save at ``place``'s clip on the clipboard (said in the status line); the clip, or
    None."""
    if _working(app):
        return None
    clip = save_clip(app, place)
    if clip is not None:
        app.clipboard.copy(clip)
        app.set_status(f"Copied {clip.label}, from {clip.source}. "
                       + (f"{clip.note} " if clip.note else "")
                       + "Select saves on the Saves page and press Ctrl+V to paste it into them.")
    return clip


@batched
def paste_save_clip(app, clip, places: list[Place], title: str = SAVE_PASTE) -> int:
    """Paste the whole-save clip ``clip`` into every save of ``places``: one question for all,
    then one held change for each save (each undone on its own); a save that cannot take it
    (it may not be changed now, has it already, or cannot be read) is left out and named
    after. How many were held."""
    snap = getattr(app, "snapshot", None)
    data = snap.data if snap is not None else None
    if data is None:
        messagebox.showinfo(title, config.NO_GAME_DATA, parent=app)
        return 0
    if clip is None or clip.kind != saveclip.KIND:
        from .itemactions import CLIP_EMPTY
        app.set_status(f"Nothing pasted: {CLIP_EMPTY}." if clip is None else
                       f"Nothing pasted: the clipboard holds "
                       f"{clipboard.KIND_WORDS.get(clip.kind, clip.kind)}, not something "
                       "for whole saves.")
        return 0
    if _working(app) or not places:
        return 0
    reason = clipboard.readiness(clip, app.settings.game_data_dir())
    if reason:
        messagebox.showinfo(title, reason, parent=app)
        return 0
    if not one_platform(app, places):
        return 0
    ok = _changeable(app, places)
    left: list[tuple[Place, str]] = []
    for p in places:
        if p not in ok:
            try:
                no = writer.readiness(p, _member_now(app, p), app.settings.game_data_dir())
            except (OSError, ValueError) as exc:
                no = f"it cannot be read now ({why(exc)})"
            left.append((p, (no or "it cannot be changed now").rstrip(".")))
    store = app.held
    bases = {r.place: r.base_version for r in snap.saves}
    try:
        saveclip.check_clip(clip, data)     # once, not for each save (review 2 C3)
    except edits.EditError as exc:
        messagebox.showinfo(title, str(exc), parent=app)
        return 0

    def check() -> list:
        out, accounts = [], {}
        for p in ok:
            try:
                root = _root_now(app, store, p)
                saveclip.paste(clip, root, data, bases.get(p), checked=True)
            except edits.EditError as exc:
                out.append((p, _left_words(str(exc)), False))
                continue
            except (OSError, ValueError, api.SaveDecodeError) as exc:
                out.append((p, f"it cannot be read now ({why(exc)})", False))
                continue
            if p.folder not in accounts:
                accounts[p.folder] = _special_ids(p.folder)
            out.append((p, "", saveclip.icon_locked(clip, root, data, accounts[p.folder])))
        return out
    fits, locked = [], []
    for p, no, lock in busy(app, "Reading the saves...", check):
        if no:
            left.append((p, no))
        else:
            fits.append(p)
            if lock is not False:
                locked.append((p, lock))
    if not fits:
        _say_left_out(app, title, left, none=True)
        return 0
    if not _older_first(app, fits):         # one question for all
        return 0
    n = len(fits)
    saves = "this save" if n == 1 else f"these {n} saves"
    names = "\n".join(f"  {_save_label(app, p)}" for p in fits)
    lock_words = ""
    if locked:
        sure = [p for p, lock in locked if lock]
        lock_words = ("\n\n" + saveclip.LOCKED_WORDS + (
            f" Its unlock is not held in: {', '.join(_save_label(app, p) for p in sure)}."
            if sure else "")
            + (" Whether the other saves' accounts hold it cannot be read." if
               len(sure) < len(locked) else ""))
    if not messagebox.askyesno(
            title, f"Paste {clip.label} (from {clip.source}) into {saves}?\n{names}\n\n"
                   f"{saveclip.WHERE} Each save is its own change, undone on its own. "
                   f"{TITLE_NOT_UNLOCKED}{lock_words}"
                   + (f"\n\n{len(left)} selected save{'s' if len(left) != 1 else ''} "
                      f"cannot take it and {'are' if len(left) != 1 else 'is'} left out "
                      "(named after this)." if left else ""),
            parent=app, yes="Paste", no="Cancel"):
        return 0
    held_ = 0
    source = getattr(clip, "place", None)
    for p in fits:
        # made from the source as held, as every other paste: undo there reaches it (C2)
        reads = (source,) if source is not None and source != p else ()
        if run_edit(app, p, lambda r, p=p: _quiet(saveclip.paste(clip, r, data, bases.get(p),
                                                                  checked=True)),
                    reads=reads, title=title) is not None:
            held_ += 1
        else:
            left.append((p, "it was not changed"))
    if left:
        _say_left_out(app, title, left)
    return held_


#: A title pasted is used in each save, not unlocked for its account (titles.py); what the
#: game does with them is from its data and code.
TITLE_NOT_UNLOCKED = ("Nothing is unlocked for an account: the game keeps and shows a title or "
                      "banner icon it has not unlocked. How the banner looks in the game is "
                      "not yet tried there.")


def _left_words(said: str) -> str:
    """saveclip's refusal as a list of saves left out says it: "it has this ... already"."""
    if said == f"This save has this {saveclip.WHAT} already.":
        return saveclip.HAS_IT
    if said.startswith("Not pasted: "):
        said = said[len("Not pasted: "):]
    return said.rstrip(".")


def _special_ids(folder) -> set[str] | None:
    """The ids of the account's UnlockedSpecials of the save folder ``folder``; None when its
    account data cannot be read."""
    try:
        account = api.read_account(folder)
    except (OSError, ValueError, api.SaveDecodeError):
        return None
    if account is None:
        return None
    settings = api.get(account, "UserSettingsData")
    return {v.lstrip("^") for v in api.items(settings, rewards.SPECIALS_UNLOCKED)
            if isinstance(v, str)}


def _say_left_out(app, title: str, left: list, *, none: bool = False) -> None:
    """Name each save ``left`` out ((place, why)), in one box."""
    lines = "\n".join(f"  {_save_label(app, p)}: {no}" for p, no in left)
    head = ("No selected save can take it:" if none else
            f"{len(left)} save{'s' if len(left) != 1 else ''} left out:")
    messagebox.showinfo(title, f"{head}\n{lines}", parent=app)


def copy_save_to(app, place: Place) -> int:
    """Copy title and banner to other saves...: the save at ``place``'s clip, pasted into the
    other saves picked in a list (Ctrl+click and Shift+click pick several), as Ctrl+V pastes
    it into the saves selected (:func:`paste_save_clip`). The clipboard is left as it is.
    How many were held."""
    if _working(app):
        return 0
    clip = save_clip(app, place)
    if clip is None:
        return 0
    choices = save_choices(app, leave_out=(place,))
    if not choices:
        messagebox.showinfo(SAVE_COPY_TO, "There is no other save to copy it into.", parent=app)
        return 0
    picks = choose_many(app, app, f"Copy {clip.label} into which saves?",
                        [c[1] for c in choices], lambda sel: bool(sel),
                        why=[c[2] for c in choices], title=SAVE_COPY_TO, ok="Copy into them",
                        refused="Select one save or more.",
                        note=f"From {clip.source}. Ctrl+click or Shift+click picks several. "
                             f"{saveclip.WHERE}")
    if not picks:
        return 0
    return paste_save_clip(app, clip, [choices[i][0].place for i in picks], title=SAVE_COPY_TO)


def undo_change(app, change: dict) -> api.WriteResult | None:
    """Put back what one of Savecraft's changes replaced (the newest one of its save only)."""
    if _working(app):
        return None
    with globals()["change"](app):
        return _undo_change(app, change)


def _undo_change(app, change: dict) -> api.WriteResult | None:
    if app.held:
        messagebox.showinfo("Undo", "Changes not applied yet wait: apply them or take them back "
                                   "first, then undo what was applied before.", parent=app)
        return None
    if not settle_storage(app, "Undo"):     # its storage part first
        return None
    reason = writer.undo_readiness(change)
    if reason:
        messagebox.showinfo("Undo", reason, parent=app)
        return None
    if not messagebox.askyesno("Undo", f"Undo \"{change['what']}\"?", parent=app,
                               yes="Undo it", no="Keep it"):
        return None
    if change.get("unlock") is not None:        # an account's unlock
        return _undo_unlock(app, change)
    vault_root, folders = app.vault_root, app.folders

    def prepared():
        return busy(app, "Reading the saves...", lambda: writer.prepare_undo(
            change, vault_root=vault_root, live_dirs=folders))
    try:
        try:
            session, plan = prepared()
        except writer.Interrupted as stopped:
            if not settle(app, stopped):
                return None
            session, plan = prepared()
        if plan.blocked:
            messagebox.showinfo("Undo", scrub("\n\n".join(writer.notices(plan))), parent=app)
            return None
        if not confirm(app, plan, "Undo anyway?", places=writer._places(change),
                       vault=Path(change["vault"]) if change.get("vault") else None,
                       title="Undo", yes="Undo anyway", no="Keep it"):
            return None
        # what that write fetched back goes back into storage first, what it parked leaves
        # storage after (a failure leaves a duplicate, never a loss)
        vault = Path(change["vault"]) if change.get("vault") else app.vault_root
        still: list = []

        def work():
            result_, left = storage.around_undo(vault, change.get("op_id", ""), lambda: _recorded(
                app, writer._places(change),
                lambda: writer.undo(session, plan, change, plan.confirmations)))
            still.extend(left)
            return result_
        result = busy(app, "Writing the save...", work)
    except storage.StorageFailed as exc:
        messagebox.showerror("Undo", f"Nothing was undone: {exc}.", parent=app)
        return None
    except edits.EditError as exc:
        messagebox.showinfo("Undo", str(exc), parent=app)
        return None
    except (writer.NoVault, api.LiveOpError, api.StoreError, api.EditRefused, OSError,
            ValueError) as exc:
        messagebox.showerror("Undo", f"Nothing was changed: {why(exc)}", parent=app)
        return None
    except writer.Interrupted:          # another stopped write turned up after one was settled
        messagebox.showinfo("A stopped change waits",
                            "Another change stopped part-way and waits to be settled. "
                                   "Try again to settle it.", parent=app)
        return None
    if result.status == "done":
        said_after_write(app, f"Undone: {change['what']}.")
        if still:                       # the storage busy: in their saves and storage both
            # named first: the same quotes inside an f-string need Python 3.12
            names = _listed([f"'{n}'" for n in still])
            messagebox.showinfo("Undo", f"{names} "
                                        f"{'is' if len(still) == 1 else 'are'} back in "
                                        f"{'its save' if len(still) == 1 else 'their saves'}, "
                                        f"and still in storage too (the storage was busy): "
                                        f"delete {'it' if len(still) == 1 else 'them'} from "
                                        f"storage.", parent=app)
    else:
        messagebox.showerror("Undo", scrub(result.text) or "The save was not changed.", parent=app)
    app.stale = True                    # until the save is read back
    app.reload()
    return result


def _undo_unlock(app, change: dict) -> api.WriteResult | None:
    """Take out of the account what an unlock Savecraft wrote added (the core: the ids it
    added that the account still holds, nothing else)."""
    vault_root, folders = app.vault_root, app.folders

    def prepared():
        return busy(app, "Reading the account...", lambda: writer.prepare_unlock_undo(
            change, vault_root=vault_root, live_dirs=folders))
    try:
        try:
            session, plan = prepared()
        except writer.Interrupted as stopped:
            if not settle(app, stopped):
                return None
            session, plan = prepared()
        if plan.blocked:
            messagebox.showinfo("Undo", plan.blocked[0].text, parent=app)
            return None
        result = busy(app, "Writing the account file...",
                      lambda: writer.undo_unlock(session, plan, change))
    except edits.EditError as exc:
        messagebox.showinfo("Undo", str(exc), parent=app)
        return None
    except (writer.NoVault, api.LiveOpError, api.StoreError, api.EditRefused, OSError,
            ValueError) as exc:
        messagebox.showerror("Undo", f"Nothing was changed: {why(exc)}", parent=app)
        return None
    except writer.Interrupted:
        messagebox.showinfo("A stopped change waits",
                            "Another change stopped part-way and waits to be settled. "
                                   "Try again to settle it.", parent=app)
        return None
    if result.status == "done":
        app.set_status(f"Undone: {change['what']}.")
    else:
        messagebox.showerror("Undo", scrub(result.text) or "The account file was not changed.",
                             parent=app)
    app.stale = True
    app.reload()
    return result


#: Why an outfit built into the game offers no outfit slot ("Egg gifting
#: has 6 free slots, I don't understand").
BUILT_IN_LOOK = ("This is one of the game's own looks: a save keeps only its name, so it can "
                 "be worn, but an outfit slot cannot keep it.")


def outfit_question(outfit, slots: bool) -> str:
    """The question of a copied outfit: with ``slots`` offered too, how to do both; for a
    look built into the game, why there are none."""
    if outfit.look is None:
        return f"{BUILT_IN_LOOK}\n\nWear it?"
    return "Wear it, or keep it in which outfit slot?" + (
        "\n(Ctrl+click Wear it now and a slot to do both.)" if slots else "")


def copy_outfit(app, source: Place, outfit) -> held.Change | None:
    """Copy ``outfit`` (outfits.Outfit) of the save at ``source`` into a save the user picks,
    this one too: worn, or into one of its six outfit slots with its name.
    Parts that save and its account have not unlocked are named first: unlock them
    too, copy only, or nothing (we should assume not, and ask the user if we are to
    unlock them in the target save). The source is only read."""
    from .. import outfits as outfits_
    if _working(app) or _shown_old(app):
        return None
    snap = app.snapshot
    saves = list(snap.live.saves) if snap else []
    if not saves or outfit.empty:
        return None
    # a look built into the game is stored as the game stores it (the game's data)
    outfit = outfits_.with_preset(outfit, snap.data)
    # into its own save too (another of its slots), said so (one rule)
    target = ask_save(app, "Copy the outfit into which save?", this=source, title="Copy outfit",
                      ok="Copy here")
    if target is None:
        return None
    if not _may_change(app, [target], "Copy outfit"):
        return None
    store = app.held
    try:
        if target != source:
            reason = writer.source_readiness(_member_now(app, source),
                                             app.settings.game_data_dir())
            if reason:
                messagebox.showinfo("Copy outfit", reason, parent=app)
                return None
        root = busy(app, "Reading the save...", lambda: _root_now(app, store, target))
        have = outfits_.outfits_of(root)
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Copy outfit",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    data = snap.data
    slots: list[int | None] = [None]
    names = ["Wear it now"]
    if outfit.look is not None:             # a look built into the game is worn, not stored
        for o in have[1:]:
            shown = outfits_.shown_name(o.name, data)
            slots.append(o.slot)
            names.append(f"Into {o.title}" + (f": {shown}" if shown else
                                              ("  (empty)" if o.empty else "")))
    # Ctrl+click: worn and kept in a slot at once (alow ctrl-click to select
    # 'wear it now' + another slot to save it in a slot and wear immediately)
    together = (lambda p: len(p) == 1 or (len(p) == 2 and p[0] == 0)) if len(names) > 1 \
        else (lambda p: len(p) == 1)
    question = outfit_question(outfit, len(names) > 1)
    picks = choose_many(app, app, question, names, together, title="Copy outfit", ok="Copy here")
    if not picks:
        return None
    wear = 0 in picks
    slot = next((slots[p] for p in picks if p != 0), None)
    keep = None
    if wear:                    # what it wears now (move it to an empty slot)
        go_on, keep = _kept_first(app, target, root, slot, "Copy outfit")
        if not go_on:
            return None
    name = next((s.member.save_name for s in saves if s.place == source), "") or \
        snap.save_label(source, "")
    # bound to the source always, this save too: a copy made from a change taken back since
    # is not held; the parts it needs unlocked are asked about where every
    # change is held (_unlocks_wanted)
    return run_edit(app, target, lambda root: outfits_.copy_outfit(
        root, outfit, name, slot=slot, wear=wear, keep=keep), reads=(source,), title="Copy outfit")


def _kept_first(app, target: Place, root: dict, slot: int | None,
                title: str) -> tuple[bool, int | None]:
    """Before another outfit is worn in the save at ``target`` (decoded: ``root``), what its
    player wears now (ask the user whether to move the current outfit to an
    empty slot): (go on, the empty outfit slot to keep it in, or None). ``slot``: the outfit
    slot the change fills too, never the one to keep it in."""
    from .. import outfits as outfits_
    snap = app.snapshot
    label = snap.save_label(target, _save_name(snap, target))
    kind, free = outfits_.to_keep(root, besides=slot)
    if kind == "empty":
        answer = messagebox.askyesnocancel(
            title,
            f"What {label}'s player wears now is in none of its outfit slots.\n\n"
                   f"Keep it in Outfit {free + 1} (empty) first, then wear the new one?",
            parent=app, yes="Keep it first", no="Replace it", cancel="Cancel")
        if answer is None:
            return False, None
        return True, (free if answer else None)
    if kind == "lost" and not messagebox.askokcancel(
            title, f"{label} has no empty outfit slot: what its player wears now is "
                   f"replaced and kept nowhere.\n\nWear the new outfit anyway?", parent=app,
            ok="Wear it anyway", cancel="Cancel"):
        return False, None
    return True, None


#: An outfit's file in the file boxes.
_OUTFIT_FILES = [("Savecraft outfit", "*" + share.OUTFIT_SUFFIX), ("All files", "*.*")]


def export_outfit(app, place: Place, outfit) -> Path | None:
    """Save the outfit ``outfit`` (outfits.Outfit) of the save at ``place`` to a file, to keep
    or to give to a friend ("Import and export of outfits"); a
    look built into the game as the game stores it in an outfit slot. Its save is only read
    (also while the game runs)."""
    from .. import outfits as outfits_
    if _working(app) or outfit.empty:
        return None
    snap = app.snapshot
    data = snap.data if snap is not None else None
    outfit = outfits_.with_preset(outfit, data)
    if outfit.look is None:
        messagebox.showinfo("Export to a file", "This is one of the game's own looks, and "
                                                "Savecraft does not know its parts, so it is not "
                                                "saved to a file.", parent=app)
        return None
    name = outfit.name or (outfits_.PRESET_NAME if outfit.preset else "")
    try:
        member = _member_now(app, place)
        reason = _source_readiness(app, member)
        if reason:
            messagebox.showinfo("Export to a file", reason, parent=app)
            return None
        made = share.export_outfit(outfit.look, name, member.info.base_version)
    except edits.EditError as exc:
        messagebox.showinfo("Export to a file", str(exc), parent=app)
        return None
    except (OSError, ValueError) as exc:
        messagebox.showinfo("Export to a file",
                            f"That save cannot be read now: {why(exc)}", parent=app)
        return None
    with native_dialog():
        path = filedialog.asksaveasfilename(
            parent=app, title=TITLE, filetypes=_OUTFIT_FILES,
            defaultextension=share.OUTFIT_SUFFIX,
            initialfile=share.outfit_file_name(outfits_.shown_name(name, data)))
    if not path:
        return None
    # another kind's Savecraft extension names an outfit's file as Savecraft names it
    if share.own_file(path) and Path(path).suffix.lower() != share.OUTFIT_SUFFIX \
            and not path.lower().endswith(share.LEGACY_SUFFIX):
        swapped = Path(path).with_suffix(share.OUTFIT_SUFFIX)
        if swapped.exists() and not messagebox.askyesno(
                "Export to a file",
                f"Savecraft names an outfit's file {swapped.name}, which is there already. "
                       f"Replace it?", parent=app, yes="Replace it", no="Cancel"):
            return None
        path = str(swapped)
    try:
        Path(path).write_bytes(made)
    except OSError as exc:
        messagebox.showerror("Export to a file",
                             f"The file could not be written: {why(exc)}", parent=app)
        return None
    app.set_status(f"Saved {Path(path).name}")
    return Path(path)


def import_outfit(app, place: Place, slot: int | None) -> held.Change | None:
    """Put an outfit from a file into the save at ``place``, in the game it plays: into its
    outfit slot ``slot`` (0-5) with its name, or worn (``slot`` None: what it wears now kept
    first as a copy keeps it, when the user says so). A file of another game
    version than the save is fitted to its shape, asked first when that changes it, as Import
    from a file asks; parts the save has not unlocked are asked about as for a copy."""
    if _working(app) or _shown_old(app):
        return None
    with native_dialog():
        picked = filedialog.askopenfilename(parent=app, title=TITLE, filetypes=_OUTFIT_FILES)
    if not picked:
        return None
    file = Path(picked)
    try:
        if file.stat().st_size > share.MAX_BYTES:
            raise edits.EditError("That file is too large to be an outfit file.")
        shared = share.read_outfit(file.read_bytes())
    except edits.EditError as exc:
        messagebox.showinfo("Import from a file", str(exc), parent=app)
        return None
    except OSError as exc:
        messagebox.showinfo("Import from a file",
                            f"That file cannot be read: {why(exc)}", parent=app)
        return None
    reason, older = writer.file_readiness(shared.base_version, app.settings.game_data_dir())
    if reason:
        messagebox.showinfo("Import from a file", reason, parent=app)
        return None
    if not _may_change(app, [place], "Import from a file"):
        return None
    keep = None
    if slot is None:
        try:
            store = app.held
            root = busy(app, "Reading the save...", lambda: _root_now(app, store, place))
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            messagebox.showinfo("Import from a file",
                                f"That save cannot be read now: {why(exc)}", parent=app)
            return None
        go_on, keep = _kept_first(app, place, root, None, "Import from a file")
        if not go_on:
            return None
    upgrade, newer = writer.file_fit(shared.base_version, _base_of(app, place), older)
    snap = app.snapshot
    data = snap.data if snap is not None else None
    return run_edit(app, place, lambda root: share.import_outfit(
        shared, root, slot=slot, wear=slot is None, keep=keep, upgrade=upgrade, newer=newer,
        data=data), title="Import from a file")


def _listed(names: list[str]) -> str:
    n = len(names)
    return ", ".join(names[:5]) + (f" and {n - 5} more" if n > 5 else "")
