# Releasing NMS Savecraft

How to make a release of NMS Savecraft, after each game update or for any new version. Windows
and PowerShell, with `uv`, Git and the GitHub CLI (`gh`). Nothing is pushed or published
without the maintainer's go.

## Why a game update needs a release

A game update usually brings a new save version (the save's `BaseVersion`). Every save the new
game writes has it. The NMS Save Vault core and Savecraft change a save newer than they know
only after a warning, and without the new game's item names, limits and tables. So after an
update, the game data, the core and Savecraft move together, in one kit, and saves of the new
version are changed without a warning again.

Users get new game data only with a new kit: there is no data-only update in the app.

Release on the new game version, not before it. There is no warning before an update: start
when the game has updated.

## 1. Game data

Get the new game data from the game-file unpacking (see [CONTRIBUTING.md](CONTRIBUTING.md)).
Check the newest set's `sets/<build>/set.json`: its `game.base_versions` must name the new save
version. `packaging/bundle_gamedata.py` refuses to bundle a newest set without any.

Note what the update changed in the save format: a new save version, a new meta format or
length, new top-level save keys, and save fields added, removed or retyped. Steps 3 and 4
depend on it.

## 2. Saves of the new version

Savecraft never edits a save version it has not seen. Load two or three saves in the new game
and save each one; NMS Save Vault keeps them in the vault. That gives:

- saves of the new version, for the core's selftest and the slow real-data tests;
- playthroughs saved in both the old and the new version, which formatdiff needs (step 4).

## 3. The core (NMS Save Vault)

The core must know the new save version first. In the NMS Save Vault checkout
(`../NMSVault`), follow its own `RELEASING.md`: raise the known game version, handle any new
meta format or top-level key, test, bump the version, and publish its release with its core
wheel.

Savecraft's kit takes that released wheel (`-CoreWheel`, step 6), or the core built from
`../NMSVault` checked out at the release tag.

`-CoreWheel` takes only a wheel pinned in `packaging/core-wheels.sha256`. For a new core wheel
(a Vault release or a core-only release), add the line this prints, the SHA-256 published
with the wheel and its file name, to that file and commit it:

```
gh release view <tag> -R GoodGuysFree/nms-save-vault --json assets --jq '.assets[] | select(.name|endswith(".whl")) | (.digest|ltrimstr("sha256:")) + "  " + .name'
```

The build refuses a wheel with no line there, or with a different SHA-256.

## 4. Savecraft

1. Point the core at the new release: check `../NMSVault` out at its release tag, then
   `uv sync --extra dev`.
2. In `src/nms_savecraft/writer.py`:
   - add the new release to `RELEASES` (`<save version>: "<game release>"`). The window title
     shows the newest one;
   - `SAME_FORMAT` names the older save versions Savecraft changes as the newest one. When the
     update added, removed or retyped no field that Savecraft writes, add the new version to
     every entry, and add an entry for the previous version. A save keeps its own version
     stamp: never restamp it.
3. Confirm it on the playthroughs from step 2. formatdiff reads the vault, read-only:

   ```
   uv run python -m nms_savecraft.formatdiff <old version> <new version> --data <game-data export>
   ```

   Write what it shows to `docs/research/format-diff-<old>-<new>.md`, as the earlier ones do.
4. Update `tests/test_older_saves.py` (`SAME_FORMAT`, `RELEASES`) and
   `tests/test_window_title.py`.
5. Anything else the update changed that Savecraft relies on: test first, then fix.
6. A new expedition: its rewards and unlocks come with the game data. Check them on the
   Unlocks page with a save of the new version.
7. The version number (the maintainer picks it): `version` in `pyproject.toml`, `__version__` in
   `src/nms_savecraft/__init__.py`, and the version and game version in `README.md`.
8. The changelog: in `CHANGELOG.md`, turn `## Unreleased` into `## <version> - <date>`
   (a few short highlights, each with its detail under it), then copy everything from that
   heading to the end into `TEXT` in `src/nms_savecraft/changelog.py`. The Changelog page and
   What's new show it; `tests/test_changelog.py` fails until the two match and the newest
   release is the new version.
9. The release notes: start from `docs/release-notes-draft.md` and add
   `docs/known-issues.md`.
10. Commit everything. The release zip and the Linux and macOS kits refuse a kit built from uncommitted
   source code (`src/`), but not an uncommitted version number or other file.

## 5. Tests

On Windows, run each through `tools/hidden_desktop.py` (see CONTRIBUTING.md):

```
uv run --extra dev pytest -n auto
uv run --extra dev pytest -m slow
```

Both must pass. The slow tests read the real saves and the game-data export, read-only.

Then a short check by hand, on a copy of a save, never a live one: open it, make one edit,
apply it and undo it; open Outfits and Unlocks; the window title shows the new game version.

## 6. The kits

```
pwsh -ExecutionPolicy Bypass -File packaging\build_portable.ps1 -GameData <game-data export> [-CoreWheel <core wheel>]
pwsh -ExecutionPolicy Bypass -File packaging\make_release_zip.ps1
uv run python packaging/build_posix_kit.py
```

`dist\` then holds:

- `NMSSavecraft-<version>-windows.zip` and its `.sha256`;
- `NMSSavecraft-<version>-linux-x86_64.tar.gz` and its `.sha256`;
- `NMSSavecraft-<version>-macos-arm64.tar.gz` and its `.sha256` (nobody has run it on a Mac
  yet: the release notes say so).

`dist\NMSSavecraft\BUILD-INFO.txt` names the core wheel and its SHA-256. Start the Windows kit
once: the window title shows the new game version.

## 7. The GitHub release (the maintainer's go)

Publish the NMS Save Vault release first: Savecraft's kit carries its core. Then:

```
git push origin main
gh release create v<version> -R GoodGuysFree/nms-savecraft --target main --title "NMS Savecraft <version>" --notes-file <release notes> dist\NMSSavecraft-<version>-windows.zip dist\NMSSavecraft-<version>-windows.zip.sha256 dist\NMSSavecraft-<version>-linux-x86_64.tar.gz dist\NMSSavecraft-<version>-linux-x86_64.tar.gz.sha256 dist\NMSSavecraft-<version>-macos-arm64.tar.gz dist\NMSSavecraft-<version>-macos-arm64.tar.gz.sha256
```

The Windows zip must be the only `.zip` in the release: Savecraft's update check takes the
first `.zip` of the latest release.
