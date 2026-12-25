"""The kit's game data (packaging/bundle_gamedata.py). An export whose newest
set says no save versions would ship a kit whose newest set has no tables, and Savecraft would
change no save (writer.readiness asks the newest set): the bundler refuses it. Made-up data."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _bundler():
    spec = importlib.util.spec_from_file_location("bundle_gamedata",
                                                  ROOT / "packaging" / "bundle_gamedata.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _export(root: Path, sets: dict) -> Path:
    """An nmsdata export with ``sets`` (build -> its save versions) and one table each."""
    for build, bases in sets.items():
        shard = f"tables/items.product/{build}.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": "items.product",
                                              "records": {"X": {"icon": None}}}), encoding="utf-8")
        (root / "sets" / build).mkdir(parents=True)
        (root / "sets" / build / "set.json").write_text(json.dumps({
            "format": 1, "set": build, "game": {"release": "7.14", "base_versions": bases},
            "tables": {"items.product": {"key": "id", "shards": [shard], "count": 1}}}),
            encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    return root


def test_the_newest_set_is_bundled_with_its_tables(tmp_path):
    source = _export(tmp_path / "export", {"100": [4233], "200": [4234]})
    kept = _bundler().bundle(source, tmp_path / "kit")
    assert kept["set"] == "200"
    newest = json.loads((tmp_path / "kit" / "sets" / "200" / "set.json").read_text("utf-8"))
    assert newest["tables"] and newest["game"]["base_versions"] == [4234]


def test_an_export_whose_newest_set_has_no_save_versions_is_refused(tmp_path):
    source = _export(tmp_path / "export", {"100": [4234], "200": []})
    with pytest.raises(SystemExit, match="200"):
        _bundler().bundle(source, tmp_path / "kit")
    assert not (tmp_path / "kit").exists()                  # nothing half made


def test_the_glyphs_tablets_are_bundled_too(tmp_path):
    """A glyph's record names its tablet as alt_icon; the Unlocks page
    shows it, so the kit carries it (and no icon no table names)."""
    source = _export(tmp_path / "export", {"200": [4234]})
    shard = "tables/assets.portal_glyphs/200.json"
    (source / shard).parent.mkdir(parents=True, exist_ok=True)
    (source / shard).write_text(json.dumps({"format": 1, "table": "assets.portal_glyphs",
                                            "records": {"0": {"icon": "plain0", "alt_icon": "tablet0",
                                                              "locked_icon": "off"}}}),
                                encoding="utf-8")
    info = json.loads((source / "sets" / "200" / "set.json").read_text("utf-8"))
    info["tables"]["assets.portal_glyphs"] = {"key": "bit", "shards": [shard], "count": 1}
    (source / "sets" / "200" / "set.json").write_text(json.dumps(info), encoding="utf-8")
    for name in ("plain0", "tablet0", "off", "stray"):
        (source / "icons" / "128" / f"{name}.png").write_bytes(b"png")
    _bundler().bundle(source, tmp_path / "kit")
    kept = sorted(p.stem for p in (tmp_path / "kit" / "icons" / "128").glob("*.png"))
    assert kept == ["plain0", "tablet0"]


def test_the_kit_says_which_missions_an_older_version_numbers_alike(tmp_path):
    """P25: the older sets' tables stay out of the kit, so the bundler writes beside the newest
    set which of its missions each older MissionVersion numbers alike."""
    source = _export(tmp_path / "export", {"100": [4235], "200": [4236]})
    stages = [{"type": "GcMissionSequenceWait", "debug": "a"}]
    tables = {"100": {"SAME": {"stages": stages, "finished": 1},
                      "MOVED": {"stages": stages, "finished": 1}},
              "200": {"SAME": {"stages": stages, "finished": 1},
                      "MOVED": {"stages": stages * 2, "finished": 2}}}
    for build, version in (("100", 41), ("200", 42)):
        shard = f"tables/missions/{build}.json"
        (source / shard).parent.mkdir(parents=True, exist_ok=True)
        (source / shard).write_text(json.dumps({"format": 1, "table": "missions",
                                                "records": tables[build]}), encoding="utf-8")
        path = source / "sets" / build / "set.json"
        info = json.loads(path.read_text(encoding="utf-8"))
        info["game"]["mission_version"] = version
        info["tables"]["missions"] = {"key": "id", "shards": [shard], "count": 2}
        path.write_text(json.dumps(info), encoding="utf-8")
    out = tmp_path / "kit"
    report = _bundler().bundle(source, out)
    held = json.loads((out / "sets" / "200" / "missions_alike.json").read_text(encoding="utf-8"))
    assert held == {"41": ["SAME"]} and report["missions_alike"] == {"41": 1}
    assert not (out / "tables" / "missions" / "100.json").exists()
    from nms_savecraft import gamedata
    data = gamedata.GameData(out, "200")
    assert data.missions_alike(41) == {"SAME"}
    assert gamedata.GameData(source, "200").missions_alike(41) == {"SAME"}   # worked out
