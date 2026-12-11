"""What the vault settles by itself is said, each once (NMS Save Vault
0.6.0: recovery ends a write cut off before it changed anything and finishes
one cut off after it was written, and reports it so nothing is settled in silence)."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import writer
from nms_savecraft.gui import actions

TEXT = ("A change to your saves was stopped before it changed anything: the program was "
        "closed or the computer went off. Nothing was changed.")


class _Session:
    def __init__(self, texts):
        self.texts = list(texts)

    def interrupted(self):
        return []

    def settled(self):
        out, self.texts = self.texts, []
        return out


def _open(monkeypatch, session):
    monkeypatch.setattr(writer, "identify", lambda: None)
    monkeypatch.setattr(writer.api, "open_live", lambda *a, **k: session)


def test_what_the_core_settled_is_kept_from_the_session(monkeypatch):
    writer.take_settled()
    _open(monkeypatch, _Session([TEXT]))
    writer.open_session()
    assert writer.take_settled() == [TEXT]
    assert writer.take_settled() == []          # once


def test_a_core_without_the_call_breaks_nothing(monkeypatch):
    writer.take_settled()
    session = SimpleNamespace(interrupted=lambda: [])
    _open(monkeypatch, session)
    assert writer.open_session() is session
    assert writer.take_settled() == []


def test_the_window_says_it_once(monkeypatch):
    writer.take_settled()
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda _t, text, **k: said.append(text))
    _open(monkeypatch, _Session([TEXT]))
    writer.open_session()
    app = SimpleNamespace()
    assert actions.tell_settled(app) == [TEXT] and said == [TEXT]
    assert actions.tell_settled(app) == [] and len(said) == 1
