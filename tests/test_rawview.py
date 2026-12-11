"""The raw view: a save's JSON as the game keeps it, with the field names the game data's
``save.keys`` gives, read lazily and a page at a time; search over names and values. It never
shows, copies or finds ownership data (the core's deny list)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata, rawview

from .test_gamedata import build_root
from .test_gui import SHIP, close, fire, open_app, pump
from .test_items import inventory, slot

HASHED = bytes.fromhex("8080B7B5DD85").decode("utf-8", "surrogateescape")
#: Made-up ownership values: none may come out of the raw view, in any form.
SENTINELS = ("SENTINEL-UID-4242", "SENTINEL-USN-4242", "SENTINEL-NAME-4242",
             "SENTINEL-TOKEN-4242", "SENTINEL-SENDER-4242", "4242424242")


def key(name: str) -> str:
    """The save's key for the readable field ``name``."""
    return next(iter(testing.obfuscated({name: 0})))


def table_of(*names: str) -> dict:
    """A ``save.keys`` table naming ``names``, as the game data has it."""
    return {key(n): {"names": [n]} for n in names}


def owner():
    return {"UID": SENTINELS[0], "USN": SENTINELS[1], "LID": 4242424242, "PTK": "ST",
            "TS": 1_790_000_000}


def readable_save() -> dict:
    return {
        "Version": 4233, "Platform": "PC",
        "CommonStateData": {"SaveName": "First", "TotalPlayTime": 3600, "Ratio": 0.5,
                            "UsedDiscoveryOwnersV2": [owner()]},
        "BaseContext": {"PlayerStateData": {
            "Units": 1000, "IsNew": True, "Nothing": None, "Item": HASHED,
            "ShipOwnership": [{"Name": "Swift", "Seed": [True, "0x51"]},
                              {"Name": "Heron", "Seed": [True, "0x52"]}],
            "PersistentPlayerBases": [{"Name": "Home", "Owner": owner(),
                                       "LastEditedById": SENTINELS[0],
                                       "LastEditedByUsername": SENTINELS[2]}],
            "Pets": [{"Name": "Rex", "SenderData": {"UID": SENTINELS[4], "USN": "",
                                                     "PTK": "ST"}}],
            "PlatformToken": SENTINELS[3]}},
    }


NAMES = ("Version", "Platform", "CommonStateData", "SaveName", "TotalPlayTime", "Ratio",
         "UsedDiscoveryOwnersV2", "BaseContext", "PlayerStateData", "Units", "IsNew",
         "Nothing", "Item", "ShipOwnership", "Name", "Seed", "PersistentPlayerBases", "Owner",
         "LastEditedById", "LastEditedByUsername", "Pets", "SenderData", "PlatformToken",
         "UID", "USN", "LID", "PTK", "TS")


@pytest.fixture
def root():
    return testing.obfuscated(readable_save())


@pytest.fixture
def names():
    return rawview.Names(table_of(*NAMES))


def shown(rows):
    return [(r.key, r.value, r.kind, r.opens) for r in rows]


def test_members_show_readable_names_previews_and_kinds(root, names):
    assert shown(rawview.children(root, (), names)) == [
        ("Version", "4233", "number", False), ("Platform", "PC", "text", False),
        ("CommonStateData", "{4 fields}", "object", True),
        ("BaseContext", "{1 field}", "object", True)]
    psd = (key("BaseContext"), key("PlayerStateData"))
    rows = rawview.children(root, psd, names)
    assert shown(rows)[:4] == [("Units", "1000", "number", False),
                               ("IsNew", "true", "boolean", False),
                               ("Nothing", "null", "null", False),
                               ("Item", rows[3].value, "text", False)]
    assert rows[3].value.startswith("\\x80\\x80\\xb7\\xb5")             # bytes that are not UTF-8
    assert not any(0xD800 <= ord(c) <= 0xDFFF for c in rows[3].value)     # Tk shows no surrogate
    ships = next(r for r in rows if r.key == "ShipOwnership")
    assert (ships.value, ships.kind, ships.path) == ("[2 items]", "list", (*psd, key("ShipOwnership")))
    assert shown(rawview.children(root, ships.path, names)) == [
        ("[0]", "{2 fields}", "object", True), ("[1]", "{2 fields}", "object", True)]
    assert shown(rawview.children(root, (*ships.path, 1), names)) == [
        ("Name", "Heron", "text", False), ("Seed", "[2 items]", "list", True)]


def test_without_game_data_a_field_is_shown_by_its_key_and_two_names_by_both():
    root = {key("Units"): 5, "zZz": 1, key("Seed"): 2}
    rows = rawview.children(root, (), rawview.Names({key("Seed"): {"names": ["Seed", "Other"]}}))
    assert [r.key for r in rows] == [key("Units"), "zZz", "Seed / Other"]
    assert [r.key for r in rawview.children(root, (), rawview.Names(None))] == [
        key("Units"), "zZz", key("Seed")]


def test_a_big_list_is_shown_500_at_a_time():
    root = {key("Data"): list(range(1200))}
    names = rawview.Names(table_of("Data"))
    path = (key("Data"),)
    first = rawview.children(root, path, names)
    assert len(first) == 501 and first[0].path == (*path, 0) and first[499].key == "[499]"
    more = first[-1]
    assert (more.key, more.kind, more.value, more.path, more.more) == (
        "more...", "more", "700 more", path, 500)
    second = rawview.children(root, path, names, start=more.more)
    assert second[0].key == "[500]" and second[-1].more == 1000
    last = rawview.children(root, path, names, start=1000)
    assert len(last) == 200 and last[-1].key == "[1199]" and last[-1].more is None


def test_ownership_data_shows_hidden_and_is_never_opened_copied_or_found(root, names):
    psd = (key("BaseContext"), key("PlayerStateData"))
    base = (*psd, key("PersistentPlayerBases"), 0)
    rows = {r.key: r for r in rawview.children(root, base, names)}
    for name in ("Owner", "LastEditedById", "LastEditedByUsername"):
        assert (rows[name].value, rows[name].kind, rows[name].opens) == (
            rawview.HIDDEN, "hidden", False)
        assert rawview.children(root, rows[name].path, names) == []
        assert rawview.value_text(root, rows[name].path, names) is None
    assert rawview.children(root, (*rows["Owner"].path, key("UID")), names) == []
    assert rawview.value_text(root, (*rows["Owner"].path, key("UID")), names) is None
    whole = json.loads(rawview.value_text(root, base, names))
    assert whole == {"Name": "Home", "Owner": rawview.HIDDEN, "LastEditedById": rawview.HIDDEN,
                     "LastEditedByUsername": rawview.HIDDEN}
    for sentinel in SENTINELS + ("UID", "LastEdited", "SenderData", "PlatformToken"):
        assert rawview.find(root, names, sentinel) is None, sentinel
        assert rawview.find(root, names, sentinel, backwards=True) is None, sentinel
    assert_nothing_private(root, names)


def assert_nothing_private(root, names):
    """Every row the view can reach, every value it can copy and every path it can name holds
    no ownership value."""
    out = []

    def walk(path):
        for row in rawview.children(root, path, names):
            out.extend((row.key, row.value, row.kind, rawview.path_text(row.path, names),
                        str(rawview.value_text(root, row.path, names))))
            if row.opens:
                walk(row.path)
    walk(())
    out.append(rawview.value_text(root, (), names))
    for sentinel in SENTINELS:
        assert not [text for text in out if sentinel in text], sentinel


def test_ownership_data_is_hidden_without_game_data_and_by_any_of_its_names(root):
    assert_nothing_private(root, rawview.Names(None))
    readable = readable_save()                  # a tree whose names are not hashed
    assert_nothing_private(readable, rawview.Names(None))
    shared = {key("Units"): {"names": ["Units", "UID"]}}    # two fields, one key
    rows = rawview.children({key("Units"): "SENTINEL-UID-4242"}, (), rawview.Names(shared))
    assert shown(rows) == [("Units / UID", rawview.HIDDEN, "hidden", False)]


def test_search_finds_names_and_values_in_order_and_goes_round(root, names):
    psd = (key("BaseContext"), key("PlayerStateData"))
    ships = (*psd, key("ShipOwnership"))
    found = []
    after = None
    for _ in range(4):
        after = rawview.find(root, names, "NAME", after)
        found.append(after)
    assert found == [(key("CommonStateData"), key("SaveName")), (*ships, 0, key("Name")),
                     (*ships, 1, key("Name")), (*psd, key("PersistentPlayerBases"), 0, key("Name"))]
    pets = (*psd, key("Pets"), 0, key("Name"))
    assert rawview.find(root, names, "name", found[-1]) == pets
    assert rawview.find(root, names, "name", pets) == found[0]                  # round again
    assert rawview.find(root, names, "name", found[0], backwards=True) == pets
    assert rawview.find(root, names, "name", found[2], backwards=True) == found[1]
    hidden = (*psd, key("PersistentPlayerBases"), 0, key("Owner"))     # a hidden row selected
    assert rawview.find(root, names, "name", hidden) == pets
    assert rawview.find(root, names, "name", hidden, backwards=True) == found[3]
    assert rawview.find(root, names, "heron") == (*ships, 1, key("Name"))        # a value
    assert rawview.find(root, names, "3600") == (key("CommonStateData"), key("TotalPlayTime"))
    assert rawview.find(root, names, "0.5") == (key("CommonStateData"), key("Ratio"))
    assert rawview.find(root, names, "0x52") == (*ships, 1, key("Seed"), 1)
    assert rawview.find(root, names, "true") is None                 # true/false is not searched
    assert rawview.find(root, names, "") is None and rawview.find(root, names, "nowhere") is None


def test_a_match_past_the_first_page_is_found():
    root = {key("Data"): [0] * 750 + [77]}
    assert rawview.find(root, rawview.Names(None), "77") == (key("Data"), 750)


def test_a_path_is_named_readably_and_a_value_copied_as_text_or_json(root, names):
    ships = (key("BaseContext"), key("PlayerStateData"), key("ShipOwnership"))
    assert rawview.path_text((*ships, 0, key("Name")), names) == \
        "BaseContext.PlayerStateData.ShipOwnership[0].Name"
    assert rawview.path_text((), names) == ""
    assert rawview.value_text(root, (*ships, 0, key("Name")), names) == "Swift"
    assert rawview.value_text(root, (key("Version"),), names) == "4233"
    assert json.loads(rawview.value_text(root, (*ships, 1), names)) == {
        "Name": "Heron", "Seed": [True, "0x52"]}
    assert rawview.value_text(root, (key("Nowhere"),), names) is None


def test_names_come_from_the_game_data_s_save_keys(tmp_path):
    root = build_root(tmp_path / "nmsdata")
    data = gamedata.GameData(root, "200")
    assert rawview.names_of(data).of(key("Units")) == key("Units")     # this set has no table
    assert rawview.names_of(None).of(key("Units")) == key("Units")
    add_save_keys(root, "200", table_of("Units"))
    names = rawview.names_of(gamedata.GameData(root, "200"))
    assert names.of(key("Units")) == "Units" and names.known == 1
    (root / "tables" / "save.keys" / "200.json").write_text("{damaged", encoding="utf-8")
    damaged = rawview.names_of(gamedata.GameData(root, "200"))
    assert damaged.known == 0 and damaged.private(key("Owner"))


def add_save_keys(root, build: str, records: dict) -> None:
    """Give the data set of ``build`` a ``save.keys`` table holding ``records``."""
    shard = f"tables/save.keys/{build}.json"
    (root / shard).parent.mkdir(parents=True, exist_ok=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": "save.keys",
                                          "records": records}), encoding="utf-8")
    path = root / "sets" / build / "set.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    held["tables"]["save.keys"] = {"key": "hashed_key", "count": len(records),
                                   "status": "complete", "shards": [shard]}
    path.write_text(json.dumps(held), encoding="utf-8")


# --- the window ---------------------------------------------------------------------------

def window_save() -> dict:
    root = {"CommonStateData": {"SaveName": "First", "UsedDiscoveryOwnersV2": [owner()]},
            "BaseContext": {"PlayerStateData": {
                "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
                "Inventory": inventory(slot("OXYGEN", 250, 0)),
                "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP,
                                                                 "Seed": [True, "0x51"]},
                                   "Inventory": inventory(slot("OXYGEN", 900, 2))}],
                "PlatformToken": SENTINELS[3]}}}
    return root


def every_name(node, out=None) -> set:
    out = set() if out is None else out
    if isinstance(node, dict):
        for k, v in node.items():
            out.add(k)
            every_name(v, out)
    elif isinstance(node, list):
        for v in node:
            every_name(v, out)
    return out


def test_the_raw_view_opens_from_the_saves_page_finds_copies_and_hides(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from nms_savecraft import config
    from nms_savecraft.gui import rawview as view_mod

    class Hidden(tk.Toplevel):                      # never on the screen
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
    monkeypatch.setattr(tk, "Toplevel", Hidden)
    copied = []
    monkeypatch.setattr(view_mod, "to_clipboard", lambda widget, text: copied.append(text))
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, window_save(), name="First")
    data = build_root(tmp_path / "nmsdata")
    add_save_keys(data, "200", table_of(*every_name(window_save()), "PTK", "TS"))
    try:
        window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        window._running = True                      # read only: the raw view still opens
        page = window.show("saves")
        page.tree.selection_set(next(iter(page.rows)))  # a save to act on
        window.update()
        page.on_read_only()
        assert page.raw_btn.instate(["!disabled"]) and page.rename_btn.instate(["disabled"])
        view = page._raw()
        assert view is not None and view.win.winfo_exists()
        tree = view.tree
        assert [tree.item(i, "text") for i in tree.get_children()] == [
            "CommonStateData", "BaseContext"]
        view.query.set("swift")
        view.next()
        sel = view.selected()
        assert (sel.key, sel.value) == ("Name", "Swift")
        view.copy_path()
        view.copy_value()
        assert copied == ["BaseContext.PlayerStateData.ShipOwnership[0].Name", "Swift"]
        view.query.set("SENTINEL")
        view.next()
        assert view.note.cget("text") == "Not found." and view.selected() == sel
        csd = tree.get_children()[0]
        view.expand(csd)
        hidden = next(i for i in tree.get_children(csd) if tree.item(i, "text") == "UsedDiscoveryOwnersV2")
        assert tree.set(hidden, "value") == rawview.HIDDEN and tree.get_children(hidden) == ()
        tree.selection_set(hidden)
        view.copy_value()
        assert len(copied) == 2 and "Ownership data" in str(view.note.cget("text"))
        texts = []

        def gather(parent):
            for i in tree.get_children(parent):
                if tree.item(i, "text") != "UsedDiscoveryOwnersV2":
                    view.expand(i)
                texts.extend((tree.item(i, "text"), *tree.item(i, "values")))
                gather(i)
        gather("")
        assert "PlatformToken" in texts and rawview.HIDDEN in texts
        assert not [t for t in texts for s in SENTINELS if s in str(t)]
        fire(view.win, "<Escape>")
        assert not view.win.winfo_exists()

        long = view_mod.RawView(window, {key("Data"): [0] * 1100 + ["needle"]},
                                rawview.Names(table_of("Data")), "long")
        (data,) = long.tree.get_children()
        long.expand(data)
        assert len(long.tree.get_children(data)) == 501
        long.query.set("needle")
        long.previous()                             # from the end: far down the list
        assert long.selected().path == (key("Data"), 1100)
        assert len(long.tree.get_children(data)) == 1101
        assert str(long.note.cget("text")) == "Data[1100]"
        long.win.destroy()
    finally:
        close(window)
