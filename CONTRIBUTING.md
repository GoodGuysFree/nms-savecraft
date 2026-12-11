# Contributing to NMS Savecraft

This page takes you from a fresh clone to a running app, a passing test suite and a kit.
Savecraft is developed on Windows. The code is portable; the Windows kit needs PowerShell.

## What you need

- Git.
- [uv](https://docs.astral.sh/uv/). It installs the right Python and keeps everything in a
  local `.venv`. Never use a system Python for this repo.
- PowerShell 7 (`pwsh`), to build the Windows kit.

## Get the code

Savecraft uses the core library of NMS Save Vault. During development it comes from an NMS Save
Vault checkout beside this one. That folder must be named `NMSVault`.

```
git clone https://github.com/GoodGuysFree/nms-savecraft NMSSavecraft
git clone https://github.com/GoodGuysFree/nms-save-vault NMSVault
cd NMSSavecraft
uv sync --extra dev
```

## Run it from source

```
uv run python -m nms_savecraft
```

From source, Savecraft reads its game data from the folder named by `NMS_SAVECRAFT_GAMEDATA`
(a folder that holds `sets/<build>/set.json`; see Game data below). In PowerShell:

```
$env:NMS_SAVECRAFT_GAMEDATA = "<game-data export>\nmsdata"
uv run python -m nms_savecraft
```

Without game data, Savecraft refuses the edits that need it.

## Run the tests

```
uv run --extra dev pytest              # the full suite, without the slow tests
uv run --extra dev pytest -n auto      # the same, in parallel
uv run --extra dev pytest -m slow      # the slow checks against real data
```

- The slow tests read real saves and the real game-data export, read-only. They skip when
  those are not there. So do the tests that need game data.
- On Windows the tests open hundreds of small windows. Run them on a hidden desktop, so no
  window flashes or takes your keyboard:

  ```
  uv run python tools/hidden_desktop.py uv run --extra dev pytest -n auto
  ```

  `uv run python tools/hidden_desktop.py --check` shows that the hidden desktop works.
- If you also work on NMS Save Vault, do not run its tests and these at the same time. Both
  apps share the vault state on your machine.

## The rules

The development rules live in [`.agent/rules/consolidated.md`](.agent/rules/consolidated.md).
Read them before you change code. `CLAUDE.md` and `AGENTS.md` only point AI agents there.

The ones that protect saves:

- Never test on live saves. Work on copies, in a temp or sandbox folder.
- Savecraft never writes a save itself. Every live write goes through the NMS Save Vault core's
  journaled pipeline, so it is backed up and can be undone.
- The write guard in `tests/conftest.py` points the user folders at temp folders for every
  test but the slow ones (they read real data on purpose). For every test it refuses any write under the real user folders, and under your own manual save
  backups when you name them in `NMSSAVECRAFT_TEST_PROTECT` (folders separated as in `PATH`).
  A test that tries fails.

## Game data

The save editor relies on outputs from game-file unpacking: the game-data export. It holds
the game's item names, limits, tables, icons and pictures, one set per game build. Point
`NMS_SAVECRAFT_GAMEDATA` at its `nmsdata` folder (the unpacked game data folder). The tests
that need the real game data read `NMS_SAVECRAFT_TEST_GAMEDATA` instead, and skip without it;
leave `NMS_SAVECRAFT_GAMEDATA` unset while running the tests.

The pipeline that makes it is not part of this repo. Contact the maintainer (below) for how to
set up the same pipeline and get the same export.

A released Windows kit carries the newest set, trimmed, in
`NMSSavecraft\_runtime\app\nms_savecraft\nmsdata`. To run the app from source, you can point
`NMS_SAVECRAFT_GAMEDATA` at that folder.

## Build the kits

The Windows kit (it makes `dist\NMSSavecraft\`):

```
pwsh -ExecutionPolicy Bypass -File packaging\build_portable.ps1 -GameData <game-data export>\nmsdata
```

It builds the NMS Save Vault core from `..\NMSVault` (`-CoreWheel <wheel>` takes a published
one instead) and downloads the signed Python runtime from python.org.

The Linux and macOS kits, after the Windows kit (`linux` or `macos` builds one):

```
uv run python packaging/build_posix_kit.py
```

To make a release, see [RELEASING.md](RELEASING.md).

## Contact

Reach the maintainer, GoodGuysFree, in this order:

1. Discord: https://discord.gg/goodguysfree
2. X: https://x.com/GoodGuysFree
3. Email: ggfsfvids@gmail.com

X and email are checked less often than Discord.
