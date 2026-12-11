"""errors.log: the user's name left out however a message spells the
home folder, a failed start written privately too, and the Settings page reaching Bug reports
in the smallest window. Each failed before its fix."""
from __future__ import annotations

import importlib.util
import logging
import re
from pathlib import Path

import pytest

from nms_savecraft.gui import errorlog

from .test_errorlog import _text, kept  # noqa: F401 - the fixture

HOME = "C:\\Users\\John Smith"


def _names_home(text: str) -> bool:
    """The home folder's name as a path part: the word alone (a traceback quotes
    `Path.home()`) is not the user's name."""
    name = re.escape(Path.home().name.lower())
    return re.search(rf"[\\/]{name}(?:[\\/'\"]|$)", text.lower()) is not None


@pytest.mark.parametrize("text", [
    "[Errno 2] No such file: 'C:\\\\Users\\\\John Smith\\\\AppData\\\\x.hg'",     # a repr
    "c:/users/john smith/AppData/x.hg",
    "file:///C:/Users/John%20Smith/AppData",
    "C:\\Users\\JOHNSM~1\\AppData\\Local\\Temp\\x",                                 # 8.3
])
def test_the_home_folder_is_left_out_however_a_message_spells_it(text):
    out = errorlog.private(text, HOME, short="C:\\Users\\JOHNSM~1")
    assert "john" not in out.lower() and "JOHNSM" not in out, out
    assert "~" in out


def test_a_folder_that_only_starts_like_the_home_folder_stays():
    other = "C:\\Users\\John Smithers\\x"
    assert errorlog.private(other, HOME) == other


def test_a_steam_id_is_left_out_even_alone():
    assert errorlog.private("account 76561198000000001 and st_76561198000000002",
                            "/nobody") == "account <steam id> and st_<steam id>"


def test_an_error_with_a_real_path_writes_no_user_name(kept):  # noqa: F811
    try:
        open(Path.home() / "NoSuchFolderForSavecraftTests" / "x.hg", encoding="utf-8")
    except OSError:
        logging.getLogger("nms_savecraft").exception("reading the save failed")
    text = _text(kept)
    assert "FileNotFoundError" in text
    assert not _names_home(text), text


def _site():
    spec = importlib.util.spec_from_file_location(
        "savecraft_sitecustomize_user_name",
        Path(__file__).resolve().parents[1] / "packaging" / "sitecustomize.py")
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    return site


def test_a_start_that_failed_is_written_without_the_user_name_too(tmp_path, monkeypatch):
    """packaging/sitecustomize.py catches what stops Savecraft before its window or after it:
    startup-error.txt (its path shown in a message box, and sent with a report) leaves the home
    folder out, and errors.log gets it too."""
    site = _site()
    # its Tcl and Tk folders are the kit's: never set for the rest of the tests
    monkeypatch.setattr(site.os, "environ", dict(site.os.environ))
    written = []
    monkeypatch.setattr(site, "_report_startup_failure", written.append)
    monkeypatch.setattr(site.os, "_exit", written.append)

    def failing():
        raise OSError(f"no file {str(Path.home() / 'x.hg')!r}")
    monkeypatch.setattr("nms_savecraft.gui.app.main", failing)
    path = errorlog.keep(tmp_path)
    try:
        site._run(["NMSSavecraft"])
        text = _text(path)
    finally:
        errorlog.stop()
    details, code = written
    assert code == 1 and "OSError" in details
    assert not _names_home(details), details
    assert "CRITICAL" in text and not _names_home(text), text


def test_the_settings_page_scrolls_to_bug_reports_in_the_smallest_window(tmp_path):
    tk = pytest.importorskip("tkinter")

    from nms_savecraft import config

    from .test_gui import close, open_app
    try:
        window = open_app(settings=config.Settings(), folders=[], cache_dir=tmp_path / "cache",
                          history=False, watch=False, vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.geometry("1000x640")
        page = window.show("settings")
        for _ in range(10):
            window.update()
        view = page.scroller
        assert not view.fits()                      # more than the window shows: it scrolls
        view.canvas.yview_moveto(1.0)
        for _ in range(5):
            window.update()
        bottom = view.canvas.winfo_rooty() + view.canvas.winfo_height()
        assert view.canvas.winfo_rooty() <= page.errors_btn.winfo_rooty() < bottom
    finally:
        close(window)
