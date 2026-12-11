"""An action of the window that fails says so on the status bar (a windowed start has no
console, so nothing showed it), and a start stopped with a text instead of an exit code ends
with code 1 instead of failing in the start's own error handling."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_an_action_that_fails_says_so_on_the_status_bar(app):
    app.set_status("")
    try:
        raise ValueError("boom")
    except ValueError as exc:
        app.report_callback_exception(type(exc), exc, exc.__traceback__)
    assert "errors.log" in app.status_text.get()


def _site():
    spec = importlib.util.spec_from_file_location(
        "savecraft_sitecustomize_exit_text",
        Path(__file__).resolve().parents[1] / "packaging" / "sitecustomize.py")
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    return site


def test_a_start_stopped_with_a_text_ends_with_code_1(monkeypatch):
    site = _site()
    monkeypatch.setattr(site.os, "environ", dict(site.os.environ))
    ended, failed = [], []
    monkeypatch.setattr(site.os, "_exit", ended.append)
    monkeypatch.setattr(site, "_report_startup_failure", failed.append)

    def stops():
        raise SystemExit("no saves here")
    monkeypatch.setattr("nms_savecraft.gui.app.main", stops)
    site._run(["NMSSavecraft"])
    assert ended == [1] and failed == []
