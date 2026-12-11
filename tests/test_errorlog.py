"""errors.log, beside timings.log, holding only timestamped errors for testers to attach to bug
reports: every error logged, a window action that failed and an
error no code caught, with its time, in Savecraft's own folder; no home folder, no account
number in it, as it is meant to be sent."""
from __future__ import annotations

import logging
import re
import sys
import threading
from pathlib import Path

import pytest

from nms_savecraft.gui import errorlog


@pytest.fixture
def kept(tmp_path):
    path = errorlog.keep(tmp_path)
    try:
        yield path
    finally:
        errorlog.stop()


def _text(path: Path) -> str:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_errors_go_to_errors_log_with_their_time_and_traceback(kept, tmp_path):
    assert kept == tmp_path / "errors.log"
    logging.getLogger("nms_savecraft.writer").warning("only a warning")
    try:
        raise ValueError("the save could not be read")
    except ValueError:
        logging.getLogger("nms_savecraft.writer").exception("reading the save failed")
    logging.getLogger("nms_save_vault.core").error("the core's own error")
    text = _text(kept)
    assert "only a warning" not in text
    assert re.search(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ ERROR nms_savecraft.writer: "
                     r"reading the save failed$", text, re.MULTILINE), text
    assert "ValueError: the save could not be read" in text          # its traceback
    assert "ERROR nms_save_vault.core: the core's own error" in text


def test_no_home_folder_and_no_account_number_is_written(kept):
    home = str(Path.home())
    logging.getLogger("nms_savecraft").error(
        "no slot in %s", f"{home}\\AppData\\Roaming\\HelloGames\\NMS\\st_76561198000000001")
    logging.getLogger("nms_savecraft").error(
        "no blob in %s", "Packages\\HelloGames.NoMansSky_bs190hzg1sesy\\SystemAppData\\wgs\\"
                         "0000000000000000_00000000000000000000000000000000")
    text = _text(kept)
    assert home not in text and home.replace("\\", "/") not in text
    assert "~\\AppData\\Roaming\\HelloGames\\NMS\\st_<steam id>" in text
    assert "76561198000000001" not in text and "0000000000000000_" not in text
    assert "wgs\\<xbox account>" in text


def test_an_error_no_code_caught_is_written_too(kept, monkeypatch):
    seen = []
    errorlog.stop()                       # again, over hooks that only note the call
    monkeypatch.setattr(sys, "excepthook", lambda *a: seen.append("main"))
    monkeypatch.setattr(threading, "excepthook", lambda args: seen.append("thread"))
    path = errorlog.keep(kept.parent)
    try:
        raise RuntimeError("nobody caught me")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())

    def fail():
        raise KeyError("in a worker")
    worker = threading.Thread(target=fail, name="savecraft-read")
    worker.start()
    worker.join()
    text = _text(path)
    assert "CRITICAL nms_savecraft: an error no code caught" in text
    assert "RuntimeError: nobody caught me" in text
    assert "in the thread savecraft-read" in text and "KeyError: 'in a worker'" in text
    assert seen == ["main", "thread"]                 # what was there before still runs
    errorlog.stop()
    assert sys.excepthook is not None and seen == ["main", "thread"]


def test_a_window_action_that_failed_is_written(kept):
    try:
        1 / 0
    except ZeroDivisionError:
        errorlog.window_error(*sys.exc_info())
    assert "ERROR nms_savecraft: an action of the window failed" in _text(kept)
    assert "ZeroDivisionError" in _text(kept)


def test_without_the_file_a_window_error_is_not_logged_twice(caplog):
    errorlog.stop()
    with caplog.at_level(logging.ERROR):
        try:
            1 / 0
        except ZeroDivisionError:
            errorlog.window_error(*sys.exc_info())
    assert not caplog.records             # Tk's own report says it, as before


def test_the_window_sends_its_failed_actions_there(monkeypatch):
    from nms_savecraft.gui import app as app_mod
    got = []
    monkeypatch.setattr(errorlog, "window_error", lambda *a: got.append(a[0]))
    monkeypatch.setattr(app_mod.tk.Tk, "report_callback_exception", lambda self, *a: None)
    app_mod.App.report_callback_exception(object(), ValueError, ValueError("x"), None)
    assert got == [ValueError]


def test_the_app_keeps_errors_log_beside_timings_log(monkeypatch, tmp_path):
    from nms_savecraft import config
    from nms_savecraft.gui import app as app_mod
    from nms_savecraft.gui import single, timing
    kept_in = []
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(timing, "keep", lambda folder: kept_in.append(("timings", folder)))
    monkeypatch.setattr(errorlog, "keep", lambda folder: kept_in.append(("errors", folder)))
    monkeypatch.setattr(single, "first", lambda: False)        # another runs: it stops here
    monkeypatch.setattr(single, "bring_forward", lambda: None)
    monkeypatch.setattr("nms_savecraft.gui.waiting.time_callbacks", lambda **k: None)
    app_mod.main()
    assert ("errors", tmp_path) in kept_in and ("timings", tmp_path) in kept_in


def test_settings_says_where_errors_log_is(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")

    from nms_savecraft import config

    from .test_gui import close, open_app
    monkeypatch.setattr(config, "app_dir", lambda: Path.home() / "AppData" / "Local" / "X")
    opened = []
    try:
        window = open_app(settings=config.Settings(), folders=[], cache_dir=tmp_path / "cache",
                          history=False, watch=False, vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        page = window.show("settings")
        words = str(page.errors_note.cget("text"))     # the user's own screen: the real path
        assert "errors.log" in words and str(Path.home() / "AppData" / "Local" / "X") in words
        monkeypatch.setattr(page, "_open_folder", lambda folder: opened.append(folder))
        page.errors_btn.invoke()
        assert opened == [Path.home() / "AppData" / "Local" / "X"]
    finally:
        close(window)
