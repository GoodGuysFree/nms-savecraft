"""What's new on the newer-version bar: the release notes of every version after this one up
to the one offered, newest first, with Install update (or Open download page, where it cannot
install) and Not now, so the choice is made right there; as NMS Save Vault shows it. Install
update there is the yes: it asks no second time. Not now only closes the window. The notes are GitHub's release notes, read from api.github.com only when What's
new is clicked (``updates.fetch_notes``), off the window's thread, once a session. Not the
What's new shown the first time a version starts (``nms_savecraft.whatsnew``)."""
from __future__ import annotations

import logging
import re
import threading
import tkinter as tk
from tkinter import ttk

from .. import __version__, updates
from . import messagebox, updating
from .widgets import centre_over, closes_on_escape, px

log = logging.getLogger(__name__)

TITLE = "What's new"
BULLET = "-"
SUB_BULLET = "-"
LOADING = "Reading the release notes from GitHub..."
UNREAD = "The release notes could not be read from GitHub"
NO_NOTES = "GitHub has no notes for these versions. The download page has the details."
#: What a version with no notes of its own shows under its heading.
NO_BODY = "(no notes)"
#: The text's width in characters.
WIDTH = 80

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_STRONG = re.compile(r"(\*\*|__)(.+?)\1")
_EMPHASIS = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)|(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)")
_TAG = re.compile(r"</?[A-Za-z][^>]*>")


def _inline(text: str) -> str:
    """A line's words without markdown's marks: links keep their words, pictures go."""
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _STRONG.sub(r"\2", text)
    text = _EMPHASIS.sub(lambda m: m.group(1) or m.group(2), text)
    text = _TAG.sub("", text).replace("`", "")
    return " ".join(text.split())


def render(markdown: str) -> list[tuple[str, str, str]]:
    """Release-note markdown as ``(kind, marker, text)`` lines to show as plain text: kind is
    ``heading``, ``item`` (a bullet or a number), ``subitem`` (one indented under it) or
    ``text``; a line that runs on from the one above joins it."""
    out: list[tuple[str, str, str]] = []
    joins = False                       # the line above can take this one's words
    for raw in _COMMENT.sub("", markdown or "").splitlines():
        if not raw.strip() or _RULE.match(raw):
            joins = False
            continue
        heading = _HEADING.match(raw)
        item = _ITEM.match(raw)
        if heading:
            words = _inline(heading.group(1))
            if words:
                out.append(("heading", "", words))
            joins = False
            continue
        if item:
            words = _inline(item.group(3))
            if words:
                sub = len(item.group(1).expandtabs(4)) >= 2
                marker = item.group(2) if item.group(2)[0].isdigit() else (
                    SUB_BULLET if sub else BULLET)
                out.append(("subitem" if sub else "item", marker, words))
                joins = True
            continue
        words = _inline(raw)
        if not words:
            continue
        if joins and out:
            kind, marker, text = out[-1]
            out[-1] = (kind, marker, f"{text} {words}")
        else:
            out.append(("text", "", words))
            joins = True
    return out


def open_notes(app) -> tk.Toplevel | None:
    """What's new for the version on the bar; the one open already comes to the front."""
    release = getattr(app, "release", None)
    if release is None:
        return None
    old = getattr(app, "notes_window", None)
    if old is not None and old.winfo_exists():
        old.lift()
        return old
    win = tk.Toplevel(app)
    app.notes_window = win
    p = getattr(app, "p", {})
    if p.get("bg"):
        win.configure(background=p["bg"])
    if app.winfo_viewable():
        win.transient(app)
    frm = ttk.Frame(win, padding=(18, 14, 18, 12))
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, f"{TITLE} in version {release.version}")
    ttk.Label(frm, text=f"Version {release.version} of NMS Savecraft is out: you have "
                        f"{__version__}. Here is what changed since yours.",
              style="Muted.TLabel").pack(anchor="w", pady=(0, 8))
    # the buttons first at the bottom, so a long text never squeezes them out; in the bar's
    # order: Install update (the download page where it would not work), then Not now
    buttons = ttk.Frame(frm)
    buttons.pack(side="bottom", fill="x", pady=(12, 0))
    win.skip_button = ttk.Button(buttons, text="Not now", command=win.destroy)
    win.skip_button.pack(side="right")
    win.install_button = ttk.Button(buttons, text="Install update", style="Accent.TButton",
                                    command=lambda: _install(app, win))
    win.page_button = ttk.Button(buttons, text="Open download page", style="Accent.TButton",
                                 command=lambda: _page(app, win))
    win.can_install = updates.can_install(release)[0]
    (win.install_button if win.can_install else win.page_button).pack(side="right",
                                                                       padx=(0, 6))
    box = ttk.Frame(frm)
    box.pack(fill="both", expand=True)
    bar = ttk.Scrollbar(box, orient="vertical")
    bar.pack(side="right", fill="y")
    # the app's own font: a Text not given one writes in Courier
    win.text = tk.Text(box, wrap="word", width=WIDTH, height=22, relief="flat", borderwidth=0,
                       cursor="arrow", font="TkDefaultFont", padx=px(win, 4), pady=px(win, 2),
                       yscrollcommand=bar.set, highlightthickness=0)
    paint = getattr(app, "paint", None)
    if paint is not None:
        paint(win.text, background="bg", foreground="fg")
    win.text.pack(side="left", fill="both", expand=True)
    bar.configure(command=win.text.yview)
    closes_on_escape(win)
    centre_over(win, app)
    kept = getattr(app, "release_notes", None)
    if kept is not None and kept[0] == release.version:
        _fill(app, win, kept[1])
    else:
        _say(win, LOADING)
        _read(app, win, release.version)
    return win


def _read(app, win, offered: str) -> None:
    """Ask GitHub off the window's thread; the answer is shown on the window's own thread,
    and kept for the session when it came."""
    box: dict = {}

    def worker() -> None:
        try:
            box["notes"] = updates.fetch_notes(__version__, offered)
        except Exception as exc:  # noqa: BLE001 - any failure is the one line below
            box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def wait() -> None:
        if thread.is_alive():
            app.after(100, wait)
            return
        if "error" in box:
            log.warning("the release notes could not be read: %s", box["error"])
        else:
            app.release_notes = (offered, box["notes"])
        try:
            if not win.winfo_exists():
                return
        except tk.TclError:
            return
        if "error" in box:
            _say(win, f"{UNREAD} ({box['error']}). " + (
                "You can still install the update, or read them on the download page."
                if win.can_install else "You can read them on the download page."))
        else:
            _fill(app, win, box["notes"])

    app.after(100, wait)


def _say(win, line: str) -> None:
    win.text.configure(state="normal")
    win.text.delete("1.0", "end")
    win.text.insert("end", line)
    win.text.configure(state="disabled")


def _fill(app, win, notes: list[updates.ReleaseNote]) -> None:
    """Each version under its heading, as the Changelog page shows a release: its own headings
    in bold, a bullet each, and the lines of a bullet indented after it."""
    if not notes:
        _say(win, NO_NOTES)
        return
    text, f = win.text, getattr(app, "f", {})
    text.configure(state="normal")
    text.delete("1.0", "end")
    indent, hang = px(win, 14), px(win, 30)
    text.tag_configure("v", font=f.get("h2", "TkDefaultFont"), spacing1=px(win, 18),
                       spacing3=px(win, 2))
    text.tag_configure("first", spacing1=px(win, 4))
    text.tag_configure("h", font=f.get("bold", "TkDefaultFont"), spacing1=px(win, 10),
                       spacing3=px(win, 2))
    text.tag_configure("item", lmargin1=indent, lmargin2=hang, tabs=(hang,),
                       spacing1=px(win, 3))
    text.tag_configure("subitem", lmargin1=hang, lmargin2=hang + (hang - indent),
                       tabs=(hang + (hang - indent),), spacing1=px(win, 2))
    text.tag_configure("text", spacing1=px(win, 4))
    for n, note in enumerate(notes):
        title = f"Version {note.version}" + (f" ({note.date})" if note.date else "")
        text.insert("end", title + "\n", ("v", "first") if n == 0 else ("v",))
        lines = render(note.body)
        if not lines:
            text.insert("end", NO_BODY + "\n", "text")
        for kind, marker, words in lines:
            if kind == "heading":
                text.insert("end", words + "\n", "h")
            elif kind == "text":
                text.insert("end", words + "\n", "text")
            else:
                text.insert("end", f"{marker}\t{words}\n", kind)
    text.configure(state="disabled")


def _install(app, win) -> None:
    win.destroy()
    updating.install(app, confirm=False)


def _page(app, win) -> None:
    win.destroy()
    updating.open_page(app)

