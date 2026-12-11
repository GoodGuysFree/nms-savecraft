"""No message tells the user to choose the game data in Settings: there is nothing to choose
there (S48: the kit carries its game data; Settings shows only which releases it covers).
When the data is missing, the message says to install Savecraft
again, the one way to get it back."""
from __future__ import annotations

import re
from pathlib import Path

from nms_savecraft import config, writer

SOURCE = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft"
GUIDE = Path(__file__).resolve().parents[1] / "docs" / "using.md"


def test_no_message_sends_the_user_to_settings_for_the_game_data():
    found = []
    for path in SOURCE.rglob("*.py"):
        text = re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))
        text = text.replace('" "', "").replace("' '", "")
        if re.search(r"game data[^.]{0,40}in Settings|in Settings[^.]{0,20}game data|"
                     r"needs the game data: choose it", text):
            found.append(path.name)
    assert found == []


def test_the_message_says_what_to_do():
    assert "install Savecraft again" in config.NO_GAME_DATA
    assert writer.file_readiness(4234, None)[0] == config.NO_GAME_DATA


def test_the_guide_names_the_unlock_button_as_the_page_does():
    text = GUIDE.read_text(encoding="utf-8")
    assert "Unlock\nfor the account" not in text and "Unlock for the account" not in text
