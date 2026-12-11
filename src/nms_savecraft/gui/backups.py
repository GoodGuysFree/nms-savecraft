"""Backups the user asks for ("Offer to make a backup of the
save-files 'before we touch anything' to files / zip outside of the vault. Give this option on
the first-start popup. Also a button for 'make full backup now' to make a vault backup."). The
Vault core makes both (api.zip_live_folders, api.back_up_live); the live save folders are only
read."""
from __future__ import annotations

import contextlib
import time
from pathlib import Path
from tkinter import filedialog

from nms_save_vault.core import api

from .. import assets, storage
from . import actions, messagebox
from .waiting import wait_cursor
from .widgets import native_dialog

ZIP_TITLE = "Back up my saves"
FULL_TITLE = "Make full backup now"
#: What each full backup is called in the vault (the History page shows it).
LABEL = "Full backup (Savecraft)"


def with_storage(app) -> bool:
    """Whether full backups take the vault's asset storage along (Settings; on unless turned
    off:)."""
    return getattr(app.settings, "backup_storage", "") != "0"


def _folders(app) -> list[Path]:
    """The live save folders the window shows."""
    return list(app.folders) if app.folders else list(api.live_save_dirs())


def zip_saves(app, parent=None) -> Path | None:
    """Back up my saves...: a zip of every live save folder, where the user picks, outside the
    vault; its path, or None (cancelled, or not made: said why)."""
    over = parent if parent is not None else app
    if actions._working(app):           # a change being written: said in the status bar
        return None
    folders = _folders(app)
    if not folders:
        messagebox.showinfo(ZIP_TITLE, "No save folder was found to back up.", parent=over)
        return None
    with native_dialog():
        path = filedialog.asksaveasfilename(
            parent=over, title=ZIP_TITLE, defaultextension=".zip",
            initialfile=f"NMS saves {time.strftime('%Y-%m-%d')}.zip",
            filetypes=[("Zip file", "*.zip")])
    if not path:
        return None
    try:                                # the file dialog asked before replacing one
        # the window it was asked from shows the hourglass too, as the main one does
        # (not over the welcome)
        # what the work needs, read here: never the window's state on its thread
        vault, options = app.vault_root, storage.backup_options(api.zip_live_folders,
                                                                with_storage(app))
        with wait_cursor(over) if over is not app else contextlib.nullcontext():
            made = actions.busy(app, "Backing up your saves...", lambda: api.zip_live_folders(
                folders, path, replace=True, vault_root=vault, **options))
    except (api.LiveZipError, *storage.ERRORS) as exc:  # its words, never a save folder's
        messagebox.showerror(ZIP_TITLE, f"The backup was not made: {actions.why(exc)}",
                             parent=_over(app, over))
        return None
    n = len(made.folders)
    messagebox.showinfo(ZIP_TITLE, f"Your saves are backed up: {made.files:,} files of {n} save "
                                   f"folder{'s' if n != 1 else ''}, in\n{made.path}",
                        parent=_over(app, over))
    return made.path


def _over(app, over):
    """The window a message goes over: the one asked from, else (closed meanwhile) the
    main one."""
    try:
        return over if over.winfo_exists() else app
    except Exception:                   # noqa: BLE001 - a window gone: the main one
        return app


def full_backup(app) -> list | None:
    """Make full backup now: a full backup of every live save folder into the vault, as NMS
    Save Vault's File > Back up all live folders now makes it; what was made, or None."""
    if actions._working(app):           # a change being written: said in the status bar
        return None
    folders = _folders(app)
    if not folders:
        messagebox.showinfo(FULL_TITLE, "No save folder was found to back up.", parent=app)
        return None
    where = Path(app.vault_root) if app.vault_root is not None else api.vault_dir()
    # as a first change starts one (writer.open_session): never in place of a vault that
    # cannot be reached now
    if assets.no_vault_yet(app.vault_root):
        if app.settings.vault and app._test_vault is None:
            messagebox.showinfo(FULL_TITLE, actions.CHOSEN_GONE.format(where=where), parent=app)
            return None
        if not messagebox.askyesno(
                FULL_TITLE, f"There is no vault yet. Start one at\n{where}\nand back your saves "
                            "up into it?\n\nNMS Save Vault uses the same vault if you install it "
                            "later.", parent=app, yes="Start a vault and back up", no="Cancel"):
            return None
        try:
            api.create_vault(where)
        except (api.StoreUnavailable, OSError, ValueError) as exc:
            messagebox.showerror(FULL_TITLE, f"No vault was started: {actions.why(exc)}",
                                 parent=app)
            return None
    warnings: list[str] = []
    # what the work needs, read here: never the window's state on its thread
    vault, options = app.vault_root, storage.backup_options(api.back_up_live, with_storage(app))
    try:
        done = actions.busy(app, "Backing up your saves into the vault...", lambda: api.back_up_live(
            vault, folders, label=LABEL, warnings=warnings, **options))
    except (api.StoreUnavailable, api.StoreNotUpgraded, api.StoreTooNew, OSError,
            ValueError) as exc:
        messagebox.showerror(FULL_TITLE, f"Nothing was backed up: {actions.why(exc)}", parent=app)
        return None
    # the asset storage's copy is reported apart, last (core 0.6.9.1)
    kept = [d for d in done if getattr(d, "storage", False)]
    done = [d for d in done if not getattr(d, "storage", False)]
    made = [d for d in done if d.entry_id]
    holding = [d for d in done if not d.skipped]        # a folder with no saves is no failure
    lines = [f"{len(made)} of the {len(holding)} save folders "
             f"{'is' if len(made) == 1 else 'are'} backed up in the vault."]
    empty = len(done) - len(holding)
    if empty:
        lines.append(f"{empty} more {'holds' if empty == 1 else 'hold'} no saves.")
    # their reasons, never a folder's name (it holds the platform account id)
    lines += [f"One could not be backed up: {actions.scrub(d.error)}" for d in done if d.error]
    lines += [actions.scrub(w) for w in warnings]
    for d in kept:
        lines.append(f"What you parked in storage could not be copied: {actions.scrub(d.error)}"
                     if d.error else "What you parked in storage is copied into the vault too."
                     if d.entry_id else "What you parked in storage is unchanged since its last "
                     "copy in the vault.")
    messagebox.showinfo(FULL_TITLE, "\n\n".join(lines), parent=app)
    return [*done, *kept]
