"""The window's side of a newer Savecraft, as NMS Save Vault does it: asked
once whether to check; then quietly once a day at startup; a bar
at the top when there is a newer version; installing it is a second yes. This is the only thing
Savecraft uses the network for, and nothing it does needs it (``nms_savecraft.updates``)."""
from __future__ import annotations

import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import replace
from datetime import date
from tkinter import ttk

from .. import __version__, updates
from . import messagebox

TITLE = "NMS Savecraft"
WHERE = "the Settings page"
#: Whether a window opened with the user's own settings asks and checks at start: off in the
#: tests (conftest), whose windows never go online or ask.
AT_START = True


def startup(app) -> None:
    """Say what an update that failed left to say (Linux, macOS), ask once, then check quietly at most
    once a day."""
    if said := updates.at_start():
        messagebox.showwarning("Install update", said, parent=app)
    if app.settings.update_check == updates.ASK:
        ask(app)
    if app.settings.update_check != updates.ON:
        return
    if updates.due(app.settings.update_last_check):
        check(app, quiet=True)


def ask(app) -> None:
    wants = messagebox.askyesno(
        "Check for a newer version?",
        "Would you like NMS Savecraft to check for new versions?\n\n"
        "If you say yes it asks api.github.com once a day, at startup, whether a newer "
        "release exists, and shows a bar at the top when there is one. Nothing about you or "
        "your saves is sent, and nothing is downloaded unless you choose Install update on "
        "that bar.\n\n"
        "This is the only thing Savecraft uses the network for. You can change this later on "
        f"{WHERE}.", parent=app, yes="Check for new versions", no="Don't check")
    set_on(app, bool(wants))


def set_on(app, on: bool) -> None:
    app.keep_settings(replace(app.settings, update_check=updates.ON if on else updates.OFF))


def check_now(app) -> None:
    """Check now, whatever the day's check did; with the check off, ask first (and turn the
    daily check on)."""
    if app.settings.update_check != updates.ON:
        if not messagebox.askyesno(
                "Check for a newer version?",
                "This asks api.github.com whether a newer release exists, and turns on the "
                "daily check at startup.\n\nContact GitHub now?", parent=app,
                yes="Contact GitHub", no="Cancel"):
            return
        set_on(app, True)
    check(app, quiet=False)


def check(app, *, quiet: bool) -> None:
    """Ask GitHub off the window's thread, so a slow network never freezes the window; the
    answer is shown on the window's own thread."""
    box: dict = {}

    def worker() -> None:
        try:
            box["out"] = updates.check()
        except updates.UpdateCheckError as exc:
            box["out"] = exc
        except Exception as exc:  # noqa: BLE001 - any other failure is one too, never
            box["out"] = exc      # "up to date"

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    if not quiet:                   # asked for: the arrow with the hourglass until the answer
        app.side_jobs += 1
        app.indicate()

    def wait() -> None:
        if thread.is_alive():
            app.after(100, wait)
            return
        if not quiet:
            app.side_jobs -= 1
            app.indicate()
        done(app, box.get("out"), quiet)

    app.after(100, wait)


def done(app, outcome, quiet: bool) -> None:
    from . import actions               # boxes wait for a change being made (actions.when_free)
    app.keep_settings(replace(app.settings, update_last_check=date.today().isoformat()))
    if isinstance(outcome, Exception):
        if not quiet:                           # a startup check failing offline says nothing
            actions.when_free(app, lambda: messagebox.showwarning(
                "Check for a newer version",
                f"Savecraft could not check for a newer version:\n{outcome}", parent=app))
        return
    if outcome is None:
        if not quiet:
            actions.when_free(app, lambda: messagebox.showinfo(
                "Up to date", f"Savecraft is up to date (version {__version__}).", parent=app))
        return
    show_bar(app, outcome)


def show_bar(app, release) -> None:
    app.release = release
    app.update_text.set(f"Version {release.version} of NMS Savecraft is out: you have "
                        f"{__version__}.")
    # Install update only where it would work: the packaged app, on Windows, Linux or an Apple
    # silicon Mac, and a
    # release with its kit attached
    if updates.can_install(release)[0]:
        app.install_button.pack(side="right", padx=(0, 6), before=app.page_button)
    else:
        app.install_button.pack_forget()
    app.update_bar.pack(side="top", fill="x", before=app.body)


def hide_bar(app) -> None:
    app.update_bar.pack_forget()


def open_page(app) -> None:
    release = getattr(app, "release", None)
    webbrowser.open(updates.release_page(release.page_url) if release is not None
                    else updates.RELEASES_PAGE)


def open_notes(app) -> None:
    """What's new: the release notes up to the version on the bar (releasenotes.py)."""
    from . import releasenotes
    releasenotes.open_notes(app)


def install(app, confirm: bool = True) -> None:
    """Download the newer version, check it, and hand over to the updater, which waits for
    Savecraft to close, swaps the folders and starts the new one. Until Savecraft closes the
    install folder is not touched: any failure before then changes nothing. Without
    ``confirm`` it asks no yes or no first: Install update in What's new is that yes."""
    release = getattr(app, "release", None)
    if release is None:
        messagebox.showinfo("Install update", "Check for a newer version first.", parent=app)
        return
    why = _not_now(app)
    if why:
        _say_not_now(app, why, kept=False)
        return
    allowed, why = updates.can_install(release)
    if not allowed:
        messagebox.showinfo("Install update", f"{why}\n\nYou can still download it from the "
                                              f"releases page.", parent=app)
        return
    size = f" (about {_mb(release.download_size)} MB)" if release.download_size else ""
    only = "Only the files that changed are downloaded. " if release.kits else ""
    if confirm and not messagebox.askyesno(
            "Install update",
            f"Download and install version {release.version}{size}?\n\n"
            f"{only}It is downloaded from GitHub and checked before anything is replaced. "
            f"Savecraft then closes and opens again on the new version.\n\n"
            f"Your settings, your vault and your saves are not touched.", parent=app,
            yes="Download and install", no="Not now"):
        return
    staged = _kept_download(app, release) or _download(app, release)
    if staged is None:
        return
    app.update_staged = (release.version, staged)
    why = _not_now(app)               # what the download's minutes let start meanwhile
    if why:
        _say_not_now(app, why, kept=True)
        return
    from . import actions
    actions.storage_on_close(app)     # as a close does, before the updater waits on the exit
    try:
        updates.launch(staged)
    except updates.UpdateInstallError as exc:
        messagebox.showerror("Install update", f"{exc}\n\nNothing was changed.", parent=app)
        return
    _leave(app)


def _mb(size: int) -> str:
    """A download's size in MB: "160", and "0.7" where a whole number would say little."""
    mb = size / 1_048_576
    return f"{mb:.0f}" if mb >= 10 else f"{max(mb, 0.1):.1f}"


def _not_now(app) -> str:
    """Why Savecraft cannot close for an update now ("" when it can): a change being written
    or checked, work on a thread of its own, or changes not applied yet."""
    if app.working or getattr(app, "checking", False):
        return "written"
    if getattr(app, "side_jobs", 0) > 0:
        return "under way"
    if app.held:
        return "held"
    return ""


def _say_not_now(app, why: str, *, kept: bool) -> None:
    """Say why (:func:`_not_now`); ``kept``: after the download, which waits for the next try."""
    if why == "held":
        n = len(app.held)
        them = "them" if n != 1 else "it"
        text = (f"{n} change{'s are' if n != 1 else ' is'} not applied yet: no save has "
                f"{them}.\n\nApply {them}, or take {them} back on the Changes page, then "
                f"install the update.")
    elif why == "written":
        text = "A change is being written; install the update when it is done."
    else:
        text = "Work is under way; install the update when it is done."
    if kept:
        messagebox.showinfo("Install update", f"{text}\n\nThe download is kept: Install update "
                                              f"uses it then.", parent=app)
    elif why == "held":
        messagebox.showinfo("Install update", text, parent=app)
    else:
        app.set_status(text)


def _kept_download(app, release):
    """The update this window downloaded and checked earlier for ``release``, still on disk."""
    version, staged = getattr(app, "update_staged", None) or ("", None)
    if staged is None or version != release.version:
        return None
    try:
        return staged if staged.script.is_file() and staged.app_dir.is_dir() else None
    except (AttributeError, OSError):
        return None


def _leave(app) -> None:
    """Close promptly: the updater is waiting for this process to let go of its files."""
    app._keep_place()
    app.destroy()


def _download(app, release):
    """Fetch and check the release behind a progress bar; ``None`` on any failure (said)."""
    from . import actions               # pump(): a turn that always comes back (a Mac, D1)
    earlier = getattr(app, "update_worker", None)
    if earlier is not None and earlier.is_alive():
        # Esc closed its window, not its download: a second one would share its folder
        messagebox.showinfo("Install update", "The download you stopped is still finishing. "
                            "Try Install update again in a moment.", parent=app)
        return None
    box: dict = {}

    def report(done_bytes: int, total: int) -> None:
        box["progress"] = (done_bytes, total)

    def stage(step: str, done: int, total: int) -> None:
        box["stage"] = (step, done, total)

    def worker() -> None:
        try:
            box["staged"] = updates.prepare(release, progress=report, stage=stage)
        except Exception as exc:  # noqa: BLE001 - said on the window's thread below
            box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    app.update_worker = thread
    thread.start()
    win = bar = label = None
    try:
        win, bar, label = _progress(app, release.version)
        measured = False
        while thread.is_alive():
            if not win.winfo_exists():          # Esc or its close box: not installed
                app.set_status(f"Version {release.version} was not installed.")
                return None
            got, total = box.get("progress", (0, 0))
            if total and got >= total:          # downloaded: the steps after it, said one by one
                measured = _show_step(bar, label, release.version, box.get("stage"), measured)
                actions.pump(app)
                time.sleep(0.05)
                continue
            if total:
                if not measured:
                    bar.stop()
                    bar.configure(mode="determinate")
                    measured = True
                bar.configure(maximum=total, value=got)
                # more than was said: the update kits did not do, and the whole kit is coming
                whole = release.kits and total > release.download_size
                label.configure(
                    text=("The changed files alone were not enough: downloading all of it.\n"
                          if whole else "")
                    + f"Downloading version {release.version}: "
                      f"{got / 1_048_576:.1f} of {total / 1_048_576:.1f} MB")
            elif got:
                label.configure(text=f"Downloading version {release.version}: "
                                     f"{got / 1_048_576:.1f} MB")
            actions.pump(app)
            time.sleep(0.05)
    except tk.TclError:
        return None                             # the window went: nothing was installed
    finally:
        if win is not None:
            try:
                win.grab_release()
                win.destroy()
            except tk.TclError:
                pass
    if "error" in box:
        messagebox.showerror("Install update", f"{box['error']}\n\nNothing was changed.",
                             parent=app)
        return None
    return box.get("staged")


_STEPS = {
    updates.STEP_CHECK_DOWNLOAD: "Checking that the download is the file GitHub has",
    updates.STEP_INSTALLED: "Finding the installed files that did not change",
    updates.STEP_ASSEMBLE: "Putting version {v} together",
    updates.STEP_UNPACK: "Unpacking version {v}",
    updates.STEP_SIGNATURE: "Checking the signature of version {v}",
    updates.STEP_TRY: "Trying version {v} on this computer",
}


def step_text(version: str, step: tuple | None) -> str:
    """What the wait window says after the download: the step under way, with its count."""
    name, done, total = step or (updates.STEP_CHECK_DOWNLOAD, 0, 0)
    text = _STEPS.get(name, "Checking version {v}").format(v=version)
    if total:
        return f"Downloaded.\n{text}: {done:,} of {total:,} files"
    return f"Downloaded.\n{text}..."


def _show_step(bar, label, version: str, step: tuple | None, measured: bool) -> bool:
    """Show ``step`` (``prepare``'s stage): a filling bar when it is counted, else a moving
    one. Returns whether the bar is now a filling one."""
    label.configure(text=step_text(version, step))
    total = step[2] if step else 0
    if total:
        if not measured:
            bar.stop()
            bar.configure(mode="determinate")
        bar.configure(maximum=total, value=step[1])
        return True
    if measured:
        bar.configure(mode="indeterminate", value=0)
        bar.start(12)
    return False


def _progress(app, version: str):
    """A wait window with a progress bar, over the main one. Esc or its close box stops the
    install: nothing is installed until Savecraft closes, and what was downloaded so far is
    tidied away at a later start (``updates.clean_temp``)."""
    from . import actions
    from .widgets import centre_over, closes_on_escape
    win = tk.Toplevel(app)
    win.title(messagebox.window_title("Installing update"))
    win.transient(app)
    win.resizable(False, False)
    win.heading = messagebox.heading(win, app, "Install update", padx=24, pady=(18, 0))
    label = ttk.Label(win, text=f"Contacting GitHub for version {version}...", padding=(24, 18, 24, 8))
    label.pack()
    bar = ttk.Progressbar(win, mode="indeterminate", length=320)
    bar.pack(padx=24, pady=(0, 20))
    bar.start(12)
    centre_over(win, app)
    closes_on_escape(win)
    win.grab_set()
    actions.pump(win)                   # drawn now; never update(): on a Mac it may not return (D1)
    return win, bar, label


def build_bar(app) -> None:
    """The bar that says a newer version is out (hidden until then): What's new, the releases
    page, Install update where it would work, and Not now."""
    bar = ttk.Frame(app, style="Update.TFrame", padding=(14, 4))
    app.update_text = tk.StringVar()
    ttk.Label(bar, textvariable=app.update_text, style="Update.TLabel").pack(side="left")
    ttk.Button(bar, text="Not now", command=lambda: hide_bar(app)).pack(side="right")
    app.page_button = ttk.Button(bar, text="Open download page", command=lambda: open_page(app))
    app.page_button.pack(side="right", padx=(0, 6))
    app.notes_button = ttk.Button(bar, text="What's new", command=lambda: open_notes(app))
    app.notes_button.pack(side="right", padx=(0, 6))
    app.install_button = ttk.Button(bar, text="Install update", style="Accent.TButton",
                                    command=lambda: install(app))
    app.update_bar = bar
    app.release = None
