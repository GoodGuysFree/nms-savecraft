"""A procedural product's name (a derelict freighter's
Crew Manifest, ``PROC_CREW#40431``, showed the text id ``ITEMGEN_FORMAT_FREI_CRE...`` on the
Inventories slot card). The game makes the whole name from the item's seed, which Savecraft
cannot make yet: it shows the name's own words without the ones the game fills in ("Crew
Manifest"), else the product's subtitle ("Biological Sample"), never a text id or a %WORD%.
The records copy the game data's shapes (7.16: NameLower ITEMGEN_FORMAT_FREI_CRE has no text,
Name ITEMGEN_FORMAT_FREI_CREW has; ITEMGEN_FORMAT_BIO has none). Made-up game data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from nms_savecraft import gamedata, items


def _proc(name, lower, word, subtitle):
    return {"kind": "procproduct", "icon": None, "retired": False,
            "category": "Loot",
            "game": {"Name": name, "NameLower": lower, "Subtitle": subtitle,
                     "Type": "Procedural"},
            "procedural": {"NameGeneratorBase": {"NumOptions": 0, "Word": word},
                           "NameGeneratorWordList": []}}


TABLES = {
    "items.product": {},
    "items.procproduct": {
        "PROC_CREW": _proc("ITEMGEN_FORMAT_FREI_CREW", "ITEMGEN_FORMAT_FREI_CRE",
                           "ITEMGEN_FORMAT_FREI_CREW", "ITEMGEN_FREI_CREW_SUB"),
        "PROC_CAPT": _proc("ITEMGEN_FORMAT_FREI_CAPT", "ITEMGEN_FORMAT_FREI_CAPT",
                           "ITEMGEN_FORMAT_FREI_CAPT", "ITEMGEN_FREI_CAPT_SUB"),
        "PROC_DATA": _proc("ITEMGEN_FORMAT_DATA", "ITEMGEN_FORMAT_DATA", "ITEMGEN_FORMAT_DATA",
                           "UI_UNDERGROUND_SUB"),
        "PROC_COG": _proc("ITEMGEN_FORMAT_COG", "ITEMGEN_FORMAT_COG", "ITEMGEN_FORMAT_COG",
                          "UI_UNDERGROUND_SUB"),
        "PROC_BIO": _proc("ITEMGEN_FORMAT_BIO", "ITEMGEN_FORMAT_BIO", "ITEMGEN_FORMAT_BIO",
                          "BIO_SUB"),
        "PROC_BOTT": _proc("UI_FISH_TRASH_BOTTLE_NAME", "UI_FISH_TRASH_BOTTLE_NAME_L",
                           "UI_FISH_TRASH_BOTTLE_NAME_L", "UI_FISH_TRASH_SUB"),
        "PROC_ODD": _proc("ITEMGEN_FORMAT_ODD", "ITEMGEN_FORMAT_ODD", "ITEMGEN_FORMAT_ODD",
                          "ODD_SUB"),
    },
    "text.english": {
        "ITEMGEN_FORMAT_FREI_CREW": "Crew Manifest, %FREIGHTER%",
        "ITEMGEN_FREI_CREW_SUB": "Official Record",
        "ITEMGEN_FORMAT_FREI_CAPT": "Captain's Log, %FREIGHTER%",
        "ITEMGEN_FREI_CAPT_SUB": "Official Record",
        "ITEMGEN_FORMAT_DATA": "Species record: %NAME%",
        "ITEMGEN_FORMAT_COG": "%COGADJ% %COGNOUN%",
        "UI_UNDERGROUND_SUB": "Recovered Item",
        "BIO_SUB": "<STELLAR>Biological Sample<>",
        "UI_FISH_TRASH_BOTTLE_NAME_L": "Message in a Bottle",
        "UI_FISH_TRASH_SUB": "Collected Flotsam",
    },
}


def _root(root: Path) -> Path:
    tables = {}
    for name, records in TABLES.items():
        shard = f"tables/{name}/1{name.replace('.', '')[:8]}.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        tables[name] = {"key": "id", "count": len(records), "status": "complete",
                        "shards": [shard]}
    (root / "sets" / "1").mkdir(parents=True)
    (root / "sets" / "1" / "set.json").write_text(json.dumps({
        "format": 1, "set": "1", "game": {"release": "7.16", "base_versions": [4236]},
        "tables": tables}), encoding="utf-8")
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(_root(tmp_path / "nmsdata"), "1")


@pytest.mark.parametrize("raw, name", [
    ("PROC_CREW#40431", "Crew Manifest"),           # its NameLower has no text
    ("PROC_CAPT#7", "Captain's Log"),
    ("PROC_DATA#7", "Species record"),
    ("PROC_COG#7", "Recovered Item"),               # a name of filled-in words only
    ("PROC_BIO#7", "Biological Sample"),            # a name text the data lacks
    ("PROC_BOTT#7", "Message in a Bottle"),         # a plain name stays
    ("PROC_ODD#7", "PROC_ODD"),                     # nothing to show: its id, not a text id
])
def test_a_procedural_product_is_named_without_text_ids_or_filled_in_words(data, raw, name):
    found = data.item(raw, "Product")
    assert found is not None and found.table == "items.procproduct"
    assert found.name == name
    assert found.seed == int(raw.split("#")[1])
    assert "ITEMGEN" not in found.name and "%" not in found.name


@pytest.mark.parametrize("text, left", [
    ("Crew Manifest, %FREIGHTER%", "Crew Manifest"),
    ("%COGADJ% %COGNOUN%", ""),
    ("Species record: %NAME%", "Species record"),
    ("%NAME% Package", "Package"),
    ("Plain words", "Plain words"),
])
def test_the_words_the_game_fills_in_are_left_out(text, left):
    assert gamedata.without_tokens(text) == left


def test_find_items_finds_it_by_the_name_shown(data):
    stack = items.Stack(None, "Main", "base", "freighter", 0, "Inventory", 1, "PROC_CREW#40431",
                        "Product", 1, 1, 0, 0)
    found = items.Found((stack,), ())
    assert [(s.item, i.name) for s, i in items.find("crew manifest", found, data)] == [
        ("PROC_CREW#40431", "Crew Manifest")]
    assert items.find("ITEMGEN", found, data) == []
