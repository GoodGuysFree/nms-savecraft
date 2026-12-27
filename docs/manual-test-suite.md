# Manual test suite

What to check by hand before a release, and which of it runs by itself. Three layers:

1. **Savecraft-side checks** (this page, M-ids): what Savecraft shows and writes. Most are
   automated as end-to-end scenarios on the real window (`tests/e2e`); the rest are done by
   hand on a sandbox.
2. **Install and start-up checks** (this page, P-ids): the kits on each system. By hand, with
   a smoke test for the start.
3. **In-game checks** ([in-game-checks.md](in-game-checks.md), G-ids): the result loaded in
   No Man's Sky. Only by hand: the game is the judge, and in-game acceptance is the
   maintainer's call.

## Before anything: back up, then a sandbox

Never test on the live saves. First a backup, then copies to work on:

```
uv run python tests/e2e/make_sandbox.py <sandbox folder> [--backups <folder>]
```

It zips every live save folder into `--backups` (default `~/NMS-Save-Backups`), reads the zip
back and checks every file against the live one (names and SHA-256), and only then copies the
save folders into `<sandbox>/saves` and makes an empty `<sandbox>/vault`. The live folders are
only read. It prints the variables to use:

- `NMSSAVECRAFT_TEST_VAULT=<sandbox>/vault` and `NMSSAVECRAFT_TEST_SAVES=<sandbox>/saves`:
  Savecraft (the kit or `uv run python -m nms_savecraft`) works on the copies and its own
  vault, and says so in its title. It refuses to start when the copies are missing or sit in
  the live saves.
- `NMSSAVECRAFT_TEST_PROTECT=<backups folder>`: name it before every test run (no test may
  write there).

For an in-game check (G-ids) the change has to reach a live save: use a spare save, with the
backup above made first, as [in-game-checks.md](in-game-checks.md) says.

## Run the automated part

On macOS and Linux (bash or zsh):

```
uv run --extra dev pytest -m e2e tests/e2e                     # on made-up saves
NMSSAVECRAFT_E2E_SAVES=<sandbox>/saves \
  uv run --extra dev pytest -m e2e tests/e2e                   # on the copies (read-only checks)
NMSSAVECRAFT_E2E_SHOW=1 uv run --extra dev pytest -m e2e tests/e2e -k m08   # watch one run
NMSSAVECRAFT_E2E_APP=<kit launcher> uv run --extra dev pytest -m e2e tests/e2e/test_e2e_app_smoke.py
```

On Windows (PowerShell), always on the hidden desktop, so the windows the scenarios open never
take your keyboard (CONTRIBUTING.md):

```
uv run python tools/hidden_desktop.py uv run --extra dev pytest -m e2e tests/e2e
$env:NMSSAVECRAFT_E2E_SAVES = "<sandbox>\saves"
uv run python tools/hidden_desktop.py uv run --extra dev pytest -m e2e tests/e2e
Remove-Item Env:NMSSAVECRAFT_E2E_SAVES
$env:NMSSAVECRAFT_E2E_APP = "<kit folder>\NMSSavecraft.exe"
uv run python tools/hidden_desktop.py uv run --extra dev pytest -m e2e tests/e2e/test_e2e_app_smoke.py
```

- The scenarios are left out of the default run (`-m 'not slow and not e2e'`).
- The start-up test (M00) starts Savecraft as its own program, one test at a time. On Windows
  it skips while another Savecraft is open in your session (only one runs at a time there),
  and whatever it started is stopped with it, even when the test run is stopped.
- A scenario that hangs is stopped after 5 minutes (30 on copies of real saves), with what
  every thread was doing printed.
- On the copies, the scenarios that name the made-up saves skip; the copies are copied again
  into the test's temp folder, so even they are never changed. With
  `NMS_SAVECRAFT_TEST_GAMEDATA` the game data is used too.
- The window is shown but transparent; `NMSSAVECRAFT_E2E_SHOW=1` shows it and slows each step
  down.
- `NMSSAVECRAFT_E2E_APP` starts a kit instead of this checkout (the macOS kit's
  `NMSSavecraft.app/Contents/MacOS/...` launcher, Windows' `NMSSavecraft.exe`).
- Coordinate with NMS Save Vault's tests as for any run (CONTRIBUTING.md).

## Savecraft-side checks

Do each on the sandbox. **Auto** names the scenario that does it; a manual run of it is still
worth doing on real copies when the change touches it.

| # | Do | Expect | Auto |
|---|---|---|---|
| M00 | Start Savecraft on the sandbox | The window opens and the saves are read within a minute, its title says TEST VAULT and TEST SAVES; the save copies are unchanged; `errors.log` is empty | `test_e2e_app_smoke.py::test_m00_*` (by the app's own `timings.log`) |
| M00b | Start it with `NMSSAVECRAFT_TEST_VAULT` set and `NMSSAVECRAFT_TEST_SAVES` unset, or naming a missing folder, or naming the live saves | It does not open; it says why | `test_m00b_*` (the first two) |
| M00c | First start with a new user profile | The welcome, with **Back up my saves...** (the zip it makes holds every save folder, outside the vault); then What's new; then the question about checking for updates (no network until it is answered yes) | manual |
| M01 | Click every page in the side bar | Each shows; the status line never says something went wrong; on real copies every save is listed | `test_e2e_saves.py::test_m01_*` |
| M02 | Saves: select a save, **Rename save...**, a new name; **Apply All Changes**; Changes: select it, **Undo the selected one** | Nothing is written until Apply; then the save's JSON and its meta both carry the name; the other saves are untouched; Undo puts the old name back in both | `test_m02_*` |
| M03 | Saves: **Currencies...**, Units 3,000,000,000; apply | Units read back as 3,000,000,000 (stored as the game's signed 32-bit value); Nanites and Quicksilver unchanged | `test_m03_*` |
| M04 | Make a change; Changes: **Discard all pending changes** | Nothing waits; no save file changed | `test_m04_*` |
| M05 | Inventories: right-click a stack, **Set amount...**; drag a stack onto another slot | The amount and the place; within the inventory's limit | manual (G6, G7) |
| M06 | Find items: search a substance you hold | Every stack in every save; picking one shows it on the Inventories page | manual |
| M07 | Assets: a ship that is not in use, **Copy to another save...**, a save with a free ship slot; apply | It is in both saves | `test_e2e_assets.py::test_m07_*` |
| M08 | Assets: a ship not in use, **Move to another save...**; apply; Changes: **Undo the selected one** | It left the first save and is in the other (one write); one Undo puts both saves back | `test_m08_*` |
| M09 | Assets: right-click the ship in use | **Move to another save...** is greyed, saying "the ship in use stays" | `test_m09_*` |
| M10 | With No Man's Sky running, try any change | Refused before any question; nothing waits, nothing written | `test_e2e_guards.py::test_m10_*` |
| M10b | The same when Savecraft cannot tell whether the game runs | Refused the same way: unknown is never taken as closed | `test_m10b_*` |
| M11 | A save of a newer game version than Savecraft was tested with: change it, apply | Apply warns that the version is newer than tested; **Not now** writes nothing and the change waits. A save in a newer *meta format* is shown only, never changed | `test_m11_*` (the warning) |
| M12 | A question answered **Cancel** | Nothing waits | `test_m12_*` |
| M13 | Assets: **Export to a file...** a ship; **Import from a file...** into another save | The import is the same ship; the file is outside the vault | manual (G13g, G30) |
| M14 | Settings: **Make full backup now** | Every save folder is backed up into the vault | manual |
| M15 | Quit with a change waiting | Savecraft asks first | manual (G25) |
| M16 | Problems: a save with problems listed | Each says what and where; **Show me** goes there | manual |
| M17 | Light and dark look (Settings), a larger text size | Every page and dialog is readable; nothing is cut off | manual |
| M18 | Keyboard only: Tab through the side bar, Enter; Ctrl+Z on a page; Shift+F10 on a list | Each works as the Keyboard shortcuts window says | manual |

## Install and start-up checks

| # | System | Do | Expect |
|---|---|---|---|
| P1 | Windows | `install.bat` from the release zip; start from the Start menu; `uninstall.bat` | Installed for this user only (no admin); starts; the uninstall leaves the saves and the vault |
| P2 | Windows | An older kit: let it check for updates (say yes), **Install update** | It updates in place and starts the new version; a failed update leaves the old one working |
| P3 | Linux | The `.tar.gz` kit: unpack, start the launcher; update as P2 | As P1 and P2 |
| P4 | macOS | The `.tar.gz` kit: unpack in the Finder, double-click `NMSSavecraft.app` (the first time: right-click, Open); then M00 to M04 on a sandbox | It starts, with Tk 8.6, and reads the saves under `~/Library/Application Support/HelloGames/NMS`. The macOS kit is not confirmed yet: report what you see |
| P5 | Any | M00 by itself: `NMSSAVECRAFT_E2E_APP=<launcher> uv run --extra dev pytest -m e2e tests/e2e/test_e2e_app_smoke.py` | Passes |

## Writing a scenario

`tests/e2e/driver.py` drives the window by what a person sees. A scenario is a generator:
what may open a dialog is yielded (the driver runs it from Tk's loop, so the next step can
answer the dialog); finding and reading widgets is called directly.

```python
def scenario(d):
    yield from d.go("Saves")                          # click a page, wait until it shows
    yield d.select(d.app.pages["saves"].tree, "First")
    yield d.click(d.find("Rename save...", cls="Button"))
    box = yield d.wait_dialog("Rename save")
    yield d.type(d.find(cls="Entry", within=box), "New name")
    yield d.click(d.find("OK", cls="Button", within=box))

driver.run(scenario)
```

Also: `d.right_click(tree, "row words")`, `d.menu_labels()` (greyed entries with their
reason), `d.choose("Copy to another save...")`, `d.pick(listbox, "Second")`,
`d.field("Units", within=box)`, `d.wait(...)`, `d.wait_loaded()`, `d.call(...)`. A failure
names what was on screen. A scenario fails if the window reported an error, if it left a
window open, or if an action was made and never yielded. OS file pickers cannot be driven:
stub them in the test.
