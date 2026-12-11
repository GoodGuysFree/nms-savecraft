"""Entry point for the packaged portable runtime (NMS Save Vault's, adapted).

The launchers in the install folder are verbatim renamed copies of CPython's signed
``pythonw.exe`` / ``python.exe``; nothing is patched into them, so the app is dispatched
from here: ``site`` imports ``sitecustomize`` during interpreter startup, before the command
line is read as a script name.

Laid out by ``packaging/build_portable.ps1`` as ``_runtime/sitecustomize.py``, reached via
the ``import site`` line in the adjacent ``pythonNNN._pth``. It never sets NMS Save Vault's
portable-root variable: the vault and its settings are NMS Save Vault's, wherever it is.
"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

#: Launcher file name -> whether it has a console (both open the window).
ENTRY_POINTS = {"nmssavecraft.exe": False, "nmssavecraft-console.exe": True}

#: Set to "1" to get a plain interpreter for debugging the packaged runtime.
BYPASS_ENV = "NMSSAVECRAFT_NO_BOOTSTRAP"
#: Savecraft's own install folder, for its updater (``nms_savecraft.updates.ROOT_ENV``); never
#: NMS Save Vault's variable.
ROOT_ENV = "NMSSAVECRAFT_PORTABLE_ROOT"

_VALUE_OPTIONS = ("--check-hash-based-pycs",)


def _command_line() -> list[str]:
    orig = getattr(sys, "orig_argv", None)
    if orig:
        return list(orig)
    return [sys.executable, *([] if sys.argv == [""] else sys.argv)]


def _report_startup_failure(details: str) -> None:
    """Show a failure that came before the window could: the launcher has no console."""
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home()
    log = base / "NMS Savecraft" / "startup-error.txt"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(details, encoding="utf-8")
        where = str(log)
    except OSError:
        where = "(the error log could not be written)"
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            "NMS Savecraft could not start.\n\n"
            "Keep the launcher together with the _runtime folder and the .dll files "
            "next to it; copying the .exe out on its own will not work.\n\n"
            f"Details were written to:\n{where}",
            "NMS Savecraft",
            0x10,  # MB_ICONERROR
        )
    except (OSError, AttributeError):
        pass


def app_arguments(command_line: list[str]) -> list[str] | None:
    """The app's own arguments: what follows Python's own options. None when the launcher
    is driven as Python (``-c`` / ``-m``), so the app stays out of the way."""
    i = 1
    while i < len(command_line):
        arg = command_line[i]
        if arg in _VALUE_OPTIONS:
            i += 2
            continue
        if arg == "--":
            i += 1
            break
        if arg == "-" or not arg.startswith("-"):
            break
        if not arg.startswith("--"):
            for j, flag in enumerate(arg[1:], start=1):
                if flag in "cm":
                    return None
                if flag in "XW":
                    if j == len(arg) - 1:
                        i += 1
                    break
        i += 1
    return command_line[i:]


def use_own_tcl(runtime: Path, environ=None) -> None:
    """Point Tk at this kit's own Tcl, whatever was inherited.

    Assigned, not defaulted: a process this one was started by (the updater restarting the
    app after an update, another program) passes its own values down, and those can name a
    Tcl this kit does not have -- a newer Python brings a newer Tcl -- so Tk would not start.
    This kit's _tkinter only works with the Tcl beside it.
    """
    environ = os.environ if environ is None else environ  # looked up now, not at import
    environ["TCL_LIBRARY"] = str(runtime / "tcl" / "tcl8.6")
    environ["TK_LIBRARY"] = str(runtime / "tcl" / "tk8.6")


def _run(argv: list[str]) -> None:
    use_own_tcl(Path(sys.executable).resolve().parent / "_runtime")
    sys.argv = list(argv)
    try:
        from nms_savecraft.gui.app import main
        code = int(main() or 0)
    except SystemExit as exc:
        # a number is the exit code; a text says why it stopped (exit code 1), as Python does
        if exc.code is None or isinstance(exc.code, int):
            code = int(exc.code or 0)
        else:
            sys.stderr.write(f"{exc.code}\n")
            code = 1
    except BaseException:
        import traceback

        details = traceback.format_exc()
        try:
            # into errors.log too, and without the user's name: the file is sent with a bug
            # report
            from nms_savecraft.gui import errorlog
            errorlog.log.critical("Savecraft stopped on an error no code caught", exc_info=True)
            details = errorlog.private(details)
        except Exception:  # noqa: BLE001 - a kit that cannot import it still says what failed
            pass
        _report_startup_failure(details)
        code = 1
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except (OSError, ValueError):
            pass
    os._exit(code)                      # Tk teardown can otherwise stall a windowed exit


def _bootstrap() -> None:
    exe = Path(sys.executable)
    if exe.name.lower() not in ENTRY_POINTS or os.environ.get(BYPASS_ENV) == "1":
        return
    command_line = _command_line()
    arguments = app_arguments(command_line)
    if arguments is None:
        return
    os.environ[ROOT_ENV] = str(exe.resolve().parent)
    _run([command_line[0], *arguments])


_bootstrap()
